# Tasks

## 1. 配置模型、元数据与 CLI 支持

- [x] 1.1 在 `src/oci_creator/config.py` 的 `TelegramConfig` 新增 `allowed_chat_ids: list[str] = Field(default_factory=list)`，并在 `set_config_by_dotpath` 中支持逗号分隔字符串设置列表字段；在 `src/oci_creator/config_meta.py` 注册元数据并更新 `config.example.yaml`；在 `tests/test_config_and_meta.py` 补充测试并通过 `pytest tests/test_config_and_meta.py`。
- [x] 1.2 在 `src/oci_creator/cli.py` 的 `_global_rows`、`config_edit` 与 `init` 中支持 `notifications.telegram.allowed_chat_ids`，并在 `tests/test_cli.py` 补充测试并通过 `pytest tests/test_cli.py`。

## 2. Telegram Bot 白名单鉴权与按会话回复

- [x] 2.1 更新 `src/oci_creator/telegram_bot.py` 与 `src/oci_creator/runner.py`，使 `TelegramBotRunner` 支持 `allowed_chat_ids` 白名单并将回复发送至触发请求的 `chat_id`；在 `tests/test_telegram_bot.py` 补充多用户白名单与未授权拦截测试并通过 `pytest tests/test_telegram_bot.py`。

## 3. 文档与全量回归

- [x] 3.1 更新 `README.md` 补充 `allowed_chat_ids` 配置说明，并运行 `openspec validate "add-telegram-allowed-chat-ids" --strict` 与全量 `pytest`。
