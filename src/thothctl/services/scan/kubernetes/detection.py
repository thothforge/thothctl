"""Detect Kubernetes-family projects: manifests, Helm, Kustomize, Crossplane, kro, GitOps.

Detection works from file contents, not names alone, so values files, Helm
templates, CloudFormation templates and other YAML are not mistaken for
Kubernetes manifests.
"""

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

import yaml

logger = logging.getLogger(__name__)

K8S_TYPES = ("kubernetes", "helm", "kustomize", "crossplane", "kro", "gitops")

KUSTOMIZATION_NAMES = {"kustomization.yaml", "kustomization.yml", "Kustomization"}
YAML_SUFFIXES = {".yaml", ".yml"}
MAX_YAML_BYTES = 2_000_000

EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", ".terraform", ".terragrunt-cache", "node_modules",
    ".venv", "venv", "__pycache__", "Reports", "cdk.out", ".thothctl",
    # AI and IDE agent directories
    ".amazonq", ".kiro", ".claude", ".cursor", ".copilot", ".vscode", ".idea",
    ".devcontainer", ".github", ".gitlab",
}
# Inside a Helm chart these hold Go templates, vendored dependencies or CRDs that
# `helm template --include-crds` already renders.
HELM_SKIPPED_DIRS = {"templates", "charts", "crds"}

_REMOTE_REF = re.compile(
    r"^(https?://|ssh://|git@|git::|github\.com[/:]|gitlab\.com[/:]|bitbucket\.org[/:]|\S+\.git(//|\?|$))"
)
_OBJECT_HINT = re.compile(r"^\s*apiVersion\s*:", re.MULTILINE)


@dataclass
class KubernetesProject:
    """What was found under a directory."""

    root: Path
    types: List[str] = field(default_factory=list)
    helm_charts: List[Path] = field(default_factory=list)
    kustomize_roots: List[Path] = field(default_factory=list)
    manifest_files: List[Path] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return bool(self.types)


def is_remote_ref(value: str) -> bool:
    """True for a Kustomize resource reference that is fetched over the network."""
    return bool(_REMOTE_REF.match(str(value).strip()))


def classify_document(doc: object) -> Optional[str]:
    """Return the project type a YAML document belongs to, or None if it is not a Kubernetes object."""
    if not isinstance(doc, dict):
        return None
    api_version, kind = doc.get("apiVersion"), doc.get("kind")
    if not isinstance(api_version, str) or not isinstance(kind, str):
        return None
    # CloudFormation templates are not Kubernetes objects.
    if "AWSTemplateFormatVersion" in doc or "Resources" in doc:
        return None

    group = api_version.split("/", 1)[0] if "/" in api_version else ""
    if api_version.startswith("kustomize.config.k8s.io/") and kind in (
        "Kustomization",
        "Component",
    ):
        return "kustomize"
    if group.endswith("crossplane.io"):
        return "crossplane"
    if group == "kro.run":
        return "kro"
    if group == "argoproj.io" or group.endswith(".toolkit.fluxcd.io"):
        return "gitops"
    return "kubernetes"


def _load_documents(path: Path) -> List[object]:
    """Parse a YAML file into documents. Unparseable or oversized files give []."""
    try:
        if path.stat().st_size > MAX_YAML_BYTES:
            return []
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    if not _OBJECT_HINT.search(text):
        return []
    try:
        return [d for d in yaml.safe_load_all(text) if d is not None]
    except yaml.YAMLError:
        return []


def _kustomization_refs(kustomization: Path) -> List[str]:
    """Entries that a kustomization lists under resources, bases and components."""
    refs: List[str] = []
    for doc in _load_documents(kustomization) or [_safe_load(kustomization)]:
        if not isinstance(doc, dict):
            continue
        for key in ("resources", "bases", "components"):
            value = doc.get(key)
            if isinstance(value, list):
                refs.extend(str(v) for v in value if isinstance(v, (str, os.PathLike)))
    return refs


def _safe_load(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError):
        return None


