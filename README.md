# Oracle Free Tier Creator

开源的多账号 Oracle Cloud Infrastructure (OCI) Always Free 免费云服务器自动创建工具（Python CLI + Docker）。

> **重要提示**：Oracle 免费资源配额可能会随时调整。本工具**不会**替您自动分配或猜测免费额度，请务必在初始化前核对官方最新说明：
> https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm

## 核心特性

- **全交互式 CLI（无需手改 YAML）**：
  - `oci-creator init`：交互式向导（选择语言、阅读官方免费额度提醒、添加多个 OCI 账号、自定义规格、配置时区与通知）。
  - `oci-creator config show`：逐项打印**配置名称 + 当前值 + 中文/英文作用说明**；多账号默认支持交互式 Tab 切换查看，也可使用 `--account <name>` 或 `--all`。
  - `oci-creator config edit`：逐项交互式修改配置。
  - `oci-creator config set / account / target`：命令行直接增删改账号与规格。
- **多账号独立调度 & 防限流**：
  - 每次轮询仅尝试 1 个 `(规格, 可用区)` 组合并按顺序轮转（Round-Robin），配合随机抖动与 `429 TooManyRequests` 自适应指数退避。
  - 终端与文件日志按组合输出**今日第 X 次 / 总第 Y 次**尝试计数，与 Telegram 统计口径一致。
- **防误扣费三重保障**：
  - 默认 `allow_paid: false` 拦截超额规格与已有资源叠加超限；
  - `init` / `dry-run` / 首次 `run` 前调用 Oracle 公开价目表接口预估按量付费参考价；
  - **成功即彻底停止**：抢到 1 台后立即停止该账号、写入 `state.json` 并自动禁用；若后续尝试重新开启，CLI 会弹出**红色高风险警告**。
- **零门槛资源自动解析**：支持 `auto` 自动发现可用区、匹配最新兼容系统镜像、复用或自动创建仅放行 22 端口的 VCN/公网子网。
- **通知与双语**：支持简体中文（`zh`）与英文（`en`），支持本地轮转日志、Telegram 与通用 Webhook。
- **Telegram 交互式日志菜单（无需公网后端接口）**：
  - 启用 Telegram 通知后通过 Bot API **长轮询（`getUpdates`）** 提供交互菜单，无需开放入站端口、公网 IP、域名或 HTTPS 证书。
  - 所有账号抢占完成后，只要菜单开关开启，进程会继续保持 Bot 在线供查询，直到手动停止（`Ctrl+C` / `SIGTERM`）。

## 快速开始

```bash
# 1. 安装
pip install -e .

# 2. 交互式初始化配置
oci-creator init

# 3. 无损预检与费用预估
oci-creator dry-run

# 4. 启动抢占
oci-creator run
```

## Telegram 交互菜单与通知

### 1. 菜单结构与快捷命令

启动 `oci-creator run` 后，在 Telegram 机器人聊天窗口发送 `/menu`（或 `/start`）即可在输入框下方看到常驻菜单，左下角也会自动注册快捷命令：

- **📋 申请日志**（点击后弹出二级内嵌按钮）：
  - **📊 请求日志**（快捷命令 `/requests`）：按账号展示每个申请组合（如 `us-01 | VM.Standard.A1.Flex 2C/12G @ AD-1`）的**今日尝试次数**与**累计总次数**，并附带 **📅 近 7 天明细** 按钮展开按日统计（本地 `state.json` 保留最近 30 天）。
  - **✅ 成功日志**（快捷命令 `/success`）：按账号展示历史成功创建记录（组合、公网 IP、实例 OCID、创建时间）。
- **🚨 报错日志**（快捷命令 `/errors`）：排除正常的「无库存」与「429 限流」，三态展示各账号健康状态：
  - `✅ 无报错`：运行正常且无真实异常。
  - `⚠️ 曾有报错（已恢复，最近 N 条）`：曾发生瞬时错误但后续已恢复，展示最近 3 条摘要。
  - `❌ 异常停止`：因鉴权、配额或初始化失败停止，展示错误分类、时间与精简错误信息。

> **安全说明**：Bot 严格校验来源 `chat_id`，仅响应 `config.yaml` 中主 `chat_id` 及 `allowed_chat_ids` 白名单内的授权会话，忽略其他用户的任何消息或按钮回调。如需多人私聊共用，可执行：
> ```bash
> oci-creator config set notifications.telegram.allowed_chat_ids "好友ChatID1,好友ChatID2"
> ```

### 2. 抢占成功推送示例

当某账号成功创建实例时，除了立即停止该账号并写入 `state.json`，还会主动向 Telegram 推送：

```text
🎉 Oracle 免费实例创建成功：us-01

账号：us-01
区域：us-phoenix-1
可用区：Uocm:US-PHOENIX-1-AD-1
规格：VM.Standard.A1.Flex
实例 OCID：ocid1.instance.oc1...
公网 IP：1.2.3.4
该账号的抢占任务已自动彻底停止。
```

### 3. 老项目升级配置

现有 `config.yaml` 与 `state.json` 无需手工迁移即可兼容。若老项目升级后未看到菜单，按以下步骤检查：

```bash
# 1. 确保开启了 Telegram 通知与交互菜单开关
oci-creator config set notifications.telegram.enabled true
oci-creator config set notifications.telegram.bot_menu_enabled true

# 2. 建议设置统计时区（Docker 容器默认为 UTC，建议设为 Asia/Shanghai）
oci-creator config set timezone Asia/Shanghai

# 3. 如需切换菜单语言（zh / en）
oci-creator config set language zh
```

然后重启服务（Docker 用户执行 `docker compose up -d --build`），在 Telegram 向机器人发送一次 `/menu` 即可显示底部菜单。

## Docker 部署

```bash
# 1. 先在本地运行一次 oci-creator init 生成 config.yaml
oci-creator init

# 2. 构建并后台启动（含 tzdata 时区支持与持久化挂载）
docker compose up -d --build
```
