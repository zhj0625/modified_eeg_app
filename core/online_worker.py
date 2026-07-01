# -*- coding: utf-8 -*-
import os
import time
import threading
import traceback
from collections import deque

import joblib
import numpy as np
import serial
from PySide6.QtCore import QThread, Signal

from core.error_messages import (
    file_error_message,
    serial_open_message,
    serial_read_message,
    serial_write_message,
    frame_no_header_message,
    frame_decode_message,
    fatal_message,
)
from core.legacy_based_utils import (
    FRAME_HEADER_BYTES,
    HEADER_LENGTH,
    MESSAGE_LENGTH,
    butterworth_filter_online,
    decode_frame_from_message_hex,
    extract_features_all_channels,
)


class StimThread(threading.Thread):
    def __init__(self, ser1, device_signal, log_signal, disconnect_notify, stop_check):
        super().__init__(daemon=True)
        self.ser1 = ser1
        self.device_signal = device_signal
        self.log_signal = log_signal
        self.disconnect_notify = disconnect_notify
        self.stop_check = stop_check

    def run(self):
        try:
            data_to_send = "1ACF0101FC1D"
            byte_data = bytes.fromhex(data_to_send)

            # 保持原逻辑：本次刺激线程开始时点亮
            self.device_signal.emit(True)
            start_time = time.time()

            # 保持原逻辑：发 1 秒
            while not self.stop_check():
                try:
                    if self.ser1 is None or not self.ser1.is_open:
                        message = "设备连接断开：刺激串口已关闭。"
                        self.log_signal.emit(message)
                        self.disconnect_notify(message)
                        break
                    self.ser1.write(byte_data)
                except serial.SerialTimeoutException as e:
                    # 发送超时属于轻微异常：只记录运行日志，不弹窗、不作为设备断开处理。
                    message = serial_write_message("电刺激设备", e)
                    self.log_signal.emit(message)
                    break
                except serial.SerialException as e:
                    message = serial_write_message("电刺激设备", e)
                    self.log_signal.emit(message)
                    self.disconnect_notify(message)
                    break
                except Exception as e:
                    message = fatal_message("电刺激发送", e)
                    self.log_signal.emit(message)
                    self.disconnect_notify(message)
                    break

                time.sleep(0.1)

                if time.time() - start_time >= 1.0:
                    break

            # 保持原逻辑：休息 3 秒
            rest_start = time.time()
            while not self.stop_check():
                time.sleep(0.05)

                if time.time() - rest_start >= 3.0:
                    break

        except Exception as e:
            self.log_signal.emit(f"刺激线程异常: {e}")

        finally:
            # 保持原逻辑：本次刺激线程结束后熄灭
            self.device_signal.emit(False)


