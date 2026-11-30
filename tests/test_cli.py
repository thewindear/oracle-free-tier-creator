"""CLI smoke tests using Typer CliRunner."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from oci_creator.cli import app
from oci_creator.config import AccountConfig, AppConfig, TargetConfig, load_config, save_config
from oci_creator.state import CreatedInstanceInfo, StateStore

runner = CliRunner()


def _create_two_account_config(cfg_path: Path) -> None:
    cfg = AppConfig(
        language="zh",
        accounts=[
            AccountConfig(
                name="tokyo",
                enabled=True,
                targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
            ),
            AccountConfig(
                name="seoul",
                enabled=False,
                targets=[TargetConfig(name="amd-1c", shape="VM.Standard.E2.1.Micro", ocpus=None, memory_in_gbs=None)],
            ),
        ],
    )
    save_config(cfg, cfg_path)


def test_config_show_with_descriptions_and_all(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    _create_two_account_config(cfg_path)

    res_single = runner.invoke(app, ["config", "show", "-c", str(cfg_path), "--account", "tokyo"])
    assert res_single.exit_code == 0
    assert "tokyo" in res_single.stdout
    assert "seoul" not in res_single.stdout
    # Rich may truncate wide CJK text; check for a substring from the description column
    assert "等待秒" in res_single.stdout or "interval" in res_single.stdout.lower() or "限流" in res_single.stdout

    res_all = runner.invoke(app, ["config", "show", "-c", str(cfg_path), "--all"])
    assert res_all.exit_code == 0
    assert "tokyo" in res_all.stdout
    assert "seoul" in res_all.stdout


def test_config_set_updates_file(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    _create_two_account_config(cfg_path)

    res = runner.invoke(app, ["config", "set", "retry.interval_seconds", "90", "-c", str(cfg_path)])
    assert res.exit_code == 0
    assert load_config(cfg_path).retry.interval_seconds == 90


def test_account_enable_shows_red_warning_when_succeeded(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    state_path = tmp_path / "state.json"
    _create_two_account_config(cfg_path)

    store = StateStore(state_path)
    store.mark_succeeded(
        "seoul",
        CreatedInstanceInfo(
            instance_id="ocid1.instance.1",
            display_name="seoul-amd-1c",
            shape="VM.Standard.E2.1.Micro",
            availability_domain="AD-1",
            public_ip="9.9.9.9",
        ),
    )

    # Decline confirmation -> exits non-zero and keeps account disabled
    res = runner.invoke(
        app,
        ["config", "account", "enable", "seoul", "-c", str(cfg_path), "--state", str(state_path)],
        input="n\n",
    )
    assert res.exit_code == 1
    assert "高风险警告" in res.stdout
    assert load_config(cfg_path).accounts[1].enabled is False


def test_status_and_account_list_localized_zh_en(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    state_path = tmp_path / "state.json"
    _create_two_account_config(cfg_path)

    res_zh = runner.invoke(app, ["status", "-c", str(cfg_path), "--state", str(state_path)])
    assert res_zh.exit_code == 0
    assert "抢占运行状态" in res_zh.stdout

    res_en = runner.invoke(
        app, ["status", "-c", str(cfg_path), "--state", str(state_path), "--lang", "en"]
    )
    assert res_en.exit_code == 0
    assert "Provisioning Status" in res_en.stdout

    res_acct_zh = runner.invoke(app, ["config", "account", "list", "-c", str(cfg_path)])
    assert res_acct_zh.exit_code == 0
    assert "OCI 账号列表" in res_acct_zh.stdout

    res_acct_en = runner.invoke(
        app, ["config", "account", "list", "-c", str(cfg_path), "--lang", "en"]
    )
    assert res_acct_en.exit_code == 0
    assert "OCI Accounts" in res_acct_en.stdout


def test_config_show_masks_webhook_headers_and_inline_fingerprint(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    cfg = AppConfig(
        language="zh",
        accounts=[
            AccountConfig(
                name="inline-acct",
                oci_config_file=None,
                oci_profile=None,
                tenancy="ocid1.tenancy.oc1..example",
                user="ocid1.user.oc1..example",
                fingerprint="aa:bb:cc:dd:ee:ff:11:22:33",
                key_file="~/.oci/key.pem",
                region="ap-tokyo-1",
                targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
            )
        ],
    )
    cfg.notifications.webhook.enabled = True
    cfg.notifications.webhook.url = "https://hooks.example.com/secret-endpoint"
    cfg.notifications.webhook.headers = {"Authorization": "Bearer supersecrettoken1234"}
    save_config(cfg, cfg_path)

    res = runner.invoke(app, ["config", "show", "-c", str(cfg_path), "--account", "inline-acct"])
    assert res.exit_code == 0
    assert "supersecrettoken1234" not in res.stdout
    assert "aa:bb:cc:dd:ee:ff:11:22:33" not in res.stdout
    assert "Authorization" in res.stdout


def test_run_displays_existing_usage_before_confirmation(tmp_path: Path, monkeypatch) -> None:
    from oci_creator import cli as cli_mod
    from oci_creator.oci_client import ExistingUsage

    cfg_path = tmp_path / "config.yaml"
    state_path = tmp_path / "state.json"
    _create_two_account_config(cfg_path)

    class _FakeClient:
        def __init__(self, _acct) -> None:
            pass

        def list_availability_domains(self) -> list[str]:
            return ["AD-1"]

        def get_existing_usage(self, _ads: list[str]) -> ExistingUsage:
            return ExistingUsage(
                instance_count=1,
                arm_ocpus=1.0,
                arm_memory_gb=6.0,
                amd_micro_count=0,
                boot_volume_gb=50,
            )

    monkeypatch.setattr(cli_mod, "fetch_oci_price_catalog", lambda: [])
    monkeypatch.setattr(cli_mod, "OciClientWrapper", _FakeClient)

    res = runner.invoke(
        app,
        ["run", "-c", str(cfg_path), "--state", str(state_path)],
        input="n\n",
    )
    assert res.exit_code == 0
    assert "账号当前已有用量" in res.stdout
    assert "50GB" in res.stdout


def test_config_set_and_show_timezone_and_bot_menu(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    _create_two_account_config(cfg_path)

    res_tz = runner.invoke(app, ["config", "set", "timezone", "Asia/Shanghai", "-c", str(cfg_path)])
    assert res_tz.exit_code == 0
    assert load_config(cfg_path).timezone == "Asia/Shanghai"

    res_menu = runner.invoke(
        app,
        ["config", "set", "notifications.telegram.bot_menu_enabled", "false", "-c", str(cfg_path)],
    )
    assert res_menu.exit_code == 0
    assert load_config(cfg_path).notifications.telegram.bot_menu_enabled is False

    res_bad_tz = runner.invoke(app, ["config", "set", "timezone", "Mars/Olympus", "-c", str(cfg_path)])
    assert res_bad_tz.exit_code != 0

    res_show = runner.invoke(app, ["config", "show", "-c", str(cfg_path), "--account", "tokyo"])
    assert res_show.exit_code == 0
    assert "timezone" in res_show.stdout
    assert "Asia/Shanghai" in res_show.stdout

    res_allow = runner.invoke(
        app,
        ["config", "set", "notifications.telegram.allowed_chat_ids", "111111,222222", "-c", str(cfg_path)],
    )
    assert res_allow.exit_code == 0
    assert load_config(cfg_path).notifications.telegram.allowed_chat_ids == ["111111", "222222"]


def test_init_prompts_timezone_with_validation_and_bot_menu(tmp_path: Path, monkeypatch) -> None:
    from oci_creator import cli as cli_mod

    cfg_path = tmp_path / "config.yaml"
    monkeypatch.setattr(cli_mod, "fetch_oci_price_catalog", lambda: [])
    monkeypatch.setattr(cli_mod, "discover_oci_profiles", lambda *_a, **_kw: ["DEFAULT"])

    # Flow:
    # 1. confirm always free: y
    # 2. account name: acc1
    # 3. auth mode: profile
    # 4. oci_config_file: ~/.oci/config
    # 5. oci_profile: DEFAULT
    # 6. compartment/ssh/subnet/ad: Enter defaults (4x "")
    # 7. target name: arm-2c, shape: VM.Standard.A1.Flex, ocpus: 2, mem: 12, boot: 100, os_name: Canonical Ubuntu, os_ver: 22.04, image_id: auto
    # 8. add another target: n, add another account: n
    # 9. timezone: invalid -> Mars/Olympus, then valid -> Asia/Shanghai
    # 10. customize retry: n
    # 11. enable telegram: y -> token, chat_id, bot_menu_enabled: y
    # 12. enable webhook: n
    inputs = "\n".join(
        [
            "y",           # confirm_continue
            "acc1",        # account name
            "1",           # auth_mode: profile
            "~/.oci/config",
            "DEFAULT",
            "",            # compartment_id
            "",            # ssh_public_key_path
            "",            # subnet_id
            "",            # availability_domain
            "1",           # shape: 1=VM.Standard.A1.Flex
            "2",           # ocpus
            "12",          # memory
            "100",         # boot_gb
            "Canonical Ubuntu",
            "22.04",
            "auto",        # image_id
            "arm-2c",      # target label
            "n",           # add another target
            "n",           # add another account
            "Mars/Olympus",
            "Asia/Shanghai",
            "n",           # customize retry
            "y",           # enable telegram
            "123:tok",     # bot_token
            "999888",      # chat_id
            "y",           # bot_menu_enabled
            "n",           # enable webhook
        ]
    ) + "\n"

    res = runner.invoke(app, ["init", "-c", str(cfg_path), "--lang", "zh"], input=inputs)
    assert res.exit_code == 0, res.stdout
    loaded = load_config(cfg_path)
    assert loaded.timezone == "Asia/Shanghai"
    assert loaded.notifications.telegram.enabled is True
    assert loaded.notifications.telegram.bot_menu_enabled is True
