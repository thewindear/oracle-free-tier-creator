"""Tests for OCI SDK wrapper, error classification, and auto-network creation."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import oci

from oci_creator.config import AccountConfig, TargetConfig
from oci_creator.oci_client import ErrorCategory, OciClientWrapper, classify_oci_error


def _make_account() -> AccountConfig:
    return AccountConfig(
        name="test-acc",
        tenancy="ocid1.tenancy.oc1..test",
        user="ocid1.user.oc1..test",
        fingerprint="aa:bb:cc",
        key_file="~/.oci/oci_api_key.pem",
        region="ap-tokyo-1",
        targets=[TargetConfig(name="arm-2c", shape="VM.Standard.A1.Flex")],
    )


def test_classify_oci_errors() -> None:
    cap_err = oci.exceptions.ServiceError(500, "InternalError", {}, "Out of host capacity.")
    rl_err = oci.exceptions.ServiceError(429, "TooManyRequests", {}, "Too many requests")
    auth_err = oci.exceptions.ServiceError(401, "NotAuthenticated", {}, "Invalid signature")
    quota_err = oci.exceptions.ServiceError(400, "LimitExceeded", {}, "Service limit reached")

    assert classify_oci_error(cap_err) == ErrorCategory.CAPACITY
    assert classify_oci_error(rl_err) == ErrorCategory.RATE_LIMIT
    assert classify_oci_error(auth_err) == ErrorCategory.AUTH
    assert classify_oci_error(quota_err) == ErrorCategory.QUOTA


def test_resolve_or_create_subnet_creates_minimal_vcn_with_port_22_only() -> None:
    network = MagicMock()
    network.list_vcns.return_value = SimpleNamespace(data=[])
    network.create_vcn.return_value = SimpleNamespace(
        data=SimpleNamespace(
            id="ocid1.vcn.1",
            default_route_table_id="ocid1.rt.1",
            default_security_list_id="ocid1.sl.1",
        )
    )
    network.create_internet_gateway.return_value = SimpleNamespace(
        data=SimpleNamespace(id="ocid1.igw.1")
    )
    network.create_subnet.return_value = SimpleNamespace(
        data=SimpleNamespace(id="ocid1.subnet.created")
    )

    wrapper = OciClientWrapper(
        account=_make_account(),
        oci_cfg={"tenancy": "ocid1.tenancy.oc1..test", "region": "ap-tokyo-1"},
        compute_client=MagicMock(),
        network_client=network,
        identity_client=MagicMock(),
        blockstorage_client=MagicMock(),
    )

    subnet_id = wrapper.resolve_or_create_subnet()
    assert subnet_id == "ocid1.subnet.created"
    sl_call = network.update_security_list.call_args
    ingress_rules = sl_call.kwargs["update_security_list_details"].ingress_security_rules
    assert len(ingress_rules) == 1
    assert ingress_rules[0].tcp_options.destination_port_range.min == 22
    assert ingress_rules[0].tcp_options.destination_port_range.max == 22


def test_resolve_or_create_subnet_reuses_existing_public_subnet() -> None:
    network = MagicMock()
    network.list_vcns.return_value = SimpleNamespace(data=[SimpleNamespace(id="ocid1.vcn.existing")])
    network.list_internet_gateways.return_value = SimpleNamespace(
        data=[SimpleNamespace(id="ocid1.igw.1", is_enabled=True)]
    )
    network.list_subnets.return_value = SimpleNamespace(
        data=[SimpleNamespace(id="ocid1.subnet.reused", prohibit_public_ip_on_vnic=False)]
    )

    wrapper = OciClientWrapper(
        account=_make_account(),
        oci_cfg={"tenancy": "ocid1.tenancy.oc1..test", "region": "ap-tokyo-1"},
        compute_client=MagicMock(),
        network_client=network,
        identity_client=MagicMock(),
        blockstorage_client=MagicMock(),
    )

    assert wrapper.resolve_or_create_subnet() == "ocid1.subnet.reused"
    network.create_vcn.assert_not_called()
