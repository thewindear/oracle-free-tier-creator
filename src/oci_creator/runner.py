"""Multi-account round-robin polling engine and dry-run validator."""

from __future__ import annotations

import logging
import random
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from oci_creator.config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_STATE_PATH,
    AccountConfig,
    AppConfig,
    TargetConfig,
    save_config,
)
from oci_creator.guardrails import validate_target_guardrails
from oci_creator.i18n import t
from oci_creator.notifier import CompositeNotifier, build_notifier
from oci_creator.oci_client import (
    ErrorCategory,
    ExistingUsage,
    OciClientWrapper,
    classify_oci_error,
)
from oci_creator.state import CreatedInstanceInfo, StateStore, format_combo_key
from oci_creator.telegram_bot import TelegramBotRunner

logger = logging.getLogger("oci_creator")


@dataclass
class DryRunReport:
    """Pre-flight validation result for a single account."""

    account_name: str
    ok: bool
    region: str = ""
    ads: list[str] = field(default_factory=list)
    subnet_id: str = ""
    usage: ExistingUsage = field(default_factory=ExistingUsage)
    errors: list[str] = field(default_factory=list)


def compute_backoff_seconds(
    streak: int,
    base_seconds: int,
    max_seconds: int,
    jitter_seconds: int,
) -> float:
    """Compute exponential backoff with random jitter for 429 rate-limit responses."""
    raw = min(max_seconds, base_seconds * (2 ** max(0, streak - 1)))
    return float(raw) + random.uniform(0, jitter_seconds)


def run_dry_run(
    config: AppConfig,
    client_factory: Callable[[AccountConfig], OciClientWrapper] = OciClientWrapper,
) -> list[DryRunReport]:
    """Validate enabled accounts, guardrails, ADs, images, and networks without launching."""
    reports: list[DryRunReport] = []
    for account in config.accounts:
        if not account.enabled:
            continue
        report = DryRunReport(account_name=account.name, ok=False)
        try:
            client = client_factory(account)
            report.region = client.region
            ads = client.list_availability_domains()
            report.ads = ads
            client.read_ssh_public_key()
            subnet_id = client.resolve_or_create_subnet()
            report.subnet_id = subnet_id
            usage = client.get_existing_usage(ads)
            report.usage = usage

            if not account.targets:
                report.errors.append("No target instance specs configured.")
            for target in account.targets:
                violations = validate_target_guardrails(
                    target, usage, config.guardrails, lang=config.language
                )
                report.errors.extend(violations)
                client.resolve_image_id(target)

            report.ok = len(report.errors) == 0
        except Exception as exc:
            report.errors.append(str(exc))
            report.ok = False
        reports.append(report)
    return reports


