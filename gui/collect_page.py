# -*- coding: utf-8 -*-
import os
import numpy as np
import pyqtgraph as pg
from serial.tools import list_ports

from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextEdit,
    QGridLayout, QGroupBox, QMessageBox, QComboBox
)

from core.collect_worker import CollectWorker
from core.legacy_based_utils import COMMON_BAUDRATES


class CollectPage(QWidget):
    back_requested = Signal()

    def __init__(self):
        super().__init__()
        self.worker = None
        self.num_channels = 4
        self.num_points = 250
        self.audit_logger = None
        self.audit_username = ""
        self._disconnect_popup_shown = False

        self.space_shortcut = QShortcut(QKeySequence("Space"), self)
        self.space_shortcut.activated.connect(self.handle_space_shortcut)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        top_bar = QHBoxLayout()
        self.back_btn = QPushButton("返回主页")
        self.back_btn.clicked.connect(self.handle_back)

        page_title = QLabel("采集数据")
        page_title.setStyleSheet("font-size: 24px; font-weight: bold;")

        top_bar.addWidget(self.back_btn)
        top_bar.addStretch()
        top_bar.addWidget(page_title)
        top_bar.addStretch()
        main_layout.addLayout(top_bar)

        content_layout = QHBoxLayout()
        left_layout = QVBoxLayout()
        right_layout = QVBoxLayout()

        param_box = QGroupBox("采集参数")
        param_layout = QGridLayout(param_box)

        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)

        self.scan_btn = QPushButton("扫描串口")
        self.scan_btn.clicked.connect(self.scan_ports)

        self.baud_combo = QComboBox()
        self.baud_combo.setEditable(True)
        self.baud_combo.addItems(COMMON_BAUDRATES)
        self.baud_combo.setCurrentText("115200")

        self.subject_combo = QComboBox()
        self.subject_combo.setEditable(True)
        self.subject_combo.addItems(["test"])

        self.date_combo = QComboBox()
        self.date_combo.setEditable(True)
        self.date_combo.addItems(["20250101"])

        self.run_combo = QComboBox()
        self.run_combo.setEditable(True)
        self.run_combo.addItems(["1"])

        self.start_btn = QPushButton("开始采集")
        self.stop_btn = QPushButton("停止采集")
        self.motion_btn = QPushButton("采集运动数据（空格快捷键）")

        self.start_btn.clicked.connect(self.start_collect)
        self.stop_btn.clicked.connect(self.stop_collect)
        self.motion_btn.clicked.connect(self.mark_motion)

        param_layout.addWidget(QLabel("串口号"), 0, 0)
        param_layout.addWidget(self.port_combo, 0, 1)
        param_layout.addWidget(self.scan_btn, 0, 2)

        param_layout.addWidget(QLabel("波特率"), 1, 0)
        param_layout.addWidget(self.baud_combo, 1, 1, 1, 2)

        param_layout.addWidget(QLabel("被试"), 2, 0)
        param_layout.addWidget(self.subject_combo, 2, 1, 1, 2)

        param_layout.addWidget(QLabel("日期"), 3, 0)
        param_layout.addWidget(self.date_combo, 3, 1, 1, 2)

        param_layout.addWidget(QLabel("Run"), 4, 0)
        param_layout.addWidget(self.run_combo, 4, 1, 1, 2)

        param_layout.addWidget(self.start_btn, 5, 0, 1, 3)
        param_layout.addWidget(self.stop_btn, 6, 0, 1, 3)
        param_layout.addWidget(self.motion_btn, 7, 0, 1, 3)

        status_box = QGroupBox("当前状态")
        status_layout = QVBoxLayout(status_box)

        self.status_label = QLabel("未开始")
        self.label_status = QLabel("未显示静止/运动")
        self.logic_label = QLabel("逻辑：空格触发下一段记为1；超时未按触发0；0和1各累计10段后各自保存。")
        self.n_count_label = QLabel("空格计数 n：0/10")
        self.m_count_label = QLabel("自动计数 m：0/10")
        self.freq_label = QLabel("实时频率：0.00 Hz")
        self.save_dir_label = QLabel(f"保存目录：{os.path.abspath('data_preprocessed')}")

        status_layout.addWidget(self.status_label)
        status_layout.addWidget(self.label_status)
        status_layout.addWidget(self.logic_label)
        status_layout.addWidget(self.n_count_label)
        status_layout.addWidget(self.m_count_label)
        status_layout.addWidget(self.freq_label)
        status_layout.addWidget(self.save_dir_label)

        log_box = QGroupBox("运行日志")
        log_layout = QVBoxLayout(log_box)
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        log_layout.addWidget(self.log_edit)

        left_layout.addWidget(param_box)
        left_layout.addWidget(status_box)
        left_layout.addWidget(log_box)

        wave_box = QGroupBox("实时脑电时域图")
        wave_layout = QVBoxLayout(wave_box)

        self.plot_widget = pg.GraphicsLayoutWidget()
        self.plot_widget.setBackground("w")
        self.plot_widget.ci.layout.setContentsMargins(0, 0, 0, 0)
        self.plot_widget.ci.layout.setSpacing(4)

        self.plots = []
        self.curves = []

        for i in range(self.num_channels):
            p = self.plot_widget.addPlot(row=i, col=0)
            p.showGrid(x=True, y=True, alpha=0.25)
            p.setLabel("left", f"Ch{i+1}")
            p.setLabel("bottom", "Samples")
            p.setXRange(0, self.num_points - 1, padding=0)
            p.enableAutoRange(axis="y", enable=True)
            curve = p.plot(pen=pg.mkPen(width=1.5))
            self.plots.append(p)
            self.curves.append(curve)

        wave_layout.addWidget(self.plot_widget)
        right_layout.addWidget(wave_box)

        content_layout.addLayout(left_layout, 1)
        content_layout.addLayout(right_layout, 2)
        main_layout.addLayout(content_layout)

        self.scan_ports()

    def set_audit_context(self, audit_logger, username: str):
        self.audit_logger = audit_logger
        self.audit_username = username

    def _audit(self, action: str, success: bool = True, detail=None):
        if self.audit_logger is not None:
            self.audit_logger.log(action, self.audit_username, success, detail or {})

    def is_running(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def scan_ports(self):
        current = self.port_combo.currentText().strip()
        self.port_combo.clear()
        ports = [p.device for p in list_ports.comports()]
        self.port_combo.addItems(ports)
        if current:
            if current not in ports:
                self.port_combo.addItem(current)
            self.port_combo.setCurrentText(current)
        elif ports:
            self.port_combo.setCurrentIndex(0)
        self.append_log(f"扫描到串口: {ports if ports else '无'}")

    def append_log(self, text: str):
        self.log_edit.append(text)
        self._audit("collect_page_log", True, {"message": text})

    def start_collect(self):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "提示", "采集线程已在运行。")
            return

        port = self.port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "提示", "请选择采集串口。")
            self._audit("start_collect_failed", False, {"reason": "采集串口为空"})
            return

        self._disconnect_popup_shown = False
        self.append_log("开始检测采集设备连接状态...")

        self.worker = CollectWorker(
            port=port,
            baudrate=int(self.baud_combo.currentText().strip()),
            subject=self.subject_combo.currentText().strip(),
            run_id=self.run_combo.currentText().strip(),
            date=self.date_combo.currentText().strip(),
            receive_seconds=60.0,
        )
        self.worker.log_signal.connect(self.append_log)
        self.worker.data_signal.connect(self.update_waveform)
        self.worker.status_signal.connect(self.update_status)
        self.worker.label_status_signal.connect(self.update_label_status)
        self.worker.count_signal.connect(self.update_counts)
        self.worker.freq_signal.connect(self.update_freq)
        self.worker.disconnected_signal.connect(self.on_device_disconnected)
        self.worker.file_error_signal.connect(self.on_file_error)
        self.worker.fatal_error_signal.connect(self.on_fatal_error)
        self.worker.receive_warning_signal.connect(self.on_receive_warning)
        self.worker.finished_signal.connect(self.on_worker_finished)
        self.worker.start()

        self.status_label.setText("正在采集")
        self._audit("start_collect", True, {"port": port, "baudrate": self.baud_combo.currentText().strip()})

    def stop_collect(self):
        if self.worker is not None:
            if self.worker.isRunning():
                self.append_log("正在停止采集...")
                self.worker.stop()
                self.worker.wait(5000)
            self.worker.deleteLater()
            self.worker = None

        self.status_label.setText("已停止")
        self._audit("stop_collect", True)

    def mark_motion(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_motion_label()
            self._audit("mark_motion_label", True)
        else:
            self.append_log("当前未开始采集，无法记录运动标签。")

    def handle_space_shortcut(self):
        self.mark_motion()

    def handle_back(self):
        if self.is_running():
            ret = QMessageBox.question(
                self,
                "退出确认",
                "正在采集数据，退出当前界面会导致未保存的数据丢失，是否确认退出",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ret != QMessageBox.Yes:
                self._audit("cancel_leave_collect_page", True)
                return
        self.stop_collect()
        self._audit("leave_collect_page", True)
        self.back_requested.emit()

    def update_waveform(self, data: np.ndarray):
        x = np.arange(data.shape[1])
        for i in range(min(len(self.curves), data.shape[0])):
            self.curves[i].setData(x, data[i])
            self.plots[i].setXRange(0, data.shape[1] - 1, padding=0)
            self.plots[i].enableAutoRange(axis="y", enable=True)

    def update_status(self, text: str):
        self.status_label.setText(text)

    def update_label_status(self, text: str):
        self.label_status.setText(text)

    def update_counts(self, n_count: int, m_count: int):
        self.n_count_label.setText(f"空格计数 n：{n_count}/10")
        self.m_count_label.setText(f"自动计数 m：{m_count}/10")

    def update_freq(self, freq: float):
        self.freq_label.setText(f"实时频率：{freq:.2f} Hz")

    def on_device_disconnected(self, text: str = "设备连接断开"):
        # 串口断开：立即弹窗，只弹一次，并停止采集。
        message = text or "设备连接断开"
        self.append_log(message)
        self._audit("collect_device_disconnected", False, {"message": message})
        if not self._disconnect_popup_shown:
            self._disconnect_popup_shown = True
            QMessageBox.warning(self, "设备连接断开", message)
        self.stop_collect()

    def on_file_error(self, text: str):
        # 文件异常：立即弹窗，明确文件路径和原因。
        self.append_log(text)
        self._audit("collect_file_error", False, {"message": text})
        QMessageBox.critical(self, "文件异常", text)

    def on_fatal_error(self, text: str):
        # 致命异常：立即弹窗并停止当前采集功能。
        self.append_log(text)
        self._audit("collect_fatal_error", False, {"message": text})
        QMessageBox.critical(self, "致命异常", text)
        self.stop_collect()

    def on_receive_warning(self, text: str):
        # 兼容保留：数据帧异常/接收超时属于轻微异常，只显示并记录运行日志，不弹窗。
        self.append_log(text)
        self._audit("collect_receive_warning", False, {"message": text})

    def on_worker_finished(self):
        self.append_log("数据采集结束。")
        if self.worker is not None and not self.worker.isRunning():
            self.worker.deleteLater()
            self.worker = None

    def cleanup(self):
        if self.worker is not None:
            if self.worker.isRunning():
                self.worker.stop()
                self.worker.wait(5000)
            self.worker.deleteLater()
            self.worker = None
