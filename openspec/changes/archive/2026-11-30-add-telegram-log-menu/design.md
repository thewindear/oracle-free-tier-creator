# Design

## Context

当前 `oracle-free-tier-creator` 通过 [runner.py](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/src/oci_creator/runner.py) 为每个启用账号启动独立线程轮询 OCI，并在 [state.py](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/src/oci_creator/state.py) 中维护线程安全的 `state.json`，通知模块 [notifier.py](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/src/oci_creator/notifier.py) 仅使用 `requests` 向 Telegram Bot API 发送单向推送。需求动机见 `proposal.md`，各能力行为契约见 `specs/` 下 4 份 spec 文档。

## Goals / Non-Goals

**Goals:**
- 零入站端口、零公网后端接口实现 Telegram 交互式日志菜单查询。
- 复用现有 `requests` 与 `pydantic` 技术栈，仅新增标准时区数据包 `tzdata`，保持依赖轻量与容器体积精简。
- 扩展 `state.json` 数据结构记录组合级每日/总计统计、历史成功日志和过滤后的真实报错日志，并保证旧版 `config.yaml` 与 `state.json` 零迁移成本平滑兼容。
- 保持多账号线程与 Telegram Bot 轮询线程完全隔离，任何网络或 Telegram API 异常均不得影响抢机调度与状态持久化。

**Non-Goals:**
- 不提供 HTTP Webhook 服务、管理 Web UI 或外部数据库（如 SQLite / Redis）。
- 不支持通过 Telegram 远程修改 `config.yaml`、启停账号或触发实例创建（仅限只读日志与状态查询）。
- 不为多群组或多管理员提供复杂 RBAC 权限体系（仅校验单一配置 `chat_id`）。

## Decisions

### 1. Telegram 交互接入方式：Long Polling（`getUpdates`）替代 Webhook
- **决策**：新增 `src/oci_creator/telegram_bot.py`，在独立守护线程中以 `requests.get("https://api.telegram.org/bot<token>/getUpdates", params={"offset": offset, "timeout": 20})` 发起出站长轮询。
- **理由**：项目定位为个人自托管 CLI / Docker 工具，多数运行在无公网 IP、无域名或 NAT 后的家庭服务器/VPS 上。Long Polling 无需开放端口、无需 TLS 证书、无需引入 Web 框架，且 `requests` 原生支持环境变量代理。
- **替代方案**：使用 FastAPI/Flask 暴露 Webhook 端点 —— 部署门槛高且增加暴露面，已否决。

### 2. 数据持久化：扩展 `state.json` 替代引入 SQLite
- **决策**：在 [state.py](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/src/oci_creator/state.py) 的 `AccountState` 中新增三个带默认值的字段：
  - `combo_stats: dict[str, ComboStats]`，其中 `ComboStats` 包含 `total: int = 0` 与 `daily: dict[str, int] = {}`（每次写入时裁剪早于近 30 天的日期键）。
  - `success_logs: list[SuccessLogEntry]`，记录 `combo`、`instance_id`、`display_name`、`shape`、`availability_domain`、`public_ip`、`created_at`；同时继续维护 `created_instance` 保持向下兼容。
  - `error_logs: list[ErrorLogEntry]`，记录 `category`、`combo`（可空，初始化失败时为 `None`）、`message`、`occurred_at`，滚动保留最近 10 条。
- **理由**：沿用现有 `threading.Lock` + Pydantic JSON 持久化机制，所有状态仍集中在单文件 `state.json`，Docker 挂载配置无需改动，且 `status` CLI 与 Telegram Bot 共享同一数据源。
- **替代方案**：引入 SQLite 数据库 —— 增加文件挂载与迁移维护成本，对于每分钟数次的轻量计数过于重型。

### 3. 申请组合键格式与时区解析
- **决策**：
  - 提供纯函数 `format_combo_key(account_name, target, availability_domain)`：
    - Flex 机型：`f"{account_name} | {target.shape} {ocpus}C/{mem}G @ {ad_short}"`（整数浮点去掉 `.0`，如 `2C/12G`；`ad_short` 取可用区后缀如 `AD-1`）。
    - 非 Flex 机型：`f"{account_name} | {target.shape} @ {ad_short}"`。
  - 在 `config.py` 新增 `timezone: str = "local"`，使用 Python 标准库 `zoneinfo.ZoneInfo` 校验与解析，并在 `pyproject.toml` 添加 `tzdata` 依赖，确保 `python:3.12-slim` 等不含系统 tzdata 的容器也能正常解析 IANA 时区。
  - 提供统一的 `resolve_tz(timezone_name: str)` 工具函数，用于 `state.py` 切分每日日期与 `telegram_bot.py` 格式化展示时间。

