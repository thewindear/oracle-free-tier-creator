"""Interactive Telegram Bot long-polling service and log report formatters."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Any

import requests

from oci_creator.config import resolve_tz
from oci_creator.state import AccountState, StateStore, summarize_error_message

logger = logging.getLogger("oci_creator")

MAX_MESSAGE_LEN = 4000


def split_telegram_message(text: str, limit: int = MAX_MESSAGE_LEN) -> list[str]:
    """Split a long message along line boundaries so each chunk fits Telegram limits."""
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current_lines: list[str] = []
    current_len = 0

    for line in text.splitlines():
        while len(line) > limit:
            if current_lines:
                chunks.append("\n".join(current_lines))
                current_lines = []
                current_len = 0
            chunks.append(line[:limit])
            line = line[limit:]

        added_len = len(line) + (1 if current_lines else 0)
        if current_len + added_len > limit:
            chunks.append("\n".join(current_lines))
            current_lines = [line]
            current_len = len(line)
        else:
            current_lines.append(line)
            current_len += added_len

    if current_lines:
        chunks.append("\n".join(current_lines))

    return chunks or [""]


def today_key(timezone_name: str = "local", now: datetime | None = None) -> str:
    current = (now or datetime.now(dt_timezone.utc)).astimezone(resolve_tz(timezone_name))
    return current.strftime("%Y-%m-%d")


def recent_day_keys(
    timezone_name: str = "local",
    days: int = 7,
    now: datetime | None = None,
) -> list[str]:
    current = (now or datetime.now(dt_timezone.utc)).astimezone(resolve_tz(timezone_name)).date()
    return [(current - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]


def format_timestamp_local(iso_str: str | None, timezone_name: str = "local") -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_timezone.utc)
        return dt.astimezone(resolve_tz(timezone_name)).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso_str


_STATUS_LABELS_ZH = {
    "idle": "空闲",
    "running": "运行中",
    "succeeded": "已成功",
    "stopped_error": "异常停止",
}


def _format_status(status: str, lang: str) -> str:
    if lang == "zh":
        return _STATUS_LABELS_ZH.get(status, status)
    return status


def render_request_summary(
    accounts: dict[str, AccountState],
    lang: str = "zh",
    timezone_name: str = "local",
    now: datetime | None = None,
) -> str:
    today = today_key(timezone_name, now=now)
    if not accounts or all(a.attempts == 0 and not a.combo_stats for a in accounts.values()):
        return (
            "📊 请求日志\n暂无申请尝试记录。"
            if lang == "zh"
            else "📊 Request Logs\nNo launch attempts recorded yet."
        )

    lines: list[str] = [
        f"📊 请求日志（今日：{today}）"
        if lang == "zh"
        else f"📊 Request Logs (Today: {today})"
    ]
    global_today = 0
    global_total = 0

    for acct_name, acct in accounts.items():
        lines.append("")
        lines.append(f"👤 {acct_name} ({_format_status(acct.status, lang)})")
        if acct.combo_stats:
            acct_today = 0
            acct_total = 0
            for combo, stats in acct.combo_stats.items():
                d_count = stats.daily.get(today, 0)
                acct_today += d_count
                acct_total += stats.total
                if lang == "zh":
                    lines.append(f"  • {combo}\n    今日: {d_count} 次 | 总计: {stats.total} 次")
                else:
                    lines.append(f"  • {combo}\n    Today: {d_count} | Total: {stats.total}")
            global_today += acct_today
            global_total += acct_total
            if lang == "zh":
                lines.append(f"  ↳ 账号小计：今日 {acct_today} 次 | 总计 {acct_total} 次")
            else:
                lines.append(f"  ↳ Account subtotal: Today {acct_today} | Total {acct_total}")
        else:
            global_total += acct.attempts
            if lang == "zh":
                lines.append(f"  • 历史累计尝试：{acct.attempts} 次（升级前暂无组合明细）")
            else:
                lines.append(f"  • Legacy total attempts: {acct.attempts}")

    lines.append("")
    if lang == "zh":
        lines.append(f"📌 全局汇总：今日 {global_today} 次 | 累计 {global_total} 次")
    else:
        lines.append(f"📌 Global total: Today {global_today} | All-time {global_total}")
    return "\n".join(lines)


def render_request_daily_7d(
    accounts: dict[str, AccountState],
    lang: str = "zh",
    timezone_name: str = "local",
    now: datetime | None = None,
) -> str:
    days = recent_day_keys(timezone_name, days=7, now=now)
    has_combo = any(a.combo_stats for a in accounts.values())
    if not has_combo:
        return (
            "📅 近 7 天每日明细\n暂无组合级每日统计记录。"
            if lang == "zh"
            else "📅 Last 7 Days Breakdown\nNo per-combo daily statistics recorded yet."
        )

    lines: list[str] = [
        "📅 近 7 天每日尝试明细"
        if lang == "zh"
        else "📅 Last 7 Days Attempt Breakdown"
    ]
    for acct_name, acct in accounts.items():
        if not acct.combo_stats:
            continue
        lines.append("")
        lines.append(f"👤 {acct_name}")
        for combo, stats in acct.combo_stats.items():
            day_parts: list[str] = []
            seven_day_sum = 0
            for d in days:
                cnt = stats.daily.get(d, 0)
                if cnt > 0:
                    day_parts.append(f"{d[5:]}: {cnt}")
                    seven_day_sum += cnt
            detail = ", ".join(day_parts) if day_parts else ("无记录" if lang == "zh" else "none")
            if lang == "zh":
                lines.append(
                    f"  • {combo}\n    近7天({seven_day_sum}次): {detail} | 累计总计: {stats.total} 次"
                )
            else:
                lines.append(
                    f"  • {combo}\n    7d({seven_day_sum}): {detail} | Total: {stats.total}"
                )
    return "\n".join(lines)


def render_success_logs(
    accounts: dict[str, AccountState],
    lang: str = "zh",
    timezone_name: str = "local",
) -> str:
    lines: list[str] = [
        "✅ 成功日志" if lang == "zh" else "✅ Success Logs"
    ]
    found_any = False

    for acct_name, acct in accounts.items():
        entries = list(acct.success_logs)
        if not entries and acct.created_instance is not None:
            ci = acct.created_instance
            from oci_creator.state import SuccessLogEntry, format_ad_short

            entries = [
                SuccessLogEntry(
                    combo=f"{acct_name} | {ci.shape} @ {format_ad_short(ci.availability_domain)}",
                    instance_id=ci.instance_id,
                    display_name=ci.display_name,
                    shape=ci.shape,
                    availability_domain=ci.availability_domain,
                    public_ip=ci.public_ip,
                    created_at=ci.created_at,
                )
            ]
        if not entries:
            continue
        found_any = True
        lines.append("")
        lines.append(f"👤 {acct_name} ({len(entries)})")
        for idx, entry in enumerate(entries, start=1):
            ts = format_timestamp_local(entry.created_at, timezone_name)
            if lang == "zh":
                lines.append(
                    f"  {idx}. {entry.combo}\n"
                    f"     公网 IP: {entry.public_ip} | 时间: {ts}\n"
                    f"     实例 ID: {entry.instance_id}"
                )
            else:
                lines.append(
                    f"  {idx}. {entry.combo}\n"
                    f"     Public IP: {entry.public_ip} | Time: {ts}\n"
                    f"     Instance ID: {entry.instance_id}"
                )

    if not found_any:
        return (
            "✅ 成功日志\n暂无成功创建的实例记录。"
            if lang == "zh"
            else "✅ Success Logs\nNo successful instance creations recorded yet."
        )
    return "\n".join(lines)


def render_error_logs(
    accounts: dict[str, AccountState],
    lang: str = "zh",
    timezone_name: str = "local",
) -> str:
    if not accounts:
        return (
            "🚨 报错日志\n暂无账号运行记录。"
            if lang == "zh"
            else "🚨 Error Logs\nNo account runtime records yet."
        )

    lines: list[str] = [
        "🚨 报错日志" if lang == "zh" else "🚨 Error Logs"
    ]

    for acct_name, acct in accounts.items():
        lines.append("")
        if acct.status == "stopped_error":
            lines.append(
                f"❌ {acct_name}: 异常停止"
                if lang == "zh"
                else f"❌ {acct_name}: Stopped on Error"
            )
            if acct.error_logs:
                latest = acct.error_logs[-1]
                ts = format_timestamp_local(latest.occurred_at, timezone_name)
                combo_part = f" | {latest.combo}" if latest.combo else ""
                lines.append(f"   [{latest.category}{combo_part}] {ts}")
                lines.append(f"   {latest.message}")
            elif acct.last_error:
                lines.append(f"   {summarize_error_message(acct.last_error)}")
        elif acct.error_logs:
            recent = acct.error_logs[-3:]
            lines.append(
                f"⚠️ {acct_name}: 曾有报错（已恢复，最近 {len(recent)} 条）"
                if lang == "zh"
                else f"⚠️ {acct_name}: Recovered from errors (last {len(recent)})"
            )
            for entry in recent:
                ts = format_timestamp_local(entry.occurred_at, timezone_name)
                combo_part = f" | {entry.combo}" if entry.combo else ""
                lines.append(f"   • [{entry.category}{combo_part}] {ts}")
                lines.append(f"     {entry.message}")
        else:
            lines.append(
                f"✅ {acct_name}: 无报错"
                if lang == "zh"
                else f"✅ {acct_name}: No errors"
            )

    return "\n".join(lines)


class TelegramBotRunner:
    """Long-polling Telegram Bot menu handler (no inbound port or backend needed)."""

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        state_store: StateStore,
        lang: str = "zh",
        timezone_name: str = "local",
        stop_event: threading.Event | None = None,
        poll_timeout: int = 15,
        session: requests.Session | None = None,
        allowed_chat_ids: list[str] | None = None,
    ) -> None:
        self.bot_token = bot_token
        self.chat_id = str(chat_id).strip()
        self.allowed_chat_ids: set[str] = {
            str(cid).strip()
            for cid in ([self.chat_id] + list(allowed_chat_ids or []))
            if str(cid).strip()
        }
        self.state_store = state_store
        self.lang = lang
        self.timezone_name = timezone_name
        self.stop_event = stop_event or threading.Event()
        self.poll_timeout = poll_timeout
        self.session = session or requests.Session()
        self._offset: int | None = None

    def _api_url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.bot_token}/{method}"

    def _reply_keyboard(self) -> dict[str, Any]:
        buttons = (
            [[{"text": "📋 申请日志"}, {"text": "🚨 报错日志"}]]
            if self.lang == "zh"
            else [[{"text": "📋 Apply Logs"}, {"text": "🚨 Error Logs"}]]
        )
        return {
            "keyboard": buttons,
            "resize_keyboard": True,
            "is_persistent": True,
        }

    def _apply_submenu_inline(self) -> dict[str, Any]:
        buttons = (
            [
                [
                    {"text": "📊 请求日志", "callback_data": "cb:req_summary"},
                    {"text": "✅ 成功日志", "callback_data": "cb:success_logs"},
                ]
            ]
            if self.lang == "zh"
            else [
                [
                    {"text": "📊 Request Logs", "callback_data": "cb:req_summary"},
                    {"text": "✅ Success Logs", "callback_data": "cb:success_logs"},
                ]
            ]
        )
        return {"inline_keyboard": buttons}

    def _request_summary_inline(self) -> dict[str, Any]:
        label = "📅 近 7 天明细" if self.lang == "zh" else "📅 Last 7 Days"
        return {"inline_keyboard": [[{"text": label, "callback_data": "cb:req_daily_7d"}]]}

    def _request_daily_inline(self) -> dict[str, Any]:
        label = "📊 返回今日/总计汇总" if self.lang == "zh" else "📊 Back to Today/Total"
        return {"inline_keyboard": [[{"text": label, "callback_data": "cb:req_summary"}]]}

    def register_commands(self) -> None:
        commands = (
            [
                {"command": "menu", "description": "打开日志主菜单"},
                {"command": "requests", "description": "查看请求日志（今日/总计）"},
                {"command": "success", "description": "查看成功创建日志"},
                {"command": "errors", "description": "查看账号报错状态"},
            ]
            if self.lang == "zh"
            else [
                {"command": "menu", "description": "Open log menu"},
                {"command": "requests", "description": "View request logs (today/total)"},
                {"command": "success", "description": "View successful launch logs"},
                {"command": "errors", "description": "View account error logs"},
            ]
        )
        try:
            resp = self.session.post(
                self._api_url("setMyCommands"),
                json={"commands": commands},
                timeout=10.0,
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Telegram setMyCommands failed: %s", exc)

    def send_text(
        self,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        target_chat_id: str | None = None,
    ) -> None:
        dest_chat_id = (target_chat_id or self.chat_id).strip()
        chunks = split_telegram_message(text, limit=MAX_MESSAGE_LEN)
        for idx, chunk in enumerate(chunks):
            payload: dict[str, Any] = {
                "chat_id": dest_chat_id,
                "text": chunk,
            }
            if reply_markup is not None and idx == len(chunks) - 1:
                payload["reply_markup"] = reply_markup
            try:
                resp = self.session.post(
                    self._api_url("sendMessage"),
                    json=payload,
                    timeout=10.0,
                )
                resp.raise_for_status()
            except Exception as exc:
                logger.warning("Telegram sendMessage failed: %s", exc)

    def answer_callback(self, callback_query_id: str) -> None:
        try:
            self.session.post(
                self._api_url("answerCallbackQuery"),
                json={"callback_query_id": callback_query_id},
                timeout=10.0,
            )
        except Exception as exc:
            logger.warning("Telegram answerCallbackQuery failed: %s", exc)

    def _send_main_menu(self, target_chat_id: str | None = None) -> None:
        text = (
            "请选择要查看的日志类型："
            if self.lang == "zh"
            else "Select a log category from the keyboard below:"
        )
        self.send_text(text, reply_markup=self._reply_keyboard(), target_chat_id=target_chat_id)

    def _send_apply_submenu(self, target_chat_id: str | None = None) -> None:
        text = (
            "📂 申请日志 — 请选择要查看的子菜单："
            if self.lang == "zh"
            else "📂 Apply Logs — choose a view:"
        )
        self.send_text(text, reply_markup=self._apply_submenu_inline(), target_chat_id=target_chat_id)

    def _send_request_summary(self, target_chat_id: str | None = None) -> None:
        accounts = self.state_store.all_accounts()
        text = render_request_summary(accounts, lang=self.lang, timezone_name=self.timezone_name)
        self.send_text(text, reply_markup=self._request_summary_inline(), target_chat_id=target_chat_id)

    def _send_request_daily_7d(self, target_chat_id: str | None = None) -> None:
        accounts = self.state_store.all_accounts()
        text = render_request_daily_7d(accounts, lang=self.lang, timezone_name=self.timezone_name)
        self.send_text(text, reply_markup=self._request_daily_inline(), target_chat_id=target_chat_id)

    def _send_success_logs(self, target_chat_id: str | None = None) -> None:
        accounts = self.state_store.all_accounts()
        text = render_success_logs(accounts, lang=self.lang, timezone_name=self.timezone_name)
        self.send_text(text, target_chat_id=target_chat_id)

    def _send_error_logs(self, target_chat_id: str | None = None) -> None:
        accounts = self.state_store.all_accounts()
        text = render_error_logs(accounts, lang=self.lang, timezone_name=self.timezone_name)
        self.send_text(text, target_chat_id=target_chat_id)

    def handle_update(self, update: dict[str, Any]) -> None:
        """Process a single Telegram update dict after strict chat_id whitelist authorization."""
        if "message" in update and isinstance(update["message"], dict):
            msg = update["message"]
            chat_id = str((msg.get("chat") or {}).get("id", "")).strip()
            if not chat_id or chat_id not in self.allowed_chat_ids:
                return
            text = (msg.get("text") or "").strip()
            cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""

            if cmd in {"/start", "/menu"}:
                self._send_main_menu(target_chat_id=chat_id)
            elif cmd == "/requests":
                self._send_request_summary(target_chat_id=chat_id)
            elif cmd == "/success":
                self._send_success_logs(target_chat_id=chat_id)
            elif cmd == "/errors":
                self._send_error_logs(target_chat_id=chat_id)
            elif text in {"📋 申请日志", "申请日志", "📋 Apply Logs", "Apply Logs"}:
                self._send_apply_submenu(target_chat_id=chat_id)
            elif text in {"🚨 报错日志", "报错日志", "🚨 Error Logs", "Error Logs"}:
                self._send_error_logs(target_chat_id=chat_id)
            return

        if "callback_query" in update and isinstance(update["callback_query"], dict):
            cb = update["callback_query"]
            cb_id = str(cb.get("id", ""))
            msg = cb.get("message") or {}
            chat_id = str((msg.get("chat") or {}).get("id", "")).strip()
            if not chat_id or chat_id not in self.allowed_chat_ids:
                return
            data = str(cb.get("data", ""))
            if cb_id:
                self.answer_callback(cb_id)
            if data == "cb:req_summary":
                self._send_request_summary(target_chat_id=chat_id)
            elif data == "cb:req_daily_7d":
                self._send_request_daily_7d(target_chat_id=chat_id)
            elif data == "cb:success_logs":
                self._send_success_logs(target_chat_id=chat_id)

    def poll_once(self) -> None:
        params: dict[str, Any] = {
            "timeout": self.poll_timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if self._offset is not None:
            params["offset"] = self._offset

        try:
            resp = self.session.get(
                self._api_url("getUpdates"),
                params=params,
                timeout=float(self.poll_timeout) + 10.0,
            )
            if resp.status_code == 409:
                logger.warning(
                    "Telegram getUpdates returned 409 Conflict (another instance may be polling this token). Backing off 10s."
                )
                self.stop_event.wait(timeout=10.0)
                return
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            if not self.stop_event.is_set():
                logger.warning("Telegram long-polling error: %s", exc)
                self.stop_event.wait(timeout=5.0)
            return

        if not isinstance(payload, dict) or not payload.get("ok"):
            return

        for update in payload.get("result") or []:
            if isinstance(update, dict):
                uid = update.get("update_id")
                if isinstance(uid, int):
                    self._offset = uid + 1
                self.handle_update(update)

    def run(self) -> None:
        if not self.bot_token or not self.chat_id:
            return
        self.register_commands()
        logger.info("Telegram Bot interactive menu polling started.")
        while not self.stop_event.is_set():
            self.poll_once()
        logger.info("Telegram Bot interactive menu polling stopped.")
