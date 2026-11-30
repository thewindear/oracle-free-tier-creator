"""Interactive Typer + Rich CLI for Oracle Free Tier Creator."""

from __future__ import annotations

import signal
import threading
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, FloatPrompt, IntPrompt, Prompt
from rich.table import Table

from oci_creator.config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_STATE_PATH,
    AccountConfig,
    AppConfig,
    TargetConfig,
    discover_oci_profiles,
    load_config,
    mask_secret,
    save_config,
    set_config_by_dotpath,
    validate_timezone,
)
from oci_creator.config_meta import get_field_meta
from oci_creator.i18n import t
from oci_creator.logger import setup_logger
from oci_creator.oci_client import OciClientWrapper
from oci_creator.pricing import estimate_target_cost, fetch_oci_price_catalog
from oci_creator.runner import run_accounts, run_dry_run
from oci_creator.state import AccountState, StateStore

app = typer.Typer(
    name="oci-creator",
    help="Oracle Cloud (OCI) Always Free instance creator CLI.",
    no_args_is_help=True,
)
config_app = typer.Typer(help="Inspect and modify config.yaml via CLI.")
account_app = typer.Typer(help="Manage OCI accounts in config.yaml.")
target_app = typer.Typer(help="Manage target instance specs for an account.")
config_app.add_typer(account_app, name="account")
config_app.add_typer(target_app, name="target")
app.add_typer(config_app, name="config")

console = Console()


def _resolve_lang(cfg: AppConfig | None, lang_opt: str | None) -> str:
    if lang_opt in {"zh", "en"}:
        return lang_opt
    if cfg is not None:
        return cfg.language
    return "zh"


def _load_or_exit(config_path: Path, lang_opt: str | None = None) -> tuple[AppConfig, str]:
    try:
        cfg = load_config(config_path)
        return cfg, _resolve_lang(cfg, lang_opt)
    except FileNotFoundError:
        lang = _resolve_lang(None, lang_opt)
        console.print(f"[red]{t('config_not_found', lang, path=config_path)}[/red]")
        raise typer.Exit(code=1)


def _render_pricing_summary(cfg: AppConfig, lang: str) -> None:
    """Fetch public OCI price catalog and print reference PAYG estimates."""
    console.print(f"\n[bold cyan]{t('pricing_title', lang)}[/bold cyan]")
    try:
        catalog = fetch_oci_price_catalog()
    except Exception as exc:
        console.print(f"[yellow]{t('pricing_unreachable', lang, error=exc)}[/yellow]")
        return

    for acct in cfg.accounts:
        if not acct.enabled:
            continue
        console.print(f"  [bold]{acct.name}[/bold]:")
        for target in acct.targets:
            est = estimate_target_cost(target, catalog)
            console.print(
                "   - "
                + t(
                    "pricing_estimate_line",
                    lang,
                    shape=est.shape,
                    ocpus=est.ocpus,
                    mem=est.memory_in_gbs,
                    boot=est.boot_volume_gb,
                    hourly=est.hourly_usd,
                    monthly=est.monthly_usd,
                )
            )


def _mask_headers(headers: dict[str, str]) -> str:
    if not headers:
        return "(empty)"
    return ", ".join(f"{k}: {mask_secret(v)}" for k, v in headers.items())


def _render_existing_usage_summary(cfg: AppConfig, lang: str) -> None:
    """Query and display current OCI usage for enabled accounts before run confirmation."""
    for acct in cfg.accounts:
        if not acct.enabled:
            continue
        try:
            client = OciClientWrapper(acct)
            ads = client.list_availability_domains()
            usage = client.get_existing_usage(ads)
            console.print(
                f"  [bold]{acct.name}[/bold] - "
                + t(
                    "existing_usage_line",
                    lang,
                    instances=usage.instance_count,
                    arm_ocpus=usage.arm_ocpus,
                    arm_mem=usage.arm_memory_gb,
                    amd_count=usage.amd_micro_count,
                    boot_gb=usage.boot_volume_gb,
                )
            )
        except Exception as exc:
            console.print(f"  [yellow]{t('usage_fetch_failed', lang, name=acct.name, error=exc)}[/yellow]")


