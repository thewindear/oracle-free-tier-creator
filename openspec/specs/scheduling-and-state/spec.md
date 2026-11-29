# 调度策略、异常处理与状态持久化（Scheduling & State）

## Purpose
定义多账号独立调度器、防限流轮询节奏、OCI 异常分类退避、本地状态持久化，以及“成功即彻底停止 + 再次开启红色风险警告”的安全机制。

## Requirements

### Requirement: REQ-SCH-01 多账号独立调度
调度器 MUST 为每个已启用的账号分配独立的执行单元（线程/任务）并发运行、互不阻塞（某个账号触发 429 退避或停止，MUST NOT 影响其他账号正常运行），并 MUST 响应 `SIGINT` / `SIGTERM` 信号实现优雅退出并保存状态。

#### Scenario: 单账号限流不影响其他账号轮询
- **WHEN** 账号 A 遇到 `429 TooManyRequests` 进入退避等待，同时账号 B 处于启用状态
- **THEN** 账号 B 保持正常轮询节奏不受账号 A 阻塞

### Requirement: REQ-SCH-02 `(规格, 可用区)` 单次轮转策略
调度器 MUST 为每个账号构建按优先级排列的 `(target, availability_domain)` 组合序列（遍历候选规格与发现的可用区）：
- **每次轮询仅尝试 1 个组合**：每次轮询周期 MUST 只向 OCI 发起 **1 次** `(target, AD)` 的 `launch_instance` 请求，随后休眠 `interval_seconds + random.uniform(0, jitter_seconds)`，下一周期再轮转到下一个组合，以最大限度降低触发 `429 TooManyRequests` 的风险。

#### Scenario: 无货后休眠并轮转下一个可用区
- **WHEN** 账号 A 在 `AD-1` 返回 `Out of host capacity`
- **THEN** 工具休眠 `interval_seconds + 随机抖动` 后，下一轮自动尝试 `AD-2`

### Requirement: REQ-SCH-03 错误分类与自适应退避
系统 MUST 将 OCI `ServiceError` 按类别处理：
- `CAPACITY`（`Out of host capacity` / 500 `InternalError`）：重置 429 计数，按常规抖动间隔休眠并轮转下一组合；
- `RATE_LIMIT`（429 `TooManyRequests`）：按 `min(backoff_max_seconds, backoff_base_seconds * 2^(连续次数 - 1)) + 随机抖动` 指数退避；
- `QUOTA`（`LimitExceeded` / `QuotaExceeded`）：立即停止对应目标/账号并通知；
- `AUTH`（401/404 鉴权权限错误）：快速失败，标记 `stopped_error` 并通知；
- `TRANSIENT`（超时 / 502 / 503）：按常规间隔或短退避继续重试。

#### Scenario: 连续遇到 429 触发指数退避
- **WHEN** 账号 A 在 `backoff_base_seconds=60` 下连续两次遇到 `429 TooManyRequests`
- **THEN** 分别触发基准为 `60s` 与 `120s`（加随机抖动且不超过 `backoff_max_seconds`）的退避等待

#### Scenario: 鉴权错误快速停止并记录异常状态
- **WHEN** 账号遇到 HTTP 401 `NotAuthenticated` 错误
- **THEN** 该账号立即停止重试，状态更新为 `stopped_error` 并触发异常通知

### Requirement: REQ-SCH-04 本地状态持久化（`state.json`）
系统 MUST 在本地维护 `state.json`，记录每个账号的运行状态：
- `status`：`idle`（空闲）| `running`（运行中）| `succeeded`（已成功）| `stopped_error`（异常停止）
- `attempts`：累计尝试次数
- `last_attempt_at`：最近一次尝试时间（ISO 时间戳）
- `last_error`：最近一次错误信息摘要
- `created_instance`：成功创建后记录 `{ instance_id, display_name, shape, availability_domain, public_ip, created_at }`

#### Scenario: 每次尝试与状态变化持久化到 state.json
- **WHEN** 账号执行尝试、遇到错误或成功创建实例
- **THEN** `state.json` 实时更新该账号的 `status`、`attempts`、`last_attempt_at`、`last_error` 或 `created_instance`

### Requirement: REQ-SCH-05 成功即彻底停止与红色风险警告
任一账号成功创建 **1** 台实例后，系统 MUST 立即终止该账号的轮询循环，将 `status = "succeeded"` 及 `created_instance` 写入 `state.json`，自动将配置中该账号置为 `enabled: false` 并发送成功通知。
若用户后续通过 `config account enable <name>` 或 `run` 再次启用/运行已标记为 `succeeded` 的账号，CLI MUST 输出醒目红色警告（列出已创建实例信息并警示超额收费风险），且 MUST 经用户显式确认或传入 `--force` 后才允许继续。

#### Scenario: 成功创建后彻底停止并在再次启用时弹出红色风险警告
- **WHEN** 账号 A 成功创建 1 台实例，随后用户执行 `oci-creator config account enable account-a`
- **THEN** 账号 A 在创建成功后立即停止、`state.json` 标记为 `succeeded`、`config.yaml` 自动置为 `enabled: false` 并发送通知；再次执行 `enable` 时 CLI 打印红色收费风险警告并等待用户确认