class OnlineWorker(QThread):
    log_signal = Signal(str)
    data_signal = Signal(object)      # 原始数据滚动显示
    predict_signal = Signal(str)
    device_signal = Signal(bool)
    freq_signal = Signal(float)       # 完整有效帧/秒

    # 异常分级信号
    disconnected_signal = Signal(str)       # 串口断开：立即弹窗，只弹一次，停止在线控制
    file_error_signal = Signal(str)         # 文件异常：立即弹窗，明确路径和原因
    fatal_error_signal = Signal(str)        # 致命异常：立即弹窗，停止当前功能
    receive_warning_signal = Signal(str)    # 兼容保留：轻微接收异常只写运行日志，不触发弹窗

    finished_signal = Signal()

    def __init__(self, port: str, ctrl_port: str, baudrate: int, model_path: str):
        super().__init__()
        self.port = port
        self.ctrl_port = ctrl_port
        self.baudrate = baudrate
        self.model_path = model_path

        self._running = False
        self._stim_thread = None
        self._display_thread = None
        self._stats_thread = None
        self._lock = threading.Lock()
        self._ser = None
        self._ser1 = None
        self._disconnect_emitted = False
        self._last_receive_log_times = {}

        # 接收异常处理策略：数据帧异常和接收超时均属于轻微异常，只写运行日志和操作日志，不弹窗。
        self._last_valid_frame_time = time.time()
        self._timeout_warning_emitted = False
        self._receive_timeout_log_seconds = 5.0

        self.num_points = 250
        self.num_channels = 4

        # 在线识别仍然按当前逻辑：4-35Hz 带通
        self.lowcut = 4
        self.highcut = 35
        self.order = 4
        self.fs = 250
        self.Wn = np.array([self.lowcut, self.highcut]) / (self.fs / 2)

        # 原始数据显示缓冲区
        self.display_buffers = [
            deque([0] * self.num_points, maxlen=self.num_points)
            for _ in range(self.num_channels)
        ]

        self._display_interval = 0.02   # 50 FPS
        self._stats_interval = 0.2      # 5 Hz 更新频率显示

        # 频率统计：只记录完整有效帧时间戳
        self._frame_timestamps = deque(maxlen=2000)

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
        在线控制接收线程可能持续遇到串口超时、乱流或半帧数据；
        相同类型异常限频写入运行日志，避免日志刷屏影响实时显示。
        """
        now = time.time()
        last = float(self._last_receive_log_times.get(key, 0) or 0)
        if now - last >= interval:
            self._last_receive_log_times[key] = now
            self.log_signal.emit(message)

    def _record_frame_exception(self, key: str, message: str, interval: float = 2.0):
        """
        数据帧异常：轻微异常，只在运行日志中限频显示，不弹窗、不停止在线控制。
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
        接收超时：轻微异常，只在运行日志中限频显示，不弹窗、不停止在线控制。
        """
        now = time.time()
        elapsed = now - self._last_valid_frame_time
        self._log_receive_exception(
            "read_timeout",
            f"接收数据异常：采集串口本次读取超时，已连续 {elapsed:.1f} 秒未接收到有效数据。"
            "请检查脑电采集设备是否正在发送数据、串口选择是否正确或连接是否松动。",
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

            try:
                if self._ser1 is not None and self._ser1.is_open:
                    self._ser1.close()
            except Exception as e:
                self.log_signal.emit(f"刺激串口关闭异常：{e}")

    def _display_loop(self):
        while self._running:
            with self._lock:
                display_array = np.array(
                    [list(buf) for buf in self.display_buffers],
                    dtype=np.float64
                )

            self.data_signal.emit(display_array)
            time.sleep(self._display_interval)

    def _stats_loop(self):
        """
        频率只按最近2秒内的完整有效帧计算，
        不把刺激发送和UI事件本身算进采样率。
        """
        while self._running:
            now = time.time()

            with self._lock:
                while self._frame_timestamps and now - self._frame_timestamps[0] > 2.0:
                    self._frame_timestamps.popleft()

                if len(self._frame_timestamps) >= 2:
                    duration = self._frame_timestamps[-1] - self._frame_timestamps[0]
                    if duration > 0:
                        freq = (len(self._frame_timestamps) - 1) / duration
                    else:
                        freq = 0.0
                else:
                    freq = 0.0

            self.freq_signal.emit(freq)
            time.sleep(self._stats_interval)

    def run(self):
        self._running = True

        int_data_array = [[], [], [], []]
        sample_count = 0
        rx_buffer = bytearray()

        ser = None
        ser1 = None

        try:
            if not os.path.exists(self.model_path):
                message = f"文件异常：模型文件不存在，路径={self.model_path}"
                self.log_signal.emit(message)
                self.file_error_signal.emit(message)
                return

            try:
                rf = joblib.load(self.model_path)
            except Exception as e:
                message = file_error_message("加载模型文件", self.model_path, e)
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
            self.log_signal.emit(f"采集设备连接成功：{self.port}")

            self.log_signal.emit(f"正在连接刺激串口：{self.ctrl_port}，波特率={self.baudrate}")
            try:
                # 只在刺激串口增加 write_timeout，防止其他电脑写串口阻塞。
                # 不改变原控制协议、不改变点亮时间、不改变刺激发送流程。
                ser1 = serial.Serial(
                    port=self.ctrl_port,
                    baudrate=self.baudrate,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    bytesize=serial.EIGHTBITS,
                    timeout=0.1,
                    write_timeout=0.2
                )
            except serial.SerialException as e:
                message = serial_open_message("电刺激设备", e)
                self.log_signal.emit(message)
                self._emit_disconnected(message)
                return
            self.log_signal.emit(f"刺激设备连接成功：{self.ctrl_port}")

            with self._lock:
                self._ser = ser
                self._ser1 = ser1

            self._last_valid_frame_time = time.time()

            self._display_thread = threading.Thread(
                target=self._display_loop,
                daemon=True
            )
            self._stats_thread = threading.Thread(
                target=self._stats_loop,
                daemon=True
            )

            self._display_thread.start()
            self._stats_thread.start()

            self.log_signal.emit("-----------------------开始采集数据-------------------")

            while self._running:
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
                    message = fatal_message("在线控制采集串口读取", e)
                    self._emit_fatal(message)
                    break

                if not self._running:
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

                    # 只在完整有效帧时记时间戳
                    now = time.time()
                    self._mark_valid_frame()

                    with self._lock:
                        self._frame_timestamps.append(now)

                    electrode_1, electrode_2, electrode_3, electrode_4 = result
                    samples = [electrode_1, electrode_2, electrode_3, electrode_4]

                    # 原始数据显示
                    with self._lock:
                        for ch in range(self.num_channels):
                            self.display_buffers[ch].append(samples[ch])

                    # 250点窗口仍然保留，用于滤波和模型识别
                    int_data_array[0].append(electrode_1)
                    int_data_array[1].append(electrode_2)
                    int_data_array[2].append(electrode_3)
                    int_data_array[3].append(electrode_4)
                    sample_count += 1

                    if sample_count == self.num_points:
                        raw_data_array = np.array(int_data_array)

                        try:
                            # 在线识别继续用滤波后的数据
                            filtered_data_array = butterworth_filter_online(
                                raw_data_array,
                                self.order,
                                self.Wn
                            )

                            features = extract_features_all_channels(filtered_data_array)
                            prediction = rf.predict([features])
                        except Exception as e:
                            message = fatal_message("模型预测或特征提取", e)
                            self._emit_fatal(message)
                            self._running = False
                            break

                        if prediction == 1 or prediction[0] == 1:
                            self.predict_signal.emit("运动意图")
                            self.log_signal.emit("检测到运动意图！")

                            # 保持原逻辑：
                            # 刺激线程未运行时才启动新的刺激线程。
                            # StimThread 内部仍然是：点亮 -> 发送1秒 -> 休息3秒 -> 熄灭。
                            if self._stim_thread is None or not self._stim_thread.is_alive():
                                self._stim_thread = StimThread(
                                    ser1,
                                    self.device_signal,
                                    self.log_signal,
                                    self._emit_disconnected,
                                    lambda: not self._running
                                )
                                self._stim_thread.start()

                        else:
                            self.predict_signal.emit("静止")

                        sample_count = 0
                        int_data_array = [[], [], [], []]

        except Exception as e:
            if self._running:
                message = fatal_message("在线控制线程", e)
                self._emit_fatal(message)

        finally:
            self._running = False

            if self._stim_thread is not None and self._stim_thread.is_alive():
                self._stim_thread.join(timeout=2.0)

            if self._display_thread is not None and self._display_thread.is_alive():
                self._display_thread.join(timeout=1.0)

            if self._stats_thread is not None and self._stats_thread.is_alive():
                self._stats_thread.join(timeout=1.0)

            with self._lock:
                try:
                    if ser is not None and ser.is_open:
                        ser.close()
                        self.log_signal.emit("采集串口已关闭。")
                except Exception as e:
                    self.log_signal.emit(f"采集串口关闭异常：{e}")

                try:
                    if ser1 is not None and ser1.is_open:
                        ser1.close()
                        self.log_signal.emit("刺激串口已关闭。")
                except Exception as e:
                    self.log_signal.emit(f"刺激串口关闭异常：{e}")

                self._ser = None
                self._ser1 = None

            self.device_signal.emit(False)
            self.finished_signal.emit()
