"""Telegram and Webhook notification dispatchers."""

from __future__ import annotations

import logging
from typing import Protocol

import requests

from oci_creator.config import NotificationConfig

logger = logging.getLogger("oci_creator")


class Notifier(Protocol):
    """Notification interface."""

    def send(self, subject: str, body: str) -> None:
        ...


class TelegramNotifier:
    """Send notifications via Telegram Bot API."""

    def __init__(self, bot_token: str, chat_id: str, timeout: float = 10.0) -> None:
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.timeout = timeout

    def send(self, subject: str, body: str) -> None:
        if not self.bot_token or not self.chat_id:
            return
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        text = f"{subject}\n\n{body}"
        try:
            resp = requests.post(
                url,
                json={"chat_id": self.chat_id, "text": text},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Telegram notification failed: %s", exc)


class WebhookNotifier:
    """Send notifications via generic HTTP POST JSON webhook."""

    def __init__(
        self, url: str, headers: dict[str, str] | None = None, timeout: float = 10.0
    ) -> None:
        self.url = url
        self.headers = headers or {}
        self.timeout = timeout

    def send(self, subject: str, body: str) -> None:
        if not self.url:
            return
        try:
            resp = requests.post(
                self.url,
                json={"subject": subject, "body": body, "text": f"{subject}\n{body}"},
                headers=self.headers,
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Webhook notification failed: %s", exc)


class CompositeNotifier:
    """Broadcast notifications to all enabled notifiers without raising."""

    def __init__(self, notifiers: list[Notifier]) -> None:
        self.notifiers = notifiers

    def send(self, subject: str, body: str) -> None:
        for notifier in self.notifiers:
            try:
                notifier.send(subject, body)
            except Exception as exc:
                logger.warning("Notifier error: %s", exc)


def build_notifier(cfg: NotificationConfig) -> CompositeNotifier:
    """Instantiate enabled notifiers from NotificationConfig."""
    notifiers: list[Notifier] = []
    if cfg.telegram.enabled:
        notifiers.append(TelegramNotifier(cfg.telegram.bot_token, cfg.telegram.chat_id))
    if cfg.webhook.enabled:
        notifiers.append(WebhookNotifier(cfg.webhook.url, cfg.webhook.headers))
    return CompositeNotifier(notifiers)
