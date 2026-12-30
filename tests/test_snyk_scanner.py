"""Tests for the optional Snyk IaC scanner (R1.13)."""

import json
import os
import stat
from pathlib import Path

import pytest

from thothctl.services.scan import snyk_support
from thothctl.services.scan.scanners.snyk import SnykScanner

ISSUE = {
    "id": "SNYK-CC-TF-1",
    "severity": "high",
    "title": "S3 bucket is public",
    "lineNumber": 12,
    "cloudConfigPath": ["resource", "aws_s3_bucket", "b"],
}
RESULT = [
    {"targetFile": "main.tf", "infrastructureAsCodeIssues": [ISSUE, {**ISSUE, "id": "X", "isIgnored": True}]},
    {"targetFile": "ok.tf", "infrastructureAsCodeIssues": []},
]


def fake_snyk(tmp_path: Path, stdout: str, code: int, stderr: str = "") -> str:
    """An executable that prints fixed output and exits with ``code``."""
    out = tmp_path / "out.txt"
    err = tmp_path / "err.txt"
    out.write_text(stdout)
    err.write_text(stderr)
    script = tmp_path / "snyk"
    script.write_text(f'#!/bin/sh\ncat "{out}"\ncat "{err}" >&2\nexit {code}\n')
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return str(script)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SNYK_TOKEN", raising=False)
    monkeypatch.delenv("THOTH_SPACE_PASSWORD", raising=False)


# ── parsing ─────────────────────────────────────────────────────────────────


def test_parse_counts_findings_ignored_and_clean_files():
    parsed = snyk_support.parse_snyk_json(json.dumps(RESULT))
    assert len(parsed.findings) == 1
    assert parsed.ignored == 1
    assert parsed.files_clean == 1
    finding = parsed.findings[0]
    assert finding["severity"] == "HIGH"
    assert finding["file"] == "main.tf"
    assert finding["line"] == 12
    assert finding["resource"] == "resource.aws_s3_bucket.b"


def test_parse_accepts_single_object():
    parsed = snyk_support.parse_snyk_json(json.dumps(RESULT[0]))
    assert len(parsed.findings) == 1


def test_parse_unknown_severity_defaults_to_medium():
    data = [{"targetFile": "a.tf", "infrastructureAsCodeIssues": [{**ISSUE, "severity": "weird"}]}]
    assert snyk_support.parse_snyk_json(json.dumps(data)).findings[0]["severity"] == "MEDIUM"


def test_parse_invalid_json_sets_error():
    assert "invalid JSON" in snyk_support.parse_snyk_json("not json").error


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Test limit reached for Snyk Infrastructure as Code", "SKIPPED"),
        ("429 Too Many Requests", "SKIPPED"),
        ("Authentication failed", "FAIL"),
        ("boom", "FAIL"),
    ],
)
def test_classify_failure(text, expected):
    assert snyk_support.classify_failure(text) == expected


# ── token lookup ────────────────────────────────────────────────────────────


def test_token_from_environment(monkeypatch):
    monkeypatch.setenv("SNYK_TOKEN", " abc ")
    assert snyk_support.resolve_token("anyspace") == "abc"


