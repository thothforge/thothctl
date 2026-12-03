"""Render Helm charts and Kustomize overlays to plain manifests, safely.

Charts and overlays come from the repository under scan, so they are untrusted.
Rendering therefore runs offline, never enables plugins or exec functions, uses a
scrubbed environment, and is bounded in time and output size.
"""

import hashlib
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

import yaml

from ....utils.platform_utils import find_executable
from ....utils.safe_env import scrubbed_env
from .detection import remote_references

logger = logging.getLogger(__name__)

RENDER_TIMEOUT_SECONDS = 60
MAX_RENDER_BYTES = 50 * 1024 * 1024
INSTALL_HINT = "Install it with: thothctl init env --project-type kubernetes"


class RenderError(RuntimeError):
    """A chart or overlay could not be rendered. The message is safe to show the user."""


@dataclass
class RenderResult:
    name: str
    kind: str  # "helm" or "kustomize"
    source: Path
    manifests: Path
    sha256: str


def _slug(root: Path, source: Path) -> str:
    rel = os.path.relpath(source, root)
    return "root" if rel == "." else rel.replace(os.sep, "_")


def _require(tool: str) -> str:
    path = find_executable(tool)
    if not path:
        raise RenderError(f"{tool} not found. {INSTALL_HINT}")
    return path


def _run(cmd: List[str], cwd: Path, env: dict, what: str) -> str:
    try:
        # Arguments are a list and never pass through a shell.
        result = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=RENDER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"{what} timed out after {RENDER_TIMEOUT_SECONDS}s") from exc
    except OSError as exc:
        raise RenderError(f"{what} could not start: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise RenderError(f"{what} failed: {' '.join(detail[:3])[:400]}")
    if len(result.stdout.encode("utf-8", errors="ignore")) > MAX_RENDER_BYTES:
        raise RenderError(f"{what} produced more than {MAX_RENDER_BYTES // (1024 * 1024)} MB")
    return result.stdout


def _write(out_dir: Path, name: str, kind: str, source: Path, text: str) -> RenderResult:
    target_dir = out_dir / name
    target_dir.mkdir(parents=True, exist_ok=True)
    manifests = target_dir / "manifests.yaml"
    manifests.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    (target_dir / "manifests.sha256").write_text(f"{digest}  manifests.yaml\n", encoding="utf-8")
    return RenderResult(name=name, kind=kind, source=source, manifests=manifests, sha256=digest)


def _missing_dependencies(chart_dir: Path) -> List[str]:
    """Chart dependencies that are not vendored under ``charts/``."""
    try:
        chart = yaml.safe_load((chart_dir / "Chart.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise RenderError(f"Chart.yaml is not readable: {exc}") from exc
    dependencies = chart.get("dependencies") or []
    vendored = []
    charts_dir = chart_dir / "charts"
    if charts_dir.is_dir():
        vendored = [p.name for p in charts_dir.iterdir()]
    missing = []
    for dep in dependencies:
        if not isinstance(dep, dict) or not dep.get("name"):
            continue
        names = {str(dep["name"]), str(dep.get("alias") or dep["name"])}
        if not any(v == n or v.startswith(f"{n}-") for v in vendored for n in names):
            missing.append(str(dep["name"]))
    return missing


def render_helm(
    chart_dir: Path,
    root: Path,
    out_dir: Path,
    values: Sequence[Path] = (),
    release: str = "release",
    namespace: str = "default",
    kube_version: Optional[str] = None,
    label: Optional[str] = None,
) -> RenderResult:
    """Run ``helm template`` offline for one chart.

    ``label`` names one rendering of a chart that is rendered more than once, for
    example once per environment.
    """
    helm = _require("helm")
    name = f"helm_{_slug(root, chart_dir)}" + (f"_{label}" if label else "")

    missing = _missing_dependencies(chart_dir)
    if missing:
        raise RenderError(
            f"Chart dependencies are not vendored in charts/: {', '.join(missing)}. "
            f"Run `helm dependency build {chart_dir}` and commit charts/. "
            "ThothCTL does not download dependencies while scanning."
        )

    cmd = [
        helm, "template", release, str(chart_dir),
        "--namespace", namespace,
        "--include-crds",
    ]
    for values_file in values:
        cmd.extend(["--values", str(values_file)])
    if kube_version:
        cmd.extend(["--kube-version", kube_version])

    with tempfile.TemporaryDirectory(prefix="thothctl-helm-") as state:
        env = scrubbed_env()
        # Keep Helm's caches and repo config out of the user's home directory.
        env.update(
            HELM_CACHE_HOME=f"{state}/cache",
            HELM_CONFIG_HOME=f"{state}/config",
            HELM_DATA_HOME=f"{state}/data",
        )
        try:
            text = _run(cmd, root, env, f"helm template {chart_dir.name}")
        except RenderError as exc:
            hint = "" if values else " Hint: this chart may need values. Pass --values <file>."
            raise RenderError(f"{exc}{hint}") from exc
    return _write(out_dir, name, "helm", chart_dir, text)


def render_kustomize(
    directory: Path,
    root: Path,
    out_dir: Path,
    allow_remote_bases: bool = False,
) -> RenderResult:
    """Run ``kustomize build`` for one overlay. Remote bases are refused by default."""
    kustomize = _require("kustomize")
    name = f"kustomize_{_slug(root, directory)}"

    remote = remote_references(directory)
    if remote and not allow_remote_bases:
        raise RenderError(
            f"Kustomization references remote sources ({', '.join(remote[:3])}). "
            "Remote bases are fetched over the network and are refused by default. "
            "Vendor them, or pass --allow-remote-bases if you trust them."
        )

    # No --enable-exec, --enable-alpha-plugins or --enable-helm: those run code
    # from the repository. The default load restrictor stays on.
    text = _run(
        [kustomize, "build", str(directory)],
        root,
        scrubbed_env(),
        f"kustomize build {directory.name}",
    )
    return _write(out_dir, name, "kustomize", directory, text)
