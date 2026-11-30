# 交互式 CLI 与配置管理（Interactive CLI & UX）

## Purpose
确保用户全程通过 CLI 命令即可完成初始化、配置查看、逐项修改与账号切换，无需手动编辑 `config.yaml`。

## Requirements

### Requirement: REQ-CLI-01 交互式初始化向导（`oci-creator init`）
`init` 命令 MUST 按顺序引导用户完成初始化：
1. 选择语言（`zh` / `en`）；
2. 展示官方 Always Free 文档链接并要求显式确认；
3. 循环添加 OCI 账号（导入 `~/.oci/config` profile 或内联凭证，区间/子网/AD 默认 `auto`，并配置 SSH 公钥）；
4. 由用户显式填写各候选规格参数（`shape`、CPU/内存/引导卷、系统版本及 `image_id`），MUST NOT 自动分配免费额度；
5. 引导用户配置统计时区 `timezone`（默认 `"local"`，支持输入 IANA 时区名称如 `Asia/Shanghai` 或 `UTC` 并即时校验）；
6. 配置重试退避与 Telegram / Webhook 通知（启用 Telegram 时同步确认 `bot_menu_enabled`，默认 `true`），校验保存 `config.yaml` 并提示运行 `oci-creator dry-run`。

#### Scenario: 通过初始化向导生成配置文件
- **WHEN** 用户执行 `oci-creator init` 并按向导完成语言选择、Always Free 确认、账号、规格、时区与通知配置
- **THEN** 工具校验并生成包含 `timezone` 与 `notifications.telegram.bot_menu_enabled` 的 `config.yaml`，且提示用户执行 `oci-creator dry-run`

#### Scenario: 初始化向导输入非法时区时提示重试
- **WHEN** 用户在 `oci-creator init` 时区步骤输入无效时区名称
- **THEN** 向导提示时区无效并要求重新输入，直至输入 `"local"` 或合法 IANA 时区名称

### Requirement: REQ-CLI-02 配置查看（`oci-creator config show`）
`config show` 命令 MUST 满足以下展示规范：
- **逐项打印配置说明**：打印配置时，不能只输出 `key: value`，MUST 对每一项同时展示：
  1. 配置项名称 / 路径
  2. 当前配置值（敏感字段自动脱敏）
  3. 该配置项的作用说明（随当前语言显示中文或英文）
- **账号切换 / Tab 式选择（默认行为）**：
  - 未传入 `--all` 且存在多个账号时，`config show` MUST NOT 一次性把所有账号全部堆叠输出，而 SHALL 展示全局配置 + 当前选中的单个账号，并提供交互式切换选项 / Tab 式账号选择器（同时支持通过 `--account <name>` 直接指定账号）。
- **全量查看（`--all`）**：
  - 传入 `--all` 参数时，SHALL 一次性打印全局配置以及全部账号的配置详情（同样保留每一项的作用说明）。

#### Scenario: 多账号默认分页/切换查看
- **WHEN** 配置文件中有 3 个账号且用户执行 `oci-creator config show`
- **THEN** 终端展示全局配置与第 1 个账号的各项配置及中文说明，并提示用户选择切换到第 2 或第 3 个账号查看

#### Scenario: 全量查看所有账号配置
- **WHEN** 配置文件中有 3 个账号且用户执行 `oci-creator config show --all`
- **THEN** 终端一次性列出全局配置及全部 3 个账号的各项配置与作用说明

### Requirement: REQ-CLI-03 逐项交互式修改（`oci-creator config edit`）
`config edit` 命令 MUST 支持用户在命令行中逐个配置项地交互式修改参数：
- 提供账号切换选择器，允许用户先选择要修改全局配置还是某个具体账号。
- 逐项展示当前值与作用说明并交互修改，最后校验并保存回 `config.yaml`。

#### Scenario: 交互式修改指定账号配置
- **WHEN** 用户执行 `oci-creator config edit` 并选择某个账号逐项修改参数
- **THEN** 终端逐项展示当前值与说明，修改完成后校验并写回 `config.yaml`

### Requirement: REQ-CLI-04 快捷 CLI 修改命令
CLI MUST 提供以下非编辑器快捷配置命令：
- `oci-creator config set <key> <value>`：按点分路径直接修改单个标量配置项（如 `language`、`retry.interval_seconds`、`notifications.telegram.enabled`）。
- `oci-creator config account list | add | remove <name> | enable <name> | disable <name>`：通过命令行管理 OCI 账号的增删与启停。
  - 若尝试 `enable` 一个状态为 `succeeded`（已成功抢到过实例）的账号，MUST 触发**红色收费风险警告**（详见调度与状态规范）。
- `oci-creator config target add <account> | remove <account> <index>`：为指定账号增删候选抢占规格。

#### Scenario: 通过点分路径直接修改单个配置项
- **WHEN** 用户执行 `oci-creator config set retry.interval_seconds 60`
- **THEN** `config.yaml` 自动更新并校验通过，无需手动打开配置文件

### Requirement: REQ-CLI-05 运行与运维命令
CLI MUST 提供以下运行与运维子命令：
- `oci-creator status`：查看各账号的持久化状态（`idle` / `running` / `succeeded` / `stopped_error`）、累计尝试次数、最近错误及已创建实例信息。
- `oci-creator dry-run`：在不实际创建实例的前提下，校验账号凭证、免费额度安全边界、AD 列表获取、镜像匹配、网络解析，并输出**官方实时单价预估费用**。
- `oci-creator run`：启动多账号抢占任务（启动前检查是否存在 `succeeded` 账号并触发红色风险警告；首次启动时展示创建前预估费用摘要并请求确认，支持 `--yes` 跳过交互确认以适配 Docker/后台运行）。

#### Scenario: 执行无损预检
- **WHEN** 用户执行 `oci-creator dry-run`
- **THEN** 工具校验凭证、免费额度边界、AD、镜像与网络并输出官方实时单价预估费用，且不发起实际实例创建请求
