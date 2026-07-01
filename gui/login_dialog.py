# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QMessageBox, QFormLayout, QGroupBox
)

from security import AuthManager, AuditLogger, LicenseManager


APP_NAME = "脑电信号处理软件V1.0"


class LoginDialog(QDialog):
    def __init__(self, auth_manager: AuthManager, license_manager: LicenseManager, audit_logger: AuditLogger, parent=None):
        super().__init__(parent)
        self.auth_manager = auth_manager
        self.license_manager = license_manager
        self.audit_logger = audit_logger
        self.current_user = None

        self.setWindowTitle("登录")
        self.setMinimumWidth(430)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        title = QLabel(APP_NAME)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 26px; font-weight: bold;")

        sub_title = QLabel("登录后选择功能模块；受控功能需固定授权文件")
        sub_title.setAlignment(Qt.AlignCenter)
        sub_title.setStyleSheet("font-size: 14px; color: #666666;")

        form_box = QGroupBox("账号登录")
        form = QFormLayout(form_box)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("用户名")
        self.username_edit.setText("admin")

        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText("密码")
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.returnPressed.connect(self.handle_login)

        form.addRow("用户名", self.username_edit)
        form.addRow("密码", self.password_edit)

        status = self.license_manager.verify()
        self.license_label = QLabel(status.brief_text())
        self.license_label.setWordWrap(True)
        self.license_label.setStyleSheet(
            "font-size: 13px; color: #137333;" if status.valid else "font-size: 13px; color: #b06000;"
        )

        btn_bar = QHBoxLayout()
        self.login_btn = QPushButton("登录")
        self.cancel_btn = QPushButton("退出")
        self.login_btn.clicked.connect(self.handle_login)
        self.cancel_btn.clicked.connect(self.reject)
        btn_bar.addStretch()
        btn_bar.addWidget(self.login_btn)
        btn_bar.addWidget(self.cancel_btn)

        layout.addWidget(title)
        layout.addWidget(sub_title)
        layout.addWidget(form_box)
        layout.addWidget(self.license_label)
        layout.addLayout(btn_bar)

    def handle_login(self):
        username = self.username_edit.text().strip()

        license_status = self.license_manager.verify()
        self.license_label.setText(license_status.brief_text())
        self.license_label.setStyleSheet(
            "font-size: 13px; color: #137333;" if license_status.valid else "font-size: 13px; color: #b06000;"
        )

        if not license_status.valid:
            message = "无授权文件" if license_status.mode == "missing" else "授权文件损坏"
            self.audit_logger.log(
                "login_blocked_by_license",
                username=username,
                success=False,
                detail={"message": message, "license_status": license_status.message},
            )
            QMessageBox.critical(self, "授权异常", message)
            return

        password = self.password_edit.text()
        result = self.auth_manager.authenticate(username, password)

        self.audit_logger.log(
            "login",
            username=username,
            success=result.success,
            detail={"message": result.message},
        )

        if not result.success:
            QMessageBox.warning(self, "登录失败", result.message)
            return

        self.current_user = result.user
        self.accept()