def kustomization_file(directory: Path) -> Optional[Path]:
    for name in KUSTOMIZATION_NAMES:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def remote_references(directory: Path, _seen: Optional[Set[Path]] = None) -> List[str]:
    """Remote references reachable from the kustomization in ``directory``."""
    seen = _seen if _seen is not None else set()
    directory = directory.resolve()
    if directory in seen:
        return []
    seen.add(directory)
    kfile = kustomization_file(directory)
    if kfile is None:
        return []
    remote: List[str] = []
    for ref in _kustomization_refs(kfile):
        if is_remote_ref(ref):
            remote.append(ref)
            continue
        child = (directory / ref).resolve()
        if child.is_dir():
            remote.extend(remote_references(child, seen))
    return remote


def _kustomize_roots(kustomize_dirs: List[Path]) -> List[Path]:
    """Kustomize directories that no other kustomization references (overlays, not bases)."""
    resolved = {d.resolve(): d for d in kustomize_dirs}
    referenced: Set[Path] = set()
    for directory in resolved:
        kfile = kustomization_file(directory)
        if kfile is None:
            continue
        for ref in _kustomization_refs(kfile):
            if is_remote_ref(ref):
                continue
            child = (directory / ref).resolve()
            if child in resolved:
                referenced.add(child)
    roots = [path for resolved_path, path in resolved.items() if resolved_path not in referenced]
    return sorted(roots) or sorted(kustomize_dirs)


def discover(directory: str, excluded: Iterable[str] = ()) -> KubernetesProject:
    """Walk ``directory`` and report Kubernetes content."""
    root = Path(directory).resolve()
    project = KubernetesProject(root=root)
    skip = EXCLUDED_DIRS | set(excluded)
    types: Set[str] = set()
    chart_dirs: List[Path] = []
    kustomize_dirs: List[Path] = []

    for current, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(current)
        dirnames[:] = sorted(
            d for d in dirnames if d not in skip and not (here / d).is_symlink()
        )

        in_chart = any(here == c or c in here.parents for c in chart_dirs)
        in_kustomize = any(here == k or k in here.parents for k in kustomize_dirs)

        if "Chart.yaml" in filenames and not in_chart:
            chart_dirs.append(here)
            project.helm_charts.append(here)
            types.add("helm")
            dirnames[:] = [d for d in dirnames if d not in HELM_SKIPPED_DIRS]
            in_chart = True
        elif in_chart:
            dirnames[:] = [d for d in dirnames if d not in HELM_SKIPPED_DIRS]

        if any(name in filenames for name in KUSTOMIZATION_NAMES):
            kustomize_dirs.append(here)
            types.add("kustomize")
            in_kustomize = True

        if in_chart:
            continue  # values.yaml and friends are not manifests

        for name in sorted(filenames):
            path = here / name
            if path.suffix.lower() not in YAML_SUFFIXES and name not in KUSTOMIZATION_NAMES:
                continue
            if name in KUSTOMIZATION_NAMES:
                continue
            documents = _load_documents(path)
            doc_types = {classify_document(d) for d in documents} - {None}
            if not doc_types:
                continue
            if in_kustomize:
                # Resources of a kustomization are scanned through its rendered output.
                types.update(t for t in doc_types if t not in ("kustomize", "kubernetes"))
                continue
            types.update(t for t in doc_types if t != "kustomize")
            if doc_types - {"kustomize"}:
                project.manifest_files.append(path)

    project.kustomize_roots = _kustomize_roots(kustomize_dirs)
    project.types = [t for t in K8S_TYPES if t in types]
    return project


def detect_kubernetes_types(directory: str) -> List[str]:
    """Kubernetes-family project types found in ``directory``, in a stable order."""
    try:
        return discover(directory).types
    except OSError as exc:  # unreadable tree must not break callers that only list tools
        logger.debug("Kubernetes detection failed for %s: %s", directory, exc)
        return []


def object_sources(root: Path) -> Dict[tuple, str]:
    """Map ``(kind, name)`` of each plain manifest object to its file, relative to ``root``."""
    mapping: Dict[tuple, str] = {}
    for path in discover(str(root)).manifest_files:
        for doc in _load_documents(path):
            if classify_document(doc) is None:
                continue
            meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
            name = meta.get("name") if isinstance(meta, dict) else None
            if name:
                mapping.setdefault((doc["kind"], str(name)), str(path.relative_to(root)))
    return mapping
