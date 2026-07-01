# -*- coding: utf-8 -*-
from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QMessageBox

from gui.home_page import HomePage
from gui.collect_page import CollectPage
from gui.train_page import TrainPage
from gui.online_page import OnlinePage
from gui.user_manage_dialog import UserManageDialog
from gui.audit_log_dialog import AuditLogDialog
from security import AuthManager, AuthenticatedUser, LicenseManager, AuditLogger


APP_NAME = "脑电信号处理软件V1.0"

FEATURE_PERMISSION = {
    "collect": "collect",
    "train": "train",
    "online": "online",
}

FEATURE_NAME = {
    "collect": "采集数据",
    "train": "数据分类/模型训练",
    "online": "在线控制",
}


class MainWindow(QMainWindow):
    logout_requested = Signal()

    def __init__(
        self,
        auth_manager: AuthManager,
        current_user: AuthenticatedUser,
        license_manager: LicenseManager,
        audit_logger: AuditLogger,
    ):
        super().__init__()
        self.auth_manager = auth_manager
        self.current_user = current_user
        self.license_manager = license_manager
        self.audit_logger = audit_logger
        self._logout_in_progress = False

        self.setWindowTitle(APP_NAME)
        self.resize(1500, 950)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.home_page = HomePage()
        self.collect_page = CollectPage()
        self.train_page = TrainPage()
        self.online_page = OnlinePage()

        self.collect_page.set_audit_context(self.audit_logger, self.current_user.username)
        self.train_page.set_audit_context(self.audit_logger, self.current_user.username)
        self.online_page.set_audit_context(self.audit_logger, self.current_user.username)

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.collect_page)
        self.stack.addWidget(self.train_page)
        self.stack.addWidget(self.online_page)

        self.home_page.collect_requested.connect(self.show_collect_page)
        self.home_page.train_requested.connect(self.show_train_page)
        self.home_page.online_requested.connect(self.show_online_page)
        self.home_page.logout_requested.connect(self.request_logout)
        self.home_page.manage_users_requested.connect(self.show_user_manage_dialog)
        self.home_page.audit_log_requested.connect(self.show_audit_log_dialog)

        self.collect_page.back_requested.connect(self.show_home_page)
        self.train_page.back_requested.connect(self.show_home_page)
        self.online_page.back_requested.connect(self.show_home_page)

        self.audit_logger.log("open_main_window", self.current_user.username, True, {"role": self.current_user.role})
        self.show_home_page()

    def _cleanup_runtime_pages(self):
        try:
            self.collect_page.cleanup()
        except Exception as e:
            self.audit_logger.log("cleanup_collect_page_exception", self.current_user.username, False, {"error": str(e)})

        try:
            self.online_page.cleanup()
        except Exception as e:
            self.audit_logger.log("cleanup_online_page_exception", self.current_user.username, False, {"error": str(e)})

    def _feature_state(self, feature: str):
        permission = FEATURE_PERMISSION[feature]
        feature_name = FEATURE_NAME[feature]

        if not self.auth_manager.has_permission(self.current_user, permission):
            return False, f"无权限使用“{feature_name}”"

        license_status = self.license_manager.verify()
        if not license_status.valid:
            return False, "授权不可用"
        if not license_status.feature_available(feature):
            return False, f"授权未包含“{feature_name}”"

        return True, "可用"

    def _refresh_home_access(self):
        license_status = self.license_manager.verify()
        feature_states = {
            "collect": self._feature_state("collect"),
            "train": self._feature_state("train"),
            "online": self._feature_state("online"),
        }
        user_text = f"当前用户：{self.current_user.display_name}（{self.current_user.username} / {self.current_user.role_label}）"
        available_features = [FEATURE_NAME[key] for key, value in feature_states.items() if value[0]]
        can_manage_users = self.auth_manager.has_permission(self.current_user, "user_manage")
        can_view_audit = self.auth_manager.has_permission(self.current_user, "view_audit")
        if can_manage_users:
            available_features.append("用户管理")
        if can_view_audit:
            available_features.append("查看日志")
        permission_text = "、".join(available_features) if available_features else "无"
        license_text = license_status.brief_text()
        self.home_page.configure_access(
            user_text,
            permission_text,
            license_text,
            feature_states,
            can_manage_users,
            can_view_audit,
        )

    def _check_feature_access(self, feature: str) -> bool:
        allowed, reason = self._feature_state(feature)
        if allowed:
            self.audit_logger.log("enter_feature", self.current_user.username, True, {"feature": feature})
            return True

        self.audit_logger.log("permission_denied", self.current_user.username, False, {"feature": feature, "reason": reason})
        QMessageBox.warning(self, "无法进入功能", reason)
        self._refresh_home_access()
        return False

    def show_home_page(self):
        self._cleanup_runtime_pages()
        self._refresh_home_access()
        self.stack.setCurrentWidget(self.home_page)

    def show_collect_page(self):
        if not self._check_feature_access("collect"):
            return
        self.stack.setCurrentWidget(self.collect_page)

    def show_train_page(self):
        if not self._check_feature_access("train"):
            return
        self.stack.setCurrentWidget(self.train_page)

    def show_online_page(self):
        if not self._check_feature_access("online"):
            return
        self.stack.setCurrentWidget(self.online_page)

    def show_user_manage_dialog(self):
        if not self.auth_manager.has_permission(self.current_user, "user_manage"):
            QMessageBox.warning(self, "权限不足", "当前用户无用户管理权限。")
            self.audit_logger.log("permission_denied", self.current_user.username, False, {"feature": "user_manage"})
            return

        self.audit_logger.log("open_user_manage", self.current_user.username, True)
        dialog = UserManageDialog(self.auth_manager, self.audit_logger, self.current_user.username, self)
        dialog.exec()
        self._refresh_home_access()

    def show_audit_log_dialog(self):
        if not self.auth_manager.has_permission(self.current_user, "view_audit"):
            QMessageBox.warning(self, "权限不足", "当前用户无查看日志权限。")
            self.audit_logger.log("permission_denied", self.current_user.username, False, {"feature": "view_audit"})
            return

        self.audit_logger.log("open_audit_log", self.current_user.username, True)
        dialog = AuditLogDialog(self.audit_logger, self)
        dialog.exec()

    def show_license_info(self):
        QMessageBox.information(self, "授权与版权保护信息", self.license_manager.status_detail_text())

    def request_logout(self):
        reply = QMessageBox.question(
            self,
            "退出登录确认",
            "是否确认退出当前登录账号？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            self.audit_logger.log("cancel_logout", self.current_user.username, True)
            return

        self.audit_logger.log("logout", self.current_user.username, True)
        self._logout_in_progress = True
        self._cleanup_runtime_pages()
        self.logout_requested.emit()

    def closeEvent(self, event: QCloseEvent):
        self._cleanup_runtime_pages()
        if self._logout_in_progress:
            self.audit_logger.log("close_main_window_for_logout", self.current_user.username, True)
            event.accept()
            return

        self.audit_logger.log("close_main_window", self.current_user.username, True)
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()
