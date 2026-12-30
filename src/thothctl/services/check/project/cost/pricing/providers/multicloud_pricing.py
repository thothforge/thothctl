"""Static-catalog pricing providers for Azure and GCP (R5.4).

These providers do not call a pricing API. They use a small catalog of approximate
US list prices (USD per month, 730 hours) and always report ``confidence_level="low"``.
Use them to size a change in a pull request, not to forecast a bill. Regional
differences, reserved/committed-use discounts and egress are not modeled.
"""

import logging
from typing import Any, Callable, Dict, List, Optional, Tuple

from ...models.cost_models import ResourceCost
from ..base_pricing import BasePricingProvider

logger = logging.getLogger(__name__)

HOURS_PER_MONTH = 730.0
CATALOG_NOTE = "Static US list-price estimate; verify against the provider calculator"

# ── Azure catalog ───────────────────────────────────────────────────────────
AZURE_VM_MONTHLY = {
    "standard_b1s": 7.6,
    "standard_b2s": 30.4,
    "standard_b2ms": 60.7,
    "standard_d2s_v3": 70.1,
    "standard_d4s_v3": 140.2,
    "standard_d8s_v3": 280.3,
    "standard_d2as_v5": 62.8,
    "standard_d4as_v5": 125.6,
    "standard_e2s_v3": 91.98,
    "standard_e4s_v3": 183.96,
    "standard_f2s_v2": 61.9,
    "standard_ds2_v2": 85.4,
}
AZURE_DISK_PER_GB = {
    "standard_lrs": 0.045,
    "standardssd_lrs": 0.075,
    "premium_lrs": 0.15,
    "premiumv2_lrs": 0.12,
}
AZURE_DB_MONTHLY = {
    "b_standard_b1ms": 12.9,
    "b_standard_b2s": 52.1,
    "gp_standard_d2s_v3": 124.1,
    "gp_standard_d4s_v3": 248.2,
    "gp_standard_d2ds_v4": 128.5,
    "basic": 4.9,
    "s0": 14.7,
    "s1": 29.5,
    "s2": 73.6,
    "p1": 465.0,
}

# ── GCP catalog ─────────────────────────────────────────────────────────────
GCP_MACHINE_MONTHLY = {
    "e2-micro": 6.1,
    "e2-small": 12.2,
    "e2-medium": 24.5,
    "e2-standard-2": 48.9,
    "e2-standard-4": 97.7,
    "e2-standard-8": 195.4,
    "n1-standard-1": 34.7,
    "n1-standard-2": 69.3,
    "n2-standard-2": 70.9,
    "n2-standard-4": 141.8,
    "n2-standard-8": 283.7,
    "c2-standard-4": 152.7,
}
GCP_DISK_PER_GB = {
    "pd-standard": 0.04,
    "pd-balanced": 0.10,
    "pd-ssd": 0.17,
    "hyperdisk-balanced": 0.08,
}
GCP_SQL_TIER_MONTHLY = {
    "db-f1-micro": 7.7,
    "db-g1-small": 25.5,
    "db-custom-1-3840": 51.0,
    "db-custom-2-7680": 102.0,
    "db-custom-4-15360": 204.0,
    "db-n1-standard-1": 51.0,
    "db-n1-standard-2": 102.0,
}
GCP_GKE_MANAGEMENT_MONTHLY = 73.0  # $0.10/hour; one zonal cluster per account is free
GCS_STANDARD_PER_GB = 0.020
AZURE_BLOB_PER_GB = 0.0184
DEFAULT_ASSUMED_STORAGE_GB = 100  # used when the plan does not size a bucket/account

# (monthly cost, note) or None when the SKU is not in the catalog
Estimate = Optional[Tuple[float, str]]


def _first_block(config: Dict[str, Any], key: str) -> Dict[str, Any]:
    """Return the first block of a nested block that the plan renders as a list."""
    value = config.get(key)
    if isinstance(value, list):
        return value[0] if value and isinstance(value[0], dict) else {}
    return value if isinstance(value, dict) else {}


