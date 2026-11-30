"""Tests for TelegramBotRunner long polling, authorization, menus, and log reports."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

from oci_creator.state import CreatedInstanceInfo, StateStore
from oci_creator.telegram_bot import (
    TelegramBotRunner,
    render_error_logs,
    render_request_daily_7d,
    render_request_summary,
    render_success_logs,
    split_telegram_message,
)


def _mock_resp(status_code: int = 200, json_data: dict | None = None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data or {"ok": True, "result": []}
    resp.raise_for_status = MagicMock()
    return resp


def test_split_telegram_message_respects_line_boundaries() -> None:
    lines = [f"line-{i:03d}: " + ("x" * 90) for i in range(60)]
    text = "\n".join(lines)
    chunks = split_telegram_message(text, limit=1000)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)
    assert "\n".join(chunks) == text


def test_bot_ignores_unauthorized_chat_id(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    session = MagicMock()
    session.post.return_value = _mock_resp()

    bot = TelegramBotRunner(
        bot_token="tok",
        chat_id="12345",
        state_store=store,
        session=session,
    )
    bot.handle_update({"message": {"chat": {"id": 99999}, "text": "/menu"}})
    bot.handle_update(
        {
            "callback_query": {
                "id": "cb1",
                "data": "cb:req_summary",
                "message": {"chat": {"id": 99999}},
            }
        }
    )
    session.post.assert_not_called()


def test_bot_routes_menu_commands_buttons_and_callbacks(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    store.record_attempt("us-01", combo="us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1", timezone_name="UTC")

    session = MagicMock()
    session.post.return_value = _mock_resp()
    bot = TelegramBotRunner(
        bot_token="tok",
        chat_id="12345",
        state_store=store,
        lang="zh",
        timezone_name="UTC",
        session=session,
    )

    bot.register_commands()
    assert "setMyCommands" in session.post.call_args_list[0].args[0]

    # /menu -> reply keyboard
    bot.handle_update({"message": {"chat": {"id": 12345}, "text": "/menu"}})
    payload = session.post.call_args_list[-1].kwargs["json"]
    assert "keyboard" in payload["reply_markup"]

    # Click "📋 申请日志" -> inline submenu
    bot.handle_update({"message": {"chat": {"id": 12345}, "text": "📋 申请日志"}})
    payload = session.post.call_args_list[-1].kwargs["json"]
    inline_data = [btn["callback_data"] for row in payload["reply_markup"]["inline_keyboard"] for btn in row]
    assert inline_data == ["cb:req_summary", "cb:success_logs"]

    # Callback cb:req_summary -> answers callback + sends summary with 7d button
    bot.handle_update(
        {
            "callback_query": {
                "id": "q1",
                "data": "cb:req_summary",
                "message": {"chat": {"id": 12345}},
            }
        }
    )
    assert "answerCallbackQuery" in session.post.call_args_list[-2].args[0]
    summary_payload = session.post.call_args_list[-1].kwargs["json"]
    assert "us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1" in summary_payload["text"]
    assert summary_payload["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "cb:req_daily_7d"

    # Callback cb:req_daily_7d -> 7 day breakdown
    bot.handle_update(
        {
            "callback_query": {
                "id": "q2",
                "data": "cb:req_daily_7d",
                "message": {"chat": {"id": 12345}},
            }
        }
    )
    assert "近 7 天" in session.post.call_args_list[-1].kwargs["json"]["text"]

    # /errors -> error logs
    bot.handle_update({"message": {"chat": {"id": 12345}, "text": "/errors"}})
    assert "✅ us-01: 无报错" in session.post.call_args_list[-1].kwargs["json"]["text"]


def test_bot_handles_409_conflict_gracefully(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    session = MagicMock()
    session.get.return_value = _mock_resp(status_code=409)
    stop_event = MagicMock(spec=threading.Event)
    stop_event.is_set.return_value = False

    bot = TelegramBotRunner(
        bot_token="tok",
        chat_id="12345",
        state_store=store,
        stop_event=stop_event,
        session=session,
    )
    bot.poll_once()
    stop_event.wait.assert_called_once_with(timeout=10.0)


def test_reports_empty_and_populated_bilingual_and_three_state_errors(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")

    # Empty states
    assert "暂无" in render_request_summary(store.all_accounts(), lang="zh")
    assert "No launch attempts" in render_request_summary(store.all_accounts(), lang="en")
    assert "暂无成功" in render_success_logs(store.all_accounts(), lang="zh")
    assert "No successful" in render_success_logs(store.all_accounts(), lang="en")
    assert "暂无账号" in render_error_logs(store.all_accounts(), lang="zh")

    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    combo1 = "acct-ok | VM.Standard.A1.Flex 2C/12G @ AD-1"
    store.record_attempt("acct-ok", combo=combo1, timezone_name="Asia/Shanghai", now=now - timedelta(days=1))
    store.record_attempt("acct-ok", combo=combo1, timezone_name="Asia/Shanghai", now=now)
    store.mark_succeeded(
        "acct-ok",
        CreatedInstanceInfo(
            instance_id="ocid1.instance.ok",
            display_name="acct-ok-arm",
            shape="VM.Standard.A1.Flex",
            availability_domain="AD-1",
            public_ip="1.2.3.4",
            created_at=now.isoformat(),
        ),
        combo=combo1,
    )

    # Account with recovered transient errors (4 errors -> should show last 3)
    for i in range(4):
        store.record_error("acct-warn", "TRANSIENT", f"timeout #{i}", combo="acct-warn | VM.Standard.E2.1.Micro @ AD-1")
    store.set_running("acct-warn")

    # Account stopped on fatal error
    store.record_error("acct-err", "AUTH", "{'status': 401, 'code': 'NotAuthenticated', 'message': 'Bad key'}")
    store.mark_stopped_error("acct-err", "Auth error")

    accounts = store.all_accounts()
    req_zh = render_request_summary(accounts, lang="zh", timezone_name="Asia/Shanghai", now=now)
    assert "今日: 1 次 | 总计: 2 次" in req_zh
    req_en = render_request_summary(accounts, lang="en", timezone_name="Asia/Shanghai", now=now)
    assert "Today: 1 | Total: 2" in req_en

    daily_zh = render_request_daily_7d(accounts, lang="zh", timezone_name="Asia/Shanghai", now=now)
    assert "11-30: 1" in daily_zh
    assert "11-29: 1" in daily_zh

    succ_zh = render_success_logs(accounts, lang="zh", timezone_name="Asia/Shanghai")
    assert "1.2.3.4" in succ_zh
    assert "ocid1.instance.ok" in succ_zh

    err_zh = render_error_logs(accounts, lang="zh", timezone_name="Asia/Shanghai")
    assert "✅ acct-ok: 无报错" in err_zh
    assert "⚠️ acct-warn: 曾有报错（已恢复，最近 3 条）" in err_zh
    assert "timeout #1" in err_zh
    assert "timeout #0" not in err_zh
    assert "❌ acct-err: 异常停止" in err_zh
    assert "[401 NotAuthenticated] Bad key" in err_zh


def test_bot_english_menu_commands_buttons_and_reports(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    store.record_attempt("us-01", combo="us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1", timezone_name="UTC")

    session = MagicMock()
    session.post.return_value = _mock_resp()
    bot = TelegramBotRunner(
        bot_token="tok",
        chat_id="12345",
        state_store=store,
        lang="en",
        timezone_name="UTC",
        session=session,
    )

    bot.register_commands()
    cmds = session.post.call_args_list[0].kwargs["json"]["commands"]
    assert cmds[0]["description"] == "Open log menu"

    bot.handle_update({"message": {"chat": {"id": 12345}, "text": "/menu"}})
    kb = session.post.call_args_list[-1].kwargs["json"]["reply_markup"]["keyboard"]
    assert kb == [[{"text": "📋 Apply Logs"}, {"text": "🚨 Error Logs"}]]

    bot.handle_update({"message": {"chat": {"id": 12345}, "text": "📋 Apply Logs"}})
    inline = session.post.call_args_list[-1].kwargs["json"]["reply_markup"]["inline_keyboard"]
    assert [b["text"] for b in inline[0]] == ["📊 Request Logs", "✅ Success Logs"]

    bot.handle_update({"message": {"chat": {"id": 12345}, "text": "🚨 Error Logs"}})
    err_text = session.post.call_args_list[-1].kwargs["json"]["text"]
    assert "✅ us-01: No errors" in err_text


def test_bot_allows_whitelisted_chat_ids_and_replies_to_sender(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    store.record_attempt("us-01", combo="us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1", timezone_name="UTC")

    session = MagicMock()
    session.post.return_value = _mock_resp()
    bot = TelegramBotRunner(
        bot_token="tok",
        chat_id="12345",
        allowed_chat_ids=["67890"],
        state_store=store,
        lang="zh",
        timezone_name="UTC",
        session=session,
    )

    # Friend in whitelist sends /requests -> reply goes to 67890
    bot.handle_update({"message": {"chat": {"id": 67890}, "text": "/requests"}})
    payload = session.post.call_args_list[-1].kwargs["json"]
    assert payload["chat_id"] == "67890"
    assert "us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1" in payload["text"]

    # Friend clicks inline callback -> reply goes to 67890
    bot.handle_update(
        {
            "callback_query": {
                "id": "cb_friend",
                "data": "cb:req_daily_7d",
                "message": {"chat": {"id": 67890}},
            }
        }
    )
    payload_cb = session.post.call_args_list[-1].kwargs["json"]
    assert payload_cb["chat_id"] == "67890"

    # Stranger 99999 is still blocked
    count_before = session.post.call_count
    bot.handle_update({"message": {"chat": {"id": 99999}, "text": "/menu"}})
    assert session.post.call_count == count_before
