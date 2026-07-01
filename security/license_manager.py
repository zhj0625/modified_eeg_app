# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import os
import platform
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional


_LICENSE_SIGNING_SECRET = "CHANGE_THIS_SECRET_BEFORE_RELEASE_2026_EEG_APP"
PRODUCT_NAME = "脑电信号处理软件V1.0"
DEFAULT_FEATURES = ["collect", "train", "online"]


@dataclass
class LicenseStatus:
    valid: bool
    mode: str
    message: str
    licensee: str = ""
    edition: str = ""
    machine_id: str = ""
    expires_at: str = ""
    features: List[str] = field(default_factory=list)
    days_remaining: Optional[int] = None

    def feature_available(self, feature: str) -> bool:
        return self.valid and feature in set(self.features)

    def brief_text(self) -> str:
        if self.valid:
            remain = "长期有效" if self.days_remaining is None else f"剩余 {self.days_remaining} 天"
            licensee = self.licensee or "未命名授权"
            return f"固定授权有效：{licensee}（{remain}）"
        if self.mode == "missing":
            return "无授权文件"
        return "授权文件损坏"


class LicenseManager:
    """
    软件版权保护/固定授权校验。

    当前版本使用固定授权文件模式：
    - 软件不会在首次启动时自动生成 license.json；
    - 必须把单独签发的 license.json 放到 config/license.json；
    - 每次启动和登录前校验产品名、机器码、到期日期、授权功能和 HMAC 签名；
    - 授权缺失或异常时停留在登录界面，禁止登录。
    """

    def __init__(self, config_dir: str = "config"):
        self.config_dir = os.path.abspath(config_dir)
        self.license_path = os.path.join(self.config_dir, "license.json")
        os.makedirs(self.config_dir, exist_ok=True)

    @staticmethod
    def current_machine_id() -> str:
        raw = "|".join([
            platform.system(),
            platform.node(),
            platform.machine(),
            hex(uuid.getnode()),
        ])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    @staticmethod
    def _canonical_payload(payload: Dict) -> bytes:
        payload_without_signature = {k: v for k, v in payload.items() if k != "signature"}
        return json.dumps(
            payload_without_signature,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    @classmethod
    def sign_payload(cls, payload: Dict) -> str:
        return hmac.new(
            _LICENSE_SIGNING_SECRET.encode("utf-8"),
            cls._canonical_payload(payload),
            hashlib.sha256,
        ).hexdigest()

    @classmethod
    def build_license(
        cls,
        licensee: str,
        edition: str,
        machine_id: str,
        expires_at: str,
        features: List[str],
    ) -> Dict:
        payload = {
            "product": PRODUCT_NAME,
            "licensee": licensee,
            "edition": edition,
            "machine_id": machine_id,
            "issued_at": date.today().isoformat(),
            "expires_at": expires_at,
            "features": sorted(set(features)),
        }
        payload["signature"] = cls.sign_payload(payload)
        return payload

    def ensure_local_license(self) -> None:
        return

    def read_license(self) -> Optional[Dict]:
        if not os.path.exists(self.license_path):
            return None
        with open(self.license_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def write_license(self, payload: Dict) -> None:
        payload = dict(payload)
        payload["signature"] = self.sign_payload(payload)
        os.makedirs(self.config_dir, exist_ok=True)
        tmp_path = self.license_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.license_path)

    def verify(self) -> LicenseStatus:
        try:
            payload = self.read_license()
        except Exception:
            return LicenseStatus(False, "invalid", "授权文件损坏。")

        if payload is None:
            return LicenseStatus(False, "missing", "无授权文件。")

        if payload.get("product") != PRODUCT_NAME:
            return LicenseStatus(False, "invalid", "授权文件损坏。")

        expected_signature = self.sign_payload(payload)
        actual_signature = payload.get("signature", "")
        if not hmac.compare_digest(expected_signature, actual_signature):
            return LicenseStatus(False, "invalid", "授权文件损坏。")

        licensed_machine = payload.get("machine_id", "")
        current_machine = self.current_machine_id()
        if licensed_machine not in ("ANY", current_machine):
            return LicenseStatus(
                False,
                "invalid",
                "授权文件损坏。",
                machine_id=licensed_machine,
            )

        features = list(payload.get("features", []))
        if not features:
            return LicenseStatus(False, "invalid", "授权文件损坏。")

        expires_at = payload.get("expires_at", "")
        days_remaining = None
        if expires_at and expires_at.upper() != "NEVER":
            try:
                expiry_date = datetime.strptime(expires_at, "%Y-%m-%d").date()
            except ValueError:
                return LicenseStatus(False, "invalid", "授权文件损坏。")
            days_remaining = (expiry_date - date.today()).days
            if days_remaining < 0:
                return LicenseStatus(False, "invalid", "授权文件损坏。", expires_at=expires_at)

        return LicenseStatus(
            valid=True,
            mode="licensed",
            message="固定授权校验通过。",
            licensee=payload.get("licensee", ""),
            edition=payload.get("edition", "standard"),
            machine_id=licensed_machine,
            expires_at=expires_at,
            features=features,
            days_remaining=days_remaining,
        )

    def status_detail_text(self) -> str:
        status = self.verify()
        current_machine = self.current_machine_id()
        lines = [
            f"产品名称：{PRODUCT_NAME}",
            f"当前机器码：{current_machine}",
            f"授权文件：{self.license_path}",
            f"授权模式：固定授权文件",
            f"授权状态：{'有效' if status.valid else '无效'}",
            f"说明：{status.message}",
        ]
        if status.valid:
            lines.extend([
                f"授权主体：{status.licensee}",
                f"版本：{status.edition}",
                f"授权机器码：{status.machine_id}",
                f"到期时间：{status.expires_at or '未设置'}",
                f"授权功能：{', '.join(status.features) if status.features else '无'}",
            ])
        return "\n".join(lines)
