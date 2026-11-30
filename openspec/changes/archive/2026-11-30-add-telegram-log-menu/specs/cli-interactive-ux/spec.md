# Spec Delta: Interactive CLI & UX

## MODIFIED Requirements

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
