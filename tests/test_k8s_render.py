"""Rendering of Helm charts and Kustomize overlays, including the safety controls."""

import hashlib
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from thothctl.services.scan.kubernetes import render
from thothctl.services.scan.kubernetes.render import RenderError, render_helm, render_kustomize
from thothctl.utils.platform_utils import find_executable

FIXTURES = Path(__file__).parent / "fixtures" / "kubernetes"
needs_helm = pytest.mark.skipif(not find_executable("helm"), reason="helm not installed")
needs_kustomize = pytest.mark.skipif(not find_executable("kustomize"), reason="kustomize not installed")


def copy(name, tmp_path):
    target = tmp_path / "project" / name
    shutil.copytree(FIXTURES / name, target)
    return target


def completed(stdout="apiVersion: v1\nkind: ConfigMap\nmetadata: {name: a}\n", code=0, stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr=stderr)


@pytest.fixture
def fake_tools(monkeypatch):
    monkeypatch.setattr(render, "find_executable", lambda tool: f"/fake/{tool}")


class TestHelmCommand:
    def test_command_is_offline_and_a_list(self, tmp_path, fake_tools):
        chart = copy("helm-chart", tmp_path)
        values = tmp_path / "v.yaml"
        with patch("subprocess.run", return_value=completed()) as run:
            render_helm(chart, tmp_path / "project", tmp_path / "out", [values], "rel", "shop", "1.31")
        cmd = run.call_args[0][0]
        assert cmd[:3] == ["/fake/helm", "template", "rel"]
        assert ["--namespace", "shop"] == cmd[cmd.index("--namespace"): cmd.index("--namespace") + 2]
        assert "--include-crds" in cmd
        assert cmd[cmd.index("--values") + 1] == str(values)
        assert cmd[cmd.index("--kube-version") + 1] == "1.31"
        assert not any(a in cmd for a in ("--dependency-update", "--repo", "install", "--post-renderer"))
        assert run.call_args[1].get("shell") is not True

    def test_credentials_do_not_reach_the_process(self, tmp_path, fake_tools, monkeypatch):
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "leak")
        monkeypatch.setenv("GITHUB_TOKEN", "leak")
        chart = copy("helm-chart", tmp_path)
        with patch("subprocess.run", return_value=completed()) as run:
            render_helm(chart, tmp_path / "project", tmp_path / "out")
        env = run.call_args[1]["env"]
        assert "AWS_SECRET_ACCESS_KEY" not in env and "GITHUB_TOKEN" not in env
        assert env["HELM_CACHE_HOME"] != "" and "thothctl-helm-" in env["HELM_CACHE_HOME"]

    def test_timeout_is_set(self, tmp_path, fake_tools):
        chart = copy("helm-chart", tmp_path)
        with patch("subprocess.run", return_value=completed()) as run:
            render_helm(chart, tmp_path / "project", tmp_path / "out")
        assert run.call_args[1]["timeout"] == render.RENDER_TIMEOUT_SECONDS

    def test_output_is_written_with_its_digest(self, tmp_path, fake_tools):
        chart = copy("helm-chart", tmp_path)
        text = "apiVersion: v1\nkind: ConfigMap\nmetadata: {name: a}\n"
        with patch("subprocess.run", return_value=completed(text)):
            result = render_helm(chart, tmp_path / "project", tmp_path / "out")
        assert result.manifests.read_text() == text
        assert result.sha256 == hashlib.sha256(text.encode()).hexdigest()
        assert (result.manifests.parent / "manifests.sha256").read_text().startswith(result.sha256)


