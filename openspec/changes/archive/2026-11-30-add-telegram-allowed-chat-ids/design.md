# Design

## Context

`TelegramBotRunner` 目前将鉴权与发送目标都硬编码为单一 `self.chat_id`。需求动机与行为契约见 `proposal.md` 与 `specs/`。

## Goals / Non-Goals

**Goals:**
- 允许主 `chat_id` 与 `allowed_chat_ids` 白名单中的所有会话独立使用 Telegram 私聊菜单。
- 支持通过 `oci-creator config set`（逗号分隔）与 `config edit` / `init` 管理白名单，无需手改 `config.yaml`。

**Non-Goals:**
- 不改变单向主动推送通知（`TelegramNotifier`）仅发往主 `chat_id` 的默认行为。
- 不引入细粒度按账号隔离的多租户权限。

## Decisions

1. **白名单集合构造**：`TelegramBotRunner` 初始化时合并 `[chat_id] + (allowed_chat_ids or [])`，去重并转为字符串集合 `self.allowed_chat_ids`。
2. **按来源会话回复**：`handle_update` 提取消息或回调所属的 `chat_id`，若在 `self.allowed_chat_ids` 中，则将该 `chat_id` 作为 `target_chat_id` 传入 `_send_*` 与 `send_text` 方法，确保各自在自己的私聊窗口收到回复。
3. **CLI 列表赋值支持**：在 `config.py` 的 `set_config_by_dotpath` 中识别目标叶子字段当前值为 `list` 的情况，将逗号分隔字符串拆分为去空格后的字符串列表（`none` / `empty` / `""` 解析为 `[]`）。
