"""Bilingual (zh / en) localization catalog."""

from __future__ import annotations

ALWAYS_FREE_DOC_URL = (
    "https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm"
)

MESSAGES: dict[str, dict[str, str]] = {
    "always_free_banner_title": {
        "zh": "Oracle Always Free 免费额度重要提示",
        "en": "Oracle Always Free Resources Notice",
    },
    "always_free_banner_body": {
        "zh": (
            "Oracle 免费资源配额可能会随时调整（例如目前常见的 ARM 免费额度为 2 OCPU / 12GB 内存 / 200GB 引导卷）。\n"
            "本工具不会替您自动决定或分配免费额度，所有规格均需由您自行核对后显式选择。\n"
            f"请先查阅 Oracle 官方最新说明：{ALWAYS_FREE_DOC_URL}"
        ),
        "en": (
            "Oracle Always Free limits may change over time (e.g., 2 OCPUs / 12GB RAM / 200GB boot volume).\n"
            "This tool NEVER auto-guesses or silently assigns your quota. You must explicitly choose your target specs.\n"
            f"Please verify the latest official limits at: {ALWAYS_FREE_DOC_URL}"
        ),
    },
    "confirm_continue": {
        "zh": "我已核对官方 Always Free 免费资源说明，继续配置",
        "en": "I have reviewed the official Always Free limits and want to continue",
    },
    "init_welcome": {
        "zh": "欢迎使用 Oracle Free Tier Creator 交互式配置向导",
        "en": "Welcome to the Oracle Free Tier Creator interactive setup wizard",
    },
    "select_language": {
        "zh": "请选择界面与通知语言 (zh=简体中文 / en=English)",
        "en": "Select interface & notification language (zh=Chinese / en=English)",
    },
    "config_saved": {
        "zh": "配置已保存至 {path}",
        "en": "Configuration saved to {path}",
    },
    "config_not_found": {
        "zh": "未找到配置文件：{path}。请先运行 `oci-creator init` 初始化。",
        "en": "Configuration file not found: {path}. Run `oci-creator init` first.",
    },
    "next_step_dry_run": {
        "zh": "建议下一步运行 `oci-creator dry-run` 进行无损预检与费用预估。",
        "en": "Recommended next step: run `oci-creator dry-run` for pre-flight checks and cost estimation.",
    },
    "config_show_global_title": {
        "zh": "全局配置（含每项说明）",
        "en": "Global Configuration (with descriptions)",
    },
    "config_show_account_title": {
        "zh": "账号配置：{name}",
        "en": "Account Configuration: {name}",
    },
    "config_show_col_key": {
        "zh": "配置项",
        "en": "Key",
    },
    "config_show_col_val": {
        "zh": "当前值",
        "en": "Value",
    },
    "config_show_col_desc": {
        "zh": "作用说明",
        "en": "Description",
    },
    "config_switch_account_prompt": {
        "zh": "选择要查看的账号编号（输入 q 退出）",
        "en": "Select account number to view (or 'q' to quit)",
    },
    "config_edit_select_section": {
        "zh": "请选择要逐项修改的配置范围（输入编号或 q 保存退出）",
        "en": "Select section to edit field-by-field (number or 'q' to save & exit)",
    },
    "config_edit_global_option": {
        "zh": "全局配置（语言、重试策略、防误扣费、通知）",
        "en": "Global settings (language, retry, guardrails, notifications)",
    },
    "config_edit_keep_hint": {
        "zh": "直接回车保持当前值",
        "en": "Press Enter to keep current value",
    },
    "config_set_success": {
        "zh": "已更新 {key} = {value}",
        "en": "Updated {key} = {value}",
    },
    "account_not_found": {
        "zh": "未找到名为 `{name}` 的账号。",
        "en": "Account `{name}` not found.",
    },
    "account_enabled": {
        "zh": "已启用账号 `{name}`。",
        "en": "Enabled account `{name}`.",
    },
    "account_disabled": {
        "zh": "已停用账号 `{name}`。",
        "en": "Disabled account `{name}`.",
    },
    "account_removed": {
        "zh": "已删除账号 `{name}`。",
        "en": "Removed account `{name}`.",
    },
    "red_warning_title": {
        "zh": "高风险警告：该账号此前已成功抢到过实例！",
        "en": "HIGH RISK WARNING: This account has already succeeded!",
    },
    "red_warning_body": {
        "zh": (
            "账号 `{name}` 在本地状态记录中已处于 [succeeded] 状态，且抢占任务已彻底停止。\n"
            "已创建实例信息：OCID={instance_id} | 规格={shape} | 公网IP={public_ip}\n"
            "原因说明：继续开启或重新运行该账号，极有可能超出 Oracle Always Free 免费额度上限，"
            "从而产生按量计费账单！"
        ),
        "en": (
            "Account `{name}` is already marked [succeeded] in local state and its task was permanently stopped.\n"
            "Existing instance: OCID={instance_id} | Shape={shape} | Public IP={public_ip}\n"
            "WARNING: Re-enabling or running this account again risks exceeding Oracle Always Free limits "
            "and incurring pay-as-you-go charges!"
        ),
    },
    "red_warning_confirm": {
        "zh": "我已了解可能产生的收费风险，确认仍要继续",
        "en": "I understand the billing risk and still want to proceed",
    },
    "pricing_title": {
        "zh": "创建前实时费用预估（Oracle 官方公开价目表）",
        "en": "Pre-Launch Cost Estimation (Oracle Public Price List)",
    },
    "pricing_unreachable": {
        "zh": (
            "暂无法连接 Oracle 公开价目表接口（{error}），无法获取实时官网报价。"
            f"请务必人工核对：{ALWAYS_FREE_DOC_URL}"
        ),
        "en": (
            "Unable to reach Oracle Public Price List API ({error}). "
            f"Please manually verify current pricing & Always Free rules at: {ALWAYS_FREE_DOC_URL}"
        ),
    },
    "pricing_estimate_line": {
        "zh": (
            "规格 {shape} ({ocpus}C/{mem}GB, 磁盘 {boot}GB)：按官方 PAYG 定价参考约为 "
            "${hourly:.4f}/小时（约 ${monthly:.2f}/月）。若符合官网最新 Always Free 条件则为 $0。"
        ),
        "en": (
            "Target {shape} ({ocpus}C/{mem}GB, Boot {boot}GB): Public PAYG reference ~"
            "${hourly:.4f}/hr (~${monthly:.2f}/mo). $0 if covered by current Always Free limits."
        ),
    },
    "existing_usage_line": {
        "zh": "账号当前已有用量：{instances} 台实例（ARM {arm_ocpus}C/{arm_mem}GB，AMD Micro {amd_count} 台），引导卷共 {boot_gb}GB。",
        "en": "Current account usage: {instances} instance(s) (ARM {arm_ocpus}C/{arm_mem}GB, AMD Micro {amd_count}), Boot volumes {boot_gb}GB.",
    },
    "run_confirm_start": {
        "zh": "已展示上述费用预估与风险提示，是否确认启动抢占任务？",
        "en": "Reviewed cost estimates and warnings above. Start provisioning loop?",
    },
    "no_enabled_accounts": {
        "zh": "当前没有已启用的账号可执行。请先通过 `oci-creator config account enable <name>` 启用账号。",
        "en": "No enabled accounts to run. Enable an account via `oci-creator config account enable <name>`.",
    },
    "dry_run_passed": {
        "zh": "[PASS] 账号 `{name}` 预检通过（可用区：{ads}，子网：{subnet_id}）。",
        "en": "[PASS] Account `{name}` dry-run passed (ADs: {ads}, Subnet: {subnet_id}).",
    },
    "dry_run_failed": {
        "zh": "[FAIL] 账号 `{name}` 预检失败：{error}",
        "en": "[FAIL] Account `{name}` dry-run failed: {error}",
    },
    "notify_success_subject": {
        "zh": "🎉 Oracle 免费实例创建成功：{account}",
        "en": "🎉 Oracle Free Tier Instance Created: {account}",
    },
    "notify_success_body": {
        "zh": (
            "账号：{account}\n区域：{region}\n可用区：{ad}\n规格：{shape}\n"
            "实例 OCID：{instance_id}\n公网 IP：{public_ip}\n"
            "该账号的抢占任务已自动彻底停止。"
        ),
        "en": (
            "Account: {account}\nRegion: {region}\nAD: {ad}\nShape: {shape}\n"
            "Instance OCID: {instance_id}\nPublic IP: {public_ip}\n"
            "This account's provisioning task has been permanently stopped."
        ),
    },
    "notify_error_subject": {
        "zh": "⚠️ Oracle 抢占任务已停止：{account}",
        "en": "⚠️ Oracle Provisioning Stopped: {account}",
    },
    "notify_error_body": {
        "zh": "账号：{account}\n原因：{error}",
        "en": "Account: {account}\nReason: {error}",
    },
    "status_table_title": {
        "zh": "抢占运行状态",
        "en": "Provisioning Status",
    },
    "status_col_account": {
        "zh": "账号",
        "en": "Account",
    },
    "status_col_status": {
        "zh": "状态",
        "en": "Status",
    },
    "status_col_attempts": {
        "zh": "尝试次数",
        "en": "Attempts",
    },
    "status_col_instance": {
        "zh": "已创建实例 / 公网 IP",
        "en": "Instance / Public IP",
    },
    "status_col_last_error": {
        "zh": "最近错误",
        "en": "Last Error",
    },
    "account_list_title": {
        "zh": "OCI 账号列表",
        "en": "OCI Accounts",
    },
    "account_list_col_name": {
        "zh": "账号名",
        "en": "Name",
    },
    "account_list_col_enabled": {
        "zh": "已启用",
        "en": "Enabled",
    },
    "account_list_col_auth": {
        "zh": "Profile / 区域",
        "en": "Profile / Region",
    },
    "account_list_col_targets": {
        "zh": "候选规格",
        "en": "Targets",
    },
    "usage_fetch_failed": {
        "zh": "账号 `{name}` 暂无法查询当前已有用量（{error}），请人工核对控制台避免超额。",
        "en": "Could not inspect existing usage for `{name}` ({error}). Please verify in OCI Console.",
    },
    "log_success": {
        "zh": "[{account}] 创建成功！实例 {instance_id} ({shape}) 位于 {ad}，公网 IP={public_ip}",
        "en": "[{account}] SUCCESS! Created {instance_id} ({shape}) in {ad}, IP={public_ip}",
    },
    "log_capacity": {
        "zh": "[{account}][{target}][{ad}] 今日第 {day_attempt} 次 / 总第 {total_attempt} 次尝试无库存（Out of host capacity），{delay:.1f} 秒后轮转重试。",
        "en": "[{account}][{target}][{ad}] Today #{day_attempt} / Total #{total_attempt} Out of host capacity. Next try in {delay:.1f}s.",
    },
    "log_rate_limit": {
        "zh": "[{account}][{target}][{ad}] 今日第 {day_attempt} 次 / 总第 {total_attempt} 次尝试触发 429 限流（连续 {streak} 次），退避 {delay:.1f} 秒。",
        "en": "[{account}][{target}][{ad}] Today #{day_attempt} / Total #{total_attempt} 429 TooManyRequests (streak={streak}). Backing off {delay:.1f}s.",
    },
    "log_fatal": {
        "zh": "[{account}] 遇到致命错误 ({category})：{error}，已停止该账号。",
        "en": "[{account}] Fatal {category} error: {error}. Stopping account.",
    },
    "log_transient": {
        "zh": "[{account}][{target}][{ad}] 今日第 {day_attempt} 次 / 总第 {total_attempt} 次尝试异常 ({category})：{error}，{delay:.1f} 秒后重试。",
        "en": "[{account}][{target}][{ad}] Today #{day_attempt} / Total #{total_attempt} {category}: {error}. Retrying in {delay:.1f}s.",
    },
}


def t(msg_key: str, lang: str = "zh", **kwargs: object) -> str:
    """Translate a message key into the requested language."""
    entry = MESSAGES.get(msg_key)
    if not entry:
        return msg_key
    template = entry.get(lang) or entry.get("en") or msg_key
    if kwargs:
        return template.format(**kwargs)
    return template
