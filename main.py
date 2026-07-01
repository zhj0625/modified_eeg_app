# -*- coding: utf-8 -*-
import os
import sys

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from gui.login_dialog import LoginDialog
from gui.main_window import MainWindow
from security import AuthManager, LicenseManager, AuditLogger


APP_NAME = "脑电信号处理软件V1.0"


def runtime_base_dir() -> str:
    """
    源码运行时返回项目目录；PyInstaller 打包后返回 exe 所在目录。
    固定授权文件始终放在：程序目录/config/license.json。
    """
    if getattr(sys, "frozen", False):
        return os.path.abspath(os.path.dirname(sys.executable))
    return os.path.abspath(os.path.dirname(__file__))


class AppController(QObject):
    def __init__(self):
        super().__init__()
        base_dir = runtime_base_dir()
        self.auth_manager = AuthManager(os.path.join(base_dir, "config"))
        self.license_manager = LicenseManager(os.path.join(base_dir, "config"))
        self.audit_logger = AuditLogger(os.path.join(base_dir, "logs"))
        self.window = None

    def show_login(self):
        dialog = LoginDialog(self.auth_manager, self.license_manager, self.audit_logger)
        if dialog.exec() != LoginDialog.Accepted:
            QApplication.instance().quit()
            return
        self.show_main(dialog.current_user)

    def show_main(self, user):
        self.window = MainWindow(self.auth_manager, user, self.license_manager, self.audit_logger)
        self.window.logout_requested.connect(self.handle_logout)
        self.window.show()

    def handle_logout(self):
        if self.window is not None:
            self.window.close()
            self.window = None
        QTimer.singleShot(0, self.show_login)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(APP_NAME)
    controller = AppController()
    QTimer.singleShot(0, controller.show_login)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
