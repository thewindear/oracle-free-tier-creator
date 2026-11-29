"""Thread-safe local state persistence (`state.json`)."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from oci_creator.config import DEFAULT_STATE_PATH

AccountStatus = Literal["idle", "running", "succeeded", "stopped_error"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CreatedInstanceInfo(BaseModel):
    """Details of a successfully provisioned OCI instance."""

    instance_id: str
    display_name: str
    shape: str
    availability_domain: str
    public_ip: str
    created_at: str = Field(default_factory=utc_now_iso)


class AccountState(BaseModel):
    """Persisted runtime state for a single OCI account."""

    status: AccountStatus = "idle"
    attempts: int = 0
    last_attempt_at: str | None = None
    last_error: str | None = None
    created_instance: CreatedInstanceInfo | None = None


class StateFile(BaseModel):
    """Root state.json schema."""

    accounts: dict[str, AccountState] = Field(default_factory=dict)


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
        self.path.write_text(
            self._state.model_dump_json(indent=2),
            encoding="utf-8",
        )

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

    def record_attempt(self, name: str, error: str | None = None) -> int:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            acct.attempts += 1
            acct.last_attempt_at = utc_now_iso()
            acct.last_error = error
            self._save_unlocked()
            return acct.attempts

    def mark_succeeded(self, name: str, info: CreatedInstanceInfo) -> None:
        with self._lock:
            acct = self._state.accounts.setdefault(name, AccountState())
            acct.status = "succeeded"
            acct.last_error = None
            acct.created_instance = info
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