def _num(value: Any, default: float) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


class _CatalogProvider(BasePricingProvider):
    """Shared logic: map resource type -> estimator over a static catalog."""

    cloud = ""
    service_prefix = ""

    def __init__(self, pricing_client: Any = None):
        self.pricing_client = pricing_client
        self._handlers: Dict[str, Tuple[str, Callable[[Dict[str, Any]], Estimate]]] = {}

    def get_service_code(self) -> str:
        return self.cloud

    def get_supported_resources(self) -> List[str]:
        return list(self._handlers)

    def calculate_cost(
        self, resource_change: Dict[str, Any], region: str
    ) -> Optional[ResourceCost]:
        return self.get_offline_estimate(resource_change, region)

    def get_offline_estimate(
        self, resource_change: Dict[str, Any], region: str
    ) -> Optional[ResourceCost]:
        resource_type = resource_change["type"]
        handler = self._handlers.get(resource_type)
        if handler is None:
            return None
        service, estimator = handler
        config = resource_change["change"].get("after") or {}
        estimate = estimator(config)
        if estimate is None:
            logger.debug("No catalog price for %s", resource_change.get("address"))
            return None
        monthly, note = estimate
        return ResourceCost(
            resource_address=resource_change["address"],
            resource_type=resource_type,
            service_name=f"{self.service_prefix} {service}",
            region=config.get("location") or config.get("region") or region,
            action=self._safe_action(resource_change["change"].get("actions", [])),
            hourly_cost=monthly / HOURS_PER_MONTH,
            monthly_cost=monthly,
            annual_cost=monthly * 12,
            pricing_details={"note": note, "source": "static-catalog"},
            confidence_level="low",
        )


class AzurePricingProvider(_CatalogProvider):
    """Azure VM, disk, storage, AKS and database estimates."""

    cloud = "Azure"
    service_prefix = "Azure"

    def __init__(self, pricing_client: Any = None):
        super().__init__(pricing_client)
        self._handlers = {
            "azurerm_linux_virtual_machine": ("VM", self._vm),
            "azurerm_windows_virtual_machine": ("VM", self._vm),
            "azurerm_managed_disk": ("Disk", self._disk),
            "azurerm_storage_account": ("Storage", self._storage),
            "azurerm_kubernetes_cluster": ("AKS", self._aks),
            "azurerm_postgresql_flexible_server": ("Database", self._db),
            "azurerm_mysql_flexible_server": ("Database", self._db),
            "azurerm_mssql_database": ("Database", self._db),
        }

    @staticmethod
    def _vm(config: Dict[str, Any]) -> Estimate:
        size = str(config.get("size", "")).lower()
        price = AZURE_VM_MONTHLY.get(size)
        if price is None:
            return None
        return price, f"{config.get('size')} Linux pay-as-you-go. {CATALOG_NOTE}"

    @staticmethod
    def _disk(config: Dict[str, Any]) -> Estimate:
        tier = str(config.get("storage_account_type", "")).lower()
        per_gb = AZURE_DISK_PER_GB.get(tier)
        if per_gb is None:
            return None
        size = _num(config.get("disk_size_gb"), 128)
        return per_gb * size, f"{size:g} GB {config.get('storage_account_type')}. {CATALOG_NOTE}"

    @staticmethod
    def _storage(config: Dict[str, Any]) -> Estimate:
        gb = DEFAULT_ASSUMED_STORAGE_GB
        return (
            AZURE_BLOB_PER_GB * gb,
            f"Assumes {gb} GB hot LRS blob data; the plan does not size it. {CATALOG_NOTE}",
        )

    @staticmethod
    def _aks(config: Dict[str, Any]) -> Estimate:
        pool = _first_block(config, "default_node_pool")
        size = str(pool.get("vm_size", "")).lower()
        price = AZURE_VM_MONTHLY.get(size)
        if price is None:
            return None
        nodes = _num(pool.get("node_count"), _num(pool.get("min_count"), 1))
        tier = str(config.get("sku_tier", "Free")).lower()
        control_plane = 73.0 if tier in ("standard", "premium") else 0.0
        return (
            price * nodes + control_plane,
            f"{nodes:g} x {pool.get('vm_size')} + control plane ({tier}). {CATALOG_NOTE}",
        )

    @staticmethod
    def _db(config: Dict[str, Any]) -> Estimate:
        sku = str(config.get("sku_name", "")).lower()
        price = AZURE_DB_MONTHLY.get(sku)
        if price is None:
            return None
        return price, f"{config.get('sku_name')} compute only, no storage. {CATALOG_NOTE}"


