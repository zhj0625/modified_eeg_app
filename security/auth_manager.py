# -*- coding: utf-8 -*-
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from hashlib import pbkdf2_hmac
from typing import Dict, List, Optional, Set, Tuple


ROLE_DEFINITIONS = {
    "admin": {
        "label": "管理员",
        "description": "系统管理、用户管理、数据采集、模型训练、在线控制、查看日志全部权限。",
        "permissions": {
            "collect", "train", "online", "user_manage", "view_audit"
        },
    },
    "researcher": {
        "label": "科研用户",
        "description": "允许采集数据、训练模型和在线控制，不允许管理用户和查看日志。",
        "permissions": {"collect", "train", "online"},
    },
    "operator": {
        "label": "操作员",
        "description": "允许采集数据和在线控制，不允许训练模型、管理用户和查看日志。",
        "permissions": {"collect", "online"},
    },
}


PERMISSION_LABELS = {
    "collect": "采集数据",
    "train": "数据分类/模型训练",
    "online": "在线控制",
    "user_manage": "用户管理",
    "view_audit": "查看日志",
}


@dataclass(frozen=True)
class AuthenticatedUser:
    username: str
    display_name: str
    role: str
    permissions: Set[str]
    must_change_password: bool = False

    @property
    def role_label(self) -> str:
        return ROLE_DEFINITIONS.get(self.role, {}).get("label", self.role)

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions


@dataclass
class AuthResult:
    success: bool
    message: str
    user: Optional[AuthenticatedUser] = None


