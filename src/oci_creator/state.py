"""Thread-safe local state persistence (`state.json`)."""

from __future__ import annotations

import ast
import json
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone as dt_timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from oci_creator.config import DEFAULT_STATE_PATH, resolve_tz

AccountStatus = Literal["idle", "running", "succeeded", "stopped_error"]
DAILY_RETENTION_DAYS = 30
MAX_ERROR_LOGS = 10


def utc_now_iso() -> str:
    return datetime.now(dt_timezone.utc).isoformat()


def _fmt_num(val: float) -> str:
    return str(int(val)) if float(val).is_integer() else f"{val:g}"


def format_ad_short(availability_domain: str) -> str:
    """Shorten OCI availability domain like 'Uocm:US-PHOENIX-1-AD-1' to 'AD-1'."""
    match = re.search(r"(AD-\d+)$", availability_domain.strip())
    if match:
        return match.group(1)
    if ":" in availability_domain:
        return availability_domain.split(":")[-1]
    return availability_domain


def format_combo_key(account_name: str, target: Any, availability_domain: str) -> str:
    """Format canonical combo key: '{account} | {shape} {ocpus}C/{mem}G @ {ad}'."""
    shape = getattr(target, "shape", str(target))
    ocpus = getattr(target, "ocpus", None)
    mem = getattr(target, "memory_in_gbs", None)
    ad_short = format_ad_short(availability_domain)
    if "Flex" in shape and ocpus is not None and mem is not None:
        spec = f"{shape} {_fmt_num(ocpus)}C/{_fmt_num(mem)}G"
    else:
        spec = shape
    return f"{account_name} | {spec} @ {ad_short}"


def summarize_error_message(raw_error: str, max_len: int = 200) -> str:
    """Extract concise status/code/message from OCI ServiceError strings or plain text."""
    text = (raw_error or "").strip()
    if not text:
        return ""
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = ast.literal_eval(text)
            if isinstance(parsed, dict):
                status = parsed.get("status")
                code = parsed.get("code")
                msg = parsed.get("message")
                prefix_parts = [str(p) for p in (status, code) if p is not None and str(p)]
                prefix = f"[{' '.join(prefix_parts)}] " if prefix_parts else ""
                if msg:
                    text = f"{prefix}{msg}"
        except (ValueError, SyntaxError):
            pass
    collapsed = " ".join(text.split())
    if len(collapsed) > max_len:
        return collapsed[: max_len - 3] + "..."
    return collapsed


class CreatedInstanceInfo(BaseModel):
    """Details of a successfully provisioned OCI instance."""

    instance_id: str
    display_name: str
    shape: str
    availability_domain: str
    public_ip: str
    created_at: str = Field(default_factory=utc_now_iso)


class ComboStats(BaseModel):
    """Attempt counters for a single (account, spec, AD) combination."""

    total: int = 0
    daily: dict[str, int] = Field(default_factory=dict)


class SuccessLogEntry(BaseModel):
    """Historical record of a successful instance launch."""

    combo: str
    instance_id: str
    display_name: str
    shape: str
    availability_domain: str
    public_ip: str
    created_at: str = Field(default_factory=utc_now_iso)


class ErrorLogEntry(BaseModel):
    """Filtered error record (excludes normal capacity and 429 rate-limit responses)."""

    category: str
    combo: str | None = None
    message: str
    occurred_at: str = Field(default_factory=utc_now_iso)


class AccountState(BaseModel):
    """Persisted runtime state for a single OCI account."""

    status: AccountStatus = "idle"
    attempts: int = 0
    last_attempt_at: str | None = None
    last_error: str | None = None
    created_instance: CreatedInstanceInfo | None = None
    combo_stats: dict[str, ComboStats] = Field(default_factory=dict)
    success_logs: list[SuccessLogEntry] = Field(default_factory=list)
    error_logs: list[ErrorLogEntry] = Field(default_factory=list)


class StateFile(BaseModel):
    """Root state.json schema."""

    accounts: dict[str, AccountState] = Field(default_factory=dict)


