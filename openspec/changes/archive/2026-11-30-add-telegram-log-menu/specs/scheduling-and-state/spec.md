# Spec Delta: Scheduling & State

## MODIFIED Requirements

### Requirement: REQ-SCH-04 本地状态持久化（`state.json`）
系统 MUST 在本地维护 `state.json`，记录每个账号的运行状态，并保持对历史 `state.json` 文件的向下兼容（缺失的新字段自动使用默认空集合）：
- `status`：`idle`（空闲）| `running`（运行中）| `succeeded`（已成功）| `stopped_error`（异常停止）
- `attempts`：累计尝试次数
- `last_attempt_at`：最近一次尝试时间（ISO 时间戳）
- `last_error`：最近一次错误信息摘要
- `created_instance`：最近一次成功创建实例信息 `{ instance_id, display_name, shape, availability_domain, public_ip, created_at }`（保留以向下兼容）
- `combo_stats`：按申请组合键记录累计尝试次数 `total` 及按配置时区切分的每日尝试次数 `daily`（保留最近 30 天）
- `success_logs`：历史成功创建记录列表，每条包含组合标识、实例 OCID、显示名称、规格、可用区、公网 IP 与创建时间
- `error_logs`：过滤后的真实报错记录列表（保留最近 10 条），每条包含错误分类、涉及组合、精简错误信息与发生时间

#### Scenario: 每次尝试与状态变化持久化到 state.json
- **WHEN** 账号执行尝试、遇到错误或成功创建实例
- **THEN** `state.json` 实时更新该账号的 `status`、`attempts`、`last_attempt_at`、`combo_stats`、`last_error`、`error_logs`、`created_instance` 或 `success_logs`

#### Scenario: 平滑加载旧版 state.json
- **WHEN** 本地已存在不含 `combo_stats`、`success_logs`、`error_logs` 字段的旧版 `state.json`
- **THEN** 系统正常加载既有状态并自动初始化新字段为空默认值，不抛出校验异常

## ADDED Requirements

### Requirement: REQ-SCH-06 申请组合标识、按日裁剪与异常过滤
系统 MUST 按 `{account_name} | {shape} {ocpus}C/{memory}G @ {ad}` 格式生成申请组合标识（非 Flex 机型省略核数与内存），并按配置的 `timezone` 切分每日计数，自动裁剪超过 30 天的历史日期键。在记录 `error_logs` 时，系统 MUST 排除 `CAPACITY`（无库存）与 `RATE_LIMIT`（429 限流），仅记录致命错误（初始化、护栏、镜像解析、鉴权、配额）及异常瞬时错误。

#### Scenario: 按配置时区切分每日尝试次数并裁剪超期数据
- **WHEN** 某组合跨自然日持续尝试且历史日期条目超过 30 天
- **THEN** 系统按配置时区的当日日期递增 `daily` 计数，并自动移除早于最近 30 天的日期键

#### Scenario: 容量不足与限流不写入真实报错列表
- **WHEN** 账号在尝试创建时遇到 `Out of host capacity` 或 `429 TooManyRequests`
- **THEN** 系统正常递增该组合的每日与总计尝试次数，但 MUST NOT 将该事件写入 `error_logs`

### Requirement: REQ-SCH-07 启用 Telegram 菜单时的进程保活
当 Telegram 通知与菜单功能均启用时，`run` 调度器 MUST 启动后台菜单轮询线程；即使所有已启用账号均已完成或停止，主进程 MUST 保持运行以继续响应 Telegram 菜单查询，直至收到 `SIGINT` 或 `SIGTERM` 信号后优雅停止所有线程。

#### Scenario: 全部账号抢占完成后保持 Bot 菜单在线
- **WHEN** 启用了 Telegram 菜单且所有账号均已进入 `succeeded` 或 `stopped_error` 状态
- **THEN** 主进程不立即退出，Telegram 菜单仍可正常查询历史日志，收到 `SIGINT` / `SIGTERM` 后优雅退出