def _prompt_target(lang: str) -> TargetConfig:
    """Interactively prompt user to explicitly choose/enter a target spec without auto-filling quotas."""
    shape_choice = Prompt.ask(
        "选择实例规格 / Select shape (1=VM.Standard.A1.Flex, 2=VM.Standard.E2.1.Micro, 3=Custom)"
        if lang == "zh"
        else "Select shape (1=VM.Standard.A1.Flex, 2=VM.Standard.E2.1.Micro, 3=Custom)",
        choices=["1", "2", "3"],
    )
    if shape_choice == "1":
        shape = "VM.Standard.A1.Flex"
    elif shape_choice == "2":
        shape = "VM.Standard.E2.1.Micro"
    else:
        shape = Prompt.ask("输入自定义 Shape / Custom shape name")

    ocpus: float | None = None
    memory: float | None = None
    if "Flex" in shape:
        ocpus = FloatPrompt.ask(
            "输入 OCPU 核心数（请对照官网免费额度手动填写）/ OCPUs" if lang == "zh" else "OCPUs (enter explicitly)",
        )
        memory = FloatPrompt.ask(
            "输入内存大小 GB（请对照官网免费额度手动填写）/ Memory (GB)"
            if lang == "zh"
            else "Memory (GB, enter explicitly)",
        )

    boot_gb = IntPrompt.ask(
        "输入引导卷大小 GB（最小 50，请对照官网免费额度手动填写）/ Boot volume size (GB)"
        if lang == "zh"
        else "Boot volume size (GB, min 50, enter explicitly)",
    )
    os_name = Prompt.ask("操作系统名称 / OS Name", default="Canonical Ubuntu")
    os_version = Prompt.ask("操作系统版本 / OS Version", default="22.04")
    image_id = Prompt.ask("镜像 OCID（默认 auto 自动匹配）/ Image OCID", default="auto")
    default_name = f"{'arm' if 'A1' in shape else 'amd'}-{int(ocpus or 1)}c"
    name = Prompt.ask("给该规格起个名称 / Target label", default=default_name)

    return TargetConfig(
        name=name,
        shape=shape,
        ocpus=ocpus,
        memory_in_gbs=memory,
        boot_volume_size_in_gbs=boot_gb,
        os_name=os_name,
        os_version=os_version,
        image_id=image_id,
    )


def _prompt_account(lang: str, index: int) -> AccountConfig:
    """Interactively prompt user to configure one OCI account."""
    name = Prompt.ask(
        "账号名称 / Account name" if lang == "zh" else "Account name",
        default=f"account-{index}",
    )
    profiles = discover_oci_profiles()
    auth_mode = "1"
    if profiles:
        console.print(f"  [dim]Detected ~/.oci/config profiles: {', '.join(profiles)}[/dim]")
        auth_mode = Prompt.ask(
            "认证方式 (1=使用 ~/.oci/config profile, 2=手动输入内联凭证)"
            if lang == "zh"
            else "Auth mode (1=~/.oci/config profile, 2=inline credentials)",
            default="1",
        )
    else:
        auth_mode = Prompt.ask(
            "认证方式 (1=指定 OCI config 文件与 profile, 2=手动输入内联凭证)"
            if lang == "zh"
            else "Auth mode (1=OCI config file + profile, 2=inline credentials)",
            default="2",
        )

    oci_config_file: str | None = None
    oci_profile: str | None = None
    tenancy: str | None = None
    user: str | None = None
    fingerprint: str | None = None
    key_file: str | None = None
    region: str | None = None

    if auth_mode == "1":
        oci_config_file = Prompt.ask("OCI config 路径 / OCI config path", default="~/.oci/config")
        oci_profile = Prompt.ask(
            "OCI profile 名称 / Profile name",
            default=profiles[0] if profiles else "DEFAULT",
        )
    else:
        tenancy = Prompt.ask("Tenancy OCID")
        user = Prompt.ask("User OCID")
        fingerprint = Prompt.ask("API Key Fingerprint")
        key_file = Prompt.ask("Private Key (.pem) 路径 / Key file path", default="~/.oci/oci_api_key.pem")
        region = Prompt.ask("Region (例如 ap-tokyo-1)", default="ap-tokyo-1")

    compartment_id = Prompt.ask("Compartment OCID (默认 auto)", default="auto")
    ssh_public_key_path = Prompt.ask("SSH 公钥路径 / SSH public key path", default="~/.ssh/id_rsa.pub")
    subnet_id = Prompt.ask("Subnet OCID (默认 auto)", default="auto")
    availability_domain = Prompt.ask("可用区 AD (默认 auto)", default="auto")

    targets: list[TargetConfig] = []
    while True:
        targets.append(_prompt_target(lang))
        more = Confirm.ask(
            "是否为该账号再添加一个备选规格？" if lang == "zh" else "Add another fallback target?",
            default=False,
        )
        if not more:
            break

    return AccountConfig(
        name=name,
        enabled=True,
        oci_config_file=oci_config_file,
        oci_profile=oci_profile,
        tenancy=tenancy,
        user=user,
        fingerprint=fingerprint,
        key_file=key_file,
        region=region,
        compartment_id=compartment_id,
        ssh_public_key_path=ssh_public_key_path,
        subnet_id=subnet_id,
        availability_domain=availability_domain,
        targets=targets,
    )


