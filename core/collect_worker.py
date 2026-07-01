# -*- coding: utf-8 -*-
import os
import threading
import time
import traceback
from collections import deque
from queue import Queue, Empty

import numpy as np
import serial
from PySide6.QtCore import QThread, Signal
from scipy.io import savemat

from core.error_messages import (
    file_error_message,
    serial_open_message,
    serial_read_message,
    frame_no_header_message,
    frame_decode_message,
    fatal_message,
)
from core.legacy_based_utils import (
    FRAME_HEADER_BYTES,
    HEADER_LENGTH,
    MESSAGE_LENGTH,
    decode_frame_from_message_hex,
)


class CollectWorker(QThread):
    log_signal = Signal(str)
    data_signal = Signal(object)            # 固定频率显示原始数据
    status_signal = Signal(str)
    label_status_signal = Signal(str)
    count_signal = Signal(int, int)         # 显示源码语义中的 n, m
    freq_signal = Signal(float)             # 用有效帧时间戳估算频率

    # 异常分级信号
    disconnected_signal = Signal(str)       # 串口断开：立即弹窗，只弹一次，停止采集
    file_error_signal = Signal(str)         # 文件异常：立即弹窗，明确路径和原因
    fatal_error_signal = Signal(str)        # 致命异常：立即弹窗，停止当前功能
    receive_warning_signal = Signal(str)    # 兼容保留：轻微接收异常只写运行日志，不触发弹窗

    finished_signal = Signal()

    def __init__(
        self,
        port: str,
        baudrate: int,
        subject: str,
        run_id: str,
        date: str,
        receive_seconds: float = 60.0,
    ):
        super().__init__()
        self.port = port
        self.baudrate = baudrate
        self.subject = subject
        self.run_id = run_id
        self.date = date
        self.receive_seconds = receive_seconds

        self._running = False
        self._ser = None
        self._lock = threading.Lock()
        self._disconnect_emitted = False
        self._last_receive_log_times = {}

        # 接收异常处理策略：数据帧异常和接收超时均属于轻微异常，只写运行日志和操作日志，不弹窗。
        self._last_valid_frame_time = time.time()
        self._timeout_warning_emitted = False
        self._receive_timeout_log_seconds = 5.0

        # 源码语义计数
        self.n = 0   # 空格触发次数（显示）
        self.m = 0   # 自动触发次数（显示）
        self.last_press_time = time.time()

        # 当前文件正在累计的 trial
        self.data_0_trials = []
        self.data_1_trials = []

        # 允许连续空格不丢事件
        self.pending_label_1_count = 0

        # 提前停止按真实样本数判断
        self.real_label_1_count = 0
        self.real_label_0_count = 0

        self.num_channels = 4
        self.save_interval = 3
        self.num_samples = 250

        # 原始数据显示缓冲区
        self.display_buffers = [deque([0] * self.num_samples, maxlen=self.num_samples) for _ in range(self.num_channels)]

        self._display_thread = None
        self._stats_thread = None
        self._save_thread = None

        self._display_interval = 0.02   # 50 FPS
        self._stats_interval = 0.2      # 5Hz 更新频率数字

        # 用有效帧时间戳估算频率
        self._frame_timestamps = deque(maxlen=1000)

        # 保存任务队列：把重活移出采集线程
        self._save_queue = Queue()

    def _emit_disconnected(self, message: str = "设备连接断开"):
        if not self._disconnect_emitted:
            self._disconnect_emitted = True
            self.disconnected_signal.emit(message)

    def _emit_fatal(self, message: str):
        self.log_signal.emit(message)
        self.fatal_error_signal.emit(message)

    def _log_receive_exception(self, key: str, message: str, interval: float = 2.0):
        """
        接收异常日志限频输出。
        串口超时、乱流、半帧等情况可能高频出现，若每次都写入日志会导致界面卡顿；
        因此相同类型异常按 interval 秒限频。
        """
        now = time.time()
        last = float(self._last_receive_log_times.get(key, 0) or 0)
        if now - last >= interval:
            self._last_receive_log_times[key] = now
            self.log_signal.emit(message)

    def _record_frame_exception(self, key: str, message: str, interval: float = 2.0):
        """
        数据帧异常：轻微异常，只在运行日志中限频显示，不弹窗、不停止采集。
        不显示累计次数，避免运行日志出现无关统计信息。
        """
        clean_message = message.rstrip("。；;，,、 ")
        self._log_receive_exception(
            key,
            clean_message + "。",
            interval=interval,
        )

    def _record_receive_timeout(self):
        """
        接收超时：轻微异常，只在运行日志中限频显示，不弹窗、不停止采集。
        """
        now = time.time()
        elapsed = now - self._last_valid_frame_time
        self._log_receive_exception(
            "read_timeout",
            f"接收数据异常：采集串口本次读取超时，已连续 {elapsed:.1f} 秒未接收到有效数据。"
            "请检查设备是否正在发送数据、串口选择是否正确或连接是否松动。",
            interval=5.0,
        )
        if (not self._timeout_warning_emitted) and elapsed >= self._receive_timeout_log_seconds:
            self._timeout_warning_emitted = True
            self.log_signal.emit(
                f"接收数据提示：已连续超过 {self._receive_timeout_log_seconds:.0f} 秒未接收到有效脑电数据，"
                "请检查采集设备供电、串口连接、波特率设置和数据发送状态。"
            )

    def _mark_valid_frame(self):
        self._last_valid_frame_time = time.time()
        self._timeout_warning_emitted = False

    @staticmethod
    def _preview_bytes(data: bytes, max_len: int = 32) -> str:
        if not data:
            return "空"
        preview = bytes(data[:max_len]).hex(" ").upper()
        if len(data) > max_len:
            preview += " ..."
        return preview

    def stop(self):
        self._running = False
        with self._lock:
            try:
                if self._ser is not None and self._ser.is_open:
                    self._ser.close()
            except Exception as e:
                self.log_signal.emit(f"采集串口关闭异常：{e}")

    def request_motion_label(self):
        # 只做轻量操作，别阻塞采集线程
        self.pending_label_1_count += 1

        self.n += 1
        if self.n > 10:
            self.n = 1

        self.last_press_time = time.time()
        self.log_signal.emit(f"已获取数据1，正在记录第{self.n}/10")
        self.label_status_signal.emit("已获取数据1，正在记录")
        self.count_signal.emit(self.n, self.m)

    def _save_trials_file(self, save_dir, label, trials):
        if not os.path.isdir(save_dir):
            raise FileNotFoundError(f"保存目录不存在：{save_dir}")
        if not os.access(save_dir, os.W_OK):
            raise PermissionError(f"保存目录无写入权限：{save_dir}")

        existing_files = [
            f for f in os.listdir(save_dir)
            if f.startswith(f"data_{label}_{self.subject}_for_offline_") and f.endswith(".mat")
        ]
        actual_run_id = len(existing_files) + 1

        filepath = os.path.join(
            save_dir,
            f"data_{label}_{self.subject}_for_offline_{actual_run_id}.mat"
        )

        dataset = np.array(trials)
        savemat(filepath, {"dataset": dataset})
        self.log_signal.emit(f"已保存：{filepath}")

    def _display_loop(self):
        while self._running:
            with self._lock:
                display_array = np.array([list(buf) for buf in self.display_buffers], dtype=np.float64)
            self.data_signal.emit(display_array)
            time.sleep(self._display_interval)

    def _stats_loop(self):
        while self._running:
            now = time.time()
            with self._lock:
                while self._frame_timestamps and now - self._frame_timestamps[0] > 2.0:
                    self._frame_timestamps.popleft()

                if len(self._frame_timestamps) >= 2:
                    duration = self._frame_timestamps[-1] - self._frame_timestamps[0]
                    freq = (len(self._frame_timestamps) - 1) / duration if duration > 0 else 0.0
                else:
                    freq = 0.0

            self.freq_signal.emit(freq)
            time.sleep(self._stats_interval)

    def _save_loop(self):
        """
        后台保存线程：
        采集线程只负责把满10段的数据块丢进队列，这里再真正写盘。
        """
        while self._running or not self._save_queue.empty():
            try:
                task = self._save_queue.get(timeout=0.2)
            except Empty:
                continue

            if task is None:
                break

            save_dir, label, trials = task
            try:
                self._save_trials_file(save_dir, label, trials)
            except Exception as e:
                message = file_error_message("保存采集数据", save_dir, e)
                self.log_signal.emit(message)
                self.file_error_signal.emit(message)
            finally:
                self._save_queue.task_done()

    def run(self):
        self._running = True
        self.status_signal.emit("正在采集")

        int_data_array = [[], [], [], []]
        sample_count = 0
        start_time = time.time()
        rx_buffer = bytearray()

        try:
            save_dir = os.path.join("data_preprocessed", self.date)
            try:
                os.makedirs(save_dir, exist_ok=True)
                if not os.access(save_dir, os.W_OK):
                    raise PermissionError(f"目录无写入权限：{save_dir}")
            except Exception as e:
                message = file_error_message("创建或写入采集数据保存目录", save_dir, e)
                self.log_signal.emit(message)
                self.file_error_signal.emit(message)
                return

            self.log_signal.emit(f"正在连接采集串口：{self.port}，波特率={self.baudrate}")

            try:
                ser = serial.Serial(
                    port=self.port,
                    baudrate=self.baudrate,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    bytesize=serial.EIGHTBITS,
                    timeout=0.1
                )
            except serial.SerialException as e:
                message = serial_open_message("采集设备", e)
                self.log_signal.emit(message)
                self._emit_disconnected(message)
                return

            with self._lock:
                self._ser = ser

            self._last_valid_frame_time = time.time()
            self.log_signal.emit(f"采集设备连接成功：{self.port}")

            self._display_thread = threading.Thread(target=self._display_loop, daemon=True)
            self._stats_thread = threading.Thread(target=self._stats_loop, daemon=True)
            self._save_thread = threading.Thread(target=self._save_loop, daemon=True)

            self._display_thread.start()
            self._stats_thread.start()
            self._save_thread.start()

            while self._running:
                if time.time() - start_time >= self.receive_seconds:
                    break

                if self.real_label_1_count >= 10 and self.real_label_0_count >= 10:
                    self.log_signal.emit("已完成10次动作和10次静止记录")
                    break

                try:
                    if not ser.is_open:
                        message = "设备连接断开，请检查采集设备连接状态。"
                        self.log_signal.emit(message)
                        self._emit_disconnected(message)
                        break
                    chunk = ser.read(ser.in_waiting or 1)
                except serial.SerialException as e:
                    message = serial_read_message("采集设备", e)
                    self.log_signal.emit(message)
                    self._emit_disconnected(message)
                    break
                except Exception as e:
                    message = fatal_message("采集串口读取", e)
                    self._emit_fatal(message)
                    break

                if not chunk:
                    self._record_receive_timeout()
                    continue

                rx_buffer.extend(chunk)

                if len(rx_buffer) > 4096:
                    rx_buffer = rx_buffer[-2048:]

                while self._running:
                    idx = rx_buffer.find(FRAME_HEADER_BYTES)
                    if idx < 0:
                        if len(rx_buffer) > HEADER_LENGTH - 1:
                            self._record_frame_exception(
                                "no_header",
                                frame_no_header_message(),
                                interval=2.0,
                            )
                            rx_buffer = rx_buffer[-(HEADER_LENGTH - 1):]
                        break

                    if idx > 0:
                        del rx_buffer[:idx]

                    if len(rx_buffer) < MESSAGE_LENGTH:
                        break

                    frame = bytes(rx_buffer[:MESSAGE_LENGTH])
                    del rx_buffer[:MESSAGE_LENGTH]

                    message_hex = frame.hex()
                    ok, err, result = decode_frame_from_message_hex(message_hex)
                    if not ok:
                        self._record_frame_exception(
                            "decode_failed",
                            frame_decode_message(err),
                            interval=1.0,
                        )
                        continue

                    now = time.time()
                    self._mark_valid_frame()
                    with self._lock:
                        self._frame_timestamps.append(now)

                    electrode_1, electrode_2, electrode_3, electrode_4 = result
                    samples = [electrode_1, electrode_2, electrode_3, electrode_4]

                    with self._lock:
                        for ch in range(self.num_channels):
                            self.display_buffers[ch].append(samples[ch])

                    int_data_array[0].append(electrode_1)
                    int_data_array[1].append(electrode_2)
                    int_data_array[2].append(electrode_3)
                    int_data_array[3].append(electrode_4)
                    sample_count += 1

                    if sample_count == self.num_samples:
                        # 采集线程只做轻量判定，不做重活
                        data = np.array(int_data_array)

                        # ===== 运动标签 =====
                        if self.pending_label_1_count > 0:
                            self.pending_label_1_count -= 1
                            self.data_1_trials.append(data.copy())
                            self.real_label_1_count += 1

                            self.log_signal.emit(f"label=1 已累计 {len(self.data_1_trials)}/10")
                            self.label_status_signal.emit("已获取数据1，正在记录")

                            if len(self.data_1_trials) == 10:
                                trials_to_save = self.data_1_trials.copy()
                                self.data_1_trials = []
                                self._save_queue.put((save_dir, 1, trials_to_save))

                        # ===== 自动静止标签 =====
                        else:
                            current_time = time.time()
                            if (current_time - self.last_press_time) >= self.save_interval:
                                self.m += 1
                                if self.m > 10:
                                    self.m = 1

                                self.last_press_time = current_time
                                self.real_label_0_count += 1

                                self.log_signal.emit(f"已获取数据0，正在记录第{self.m}/10")
                                self.log_signal.emit(f"label=0 已累计 {len(self.data_0_trials) + 1}/10")
                                self.label_status_signal.emit("已获取数据0，正在记录")
                                self.count_signal.emit(self.n, self.m)

                                self.data_0_trials.append(data.copy())

                                if len(self.data_0_trials) == 10:
                                    trials_to_save = self.data_0_trials.copy()
                                    self.data_0_trials = []
                                    self._save_queue.put((save_dir, 0, trials_to_save))

                        sample_count = 0
                        int_data_array = [[], [], [], []]

        except Exception as e:
            if self._running:
                message = fatal_message("采集线程", e)
                self._emit_fatal(message)
        finally:
            self._running = False

            # 通知保存线程退出
            self._save_queue.put(None)

            if self._display_thread is not None and self._display_thread.is_alive():
                self._display_thread.join(timeout=1.0)
            if self._stats_thread is not None and self._stats_thread.is_alive():
                self._stats_thread.join(timeout=1.0)
            if self._save_thread is not None and self._save_thread.is_alive():
                self._save_thread.join(timeout=3.0)

            with self._lock:
                try:
                    if self._ser is not None and self._ser.is_open:
                        self._ser.close()
                        self.log_signal.emit("采集串口已关闭。")
                except Exception as e:
                    self.log_signal.emit(f"采集串口关闭异常：{e}")
                self._ser = None

            self.status_signal.emit("已停止")
            self.finished_signal.emit()
