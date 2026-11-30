# Tasks

## 1. 依赖、配置模型与 CLI 初始化向导

- [x] 1.1 在 `pyproject.toml` 中添加 `tzdata` 依赖，确认包配置完整且可在当前虚拟环境解析 IANA 时区（通过 `python -c "from zoneinfo import ZoneInfo; print(ZoneInfo('Asia/Shanghai'))"` 验证）。
- [x] 1.2 在 `src/oci_creator/config.py` 新增 `AppConfig.timezone`（默认 `"local"`，带 IANA 时区校验）与 `TelegramConfig.bot_menu_enabled`（默认 `True`），并提供 `resolve_tz()` 工具函数；在 `src/oci_creator/config_meta.py` 注册中英文元数据说明，更新 `config.example.yaml`，并在 `tests/test_config_and_meta.py` 中补充旧配置兼容、非法时区校验与元数据注册测试并通过 `pytest tests/test_config_and_meta.py`。
- [x] 1.3 更新 `src/oci_creator/cli.py` 与 `src/oci_creator/i18n.py`：在 `oci-creator init` 向导中引导填写与校验 `timezone`，在启用 Telegram 时确认 `bot_menu_enabled`，确保 `config show` / `config edit` / `config set` 均支持展示和修改这两个字段；在 `tests/test_cli.py` 补充对应 CLI 测试并通过 `pytest tests/test_cli.py`。

## 2. 状态持久化扩展与调度器集成

- [x] 2.1 在 `src/oci_creator/state.py` 扩展 `AccountState`，新增 `ComboStats`（`total` + `daily`）、`SuccessLogEntry`（`success_logs`）与 `ErrorLogEntry`（`error_logs`），实现 `format_combo_key()`、精简错误摘要提取、按配置时区切分每日计数及 30 天自动裁剪、`error_logs` 最近 10 条滚动保留与原子写入；在 `tests/test_runner_and_state.py` 补充旧版 `state.json` 加载、时区切日与 30 天裁剪测试并通过 `pytest tests/test_runner_and_state.py`。
- [x] 2.2 更新 `src/oci_creator/runner.py`：在每次尝试、成功创建、初始化失败、护栏/镜像失败及异常分类分支中传入组合键与时区并记录统计/成功/报错日志（明确排除 `CAPACITY` 与 `RATE_LIMIT` 写入 `error_logs`）；在 `tests/test_runner_and_state.py` 补充容量不足与限流不计入 `error_logs`、致命/瞬时报错正确入库及多次成功累积记录测试并通过 `pytest tests/test_runner_and_state.py`。

## 3. Telegram 长轮询交互式菜单服务

- [x] 3.1 新增 `src/oci_creator/telegram_bot.py`：实现 `TelegramBotRunner` 长轮询循环（`getUpdates`）、HTTP 409 与网络异常退避、`chat_id` 严格鉴权、`setMyCommands` 注册（`/menu`、`/requests`、`/success`、`/errors`）、ReplyKeyboard（`申请日志` / `报错日志`）、InlineKeyboard（`请求日志` / `成功日志` / `近 7 天明细`）、`answerCallbackQuery` 以及 4096 字符按行自动分段发送；新增 `tests/test_telegram_bot.py` 覆盖鉴权拦截、命令与回调路由、409 退避与长消息分段并通过 `pytest tests/test_telegram_bot.py`。
- [x] 3.2 在 `src/oci_creator/telegram_bot.py` 实现中英双语报表渲染：请求日志（今日/总计、账号小计、全局汇总及近 7 天按日明细）、成功日志（组合、公网 IP、实例 OCID、按配置时区格式化的时间）与报错日志（`❌ 异常停止` / `⚠️ 曾有报错（已恢复，最近 3 条）` / `✅ 无报错` 三态）；在 `tests/test_telegram_bot.py` 补充空状态、多账号统计、三态报错与双语输出断言并通过 `pytest tests/test_telegram_bot.py`。
- [x] 3.3 在 `src/oci_creator/runner.py` 的 `run_accounts` 中集成 `TelegramBotRunner` 守护线程，当启用 Bot 菜单时所有账号完成后保持主进程在线直至收到 `stop_event` / `SIGINT` / `SIGTERM` 优雅退出；在 `tests/test_runner_and_state.py` 补充保活与信号退出集成测试并通过 `pytest tests/test_runner_and_state.py`。

## 4. 全量回归与文档核对

- [x] 4.1 更新 `README.md` 补充 Telegram 交互式日志菜单与 `timezone` / `bot_menu_enabled` 使用说明，并运行全量测试 `pytest` 验证所有既有与新增用例全部通过。
