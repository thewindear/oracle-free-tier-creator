"""Pre-launch cost estimation using Oracle's public Cost Estimator Price List API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

from oci_creator.config import TargetConfig

OCI_PRICE_LIST_URL = "https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/"
HOURS_PER_MONTH = 730.0


@dataclass
class CostEstimate:
    """Estimated PAYG reference cost for a target specification."""

    target_name: str
    shape: str
    ocpus: float
    memory_in_gbs: float
    boot_volume_gb: int
    hourly_usd: float
    monthly_usd: float


def fetch_oci_price_catalog(
    currency_code: str = "USD",
    timeout: float = 8.0,
) -> list[dict[str, Any]]:
    """Fetch public list prices from Oracle's keyless Cost Estimator REST API."""
    resp = requests.get(
        OCI_PRICE_LIST_URL,
        params={"currencyCode": currency_code},
        headers={"Accept": "application/json"},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    return list(payload.get("items", []))


def _extract_payg_price(item: dict[str, Any]) -> float | None:
    for price in item.get("prices", []):
        if price.get("model") == "PAY_AS_YOU_GO":
            try:
                return float(price.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def _find_unit_rates(catalog: list[dict[str, Any]]) -> dict[str, float]:
    """Extract hourly compute & monthly storage unit rates from Oracle catalog items."""
    rates = {
        "a1_ocpu_hr": 0.01,
        "a1_mem_hr": 0.0015,
        "e2_micro_hr": 0.0,
        "generic_ocpu_hr": 0.03,
        "generic_mem_hr": 0.0015,
        "boot_gb_mo": 0.0255,
    }
    for item in catalog:
        name = str(item.get("displayName") or item.get("shortDisplayName") or "").lower()
        price = _extract_payg_price(item)
        if price is None:
            continue
        if "a1" in name and "ocpu" in name:
            rates["a1_ocpu_hr"] = price
        elif "a1" in name and "memory" in name:
            rates["a1_mem_hr"] = price
        elif "e2.1.micro" in name or "micro" in name and "compute" in name:
            rates["e2_micro_hr"] = price
        elif "block volume" in name and "storage" in name and "vpu" not in name:
            rates["boot_gb_mo"] = price
    return rates


def estimate_target_cost(target: TargetConfig, catalog: list[dict[str, Any]]) -> CostEstimate:
    """Compute reference PAYG hourly and monthly cost for a target spec."""
    rates = _find_unit_rates(catalog)
    ocpus = float(target.ocpus or 1.0)
    memory = float(target.memory_in_gbs or 1.0)

    if target.shape == "VM.Standard.A1.Flex":
        compute_hr = ocpus * rates["a1_ocpu_hr"] + memory * rates["a1_mem_hr"]
    elif target.shape == "VM.Standard.E2.1.Micro":
        compute_hr = rates["e2_micro_hr"]
    else:
        compute_hr = ocpus * rates["generic_ocpu_hr"] + memory * rates["generic_mem_hr"]

    storage_mo = target.boot_volume_size_in_gbs * rates["boot_gb_mo"]
    storage_hr = storage_mo / HOURS_PER_MONTH
    hourly_usd = compute_hr + storage_hr
    monthly_usd = hourly_usd * HOURS_PER_MONTH

    return CostEstimate(
        target_name=target.name,
        shape=target.shape,
        ocpus=ocpus,
        memory_in_gbs=memory,
        boot_volume_gb=target.boot_volume_size_in_gbs,
        hourly_usd=hourly_usd,
        monthly_usd=monthly_usd,
    )
