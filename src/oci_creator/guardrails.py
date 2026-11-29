"""Anti-billing Always Free quota guardrails."""

from __future__ import annotations

from oci_creator.config import GuardrailConfig, TargetConfig
from oci_creator.i18n import ALWAYS_FREE_DOC_URL
from oci_creator.oci_client import ExistingUsage

ALWAYS_FREE_SHAPES = {"VM.Standard.A1.Flex", "VM.Standard.E2.1.Micro"}


def validate_target_guardrails(
    target: TargetConfig,
    usage: ExistingUsage,
    guardrails: GuardrailConfig,
    lang: str = "zh",
) -> list[str]:
    """Validate a target spec against existing usage and Always Free thresholds.

    Returns a list of localized violation messages. Empty list means safe to proceed.
    """
    if guardrails.allow_paid:
        return []

    errors: list[str] = []
    if target.shape not in ALWAYS_FREE_SHAPES:
        if lang == "zh":
            errors.append(
                f"规格 `{target.shape}` 不在 Always Free 免费规格列表 {sorted(ALWAYS_FREE_SHAPES)} 中。"
                f"请核对：{ALWAYS_FREE_DOC_URL}"
            )
        else:
            errors.append(
                f"Shape `{target.shape}` is not in Always Free shapes {sorted(ALWAYS_FREE_SHAPES)}. "
                f"Check: {ALWAYS_FREE_DOC_URL}"
            )
        return errors

    if target.shape == "VM.Standard.A1.Flex":
        req_ocpus = float(target.ocpus or 0)
        req_mem = float(target.memory_in_gbs or 0)
        if usage.arm_ocpus + req_ocpus > guardrails.max_arm_ocpus:
            if lang == "zh":
                errors.append(
                    f"ARM OCPU 超出上限：已有 {usage.arm_ocpus} + 请求 {req_ocpus} > 上限 {guardrails.max_arm_ocpus}"
                )
            else:
                errors.append(
                    f"ARM OCPUs exceed limit: existing {usage.arm_ocpus} + requested {req_ocpus} > max {guardrails.max_arm_ocpus}"
                )
        if usage.arm_memory_gb + req_mem > guardrails.max_arm_memory_gb:
            if lang == "zh":
                errors.append(
                    f"ARM 内存超出上限：已有 {usage.arm_memory_gb}GB + 请求 {req_mem}GB > 上限 {guardrails.max_arm_memory_gb}GB"
                )
            else:
                errors.append(
                    f"ARM memory exceeds limit: existing {usage.arm_memory_gb}GB + requested {req_mem}GB > max {guardrails.max_arm_memory_gb}GB"
                )

    if target.shape == "VM.Standard.E2.1.Micro":
        if usage.amd_micro_count + 1 > guardrails.max_amd_micro_count:
            if lang == "zh":
                errors.append(
                    f"AMD Micro 实例数超出上限：已有 {usage.amd_micro_count} + 1 > 上限 {guardrails.max_amd_micro_count}"
                )
            else:
                errors.append(
                    f"AMD Micro count exceeds limit: existing {usage.amd_micro_count} + 1 > max {guardrails.max_amd_micro_count}"
                )

    if usage.boot_volume_gb + target.boot_volume_size_in_gbs > guardrails.max_boot_volume_gb:
        if lang == "zh":
            errors.append(
                f"引导卷总容量超出上限：已有 {usage.boot_volume_gb}GB + 请求 {target.boot_volume_size_in_gbs}GB > 上限 {guardrails.max_boot_volume_gb}GB"
            )
        else:
            errors.append(
                f"Total boot volume exceeds limit: existing {usage.boot_volume_gb}GB + requested {target.boot_volume_size_in_gbs}GB > max {guardrails.max_boot_volume_gb}GB"
            )

    return errors
