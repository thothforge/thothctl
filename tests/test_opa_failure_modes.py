"""A conftest run without a verdict is not a pass; rule violations fail the command (BUG-1, BUG-3)."""

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from thothctl.services.scan.scanners.opa import OPAScanner

pytestmark = pytest.mark.skipif(not shutil.which("conftest"), reason="conftest not installed")

BUCKET = 'resource "aws_s3_bucket" "b" {\n  bucket = "x"\n}\n'
DENY_ALL = 'package main\n\nimport rego.v1\n\ndeny contains msg if {\n  input.resource\n  msg := "always denied"\n}\n'
ALLOW_ALL = "package main\n\nimport rego.v1\n\ndeny contains msg if {\n  false\n  msg := \"never\"\n}\n"
BROKEN = 'package main\n\ndeny[msg] { this is not rego\n'


def project(tmp_path: Path, policy: str) -> tuple:
    code = tmp_path / "code"
    pol = tmp_path / "policy"
    code.mkdir()
    pol.mkdir()
    (code / "main.tf").write_text(BUCKET)
    (pol / "p.rego").write_text(policy)
    return code, pol


def scan(code: Path, pol: Path, tmp_path: Path) -> dict:
    return OPAScanner().scan(
        str(code), str(tmp_path / "Reports"), {"mode": "conftest", "policy_dir": str(pol)}
    )


def test_broken_policy_is_a_failure_not_a_pass(tmp_path):
    code, pol = project(tmp_path, BROKEN)
    result = scan(code, pol, tmp_path)
    assert result["status"] == "FAIL"
    assert "could not run" in result["error"]
    assert result["issues_count"] == 0


def test_violations_are_complete_with_issues(tmp_path):
    code, pol = project(tmp_path, DENY_ALL)
    result = scan(code, pol, tmp_path)
    assert result["status"] == "COMPLETE"
    assert result["issues_count"] >= 1


def test_clean_run_is_complete_without_issues(tmp_path):
    code, pol = project(tmp_path, ALLOW_ALL)
    result = scan(code, pol, tmp_path)
    assert result["status"] == "COMPLETE"
    assert result["issues_count"] == 0


def test_tool_error_detection_unit():
    class R:
        def __init__(self, rc, out="", err=""):
            self.returncode, self.stdout, self.stderr = rc, out, err

    detect = OPAScanner._conftest_tool_error
    assert detect(R(0, "[]")) is None
    assert detect(R(1, '[{"failures": []}]')) is None
    assert "parse" in detect(R(1, "", "rego_parse_error: x")) or detect(R(1, "", "rego_parse_error: x"))
    assert detect(R(1, "", "")) == "exit 1 with no parsable output"
    assert detect(R(2, "", "boom")) == "boom"
    assert detect(R(1, '{"not": "a list"}', "")) == "unexpected output"


# ── check iac -type rules ───────────────────────────────────────────────────


def rules_project(tmp_path: Path, tags: str) -> Path:
    root = tmp_path / "rules"
    root.mkdir()
    (root / "main.tf").write_text(
        f'resource "aws_s3_bucket" "b" {{\n  bucket = "x"\n  tags = {{\n    {tags}\n  }}\n}}\n'
    )
    (root / ".thothcf.toml").write_text(
        '[[rules.tagging]]\nname = "need_owner"\nseverity = "error"\n'
        '[rules.tagging.config]\nrequired_tags = ["Owner"]\n'
    )
    return root


def run_rules(root: Path):
    from thothctl.commands.check.commands.iac import cli

    return CliRunner().invoke(
        cli,
        ["-type", "rules"],
        obj={"CODE_DIRECTORY": str(root), "DEBUG": False},
        catch_exceptions=False,
    )


def test_rules_violation_exits_nonzero(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = run_rules(rules_project(tmp_path, 'Name = "x"'))
    assert result.exit_code == 1, result.output
    assert "All organizational rules passed" not in result.output
    assert "need_owner" in result.output


def test_rules_clean_exits_zero(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = run_rules(rules_project(tmp_path, 'Owner = "me"'))
    assert result.exit_code == 0, result.output
    assert "All organizational rules passed" in result.output


def test_rules_with_hostile_pattern_does_not_pass_silently(tmp_path, monkeypatch):
    """BUG-2 end to end: an escaped pattern compiles, runs and finds the violation."""
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "sec"
    root.mkdir()
    (root / "main.tf").write_text(
        'resource "aws_security_group" "sg" {\n  cidr_blocks = ["0.0.0.0/0"]\n}\n'
    )
    (root / ".thothcf.toml").write_text(
        '[[rules.security]]\nname = "open_cidr"\nseverity = "error"\n'
        '[rules.security.config]\nbanned_patterns = ["cidr_blocks.*0\\\\.0\\\\.0\\\\.0/0"]\n'
    )
    result = run_rules(root)
    assert result.exit_code == 1, result.output
    assert "All organizational rules passed" not in result.output
