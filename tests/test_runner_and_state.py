"""Tests for AccountWorker round-robin scheduling, backoff, state persistence, and notifications."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import oci

from oci_creator.config import AccountConfig, AppConfig, NotificationConfig, RetryConfig, TargetConfig, TelegramConfig
from oci_creator.oci_client import ExistingUsage, LaunchResult
from oci_creator.runner import AccountWorker, compute_backoff_seconds, run_accounts
from oci_creator.state import StateStore, format_combo_key, summarize_error_message


def test_compute_backoff_seconds_caps_at_max() -> None:
    val = compute_backoff_seconds(streak=10, base_seconds=60, max_seconds=300, jitter_seconds=0)
    assert val == 300.0


def test_worker_round_robin_and_stop_on_first_success(tmp_path: Path) -> None:
    account = AccountConfig(
        name="acc1",
        tenancy="ocid1.tenancy.1",
        user="ocid1.user.1",
        fingerprint="aa:bb",
        key_file="/tmp/key.pem",
        region="us-ashburn-1",
        targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
    )
    cfg = AppConfig(
        language="zh",
        retry=RetryConfig(interval_seconds=1, jitter_seconds=0),
        accounts=[account],
    )
    store = StateStore(tmp_path / "state.json")
    notifier = MagicMock()
    stop_event = threading.Event()
    succeeded_accounts: list[str] = []

    mock_client = MagicMock()
    mock_client.region = "us-ashburn-1"
    mock_client.read_ssh_public_key.return_value = "ssh-rsa AAAAB3..."
    mock_client.list_availability_domains.return_value = ["AD-1", "AD-2"]
    mock_client.resolve_or_create_subnet.return_value = "ocid1.subnet.1"
    mock_client.get_existing_usage.return_value = ExistingUsage()
    mock_client.resolve_image_id.return_value = "ocid1.image.1"

    cap_err = oci.exceptions.ServiceError(500, "InternalError", {}, "Out of host capacity.")
    mock_client.launch_instance.side_effect = [
        cap_err,
        LaunchResult(
            instance_id="ocid1.instance.999",
            display_name="acc1-arm-2c",
            shape="VM.Standard.A1.Flex",
            availability_domain="AD-2",
            public_ip="1.2.3.4",
        ),
    ]

    worker = AccountWorker(
        account=account,
        config=cfg,
        state_store=store,
        notifier=notifier,
        stop_event=stop_event,
        on_account_succeeded=succeeded_accounts.append,
        client_factory=lambda _acct: mock_client,
        sleep_fn=lambda _secs: False,
    )
    worker.run()

    # Verify AD rotation: 1st call AD-1, 2nd call AD-2
    calls = mock_client.launch_instance.call_args_list
    assert len(calls) == 2
    assert calls[0].kwargs["availability_domain"] == "AD-1"
    assert calls[1].kwargs["availability_domain"] == "AD-2"

    # Verify state persisted as succeeded & callback invoked & notification sent
    st = store.get_account("acc1")
    assert st.status == "succeeded"
    assert st.created_instance is not None
    assert st.created_instance.public_ip == "1.2.3.4"
    assert succeeded_accounts == ["acc1"]
    notifier.send.assert_called_once()


def test_worker_stops_on_auth_error(tmp_path: Path) -> None:
    account = AccountConfig(
        name="acc-auth",
        tenancy="ocid1.tenancy.1",
        user="ocid1.user.1",
        fingerprint="aa:bb",
        key_file="/tmp/key.pem",
        region="ap-tokyo-1",
        targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
    )
    cfg = AppConfig(accounts=[account])
    store = StateStore(tmp_path / "state.json")
    notifier = MagicMock()

    mock_client = MagicMock()
    mock_client.region = "ap-tokyo-1"
    mock_client.read_ssh_public_key.return_value = "ssh-rsa AAAAB3..."
    mock_client.list_availability_domains.return_value = ["AD-1"]
    mock_client.resolve_or_create_subnet.return_value = "ocid1.subnet.1"
    mock_client.get_existing_usage.return_value = ExistingUsage()
    mock_client.resolve_image_id.return_value = "ocid1.image.1"
    mock_client.launch_instance.side_effect = oci.exceptions.ServiceError(
        401, "NotAuthenticated", {}, "Auth failed"
    )

    worker = AccountWorker(
        account=account,
        config=cfg,
        state_store=store,
        notifier=notifier,
        stop_event=threading.Event(),
        client_factory=lambda _acct: mock_client,
        sleep_fn=lambda _secs: False,
    )
    worker.run()

    st = store.get_account("acc-auth")
    assert st.status == "stopped_error"
    notifier.send.assert_called_once()


def test_state_legacy_compatibility_and_combo_key(tmp_path: Path) -> None:
    legacy_path = tmp_path / "state.json"
    legacy_path.write_text(
        json.dumps(
            {
                "accounts": {
                    "us-01": {
                        "status": "idle",
                        "attempts": 20,
                        "last_attempt_at": "2026-11-29T18:15:13+00:00",
                        "last_error": "Out of host capacity.",
                        "created_instance": None,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    store = StateStore(legacy_path)
    acct = store.get_account("us-01")
    assert acct.attempts == 20
    assert acct.combo_stats == {}
    assert acct.success_logs == []
    assert acct.error_logs == []

    arm = TargetConfig(name="arm", shape="VM.Standard.A1.Flex", ocpus=2.0, memory_in_gbs=12.0)
    amd = TargetConfig(name="amd", shape="VM.Standard.E2.1.Micro", ocpus=None, memory_in_gbs=None)
    assert format_combo_key("us-01", arm, "Uocm:US-PHOENIX-1-AD-1") == "us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1"
    assert format_combo_key("us-01", amd, "AD-2") == "us-01 | VM.Standard.E2.1.Micro @ AD-2"


def test_state_timezone_daily_split_and_30_day_pruning(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    combo = "us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1"
    base_utc = datetime(2026, 11, 1, 16, 30, tzinfo=timezone.utc)  # 2026-11-02 00:30 in Asia/Shanghai

    store.record_attempt("us-01", combo=combo, timezone_name="Asia/Shanghai", now=base_utc)
    for offset in range(1, 35):
        store.record_attempt(
            "us-01",
            combo=combo,
            timezone_name="Asia/Shanghai",
            now=base_utc + timedelta(days=offset),
        )

    acct = store.get_account("us-01")
    stats = acct.combo_stats[combo]
    assert stats.total == 35
    assert "2026-11-02" not in stats.daily
    assert len(stats.daily) == 30
    assert "2026-12-06" in stats.daily


def test_state_error_logs_rolling_limit_and_summary(tmp_path: Path) -> None:
    raw = "{'status': 401, 'code': 'NotAuthenticated', 'message': 'Auth failed.'}"
    assert summarize_error_message(raw) == "[401 NotAuthenticated] Auth failed."

    store = StateStore(tmp_path / "state.json")
    for idx in range(15):
        store.record_error("us-01", "transient", f"error #{idx}", combo="us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1")
    acct = store.get_account("us-01")
    assert len(acct.error_logs) == 10
    assert acct.error_logs[0].message == "error #5"
    assert acct.error_logs[-1].message == "error #14"


def test_worker_excludes_capacity_and_429_from_error_logs_and_tracks_transient_and_success(
    tmp_path: Path,
    caplog,
) -> None:
    account = AccountConfig(
        name="us-01",
        tenancy="ocid1.tenancy.1",
        user="ocid1.user.1",
        fingerprint="aa:bb",
        key_file="/tmp/key.pem",
        region="us-phoenix-1",
        targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex", ocpus=2.0, memory_in_gbs=12.0)],
    )
    cfg = AppConfig(
        language="zh",
        timezone="Asia/Shanghai",
        retry=RetryConfig(interval_seconds=1, jitter_seconds=0),
        accounts=[account],
    )
    store = StateStore(tmp_path / "state.json")
    notifier = MagicMock()

    mock_client = MagicMock()
    mock_client.region = "us-phoenix-1"
    mock_client.read_ssh_public_key.return_value = "ssh-rsa AAAAB3..."
    mock_client.list_availability_domains.return_value = ["Uocm:US-PHOENIX-1-AD-1"]
    mock_client.resolve_or_create_subnet.return_value = "ocid1.subnet.1"
    mock_client.get_existing_usage.return_value = ExistingUsage()
    mock_client.resolve_image_id.return_value = "ocid1.image.1"

    cap_err = oci.exceptions.ServiceError(500, "InternalError", {}, "Out of host capacity.")
    rate_err = oci.exceptions.ServiceError(429, "TooManyRequests", {}, "Too many requests")
    transient_err = oci.exceptions.ServiceError(503, "ServiceUnavailable", {}, "Upstream timeout")

    mock_client.launch_instance.side_effect = [
        cap_err,
        rate_err,
        transient_err,
        LaunchResult(
            instance_id="ocid1.instance.1",
            display_name="us-01-arm",
            shape="VM.Standard.A1.Flex",
            availability_domain="Uocm:US-PHOENIX-1-AD-1",
            public_ip="10.0.0.1",
        ),
    ]

    worker = AccountWorker(
        account=account,
        config=cfg,
        state_store=store,
        notifier=notifier,
        stop_event=threading.Event(),
        client_factory=lambda _acct: mock_client,
        sleep_fn=lambda _secs: False,
    )
    worker.run()

    st = store.get_account("us-01")
    combo = "us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1"
    assert st.combo_stats[combo].total == 4
    assert sum(st.combo_stats[combo].daily.values()) == 4
    assert len(st.error_logs) == 1
    assert st.error_logs[0].category == "TRANSIENT"
    assert st.error_logs[0].combo == combo
    assert len(st.success_logs) == 1
    assert st.success_logs[0].combo == combo
    assert st.success_logs[0].public_ip == "10.0.0.1"
    assert "今日第 2 次 / 总第 2 次尝试触发 429 限流" in caplog.text
    assert "今日第 3 次 / 总第 3 次尝试异常" in caplog.text


def test_run_accounts_keeps_telegram_bot_alive_until_stop_event(tmp_path: Path) -> None:
    account = AccountConfig(
        name="us-01",
        tenancy="ocid1.tenancy.1",
        user="ocid1.user.1",
        fingerprint="aa:bb",
        key_file="/tmp/key.pem",
        region="us-phoenix-1",
        targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
    )
    cfg = AppConfig(
        language="zh",
        notifications=NotificationConfig(
            telegram=TelegramConfig(
                enabled=True,
                bot_token="123:tok",
                chat_id="999",
                bot_menu_enabled=True,
            )
        ),
        accounts=[account],
    )
    cfg_path = tmp_path / "config.yaml"
    state_path = tmp_path / "state.json"
    stop_event = threading.Event()
    bot_started = threading.Event()
    bot_stopped = threading.Event()
    worker_launched = threading.Event()

    mock_client = MagicMock()
    mock_client.region = "us-phoenix-1"
    mock_client.read_ssh_public_key.return_value = "ssh-rsa AAAAB3..."
    mock_client.list_availability_domains.return_value = ["AD-1"]
    mock_client.resolve_or_create_subnet.return_value = "ocid1.subnet.1"
    mock_client.get_existing_usage.return_value = ExistingUsage()
    mock_client.resolve_image_id.return_value = "ocid1.image.1"

    def _launch(**_kwargs):
        worker_launched.set()
        return LaunchResult(
            instance_id="ocid1.instance.1",
            display_name="us-01-arm",
            shape="VM.Standard.A1.Flex",
            availability_domain="AD-1",
            public_ip="10.0.0.2",
        )

    mock_client.launch_instance.side_effect = _launch

    class _FakeBot:
        def __init__(self, **_kwargs) -> None:
            pass

        def run(self) -> None:
            bot_started.set()
            stop_event.wait(timeout=5.0)
            bot_stopped.set()

    def _trigger_stop_after_worker_and_bot() -> None:
        assert bot_started.wait(timeout=3.0)
        assert worker_launched.wait(timeout=3.0)
        # Small delay ensures worker thread finishes before stop_event is set
        threading.Event().wait(timeout=0.1)
        stop_event.set()

    stopper = threading.Thread(target=_trigger_stop_after_worker_and_bot, daemon=True)
    stopper.start()

    run_accounts(
        cfg,
        config_path=cfg_path,
        state_path=state_path,
        stop_event=stop_event,
        client_factory=lambda _acct: mock_client,
        bot_factory=lambda **kw: _FakeBot(**kw),
    )

    assert bot_started.is_set()
    assert bot_stopped.is_set()
    store_check = StateStore(state_path).get_account("us-01")
    assert store_check.status == "succeeded"
