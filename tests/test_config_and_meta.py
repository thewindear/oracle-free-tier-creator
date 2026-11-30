"""Tests for config models, dot-path updates, metadata registry, and i18n."""

from __future__ import annotations

from pathlib import Path

import pytest

from oci_creator.config import (
    AccountConfig,
    AppConfig,
    TargetConfig,
    load_config,
    mask_secret,
    resolve_tz,
    save_config,
    set_config_by_dotpath,
)
from oci_creator.config_meta import FIELD_REGISTRY, get_field_meta
from oci_creator.i18n import ALWAYS_FREE_DOC_URL, t


def _sample_config() -> AppConfig:
    return AppConfig(
        language="zh",
        accounts=[
            AccountConfig(
                name="acc1",
                targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
            )
        ],
    )


def test_save_and_load_config_roundtrip(tmp_path: Path) -> None:
    cfg = _sample_config()
    path = tmp_path / "config.yaml"
    save_config(cfg, path)
    loaded = load_config(path)
    assert loaded.language == "zh"
    assert len(loaded.accounts) == 1
    assert loaded.accounts[0].targets[0].ocpus == 2.0


def test_set_config_by_dotpath_updates_values() -> None:
    cfg = _sample_config()
    updated = set_config_by_dotpath(cfg, "retry.interval_seconds", "75")
    assert updated.retry.interval_seconds == 75
    updated = set_config_by_dotpath(updated, "notifications.telegram.enabled", "true")
    assert updated.notifications.telegram.enabled is True
    updated = set_config_by_dotpath(updated, "language", "en")
    assert updated.language == "en"


def test_set_config_by_dotpath_rejects_unknown_key() -> None:
    cfg = _sample_config()
    with pytest.raises(KeyError):
        set_config_by_dotpath(cfg, "retry.nonexistent_field", "10")


def test_mask_secret() -> None:
    assert mask_secret("") == "(empty)"
    assert mask_secret("12345") == "****"
    assert mask_secret("1234567890abcdef") == "1234****cdef"


def test_field_meta_bilingual_descriptions() -> None:
    meta = get_field_meta("retry.interval_seconds")
    assert meta is not None
    assert "轮询" in meta.label("zh")
    assert "等待" in meta.description("zh")
    assert "wait" in meta.description("en").lower() or "polling" in meta.label("en").lower()
    assert len(FIELD_REGISTRY) >= 20


def test_i18n_contains_always_free_url() -> None:
    assert ALWAYS_FREE_DOC_URL in t("always_free_banner_body", "zh")
    assert ALWAYS_FREE_DOC_URL in t("always_free_banner_body", "en")


def test_field_meta_includes_webhook_headers_and_inline_auth() -> None:
    for key in (
        "notifications.webhook.headers",
        "account.tenancy",
        "account.user",
        "account.fingerprint",
        "account.key_file",
    ):
        meta = get_field_meta(key)
        assert meta is not None, f"Missing metadata for {key}"
        assert meta.description("zh")
        assert meta.description("en")
    assert get_field_meta("notifications.webhook.headers").sensitive is True  # type: ignore[union-attr]
    assert get_field_meta("account.fingerprint").sensitive is True  # type: ignore[union-attr]


def test_legacy_config_defaults_for_timezone_and_bot_menu(tmp_path: Path) -> None:
    legacy_yaml = """
language: zh
accounts:
  - name: acc1
    targets:
      - name: arm-2c
        shape: VM.Standard.A1.Flex
"""
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(legacy_yaml, encoding="utf-8")
    loaded = load_config(cfg_path)
    assert loaded.timezone == "local"
    assert loaded.notifications.telegram.bot_menu_enabled is True


def test_invalid_timezone_rejected_and_valid_resolved() -> None:
    cfg = _sample_config()
    updated = set_config_by_dotpath(cfg, "timezone", "Asia/Shanghai")
    assert updated.timezone == "Asia/Shanghai"
    assert str(resolve_tz("Asia/Shanghai")) == "Asia/Shanghai"
    assert resolve_tz("local") is not None

    with pytest.raises(ValueError):
        set_config_by_dotpath(cfg, "timezone", "Mars/Olympus")

    updated = set_config_by_dotpath(cfg, "notifications.telegram.bot_menu_enabled", "false")
    assert updated.notifications.telegram.bot_menu_enabled is False


def test_field_meta_includes_timezone_and_bot_menu_enabled() -> None:
    for key in (
        "timezone",
        "notifications.telegram.bot_menu_enabled",
        "notifications.telegram.allowed_chat_ids",
    ):
        meta = get_field_meta(key)
        assert meta is not None, f"Missing metadata for {key}"
        assert meta.description("zh")
        assert meta.description("en")


def test_set_config_allowed_chat_ids_comma_separated_and_clear() -> None:
    cfg = _sample_config()
    assert cfg.notifications.telegram.allowed_chat_ids == []

    updated = set_config_by_dotpath(
        cfg, "notifications.telegram.allowed_chat_ids", "111111, 222222"
    )
    assert updated.notifications.telegram.allowed_chat_ids == ["111111", "222222"]

    cleared = set_config_by_dotpath(updated, "notifications.telegram.allowed_chat_ids", "none")
    assert cleared.notifications.telegram.allowed_chat_ids == []
