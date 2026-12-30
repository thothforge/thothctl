"""Tests for the Azure and GCP static-catalog pricing providers (R5.4)."""

import pytest

from thothctl.services.check.project.cost.pricing.providers.multicloud_pricing import (
    AzurePricingProvider,
    GCPPricingProvider,
)


def change(rtype, after, actions=("create",), addr=None):
    return {
        "address": addr or f"{rtype}.x",
        "type": rtype,
        "change": {"actions": list(actions), "after": after},
    }


@pytest.fixture
def azure():
    return AzurePricingProvider()


@pytest.fixture
def gcp():
    return GCPPricingProvider()


def test_azure_vm_price_and_confidence(azure):
    cost = azure.calculate_cost(
        change("azurerm_linux_virtual_machine", {"size": "Standard_D2s_v3"}), "eastus"
    )
    assert cost.monthly_cost == pytest.approx(70.1)
    assert cost.annual_cost == pytest.approx(70.1 * 12)
    assert cost.confidence_level == "low"
    assert cost.service_name == "Azure VM"


def test_azure_unknown_sku_returns_none(azure):
    assert (
        azure.calculate_cost(
            change("azurerm_linux_virtual_machine", {"size": "Standard_M416s"}), "x"
        )
        is None
    )


def test_azure_disk_scales_with_size(azure):
    cost = azure.calculate_cost(
        change(
            "azurerm_managed_disk",
            {"storage_account_type": "Premium_LRS", "disk_size_gb": 200},
        ),
        "x",
    )
    assert cost.monthly_cost == pytest.approx(30.0)


def test_aks_nodes_and_standard_tier(azure):
    cost = azure.calculate_cost(
        change(
            "azurerm_kubernetes_cluster",
            {
                "sku_tier": "Standard",
                "default_node_pool": [{"vm_size": "Standard_D2s_v3", "node_count": 3}],
            },
        ),
        "x",
    )
    assert cost.monthly_cost == pytest.approx(70.1 * 3 + 73.0)


def test_aks_free_tier_has_no_control_plane_fee(azure):
    cost = azure.calculate_cost(
        change(
            "azurerm_kubernetes_cluster",
            {"default_node_pool": [{"vm_size": "Standard_B2s", "node_count": 2}]},
        ),
        "x",
    )
    assert cost.monthly_cost == pytest.approx(30.4 * 2)


def test_gcp_instance(gcp):
    cost = gcp.calculate_cost(
        change("google_compute_instance", {"machine_type": "e2-standard-2"}), "us"
    )
    assert cost.monthly_cost == pytest.approx(48.9)
    assert cost.service_name == "GCP Compute Engine"


def test_gcp_sql_regional_doubles(gcp):
    zonal = gcp.calculate_cost(
        change(
            "google_sql_database_instance",
            {"settings": [{"tier": "db-g1-small", "availability_type": "ZONAL"}]},
        ),
        "x",
    )
    regional = gcp.calculate_cost(
        change(
            "google_sql_database_instance",
            {"settings": [{"tier": "db-g1-small", "availability_type": "REGIONAL"}]},
        ),
        "x",
    )
    assert regional.monthly_cost == pytest.approx(zonal.monthly_cost * 2)


def test_gcp_node_pool(gcp):
    cost = gcp.calculate_cost(
        change(
            "google_container_node_pool",
            {"node_count": 2, "node_config": [{"machine_type": "n2-standard-2"}]},
        ),
        "x",
    )
    assert cost.monthly_cost == pytest.approx(70.9 * 2)


def test_delete_action_is_preserved(gcp):
    cost = gcp.calculate_cost(
        change("google_compute_instance", {"machine_type": "e2-micro"}, ["delete"]),
        "x",
    )
    assert cost.action.value == "delete"


def test_analyzer_routes_multicloud_plan(tmp_path):
    import json

    from thothctl.services.check.project.cost.cost_analyzer import CostAnalyzer

    plan = {
        "resource_changes": [
            change("google_compute_instance", {"machine_type": "e2-micro", "availability_zone": None}),
            change("azurerm_linux_virtual_machine", {"size": "Standard_B1s", "location": "westeurope"}),
        ],
        "planned_values": {"root_module": {}},
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan))
    analysis = CostAnalyzer().analyze_terraform_plan(str(path))
    assert analysis.total_monthly_cost == pytest.approx(6.1 + 7.6)
    assert not analysis.warnings


def _analyze(tmp_path, changes):
    import json

    from thothctl.services.check.project.cost.cost_analyzer import CostAnalyzer

    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"resource_changes": changes, "planned_values": {"root_module": {}}}))
    return CostAnalyzer().analyze_terraform_plan(str(path))


def test_azure_report_is_not_labelled_aws(tmp_path):
    analysis = _analyze(
        tmp_path,
        [change("azurerm_linux_virtual_machine", {"size": "Standard_D8s_v3", "location": "westeurope"})],
    )
    assert analysis.analysis_metadata["providers"] == ["Azure"]
    assert analysis.analysis_metadata["region"] == "westeurope"
    text = " ".join(analysis.recommendations)
    assert "AWS" not in text and "Savings Plans" not in text


def test_mixed_plan_lists_both_providers(tmp_path):
    analysis = _analyze(
        tmp_path,
        [
            change("azurerm_linux_virtual_machine", {"size": "Standard_B1s", "location": "westeurope"}),
            change("aws_instance", {"instance_type": "t3.micro"}),
        ],
    )
    assert analysis.analysis_metadata["providers"] == ["AWS", "Azure"]


def test_html_report_title_names_the_provider(tmp_path):
    from thothctl.services.check.project.cost.cost_analyzer import CostAnalyzer

    analysis = _analyze(tmp_path, [change("google_compute_instance", {"machine_type": "e2-micro"})])
    out = tmp_path / "r.html"
    CostAnalyzer().generate_html_report(analysis, out)
    page = out.read_text()
    assert "GCP Cost Analysis Report" in page
    assert "AWS Cost Analysis Report" not in page
