"""Tests for AccountWorker round-robin scheduling, backoff, state persistence, and notifications."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import oci

from oci_creator.config import AccountConfig, AppConfig, RetryConfig, TargetConfig
from oci_creator.oci_client import ExistingUsage, LaunchResult
from oci_creator.runner import AccountWorker, compute_backoff_seconds
from oci_creator.state import StateStore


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