class AccountWorker:
    """Independent polling worker for a single OCI account."""

    def __init__(
        self,
        account: AccountConfig,
        config: AppConfig,
        state_store: StateStore,
        notifier: CompositeNotifier,
        stop_event: threading.Event,
        on_account_succeeded: Callable[[str], None] | None = None,
        client_factory: Callable[[AccountConfig], OciClientWrapper] = OciClientWrapper,
        sleep_fn: Callable[[float], bool] | None = None,
    ) -> None:
        self.account = account
        self.config = config
        self.state_store = state_store
        self.notifier = notifier
        self.stop_event = stop_event
        self.on_account_succeeded = on_account_succeeded
        self.client_factory = client_factory
        self._sleep = sleep_fn or (lambda secs: self.stop_event.wait(timeout=secs))

    def run(self) -> None:
        lang = self.config.language
        if not self.account.targets:
            msg = "No targets configured"
            self.state_store.record_error(self.account.name, "config", msg)
            self.state_store.mark_stopped_error(self.account.name, msg)
            logger.error("[%s] %s", self.account.name, msg)
            return

        self.state_store.set_running(self.account.name)
        try:
            client = self.client_factory(self.account)
            ssh_key = client.read_ssh_public_key()
            ads = client.list_availability_domains()
            subnet_id = client.resolve_or_create_subnet()
            usage = client.get_existing_usage(ads)
        except Exception as exc:
            err = f"Initialization failed: {exc}"
            logger.error("[%s] %s", self.account.name, err)
            self.state_store.record_error(self.account.name, "init", err)
            self.state_store.mark_stopped_error(self.account.name, err)
            self.notifier.send(
                t("notify_error_subject", lang, account=self.account.name),
                t("notify_error_body", lang, account=self.account.name, error=err),
            )
            return

        # Filter targets against guardrails and resolve image IDs upfront
        valid_pairs: list[tuple[TargetConfig, str, str]] = []
        for target in self.account.targets:
            violations = validate_target_guardrails(
                target, usage, self.config.guardrails, lang=lang
            )
            if violations:
                for v in violations:
                    logger.error("[%s][%s] Guardrail blocked: %s", self.account.name, target.name, v)
                continue
            try:
                image_id = client.resolve_image_id(target)
            except Exception as exc:
                logger.error(
                    "[%s][%s] Image resolution failed: %s", self.account.name, target.name, exc
                )
                continue
            for ad in ads:
                valid_pairs.append((target, ad, image_id))

        if not valid_pairs:
            err = "All targets failed guardrail or image resolution checks."
            self.state_store.record_error(self.account.name, "config", err)
            self.state_store.mark_stopped_error(self.account.name, err)
            self.notifier.send(
                t("notify_error_subject", lang, account=self.account.name),
                t("notify_error_body", lang, account=self.account.name, error=err),
            )
            return

        pair_idx = 0
        rate_limit_streak = 0
        retry_cfg = self.config.retry

        while not self.stop_event.is_set():
            current_state = self.state_store.get_account(self.account.name)
            if retry_cfg.max_attempts > 0 and current_state.attempts >= retry_cfg.max_attempts:
                err = f"Reached max_attempts ({retry_cfg.max_attempts})."
                logger.info("[%s] %s", self.account.name, err)
                self.state_store.mark_stopped_error(self.account.name, err)
                return

            target, ad, image_id = valid_pairs[pair_idx % len(valid_pairs)]
            pair_idx += 1
            combo_key = format_combo_key(self.account.name, target, ad)

            try:
                result = client.launch_instance(
                    target=target,
                    availability_domain=ad,
                    subnet_id=subnet_id,
                    image_id=image_id,
                    ssh_public_key=ssh_key,
                )
                self.state_store.record_attempt(
                    self.account.name,
                    error=None,
                    combo=combo_key,
                    timezone_name=self.config.timezone,
                )
                info = CreatedInstanceInfo(
                    instance_id=result.instance_id,
                    display_name=result.display_name,
                    shape=result.shape,
                    availability_domain=result.availability_domain,
                    public_ip=result.public_ip,
                )
                self.state_store.mark_succeeded(self.account.name, info, combo=combo_key)
                if self.on_account_succeeded:
                    self.on_account_succeeded(self.account.name)

                logger.info(
                    t(
                        "log_success",
                        lang,
                        account=self.account.name,
                        instance_id=result.instance_id,
                        shape=result.shape,
                        ad=result.availability_domain,
                        public_ip=result.public_ip,
                    )
                )
                self.notifier.send(
                    t("notify_success_subject", lang, account=self.account.name),
                    t(
                        "notify_success_body",
                        lang,
                        account=self.account.name,
                        region=client.region,
                        ad=result.availability_domain,
                        shape=result.shape,
                        instance_id=result.instance_id,
                        public_ip=result.public_ip,
                    ),
                )
                return

            except Exception as exc:
                category = classify_oci_error(exc)
                err_text = str(exc)
                self.state_store.record_attempt(
                    self.account.name,
                    error=err_text,
                    combo=combo_key,
                    timezone_name=self.config.timezone,
                )
                day_attempt, total_attempt = self.state_store.get_combo_counts(
                    self.account.name,
                    combo_key,
                    timezone_name=self.config.timezone,
                )

                if category == ErrorCategory.CAPACITY:
                    rate_limit_streak = 0
                    delay = retry_cfg.interval_seconds + random.uniform(0, retry_cfg.jitter_seconds)
                    logger.info(
                        t(
                            "log_capacity",
                            lang,
                            account=self.account.name,
                            target=target.name,
                            ad=ad,
                            day_attempt=day_attempt,
                            total_attempt=total_attempt,
                            delay=delay,
                        )
                    )
                    if self._sleep(delay):
                        break

                elif category == ErrorCategory.RATE_LIMIT:
                    rate_limit_streak += 1
                    delay = compute_backoff_seconds(
                        rate_limit_streak,
                        retry_cfg.backoff_base_seconds,
                        retry_cfg.backoff_max_seconds,
                        retry_cfg.jitter_seconds,
                    )
                    logger.warning(
                        t(
                            "log_rate_limit",
                            lang,
                            account=self.account.name,
                            target=target.name,
                            ad=ad,
                            day_attempt=day_attempt,
                            total_attempt=total_attempt,
                            streak=rate_limit_streak,
                            delay=delay,
                        )
                    )
                    if self._sleep(delay):
                        break

                elif category in (ErrorCategory.QUOTA, ErrorCategory.AUTH):
                    logger.error(
                        t(
                            "log_fatal",
                            lang,
                            account=self.account.name,
                            category=category.value,
                            error=err_text,
                        )
                    )
                    self.state_store.record_error(
                        self.account.name, category.value, err_text, combo=combo_key
                    )
                    self.state_store.mark_stopped_error(self.account.name, err_text)
                    self.notifier.send(
                        t("notify_error_subject", lang, account=self.account.name),
                        t("notify_error_body", lang, account=self.account.name, error=err_text),
                    )
                    return

                else:
                    rate_limit_streak = 0
                    self.state_store.record_error(
                        self.account.name, category.value, err_text, combo=combo_key
                    )
                    delay = retry_cfg.interval_seconds + random.uniform(0, retry_cfg.jitter_seconds)
                    logger.warning(
                        t(
                            "log_transient",
                            lang,
                            account=self.account.name,
                            target=target.name,
                            ad=ad,
                            day_attempt=day_attempt,
                            total_attempt=total_attempt,
                            category=category.value,
                            error=err_text,
                            delay=delay,
                        )
                    )
                    if self._sleep(delay):
                        break

        self.state_store.mark_idle_if_running(self.account.name)