def _check_succeeded_warning(
    account_name: str,
    state: AccountState,
    lang: str,
    force: bool = False,
) -> bool:
    """Display prominent RED warning if account already succeeded; return True if allowed."""
    if state.status != "succeeded":
        return True
    inst = state.created_instance
    panel = Panel(
        t(
            "red_warning_body",
            lang,
            name=account_name,
            instance_id=inst.instance_id if inst else "unknown",
            shape=inst.shape if inst else "unknown",
            public_ip=inst.public_ip if inst else "unknown",
        ),
        title=f"[bold red]{t('red_warning_title', lang)}[/bold red]",
        border_style="red",
    )
    console.print(panel)
    if force:
        return True
    return Confirm.ask(f"[bold red]{t('red_warning_confirm', lang)}[/bold red]", default=False)


def _print_kv_table(title: str, rows: list[tuple[str, str, str]], lang: str) -> None:
    table = Table(title=title, show_lines=True)
    table.add_column(t("config_show_col_key", lang), style="cyan", no_wrap=True)
    table.add_column(t("config_show_col_val", lang), style="green")
    table.add_column(t("config_show_col_desc", lang), style="white")
    for k, v, d in rows:
        table.add_row(k, v, d)
    console.print(table)


def _global_rows(cfg: AppConfig, lang: str) -> list[tuple[str, str, str]]:
    pairs = [
        ("language", cfg.language),
        ("timezone", cfg.timezone),
        ("retry.interval_seconds", str(cfg.retry.interval_seconds)),
        ("retry.jitter_seconds", str(cfg.retry.jitter_seconds)),
        ("retry.backoff_base_seconds", str(cfg.retry.backoff_base_seconds)),
        ("retry.backoff_max_seconds", str(cfg.retry.backoff_max_seconds)),
        ("retry.max_attempts", str(cfg.retry.max_attempts)),
        ("guardrails.allow_paid", str(cfg.guardrails.allow_paid)),
        ("guardrails.max_arm_ocpus", str(cfg.guardrails.max_arm_ocpus)),
        ("guardrails.max_arm_memory_gb", str(cfg.guardrails.max_arm_memory_gb)),
        ("guardrails.max_boot_volume_gb", str(cfg.guardrails.max_boot_volume_gb)),
        ("guardrails.max_amd_micro_count", str(cfg.guardrails.max_amd_micro_count)),
        ("notifications.telegram.enabled", str(cfg.notifications.telegram.enabled)),
        (
            "notifications.telegram.bot_token",
            mask_secret(cfg.notifications.telegram.bot_token),
        ),
        ("notifications.telegram.chat_id", cfg.notifications.telegram.chat_id or "(empty)"),
        (
            "notifications.telegram.bot_menu_enabled",
            str(cfg.notifications.telegram.bot_menu_enabled),
        ),
        (
            "notifications.telegram.allowed_chat_ids",
            ", ".join(cfg.notifications.telegram.allowed_chat_ids) or "(empty)",
        ),
        ("notifications.webhook.enabled", str(cfg.notifications.webhook.enabled)),
        ("notifications.webhook.url", mask_secret(cfg.notifications.webhook.url)),
        ("notifications.webhook.headers", _mask_headers(cfg.notifications.webhook.headers)),
    ]
    rows: list[tuple[str, str, str]] = []
    for key, val in pairs:
        meta = get_field_meta(key)
        desc = meta.description(lang) if meta else ""
        rows.append((key, val, desc))
    return rows