def _prune_daily_counts(daily: dict[str, int], reference_day: date, keep_days: int = DAILY_RETENTION_DAYS) -> None:
    cutoff = reference_day - timedelta(days=max(0, keep_days - 1))
    stale_keys: list[str] = []
    for k in daily:
        try:
            d = date.fromisoformat(k)
            if d < cutoff:
                stale_keys.append(k)
        except ValueError:
            stale_keys.append(k)
    for k in stale_keys:
        daily.pop(k, None)


class StateStore:
    """Thread-safe manager for reading and updating state.json."""

    def __init__(self, path: Path = DEFAULT_STATE_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._state = self._load_unlocked()

    def _load_unlocked(self) -> StateFile:
        if not self.path.exists():
            return StateFile()
        raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        return StateFile.model_validate(raw)

    def _save_unlocked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f".{self.path.name}.tmp")
        tmp_path.write_text(
            self._state.model_dump_json(indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.path)

    def get_account(self, name: str) -> AccountState:
        with self._lock:
            return self._state.accounts.get(name, AccountState()).model_copy(deep=True)

    def all_accounts(self) -> dict[str, AccountState]:
        with self._lock:
            return {k: v.model_copy(deep=True) for k, v in self._state.accounts.items()}

    def set_running(self, name: str) -> None:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            acct.status = "running"
            self._save_unlocked()

    def record_attempt(
        self,
        name: str,
        error: str | None = None,
        combo: str | None = None,
        timezone_name: str = "local",
        now: datetime | None = None,
    ) -> int:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            acct.attempts += 1
            current_utc = now.astimezone(dt_timezone.utc) if now else datetime.now(dt_timezone.utc)
            acct.last_attempt_at = current_utc.isoformat()
            acct.last_error = error
            if combo:
                stats = acct.combo_stats.setdefault(combo, ComboStats())
                stats.total += 1
                local_dt = current_utc.astimezone(resolve_tz(timezone_name))
                day_key = local_dt.strftime("%Y-%m-%d")
                stats.daily[day_key] = stats.daily.get(day_key, 0) + 1
                _prune_daily_counts(stats.daily, local_dt.date(), DAILY_RETENTION_DAYS)
            self._save_unlocked()
            return acct.attempts

    def get_combo_counts(
        self,
        name: str,
        combo: str,
        timezone_name: str = "local",
        now: datetime | None = None,
    ) -> tuple[int, int]:
        """Return (today_count, total_count) for a specific combo on an account."""
        current_utc = now.astimezone(dt_timezone.utc) if now else datetime.now(dt_timezone.utc)
        day_key = current_utc.astimezone(resolve_tz(timezone_name)).strftime("%Y-%m-%d")
        with self._lock:
            acct = self._state.accounts.get(name)
            if not acct:
                return 0, 0
            stats = acct.combo_stats.get(combo)
            if not stats:
                return 0, 0
            return stats.daily.get(day_key, 0), stats.total

    def record_error(
        self,
        name: str,
        category: str,
        error: str,
        combo: str | None = None,
        max_entries: int = MAX_ERROR_LOGS,
    ) -> None:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            entry = ErrorLogEntry(
                category=category,
                combo=combo,
                message=summarize_error_message(error),
            )
            acct.error_logs.append(entry)
            if len(acct.error_logs) > max_entries:
                acct.error_logs = acct.error_logs[-max_entries:]
            self._save_unlocked()

    def mark_succeeded(
        self,
        name: str,
        info: CreatedInstanceInfo,
        combo: str | None = None,
    ) -> None:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            acct.status = "succeeded"
            acct.last_error = None
            acct.created_instance = info
            resolved_combo = combo or f"{name} | {info.shape} @ {format_ad_short(info.availability_domain)}"
            acct.success_logs.append(
                SuccessLogEntry(
                    combo=resolved_combo,
                    instance_id=info.instance_id,
                    display_name=info.display_name,
                    shape=info.shape,
                    availability_domain=info.availability_domain,
                    public_ip=info.public_ip,
                    created_at=info.created_at,
                )
            )
            self._save_unlocked()

    def mark_stopped_error(self, name: str, error: str) -> None:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            acct.status = "stopped_error"
            acct.last_error = error
            self._save_unlocked()

    def mark_idle_if_running(self, name: str) -> None:
        with self._lock:
            acct = self._state.accounts.get(name)
            if acct and acct.status == "running":
                acct.status = "idle"
                self._save_unlocked()
