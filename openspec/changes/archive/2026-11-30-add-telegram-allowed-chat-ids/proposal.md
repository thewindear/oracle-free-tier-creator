# Proposal

## Why

目前 Telegram 交互式日志菜单仅允许与 `notifications.telegram.chat_id` 完全一致的单一会话访问，当用户希望授权多名好友或协作者各自通过私聊机器人查询日志时，其他人的请求会被鉴权拦截而无法返回数据。通过新增 `allowed_chat_ids` 私聊白名单配置，可在不暴露给陌生人的前提下支持多用户独立私聊使用菜单。

## What Changes

- **新增 Telegram 菜单多用户白名单配置**：
  - 在 `notifications.telegram` 下新增可选列表字段 `allowed_chat_ids`（默认空列表 `[]`，完全兼容现有 `config.yaml`）。
  - 在配置元数据注册表补充中英文说明，并在 `oci-creator config show` / `config edit` / `config set`（支持逗号分隔列表）与 `init` 向导中支持配置。
- **支持白名单多会话鉴权与按来源回复**：
  - `TelegramBotRunner` 允许 `chat_id` 与 `allowed_chat_ids` 并集内的所有授权会话调用菜单与快捷命令，并将菜单与报表直接回复到触发请求的对应 `chat_id` 会话。
  - 主动推送通知（成功创建 / 致命异常）仍默认发送至主 `chat_id`。

## Capabilities

### New Capabilities
<!-- 无独立新能力目录，均归属既有能力扩展 -->

### Modified Capabilities
- `multi-account-config`: 新增 `notifications.telegram.allowed_chat_ids` 配置项、元数据说明与逗号分隔列表的 CLI 点分路径更新支持。
- `telegram-bot-menu`: 扩展 `REQ-TGM-01` 访问控制，允许 `chat_id` 与 `allowed_chat_ids` 白名单内的多个会话同时使用菜单并各自接收回复。

## Impact

- 修改 `src/oci_creator/config.py`、`src/oci_creator/config_meta.py`、`src/oci_creator/cli.py`。
- 修改 `src/oci_creator/telegram_bot.py`、`src/oci_creator/runner.py`。
- 更新 `config.example.yaml`、`README.md` 及对应单元测试。
