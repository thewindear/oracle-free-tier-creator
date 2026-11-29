# Oracle Free Tier Creator

开源的多账号 Oracle Cloud Infrastructure (OCI) Always Free 免费云服务器自动创建工具（Python CLI + Docker）。

> **重要提示**：Oracle 免费资源配额可能会随时调整。本工具**不会**替您自动分配或猜测免费额度，请务必在初始化前核对官方最新说明：
> https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm

## 核心特性

- **全交互式 CLI（无需手改 YAML）**：
  - `oci-creator init`：交互式向导（选择语言、阅读官方免费额度提醒、添加多个 OCI 账号、自定义规格、配置通知）。
  - `oci-creator config show`：逐项打印**配置名称 + 当前值 + 中文/英文作用说明**；多账号默认支持交互式 Tab 切换查看，也可使用 `--account <name>` 或 `--all`。
  - `oci-creator config edit`：逐项交互式修改配置。
  - `oci-creator config set / account / target`：命令行直接增删改账号与规格。
- **多账号独立调度 & 防限流**：
  - 每次轮询仅尝试 1 个 `(规格, 可用区)` 组合并按顺序轮转（Round-Robin），配合随机抖动与 `429 TooManyRequests` 自适应指数退避。
- **防误扣费三重保障**：
  - 默认 `allow_paid: false` 拦截超额规格与已有资源叠加超限；
  - `init` / `dry-run` / 首次 `run` 前调用 Oracle 公开价目表接口预估按量付费参考价；
  - **成功即彻底停止**：抢到 1 台后立即停止该账号、写入 `state.json` 并自动禁用；若后续尝试重新开启，CLI 会弹出**红色高风险警告**。
- **零门槛资源自动解析**：支持 `auto` 自动发现可用区、匹配最新兼容系统镜像、复用或自动创建仅放行 22 端口的 VCN/公网子网。
- **通知与双语**：支持简体中文（`zh`）与英文（`en`），支持本地轮转日志、Telegram 与通用 Webhook。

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

## Docker 部署

```bash
# 先在本地运行一次 oci-creator init 生成 config.yaml
docker compose up -d
```
