# -*- coding: utf-8 -*-
import json
import os
import stat
from datetime import datetime
from typing import Any, Dict, List, Optional


ACTION_LABELS = {
    "login": "用户登录",
    "logout": "用户退出登录",
    "cancel_logout": "取消退出登录",
    "open_main_window": "打开主窗口",
    "close_main_window": "关闭主窗口",
    "close_main_window_for_logout": "退出登录并关闭主窗口",
    "enter_feature": "进入功能模块",
    "permission_denied": "权限拒绝",
    "open_user_manage": "打开用户管理",
    "open_audit_log": "查看日志",
    "refresh_audit_log": "回读日志",
    "cleanup_collect_page_exception": "采集页面清理异常",
    "cleanup_online_page_exception": "在线控制页面清理异常",
    "refresh_users": "刷新用户列表",
    "create_user": "新增用户",
    "change_role": "修改用户类型",
    "reset_password": "修改密码",
    "change_password": "修改密码",
    "change_password_by_admin": "管理员修改用户密码",
    "toggle_user_enabled": "启用或禁用用户登录",
    "toggle_user_enabled_cancelled": "取消启用或禁用用户登录",
    "collect_page_log": "采集运行日志",
    "online_page_log": "在线控制运行日志",
    "train_page_log": "训练运行日志",
    "start_collect": "开始采集数据",
    "start_collect_failed": "开始采集失败",
    "stop_collect": "停止采集数据",
    "mark_motion_label": "记录运动标签",
    "cancel_leave_collect_page": "取消退出采集页面",
    "leave_collect_page": "退出采集页面",
    "collect_device_disconnected": "采集设备连接断开",
    "collect_file_error": "采集文件异常",
    "choose_model_file": "选择模型文件",
    "start_online": "开始在线控制",
    "start_online_failed": "开始在线控制失败",
    "stop_online": "停止在线控制",
    "cancel_leave_online_page": "取消退出在线控制页面",
    "leave_online_page": "退出在线控制页面",
    "online_device_disconnected": "在线控制设备连接断开",
    "online_file_error": "在线控制文件异常",
    "start_train": "开始模型训练",
    "train_file_error": "训练文件异常",
}

DETAIL_KEY_LABELS = {
    "message": "内容",
    "reason": "原因",
    "error": "错误",
    "feature": "功能",
    "role": "用户类型",
    "target": "目标用户",
    "enabled": "启用状态",
    "path": "路径",
    "date": "日期",
    "port": "采集串口",
    "ctrl_port": "刺激串口",
    "baudrate": "波特率",
    "model_path": "模型文件",
}

FEATURE_LABELS = {
    "collect": "采集数据",
    "train": "数据分类/模型训练",
    "online": "在线控制",
    "user_manage": "用户管理",
    "view_audit": "查看日志",
}

ROLE_LABELS = {
    "admin": "管理员",
    "researcher": "科研用户",
    "operator": "操作员",
}


class AuditLogger:
    """本地 JSONL 审计日志，记录登录、权限、页面访问、用户管理、设备连接、运行日志和异常。"""

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = os.path.abspath(log_dir)
        os.makedirs(self.log_dir, exist_ok=True)

    def _path(self) -> str:
        day = datetime.now().strftime("%Y%m%d")
        return os.path.join(self.log_dir, f"audit_{day}.jsonl")

    def _path_by_date(self, date_text: str) -> str:
        clean = str(date_text).replace("-", "").strip()
        return os.path.join(self.log_dir, f"audit_{clean}.jsonl")

    @staticmethod
    def _set_writable(path: str) -> None:
        try:
            if os.path.exists(path):
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        except Exception:
            pass

    @staticmethod
    def _set_readonly(path: str) -> None:
        try:
            if os.path.exists(path):
                os.chmod(path, stat.S_IREAD)
        except Exception:
            pass

    def log(self, action: str, username: str = "", success: bool = True, detail: Optional[Dict[str, Any]] = None) -> None:
        record = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "action": action,
            "username": username,
            "success": bool(success),
            "detail": detail or {},
        }
        path = self._path()
        self._set_writable(path)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        self._set_readonly(path)

    def list_log_files(self) -> List[str]:
        if not os.path.isdir(self.log_dir):
            return []
        files = []
        for name in sorted(os.listdir(self.log_dir), reverse=True):
            if name.startswith("audit_") and name.endswith(".jsonl"):
                files.append(os.path.join(self.log_dir, name))
        return files

    def list_log_dates(self) -> List[str]:
        dates = []
        for path in self.list_log_files():
            name = os.path.basename(path)
            day = name.replace("audit_", "").replace(".jsonl", "")
            if len(day) == 8 and day.isdigit():
                dates.append(f"{day[0:4]}-{day[4:6]}-{day[6:8]}")
        return dates

    @staticmethod
    def _format_detail_value(key: str, value: Any) -> str:
        if key == "feature":
            return FEATURE_LABELS.get(str(value), str(value))
        if key == "role":
            return ROLE_LABELS.get(str(value), str(value))
        if key == "enabled":
            return "启用" if bool(value) else "禁用"
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return str(value)

    @classmethod
    def _format_detail(cls, detail: Dict[str, Any]) -> str:
        if not detail:
            return ""
        parts = []
        for key, value in detail.items():
            label = DETAIL_KEY_LABELS.get(key, key)
            parts.append(f"{label}：{cls._format_detail_value(key, value)}")
        return "；".join(parts)

    @classmethod
    def _format_record_cn(cls, record: Dict[str, Any], source_name: str = "") -> str:
        time_text = str(record.get("time", ""))
        username = str(record.get("username", "")) or "未记录用户"
        action = str(record.get("action", ""))
        action_text = ACTION_LABELS.get(action, action or "未记录操作")
        result_text = "成功" if bool(record.get("success", False)) else "失败/异常"
        detail_text = cls._format_detail(record.get("detail", {}) or {})

        prefix = f"[{source_name}] " if source_name else ""
        line = f"{prefix}{time_text} | 用户：{username} | 操作：{action_text} | 结果：{result_text}"
        if detail_text:
            line += f" | 详情：{detail_text}"
        return line

    def _read_paths_text(self, paths: List[str], max_lines: int = 2000) -> str:
        lines: List[str] = []
        for path in paths:
            source_name = os.path.basename(path)
            try:
                if not os.path.exists(path):
                    lines.append(f"[{source_name}] 当日暂无操作日志。")
                    continue
                with open(path, "r", encoding="utf-8") as f:
                    for raw_line in f:
                        raw_line = raw_line.strip()
                        if not raw_line:
                            continue
                        try:
                            record = json.loads(raw_line)
                            lines.append(self._format_record_cn(record, source_name))
                        except Exception:
                            lines.append(f"[{source_name}] 日志解析失败：{raw_line}")
            except Exception as e:
                lines.append(f"[读取日志失败] {path}: {e}")

        if len(lines) > max_lines:
            lines = lines[-max_lines:]
        return "\n".join(lines) if lines else "暂无操作日志。"

    def read_all_text(self, max_lines: int = 2000) -> str:
        return self._read_paths_text(self.list_log_files(), max_lines=max_lines)

    def read_date_text(self, date_text: str, max_lines: int = 2000) -> str:
        return self._read_paths_text([self._path_by_date(date_text)], max_lines=max_lines)
