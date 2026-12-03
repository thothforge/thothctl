"""Per-environment Helm rendering, kube version handling and Kyverno batching."""

from pathlib import Path

import pytest

from thothctl.services.scan.kubernetes import discover
from thothctl.services.scan.kubernetes.runner import (
    KubernetesOptions,
    KubernetesScanRunner,
    ToolFailure,
    normalize_kube_version,
)
from thothctl.utils.platform_utils import find_executable

FIXTURE = Path(__file__).parent / "fixtures" / "kubernetes" / "helm-envs"


def runner(root: Path, tmp_path: Path, **options) -> KubernetesScanRunner:
    return KubernetesScanRunner(
        discover(str(root)), str(tmp_path / "Reports"), KubernetesOptions.from_dict(options)
    )


@pytest.mark.parametrize(
    "given,expected",
    [(None, None), ("", None), ("1.31", "1.31.0"), ("v1.31", "1.31.0"), ("1.31.2", "1.31.2"), ("1", "1.0.0")],
)
def test_normalize_kube_version(given, expected):
    assert normalize_kube_version(given) == expected


def test_helm_renders_once_per_environment(tmp_path):
    r = runner(FIXTURE, tmp_path)
    chart = r.project.helm_charts[0]
    renderings = r._helm_renderings(chart)
    assert [(label, release, ns) for label, _, release, ns in renderings] == [
        ("dev", "web-dev", "web-dev"),
        ("prod", "web-prod", "web-prod"),
    ]
    # common.yaml first, environment file last so it wins.
    assert [p.name for p in renderings[1][1]] == ["common.yaml", "values.yaml"]


def test_explicit_values_render_chart_once(tmp_path):
    values = FIXTURE / "apps/web/envs/prod/values.yaml"
    r = runner(FIXTURE, tmp_path, values=[str(values)], release_name="x", namespace="y")
    renderings = r._helm_renderings(r.project.helm_charts[0])
    assert len(renderings) == 1 and renderings[0][0] is None
    assert renderings[0][2:] == ("x", "y")


def test_symlinked_values_outside_project_are_ignored(tmp_path):
    project = tmp_path / "project"
    (project / "apps/web").mkdir(parents=True)
    (project / "apps/web/chart").symlink_to(FIXTURE / "apps/web/chart")
    outside = tmp_path / "secret.yaml"
    outside.write_text("replicas: 9\n")
    (project / "apps/web/envs/dev").mkdir(parents=True)
    (project / "apps/web/envs/dev/values.yaml").symlink_to(outside)
    r = runner(project, tmp_path)
    assert r._inside_project(project / "apps/web/envs/dev/values.yaml") is False
    renderings = r._helm_renderings(project / "apps/web/chart")
    assert renderings == [(None, [], "release", "default")]


@pytest.mark.skipif(not find_executable("helm"), reason="helm missing")
def test_environment_values_reach_the_rendered_manifest(tmp_path):
    r = runner(FIXTURE, tmp_path)
    r.prepare()
    rendered = {p.parent.name: p.read_text() for p in r.stage.rglob("manifests.yaml")}
    dev = next(v for k, v in rendered.items() if k.endswith("_dev"))
    prod = next(v for k, v in rendered.items() if k.endswith("_prod"))
    assert 'replicas: "2"' in dev and "tier: \"shared\"" in dev and "namespace: web-dev" in dev
    assert 'replicas: "5"' in prod and 'tier: "gold"' in prod and "namespace: web-prod" in prod


def test_kyverno_batches_split_duplicate_objects(tmp_path):
    root = tmp_path / "p"
    (root / "a").mkdir(parents=True)
    (root / "b").mkdir()
    cm = "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: same\n  namespace: n\n"
    (root / "a/cm.yaml").write_text(cm)
    (root / "b/cm.yaml").write_text(cm)
    (root / "b/other.yaml").write_text(cm.replace("same", "other"))
    r = runner(root, tmp_path)
    r.prepare()
    batches = r._kyverno_batches(r.stage)
    assert len(batches) == 2
    assert sum(len(b) for b in batches) == 3


def test_exec_rejects_empty_output(tmp_path):
    r = runner(FIXTURE, tmp_path)
    r.base.mkdir(parents=True, exist_ok=True)
    with pytest.raises(ToolFailure, match="no output"):
        r._exec(["true"])
    r._exec(["true"], expect_output=False)
