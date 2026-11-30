"""Metadata registry providing localized descriptions for every configuration field."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldMeta:
    """Human-readable label and explanation for a configuration key."""

    key: str
    label_zh: str
    label_en: str
    desc_zh: str
    desc_en: str
    sensitive: bool = False

    def label(self, lang: str) -> str:
        return self.label_zh if lang == "zh" else self.label_en

    def description(self, lang: str) -> str:
        return self.desc_zh if lang == "zh" else self.desc_en


FIELD_REGISTRY: dict[str, FieldMeta] = {
    "language": FieldMeta(
        key="language",
        label_zh="界面与通知语言",
        label_en="Language",
        desc_zh="控制 CLI 交互提示、配置说明、日志及消息推送的语言，可选 zh（中文）或 en（英文）。",
        desc_en="Controls CLI prompts, config descriptions, logs, and notifications (zh or en).",
    ),
    "timezone": FieldMeta(
        key="timezone",
        label_zh="统计与日志时区",
        label_en="Timezone",
        desc_zh="用于切分每日请求统计与格式化日志时间，默认 local（跟随系统），支持 IANA 时区名如 Asia/Shanghai 或 UTC。",
        desc_en="Timezone for daily attempt counters and log timestamps. Default 'local' or an IANA name like 'Asia/Shanghai' / 'UTC'.",
    ),
    "retry.interval_seconds": FieldMeta(
        key="retry.interval_seconds",
        label_zh="基础轮询间隔（秒）",
        label_en="Polling Interval (s)",
        desc_zh="每次尝试创建实例后的基础等待秒数，建议 30-60 秒以避免频繁触发 429 限流。",
        desc_en="Base wait seconds between launch attempts. Recommended 30-60s to avoid 429 throttling.",
    ),
    "retry.jitter_seconds": FieldMeta(
        key="retry.jitter_seconds",
        label_zh="随机抖动范围（秒）",
        label_en="Jitter (s)",
        desc_zh="在基础间隔上额外叠加 0~N 秒的随机延迟，使请求节奏更自然。",
        desc_en="Random extra delay (0..N seconds) added to each interval.",
    ),
    "retry.backoff_base_seconds": FieldMeta(
        key="retry.backoff_base_seconds",
        label_zh="429 退避基数（秒）",
        label_en="429 Backoff Base (s)",
        desc_zh="遇到 OCI 429 TooManyRequests 限流时，首次指数退避的起始等待秒数。",
        desc_en="Initial backoff seconds when hitting OCI 429 TooManyRequests.",
    ),
    "retry.backoff_max_seconds": FieldMeta(
        key="retry.backoff_max_seconds",
        label_zh="429 最大退避上限（秒）",
        label_en="429 Max Backoff (s)",
        desc_zh="连续触发限流时指数退避的最大等待秒数上限。",
        desc_en="Maximum exponential backoff cap in seconds for 429 responses.",
    ),
    "retry.max_attempts": FieldMeta(
        key="retry.max_attempts",
        label_zh="最大尝试次数",
        label_en="Max Attempts",
        desc_zh="每个账号最多尝试创建的次数，0 表示不限制直到抢到或遇到致命错误。",
        desc_en="Max launch attempts per account (0 = unlimited until success or fatal error).",
    ),
    "guardrails.allow_paid": FieldMeta(
        key="guardrails.allow_paid",
        label_zh="允许付费规格",
        label_en="Allow Paid Specs",
        desc_zh="防误扣费总开关。默认 false 严格拦截超出 Always Free 额度的规格，设为 true 将跳过免费校验。",
        desc_en="Anti-billing safety switch. Keep false to block specs exceeding Always Free limits.",
    ),
    "guardrails.max_arm_ocpus": FieldMeta(
        key="guardrails.max_arm_ocpus",
        label_zh="ARM 最大 OCPU 上限",
        label_en="Max ARM OCPUs",
        desc_zh="账号级 ARM (A1.Flex) 已有+待创建总 OCPU 上限校验阈值（例如 2.0）。",
        desc_en="Total ARM (A1.Flex) OCPU guardrail threshold (existing + requested).",
    ),
    "guardrails.max_arm_memory_gb": FieldMeta(
        key="guardrails.max_arm_memory_gb",
        label_zh="ARM 最大内存上限（GB）",
        label_en="Max ARM Memory (GB)",
        desc_zh="账号级 ARM (A1.Flex) 已有+待创建总内存上限校验阈值（例如 12.0）。",
        desc_en="Total ARM (A1.Flex) memory GB guardrail threshold (existing + requested).",
    ),
    "guardrails.max_boot_volume_gb": FieldMeta(
        key="guardrails.max_boot_volume_gb",
        label_zh="引导卷总容量上限（GB）",
        label_en="Max Boot Volume (GB)",
        desc_zh="账号下所有引导卷合计容量上限（默认 200GB），防止磁盘超额产生存储费用。",
        desc_en="Total boot volume GB limit across the compartment (default 200GB).",
    ),
    "guardrails.max_amd_micro_count": FieldMeta(
        key="guardrails.max_amd_micro_count",
        label_zh="AMD Micro 实例数量上限",
        label_en="Max AMD Micro Count",
        desc_zh="账号下允许的 VM.Standard.E2.1.Micro 免费实例最大数量（通常为 2）。",
        desc_en="Maximum allowed VM.Standard.E2.1.Micro instances (typically 2).",
    ),
    "notifications.telegram.enabled": FieldMeta(
        key="notifications.telegram.enabled",
        label_zh="启用 Telegram 通知",
        label_en="Enable Telegram",
        desc_zh="是否在抢机成功或致命错误停止时通过 Telegram Bot 发送通知。",
        desc_en="Send Telegram Bot alerts on instance creation or fatal error.",
    ),
    "notifications.telegram.bot_token": FieldMeta(
        key="notifications.telegram.bot_token",
        label_zh="Telegram Bot Token",
        label_en="Telegram Bot Token",
        desc_zh="从 @BotFather 获取的机器人 Token，打印时会自动脱敏。",
        desc_en="Bot token from @BotFather (automatically masked when displayed).",
        sensitive=True,
    ),
    "notifications.telegram.chat_id": FieldMeta(
        key="notifications.telegram.chat_id",
        label_zh="Telegram Chat ID",
        label_en="Telegram Chat ID",
        desc_zh="接收通知的个人或群组 Chat ID。",
        desc_en="Target Telegram user or group chat ID.",
    ),
    "notifications.telegram.bot_menu_enabled": FieldMeta(
        key="notifications.telegram.bot_menu_enabled",
        label_zh="启用 Telegram 交互菜单",
        label_en="Enable Telegram Menu",
        desc_zh="启用 Telegram 通知时同步开启长轮询菜单，无需公网端口即可在 Telegram 查询请求/成功/报错日志。",
        desc_en="Enable long-polling Telegram interactive menu to query request, success, and error logs without opening inbound ports.",
    ),
    "notifications.telegram.allowed_chat_ids": FieldMeta(
        key="notifications.telegram.allowed_chat_ids",
        label_zh="Telegram 菜单白名单 Chat IDs",
        label_en="Allowed Telegram Chat IDs",
        desc_zh="允许私聊使用 Telegram 交互菜单的额外 Chat ID 列表（CLI 设置时用逗号分隔，如 111,222；留空则仅允许主 chat_id）。",
        desc_en="Additional Telegram chat IDs allowed to query the bot menu via private chat (comma-separated in CLI, e.g. 111,222).",
    ),
    "notifications.webhook.enabled": FieldMeta(
        key="notifications.webhook.enabled",
        label_zh="启用 Webhook 通知",
        label_en="Enable Webhook",
        desc_zh="是否向指定 URL 发送 HTTP POST JSON 通知（兼容飞书、钉钉、企业微信、Discord 等）。",
        desc_en="Send HTTP POST JSON notifications to a custom webhook URL.",
    ),
    "notifications.webhook.url": FieldMeta(
        key="notifications.webhook.url",
        label_zh="Webhook URL",
        label_en="Webhook URL",
        desc_zh="接收 JSON 推送的目标 HTTP/HTTPS 地址。",
        desc_en="Destination HTTP/HTTPS URL for webhook POST payloads.",
        sensitive=True,
    ),
    "notifications.webhook.headers": FieldMeta(
        key="notifications.webhook.headers",
        label_zh="Webhook 自定义请求头",
        label_en="Webhook Headers",
        desc_zh="可选的 HTTP 自定义请求头（如鉴权 Token），终端打印时自动脱敏。",
        desc_en="Optional custom HTTP headers for webhook requests (automatically masked when displayed).",
        sensitive=True,
    ),
    "account.name": FieldMeta(
        key="account.name",
        label_zh="账号名称",
        label_en="Account Name",
        desc_zh="用于在日志、状态文件和 CLI 命令中区分不同 OCI 账号的唯一名称。",
        desc_en="Unique identifier for this OCI account in logs, state, and CLI.",
    ),
    "account.enabled": FieldMeta(
        key="account.enabled",
        label_zh="是否启用",
        label_en="Enabled",
        desc_zh="控制执行 `run` 时是否包含该账号；抢到实例后会自动置为 false 彻底停止。",
        desc_en="Whether `run` includes this account. Automatically set to false after success.",
    ),
    "account.oci_config_file": FieldMeta(
        key="account.oci_config_file",
        label_zh="OCI 配置文件路径",
        label_en="OCI Config File",
        desc_zh="本地 OCI CLI 配置文件路径（通常为 ~/.oci/config），使用内联凭证时可留空。",
        desc_en="Path to OCI config file (usually ~/.oci/config). Optional if using inline credentials.",
    ),
    "account.oci_profile": FieldMeta(
        key="account.oci_profile",
        label_zh="OCI Profile 名称",
        label_en="OCI Profile",
        desc_zh="~/.oci/config 中对应的配置段名称（如 DEFAULT）。",
        desc_en="Profile section name inside ~/.oci/config (e.g., DEFAULT).",
    ),
    "account.tenancy": FieldMeta(
        key="account.tenancy",
        label_zh="租户 OCID (Tenancy)",
        label_en="Tenancy OCID",
        desc_zh="内联凭证模式下的 OCI Tenancy OCID。",
        desc_en="OCI Tenancy OCID when using inline credentials.",
    ),
    "account.user": FieldMeta(
        key="account.user",
        label_zh="用户 OCID (User)",
        label_en="User OCID",
        desc_zh="内联凭证模式下的 OCI User OCID。",
        desc_en="OCI User OCID when using inline credentials.",
    ),
    "account.fingerprint": FieldMeta(
        key="account.fingerprint",
        label_zh="API 密钥指纹 (Fingerprint)",
        label_en="API Key Fingerprint",
        desc_zh="内联凭证模式下的 API 公钥指纹，打印时自动脱敏。",
        desc_en="API signing key fingerprint for inline credentials (masked on display).",
        sensitive=True,
    ),
    "account.key_file": FieldMeta(
        key="account.key_file",
        label_zh="API 私钥文件路径",
        label_en="Private Key File",
        desc_zh="内联凭证模式下的 OCI API 私钥（.pem）文件路径。",
        desc_en="Path to the OCI API private key (.pem) file for inline credentials.",
    ),
    "account.region": FieldMeta(
        key="account.region",
        label_zh="区域 (Region)",
        label_en="Region",
        desc_zh="内联凭证模式下使用的 OCI 区域标识（如 ap-tokyo-1、us-ashburn-1）。",
        desc_en="OCI region identifier when using inline credentials (e.g., ap-tokyo-1).",
    ),
    "account.compartment_id": FieldMeta(
        key="account.compartment_id",
        label_zh="区间 OCID (Compartment)",
        label_en="Compartment OCID",
        desc_zh="实例所在的 Compartment OCID；设为 auto 时自动使用租户根区间（Tenancy OCID）。",
        desc_en="Target Compartment OCID; 'auto' uses the tenancy root compartment.",
    ),
    "account.ssh_public_key_path": FieldMeta(
        key="account.ssh_public_key_path",
        label_zh="SSH 公钥路径",
        label_en="SSH Public Key Path",
        desc_zh="注入新建实例的 SSH 公钥文件路径（如 ~/.ssh/id_rsa.pub），用于免密登录。",
        desc_en="Path to SSH public key injected into launched instances.",
    ),
    "account.subnet_id": FieldMeta(
        key="account.subnet_id",
        label_zh="子网 OCID (Subnet)",
        label_en="Subnet OCID",
        desc_zh="指定公网子网 OCID；设为 auto 时自动复用已有公网子网或自动创建仅放行 22 端口的 VCN/子网。",
        desc_en="Explicit Subnet OCID; 'auto' reuses an existing public subnet or creates one (SSH 22 only).",
    ),
    "account.availability_domain": FieldMeta(
        key="account.availability_domain",
        label_zh="可用区 (AD)",
        label_en="Availability Domain",
        desc_zh="指定单个可用区名称；设为 auto 时自动枚举该 Region 所有 AD 并轮转尝试。",
        desc_en="Explicit AD name; 'auto' discovers all ADs in the region and rotates through them.",
    ),
    "target.shape": FieldMeta(
        key="target.shape",
        label_zh="实例规格 (Shape)",
        label_en="Instance Shape",
        desc_zh="OCI 计算规格名称，如 VM.Standard.A1.Flex（ARM）或 VM.Standard.E2.1.Micro（AMD）。",
        desc_en="OCI compute shape (e.g., VM.Standard.A1.Flex or VM.Standard.E2.1.Micro).",
    ),
    "target.ocpus": FieldMeta(
        key="target.ocpus",
        label_zh="OCPU 核心数",
        label_en="OCPUs",
        desc_zh="Flex 规格的 CPU 核心数（例如 2.0）。非 Flex 固定规格可忽略。",
        desc_en="Number of OCPUs for Flex shapes (e.g., 2.0).",
    ),
    "target.memory_in_gbs": FieldMeta(
        key="target.memory_in_gbs",
        label_zh="内存大小（GB）",
        label_en="Memory (GB)",
        desc_zh="Flex 规格的内存容量 GB（例如 12.0）。非 Flex 固定规格可忽略。",
        desc_en="Memory size in GB for Flex shapes (e.g., 12.0).",
    ),
    "target.boot_volume_size_in_gbs": FieldMeta(
        key="target.boot_volume_size_in_gbs",
        label_zh="引导卷大小（GB）",
        label_en="Boot Volume (GB)",
        desc_zh="系统盘大小（最小 50GB，需注意账号总引导卷不要超过 200GB 免费上限）。",
        desc_en="Boot volume size in GB (minimum 50GB; keep total <= 200GB for Always Free).",
    ),
    "target.os_name": FieldMeta(
        key="target.os_name",
        label_zh="操作系统名称",
        label_en="OS Name",
        desc_zh="当 image_id 为 auto 时，用于筛选系统镜像的名称（如 Canonical Ubuntu）。",
        desc_en="OS display name filter when image_id is 'auto' (e.g., Canonical Ubuntu).",
    ),
    "target.os_version": FieldMeta(
        key="target.os_version",
        label_zh="操作系统版本",
        label_en="OS Version",
        desc_zh="当 image_id 为 auto 时，用于筛选系统镜像的版本号（如 22.04）。",
        desc_en="OS version filter when image_id is 'auto' (e.g., 22.04).",
    ),
    "target.image_id": FieldMeta(
        key="target.image_id",
        label_zh="镜像 OCID",
        label_en="Image OCID",
        desc_zh="显式指定镜像 OCID；设为 auto 时自动匹配该 Region 与规格架构兼容的最新镜像。",
        desc_en="Explicit Image OCID; 'auto' resolves the latest compatible image for the region & shape.",
    ),
}


def get_field_meta(key: str) -> FieldMeta | None:
    """Look up metadata for a configuration key."""
    return FIELD_REGISTRY.get(key)
