"""Kubernetes scanning through the runner, the scan service and the command."""

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from thothctl.services.scan.kubernetes import detect_kubernetes_types, discover
from thothctl.services.scan.kubernetes.runner import (
    DEFAULT_TOOLS,
    KubernetesOptions,
    KubernetesScanRunner,
    ToolUnavailable,
    status_result,
)
from thothctl.services.scan.scan_service import ScanService
from thothctl.utils.platform_utils import find_executable

FIXTURES = Path(__file__).parent / "fixtures" / "kubernetes"

needs_kube_linter = pytest.mark.skipif(not find_executable("kube-linter"), reason="kube-linter missing")
needs_conftest = pytest.mark.skipif(not find_executable("conftest"), reason="conftest missing")
needs_kyverno = pytest.mark.skipif(not find_executable("kyverno"), reason="kyverno missing")
needs_helm = pytest.mark.skipif(not find_executable("helm"), reason="helm missing")
needs_kustomize = pytest.mark.skipif(not find_executable("kustomize"), reason="kustomize missing")

REGO = """package main
import rego.v1
deny contains msg if {
    input.kind == "Deployment"
    some c in input.spec.template.spec.containers
    c.securityContext.privileged == true
    msg := sprintf("K8S-001: Deployment/%s container '%s' must not run privileged", [input.metadata.name, c.name])
}
warn contains msg if {
    input.kind == "Deployment"
    msg := sprintf("K8S-010: Deployment/%s is a test warning", [input.metadata.name])
}
"""
KYVERNO = """apiVersion: policies.kyverno.io/v1
kind: ValidatingPolicy
metadata:
  name: k8s-001-disallow-privileged
  annotations:
    policies.kyverno.io/severity: high
spec:
  validationActions: [Deny]
  autogen:
    podControllers:
      controllers: [deployments]
  matchConstraints:
    resourceRules:
      - apiGroups: [""]
        apiVersions: [v1]
        operations: [CREATE, UPDATE]
        resources: [pods]
  validations:
    - expression: "object.spec.containers.all(c, c.?securityContext.?privileged.orValue(false) == false)"
      message: "K8S-001: privileged containers are not allowed"
"""


def project(name, tmp_path):
    target = tmp_path / name
    shutil.copytree(FIXTURES / name, target)
    return target


@pytest.fixture
def policies(tmp_path):
    base = tmp_path / "policies" / "kubernetes"
    (base / "kyverno").mkdir(parents=True)
    (base / "p.rego").write_text(REGO)
    (base / "kyverno" / "p.yaml").write_text(KYVERNO)
    return tmp_path / "policies"


def make_runner(path, tmp_path, **options):
    return KubernetesScanRunner(discover(str(path)), str(tmp_path / "Reports"), KubernetesOptions.from_dict(options))


class TestStatusesAreNeverAPass:
    def test_empty_project_is_no_targets(self, tmp_path):
        root = project("empty", tmp_path)
        results = make_runner(root, tmp_path).run(["kubeconform", "kube-linter"])
        assert {r["status"] for r in results.values()} == {"NO_TARGETS"}
        assert all(r["issues_count"] == 0 for r in results.values())

    def test_missing_tool_fails_when_explicit(self, tmp_path):
        runner = make_runner(project("plain-bad", tmp_path), tmp_path)
        with patch.object(runner, "_executable", side_effect=ToolUnavailable("kube-linter not found. Install it")):
            result = runner.run(["kube-linter"], explicit=True)["kube-linter"]
        assert result["status"] == "FAIL" and "not found" in result["error"]

    def test_missing_tool_is_skipped_when_it_came_from_the_default_set(self, tmp_path):
        runner = make_runner(project("plain-bad", tmp_path), tmp_path)
        with patch.object(runner, "_executable", side_effect=ToolUnavailable("kube-linter not found")):
            result = runner.run(["kube-linter"], explicit=False)["kube-linter"]
        assert result["status"] == "SKIPPED"

    def test_unusable_tool_output_is_a_failure(self, tmp_path):
        runner = make_runner(project("plain-bad", tmp_path), tmp_path)
        ok = subprocess.CompletedProcess([], 0, stdout="not json", stderr="")
        with patch.object(runner, "_executable", return_value="/x/kube-linter"), patch.object(runner, "_exec", return_value=ok):
            result = runner.run(["kube-linter"])["kube-linter"]
        assert result["status"] == "FAIL"

    def test_tool_crash_is_a_failure(self, tmp_path):
        runner = make_runner(project("plain-bad", tmp_path), tmp_path)
        with patch.object(runner, "_executable", return_value="/x/kc"), patch("subprocess.run", return_value=subprocess.CompletedProcess([], 2, stdout="", stderr="panic")):
            assert runner.run(["kubeconform"])["kubeconform"]["status"] == "FAIL"

    def test_render_failure_is_reported_and_other_files_still_scan(self, tmp_path):
        root = tmp_path / "repo"
        shutil.copytree(FIXTURES / "helm-missing-deps", root / "chart")
        (root / "deploy.yaml").write_text((FIXTURES / "plain-bad" / "deploy.yaml").read_text())
        runner = make_runner(root, tmp_path)
        with patch.object(runner, "_executable", return_value="/x/tool"), patch.object(
            runner, "_exec", return_value=subprocess.CompletedProcess([], 0, stdout='{"Checks":[],"Reports":[]}', stderr="")
        ):
            results = runner.run(["kube-linter"])
        assert results["render"]["status"] == "FAIL" and "redis" in results["render"]["error"]
        assert results["kube-linter"]["status"] == "COMPLETE"

    def test_unknown_tool_is_no_targets(self, tmp_path):
        result = make_runner(project("plain-bad", tmp_path), tmp_path).run(["terraform-compliance"])
        assert result["terraform-compliance"]["status"] == "NO_TARGETS"

    def test_status_result_shape(self):
        result = status_result("FAIL", "why")
        assert result["findings"] == [] and result["report_data"] == {} and result["error"] == "why"