class AuthManager:
    """
    本地用户身份鉴别和角色权限管理。

    - 密码使用 PBKDF2-HMAC-SHA256 加盐哈希存储，不保存明文密码。
    - 连续输错达到阈值后会临时锁定账号。
    - 用户类型由 ROLE_DEFINITIONS 定义，页面访问通过 permission 字段判断。
    """

    def __init__(self, config_dir: str = "config"):
        self.config_dir = os.path.abspath(config_dir)
        self.users_path = os.path.join(self.config_dir, "users.json")
        os.makedirs(self.config_dir, exist_ok=True)
        self._ensure_users_file()

    def _ensure_users_file(self):
        if os.path.exists(self.users_path):
            return

        data = {
            "schema_version": 1,
            "password_policy": {
                "min_length": 8,
                "max_failed_attempts": 5,
                "lock_seconds": 300,
            },
            "users": [
                self._new_user_record("admin", "系统管理员", "admin", "admin123", must_change_password=False),
            ],
        }
        self._write_data(data)

    def _read_data(self) -> Dict:
        with open(self.users_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write_data(self, data: Dict):
        tmp_path = self.users_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.users_path)

    @staticmethod
    def _hash_password(password: str, salt_hex: str) -> str:
        digest = pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            200_000,
        )
        return digest.hex()

    def _new_user_record(
        self,
        username: str,
        display_name: str,
        role: str,
        password: str,
        must_change_password: bool = False,
    ) -> Dict:
        username = username.strip()
        display_name = display_name.strip() or username
        role = role.strip()
        if role not in ROLE_DEFINITIONS:
            raise ValueError(f"未知用户类型: {role}")
        salt = secrets.token_hex(16)
        return {
            "username": username,
            "display_name": display_name,
            "role": role,
            "enabled": True,
            "salt": salt,
            "password_hash": self._hash_password(password, salt),
            "failed_attempts": 0,
            "lock_until": 0,
            "must_change_password": bool(must_change_password),
            "created_at": int(time.time()),
            "updated_at": int(time.time()),
        }

    @staticmethod
    def _policy(data: Dict) -> Dict:
        return data.get("password_policy", {})

    @staticmethod
    def _find_user_record(data: Dict, username: str) -> Tuple[Optional[int], Optional[Dict]]:
        for idx, record in enumerate(data.get("users", [])):
            if record.get("username") == username:
                return idx, record
        return None, None

    def authenticate(self, username: str, password: str) -> AuthResult:
        username = username.strip()
        data = self._read_data()
        policy = self._policy(data)
        max_failed_attempts = int(policy.get("max_failed_attempts", 5))
        lock_seconds = int(policy.get("lock_seconds", 300))

        idx, record = self._find_user_record(data, username)
        if record is None:
            return AuthResult(False, "用户名或密码错误。")

        role = record.get("role", "")
        if role not in ROLE_DEFINITIONS:
            return AuthResult(False, "用户类型无效，请联系管理员。")

        now = int(time.time())
        if not record.get("enabled", True):
            return AuthResult(False, "该用户已被禁用，请联系管理员。")

        lock_until = int(record.get("lock_until", 0) or 0)
        if lock_until > now:
            remain = lock_until - now
            return AuthResult(False, f"账号已临时锁定，请 {remain} 秒后再试。")

        expected_hash = record.get("password_hash", "")
        salt = record.get("salt", "")
        actual_hash = self._hash_password(password, salt)

        if not hmac.compare_digest(expected_hash, actual_hash):
            record["failed_attempts"] = int(record.get("failed_attempts", 0) or 0) + 1
            if record["failed_attempts"] >= max_failed_attempts:
                record["lock_until"] = now + lock_seconds
                record["failed_attempts"] = 0
            record["updated_at"] = now
            data["users"][idx] = record
            self._write_data(data)
            return AuthResult(False, "用户名或密码错误。")

        record["failed_attempts"] = 0
        record["lock_until"] = 0
        record["last_login_at"] = now
        record["updated_at"] = now
        data["users"][idx] = record
        self._write_data(data)

        return AuthResult(True, "登录成功。", self._to_authenticated_user(record))

    def _to_authenticated_user(self, record: Dict) -> AuthenticatedUser:
        role = record.get("role", "operator")
        role_def = ROLE_DEFINITIONS.get(role, {"permissions": set()})
        return AuthenticatedUser(
            username=record.get("username", ""),
            display_name=record.get("display_name", record.get("username", "")),
            role=role,
            permissions=set(role_def.get("permissions", set())),
            must_change_password=bool(record.get("must_change_password", False)),
        )

    def has_permission(self, user: AuthenticatedUser, permission: str) -> bool:
        return user is not None and permission in user.permissions

    def list_users(self) -> List[Dict]:
        data = self._read_data()
        users = []
        for record in data.get("users", []):
            role = record.get("role", "")
            if role not in ROLE_DEFINITIONS:
                continue
            role_def = ROLE_DEFINITIONS[role]
            users.append({
                "username": record.get("username", ""),
                "display_name": record.get("display_name", ""),
                "role": role,
                "role_label": role_def.get("label", role),
                "enabled": bool(record.get("enabled", True)),
                "must_change_password": bool(record.get("must_change_password", False)),
                "last_login_at": record.get("last_login_at"),
                "permissions": sorted(role_def.get("permissions", set())),
            })
        return users

    def create_user(self, username: str, display_name: str, role: str, password: str) -> None:
        username = username.strip()
        if not username:
            raise ValueError("用户名不能为空。")
        self._validate_password(password)
        data = self._read_data()
        _, existing = self._find_user_record(data, username)
        if existing is not None:
            raise ValueError("用户名已存在。")
        data.setdefault("users", []).append(
            self._new_user_record(username, display_name, role, password, must_change_password=True)
        )
        self._write_data(data)

    def update_user(self, username: str, display_name: Optional[str] = None, role: Optional[str] = None, enabled: Optional[bool] = None) -> None:
        data = self._read_data()
        idx, record = self._find_user_record(data, username)
        if record is None:
            raise ValueError("用户不存在。")
        if display_name is not None:
            record["display_name"] = display_name.strip() or username
        if role is not None:
            role = role.strip()
            if role not in ROLE_DEFINITIONS:
                raise ValueError(f"未知用户类型: {role}")
            record["role"] = role
        if enabled is not None:
            record["enabled"] = bool(enabled)
        record["updated_at"] = int(time.time())
        data["users"][idx] = record
        self._write_data(data)

    def reset_password(self, username: str, new_password: str, must_change_password: bool = True) -> None:
        self._validate_password(new_password)
        data = self._read_data()
        idx, record = self._find_user_record(data, username)
        if record is None:
            raise ValueError("用户不存在。")
        salt = secrets.token_hex(16)
        record["salt"] = salt
        record["password_hash"] = self._hash_password(new_password, salt)
        record["failed_attempts"] = 0
        record["lock_until"] = 0
        record["must_change_password"] = bool(must_change_password)
        record["updated_at"] = int(time.time())
        data["users"][idx] = record
        self._write_data(data)

    def change_password(self, username: str, old_password: str, new_password: str) -> None:
        result = self.authenticate(username, old_password)
        if not result.success:
            raise ValueError("原密码不正确。")
        self.reset_password(username, new_password, must_change_password=False)

    def _validate_password(self, password: str) -> None:
        data = self._read_data()
        min_length = int(self._policy(data).get("min_length", 8))
        if len(password) < min_length:
            raise ValueError(f"密码长度不能少于 {min_length} 位。")

    def role_options(self) -> List[Tuple[str, str]]:
        return [(key, value["label"]) for key, value in ROLE_DEFINITIONS.items()]

    def describe_permissions(self, user: AuthenticatedUser) -> str:
        labels = [PERMISSION_LABELS.get(p, p) for p in sorted(user.permissions)]
        return "、".join(labels) if labels else "无功能权限"