def _account_rows(acct: AccountConfig, lang: str) -> list[tuple[str, str, str]]:
    pairs = [
        ("account.name", acct.name),
        ("account.enabled", str(acct.enabled)),
        ("account.oci_config_file", str(acct.oci_config_file or "")),
        ("account.oci_profile", str(acct.oci_profile or "")),
    ]
    if any([acct.tenancy, acct.user, acct.fingerprint, acct.key_file]):
        pairs.extend(
            [
                ("account.tenancy", str(acct.tenancy or "")),
                ("account.user", str(acct.user or "")),
                ("account.fingerprint", mask_secret(acct.fingerprint)),
                ("account.key_file", str(acct.key_file or "")),
            ]
        )
    pairs.extend(
        [
            ("account.region", str(acct.region or "(from profile)")),
            ("account.compartment_id", acct.compartment_id),
            ("account.ssh_public_key_path", acct.ssh_public_key_path),
            ("account.subnet_id", acct.subnet_id),
            ("account.availability_domain", acct.availability_domain),
        ]
    )
    for idx, tgt in enumerate(acct.targets):
        prefix = f"targets[{idx}] ({tgt.name})"
        pairs.extend(
            [
                (f"{prefix}.shape", tgt.shape),
                (f"{prefix}.ocpus", str(tgt.ocpus)),
                (f"{prefix}.memory_in_gbs", str(tgt.memory_in_gbs)),
                (f"{prefix}.boot_volume_size_in_gbs", str(tgt.boot_volume_size_in_gbs)),
                (f"{prefix}.os_name", tgt.os_name),
                (f"{prefix}.os_version", tgt.os_version),
                (f"{prefix}.image_id", tgt.image_id),
            ]
        )

    rows: list[tuple[str, str, str]] = []
    for key, val in pairs:
        meta_key = key
        if key.startswith("targets["):
            meta_key = "target." + key.split(".")[-1]
        meta = get_field_meta(meta_key)
        desc = meta.description(lang) if meta else ""
        rows.append((key, val, desc))
    return rows