class TestStaging:
    def test_only_kubernetes_files_are_staged(self, tmp_path):
        root = project("not-kubernetes", tmp_path)
        shutil.copy(FIXTURES / "plain-good" / "deployment.yaml", root / "deploy.yaml")
        runner = make_runner(root, tmp_path)
        runner.prepare()
        staged = sorted(p.name for p in (runner.stage / "src").rglob("*") if p.is_file())
        assert staged == ["deploy.yaml"]

    def test_staging_is_rebuilt_each_run(self, tmp_path):
        root = project("plain-good", tmp_path)
        runner = make_runner(root, tmp_path)
        runner.prepare()
        (runner.stage / "src" / "stale.yaml").write_text("x: 1")
        runner.prepare()
        assert not (runner.stage / "src" / "stale.yaml").exists()

    @needs_helm
    def test_rendered_output_is_staged_and_source_comments_are_indexed(self, tmp_path):
        root = project("helm-chart", tmp_path)
        runner = make_runner(root, tmp_path, values=[root / "values-prod.yaml"])
        assert runner.prepare() == 1
        assert runner._index[("Deployment", "release-demo")] == "demo/templates/deployment.yaml"
        assert (runner.base / "rendered" / "helm_root" / "manifests.sha256").exists()


class TestFindingLocation:
    def make(self, tmp_path):
        runner = make_runner(project("plain-good", tmp_path), tmp_path)
        runner._index = {("Deployment", "web"): "charts/app/templates/deploy.yaml"}
        return runner

    def test_plain_manifest_keeps_its_relative_path_and_line(self, tmp_path):
        runner = self.make(tmp_path)
        finding = {"file": f"{runner.stage}/src/k8s/web.yaml", "line": 12, "_kind": "Deployment", "_name": "web"}
        located = runner._locate(finding)
        assert (located["file"], located["line"]) == ("k8s/web.yaml", 12)
        assert "_kind" not in located and "_name" not in located

    def test_rendered_output_resolves_to_the_template_and_drops_the_line(self, tmp_path):
        runner = self.make(tmp_path)
        finding = {"file": "/rendered/helm_root/manifests.yaml", "line": 80, "_kind": "Deployment", "_name": "web"}
        located = runner._locate(finding)
        assert (located["file"], located["line"]) == ("charts/app/templates/deploy.yaml", 0)

    def test_tools_without_a_file_fall_back_to_the_index(self, tmp_path):
        located = self.make(tmp_path)._locate({"file": "", "line": 0, "_kind": "Deployment", "_name": "web"})
        assert located["file"] == "charts/app/templates/deploy.yaml"

    def test_unknown_object_keeps_what_the_tool_reported(self, tmp_path):
        located = self.make(tmp_path)._locate({"file": "/rendered/x/manifests.yaml", "line": 3, "_kind": "Pod", "_name": "nope"})
        assert located["file"].endswith("manifests.yaml") or located["file"] == ""


