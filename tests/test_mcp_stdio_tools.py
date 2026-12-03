"""Command construction for the MCP tools that the DevSecOps skill relies on."""

import asyncio
from unittest.mock import patch

import pytest

pytest.importorskip("mcp")

from thothctl.services.mcp import stdio_server as srv  # noqa: E402


def _run(coro_fn, **kwargs):
    with patch.object(srv, "_run_cmd", return_value="ok") as run:
        asyncio.run(coro_fn(**kwargs))
    return run.call_args[0][0]


def test_check_project_runs_the_iac_subcommand():
    # "thothctl check project" alone is only a command group and prints help.
    assert _run(srv.thothctl_check_project) == ["thothctl", "check", "project", "iac"]


def test_check_project_enforcement():
    cmd = _run(srv.thothctl_check_project, enforcement="hard")
    assert cmd[-2:] == ["--enforcement", "hard"]


def test_check_iac_defaults_to_tfplan():
    assert _run(srv.thothctl_check_iac) == ["thothctl", "check", "iac", "-type", "tfplan"]


def test_check_iac_blast_radius_with_plan_file():
    cmd = _run(
        srv.thothctl_check_iac,
        check_type="blast-radius",
        plan_file="tfplan.json",
        tftool="tofu",
        recursive=True,
    )
    assert cmd == [
        "thothctl", "check", "iac", "-type", "blast-radius",
        "--recursive", "--plan-file", "tfplan.json", "--tftool", "tofu",
    ]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"check_type": "apply"},
        {"check_type": "tfplan; rm -rf /"},
        {"tftool": "bash"},
    ],
)
def test_check_iac_rejects_values_outside_the_allowed_set(kwargs):
    with patch.object(srv, "_run_cmd") as run, pytest.raises(ValueError):
        asyncio.run(srv.thothctl_check_iac(**kwargs))
    run.assert_not_called()


def test_scan_iac_policy_dir_and_enforcement():
    cmd = _run(
        srv.thothctl_scan_iac,
        tools=["checkov", "opa"],
        enforcement="hard",
        policy_dir="org/shared/policy/hcl",
    )
    assert cmd == [
        "thothctl", "scan", "iac", "--tools", "checkov", "--tools", "opa",
        "--enforcement", "hard", "--policy-dir", "org/shared/policy/hcl",
    ]


def test_scan_iac_rejects_unknown_enforcement():
    with patch.object(srv, "_run_cmd") as run, pytest.raises(ValueError):
        asyncio.run(srv.thothctl_scan_iac(enforcement="off"))
    run.assert_not_called()


def test_workflow_devsecops_passes_phase_and_policy_dir():
    cmd = _run(srv.thothctl_workflow_devsecops, phase="pre-deploy", enforcement="hard", policy_dir="p")
    assert cmd == [
        "thothctl", "workflow", "devsecops", "--phase", "pre-deploy",
        "--enforcement", "hard", "--policy-dir", "p",
    ]


def test_scan_iac_kubernetes_parameters(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "values-prod.yaml").write_text("a: 1")
    cmd = _run(
        srv.thothctl_scan_iac,
        tools=["kube-linter", "kyverno"],
        project_type="helm",
        values=["values-prod.yaml"],
    )
    assert cmd == [
        "thothctl", "scan", "iac", "--tools", "kube-linter", "--tools", "kyverno",
        "--project-type", "helm", "--values", str((tmp_path / "values-prod.yaml").resolve()),
    ]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"tools": ["checkov; rm -rf /"]},
        {"tools": ["--help"]},
        {"project_type": "everything"},
    ],
)
def test_scan_iac_rejects_unknown_tools_and_types(kwargs):
    with patch.object(srv, "_run_cmd") as run, pytest.raises(ValueError):
        asyncio.run(srv.thothctl_scan_iac(**kwargs))
    run.assert_not_called()


def test_scan_iac_values_must_stay_inside_the_project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "secret.yaml"
    outside.write_text("x: 1")
    monkeypatch.chdir(project)
    with patch.object(srv, "_run_cmd") as run, pytest.raises(ValueError):
        asyncio.run(srv.thothctl_scan_iac(values=[str(outside)]))
    with pytest.raises(ValueError):
        asyncio.run(srv.thothctl_scan_iac(values=["../secret.yaml"]))
    with pytest.raises(ValueError):
        asyncio.run(srv.thothctl_scan_iac(values=["missing.yaml"]))
    run.assert_not_called()


def test_scan_iac_without_tools_lets_the_cli_choose_the_default():
    assert _run(srv.thothctl_scan_iac) == ["thothctl", "scan", "iac"]