class TestHelmFailures:
    def test_missing_binary_names_the_install_command(self, tmp_path, monkeypatch):
        monkeypatch.setattr(render, "find_executable", lambda tool: None)
        with pytest.raises(RenderError, match="init env --project-type kubernetes"):
            render_helm(copy("helm-chart", tmp_path), tmp_path / "project", tmp_path / "out")

    def test_unvendored_dependencies_are_refused_without_running_helm(self, tmp_path, fake_tools):
        chart = copy("helm-missing-deps", tmp_path)
        with patch("subprocess.run") as run, pytest.raises(RenderError, match="redis"):
            render_helm(chart, tmp_path / "project", tmp_path / "out")
        run.assert_not_called()

    def test_vendored_dependency_directory_is_accepted(self, tmp_path, fake_tools):
        chart = copy("helm-missing-deps", tmp_path)
        (chart / "charts" / "redis").mkdir(parents=True)
        with patch("subprocess.run", return_value=completed()):
            render_helm(chart, tmp_path / "project", tmp_path / "out")

    def test_vendored_dependency_archive_is_accepted(self, tmp_path, fake_tools):
        chart = copy("helm-missing-deps", tmp_path)
        (chart / "charts").mkdir()
        (chart / "charts" / "redis-19.0.0.tgz").write_bytes(b"x")
        with patch("subprocess.run", return_value=completed()):
            render_helm(chart, tmp_path / "project", tmp_path / "out")

    def test_alias_counts_as_vendored(self, tmp_path, fake_tools):
        chart = copy("helm-missing-deps", tmp_path)
        text = (chart / "Chart.yaml").read_text().replace("name: redis", "name: redis\n    alias: cache")
        (chart / "Chart.yaml").write_text(text)
        (chart / "charts").mkdir()
        (chart / "charts" / "cache").mkdir()
        with patch("subprocess.run", return_value=completed()):
            render_helm(chart, tmp_path / "project", tmp_path / "out")

    def test_failure_hints_at_values_when_none_were_given(self, tmp_path, fake_tools):
        chart = copy("helm-missing-values", tmp_path)
        with patch("subprocess.run", return_value=completed("", 1, "Error: nil pointer")):
            with pytest.raises(RenderError, match="Pass --values"):
                render_helm(chart, tmp_path / "project", tmp_path / "out")

    def test_failure_has_no_values_hint_when_values_were_given(self, tmp_path, fake_tools):
        chart = copy("helm-missing-values", tmp_path)
        with patch("subprocess.run", return_value=completed("", 1, "Error: boom")):
            with pytest.raises(RenderError) as info:
                render_helm(chart, tmp_path / "project", tmp_path / "out", [tmp_path / "v.yaml"])
        assert "Pass --values" not in str(info.value)

    def test_timeout(self, tmp_path, fake_tools):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("helm", 60)):
            with pytest.raises(RenderError, match="timed out"):
                render_helm(copy("helm-chart", tmp_path), tmp_path / "project", tmp_path / "out")

    def test_oversized_output(self, tmp_path, fake_tools, monkeypatch):
        monkeypatch.setattr(render, "MAX_RENDER_BYTES", 10)
        with patch("subprocess.run", return_value=completed("x" * 100)):
            with pytest.raises(RenderError, match="more than"):
                render_helm(copy("helm-chart", tmp_path), tmp_path / "project", tmp_path / "out")


class TestKustomize:
    def test_command_never_enables_code_execution(self, tmp_path, fake_tools):
        overlay = copy("kustomize-overlay", tmp_path) / "overlays" / "prod"
        with patch("subprocess.run", return_value=completed()) as run:
            render_kustomize(overlay, tmp_path / "project", tmp_path / "out")
        cmd = run.call_args[0][0]
        assert cmd[:2] == ["/fake/kustomize", "build"]
        assert not any(a.startswith("--enable") for a in cmd)
        assert "--load-restrictor" not in cmd or "LoadRestrictionsNone" not in cmd

    def test_remote_bases_are_refused_by_default(self, tmp_path, fake_tools):
        overlay = copy("kustomize-remote", tmp_path)
        with patch("subprocess.run") as run, pytest.raises(RenderError, match="remote"):
            render_kustomize(overlay, tmp_path / "project", tmp_path / "out")
        run.assert_not_called()

    def test_remote_bases_can_be_allowed_explicitly(self, tmp_path, fake_tools):
        overlay = copy("kustomize-remote", tmp_path)
        with patch("subprocess.run", return_value=completed()) as run:
            render_kustomize(overlay, tmp_path / "project", tmp_path / "out", allow_remote_bases=True)
        run.assert_called_once()

    def test_environment_is_scrubbed(self, tmp_path, fake_tools, monkeypatch):
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "leak")
        overlay = copy("kustomize-overlay", tmp_path) / "overlays" / "prod"
        with patch("subprocess.run", return_value=completed()) as run:
            render_kustomize(overlay, tmp_path / "project", tmp_path / "out")
        assert "AWS_ACCESS_KEY_ID" not in run.call_args[1]["env"]


@needs_helm
class TestHelmReal:
    def test_renders_the_fixture_chart_with_values(self, tmp_path):
        chart = copy("helm-chart", tmp_path)
        result = render_helm(chart, tmp_path / "project", tmp_path / "out", [chart / "values-prod.yaml"], "rel")
        text = result.manifests.read_text()
        assert "name: rel-demo" in text and "replicas: 3" in text and "nginx:1.27.2" in text
        assert "# Source: demo/templates/deployment.yaml" in text

    def test_required_value_missing_is_a_render_error(self, tmp_path):
        with pytest.raises(RenderError, match="Pass --values"):
            render_helm(copy("helm-missing-values", tmp_path), tmp_path / "project", tmp_path / "out")


@needs_kustomize
class TestKustomizeReal:
    def test_renders_the_overlay(self, tmp_path):
        overlay = copy("kustomize-overlay", tmp_path) / "overlays" / "prod"
        result = render_kustomize(overlay, tmp_path / "project", tmp_path / "out")
        text = result.manifests.read_text()
        assert "namespace: prod" in text and "replicas: 3" in text
