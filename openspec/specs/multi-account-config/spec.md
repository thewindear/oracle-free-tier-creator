# 多账号配置与国际化（Multi-Account Config & i18n）

## Purpose
定义 `config.yaml` 的配置结构、多账号支持方式、可自定义的实例规格列表，以及中英双语（`zh` / `en`）国际化机制。

## Requirements

### Requirement: REQ-CFG-01 中英双语国际化（i18n）
系统 MUST 支持简体中文（`zh`）与英文（`en`）两种界面与输出语言：
- **覆盖范围**：所有 CLI 交互提示、菜单选项、配置项说明、校验报错、红色风险警告、本地日志关键文案以及 Telegram / Webhook 通知内容，均 MUST 根据当前生效语言（`config.language` 或命令行 `--lang` 参数）输出。
- **初始化首步选择**：在运行 `init` 初始化向导时，语言选择 MUST 作为第一步交互。

#### Scenario: 切换全局语言为英文
- **WHEN** 用户通过 CLI 将 `language` 从 `zh` 切换为 `en`
- **THEN** 后续的 `config show`、`status` 和消息推送全部切换为英文输出

### Requirement: REQ-CFG-02 多账号配置支持
单个 `config.yaml` MUST 支持配置一个或多个 OCI 账号（`accounts[]`）。每个账号 MUST 包含：
- `name`（唯一标识）、`enabled`（默认 `true`）；
- 认证方式二选一：Profile 模式（`oci_config_file` + `oci_profile`）或内联模式（`tenancy`、`user`、`fingerprint`、`key_file`、`region`）；
- `compartment_id`、`subnet_id`、`availability_domain`（均支持显式指定或 `"auto"`）；
- `ssh_public_key_path`（SSH 公钥路径）及按优先级排列的 `targets[]`。

#### Scenario: 单配置文件管理多个混合认证方式账号
- **WHEN** 用户在 `config.yaml` 中配置 3 个独立 OCI 账号（2 个引用 `~/.oci/config` profile，1 个使用内联凭证）
- **THEN** 所有 3 个账号均可独立通过配置校验并独立运行

### Requirement: REQ-CFG-03 可自定义的实例规格配置
系统 MUST 允许用户为每个账号配置一个或多个按优先级顺序排列的候选实例规格。每个候选规格 MUST 支持：
- `name`：规格名称（如 `arm-2c-12g`、`amd-micro`）。
- `shape`：OCI 实例规格（如 `VM.Standard.A1.Flex`、`VM.Standard.E2.1.Micro` 或用户自定义 Shape）。
- `ocpus`：CPU 核心数（Flex 规格必填，如 `2.0`）。
- `memory_in_gbs`：内存大小 GB（Flex 规格必填，如 `12.0`）。
- `boot_volume_size_in_gbs`：引导卷大小 GB（如 `50`–`200`）。
- `os_name`：`image_id` 为 `"auto"` 时的操作系统名称过滤条件（如 `Canonical Ubuntu`、`Oracle Linux`）。
- `os_version`：操作系统版本过滤条件（如 `22.04`、`24.04`）。
- `image_id`：显式指定的镜像 OCID 或 `"auto"`。

#### Scenario: 为单个账号配置多个按优先级排序的候选规格
- **WHEN** 用户为一个账号在 `targets[]` 中依次配置 `VM.Standard.A1.Flex` 与 `VM.Standard.E2.1.Micro` 两个候选规格
- **THEN** 配置校验通过并按列表顺序保留优先级

### Requirement: REQ-CFG-04 配置项元数据与说明注册表
`config.yaml` 中的每一个可配置字段 MUST 在元数据注册表中维护对应信息：
- 中英文可读名称
- 中英文作用说明（解释该配置项的用途、可选值及默认行为）
- 敏感字段标记（如 `telegram.bot_token`、`webhook.headers`），在终端打印时 MUST 自动脱敏显示

#### Scenario: 查看配置时自动脱敏敏感字段并展示双语说明
- **WHEN** 配置中包含 `telegram.bot_token` 或 `webhook.headers` 且用户在终端查看配置
- **THEN** 终端按当前语言展示各字段的可读名称与作用说明，并对敏感字段自动脱敏显示

### Requirement: REQ-CFG-05 时区与 Telegram 菜单配置项
系统 MUST 在顶层配置与 Telegram 通知配置中新增以下可选字段，并保持对现有 `config.yaml` 的完全向下兼容：
- `timezone`：用于每日统计切分与日志时间展示，默认值为 `"local"`（跟随运行环境系统时区），支持合法的 IANA 时区名称（如 `Asia/Shanghai`、`UTC`、`America/New_York`）；配置非法时区名称时校验 MUST 失败。
- `notifications.telegram.bot_menu_enabled`：控制启用 Telegram 通知时是否同步启动交互式日志菜单监听，默认值为 `true`。
上述字段 MUST 在配置元数据注册表中提供中英文可读名称与作用说明。

#### Scenario: 旧版配置文件无需修改即可加载新默认值
- **WHEN** 用户加载不包含 `timezone` 和 `notifications.telegram.bot_menu_enabled` 的旧版 `config.yaml`
- **THEN** 配置校验通过，`timezone` 默认为 `"local"`，`notifications.telegram.bot_menu_enabled` 默认为 `true`

#### Scenario: 配置非法 IANA 时区名称被校验拦截
- **WHEN** 用户将 `timezone` 设为非法值（如 `"Mars/Olympus"`）
- **THEN** 配置加载与校验抛出明确的错误提示并拒绝保存

### Requirement: REQ-CFG-06 Telegram 菜单白名单配置
系统 MUST 在 `notifications.telegram` 下提供可选字段 `allowed_chat_ids`（字符串列表，默认 `[]`），用于配置允许通过私聊使用 Telegram 交互式日志菜单的额外 `chat_id` 白名单：
- 缺失该字段的旧版 `config.yaml` MUST 正常加载且默认为空列表；
- 元数据注册表 MUST 维护其中英文名称与作用说明；
- `oci-creator config set notifications.telegram.allowed_chat_ids <val>` MUST 支持通过逗号分隔字符串（如 `111111,222222`）设置该列表，传 `none` 或空字符串清空列表。

#### Scenario: 通过 CLI 设置多个白名单 Chat ID
- **WHEN** 用户执行 `oci-creator config set notifications.telegram.allowed_chat_ids 111111,222222`
- **THEN** `config.yaml` 中 `notifications.telegram.allowed_chat_ids` 更新为 `["111111", "222222"]` 并校验通过
