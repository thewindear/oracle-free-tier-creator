# Spec Delta: Telegram Bot Menu

## MODIFIED Requirements

### Requirement: REQ-TGM-01 长轮询接入与访问控制
当 Telegram 通知与菜单功能均启用时，系统 MUST 通过出站长轮询（Long Polling）接收 Telegram 用户消息与按钮回调，无需监听入站 HTTP 端口或配置公网 Webhook。系统 MUST 严格校验来源会话标识，仅响应主 `chat_id` 及 `allowed_chat_ids` 白名单内的授权会话（并把菜单与查询结果回复到发起请求的对应会话），同时静默忽略任何未授权会话。

#### Scenario: 白名单内的多个用户私聊均能独立查询菜单
- **WHEN** 主 `chat_id` 为 `12345` 且 `allowed_chat_ids` 包含 `67890`，用户 `67890` 向 Bot 发送 `/menu` 或点击菜单按钮
- **THEN** Bot 校验通过并将菜单或日志报表直接发送给会话 `67890`

#### Scenario: 未授权会话发来菜单指令时静默忽略
- **WHEN** 既不是主 `chat_id` 也不在 `allowed_chat_ids` 中的用户向 Bot 发送 `/menu` 或点击菜单按钮
- **THEN** 系统忽略该更新，不返回任何账号、组合或日志信息

#### Scenario: 发生长轮询冲突或网络异常时优雅退避重试
- **WHEN** 长轮询遇到网络超时或 HTTP 409 冲突响应
- **THEN** 系统记录告警日志并在短暂退避后继续轮询，MUST NOT 导致抢机调度线程崩溃