### 4. 报错过滤与精简错误摘要
- **决策**：
  - 在 `runner.py` 中，仅在以下场景调用 `state_store.record_error(...)`：初始化失败（`init`）、护栏/镜像解析全失败（`config`）、`ErrorCategory.QUOTA`、`ErrorCategory.AUTH`、以及其他异常/瞬时错误（`TRANSIENT` / `UNKNOWN`）。
  - 明确排除 `ErrorCategory.CAPACITY` 与 `ErrorCategory.RATE_LIMIT`，不写入 `error_logs`。
  - 提供错误摘要精简函数：若 OCI 异常文本是 SDK 字典格式，优先提取 `status`、`code` 与 `message`（并截断至合理长度如 200 字符），避免原始长堆栈刷屏 Telegram。

### 5. 菜单交互协议与消息分段
- **决策**：
  - 启动时调用 `setMyCommands` 注册 `/menu`、`/requests`、`/success`、`/errors`。
  - 底部 ReplyKeyboard 固定两个按钮（随 `zh`/`en` 切换：`申请日志` / `报错日志` 或 `Apply Logs` / `Error Logs`）。
  - 点击 `申请日志` 返回 InlineKeyboard：`请求日志`（`cb:req_summary`）、`成功日志`（`cb:success_logs`）。
  - `请求日志` 响应附带 InlineKeyboard 按钮 `近 7 天明细`（`cb:req_daily_7d`），点击后展示近 7 天按日明细（附带 `返回今日汇总` 按钮）。
  - 所有发送函数通过 `split_telegram_message(text, limit=4000)` 按换行符边界分段发送，留出安全余量防超 4096 字符限制。
  - 处理回调后调用 `answerCallbackQuery` 消除客户端按钮加载转圈。

### 6. 进程生命周期与优雅退出
- **决策**：
  - 在 `run_accounts` 中，当 `config.notifications.telegram.enabled` 且 `config.notifications.telegram.bot_menu_enabled` 且 `bot_token`/`chat_id` 均非空时，启动 `TelegramBotRunner` 守护线程。
  - 主循环条件从「仅等待 worker 线程存活」改为「等待 worker 线程存活 **或**（Bot 线程已启动且 `not stop.is_set()`）」，并在所有 worker 结束后打印一条提示日志告知用户抢机任务已结束、Bot 菜单继续保持在线等待手动退出。
  - `TelegramBotRunner` 长轮询超时设为较小值（如 `timeout=15` 秒）并在每次请求前后检查 `stop_event.is_set()`，收到 `SIGINT`/`SIGTERM` 时可在短时间内优雅退出。

## Risks / Trade-offs

- **[Risk] 同一 Bot Token 启动多个实例导致 Telegram 返回 HTTP 409 Conflict** → 在长轮询循环中捕获 409 响应，记录明确的告警日志并退避等待（如 10 秒），避免高频刷屏或进程退出。
- **[Risk] `state.json` 写入频率与并发读写一致性** → `StateStore` 已通过 `threading.Lock` 保护所有读写，Bot 查询调用 `all_accounts()` 获取深拷贝快照，不会阻塞或污染 worker 写入；采用临时文件原子替换（write temp + `os.replace`）可进一步避免进程意外中断导致 JSON 截断。
- **[Risk] 长轮询阻塞导致 `Ctrl+C` 响应延迟** → 使用 `timeout=10~15` 秒长轮询配合 `daemon=True` 线程，在 `stop.set()` 后最多等待短超时即可退出主进程。
- **[Risk] 旧版 `state.json` 中已有 `attempts` 但无 `combo_stats`** → 报表层若发现某账号 `attempts > 0` 但 `combo_stats` 为空，可展示历史总尝试次数提示，避免用户误以为历史数据丢失。

## Migration Plan

- 无需人工迁移脚本：`config.yaml` 缺失 `timezone` / `bot_menu_enabled` 时自动回退为 `"local"` / `true`；`state.json` 缺失新字段时自动初始化为空结构。
- 回滚方式：将 `config.yaml` 中 `notifications.telegram.bot_menu_enabled` 设为 `false` 即可关闭长轮询，不影响原有单向推送与抢机功能。
