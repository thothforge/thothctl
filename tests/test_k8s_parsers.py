"""Parsers run against output recorded from the real tools (see fixtures/kubernetes/tool-output)."""

import json
from pathlib import Path

import pytest

from thothctl.services.scan.kubernetes import parsers

OUTPUT = Path(__file__).parent / "fixtures" / "kubernetes" / "tool-output"


def load(name):
    return (OUTPUT / name).read_text()


def ids(outcome):
    return {f["id"] for f in outcome.findings}


class TestExtractJson:
    def test_ignores_text_before_the_document(self):
        assert parsers.extract_json('Applying 1 policy...\n\n{"a": 1}\n') == {"a": 1}

    def test_arrays(self):
        assert parsers.extract_json("[1, 2]") == [1, 2]

    def test_no_json_raises(self):
        with pytest.raises(parsers.ParseError):
            parsers.extract_json("nothing here")

    def test_text_that_looks_like_json_but_is_not(self):
        with pytest.raises(parsers.ParseError):
            parsers.extract_json("{not json}")


class TestCheckov:
    def test_counts_and_findings(self):
        outcome = parsers.parse_checkov(load("checkov.json"))
        assert (outcome.passed, outcome.failed) == (72, 28)
        assert len(outcome.findings) == 28
        assert "CKV_K8S_16" in ids(outcome) or "CKV_K8S_19" in ids(outcome)

    def test_resource_is_split_into_kind_and_name(self):
        finding = next(f for f in parsers.parse_checkov(load("checkov.json")).findings if f["_kind"] == "Deployment")
        assert finding["resource"] == "Deployment/web"
        assert finding["_name"] == "web"

    def test_severity_defaults_to_medium(self):
        assert {f["severity"] for f in parsers.parse_checkov(load("checkov.json")).findings} == {"MEDIUM"}

    def test_framework_list_form(self):
        wrapped = json.dumps([json.loads(load("checkov.json"))])
        assert parsers.parse_checkov(wrapped).failed == 28


class TestKubeconform:
    def test_valid_only(self):
        outcome = parsers.parse_kubeconform(load("kubeconform.json"))
        assert (outcome.passed, outcome.failed, outcome.findings) == (3, 0, [])

    def test_invalid_resource_is_a_finding(self):
        outcome = parsers.parse_kubeconform(load("kubeconform-invalid.json"))
        assert (outcome.failed, outcome.skipped) == (1, 1)
        finding = outcome.findings[0]
        assert finding["id"] == "kubeconform-invalid"
        assert finding["resource"] == "Deployment/broken"
        assert "replicas" in finding["title"]

    def test_skipped_resources_are_counted_not_reported(self):
        assert len(parsers.parse_kubeconform(load("kubeconform-invalid.json")).findings) == 1


class TestKubeLinter:
    def test_reports_become_findings(self):
        outcome = parsers.parse_kube_linter(load("kube-linter.json"))
        assert outcome.failed == len(outcome.findings) == 9
        assert "privileged-container" in ids(outcome)
        assert all(f["resource"] for f in outcome.findings)

    def test_passed_is_checks_not_failing(self):
        data = json.loads(load("kube-linter.json"))
        outcome = parsers.parse_kube_linter(json.dumps(data))
        failing = {r["Check"] for r in data["Reports"]}
        assert outcome.passed == len(data["Checks"]) - len(failing)

    def test_clean_run(self):
        assert parsers.parse_kube_linter('{"Checks": [{}], "Reports": null}').failed == 0


class TestConftest:
    def test_failures_and_warnings(self):
        outcome = parsers.parse_conftest(load("conftest.json"))
        assert outcome.failed == 17 and outcome.warnings == 3
        assert {"K8S-001", "K8S-004", "K8S-012", "K8S-013"} <= ids(outcome)

    def test_warnings_are_low_severity_failures_are_high(self):
        by_id = {f["id"]: f["severity"] for f in parsers.parse_conftest(load("conftest.json")).findings}
        assert by_id["K8S-001"] == "HIGH"
        assert by_id["K8S-010"] == "LOW"

    def test_resource_comes_from_the_message(self):
        finding = next(f for f in parsers.parse_conftest(load("conftest.json")).findings if f["id"] == "K8S-013")
        assert (finding["_kind"], finding["_name"]) == ("ClusterRoleBinding", "admin-for-dev")


class TestKyverno:
    def test_low_severity_is_a_warning(self):
        outcome = parsers.parse_kyverno(load("kyverno.json"))
        assert outcome.failed == 11 and outcome.warnings == 2 and outcome.passed == 1
        low = [f for f in outcome.findings if f["severity"] == "LOW"]
        assert {f["id"] for f in low} == {"K8S-010", "K8S-011"}

    def test_id_comes_from_the_message(self):
        assert {"K8S-001", "K8S-012"} <= ids(parsers.parse_kyverno(load("kyverno.json")))

    def test_warn_and_error_results(self):
        report = {"results": [
            {"result": "warn", "policy": "p", "severity": "high", "message": "m", "resources": [{"kind": "Pod", "name": "a"}]},
            {"result": "error", "policy": "q", "message": "boom", "resources": [{"kind": "Pod", "name": "b"}]},
            {"result": "skip", "policy": "r", "resources": []},
        ]}
        outcome = parsers.parse_kyverno(json.dumps(report))
        assert (outcome.warnings, outcome.errors, outcome.skipped, outcome.failed) == (1, 1, 1, 0)

    def test_namespaced_resource_label(self):
        report = {"results": [{"result": "fail", "policy": "p", "severity": "high", "message": "K8S-001: x",
                               "resources": [{"kind": "Deployment", "name": "web", "namespace": "shop"}]}]}
        assert parsers.parse_kyverno(json.dumps(report)).findings[0]["resource"] == "shop/Deployment/web"


class TestTrivy:
    def test_failures_and_resources(self):
        outcome = parsers.parse_trivy(load("trivy.json"))
        assert outcome.failed > 0 and outcome.passed > 0
        assert any(f["resource"] == "Deployment/web" for f in outcome.findings)
        assert all(f["id"] for f in outcome.findings)

    def test_passing_checks_are_not_findings(self):
        data = {"Results": [{"Target": "a.yaml", "MisconfSummary": {"Successes": 1, "Failures": 0},
                             "Misconfigurations": [{"ID": "KSV-1", "Status": "PASS"}]}]}
        assert parsers.parse_trivy(json.dumps(data)).findings == []

    def test_no_results(self):
        assert parsers.parse_trivy('{"Results": null}').failed == 0


def test_resource_label_prefixes_non_default_namespaces_only():
    assert parsers.resource_label("Pod", "a", "default") == "Pod/a"
    assert parsers.resource_label("Pod", "a", "shop") == "shop/Pod/a"
    assert parsers.resource_label() == ""