@app.command()
def init(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang", help="zh or en"),
) -> None:
    """Interactive setup wizard to create config.yaml."""
    selected_lang = lang if lang in {"zh", "en"} else Prompt.ask(
        t("select_language", "zh"),
        choices=["zh", "en"],
        default="zh",
    )
    console.print(Panel(t("always_free_banner_body", selected_lang), title=t("always_free_banner_title", selected_lang), border_style="yellow"))
    if not Confirm.ask(t("confirm_continue", selected_lang), default=True):
        raise typer.Exit(code=0)

    console.print(f"\n[bold]{t('init_welcome', selected_lang)}[/bold]")
    accounts: list[AccountConfig] = []
    idx = 1
    while True:
        accounts.append(_prompt_account(selected_lang, idx))
        idx += 1
        if not Confirm.ask(
            "是否继续添加另一个 OCI 账号？" if selected_lang == "zh" else "Add another OCI account?",
            default=False,
        ):
            break

    cfg = AppConfig(language=selected_lang, accounts=accounts)  # type: ignore[arg-type]

    while True:
        tz_input = Prompt.ask(
            "统计与日志时区（local 跟随系统，或输入 IANA 时区如 Asia/Shanghai、UTC）"
            if selected_lang == "zh"
            else "Timezone for daily stats & logs ('local' or IANA name like Asia/Shanghai / UTC)",
            default="local",
        )
        try:
            cfg.timezone = validate_timezone(tz_input)
            break
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")

    if Confirm.ask(
        "是否自定义轮询间隔与退避参数？（选 N 使用安全默认值）"
        if selected_lang == "zh"
        else "Customize retry/backoff settings? (N = recommended defaults)",
        default=False,
    ):
        cfg.retry.interval_seconds = IntPrompt.ask("interval_seconds", default=45)
        cfg.retry.jitter_seconds = IntPrompt.ask("jitter_seconds", default=15)
        cfg.retry.backoff_base_seconds = IntPrompt.ask("backoff_base_seconds", default=60)
        cfg.retry.backoff_max_seconds = IntPrompt.ask("backoff_max_seconds", default=900)

    if Confirm.ask(
        "是否启用 Telegram 通知？" if selected_lang == "zh" else "Enable Telegram notifications?",
        default=False,
    ):
        cfg.notifications.telegram.enabled = True
        cfg.notifications.telegram.bot_token = Prompt.ask("Telegram Bot Token")
        cfg.notifications.telegram.chat_id = Prompt.ask("Telegram Chat ID")
        cfg.notifications.telegram.bot_menu_enabled = Confirm.ask(
            "是否开启 Telegram 交互式日志菜单（长轮询，无需开放后端端口）？"
            if selected_lang == "zh"
            else "Enable Telegram interactive log menu (long polling, no inbound port needed)?",
            default=True,
        )

    if Confirm.ask(
        "是否启用 Webhook 通知？" if selected_lang == "zh" else "Enable Webhook notifications?",
        default=False,
    ):
        cfg.notifications.webhook.enabled = True
        cfg.notifications.webhook.url = Prompt.ask("Webhook URL")

    _render_pricing_summary(cfg, selected_lang)
    save_config(cfg, config_path)
    console.print(f"\n[green]{t('config_saved', selected_lang, path=config_path)}[/green]")
    console.print(f"[cyan]{t('next_step_dry_run', selected_lang)}[/cyan]")


