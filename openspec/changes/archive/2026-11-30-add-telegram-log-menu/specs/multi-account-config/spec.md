# Spec Delta: Multi-Account Config & i18n

## ADDED Requirements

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
