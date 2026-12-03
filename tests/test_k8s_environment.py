"""Tool packs, version table and the environment listing for Kubernetes."""

import json
import os
import shutil
from pathlib import Path

import pytest

from thothctl.core.version_tools import version_tools
from thothctl.services.check.environment.check_environment import EnvironmentChecker
from thothctl.services.init.environment import install_tools
from thothctl.services.init.environment.install_k8s_tools import K8S_INSTALLERS
from thothctl.services.init.environment.tool_packs import PACKS, resolve_pack
from thothctl.utils.safe_env import scrubbed_env

FIXTURES = Path(__file__).parent / "fixtures" / "kubernetes"
K8S_TOOLS = {"helm", "kustomize", "kubectl", "kubeconform", "kube-linter", "kyverno"}


def table():
    return {t["name"]: t for t in json.loads(version_tools)}


class TestVersionTable:
    def test_every_kubernetes_tool_is_pinned_with_a_group(self):
        tools = table()
        for name in K8S_TOOLS:
            assert tools[name]["group"] == "kubernetes"
            assert tools[name]["version"].count(".") == 2
            assert tools[name]["command"]

    def test_every_installer_has_a_pin(self):
        assert set(K8S_INSTALLERS) <= set(table())

    def test_existing_tools_have_no_group(self):
        assert "group" not in table()["terraform"]


class TestPacks:
    @pytest.mark.parametrize("pack", ["kubernetes", "helm", "kustomize"])
    def test_pack_includes_the_kubernetes_tools_and_the_base_tools(self, pack):
        tools = set(resolve_pack(pack).tools)
        assert K8S_TOOLS <= tools
        assert {"checkov", "trivy", "conftest", "opa"} <= tools

    def test_terraform_pack_is_unchanged(self):
        assert not K8S_TOOLS & set(resolve_pack("terraform").tools)

    def test_aliases_exist(self):
        assert {"kubernetes", "helm", "kustomize"} <= set(PACKS)

    def test_init_env_offers_the_kubernetes_project_types(self):
        from thothctl.commands.init.commands.env import cli

        option = next(p for p in cli.params if p.name == "project_type")
        assert {"kubernetes", "helm", "kustomize"} <= set(option.type.choices)


class TestInstallDispatch:
    def test_each_tool_installs_through_the_verified_installer(self, monkeypatch):
        calls = []
        monkeypatch.setattr(install_tools, "install_k8s_tool", lambda name, version: calls.append((name, version)))
        versions = {name: t["version"] for name, t in table().items()}
        for name in K8S_TOOLS:
            install_tools.install_tool(tool_name=name, versions=versions)
        assert {c[0] for c in calls} == K8S_TOOLS
        assert dict(calls)["kube-linter"] == versions["kube-linter"]

    def test_unknown_tool_is_ignored(self, monkeypatch):
        monkeypatch.setattr(install_tools, "install_k8s_tool", lambda *a: pytest.fail("called"))
        install_tools.install_tool(tool_name="not-a-tool", versions={})


class TestEnvironmentListing:
    def names(self, directory, monkeypatch, show_all=False):
        monkeypatch.chdir(directory)
        return {t["name"] for t in EnvironmentChecker(show_all=show_all)._visible_tools()}

    def test_hidden_outside_kubernetes_projects(self, tmp_path, monkeypatch):
        assert not K8S_TOOLS & self.names(tmp_path, monkeypatch)

    def test_shown_in_a_kubernetes_project(self, tmp_path, monkeypatch):
        shutil.copytree(FIXTURES / "plain-good", tmp_path / "p")
        assert K8S_TOOLS <= self.names(tmp_path / "p", monkeypatch)

    def test_shown_in_a_helm_project(self, tmp_path, monkeypatch):
        shutil.copytree(FIXTURES / "helm-chart", tmp_path / "p")
        assert K8S_TOOLS <= self.names(tmp_path / "p", monkeypatch)

    def test_show_all(self, tmp_path, monkeypatch):
        assert K8S_TOOLS <= self.names(tmp_path, monkeypatch, show_all=True)

    def test_totals_follow_what_is_listed(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        checker = EnvironmentChecker()
        results = checker.check_environment()
        assert results["total"] == len(checker._visible_tools())
        assert not K8S_TOOLS & set(results["installed"] + results["missing"])

    def test_terraform_tools_still_listed_everywhere(self, tmp_path, monkeypatch):
        assert {"terraform", "trivy", "conftest"} <= self.names(tmp_path, monkeypatch)


class TestSafeEnv:
    def test_allow_list(self):
        env = scrubbed_env({"PATH": "/p", "HOME": "/h", "LC_ALL": "C", "AWS_SECRET_ACCESS_KEY": "s", "GITHUB_TOKEN": "t"})
        assert env == {"PATH": "/p", "HOME": "/h", "LC_ALL": "C"}

    def test_prefixes_and_passthrough(self):
        env = scrubbed_env({"KIRO_API_KEY": "k", "MY_VAR": "v", "OTHER": "o"}, passthrough=["MY_VAR"], prefixes=("KIRO_",))
        assert env == {"KIRO_API_KEY": "k", "MY_VAR": "v"}

    def test_default_uses_the_process_environment(self, monkeypatch):
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "s")
        monkeypatch.setenv("LANG", "C")
        env = scrubbed_env()
        assert "AWS_SECRET_ACCESS_KEY" not in env and env.get("LANG") == "C"
