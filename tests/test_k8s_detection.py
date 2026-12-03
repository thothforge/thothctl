"""Detection of Kubernetes-family projects."""

import os
import shutil
from pathlib import Path

import pytest

from thothctl.services.scan.kubernetes.detection import (
    classify_document,
    detect_kubernetes_types,
    discover,
    is_remote_ref,
    remote_references,
)

FIXTURES = Path(__file__).parent / "fixtures" / "kubernetes"


def fixture(name, tmp_path):
    target = tmp_path / name
    shutil.copytree(FIXTURES / name, target)
    return target


@pytest.mark.parametrize(
    "name, expected",
    [
        ("plain-bad", ["kubernetes"]),
        ("plain-good", ["kubernetes"]),
        ("helm-chart", ["helm"]),
        ("kustomize-overlay", ["kustomize"]),
        ("kustomize-remote", ["kustomize"]),
        ("crossplane", ["crossplane"]),
        ("kro", ["kro"]),
        ("argocd", ["gitops"]),
        ("mixed", ["kubernetes"]),
        ("empty", []),
        ("not-kubernetes", []),
    ],
)
def test_fixture_types(name, expected):
    assert detect_kubernetes_types(str(FIXTURES / name)) == expected


class TestClassifyDocument:
    @pytest.mark.parametrize(
        "doc, expected",
        [
            ({"apiVersion": "v1", "kind": "ConfigMap"}, "kubernetes"),
            ({"apiVersion": "apps/v1", "kind": "Deployment"}, "kubernetes"),
            ({"apiVersion": "apiextensions.crossplane.io/v1", "kind": "Composition"}, "crossplane"),
            ({"apiVersion": "pkg.crossplane.io/v1", "kind": "Provider"}, "crossplane"),
            ({"apiVersion": "kro.run/v1alpha1", "kind": "ResourceGraphDefinition"}, "kro"),
            ({"apiVersion": "argoproj.io/v1alpha1", "kind": "Application"}, "gitops"),
            ({"apiVersion": "kustomize.toolkit.fluxcd.io/v1", "kind": "Kustomization"}, "gitops"),
            ({"apiVersion": "helm.toolkit.fluxcd.io/v2", "kind": "HelmRelease"}, "gitops"),
            ({"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization"}, "kustomize"),
        ],
    )
    def test_types(self, doc, expected):
        assert classify_document(doc) == expected

    @pytest.mark.parametrize(
        "doc",
        [
            None,
            "text",
            ["list"],
            {"kind": "Deployment"},  # no apiVersion
            {"apiVersion": "v1"},  # no kind
            {"apiVersion": 1, "kind": "X"},
            {"AWSTemplateFormatVersion": "2010-09-09", "apiVersion": "v1", "kind": "X"},
            {"Resources": {}, "apiVersion": "v1", "kind": "X"},
            {"name": "ci", "on": ["push"]},
        ],
    )
    def test_not_kubernetes(self, doc):
        assert classify_document(doc) is None


class TestDiscover:
    def test_helm_templates_and_values_are_not_manifests(self, tmp_path):
        project = discover(str(fixture("helm-chart", tmp_path)))
        assert project.manifest_files == []
        assert [p.name for p in project.helm_charts] == ["helm-chart"]

    def test_only_overlay_roots_are_rendered(self, tmp_path):
        root = fixture("kustomize-overlay", tmp_path)
        project = discover(str(root))
        assert [p.relative_to(root.resolve()).as_posix() for p in project.kustomize_roots] == [
            "overlays/prod"
        ]
        assert project.manifest_files == []  # base resources arrive through the overlay

    def test_a_lone_base_is_a_root(self, tmp_path):
        base = tmp_path / "base"
        base.mkdir()
        (base / "kustomization.yaml").write_text("resources: [d.yaml]\n")
        (base / "d.yaml").write_text("apiVersion: v1\nkind: ConfigMap\nmetadata: {name: a}\n")
        assert [p.name for p in discover(str(tmp_path)).kustomize_roots] == ["base"]

    def test_vendored_subcharts_are_not_separate_charts(self, tmp_path):
        chart = fixture("helm-chart", tmp_path)
        sub = chart / "charts" / "sub"
        sub.mkdir(parents=True)
        (sub / "Chart.yaml").write_text("apiVersion: v2\nname: sub\nversion: 0.1.0\n")
        assert len(discover(str(chart)).helm_charts) == 1

    def test_excluded_directories_are_skipped(self, tmp_path):
        for name in (".git", "node_modules", "Reports", ".terraform", ".kiro"):
            hidden = tmp_path / name
            hidden.mkdir()
            (hidden / "x.yaml").write_text("apiVersion: v1\nkind: ConfigMap\nmetadata: {name: x}\n")
        assert not discover(str(tmp_path)).found

    def test_symlinked_directories_are_not_followed(self, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "x.yaml").write_text("apiVersion: v1\nkind: ConfigMap\nmetadata: {name: x}\n")
        project = tmp_path / "project"
        project.mkdir()
        os.symlink(outside, project / "link")
        assert not discover(str(project)).found

    def test_unparseable_and_oversized_yaml_are_ignored(self, tmp_path):
        (tmp_path / "broken.yaml").write_text("apiVersion: v1\nkind: [unclosed\n")
        (tmp_path / "huge.yaml").write_text("apiVersion: v1\nkind: X\n" + "# pad\n" * 400_000)
        assert not discover(str(tmp_path)).found

    def test_multi_document_file_with_one_kubernetes_object(self, tmp_path):
        (tmp_path / "m.yaml").write_text("name: x\n---\napiVersion: v1\nkind: ConfigMap\nmetadata: {name: a}\n")
        assert discover(str(tmp_path)).types == ["kubernetes"]

    def test_mixed_repository_reports_only_kubernetes_types(self, tmp_path):
        assert discover(str(fixture("mixed", tmp_path))).types == ["kubernetes"]


class TestRemoteReferences:
    @pytest.mark.parametrize(
        "ref",
        [
            "https://example.com/base.yaml",
            "git@github.com:org/repo.git//base",
            "github.com/org/repo//base?ref=v1",
            "gitlab.com/org/repo//base",
            "git::https://example.com/repo.git",
            "ssh://git@example.com/repo.git",
            "example.com/org/repo.git//path",
        ],
    )
    def test_remote(self, ref):
        assert is_remote_ref(ref)

    @pytest.mark.parametrize("ref", ["../base", "./deployment.yaml", "deployment.yaml", "overlays/prod"])
    def test_local(self, ref):
        assert not is_remote_ref(ref)

    def test_remote_base_is_found_through_an_overlay(self, tmp_path):
        (tmp_path / "base").mkdir()
        (tmp_path / "base" / "kustomization.yaml").write_text("resources:\n  - github.com/o/r//b?ref=v1\n")
        (tmp_path / "overlay").mkdir()
        (tmp_path / "overlay" / "kustomization.yaml").write_text("resources:\n  - ../base\n")
        assert remote_references(tmp_path / "overlay") == ["github.com/o/r//b?ref=v1"]

    def test_reference_cycles_terminate(self, tmp_path):
        for a, b in (("a", "b"), ("b", "a")):
            (tmp_path / a).mkdir()
            (tmp_path / a / "kustomization.yaml").write_text(f"resources:\n  - ../{b}\n")
        assert remote_references(tmp_path / "a") == []
