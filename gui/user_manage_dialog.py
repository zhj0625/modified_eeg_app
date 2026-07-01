# -*- coding: utf-8 -*-
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QMessageBox,
    QLineEdit,
    QComboBox,
    QFormLayout,
)

from security import AuthManager, AuditLogger, ROLE_DEFINITIONS, PERMISSION_LABELS


def ask_confirm(parent, title: str, text: str) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(title)
    box.setText(text)
    yes_btn = box.addButton("确认", QMessageBox.YesRole)
    box.addButton("取消", QMessageBox.NoRole)
    box.exec()
    return box.clickedButton() == yes_btn


class CreateUserDialog(QDialog):
    def __init__(self, auth_manager: AuthManager, parent=None):
        super().__init__(parent)
        self.auth_manager = auth_manager
        self.setWindowTitle("新增用户")
        self.setMinimumWidth(420)

        main_layout = QVBoxLayout(self)
        form = QFormLayout()

        self.username_edit = QLineEdit()
        self.display_name_edit = QLineEdit()
        self.role_combo = QComboBox()
        for key, role_def in ROLE_DEFINITIONS.items():
            self.role_combo.addItem(role_def["label"], key)

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("至少8位")

        form.addRow("用户名", self.username_edit)
        form.addRow("显示名称", self.display_name_edit)
        form.addRow("用户类型", self.role_combo)
        form.addRow("初始密码", self.password_edit)

        btn_bar = QHBoxLayout()
        self.ok_btn = QPushButton("确定")
        self.cancel_btn = QPushButton("取消")
        self.ok_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        btn_bar.addStretch()
        btn_bar.addWidget(self.ok_btn)
        btn_bar.addWidget(self.cancel_btn)

        main_layout.addLayout(form)
        main_layout.addLayout(btn_bar)

    def values(self):
        return {
            "username": self.username_edit.text().strip(),
            "display_name": self.display_name_edit.text().strip(),
            "role": self.role_combo.currentData(),
            "password": self.password_edit.text(),
        }


class ChangeRoleDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("修改用户类型")
        self.setMinimumWidth(360)

        main_layout = QVBoxLayout(self)
        form = QFormLayout()
        self.role_combo = QComboBox()
        for key, role_def in ROLE_DEFINITIONS.items():
            self.role_combo.addItem(role_def["label"], key)
        form.addRow("新的用户类型", self.role_combo)

        btn_bar = QHBoxLayout()
        self.ok_btn = QPushButton("确定")
        self.cancel_btn = QPushButton("取消")
        self.ok_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        btn_bar.addStretch()
        btn_bar.addWidget(self.ok_btn)
        btn_bar.addWidget(self.cancel_btn)

        main_layout.addLayout(form)
        main_layout.addLayout(btn_bar)

    def role(self):
        return self.role_combo.currentData()


