# OCI 资源发现与实例创建（OCI Resource Discovery）

## Purpose
定义工具如何调用 OCI SDK 解析创建实例所需的依赖参数（`availability_domain`、`image_id`、`subnet_id`）并完成实例创建。

## Requirements

### Requirement: REQ-OCI-01 显式指定优先 + `auto` 自动兜底
对于创建实例的各项前置依赖（`compartment_id`、`availability_domain`、`image_id`、`subnet_id`）：
- 若用户在配置中显式指定了具体值或 OCID，工具 MUST 严格按用户指定的值执行，MUST NOT 覆盖或额外新建资源。
- 若配置值为 `"auto"`（默认），工具 MUST 通过 OCI API 自动查询、复用或在缺失时按需创建。

#### Scenario: 显式指定已有子网 OCID
- **WHEN** 账号中已有自定义子网且用户配置了 `subnet_id: ocid1.subnet...`
- **THEN** 工具直接使用该子网，不新建任何 VCN 或子网资源

### Requirement: REQ-OCI-02 可用区（AD）自动发现
当 `availability_domain` 为 `"auto"` 时，工具 MUST 调用 `IdentityClient.list_availability_domains` 获取当前账号所在 Region 下的全部可用区名称，用于后续轮询调度。

#### Scenario: 自动发现当前 Region 下全部可用区
- **WHEN** 账号配置 `availability_domain: auto`
- **THEN** 工具调用 `list_availability_domains` 返回该 Region 下所有可用区列表

### Requirement: REQ-OCI-03 系统镜像 OCID 自动匹配
当 `image_id` 为 `"auto"` 时，工具 MUST 调用 `ComputeClient.list_images` 并按以下条件过滤：
- `compartment_id`
- `shape`（确保指令集架构兼容，例如 `VM.Standard.A1.Flex` 对应 `aarch64`，`VM.Standard.E2.1.Micro` 对应 `x86_64`）
- `operating_system`（`os_name`）与 `operating_system_version`（`os_version`）
并按 `time_created` 降序排列，自动选取最新版本的兼容镜像 OCID。

#### Scenario: 自动匹配最新兼容镜像
- **WHEN** 目标规格配置 `image_id: auto` 并指定 `shape`、`os_name` 与 `os_version`
- **THEN** 工具按兼容规格与系统版本过滤并选取 `time_created` 最新的镜像 OCID

### Requirement: REQ-OCI-04 网络资源复用与自动创建
当 `subnet_id` 为 `"auto"` 时，工具 MUST 按以下顺序处理：
1. **优先复用已有网络**：查询当前区间下已存在的 VCN 与子网。若已存在关联了 Internet Gateway 且允许公网 IP（`prohibit_public_ip_on_vcnic == False`）的公网子网，直接复用该子网。
2. **缺失时自动创建**：若未找到可用的公网子网，则自动创建一套最小可用网络资源：
   - 1 个 VCN（如 `10.0.0.0/16`）
   - 1 个启用状态的 Internet Gateway
   - 默认路由表添加 `0.0.0.0/0` -> Internet Gateway 规则
   - 安全列表仅放行 **入站 TCP `22`（SSH）端口（`0.0.0.0/0`）** 及常规出站规则
   - 1 个公网子网（如 `10.0.0.0/24`）关联上述配置

#### Scenario: 空账号自动创建最小可用网络并在后续复用
- **WHEN** 全新的 OCI 空账号（无 VCN）使用 `subnet_id: auto` 执行 `dry-run` 或 `run`
- **THEN** 工具自动创建 VCN、IGW、路由表、仅放行 22 端口的安全列表和公网子网，并在后续重试中直接复用该子网

### Requirement: REQ-OCI-05 实例创建约束
创建实例时 MUST 遵守以下安全与边界约束：
- **公网 IPv4**：创建实例时 VNIC 默认设置 `assign_public_ip=True`，确保分配公网 IPv4。
- **最小端口暴露**：自动创建的安全列表仅放行入站 TCP `22`（SSH）端口。
- **不支持扩展项**：系统 MUST NOT 注入 `cloud-init` / `user_data` 初始化脚本，也 MUST NOT 支持自定义安全组放行端口。

#### Scenario: 创建实例时默认分配公网 IPv4 且不注入 user_data
- **WHEN** 工具调用 OCI `launch_instance` 创建实例
- **THEN** VNIC 设置 `assign_public_ip=True`，且请求中不包含 `user_data` / `cloud-init` 脚本
