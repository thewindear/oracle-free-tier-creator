"""Tests for Always Free guardrails and pre-launch pricing estimation."""

from __future__ import annotations

from oci_creator.config import GuardrailConfig, TargetConfig
from oci_creator.guardrails import validate_target_guardrails
from oci_creator.oci_client import ExistingUsage
from oci_creator.pricing import estimate_target_cost


def test_guardrails_block_paid_shape_when_allow_paid_false() -> None:
    target = TargetConfig(
        name="paid-e4",
        shape="VM.Standard.E4.Flex",
        ocpus=1.0,
        memory_in_gbs=8.0,
        boot_volume_size_in_gbs=50,
    )
    errors = validate_target_guardrails(target, ExistingUsage(), GuardrailConfig(), lang="zh")
    assert len(errors) == 1
    assert "Always Free" in errors[0]


def test_guardrails_block_existing_plus_requested_over_limit() -> None:
    target = TargetConfig(
        name="arm-2c",
        shape="VM.Standard.A1.Flex",
        ocpus=2.0,
        memory_in_gbs=12.0,
        boot_volume_size_in_gbs=100,
    )
    usage = ExistingUsage(instance_count=1, arm_ocpus=1.0, arm_memory_gb=6.0, boot_volume_gb=120)
    errors = validate_target_guardrails(target, usage, GuardrailConfig(), lang="en")
    assert len(errors) == 3  # OCPU, memory, boot volume


def test_guardrails_allow_paid_override() -> None:
    target = TargetConfig(
        name="paid-e4",
        shape="VM.Standard.E4.Flex",
        ocpus=4.0,
        memory_in_gbs=32.0,
        boot_volume_size_in_gbs=250,
    )
    errors = validate_target_guardrails(
        target, ExistingUsage(), GuardrailConfig(allow_paid=True), lang="zh"
    )
    assert errors == []


def test_estimate_target_cost_from_catalog() -> None:
    catalog = [
        {
            "displayName": "Compute - Ampere A1 - OCPU",
            "prices": [{"model": "PAY_AS_YOU_GO", "value": 0.01}],
        },
        {
            "displayName": "Compute - Ampere A1 - Memory",
            "prices": [{"model": "PAY_AS_YOU_GO", "value": 0.0015}],
        },
        {
            "displayName": "Block Volume - Storage",
            "prices": [{"model": "PAY_AS_YOU_GO", "value": 0.0255}],
        },
    ]
    target = TargetConfig(
        name="arm-2c",
        shape="VM.Standard.A1.Flex",
        ocpus=2.0,
        memory_in_gbs=12.0,
        boot_volume_size_in_gbs=100,
    )
    est = estimate_target_cost(target, catalog)
    assert est.hourly_usd > 0
    assert est.monthly_usd > 0