@needs_kube_linter
class TestRealTools:
    def test_kube_linter_finds_the_problems(self, tmp_path):
        results = make_runner(project("plain-bad", tmp_path), tmp_path).run(["kube-linter"])
        result = results["kube-linter"]
        assert result["status"] == "COMPLETE" and result["issues_count"] >= 5
        files = {f["file"] for f in result["findings"]}
        assert "deploy.yaml" in files  # staging prefix is gone

    @needs_conftest
    def test_conftest_uses_the_kubernetes_policy_directory(self, tmp_path, policies):
        runner = make_runner(project("plain-bad", tmp_path), tmp_path, policy_dir=str(policies))
        result = runner.run(["opa"])["opa"]
        assert result["status"] == "COMPLETE"
        assert result["report_data"]["failed_count"] == 1
        assert result["report_data"]["warning_count"] == 1
        assert result["findings"][0]["id"] in ("K8S-001", "K8S-010")

    @needs_conftest
    def test_conftest_never_falls_back_to_the_parent_directory(self, tmp_path):
        parent = tmp_path / "policies"
        parent.mkdir()
        (parent / "hcl.rego").write_text("package main\nimport rego.v1\ndeny contains msg if { msg := 'would fire on anything' }\n")
        runner = make_runner(project("plain-bad", tmp_path), tmp_path, policy_dir=str(parent))
        result = runner.run(["opa"], explicit=True)["opa"]
        assert result["status"] == "FAIL" and "kubernetes/" in result["error"]

    @needs_kyverno
    def test_kyverno_evaluates_staged_manifests(self, tmp_path, policies):
        runner = make_runner(project("plain-bad", tmp_path), tmp_path, policy_dir=str(policies))
        result = runner.run(["kyverno"])["kyverno"]
        assert result["status"] == "COMPLETE"
        assert result["report_data"]["failed_count"] == 1
        assert result["findings"][0]["resource"] == "Deployment/web"

    @needs_kyverno
    def test_kyverno_sees_files_in_subdirectories(self, tmp_path, policies):
        root = tmp_path / "repo"
        (root / "deep" / "er").mkdir(parents=True)
        shutil.copy(FIXTURES / "plain-bad" / "deploy.yaml", root / "deep" / "er" / "d.yaml")
        runner = make_runner(root, tmp_path, policy_dir=str(policies))
        assert runner.run(["kyverno"])["kyverno"]["report_data"]["failed_count"] == 1

    @needs_helm
    def test_findings_on_a_chart_point_at_the_template(self, tmp_path):
        root = project("helm-chart", tmp_path)
        runner = make_runner(root, tmp_path, values=[root / "values-prod.yaml"])
        result = runner.run(["kube-linter"])["kube-linter"]
        assert result["status"] == "COMPLETE"
        assert {f["file"] for f in result["findings"]} == {"demo/templates/deployment.yaml"}
        assert all(f["line"] == 0 for f in result["findings"])

    @needs_kustomize
    def test_findings_on_an_overlay_point_at_the_overlay(self, tmp_path):
        root = project("kustomize-overlay", tmp_path)
        result = make_runner(root, tmp_path).run(["kube-linter"])["kube-linter"]
        assert {f["file"] for f in result["findings"]} == {"overlays/prod"}


@pytest.fixture
def checkov_present():
    """Checkov is not needed for these tests: no stack means it is never invoked."""
    with patch("thothctl.services.scan.scan_service.find_executable", return_value="/x/checkov"):
        yield