@config_app.command("show")
def config_show(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    account: Optional[str] = typer.Option(None, "--account", "-a", help="Show specific account"),
    show_all: bool = typer.Option(False, "--all", help="List all accounts at once"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Show configuration items with per-item descriptions and account switcher."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    _print_kv_table(t("config_show_global_title", active_lang), _global_rows(cfg, active_lang), active_lang)

    if not cfg.accounts:
        return

    if show_all:
        for acct in cfg.accounts:
            _print_kv_table(
                t("config_show_account_title", active_lang, name=acct.name),
                _account_rows(acct, active_lang),
                active_lang,
            )
        return

    if account:
        match = next((a for a in cfg.accounts if a.name == account), None)
        if not match:
            console.print(f"[red]{t('account_not_found', active_lang, name=account)}[/red]")
            raise typer.Exit(code=1)
        _print_kv_table(
            t("config_show_account_title", active_lang, name=match.name),
            _account_rows(match, active_lang),
            active_lang,
        )
        return

    # Interactive account switcher / tab view
    current_idx = 0
    while True:
        acct = cfg.accounts[current_idx]
        tabs = " | ".join(
            f"[bold reverse] [{i+1}] {a.name} [/bold reverse]" if i == current_idx else f"[{i+1}] {a.name}"
            for i, a in enumerate(cfg.accounts)
        )
        console.print(f"\nTabs: {tabs}")
        _print_kv_table(
            t("config_show_account_title", active_lang, name=acct.name),
            _account_rows(acct, active_lang),
            active_lang,
        )
        if len(cfg.accounts) == 1:
            break
        choice = Prompt.ask(t("config_switch_account_prompt", active_lang), default="q")
        if choice.strip().lower() == "q":
            break
        if choice.isdigit() and 1 <= int(choice) <= len(cfg.accounts):
            current_idx = int(choice) - 1


@config_app.command("edit")
def config_edit(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Interactively edit configuration fields one by one."""
    cfg, active_lang = _load_or_exit(config_path, lang)

    while True:
        console.print(f"\n[bold]0[/bold]: {t('config_edit_global_option', active_lang)}")
        for i, acct in enumerate(cfg.accounts, start=1):
            console.print(f"[bold]{i}[/bold]: {acct.name} (enabled={acct.enabled})")
        sel = Prompt.ask(t("config_edit_select_section", active_lang), default="q")
        if sel.strip().lower() == "q":
            break

        if sel == "0":
            editable_keys = [
                "language",
                "timezone",
                "retry.interval_seconds",
                "retry.jitter_seconds",
                "retry.backoff_base_seconds",
                "retry.backoff_max_seconds",
                "retry.max_attempts",
                "guardrails.allow_paid",
                "guardrails.max_arm_ocpus",
                "guardrails.max_arm_memory_gb",
                "guardrails.max_boot_volume_gb",
                "guardrails.max_amd_micro_count",
                "notifications.telegram.enabled",
                "notifications.telegram.bot_token",
                "notifications.telegram.chat_id",
                "notifications.telegram.bot_menu_enabled",
                "notifications.telegram.allowed_chat_ids",
                "notifications.webhook.enabled",
                "notifications.webhook.url",
            ]
            for key in editable_keys:
                meta = get_field_meta(key)
                cur = _get_dotpath_value(cfg, key)
                display_cur = mask_secret(cur) if (meta and meta.sensitive) else str(cur)
                console.print(f"\n[cyan]{key}[/cyan] = [green]{display_cur}[/green]")
                if meta:
                    console.print(f"  [dim]{meta.description(active_lang)}[/dim]")
                new_val = Prompt.ask(t("config_edit_keep_hint", active_lang), default="")
                if new_val != "":
                    cfg = set_config_by_dotpath(cfg, key, new_val)
                    active_lang = cfg.language
        elif sel.isdigit() and 1 <= int(sel) <= len(cfg.accounts):
            acct = cfg.accounts[int(sel) - 1]
            acct_fields: list[tuple[str, str]] = []
            if any([acct.tenancy, acct.user, acct.fingerprint, acct.key_file]):
                acct_fields.extend(
                    [
                        ("tenancy", "account.tenancy"),
                        ("user", "account.user"),
                        ("fingerprint", "account.fingerprint"),
                        ("key_file", "account.key_file"),
                        ("region", "account.region"),
                    ]
                )
            else:
                acct_fields.extend(
                    [
                        ("oci_config_file", "account.oci_config_file"),
                        ("oci_profile", "account.oci_profile"),
                    ]
                )
            acct_fields.extend(
                [
                    ("compartment_id", "account.compartment_id"),
                    ("ssh_public_key_path", "account.ssh_public_key_path"),
                    ("subnet_id", "account.subnet_id"),
                    ("availability_domain", "account.availability_domain"),
                ]
            )
            for attr, meta_key in acct_fields:
                meta = get_field_meta(meta_key)
                cur = getattr(acct, attr)
                display_cur = mask_secret(cur) if (meta and meta.sensitive) else str(cur)
                console.print(f"\n[cyan]{acct.name}.{attr}[/cyan] = [green]{display_cur}[/green]")
                if meta:
                    console.print(f"  [dim]{meta.description(active_lang)}[/dim]")
                new_val = Prompt.ask(t("config_edit_keep_hint", active_lang), default="")
                if new_val != "":
                    setattr(acct, attr, new_val)

    save_config(cfg, config_path)
    console.print(f"[green]{t('config_saved', active_lang, path=config_path)}[/green]")


def _get_dotpath_value(cfg: AppConfig, dotpath: str) -> object:
    cur: object = cfg.model_dump(mode="python")
    for part in dotpath.split("."):
        if isinstance(cur, dict):
            cur = cur[part]
        elif isinstance(cur, list):
            cur = cur[int(part)]
    return cur


@config_app.command("set")
def config_set(
    key: str = typer.Argument(..., help="Dot-separated config key (e.g., retry.interval_seconds)"),
    value: str = typer.Argument(..., help="New value"),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Directly update a single configuration key via CLI."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    try:
        updated = set_config_by_dotpath(cfg, key, value)
    except Exception as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    save_config(updated, config_path)
    console.print(f"[green]{t('config_set_success', updated.language, key=key, value=value)}[/green]")


@account_app.command("list")
def account_list(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """List configured OCI accounts."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    table = Table(title=t("account_list_title", active_lang))
    table.add_column(t("account_list_col_name", active_lang), style="cyan")
    table.add_column(t("account_list_col_enabled", active_lang), style="green")
    table.add_column(t("account_list_col_auth", active_lang))
    table.add_column(t("account_list_col_targets", active_lang))
    for acct in cfg.accounts:
        table.add_row(
            acct.name,
            str(acct.enabled),
            acct.region or acct.oci_profile or "-",
            ", ".join(f"{tgt.name}({tgt.shape})" for tgt in acct.targets),
        )
    console.print(table)


@account_app.command("add")
def account_add(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Interactively add a new OCI account."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    acct = _prompt_account(active_lang, len(cfg.accounts) + 1)
    cfg.accounts.append(acct)
    save_config(cfg, config_path)
    console.print(f"[green]{t('config_saved', active_lang, path=config_path)}[/green]")


@account_app.command("remove")
def account_remove(
    name: str = typer.Argument(...),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Remove an OCI account by name."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    before = len(cfg.accounts)
    cfg.accounts = [a for a in cfg.accounts if a.name != name]
    if len(cfg.accounts) == before:
        console.print(f"[red]{t('account_not_found', active_lang, name=name)}[/red]")
        raise typer.Exit(code=1)
    save_config(cfg, config_path)
    console.print(f"[green]{t('account_removed', active_lang, name=name)}[/green]")


@account_app.command("enable")
def account_enable(
    name: str = typer.Argument(...),
    force: bool = typer.Option(False, "--force", help="Force enable even if already succeeded"),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    state_path: Path = typer.Option(DEFAULT_STATE_PATH, "--state"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Enable an OCI account (with red warning if it already succeeded)."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    acct = next((a for a in cfg.accounts if a.name == name), None)
    if not acct:
        console.print(f"[red]{t('account_not_found', active_lang, name=name)}[/red]")
        raise typer.Exit(code=1)

    state = StateStore(state_path).get_account(name)
    if not _check_succeeded_warning(name, state, active_lang, force=force):
        raise typer.Exit(code=1)

    acct.enabled = True
    save_config(cfg, config_path)
    console.print(f"[green]{t('account_enabled', active_lang, name=name)}[/green]")


@account_app.command("disable")
def account_disable(
    name: str = typer.Argument(...),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Disable an OCI account."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    acct = next((a for a in cfg.accounts if a.name == name), None)
    if not acct:
        console.print(f"[red]{t('account_not_found', active_lang, name=name)}[/red]")
        raise typer.Exit(code=1)
    acct.enabled = False
    save_config(cfg, config_path)
    console.print(f"[green]{t('account_disabled', active_lang, name=name)}[/green]")


@target_app.command("add")
def target_add(
    account_name: str = typer.Argument(...),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Interactively add a target instance spec to an account."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    acct = next((a for a in cfg.accounts if a.name == account_name), None)
    if not acct:
        console.print(f"[red]{t('account_not_found', active_lang, name=account_name)}[/red]")
        raise typer.Exit(code=1)
    acct.targets.append(_prompt_target(active_lang))
    save_config(cfg, config_path)
    console.print(f"[green]{t('config_saved', active_lang, path=config_path)}[/green]")


@target_app.command("remove")
def target_remove(
    account_name: str = typer.Argument(...),
    index: int = typer.Argument(..., help="0-based target index"),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Remove a target instance spec by 0-based index."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    acct = next((a for a in cfg.accounts if a.name == account_name), None)
    if not acct:
        console.print(f"[red]{t('account_not_found', active_lang, name=account_name)}[/red]")
        raise typer.Exit(code=1)
    if index < 0 or index >= len(acct.targets):
        console.print(f"[red]Invalid target index: {index}[/red]")
        raise typer.Exit(code=1)
    acct.targets.pop(index)
    save_config(cfg, config_path)
    console.print(f"[green]{t('config_saved', active_lang, path=config_path)}[/green]")


@app.command()
def status(
    state_path: Path = typer.Option(DEFAULT_STATE_PATH, "--state"),
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Show persisted account status and created instance details."""
    cfg = load_config(config_path) if config_path.exists() else None
    active_lang = _resolve_lang(cfg, lang)
    store = StateStore(state_path)
    accounts = store.all_accounts()
    table = Table(title=t("status_table_title", active_lang))
    table.add_column(t("status_col_account", active_lang), style="cyan")
    table.add_column(t("status_col_status", active_lang))
    table.add_column(t("status_col_attempts", active_lang))
    table.add_column(t("status_col_instance", active_lang))
    table.add_column(t("status_col_last_error", active_lang))
    for name, st in accounts.items():
        inst_str = "-"
        if st.created_instance:
            inst_str = f"{st.created_instance.shape} | {st.created_instance.public_ip}"
        table.add_row(name, st.status, str(st.attempts), inst_str, st.last_error or "-")
    console.print(table)


@app.command("dry-run")
def dry_run_cmd(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Validate credentials, guardrails, resources, and estimate cost without launching."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    _render_pricing_summary(cfg, active_lang)
    reports = run_dry_run(cfg)
    has_failure = False
    for rep in reports:
        if rep.ok:
            console.print(
                f"[green]{t('dry_run_passed', active_lang, name=rep.account_name, ads=', '.join(rep.ads), subnet_id=rep.subnet_id)}[/green]"
            )
            console.print(
                "  "
                + t(
                    "existing_usage_line",
                    active_lang,
                    instances=rep.usage.instance_count,
                    arm_ocpus=rep.usage.arm_ocpus,
                    arm_mem=rep.usage.arm_memory_gb,
                    amd_count=rep.usage.amd_micro_count,
                    boot_gb=rep.usage.boot_volume_gb,
                )
            )
        else:
            has_failure = True
            for err in rep.errors:
                console.print(
                    f"[red]{t('dry_run_failed', active_lang, name=rep.account_name, error=err)}[/red]"
                )
    if has_failure:
        raise typer.Exit(code=1)


@app.command()
def run(
    config_path: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config", "-c"),
    state_path: Path = typer.Option(DEFAULT_STATE_PATH, "--state"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip interactive confirmation"),
    force: bool = typer.Option(False, "--force", help="Allow running previously succeeded accounts"),
    lang: Optional[str] = typer.Option(None, "--lang"),
) -> None:
    """Start multi-account Always Free instance provisioning."""
    cfg, active_lang = _load_or_exit(config_path, lang)
    cfg.language = active_lang  # type: ignore[assignment]
    enabled = [a for a in cfg.accounts if a.enabled]
    if not enabled:
        console.print(f"[yellow]{t('no_enabled_accounts', active_lang)}[/yellow]")
        raise typer.Exit(code=0)

    store = StateStore(state_path)
    for acct in enabled:
        st = store.get_account(acct.name)
        if not _check_succeeded_warning(acct.name, st, active_lang, force=force):
            raise typer.Exit(code=1)

    _render_pricing_summary(cfg, active_lang)
    _render_existing_usage_summary(cfg, active_lang)
    if not yes:
        if not Confirm.ask(t("run_confirm_start", active_lang), default=True):
            raise typer.Exit(code=0)

    setup_logger()
    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    run_accounts(cfg, config_path=config_path, state_path=state_path, stop_event=stop_event)
