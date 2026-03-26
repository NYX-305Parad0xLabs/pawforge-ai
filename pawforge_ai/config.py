from __future__ import annotations

import os
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class RuntimeEnvironment(str, Enum):
    LOCAL = "local"
    DEV = "dev"
    STAGING = "staging"
    PREPROD = "preprod"
    PROD = "prod"


def _get_env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.lower() in ("1", "true", "yes")


def _parse_api_auth_tokens() -> Dict[str, Dict[str, str]]:
    raw = os.getenv("PAWFORGE_API_AUTH_TOKENS", "")
    tokens: Dict[str, Dict[str, str]] = {}
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry or "=" not in entry:
            continue
        descriptor, token = entry.split("=", 1)
        token = token.strip()
        descriptor = descriptor.strip()
        if not token or not descriptor:
            continue
        parts = descriptor.split(":", 1)
        role = parts[0].lower()
        subject = parts[1] if len(parts) > 1 and parts[1] else role
        if role not in ("viewer", "operator", "admin"):
            continue
        tokens[token] = {"role": role, "subject": subject}
    if not tokens:
        tokens = {
            "viewer-token": {"role": "viewer", "subject": "viewer"},
            "operator-token": {"role": "operator", "subject": "operator"},
            "admin-token": {"role": "admin", "subject": "admin"},
        }
    return tokens


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    environment: RuntimeEnvironment
    global_dry_run: bool
    outbound_kill_switch: bool
    live_mode_enabled: bool
    scheduler_enabled: bool
    readiness_blocker_threshold: int

    printify_endpoint: str
    printify_api_key: Optional[str]
    printify_shop_id: Optional[str]
    printify_blueprint_id: Optional[str]

    shopify_store_url: Optional[str]
    shopify_admin_token: Optional[str]
    shopify_api_version: str

    instagram_graph_url: str
    instagram_user_id: Optional[str]
    instagram_access_token: Optional[str]
    notification_email: Optional[str]
    notification_slack_webhook: Optional[str]
    api_auth_tokens: Dict[str, Dict[str, str]] = Field(default_factory=dict)

    _live_mode_missing_credentials_override: Callable[[], List[str]] | None = PrivateAttr(None)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "live_mode_missing_credentials":
            object.__setattr__(self, "_live_mode_missing_credentials_override", value)
            return
        super().__setattr__(name, value)

    @classmethod
    def from_env(cls) -> "AppSettings":
        env_value = os.getenv("PAWFORGE_ENVIRONMENT", RuntimeEnvironment.LOCAL.value)
        environment = RuntimeEnvironment(env_value)
        default_dry_run = environment in (RuntimeEnvironment.LOCAL, RuntimeEnvironment.DEV)
        data = {
            "environment": environment,
            "global_dry_run": _get_env_bool("GLOBAL_DRY_RUN", default_dry_run),
            "outbound_kill_switch": _get_env_bool("OUTBOUND_KILL_SWITCH", True),
            "live_mode_enabled": _get_env_bool("PAWFORGE_LIVE_MODE", False),
            "scheduler_enabled": _get_env_bool("PAWFORGE_SCHEDULER_ENABLED", True),
            "readiness_blocker_threshold": int(os.getenv("READINESS_BLOCKER_THRESHOLD", "5")),
            "printify_endpoint": os.getenv("PRINTIFY_API_URL", "https://api.printify.com/v1"),
            "printify_api_key": os.getenv("PRINTIFY_API_KEY"),
            "printify_shop_id": os.getenv("PRINTIFY_SHOP_ID"),
            "printify_blueprint_id": os.getenv("PRINTIFY_BLUEPRINT_ID"),
            "shopify_store_url": os.getenv("SHOPIFY_STORE_URL"),
            "shopify_admin_token": os.getenv("SHOPIFY_ADMIN_TOKEN"),
            "shopify_api_version": os.getenv("SHOPIFY_API_VERSION", "2024-10"),
            "instagram_graph_url": os.getenv("INSTAGRAM_GRAPH_URL", "https://graph.facebook.com"),
            "instagram_user_id": os.getenv("INSTAGRAM_USER_ID"),
            "instagram_access_token": os.getenv("INSTAGRAM_ACCESS_TOKEN"),
            "notification_email": os.getenv("NOTIFICATION_EMAIL"),
            "notification_slack_webhook": os.getenv("NOTIFICATION_SLACK_WEBHOOK"),
        }
        data["api_auth_tokens"] = _parse_api_auth_tokens()
        return cls(**data)

    def live_mode_missing_credentials(self) -> List[str]:
        override = getattr(self, "_live_mode_missing_credentials_override", None)
        if override:
            return override()
        missing = []
        if not self.printify_api_key:
            missing.append("PRINTIFY_API_KEY")
        if not self.printify_shop_id:
            missing.append("PRINTIFY_SHOP_ID")
        if not self.shopify_store_url:
            missing.append("SHOPIFY_STORE_URL")
        if not self.shopify_admin_token:
            missing.append("SHOPIFY_ADMIN_TOKEN")
        if not self.instagram_access_token:
            missing.append("INSTAGRAM_ACCESS_TOKEN")
        if not self.instagram_user_id:
            missing.append("INSTAGRAM_USER_ID")
        return missing

    def notification_ready(self) -> bool:
        return bool(self.notification_email or self.notification_slack_webhook)


settings = AppSettings.from_env()