class GCPPricingProvider(_CatalogProvider):
    """GCP Compute, Persistent Disk, GKE, Cloud SQL and Cloud Storage estimates."""

    cloud = "GCP"
    service_prefix = "GCP"

    def __init__(self, pricing_client: Any = None):
        super().__init__(pricing_client)
        self._handlers = {
            "google_compute_instance": ("Compute Engine", self._instance),
            "google_compute_disk": ("Persistent Disk", self._disk),
            "google_container_cluster": ("GKE", self._gke),
            "google_container_node_pool": ("GKE", self._node_pool),
            "google_sql_database_instance": ("Cloud SQL", self._sql),
            "google_storage_bucket": ("Cloud Storage", self._bucket),
        }

    @staticmethod
    def _instance(config: Dict[str, Any]) -> Estimate:
        machine = str(config.get("machine_type", "")).lower()
        price = GCP_MACHINE_MONTHLY.get(machine)
        if price is None:
            return None
        return price, f"{machine} on-demand, no sustained-use discount. {CATALOG_NOTE}"

    @staticmethod
    def _disk(config: Dict[str, Any]) -> Estimate:
        kind = str(config.get("type", "pd-standard")).lower()
        per_gb = GCP_DISK_PER_GB.get(kind)
        if per_gb is None:
            return None
        size = _num(config.get("size"), 100)
        return per_gb * size, f"{size:g} GB {kind}. {CATALOG_NOTE}"

    @staticmethod
    def _gke(config: Dict[str, Any]) -> Estimate:
        return (
            GCP_GKE_MANAGEMENT_MONTHLY,
            "Cluster management fee only; node pools priced separately. "
            "One zonal cluster per billing account is free. " + CATALOG_NOTE,
        )

    @staticmethod
    def _node_pool(config: Dict[str, Any]) -> Estimate:
        node_config = _first_block(config, "node_config")
        machine = str(node_config.get("machine_type", "")).lower()
        price = GCP_MACHINE_MONTHLY.get(machine)
        if price is None:
            return None
        nodes = _num(config.get("node_count"), _num(config.get("initial_node_count"), 1))
        return price * nodes, f"{nodes:g} x {machine} (per zone). {CATALOG_NOTE}"

    @staticmethod
    def _sql(config: Dict[str, Any]) -> Estimate:
        settings = _first_block(config, "settings")
        tier = str(settings.get("tier", "")).lower()
        price = GCP_SQL_TIER_MONTHLY.get(tier)
        if price is None:
            return None
        ha = str(settings.get("availability_type", "")).upper() == "REGIONAL"
        return (
            price * (2 if ha else 1),
            f"{tier}{' regional HA' if ha else ''}, compute only. {CATALOG_NOTE}",
        )

    @staticmethod
    def _bucket(config: Dict[str, Any]) -> Estimate:
        gb = DEFAULT_ASSUMED_STORAGE_GB
        return (
            GCS_STANDARD_PER_GB * gb,
            f"Assumes {gb} GB Standard class data; the plan does not size it. {CATALOG_NOTE}",
        )