class TestScanServiceRegression:
    """The original bug: a Kubernetes project was reported as clean."""

    @needs_kube_linter
    def test_kubernetes_project_is_not_reported_clean(self, tmp_path):
        results = ScanService().execute_scans(
            str(project("plain-bad", tmp_path)), "Reports", ["kube-linter"], {"_tools_explicit": True}
        )
        assert results["kube-linter"]["status"] == "COMPLETE"
        assert results["summary"]["total_issues"] > 0

    def test_checkov_on_an_empty_directory_is_no_targets(self, tmp_path, checkov_present):
        results = ScanService().execute_scans(str(project("empty", tmp_path)), "Reports", ["checkov"], {})
        assert results["checkov"]["status"] == "NO_TARGETS"
        assert results["summary"]["total_issues"] == 0

    def test_kubernetes_only_tool_on_terraform_is_no_targets(self, tmp_path):
        (tmp_path / "main.tf").write_text('resource "null_resource" "r" {}')
        results = ScanService().execute_scans(str(tmp_path), "Reports", ["kube-linter"], {"_tools_explicit": True})
        assert results["kube-linter"]["status"] == "NO_TARGETS"

    @needs_kube_linter
    def test_mixed_repository_keeps_terraform_and_kubernetes_results_apart(self, tmp_path):
        root = project("mixed", tmp_path)
        with patch("thothctl.services.scan.scan_service.find_executable", return_value="/x/checkov"), patch.object(
            ScanService, "_recursive_terraform_scan", return_value={"stack": {"status": "COMPLETE"}}
        ), patch("thothctl.services.scan.scan_service.parse_checkov_dir") as parse, patch(
            "thothctl.services.scan.scan_service.ReportProcessor"
        ):
            from thothctl.services.scan.models import ToolReport

            parse.return_value = ToolReport(tool="checkov", status="COMPLETE")
            results = ScanService().execute_scans(
                str(root), "Reports", ["checkov", "kube-linter"], {"_tools_explicit": True}
            )
        assert "checkov" in results and results["kube-linter"]["status"] == "COMPLETE"

    def test_project_type_override_restricts_the_scan(self, tmp_path, checkov_present):
        root = project("plain-bad", tmp_path)
        results = ScanService().execute_scans(
            str(root), "Reports", ["checkov"], {"_project_type_override": "terraform"}
        )
        assert results["checkov"]["status"] == "NO_TARGETS"

    def test_default_tools_are_used_when_none_were_requested(self, tmp_path):
        recorded = {}

        def fake_run(self, tools, explicit=True):
            recorded["tools"], recorded["explicit"] = list(tools), explicit
            return {}

        with patch.object(KubernetesScanRunner, "run", fake_run):
            ScanService().execute_scans(
                str(project("plain-bad", tmp_path)), "Reports", ["checkov"], {"_tools_explicit": False}
            )
        assert recorded == {"tools": list(DEFAULT_TOOLS), "explicit": False}

    def test_explicit_tools_are_respected(self, tmp_path):
        recorded = {}

        def fake_run(self, tools, explicit=True):
            recorded["tools"] = list(tools)
            return {}

        with patch.object(KubernetesScanRunner, "run", fake_run):
            ScanService().execute_scans(
                str(project("plain-bad", tmp_path)), "Reports", ["trivy", "kube-linter"], {"_tools_explicit": True}
            )
        assert recorded["tools"] == ["trivy", "kube-linter"]

    def test_terraform_only_project_never_touches_kubernetes_code(self, tmp_path):
        (tmp_path / "main.tf").write_text('resource "null_resource" "r" {}')
        with patch.object(KubernetesScanRunner, "run", side_effect=AssertionError("must not run")):
            ScanService().execute_scans(str(tmp_path), "Reports", ["trivy"], {})


@needs_kube_linter
class TestCommand:
    def invoke(self, root, *args):
        from thothctl.cli import cli

        return CliRunner().invoke(cli, ["-d", str(root), "scan", "iac", *args], catch_exceptions=False)

    def test_hard_enforcement_fails_on_findings(self, tmp_path):
        result = self.invoke(project("plain-bad", tmp_path), "-t", "kube-linter", "--enforcement", "hard")
        assert result.exit_code == 1

    def test_soft_enforcement_reports_and_exits_zero(self, tmp_path):
        result = self.invoke(project("plain-bad", tmp_path), "-t", "kube-linter")
        assert result.exit_code == 0
        assert "No security issues detected" not in result.output

    def test_nothing_to_scan_is_not_a_pass_and_does_not_fail_hard(self, tmp_path):
        result = self.invoke(project("empty", tmp_path), "-t", "kube-linter", "--enforcement", "hard")
        assert result.exit_code == 0
        assert "Nothing to scan" in result.output
        assert "All security checks passed" not in result.output

    def test_render_failure_fails_the_hard_gate(self, tmp_path):
        result = self.invoke(project("helm-missing-deps", tmp_path), "-t", "kube-linter", "--enforcement", "hard")
        assert result.exit_code == 1

    def test_missing_values_file_is_a_usage_error(self, tmp_path):
        result = CliRunner().invoke(
            __import__("thothctl.cli", fromlist=["cli"]).cli,
            ["-d", str(project("helm-chart", tmp_path)), "scan", "iac", "-t", "kube-linter", "--values", "nope.yaml"],
        )
        assert result.exit_code != 0 and "not found" in result.output

    def test_values_in_repository_config_must_stay_inside_the_project(self, tmp_path):
        root = project("helm-chart", tmp_path)
        (root / ".thothcf.toml").write_text('[kubernetes]\nvalues = ["../../etc/passwd"]\n')
        result = CliRunner().invoke(
            __import__("thothctl.cli", fromlist=["cli"]).cli,
            ["-d", str(root), "scan", "iac", "-t", "kube-linter"],
        )
        assert result.exit_code != 0 and "outside the project" in result.output

    def test_repository_config_cannot_allow_remote_bases(self, tmp_path):
        from thothctl.commands.scan.commands.iac import RestoredIaCScanCommand

        root = tmp_path
        (root / ".thothcf.toml").write_text("[kubernetes]\nallow_remote_bases = true\n")
        settings = RestoredIaCScanCommand()._kubernetes_settings(str(root), {}, None)
        assert settings["allow_remote_bases"] is False
