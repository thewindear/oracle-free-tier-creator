"""Pydantic configuration models, YAML persistence, and dot-path updates."""

from __future__ import annotations

import configparser
from datetime import datetime, timezone as dt_timezone, tzinfo
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_CONFIG_PATH = Path("config.yaml")
DEFAULT_STATE_PATH = Path("state.json")


class TargetConfig(BaseModel):
    """Single candidate instance specification."""

    name: str
    shape: str = "VM.Standard.A1.Flex"
    ocpus: float | None = 2.0
    memory_in_gbs: float | None = 12.0
    boot_volume_size_in_gbs: int = Field(default=100, ge=50)
    os_name: str = "Canonical Ubuntu"
    os_version: str = "22.04"
    image_id: str = "auto"

    @model_validator(mode="after")
    def _validate_flex_fields(self) -> "TargetConfig":
        if "Flex" in self.shape:
            if self.ocpus is None or self.ocpus <= 0:
                raise ValueError(f"Target '{self.name}' with Flex shape requires positive ocpus.")
            if self.memory_in_gbs is None or self.memory_in_gbs <= 0:
                raise ValueError(
                    f"Target '{self.name}' with Flex shape requires positive memory_in_gbs."
                )
        return self


class AccountConfig(BaseModel):
    """OCI account credentials, network/AD settings, and target specs."""

    name: str
    enabled: bool = True
    oci_config_file: str | None = "~/.oci/config"
    oci_profile: str | None = "DEFAULT"
    tenancy: str | None = None
    user: str | None = None
    fingerprint: str | None = None
    key_file: str | None = None
    region: str | None = None
    compartment_id: str = "auto"
    ssh_public_key_path: str = "~/.ssh/id_rsa.pub"
    subnet_id: str = "auto"
    availability_domain: str = "auto"
    targets: list[TargetConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_auth_mode(self) -> "AccountConfig":
        has_inline = all(
            [self.tenancy, self.user, self.fingerprint, self.key_file, self.region]
        )
        has_profile = bool(self.oci_config_file and self.oci_profile)
        if not has_inline and not has_profile:
            raise ValueError(
                f"Account '{self.name}' must provide either oci_config_file+oci_profile "
                "or inline tenancy/user/fingerprint/key_file/region."
            )
        return self


class RetryConfig(BaseModel):
    """Polling and adaptive rate-limit backoff settings."""

    interval_seconds: int = Field(default=45, ge=1)
    jitter_seconds: int = Field(default=15, ge=0)
    backoff_base_seconds: int = Field(default=60, ge=1)
    backoff_max_seconds: int = Field(default=900, ge=1)
    max_attempts: int = Field(default=0, ge=0)


class GuardrailConfig(BaseModel):
    """Anti-billing Always Free quota thresholds."""

    allow_paid: bool = False
    max_arm_ocpus: float = Field(default=2.0, gt=0)
    max_arm_memory_gb: float = Field(default=12.0, gt=0)
    max_boot_volume_gb: int = Field(default=200, gt=0)
    max_amd_micro_count: int = Field(default=2, ge=0)


class TelegramConfig(BaseModel):
    """Telegram Bot notification settings."""

    enabled: bool = False
    bot_token: str = ""
    chat_id: str = ""
    bot_menu_enabled: bool = True
    allowed_chat_ids: list[str] = Field(default_factory=list)


class WebhookConfig(BaseModel):
    """Generic HTTP POST Webhook notification settings."""

    enabled: bool = False
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)


class NotificationConfig(BaseModel):
    """Notification channels."""

    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    webhook: WebhookConfig = Field(default_factory=WebhookConfig)


def validate_timezone(value: str) -> str:
    """Validate that a timezone string is 'local' or a valid IANA timezone name."""
    cleaned = (value or "").strip()
    if not cleaned or cleaned.lower() == "local":
        return "local"
    try:
        ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
        raise ValueError(
            f"Invalid timezone '{value}'. Use 'local' or an IANA timezone like 'Asia/Shanghai' or 'UTC'."
        ) from exc
    return cleaned


