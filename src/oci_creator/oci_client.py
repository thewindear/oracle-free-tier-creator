"""OCI Python SDK wrapper for resource discovery, usage inspection, and instance launch."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import oci

from oci_creator.config import AccountConfig, TargetConfig


class ErrorCategory(str, Enum):
    """Normalized OCI error categories for scheduling decisions."""

    CAPACITY = "CAPACITY"
    RATE_LIMIT = "RATE_LIMIT"
    QUOTA = "QUOTA"
    AUTH = "AUTH"
    TRANSIENT = "TRANSIENT"
    UNKNOWN = "UNKNOWN"


@dataclass
class ExistingUsage:
    """Current Always Free resource consumption in the compartment."""

    instance_count: int = 0
    arm_ocpus: float = 0.0
    arm_memory_gb: float = 0.0
    amd_micro_count: int = 0
    boot_volume_gb: int = 0


@dataclass
class LaunchResult:
    """Result returned when an OCI instance is successfully created."""

    instance_id: str
    display_name: str
    shape: str
    availability_domain: str
    public_ip: str = "pending"


def classify_oci_error(exc: Exception) -> ErrorCategory:
    """Classify an OCI exception into a retry/stop category."""
    if isinstance(exc, oci.exceptions.ServiceError):
        status = getattr(exc, "status", 0)
        code = str(getattr(exc, "code", "") or "")
        message = str(getattr(exc, "message", "") or str(exc))
        combined = f"{code} {message}".lower()

        if status == 429 or "toomanyrequests" in combined:
            return ErrorCategory.RATE_LIMIT
        if status in (401, 403) or "notauthenticated" in combined or "notauthorized" in combined:
            return ErrorCategory.AUTH
        if "limitexceeded" in combined or "quotaexceeded" in combined or "limit" in code.lower():
            return ErrorCategory.QUOTA
        if (
            "out of host capacity" in combined
            or "out of capacity" in combined
            or (status == 500 and "internalerror" in combined)
        ):
            return ErrorCategory.CAPACITY
        if status in (502, 503, 504):
            return ErrorCategory.TRANSIENT
        return ErrorCategory.UNKNOWN

    if isinstance(exc, (oci.exceptions.RequestException, TimeoutError, ConnectionError)):
        return ErrorCategory.TRANSIENT
    return ErrorCategory.UNKNOWN


def build_oci_sdk_config(account: AccountConfig) -> dict[str, Any]:
    """Build an OCI SDK config dict from profile or inline account fields."""
    if account.tenancy and account.user and account.fingerprint and account.key_file and account.region:
        cfg = {
            "tenancy": account.tenancy,
            "user": account.user,
            "fingerprint": account.fingerprint,
            "key_file": str(Path(account.key_file).expanduser()),
            "region": account.region,
        }
        oci.config.validate_config(cfg)
        return cfg

    cfg_path = str(Path(account.oci_config_file or "~/.oci/config").expanduser())
    profile = account.oci_profile or "DEFAULT"
    return oci.config.from_file(file_location=cfg_path, profile_name=profile)


class OciClientWrapper:
    """High-level OCI client supporting auto-discovery and safe instance launch."""

    def __init__(
        self,
        account: AccountConfig,
        oci_cfg: dict[str, Any] | None = None,
        compute_client: Any = None,
        network_client: Any = None,
        identity_client: Any = None,
        blockstorage_client: Any = None,
    ) -> None:
        self.account = account
        self.oci_cfg = oci_cfg or build_oci_sdk_config(account)
        self.compute = compute_client or oci.core.ComputeClient(self.oci_cfg)
        self.network = network_client or oci.core.VirtualNetworkClient(self.oci_cfg)
        self.identity = identity_client or oci.identity.IdentityClient(self.oci_cfg)
        self.blockstorage = blockstorage_client or oci.core.BlockstorageClient(self.oci_cfg)

    @property
    def region(self) -> str:
        return str(self.oci_cfg.get("region") or self.account.region or "unknown")

    def get_compartment_id(self) -> str:
        if self.account.compartment_id and self.account.compartment_id != "auto":
            return self.account.compartment_id
        return str(self.oci_cfg["tenancy"])

    def list_availability_domains(self) -> list[str]:
        if self.account.availability_domain and self.account.availability_domain != "auto":
            return [self.account.availability_domain]
        resp = self.identity.list_availability_domains(compartment_id=self.oci_cfg["tenancy"])
        return [ad.name for ad in resp.data]

    def resolve_image_id(self, target: TargetConfig) -> str:
        if target.image_id and target.image_id != "auto":
            return target.image_id

        compartment_id = self.get_compartment_id()
        resp = self.compute.list_images(
            compartment_id=compartment_id,
            operating_system=target.os_name,
            operating_system_version=target.os_version,
            shape=target.shape,
            sort_by="TIMECREATED",
            sort_order="DESC",
        )
        images = [
            img for img in resp.data if getattr(img, "lifecycle_state", "AVAILABLE") == "AVAILABLE"
        ]
        if not images:
            raise RuntimeError(
                f"No compatible image found for OS='{target.os_name} {target.os_version}' "
                f"and shape='{target.shape}' in region '{self.region}'."
            )
        return str(images[0].id)

    def resolve_or_create_subnet(self) -> str:
        """Return explicit subnet_id, reuse an existing public subnet, or provision a minimal VCN."""
        if self.account.subnet_id and self.account.subnet_id != "auto":
            return self.account.subnet_id

        compartment_id = self.get_compartment_id()
        vcns = self.network.list_vcns(compartment_id=compartment_id).data
        for vcn in vcns:
            igws = self.network.list_internet_gateways(
                compartment_id=compartment_id, vcn_id=vcn.id
            ).data
            if not any(getattr(igw, "is_enabled", False) for igw in igws):
                continue
            subnets = self.network.list_subnets(
                compartment_id=compartment_id, vcn_id=vcn.id
            ).data
            for subnet in subnets:
                if not getattr(subnet, "prohibit_public_ip_on_vnic", False):
                    return str(subnet.id)

        # Auto-create minimal VCN + IGW + Route Table + Security List (SSH port 22 only) + Public Subnet
        vcn = self.network.create_vcn(
            oci.core.models.CreateVcnDetails(
                cidr_block="10.0.0.0/16",
                compartment_id=compartment_id,
                display_name=f"free-tier-vcn-{self.account.name}",
                dns_label="freetiervcn",
            )
        ).data

        igw = self.network.create_internet_gateway(
            oci.core.models.CreateInternetGatewayDetails(
                compartment_id=compartment_id,
                vcn_id=vcn.id,
                is_enabled=True,
                display_name=f"free-tier-igw-{self.account.name}",
            )
        ).data

        self.network.update_route_table(
            rt_id=vcn.default_route_table_id,
            update_route_table_details=oci.core.models.UpdateRouteTableDetails(
                route_rules=[
                    oci.core.models.RouteRule(
                        destination="0.0.0.0/0",
                        destination_type="CIDR_BLOCK",
                        network_entity_id=igw.id,
                    )
                ]
            ),
        )

        # Security List: ingress TCP port 22 (SSH) only
        self.network.update_security_list(
            security_list_id=vcn.default_security_list_id,
            update_security_list_details=oci.core.models.UpdateSecurityListDetails(
                ingress_security_rules=[
                    oci.core.models.IngressSecurityRule(
                        protocol="6",
                        source="0.0.0.0/0",
                        tcp_options=oci.core.models.TcpOptions(
                            destination_port_range=oci.core.models.PortRange(min=22, max=22)
                        ),
                    )
                ],
                egress_security_rules=[
                    oci.core.models.EgressSecurityRule(
                        protocol="all",
                        destination="0.0.0.0/0",
                    )
                ],
            ),
        )

        subnet = self.network.create_subnet(
            oci.core.models.CreateSubnetDetails(
                cidr_block="10.0.0.0/24",
                compartment_id=compartment_id,
                vcn_id=vcn.id,
                display_name=f"free-tier-subnet-{self.account.name}",
                prohibit_public_ip_on_vnic=False,
                route_table_id=vcn.default_route_table_id,
                security_list_ids=[vcn.default_security_list_id],
            )
        ).data
        return str(subnet.id)

    def get_existing_usage(self, ads: list[str]) -> ExistingUsage:
        """Inspect active instances and boot volumes in the compartment."""
        compartment_id = self.get_compartment_id()
        usage = ExistingUsage()

        instances = self.compute.list_instances(compartment_id=compartment_id).data
        for inst in instances:
            state = str(getattr(inst, "lifecycle_state", "")).upper()
            if state in {"TERMINATED", "TERMINATING"}:
                continue
            usage.instance_count += 1
            shape = str(getattr(inst, "shape", ""))
            if shape == "VM.Standard.A1.Flex":
                sc = getattr(inst, "shape_config", None)
                usage.arm_ocpus += float(getattr(sc, "ocpus", 0) or 0)
                usage.arm_memory_gb += float(getattr(sc, "memory_in_gbs", 0) or 0)
            elif shape == "VM.Standard.E2.1.Micro":
                usage.amd_micro_count += 1

        seen_volumes: set[str] = set()
        for ad in ads:
            volumes = self.blockstorage.list_boot_volumes(
                availability_domain=ad, compartment_id=compartment_id
            ).data
            for vol in volumes:
                if vol.id in seen_volumes:
                    continue
                seen_volumes.add(vol.id)
                state = str(getattr(vol, "lifecycle_state", "")).upper()
                if state in {"TERMINATED", "TERMINATING"}:
                    continue
                usage.boot_volume_gb += int(getattr(vol, "size_in_gbs", 0) or 0)

        return usage

    def read_ssh_public_key(self) -> str:
        """Read SSH public key from configured path."""
        key_path = Path(self.account.ssh_public_key_path).expanduser()
        if not key_path.exists():
            raise FileNotFoundError(f"SSH public key not found: {key_path}")
        return key_path.read_text(encoding="utf-8").strip()

    def launch_instance(
        self,
        target: TargetConfig,
        availability_domain: str,
        subnet_id: str,
        image_id: str,
        ssh_public_key: str,
    ) -> LaunchResult:
        """Call OCI Compute launch_instance with public IPv4 and no cloud-init."""
        compartment_id = self.get_compartment_id()
        display_name = f"{self.account.name}-{target.name}"

        shape_config = None
        if "Flex" in target.shape and target.ocpus and target.memory_in_gbs:
            shape_config = oci.core.models.LaunchInstanceShapeConfigDetails(
                ocpus=target.ocpus,
                memory_in_gbs=target.memory_in_gbs,
            )

        details = oci.core.models.LaunchInstanceDetails(
            availability_domain=availability_domain,
            compartment_id=compartment_id,
            display_name=display_name,
            shape=target.shape,
            shape_config=shape_config,
            create_vnic_details=oci.core.models.CreateVnicDetails(
                subnet_id=subnet_id,
                assign_public_ip=True,
            ),
            source_details=oci.core.models.InstanceSourceViaImageDetails(
                source_type="image",
                image_id=image_id,
                boot_volume_size_in_gbs=target.boot_volume_size_in_gbs,
            ),
            metadata={"ssh_authorized_keys": ssh_public_key},
        )

        inst = self.compute.launch_instance(details).data
        public_ip = self._try_fetch_public_ip(compartment_id, inst.id)
        return LaunchResult(
            instance_id=str(inst.id),
            display_name=str(getattr(inst, "display_name", display_name)),
            shape=target.shape,
            availability_domain=availability_domain,
            public_ip=public_ip,
        )

    def _try_fetch_public_ip(self, compartment_id: str, instance_id: str) -> str:
        try:
            attachments = self.compute.list_vnic_attachments(
                compartment_id=compartment_id, instance_id=instance_id
            ).data
            for att in attachments:
                if getattr(att, "vnic_id", None):
                    vnic = self.network.get_vnic(att.vnic_id).data
                    if getattr(vnic, "public_ip", None):
                        return str(vnic.public_ip)
        except Exception:
            pass
        return "pending (check OCI Console)"