def test_token_none_without_env_or_space(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert snyk_support.resolve_token("nospace") is None


def test_token_from_space_credentials(monkeypatch, tmp_path):
    from thothctl.utils.crypto import save_credentials

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_credentials("sp", {"type": "snyk", "token": "stored"}, "snyk", password="pw")
    monkeypatch.setenv("THOTH_SPACE_PASSWORD", "pw")
    assert snyk_support.resolve_token("sp") == "stored"


def test_space_token_not_prompted_when_not_interactive(monkeypatch, tmp_path):
    from thothctl.utils.crypto import save_credentials

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    save_credentials("sp", {"type": "snyk", "token": "stored"}, "snyk", password="pw")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert snyk_support.resolve_token("sp") is None


def test_snyk_environment_is_scrubbed(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "leak")
    monkeypatch.setenv("SNYK_CFG_ORG", "my-org")
    env = snyk_support.snyk_environment("tok")
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert env["SNYK_TOKEN"] == "tok"
    assert env["SNYK_CFG_ORG"] == "my-org"


# ── run_snyk exit-code handling ─────────────────────────────────────────────


def test_run_exit_1_with_findings_is_complete(tmp_path):
    run = snyk_support.run_snyk(fake_snyk(tmp_path, json.dumps(RESULT), 1), str(tmp_path), "t")
    assert run.status == "COMPLETE"
    assert len(run.parsed.findings) == 1


def test_run_exit_0_clean_is_complete_without_findings(tmp_path):
    clean = [{"targetFile": "a.tf", "infrastructureAsCodeIssues": []}]
    run = snyk_support.run_snyk(fake_snyk(tmp_path, json.dumps(clean), 0), str(tmp_path), "t")
    assert run.status == "COMPLETE"
    assert not run.parsed.findings


def test_run_exit_3_is_no_targets(tmp_path):
    run = snyk_support.run_snyk(fake_snyk(tmp_path, "", 3), str(tmp_path), "t")
    assert run.status == "NO_TARGETS"


def test_run_quota_error_is_skipped_not_pass(tmp_path):
    body = json.dumps({"ok": False, "error": "Test limit reached for Snyk Infrastructure as Code"})
    run = snyk_support.run_snyk(fake_snyk(tmp_path, body, 2), str(tmp_path), "t")
    assert run.status == "SKIPPED"


def test_run_auth_error_fails_with_hint(tmp_path):
    body = json.dumps({"ok": False, "error": "Authentication failed. Please check the API token"})
    run = snyk_support.run_snyk(fake_snyk(tmp_path, body, 2), str(tmp_path), "t")
    assert run.status == "FAIL"
    assert "SNYK_TOKEN" in run.message


def test_run_exit_1_without_parsable_issues_is_not_a_pass(tmp_path):
    run = snyk_support.run_snyk(fake_snyk(tmp_path, "[]", 1), str(tmp_path), "t")
    assert run.status == "FAIL"


def test_run_garbage_output_with_exit_0_is_not_a_pass(tmp_path):
    run = snyk_support.run_snyk(fake_snyk(tmp_path, "garbage", 0), str(tmp_path), "t")
    assert run.status == "FAIL"


# ── scanner ─────────────────────────────────────────────────────────────────


def test_scanner_without_binary_fails(monkeypatch, tmp_path):
    monkeypatch.setattr("thothctl.services.scan.scanners.snyk.find_executable", lambda _: None)
    result = SnykScanner().scan(str(tmp_path), str(tmp_path / "r"))
    assert result["status"] == "FAIL"
    assert "not found" in result["error"]


def test_scanner_without_token_fails_not_passes(monkeypatch, tmp_path):
    monkeypatch.setattr("thothctl.services.scan.scanners.snyk.find_executable", lambda _: "/bin/true")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    result = SnykScanner().scan(str(tmp_path), str(tmp_path / "r"))
    assert result["status"] == "FAIL"
    assert "token" in result["error"].lower()


def test_scanner_complete_writes_reports_and_findings(monkeypatch, tmp_path):
    snyk = fake_snyk(tmp_path, json.dumps(RESULT), 1)
    monkeypatch.setattr("thothctl.services.scan.scanners.snyk.find_executable", lambda _: snyk)
    monkeypatch.setenv("SNYK_TOKEN", "t")
    reports = tmp_path / "reports"
    result = SnykScanner().scan(str(tmp_path), str(reports))
    assert result["status"] == "COMPLETE"
    assert result["issues_count"] == 1
    assert result["report_data"]["passed_count"] == 1
    assert (reports / "snyk" / "snyk-results.json").is_file()
    page = (reports / "snyk" / "html_reports" / "index.html").read_text()
    assert "SNYK-CC-TF-1" in page


def test_html_report_escapes_finding_text(monkeypatch, tmp_path):
    evil = [{"targetFile": "a.tf", "infrastructureAsCodeIssues": [{**ISSUE, "title": "<script>x</script>"}]}]
    snyk = fake_snyk(tmp_path, json.dumps(evil), 1)
    monkeypatch.setattr("thothctl.services.scan.scanners.snyk.find_executable", lambda _: snyk)
    monkeypatch.setenv("SNYK_TOKEN", "t")
    SnykScanner().scan(str(tmp_path), str(tmp_path / "r"))
    page = (tmp_path / "r" / "snyk" / "html_reports" / "index.html").read_text()
    assert "<script>x</script>" not in page
    assert "&lt;script&gt;" in page


def test_scanner_quota_returns_skipped(monkeypatch, tmp_path):
    body = json.dumps({"ok": False, "error": "Test limit reached"})
    snyk = fake_snyk(tmp_path, body, 2)
    monkeypatch.setattr("thothctl.services.scan.scanners.snyk.find_executable", lambda _: snyk)
    monkeypatch.setenv("SNYK_TOKEN", "t")
    result = SnykScanner().scan(str(tmp_path), str(tmp_path / "r"))
    assert result["status"] == "SKIPPED"
    assert result["issues_count"] == 0


def test_sarif_includes_snyk_findings(monkeypatch, tmp_path):
    from thothctl.services.scan.sarif_output import build_sarif

    parsed = snyk_support.parse_snyk_json(json.dumps(RESULT))
    sarif = build_sarif({"snyk": {"status": "COMPLETE", "findings": parsed.findings}}, str(tmp_path))
    run = sarif["runs"][0]
    assert run["tool"]["driver"]["name"] == "snyk"
    assert "snyk.io" in run["tool"]["driver"]["informationUri"]
    assert run["results"][0]["ruleId"] == "SNYK-CC-TF-1"


# ── Kubernetes runner ───────────────────────────────────────────────────────

K8S_DIR = Path(__file__).parent / "fixtures" / "kubernetes"


def _k8s_runner(tmp_path, monkeypatch, snyk_path, **opts):
    from thothctl.services.scan.kubernetes import discover
    from thothctl.services.scan.kubernetes.runner import KubernetesOptions, KubernetesScanRunner

    root = next(p for p in sorted(K8S_DIR.iterdir()) if p.is_dir() and p.name.startswith("plain"))
    monkeypatch.setattr(
        "thothctl.services.scan.kubernetes.runner.find_executable",
        lambda name: snyk_path if name == "snyk" else None,
    )
    return KubernetesScanRunner(
        discover(str(root)), str(tmp_path / "Reports"), KubernetesOptions.from_dict(opts)
    )


def test_k8s_snyk_findings_are_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("SNYK_TOKEN", "t")
    snyk = fake_snyk(tmp_path, json.dumps(RESULT), 1)
    results = _k8s_runner(tmp_path, monkeypatch, snyk).run(["snyk"], explicit=True)
    assert results["snyk"]["status"] == "COMPLETE"
    assert results["snyk"]["issues_count"] == 1
    assert results["snyk"]["findings"][0]["id"] == "SNYK-CC-TF-1"


def test_k8s_snyk_quota_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("SNYK_TOKEN", "t")
    snyk = fake_snyk(tmp_path, json.dumps({"ok": False, "error": "Test limit reached"}), 2)
    results = _k8s_runner(tmp_path, monkeypatch, snyk).run(["snyk"], explicit=True)
    assert results["snyk"]["status"] == "SKIPPED"
    assert results["snyk"]["issues_count"] == 0


def test_k8s_snyk_without_token_fails_when_explicit(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    snyk = fake_snyk(tmp_path, "[]", 0)
    results = _k8s_runner(tmp_path, monkeypatch, snyk).run(["snyk"], explicit=True)
    assert results["snyk"]["status"] == "FAIL"


def test_snyk_is_not_a_default_tool():
    from thothctl.services.scan.kubernetes.runner import DEFAULT_TOOLS, SUPPORTED_TOOLS

    assert "snyk" in SUPPORTED_TOOLS
    assert "snyk" not in DEFAULT_TOOLS
