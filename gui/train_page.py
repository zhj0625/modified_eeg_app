# -*- coding: utf-8 -*-
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QTextEdit, QFileDialog, QGroupBox, QGridLayout, QMessageBox
)

from core.train_worker import TrainWorker


class TrainPage(QWidget):
    back_requested = Signal()

    def __init__(self):
        super().__init__()
        self.worker = None
        self.audit_logger = None
        self.audit_username = ""

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        top_bar = QHBoxLayout()
        self.back_btn = QPushButton("返回主页")
        self.back_btn.clicked.connect(self.handle_back)

        title = QLabel("数据分类")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")

        top_bar.addWidget(self.back_btn)
        top_bar.addStretch()
        top_bar.addWidget(title)
        top_bar.addStretch()
        main_layout.addLayout(top_bar)

        data_box = QGroupBox("数据来源")
        data_layout = QGridLayout(data_box)

        self.data_root_combo = QComboBox()
        self.data_root_combo.setEditable(True)
        self.data_root_combo.addItems(["data_preprocessed"])

        self.browse_btn = QPushButton("选择数据根路径")
        self.browse_btn.clicked.connect(self.choose_data_root)

        self.subject_combo = QComboBox()
        self.subject_combo.setEditable(True)
        self.subject_combo.addItems(["test"])

        self.date_combo = QComboBox()
        self.date_combo.setEditable(True)
        self.date_combo.addItems(["20250101"])

        self.runs_combo = QComboBox()
        self.runs_combo.setEditable(True)
        self.runs_combo.addItems(["2"])

        self.train_btn = QPushButton("生成模型")
        self.train_btn.clicked.connect(self.start_train)

        data_layout.addWidget(QLabel("数据根路径"), 0, 0)
        data_layout.addWidget(self.data_root_combo, 0, 1)
        data_layout.addWidget(self.browse_btn, 0, 2)

        data_layout.addWidget(QLabel("被试"), 1, 0)
        data_layout.addWidget(self.subject_combo, 1, 1, 1, 2)

        data_layout.addWidget(QLabel("日期"), 2, 0)
        data_layout.addWidget(self.date_combo, 2, 1, 1, 2)

        data_layout.addWidget(QLabel("Run数"), 3, 0)
        data_layout.addWidget(self.runs_combo, 3, 1, 1, 2)

        data_layout.addWidget(self.train_btn, 4, 0, 1, 3)

        result_box = QGroupBox("模型结果")
        result_layout = QVBoxLayout(result_box)
        self.acc_label = QLabel("模型识别准确率：--")
        self.model_path_label = QLabel("模型保存路径：--")
        result_layout.addWidget(self.acc_label)
        result_layout.addWidget(self.model_path_label)

        log_box = QGroupBox("运行日志")
        log_layout = QVBoxLayout(log_box)
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        log_layout.addWidget(self.log_edit)

        main_layout.addWidget(data_box)
        main_layout.addWidget(result_box)
        main_layout.addWidget(log_box)

    def set_audit_context(self, audit_logger, username: str):
        self.audit_logger = audit_logger
        self.audit_username = username

    def _audit(self, action: str, success: bool = True, detail=None):
        if self.audit_logger is not None:
            self.audit_logger.log(action, self.audit_username, success, detail or {})

    def append_log(self, text: str):
        self.log_edit.append(text)
        self._audit("train_page_log", True, {"message": text})

    def choose_data_root(self):
        folder = QFileDialog.getExistingDirectory(self, "选择数据根路径")
        if folder:
            if self.data_root_combo.findText(folder) < 0:
                self.data_root_combo.addItem(folder)
            self.data_root_combo.setCurrentText(folder)
            self._audit("choose_data_root", True, {"path": folder})

    def start_train(self):
        if self.worker is not None and self.worker.isRunning():
            self.append_log("训练线程已在运行。")
            return

        self.log_edit.clear()
        self.append_log("开始训练模型...")

        try:
            runs = int(self.runs_combo.currentText().strip())
        except ValueError:
            QMessageBox.warning(self, "提示", "Run数必须为整数。")
            self._audit("start_train_failed", False, {"reason": "Run数无效"})
            return

        self.worker = TrainWorker(
            data_root=self.data_root_combo.currentText().strip(),
            subject=self.subject_combo.currentText().strip(),
            date=self.date_combo.currentText().strip(),
            runs=runs,
        )
        self.worker.log_signal.connect(self.append_log)
        self.worker.result_signal.connect(self.update_result)
        self.worker.error_signal.connect(self.on_train_error)
        self.worker.file_error_signal.connect(self.on_file_error)
        self.worker.fatal_error_signal.connect(self.on_fatal_error)
        self.worker.start()
        self._audit("start_train", True)

    def update_result(self, acc: float, model_path: str):
        self.acc_label.setText(f"模型识别准确率：{acc:.4f}")
        self.model_path_label.setText(f"模型保存路径：{model_path}")
        self.append_log("训练完成。")
        self._audit("train_finished", True, {"acc": acc, "model_path": model_path})

    def on_train_error(self, text: str):
        self._audit("train_error", False, {"message": text})
        # 训练普通错误只记录日志并由运行日志区域显示，不重复弹窗。

    def on_file_error(self, text: str):
        self.append_log(text)
        self._audit("train_file_error", False, {"message": text})
        QMessageBox.critical(self, "文件异常", text)

    def on_fatal_error(self, text: str):
        self.append_log(text)
        self._audit("train_fatal_error", False, {"message": text})
        QMessageBox.critical(self, "致命异常", text)

    def handle_back(self):
        self._audit("leave_train_page", True)
        self.back_requested.emit()
