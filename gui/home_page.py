# -*- coding: utf-8 -*-
import os
import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QHBoxLayout,
    QFrame,
    QDialog,
    QDialogButtonBox,
)


APP_NAME = "脑电信号处理软件V1.0"


# 兼容源码运行和 PyInstaller 打包运行。
# 源码运行时读取 项目根目录/assets/message.png；
# 打包后读取 PyInstaller 解压目录/assets/message.png。
def resource_path(relative_path: str) -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


class SoftwareInfoDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("软件信息")
        self.setMinimumWidth(520)
        self.resize(560, 720)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 18)
        main_layout.setSpacing(14)

        title_label = QLabel("软件信息")
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 22px; font-weight: bold;")

        info_label = QLabel(
            "产品名称：脑电信号处理软件\n"
            "型号规格：JC-SWEEG-01\n"
            "软件发布版本：V1.0\n"
            "软件完整版本：V1.0.0.0\n"
            "注册人：江苏集萃介入脑机信息技术有限公司\n"
            "住所：江苏省南通市开发区小海街道崇州大道53号紫琅创新谷10号楼4层。\n"
            "联系方式：0513-89896911\n"
            "生产企业：江苏集萃介入脑机信息技术有限公司\n"
            "生产地址：江苏省南通市开发区小海街道崇州大道53号紫琅创新谷10号楼4\n"
            "层。\n"
            "医疗器械注册证编号：/\n"
            "生产许可证编号：/\n"
            "本软件处理结果供临床参考，不具备自动诊断功能。\n"
            "其他内容详见说明书！"
        )
        info_label.setWordWrap(True)
        info_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info_label.setStyleSheet("font-size: 15px; line-height: 1.5;")

        # 将 assets/message.png 放在“软件信息”内容最底部。
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignCenter)
        image_label.setMinimumHeight(250)

        image_path = resource_path(os.path.join("assets", "message.png"))
        if os.path.exists(image_path):
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                image_label.setPixmap(
                    pixmap.scaled(
                        332,
                        263,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )
            else:
                image_label.setText("message.png 存在但加载失败")
                image_label.setStyleSheet("font-size: 13px; color: #b06000;")
        else:
            image_label.setText(f"未找到图片:\n{image_path}")
            image_label.setStyleSheet("font-size: 13px; color: #b06000;")

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        button_box.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        button_box.accepted.connect(self.accept)

        main_layout.addWidget(title_label)
        main_layout.addWidget(info_label)
        main_layout.addStretch()
        main_layout.addWidget(image_label, 0, Qt.AlignCenter)
        main_layout.addWidget(button_box)


class HomeCard(QFrame):
    def __init__(self, title: str, desc: str, button_text: str):
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        self._desc = desc
        self.setStyleSheet("""
            QFrame {
                border: 2px solid #d0d7de;
                border-radius: 18px;
                background: white;
            }
            QPushButton {
                min-height: 44px;
                font-size: 16px;
                border-radius: 10px;
                background: #2f80ed;
                color: white;
                font-weight: bold;
            }
            QPushButton:hover {
                background: #1669d8;
            }
            QPushButton:disabled {
                background: #b9c2cf;
                color: #f2f4f7;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 24px; font-weight: bold;")

        self.desc_label = QLabel(desc)
        self.desc_label.setWordWrap(True)
        self.desc_label.setAlignment(Qt.AlignCenter)
        self.desc_label.setStyleSheet("font-size: 14px; color: #444444;")

        self.state_label = QLabel("可用")
        self.state_label.setWordWrap(True)
        self.state_label.setAlignment(Qt.AlignCenter)
        self.state_label.setStyleSheet("font-size: 13px; color: #137333;")

        self.button = QPushButton(button_text)

        layout.addStretch()
        layout.addWidget(title_label)
        layout.addWidget(self.desc_label)
        layout.addWidget(self.state_label)
        layout.addStretch()
        layout.addWidget(self.button)

    def set_available(self, available: bool, reason: str = ""):
        self.button.setEnabled(available)
        if available:
            self.state_label.setText("可用")
            self.state_label.setStyleSheet("font-size: 13px; color: #137333;")
            self.desc_label.setText(self._desc)
        else:
            self.state_label.setText(reason or "当前不可用")
            self.state_label.setStyleSheet("font-size: 13px; color: #b06000;")


class HomePage(QWidget):
    collect_requested = Signal()
    train_requested = Signal()
    online_requested = Signal()
    logout_requested = Signal()
    manage_users_requested = Signal()
    audit_log_requested = Signal()

    def __init__(self):
        super().__init__()

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(30, 24, 30, 30)
        main_layout.setSpacing(18)

        top_bar = QHBoxLayout()
        self.user_label = QLabel("当前用户：未登录")
        self.user_label.setStyleSheet("font-size: 15px; color: #333333;")

        self.software_info_btn = QPushButton("软件信息")
        self.audit_log_btn = QPushButton("查看日志")
        self.manage_users_btn = QPushButton("用户管理")
        self.logout_btn = QPushButton("退出登录")
        self.software_info_btn.clicked.connect(self.show_software_info)
        self.audit_log_btn.clicked.connect(self.audit_log_requested.emit)
        self.manage_users_btn.clicked.connect(self.manage_users_requested.emit)
        self.logout_btn.clicked.connect(self.logout_requested.emit)

        top_bar.addWidget(self.user_label)
        top_bar.addStretch()
        top_bar.addWidget(self.software_info_btn)
        top_bar.addWidget(self.audit_log_btn)
        top_bar.addWidget(self.manage_users_btn)
        top_bar.addWidget(self.logout_btn)

        title = QLabel(APP_NAME)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 36px; font-weight: bold;")

        sub_title = QLabel("请选择功能模块")
        sub_title.setAlignment(Qt.AlignCenter)
        sub_title.setStyleSheet("font-size: 18px; color: #666666;")

        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.info_label.setAlignment(Qt.AlignCenter)
        self.info_label.setStyleSheet("font-size: 14px; color: #555555;")

        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(24)

        self.collect_card = HomeCard(
            "采集数据",
            "实时显示脑电时域图，采集静止/运动数据并保存。",
            "进入采集数据"
        )
        self.train_card = HomeCard(
            "数据分类",
            "选择数据目录，训练模型并显示识别准确率。",
            "进入数据分类"
        )
        self.online_card = HomeCard(
            "在线控制",
            "显示在线脑电数据，并在激活设备时点亮设备状态。",
            "进入在线控制"
        )

        self.collect_card.button.clicked.connect(self.collect_requested.emit)
        self.train_card.button.clicked.connect(self.train_requested.emit)
        self.online_card.button.clicked.connect(self.online_requested.emit)

        cards_layout.addWidget(self.collect_card)
        cards_layout.addWidget(self.train_card)
        cards_layout.addWidget(self.online_card)

        main_layout.addLayout(top_bar)
        main_layout.addStretch()
        main_layout.addWidget(title)
        main_layout.addWidget(sub_title)
        main_layout.addWidget(self.info_label)
        main_layout.addSpacing(16)
        main_layout.addLayout(cards_layout)
        main_layout.addStretch()

    def show_software_info(self):
        dialog = SoftwareInfoDialog(self)
        dialog.exec()

    def configure_access(
        self,
        user_text: str,
        permission_text: str,
        license_text: str,
        feature_states: dict,
        can_manage_users: bool,
        can_view_audit: bool,
    ):
        self.user_label.setText(user_text)
        self.info_label.setText(f"{license_text}；当前可用功能：{permission_text}")
        self.manage_users_btn.setVisible(can_manage_users)
        self.audit_log_btn.setVisible(can_view_audit)

        self.collect_card.set_available(*feature_states.get("collect", (False, "未授权")))
        self.train_card.set_available(*feature_states.get("train", (False, "未授权")))
        self.online_card.set_available(*feature_states.get("online", (False, "未授权")))