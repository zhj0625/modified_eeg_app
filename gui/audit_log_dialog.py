# -*- coding: utf-8 -*-
from datetime import datetime

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)


class AuditLogDialog(QDialog):
    def __init__(self, audit_logger, parent=None):
        super().__init__(parent)
        self.audit_logger = audit_logger
        self.setWindowTitle("查看日志")
        self.resize(980, 640)

        layout = QVBoxLayout(self)

        filter_bar = QHBoxLayout()
        self.date_label = QLabel("日志日期")
        self.date_combo = QComboBox()
        self.date_combo.setEditable(False)
        self.reload_dates_btn = QPushButton("重新读取日期")
        self.read_btn = QPushButton("读取所选日期日志")
        self.refresh_btn = QPushButton("刷新当前日志")

        self.reload_dates_btn.clicked.connect(self.reload_dates)
        self.read_btn.clicked.connect(self.refresh)
        self.refresh_btn.clicked.connect(self.refresh)

        filter_bar.addWidget(self.date_label)
        filter_bar.addWidget(self.date_combo, 1)
        filter_bar.addWidget(self.reload_dates_btn)
        filter_bar.addWidget(self.read_btn)
        filter_bar.addWidget(self.refresh_btn)

        self.text_edit = QTextEdit()
        self.text_edit.setReadOnly(True)

        btn_bar = QHBoxLayout()
        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.accept)
        btn_bar.addStretch()
        btn_bar.addWidget(self.close_btn)

        layout.addLayout(filter_bar)
        layout.addWidget(self.text_edit)
        layout.addLayout(btn_bar)

        self.reload_dates()
        self.refresh()

    def reload_dates(self):
        current = self.date_combo.currentText().strip()
        dates = self.audit_logger.list_log_dates()
        today = datetime.now().strftime("%Y-%m-%d")
        if today not in dates:
            dates.insert(0, today)

        self.date_combo.clear()
        self.date_combo.addItems(dates)

        if current and current in dates:
            self.date_combo.setCurrentText(current)
        elif today in dates:
            self.date_combo.setCurrentText(today)

    def refresh(self):
        date_text = self.date_combo.currentText().strip()
        if not date_text:
            self.text_edit.setPlainText("暂无可读取的日志日期。")
            return
        self.text_edit.setPlainText(self.audit_logger.read_date_text(date_text))
