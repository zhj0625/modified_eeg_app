# -*- coding: utf-8 -*-
import os
import sys

import numpy as np
import pyqtgraph as pg
from serial.tools import list_ports

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QGroupBox,
    QGridLayout,
    QComboBox,
    QFileDialog,
    QMessageBox,
)

from core.online_worker import OnlineWorker
from core.legacy_based_utils import COMMON_BAUDRATES


def resource_path(relative_path: str) -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


class OnlinePage(QWidget):
    back_requested = Signal()

    def __init__(self):
        super().__init__()

        self.worker = None
        self.num_channels = 4
        self.num_points = 250
        self.audit_logger = None
        self.audit_username = ""
        self._disconnect_popup_shown = False

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        top_bar = QHBoxLayout()

        self.back_btn = QPushButton("返回主页")
        self.back_btn.clicked.connect(self.handle_back)

        title = QLabel("在线控制")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")

        top_bar.addWidget(self.back_btn)
        top_bar.addStretch()
        top_bar.addWidget(title)
        top_bar.addStretch()

        main_layout.addLayout(top_bar)

        content_layout = QHBoxLayout()
        left_layout = QVBoxLayout()
        right_layout = QVBoxLayout()

        ctrl_box = QGroupBox("控制参数")
        ctrl_layout = QGridLayout(ctrl_box)

        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)

        self.ctrl_port_combo = QComboBox()
        self.ctrl_port_combo.setEditable(True)

        self.scan_btn = QPushButton("扫描串口")
        self.scan_btn.clicked.connect(self.scan_ports)

        self.baud_combo = QComboBox()
        self.baud_combo.setEditable(True)
        self.baud_combo.addItems(COMMON_BAUDRATES)
        self.baud_combo.setCurrentText("115200")

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(
            [os.path.join("models", "rf_update_20250101_test.joblib")]
        )

        self.choose_model_btn = QPushButton("选择模型文件")
        self.choose_model_btn.clicked.connect(self.choose_model_file)

        self.start_btn = QPushButton("开始在线控制")
        self.stop_btn = QPushButton("停止在线控制")

        self.start_btn.clicked.connect(self.start_online)
        self.stop_btn.clicked.connect(self.stop_online)

        ctrl_layout.addWidget(QLabel("采集串口"), 0, 0)
        ctrl_layout.addWidget(self.port_combo, 0, 1)
        ctrl_layout.addWidget(self.scan_btn, 0, 2)

        ctrl_layout.addWidget(QLabel("刺激串口"), 1, 0)
        ctrl_layout.addWidget(self.ctrl_port_combo, 1, 1, 1, 2)

        ctrl_layout.addWidget(QLabel("波特率"), 2, 0)
        ctrl_layout.addWidget(self.baud_combo, 2, 1, 1, 2)

        ctrl_layout.addWidget(QLabel("模型文件"), 3, 0)
        ctrl_layout.addWidget(self.model_combo, 3, 1)
        ctrl_layout.addWidget(self.choose_model_btn, 3, 2)

        ctrl_layout.addWidget(self.start_btn, 4, 0, 1, 3)
        ctrl_layout.addWidget(self.stop_btn, 5, 0, 1, 3)

        wave_box = QGroupBox("脑电数据示意图")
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
            p.setLabel("left", f"Ch{i + 1}")
            p.setXRange(0, self.num_points - 1, padding=0)
            p.enableAutoRange(axis="y", enable=True)

            curve = p.plot(pen=pg.mkPen(width=1.5))

            self.plots.append(p)
            self.curves.append(curve)

        wave_layout.addWidget(self.plot_widget)

        status_box = QGroupBox("在线状态")
        status_layout = QVBoxLayout(status_box)

        self.predict_label = QLabel("当前预测结果：--")
        self.freq_label = QLabel("实时频率：0.00 Hz")
        self.device_status_label = QLabel("设备状态：未激活")

        status_layout.addWidget(self.predict_label)
        status_layout.addWidget(self.freq_label)
        status_layout.addWidget(self.device_status_label)

        log_box = QGroupBox("运行日志")
        log_layout = QVBoxLayout(log_box)

        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)

        log_layout.addWidget(self.log_edit)

        left_layout.addWidget(ctrl_box)
        left_layout.addWidget(wave_box)

        device_box = QGroupBox("设备")
        device_layout = QVBoxLayout(device_box)

        self.device_image_label = QLabel()
        self.device_image_label.setAlignment(Qt.AlignCenter)
        self.device_image_label.setMinimumSize(320, 320)
        self.device_image_label.setStyleSheet("""
            QLabel {
                border: 3px solid #999999;
                border-radius: 16px;
                background: #f0f0f0;
            }
        """)

        image_path = resource_path(os.path.join("assets", "stim_device.png"))

        if os.path.exists(image_path):
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                self.device_image_label.setPixmap(
                    pixmap.scaled(
                        280,
                        280,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation
                    )
                )
            else:
                self.device_image_label.setText("图片存在但加载失败")
        else:
            self.device_image_label.setText(f"未找到图片:\n{image_path}")

        device_layout.addWidget(self.device_image_label)

        right_layout.addWidget(device_box)
        right_layout.addWidget(status_box)
        right_layout.addWidget(log_box)

        content_layout.addLayout(left_layout, 2)
        content_layout.addLayout(right_layout, 1)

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
        ports = [p.device for p in list_ports.comports()]

        current1 = self.port_combo.currentText().strip()
        current2 = self.ctrl_port_combo.currentText().strip()

        self.port_combo.clear()
        self.ctrl_port_combo.clear()

        self.port_combo.addItems(ports)
        self.ctrl_port_combo.addItems(ports)

        if current1:
            if current1 not in ports:
                self.port_combo.addItem(current1)
            self.port_combo.setCurrentText(current1)
        elif ports:
            self.port_combo.setCurrentIndex(0)

        if current2:
            if current2 not in ports:
                self.ctrl_port_combo.addItem(current2)
            self.ctrl_port_combo.setCurrentText(current2)
        elif len(ports) > 1:
            self.ctrl_port_combo.setCurrentIndex(1)
        elif ports:
            self.ctrl_port_combo.setCurrentIndex(0)

        self.append_log(f"扫描到串口: {ports if ports else '无'}")

    def choose_model_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择模型文件",
            "models",
            "Joblib Model (*.joblib);;All Files (*)"
        )

        if path:
            if self.model_combo.findText(path) < 0:
                self.model_combo.addItem(path)

            self.model_combo.setCurrentText(path)
            self._audit("choose_model_file", True, {"path": path})

    def append_log(self, text: str):
        self.log_edit.append(text)
        self._audit("online_page_log", True, {"message": text})

    def start_online(self):
        if self.worker is not None and self.worker.isRunning():
            self.append_log("在线控制线程已在运行。")
            return

        port = self.port_combo.currentText().strip()
        ctrl_port = self.ctrl_port_combo.currentText().strip()
        model_path = self.model_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "提示", "请选择采集串口。")
            self._audit("start_online_failed", False, {"reason": "采集串口为空"})
            return
        if not ctrl_port:
            QMessageBox.warning(self, "提示", "请选择刺激串口。")
            self._audit("start_online_failed", False, {"reason": "刺激串口为空"})
            return
        if not model_path or not os.path.exists(model_path):
            message = f"文件异常：模型文件不存在，路径={model_path}"
            QMessageBox.critical(self, "文件异常", message)
            self._audit("start_online_failed", False, {"reason": message})
            return

        self._disconnect_popup_shown = False
        self.append_log("开始检测在线控制设备连接状态...")

        self.worker = OnlineWorker(
            port=port,
            ctrl_port=ctrl_port,
            baudrate=int(self.baud_combo.currentText().strip()),
            model_path=model_path,
        )

        self.worker.log_signal.connect(self.append_log)
        self.worker.data_signal.connect(self.update_waveform)
        self.worker.predict_signal.connect(self.update_predict)
        self.worker.device_signal.connect(self.update_device_status)
        self.worker.freq_signal.connect(self.update_freq)
        self.worker.disconnected_signal.connect(self.on_device_disconnected)
        self.worker.file_error_signal.connect(self.on_file_error)
        self.worker.fatal_error_signal.connect(self.on_fatal_error)
        self.worker.receive_warning_signal.connect(self.on_receive_warning)
        self.worker.finished_signal.connect(self.on_worker_finished)

        self.worker.start()

        self.append_log("开始在线控制...")
        self._audit("start_online", True, {"port": port, "ctrl_port": ctrl_port, "baudrate": self.baud_combo.currentText().strip(), "model_path": model_path})

    def stop_online(self):
        if self.worker is not None:
            if self.worker.isRunning():
                self.append_log("正在停止在线控制...")
                self.worker.stop()

                finished = self.worker.wait(6000)
                if not finished:
                    self.append_log("在线线程未在预期时间内退出。")

            if self.worker is not None and not self.worker.isRunning():
                self.worker.deleteLater()
                self.worker = None

        self.append_log("停止在线控制。")
        self.update_device_status(False)
        self._audit("stop_online", True)

    def handle_back(self):
        if self.is_running():
            ret = QMessageBox.question(
                self,
                "退出确认",
                "在线控制正在运行，退出当前界面会导致控制停止，是否确认退出",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ret != QMessageBox.Yes:
                self._audit("cancel_leave_online_page", True)
                return
        self.stop_online()
        self._audit("leave_online_page", True)
        self.back_requested.emit()

    def on_worker_finished(self):
        self.append_log("在线线程结束。")

        if self.worker is not None and not self.worker.isRunning():
            self.worker.deleteLater()
            self.worker = None

    def update_waveform(self, data: np.ndarray):
        x = np.arange(data.shape[1])

        for i in range(min(len(self.curves), data.shape[0])):
            self.curves[i].setData(x, data[i])
            self.plots[i].setXRange(0, data.shape[1] - 1, padding=0)
            self.plots[i].enableAutoRange(axis="y", enable=True)

    def update_predict(self, text: str):
        self.predict_label.setText(f"当前预测结果：{text}")

    def update_freq(self, freq: float):
        self.freq_label.setText(f"实时频率：{freq:.2f} Hz")

    def update_device_status(self, active: bool):
        if active:
            self.device_status_label.setText("设备状态：已激活")
            self.device_image_label.setStyleSheet("""
                QLabel {
                    border: 6px solid #00cc44;
                    border-radius: 16px;
                    background: #eaffea;
                }
            """)
        else:
            self.device_status_label.setText("设备状态：未激活")
            self.device_image_label.setStyleSheet("""
                QLabel {
                    border: 3px solid #999999;
                    border-radius: 16px;
                    background: #f0f0f0;
                }
            """)

    def on_device_disconnected(self, text: str = "设备连接断开"):
        # 串口断开：立即弹窗，只弹一次，并停止在线控制。
        message = text or "设备连接断开"
        self.append_log(message)
        self._audit("online_device_disconnected", False, {"message": message})
        if not self._disconnect_popup_shown:
            self._disconnect_popup_shown = True
            QMessageBox.warning(self, "设备连接断开", message)
        self.stop_online()

    def on_file_error(self, text: str):
        # 文件异常：立即弹窗，明确文件路径和原因。
        self.append_log(text)
        self._audit("online_file_error", False, {"message": text})
        QMessageBox.critical(self, "文件异常", text)

    def on_fatal_error(self, text: str):
        # 致命异常：立即弹窗并停止当前在线控制功能。
        self.append_log(text)
        self._audit("online_fatal_error", False, {"message": text})
        QMessageBox.critical(self, "致命异常", text)
        self.stop_online()

    def on_receive_warning(self, text: str):
        # 兼容保留：数据帧异常/接收超时属于轻微异常，只显示并记录运行日志，不弹窗。
        self.append_log(text)
        self._audit("online_receive_warning", False, {"message": text})

    def cleanup(self):
        if self.worker is not None:
            if self.worker.isRunning():
                self.worker.stop()
                self.worker.wait(6000)
            self.worker.deleteLater()
            self.worker = None
        self.update_device_status(False)
