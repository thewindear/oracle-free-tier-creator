# 免费额度安全校验、日志与通知（Guardrails & Notifications）

## Purpose
定义防止误扣费的 Always Free 安全校验规则、本地结构化日志、Telegram 与 Webhook 通知机制，以及容器化部署规范。

## Requirements

### Requirement: REQ-GRD-01 官方免费资源文档提醒与显式选择
- 在 `init` 初始化向导、`README.md` 以及防误扣费警告中，系统 MUST 明确展示 Oracle 官方 Always Free 文档链接：`https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm`。
- 工具 MUST NOT 替用户自动决定或隐式填充免费额度规格，MUST 由用户自行核对官网并显式选择目标配置。

#### Scenario: 初始化向导展示官方 Always Free 文档链接
- **WHEN** 用户运行 `oci-creator init`
- **THEN** 终端展示官方 Always Free 文档链接并要求用户显式确认且手动填写目标规格

### Requirement: REQ-GRD-02 防误扣费预检（Pre-Flight Guardrails）
- `guardrails.allow_paid` 默认 MUST 为 `false`。
- 当 `allow_paid` 为 `false` 时，在发起创建请求前（以及执行 `dry-run` 时）系统 MUST 执行以下校验：
  1. 校验目标 `shape` 是否属于已知 Always Free 免费规格（`VM.Standard.A1.Flex` 或 `VM.Standard.E2.1.Micro`）。
  2. 查询目标区间下当前已有的计算实例与引导卷（Boot Volume）总占用量。
  3. 验证 `已有用量 + 本次请求规格` 是否超出配置的免费额度上限（`max_arm_ocpus`、`max_arm_memory_gb`、`max_boot_volume_gb`、`max_amd_micro_count`）。
  4. 若任一项超限，直接拦截请求并输出明确错误日志。

#### Scenario: 引导卷超出免费上限被安全预检拦截
- **WHEN** 用户在 `allow_paid: false` 下配置 `boot_volume_size_in_gbs: 250` 并执行 `dry-run` 或 `run`
- **THEN** 工具在安全校验阶段直接拦截请求并输出超限错误提示

### Requirement: REQ-GRD-03 创建前实时费用预估与首次启动确认
在 `init` 完成前、`dry-run` 及首次 `run` 启动前，工具 MUST 通过公开价目表与账号实时用量提供双层费用预估：
- 调用 Oracle 公开免鉴权价目表接口（`https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/`）获取目标 `shape` 与引导卷的 PAYG 单价，计算并展示每小时/每月参考费用，同时叠加展示当前已占用的实例与硬盘总量。
- 若接口超时或不可达，MUST 明确提示无法获取实时官网报价并要求人工核对官网，MUST NOT 静默假定为免费。
- 首次 `run` 启动前 MUST 展示预估摘要并请求确认（支持 `--yes` 跳过交互以适配后台/容器运行）。

#### Scenario: 公开价目表不可达时明确降级提示
- **WHEN** 执行 `dry-run` 或 `run` 时 Oracle 公开价目表接口超时或不可达
- **THEN** 终端明确提示暂无法获取实时官网报价并要求人工核对 Always Free 官网，不静默假定为免费

### Requirement: REQ-LOG-01 结构化本地日志
系统 MUST 同时支持终端标准输出与本地轮转日志文件（如 `logs/oci-creator.log`，限制单文件大小与保留份数）。日志 SHALL 包含时间戳、账号名称、目标规格、可用区以及执行结果或错误摘要。

#### Scenario: 轮询过程输出结构化日志
- **WHEN** 调度器对某账号的 `(target, AD)` 发起一次创建尝试
- **THEN** 终端和本地轮转日志文件均记录包含时间戳、账号名、规格、可用区与结果摘要的日志

### Requirement: REQ-NTF-01 消息推送（Telegram 与 Webhook）
系统 MUST 在以下事件发生时触发外部通知：
- **实例创建成功**：包含账号名称、Region、可用区（AD）、实例规格、实例 OCID 与公网 IPv4（如已分配）。
- **致命异常停止（鉴权失败 / 配额耗尽）**：包含账号名称与错误原因摘要。
系统 MUST 支持以下通知渠道：
- **Telegram**：通过 Bot API `sendMessage` 发送消息（配置 `bot_token` 与 `chat_id`）。
- **Webhook**：向指定 `url` 发起 HTTP `POST` JSON 请求，支持可选自定义 `headers`。
通知发送失败时 MUST 仅记录警告日志，MUST NOT 导致主程序或状态持久化崩溃。

#### Scenario: Webhook 超时不中断成功停止与状态保存
- **WHEN** 实例创建成功后触发 Telegram 与 Webhook 推送且 Webhook 请求超时
- **THEN** 工具仅记录一条告警日志，`state.json` 持久化与停止逻辑仍正常完成

### Requirement: REQ-DEP-01 工程化与容器部署
项目 MUST 提供标准 `pyproject.toml`（支持 `pip` / `uv` 安装）、`Dockerfile` 与 `docker-compose.yml`（支持挂载 `config.yaml`、`state.json`、`logs/` 以及 `~/.oci` / SSH 密钥目录）。

#### Scenario: 使用 Docker Compose 挂载配置与状态运行
- **WHEN** 用户配置 `docker-compose.yml` 挂载本地 `config.yaml`、`state.json`、`logs/` 与 `~/.oci` 目录并启动容器
- **THEN** 容器正常读取配置并持久化运行状态与日志