class PasswordDialog(QDialog):
    def __init__(self, username: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("修改密码")
        self.setMinimumWidth(380)

        main_layout = QVBoxLayout(self)
        form = QFormLayout()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("请输入新密码，至少8位")
        form.addRow(f"{username} 的新密码", self.password_edit)

        btn_bar = QHBoxLayout()
        self.ok_btn = QPushButton("确定")
        self.cancel_btn = QPushButton("取消")
        self.ok_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        btn_bar.addStretch()
        btn_bar.addWidget(self.ok_btn)
        btn_bar.addWidget(self.cancel_btn)

        main_layout.addLayout(form)
        main_layout.addLayout(btn_bar)

    def password(self):
        return self.password_edit.text()


class UserManageDialog(QDialog):
    def __init__(self, auth_manager: AuthManager, audit_logger: AuditLogger, operator_username: str, parent=None):
        super().__init__(parent)
        self.auth_manager = auth_manager
        self.audit_logger = audit_logger
        self.operator_username = operator_username

        self.setWindowTitle("用户管理")
        self.resize(880, 460)

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["用户名", "显示名称", "用户类型", "权限", "启用"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        btn_bar = QHBoxLayout()
        self.refresh_btn = QPushButton("刷新")
        self.create_btn = QPushButton("新增用户")
        self.role_btn = QPushButton("修改用户类型")
        self.reset_pwd_btn = QPushButton("修改密码")
        self.enable_btn = QPushButton("启用/禁用")
        self.close_btn = QPushButton("关闭")

        self.refresh_btn.clicked.connect(self.refresh_table)
        self.create_btn.clicked.connect(self.create_user)
        self.role_btn.clicked.connect(self.change_role)
        self.reset_pwd_btn.clicked.connect(self.reset_password)
        self.enable_btn.clicked.connect(self.toggle_enabled)
        self.close_btn.clicked.connect(self.accept)

        btn_bar.addWidget(self.refresh_btn)
        btn_bar.addWidget(self.create_btn)
        btn_bar.addWidget(self.role_btn)
        btn_bar.addWidget(self.reset_pwd_btn)
        btn_bar.addWidget(self.enable_btn)
        btn_bar.addStretch()
        btn_bar.addWidget(self.close_btn)

        layout.addWidget(self.table)
        layout.addLayout(btn_bar)
        self.refresh_table()

    def _selected_username(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "提示", "请先选择一个用户。")
            return None
        return self.table.item(row, 0).text()

    @staticmethod
    def _permission_text(permission_codes):
        labels = [PERMISSION_LABELS.get(code, code) for code in permission_codes]
        return "、".join(labels) if labels else "无"

    def refresh_table(self):
        try:
            users = self.auth_manager.list_users()
            self.table.setRowCount(len(users))
            for row, user in enumerate(users):
                values = [
                    user.get("username", ""),
                    user.get("display_name", ""),
                    user.get("role_label", ""),
                    self._permission_text(user.get("permissions", [])),
                    "是" if user.get("enabled") else "否",
                ]
                for col, value in enumerate(values):
                    self.table.setItem(row, col, QTableWidgetItem(value))
            self.table.resizeColumnsToContents()
            self.audit_logger.log("refresh_users", self.operator_username, True)
        except Exception as e:
            self.audit_logger.log("refresh_users", self.operator_username, False, {"error": str(e)})
            QMessageBox.warning(self, "刷新失败", str(e))

    def create_user(self):
        dialog = CreateUserDialog(self.auth_manager, self)
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        try:
            self.auth_manager.create_user(**values)
            self.audit_logger.log("create_user", self.operator_username, True, {"target": values["username"], "role": values["role"]})
            self.refresh_table()
        except Exception as e:
            self.audit_logger.log("create_user", self.operator_username, False, {"target": values.get("username", ""), "error": str(e)})
            QMessageBox.warning(self, "新增失败", str(e))

    def change_role(self):
        username = self._selected_username()
        if not username:
            return
        if username == self.operator_username:
            QMessageBox.warning(self, "不允许操作", "不能修改当前登录账号自己的用户类型。")
            return

        dialog = ChangeRoleDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        role = dialog.role()
        try:
            self.auth_manager.update_user(username, role=role)
            self.audit_logger.log("change_role", self.operator_username, True, {"target": username, "role": role})
            self.refresh_table()
        except Exception as e:
            self.audit_logger.log("change_role", self.operator_username, False, {"target": username, "error": str(e)})
            QMessageBox.warning(self, "修改失败", str(e))

    def reset_password(self):
        username = self._selected_username()
        if not username:
            return
        dialog = PasswordDialog(username, self)
        if dialog.exec() != QDialog.Accepted:
            return
        password = dialog.password()
        try:
            self.auth_manager.reset_password(username, password, must_change_password=True)
            self.audit_logger.log("change_password_by_admin", self.operator_username, True, {"target": username})
            QMessageBox.information(self, "完成", "密码已修改。")
            self.refresh_table()
        except Exception as e:
            self.audit_logger.log("change_password_by_admin", self.operator_username, False, {"target": username, "error": str(e)})
            QMessageBox.warning(self, "修改失败", str(e))

    def toggle_enabled(self):
        username = self._selected_username()
        if not username:
            return
        if username == self.operator_username:
            QMessageBox.warning(self, "不允许操作", "不能禁用当前登录账号。")
            return
        users = {u["username"]: u for u in self.auth_manager.list_users()}
        user = users.get(username)
        if not user:
            return

        new_enabled = not user.get("enabled", True)
        action_text = "启用" if new_enabled else "禁用"
        if not ask_confirm(self, "二次确认", f"确认{action_text}用户 {username} 的登录权限？"):
            self.audit_logger.log("toggle_user_enabled_cancelled", self.operator_username, True, {"target": username})
            return

        try:
            self.auth_manager.update_user(username, enabled=new_enabled)
            self.audit_logger.log("toggle_user_enabled", self.operator_username, True, {"target": username, "enabled": new_enabled})
            self.refresh_table()
        except Exception as e:
            self.audit_logger.log("toggle_user_enabled", self.operator_username, False, {"target": username, "error": str(e)})
            QMessageBox.warning(self, "操作失败", str(e))