def resolve_tz(timezone_name: str = "local") -> tzinfo:
    """Resolve 'local' or an IANA timezone name to a tzinfo object."""
    cleaned = (timezone_name or "").strip()
    if not cleaned or cleaned.lower() == "local":
        return datetime.now().astimezone().tzinfo or dt_timezone.utc
    try:
        return ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return datetime.now().astimezone().tzinfo or dt_timezone.utc


class AppConfig(BaseModel):
    """Top-level application configuration."""

    language: Literal["zh", "en"] = "zh"
    timezone: str = "local"
    retry: RetryConfig = Field(default_factory=RetryConfig)
    guardrails: GuardrailConfig = Field(default_factory=GuardrailConfig)
    notifications: NotificationConfig = Field(default_factory=NotificationConfig)
    accounts: list[AccountConfig] = Field(default_factory=list)

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, v: str) -> str:
        return validate_timezone(v)


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    """Load and validate YAML configuration from disk."""
    if not path.exists():
        raise FileNotFoundError(str(path))
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(data)


def save_config(config: AppConfig, path: Path = DEFAULT_CONFIG_PATH) -> None:
    """Persist validated configuration to YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = config.model_dump(mode="json")
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, indent=2),
        encoding="utf-8",
    )


def discover_oci_profiles(oci_config_file: str = "~/.oci/config") -> list[str]:
    """Return available profile names from an OCI CLI config file."""
    expanded = Path(oci_config_file).expanduser()
    if not expanded.exists():
        return []
    parser = configparser.ConfigParser()
    parser.read(expanded, encoding="utf-8")
    profiles = []
    if parser.defaults():
        profiles.append("DEFAULT")
    profiles.extend(parser.sections())
    return profiles


def mask_secret(value: Any) -> str:
    """Mask sensitive string values for safe terminal display."""
    text = str(value or "")
    if not text:
        return "(empty)"
    if len(text) <= 8:
        return "****"
    return f"{text[:4]}****{text[-4:]}"


def _coerce_scalar(raw: str) -> Any:
    lowered = raw.strip().lower()
    if lowered in {"true", "yes", "on"}:
        return True
    if lowered in {"false", "no", "off"}:
        return False
    if lowered in {"null", "none"}:
        return None
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def set_config_by_dotpath(config: AppConfig, dotpath: str, raw_value: str) -> AppConfig:
    """Update a scalar field on AppConfig using a dot-separated path and re-validate."""
    data = config.model_dump(mode="python")
    parts = [p for p in dotpath.split(".") if p]
    if not parts:
        raise ValueError("Config key path cannot be empty.")

    cursor: Any = data
    for part in parts[:-1]:
        if isinstance(cursor, list):
            idx = int(part)
            cursor = cursor[idx]
        elif isinstance(cursor, dict):
            if part not in cursor:
                raise KeyError(f"Unknown config path segment: {part}")
            cursor = cursor[part]
        else:
            raise KeyError(f"Cannot traverse into {part}")

    leaf = parts[-1]
    coerced = _coerce_scalar(raw_value)
    if isinstance(cursor, list):
        cursor[int(leaf)] = coerced
    elif isinstance(cursor, dict):
        if leaf not in cursor:
            raise KeyError(f"Unknown config key: {dotpath}")
        if isinstance(cursor[leaf], list):
            cleaned = raw_value.strip()
            if not cleaned or cleaned.lower() in {"none", "empty", "[]"}:
                cursor[leaf] = []
            else:
                cursor[leaf] = [item.strip() for item in cleaned.split(",") if item.strip()]
        else:
            cursor[leaf] = coerced
    else:
        raise KeyError(f"Cannot set key on non-container: {dotpath}")

    return AppConfig.model_validate(data)
