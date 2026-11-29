# 项目规范：Oracle 免费云服务器自动创建工具（Oracle Free Tier Creator）

## 1. 项目概述
**Oracle Free Tier Creator**（`oracle-free-tier-creator`）是一个面向所有人的开源 Python 命令行工具，用于自动化创建 Oracle Cloud Infrastructure (OCI) 永久免费（Always Free）云服务器实例。由于 Oracle 每天释放的免费实例宿主机容量有限且不公开具体数量，本工具通过多账号独立轮询、安全限流退避以及严格的防误扣费校验机制，持续尝试为用户创建符合配置要求的免费实例。

## 2. 核心目标
- **全流程 CLI 交互，零手改配置**：提供交互式初始化向导（`init`）与完整的命令行配置管理（`config`），用户无需手动编辑 YAML 文件即可完成全部配置与修改。
- **多账号与多规格自定义**：支持在一个配置文件中同时管理多个 OCI 账号与 Region，每个账号可自定义按优先级排列的候选实例规格列表。
- **默认安全，防止误扣费**：通过“用户显式选择规格 + 官方免费额度文档提醒 + 运行前配额预检 + 成功即彻底停止 + 再次开启红色风险警告”五重机制，最大限度避免产生意外账单。
- **零门槛资源自动解析**：支持手动指定参数与 `auto` 自动模式（自动发现可用区 AD、自动匹配最新兼容系统镜像、自动复用或创建 VCN/公网子网/网关/安全组）。
- **中英双语支持（ZH / EN）**：CLI 提示、配置项说明、日志输出与消息推送均支持简体中文与英文切换。

## 3. 非目标边界（明确不做）
- 不支持 `cloud-init` / 自定义 `user_data` 初始化脚本，也不支持自定义安全组放行端口（自动创建的安全组仅放行 SSH `22` 端口）。
- 不替用户自动决定或猜测免费配额规格，所有实例规格必须由用户显式选择与确认。
- 不绕过 OCI 鉴权机制、API 频率限制或账号限制。

## 4. 技术栈
- **开发语言**：Python >= 3.10
- **OCI 接入**：官方 `oci` Python SDK（`ComputeClient`、`VirtualNetworkClient`、`IdentityClient`、`BlockstorageClient`）
- **CLI 与终端交互**：`typer` + `rich`
- **配置校验与存储**：`pydantic` v2 + `PyYAML`（`config.yaml`）
- **状态持久化**：本地 JSON 文件（`state.json`）
- **消息通知**：`requests`（Telegram Bot API 与通用 Webhook）
- **部署方式**：本地 CLI、`Dockerfile`、`docker-compose.yml`

## 5. 规范文档索引
| 模块规范 | 文档路径 | 覆盖范围 |
| :--- | :--- | :--- |
| 多账号配置与国际化 | [spec.md](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/openspec/specs/multi-account-config/spec.md) | `config.yaml` 结构、多账号模型、候选规格定义、中英双语（`zh`/`en`） |
| 交互式 CLI 与配置管理 | [spec.md](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/openspec/specs/cli-interactive-ux/spec.md) | `init` 向导、`config show/edit/set/account/target`、`status`、`dry-run`、`run` |
| OCI 资源发现与实例创建 | [spec.md](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/openspec/specs/oci-resource-discovery/spec.md) | `auto` 与手动指定混合解析（AD、镜像、VCN/子网、公网 IPv4、22 端口） |
| 调度策略、异常处理与状态持久化 | [spec.md](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/openspec/specs/scheduling-and-state/spec.md) | `(规格, 可用区)` 单次轮转、429 指数退避、`state.json`、成功即停与红色风险警告 |
| 免费额度校验、日志与通知 | [spec.md](file:///Users/laiwenbang/Desktop/codex-lab/oracle-free-tier-creator/openspec/specs/guardrails-and-notifications/spec.md) | Always Free 防误扣费校验、官方文档提醒、轮转日志、Telegram 与 Webhook、Docker 部署 |