def run_accounts(
    config: AppConfig,
    config_path: Path = DEFAULT_CONFIG_PATH,
    state_path: Path = DEFAULT_STATE_PATH,
    stop_event: threading.Event | None = None,
    client_factory: Callable[[AccountConfig], OciClientWrapper] = OciClientWrapper,
    bot_factory: Callable[..., TelegramBotRunner] = TelegramBotRunner,
) -> None:
    """Spawn independent worker threads for all enabled accounts."""
    stop = stop_event or threading.Event()
    state_store = StateStore(state_path)
    notifier = build_notifier(config.notifications)
    config_lock = threading.Lock()

    def _disable_account_on_success(account_name: str) -> None:
        with config_lock:
            for acct in config.accounts:
                if acct.name == account_name:
                    acct.enabled = False
            save_config(config, config_path)

    threads: list[threading.Thread] = []
    for account in config.accounts:
        if not account.enabled:
            continue
        worker = AccountWorker(
            account=account,
            config=config,
            state_store=state_store,
            notifier=notifier,
            stop_event=stop,
            on_account_succeeded=_disable_account_on_success,
            client_factory=client_factory,
        )
        thread = threading.Thread(
            target=worker.run,
            name=f"worker-{account.name}",
            daemon=True,
        )
        threads.append(thread)
        thread.start()

    bot_thread: threading.Thread | None = None
    tg_cfg = config.notifications.telegram
    if tg_cfg.enabled and tg_cfg.bot_menu_enabled and tg_cfg.bot_token and tg_cfg.chat_id:
        bot_runner = bot_factory(
            bot_token=tg_cfg.bot_token,
            chat_id=tg_cfg.chat_id,
            state_store=state_store,
            lang=config.language,
            timezone_name=config.timezone,
            stop_event=stop,
            allowed_chat_ids=tg_cfg.allowed_chat_ids,
        )
        bot_thread = threading.Thread(
            target=bot_runner.run,
            name="telegram-bot-menu",
            daemon=True,
        )
        bot_thread.start()

    keepalive_logged = False
    try:
        while any(t.is_alive() for t in threads) or (
            bot_thread is not None and not stop.is_set()
        ):
            workers_alive = False
            for t_item in threads:
                t_item.join(timeout=0.5)
                if t_item.is_alive():
                    workers_alive = True
            if not workers_alive and bot_thread is not None and not stop.is_set():
                if not keepalive_logged:
                    logger.info(
                        "All account workers finished. Telegram Bot interactive menu remains online until stopped."
                    )
                    keepalive_logged = True
                stop.wait(timeout=0.5)
    except KeyboardInterrupt:
        stop.set()
    finally:
        for t_item in threads:
            t_item.join(timeout=5.0)
        if bot_thread is not None:
            bot_thread.join(timeout=2.0)
