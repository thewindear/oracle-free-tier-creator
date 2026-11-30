# Spec Delta: Multi-Account Config & i18n

## ADDED Requirements

### Requirement: REQ-CFG-06 Telegram 菜单白名单配置
系统 MUST 在 `notifications.telegram` 下提供可选字段 `allowed_chat_ids`（字符串列表，默认 `[]`），用于配置允许通过私聊使用 Telegram 交互式日志菜单的额外 `chat_id` 白名单：
- 缺失该字段的旧版 `config.yaml` MUST 正常加载且默认为空列表；
- 元数据注册表 MUST 维护其中英文名称与作用说明；
- `oci-creator config set notifications.telegram.allowed_chat_ids <val>` MUST 支持通过逗号分隔字符串（如 `111111,222222`）设置该列表，传 `none` 或空字符串清空列表。

#### Scenario: 通过 CLI 设置多个白名单 Chat ID
- **WHEN** 用户执行 `oci-creator config set notifications.telegram.allowed_chat_ids 111111,222222`
- **THEN** `config.yaml` 中 `notifications.telegram.allowed_chat_ids` 更新为 `["111111", "222222"]` 并校验通过
