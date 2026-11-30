# Proposal

## Why

当前工具仅支持通过 Telegram 单向推送「成功」与「致命异常」消息，用户在后台或 Docker 中长期运行多账号抢机任务时，无法在 Telegram 中随时主动查询各账号与各申请组合的每日/总计尝试次数、历史成功记录以及是否发生真实异常报错。通过引入基于 Telegram Bot API Long Polling（`getUpdates`）的交互式菜单与扩展状态持久化，用户无需暴露任何公网后端接口即可随时在 Telegram 内按菜单查询运行状态与日志。

## What Changes

- **新增 Telegram 交互式日志菜单（无需公网后端接口）**：
  - 在 `oci-creator run` 进程内以守护线程运行 Telegram `getUpdates` 长轮询，严格校验 `chat_id` 访问权限。
  - 自动注册左下角命令（`/menu`、`/requests`、`/success`、`/errors`），提供底部常驻键盘（`申请日志` / `报错日志`）及二级内嵌按钮（`请求日志` / `成功日志` / `近 7 天明细`）。
  - 支持按 `zh` / `en` 语言渲染菜单与报表，并对超出 Telegram 4096 字符上限的消息自动分段发送。
- **扩展本地状态持久化与组合粒度统计（向下兼容现有 `state.json`）**：
  - 定义申请组合标识格式：`{account_name} | {shape} {ocpus}C/{memory}G @ {ad}`（非 Flex 机型省略核数与内存）。
  - 按配置时区切分日期，在 `state.json` 中记录每个账号各组合的累计尝试次数与近 30 天每日尝试次数。
  - 新增列表化的 `success_logs`（同时保留 `created_instance` 向下兼容）以持久化每次成功创建记录。
  - 新增 `error_logs` 并排除正常的 `CAPACITY`（无库存）与 `RATE_LIMIT`（429 限流），仅记录致命错误与异常瞬时错误，支持三态展示（`❌ 异常停止` / `⚠️ 曾有瞬时报错（已恢复）` / `✅ 无报错`）。
- **增强配置模型与 CLI 向导**：
  - `config.yaml` 新增 `timezone`（默认 `"local"`）与 `notifications.telegram.bot_menu_enabled`（默认 `true`），并在元数据注册表中补充双语说明。
  - `oci-creator init` 引导用户配置时区，`config show` / `config edit` / `config set` 支持查看和修改新字段。
- **调整 `run` 进程退出行为**：
  - 当 Telegram 菜单监听启用时，即使所有账号抢占结束或停止，进程仍保持 Bot 长轮询在线以供查询，直至收到 `SIGINT` / `SIGTERM` 优雅退出。

## Capabilities

### New Capabilities
- `telegram-bot-menu`: 基于 Telegram Long Polling（无需公网接口）的交互式日志查询菜单，包含命令注册、底部键盘与内嵌按钮交互、`chat_id` 鉴权，以及请求日志、成功日志与报错日志的格式化展示与分段输出。

### Modified Capabilities
- `multi-account-config`: 新增全局 `timezone` 配置项与 `notifications.telegram.bot_menu_enabled` 开关，并在字段元数据注册表中补充中英文说明。
- `cli-interactive-ux`: 在 `oci-creator init` 初始化向导中增加时区配置引导，并在 `config show` / `config edit` / `config set` 中支持新配置项的展示与修改。
- `scheduling-and-state`: 扩展 `state.json` 数据模型以持久化按组合粒度的每日/总计尝试次数、历史成功日志与过滤后的异常报错日志；调整调度主循环在启用 Bot 菜单时的保活与优雅退出生命周期。

## Impact

- **代码影响**：
  - 新增 `src/oci_creator/telegram_bot.py`（长轮询循环、命令/按钮路由、报表格式化与消息分段）。
  - 修改 `src/oci_creator/config.py`、`src/oci_creator/config_meta.py`、`src/oci_creator/i18n.py`、`src/oci_creator/cli.py`。
  - 修改 `src/oci_creator/state.py`、`src/oci_creator/runner.py`。
  - 补充 `tests/` 下针对状态统计/裁剪、错误过滤、时区配置及 Telegram Bot 交互的单元测试。
- **依赖影响**：
  - 在 `pyproject.toml` 新增轻量标准时区数据包 `tzdata`，确保精简 Docker 镜像与跨平台环境中 `zoneinfo.ZoneInfo` 可稳定解析 IANA 时区；Telegram 长轮询直接复用现有 `requests` 库，不引入额外 Bot 框架。
- **兼容性**：
  - 现有 `config.yaml` 与 `state.json` 无需手工迁移即可平滑升级（新字段均有默认值）。
