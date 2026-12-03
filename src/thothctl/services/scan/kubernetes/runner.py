"""Run the Kubernetes scan tools against a project and return results in the common shape.

Flow:

1. Stage every manifest into ``<reports>/kubernetes/staging`` (plain manifests under
   ``src/``, rendered Helm and Kustomize output under ``rendered/``). All tools scan
   the same files, so results are comparable and unrelated YAML is never scanned.
2. Run each selected tool and parse its output.
3. Map each finding back to its source file where possible.

A tool that cannot run is reported as ``FAIL`` (selected explicitly) or ``SKIPPED``
(part of the default set). An empty project is ``NO_TARGETS``. Neither is a pass.
"""

import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

import yaml

from ....utils.platform_utils import find_executable
from ....utils.safe_env import scrubbed_env
from ..scanners.opa import OPAScanner
from . import parsers
from .detection import KubernetesProject, _load_documents, classify_document
from .render import INSTALL_HINT, RenderError, RenderResult, render_helm, render_kustomize

logger = logging.getLogger(__name__)

DEFAULT_TOOLS = ("checkov", "kubeconform", "kube-linter", "kyverno", "opa")
K8S_ONLY_TOOLS = ("kubeconform", "kube-linter", "kyverno")
SUPPORTED_TOOLS = DEFAULT_TOOLS + ("trivy",)

TOOL_TIMEOUT_SECONDS = 300


class ToolUnavailable(RuntimeError):
    """The tool, or the policies it needs, is not installed or configured."""


class ToolFailure(RuntimeError):
    """The tool ran but did not produce usable output."""


@dataclass
class KubernetesOptions:
    values: List[Path] = field(default_factory=list)
    release_name: str = "release"
    namespace: str = "default"
    kube_version: Optional[str] = None
    allow_remote_bases: bool = False
    policy_dir: str = "policy"
    schema_locations: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "KubernetesOptions":
        data = data or {}
        return cls(
            values=[Path(v) for v in data.get("values", [])],
            release_name=data.get("release_name") or "release",
            namespace=data.get("namespace") or "default",
            kube_version=data.get("kube_version"),
            allow_remote_bases=bool(data.get("allow_remote_bases", False)),
            policy_dir=data.get("policy_dir") or "policy",
            schema_locations=list(data.get("schema_locations", [])),
        )


def status_result(status: str, message: str = "") -> Dict:
    """A result with no findings for a tool that did not produce a verdict."""
    return {
        "status": status,
        "error": message,
        "report_path": "",
        "report_data": {},
        "issues_count": 0,
        "findings": [],
    }


class KubernetesScanRunner:
    """Scan a ``KubernetesProject`` with the selected tools."""

    def __init__(self, project: KubernetesProject, reports_dir: str, options: KubernetesOptions):
        self.project = project
        self.root = project.root
        self.options = options
        self.base = Path(reports_dir).resolve() / "kubernetes"
        self.stage = self.base / "staging"
        self.render_errors: List[str] = []
        self.renders: List[RenderResult] = []
        self._index: Dict[tuple, str] = {}
        self._tool_functions: Dict[str, Callable[[Path, Path], parsers.ToolOutcome]] = {
            "checkov": self._checkov,
            "trivy": self._trivy,
            "kubeconform": self._kubeconform,
            "kube-linter": self._kube_linter,
            "kyverno": self._kyverno,
            "opa": self._conftest,
        }

    # ── staging ──────────────────────────────────────────────────────────────

    def prepare(self) -> int:
        """Stage manifests and render charts. Returns the number of staged files."""
        if self.stage.exists():
            shutil.rmtree(self.stage)
        (self.stage / "src").mkdir(parents=True)
        (self.stage / "rendered").mkdir()

        for path in self.project.manifest_files:
            target = self.stage / "src" / path.relative_to(self.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)

        render_dir = self.base / "rendered"
        for chart in self.project.helm_charts:
            self._render(
                lambda c=chart: render_helm(
                    c, self.root, render_dir, self.options.values,
                    self.options.release_name, self.options.namespace, self.options.kube_version,
                ),
                chart,
            )
        for overlay in self.project.kustomize_roots:
            self._render(
                lambda o=overlay: render_kustomize(
                    o, self.root, render_dir, self.options.allow_remote_bases
                ),
                overlay,
            )

        for rendered in self.renders:
            target = self.stage / "rendered" / rendered.name / "manifests.yaml"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rendered.manifests, target)

        self._index = self._build_index()
        return sum(1 for p in self.stage.rglob("*") if p.is_file())

    def _render(self, action: Callable[[], RenderResult], source: Path) -> None:
        try:
            self.renders.append(action())
        except RenderError as exc:
            rel = os.path.relpath(source, self.root)
            self.render_errors.append(f"{'project root' if rel == '.' else rel}: {exc}")

    def _build_index(self) -> Dict[tuple, str]:
        """Map ``(kind, name)`` to the file an object came from."""
        index: Dict[tuple, str] = {}
        for path in sorted((self.stage / "src").rglob("*")):
            if not path.is_file():
                continue
            origin = str(path.relative_to(self.stage / "src"))
            for doc in _load_documents(path):
                key = self._object_key(doc)
                if key:
                    index.setdefault(key, origin)
        for rendered in self.renders:
            default_origin = os.path.relpath(rendered.source, self.root)
            text = rendered.manifests.read_text(encoding="utf-8", errors="replace")
            for chunk in re.split(r"^---\s*$", text, flags=re.MULTILINE):
                source = re.search(r"^# Source:\s*(\S+)", chunk, re.MULTILINE)
                try:
                    doc = yaml.safe_load(chunk)
                except yaml.YAMLError:
                    continue
                key = self._object_key(doc)
                if key:
                    index.setdefault(key, source.group(1) if source else default_origin)
        return index

    @staticmethod
    def _object_key(doc: object) -> Optional[tuple]:
        if classify_document(doc) is None:
            return None
        meta = doc.get("metadata")
        name = meta.get("name") if isinstance(meta, dict) else None
        return (doc["kind"], str(name)) if name else None

    # ── running ──────────────────────────────────────────────────────────────

    def run(self, tools: Sequence[str], explicit: bool = True) -> Dict[str, Dict]:
        """Run ``tools`` and return ``{tool: result}``. ``explicit`` is False for the default set."""
        results: Dict[str, Dict] = {}
        staged = self.prepare()

        if self.render_errors:
            results["render"] = status_result("FAIL", "; ".join(self.render_errors))
        if staged == 0:
            if not self.render_errors:
                for tool in tools:
                    results[tool] = status_result("NO_TARGETS", "No Kubernetes manifests found")
            return results

        for tool in tools:
            function = self._tool_functions.get(tool)
            if function is None:
                results[tool] = status_result("NO_TARGETS", f"{tool} does not apply to Kubernetes")
                continue
            out_dir = self.base / tool
            out_dir.mkdir(parents=True, exist_ok=True)
            try:
                outcome = function(self.stage, out_dir)
            except ToolUnavailable as exc:
                results[tool] = status_result("FAIL" if explicit else "SKIPPED", str(exc))
                continue
            except (ToolFailure, parsers.ParseError, subprocess.TimeoutExpired, OSError) as exc:
                results[tool] = status_result("FAIL", f"{tool} failed: {exc}")
                continue
            results[tool] = self._to_result(outcome, out_dir)
        return results

    def _to_result(self, outcome: parsers.ToolOutcome, out_dir: Path) -> Dict:
        findings = [self._locate(f) for f in outcome.findings]
        return {
            "status": "COMPLETE",
            "error": "",
            "report_path": str(out_dir),
            "report_data": {
                "passed_count": outcome.passed,
                "failed_count": outcome.failed,
                "skipped_count": outcome.skipped,
                "error_count": outcome.errors,
                "warning_count": outcome.warnings,
            },
            "detailed_reports": {
                "kubernetes": {
                    "passed": outcome.passed,
                    "failed": outcome.failed,
                    "skipped": outcome.skipped,
                    "error": outcome.errors,
                    "total": outcome.passed + outcome.failed + outcome.skipped + outcome.errors,
                    "report_path": str(out_dir),
                }
            },
            "issues_count": outcome.failed + outcome.errors,
            "findings": findings,
        }

    def _locate(self, finding: Dict) -> Dict:
        """Replace a staging path with the real source file. Drop internal hints."""
        kind, name = finding.pop("_kind", ""), finding.pop("_name", "")
        raw = str(finding.get("file", "")).replace("\\", "/")
        stage = str(self.stage).replace("\\", "/")
        if raw.startswith(stage):
            raw = raw[len(stage):]
        raw = raw.lstrip("/")

        if raw.startswith("src/"):
            finding["file"] = raw[len("src/"):]
        elif raw.startswith("rendered/") or not raw:
            source = self._index.get((kind, name)) if kind and name else None
            finding["file"] = source or (raw or "")
            finding["line"] = 0  # lines refer to the rendered file, not the source
        else:
            finding["file"] = raw
        return finding

    # ── tools ────────────────────────────────────────────────────────────────

    def _executable(self, tool: str) -> str:
        path = find_executable(tool)
        if not path:
            raise ToolUnavailable(f"{tool} not found. {INSTALL_HINT}")
        return path

    def _exec(self, cmd: List[str], ok_codes: Sequence[int] = (0, 1)) -> subprocess.CompletedProcess:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=TOOL_TIMEOUT_SECONDS,
            env=scrubbed_env(),
            cwd=self.base,
        )
        if result.returncode not in ok_codes:
            detail = (result.stderr or result.stdout).strip().splitlines()
            raise ToolFailure(f"exit {result.returncode}: {' '.join(detail[:2])[:300]}")
        return result

    def _save(self, out_dir: Path, name: str, text: str) -> None:
        (out_dir / name).write_text(text, encoding="utf-8")

    def _checkov(self, stage: Path, out_dir: Path) -> parsers.ToolOutcome:
        cmd = [
            self._executable("checkov"), "-d", str(stage),
            "--framework", "kubernetes", "-o", "json", "--quiet",
        ]
        result = self._exec(cmd)
        self._save(out_dir, "results.json", result.stdout)
        return parsers.parse_checkov(result.stdout)

    def _trivy(self, stage: Path, out_dir: Path) -> parsers.ToolOutcome:
        target = out_dir / "results.json"
        cmd = [
            self._executable("trivy"), "config", "--format", "json",
            "--output", str(target), "--quiet", str(stage),
        ]
        self._exec(cmd, ok_codes=(0,))
        return parsers.parse_trivy(target.read_text(encoding="utf-8"))

    def _kubeconform(self, stage: Path, out_dir: Path) -> parsers.ToolOutcome:
        cmd = [
            self._executable("kubeconform"), "-strict", "-summary",
            "-output", "json", "-ignore-missing-schemas",
        ]
        if self.options.kube_version:
            cmd.extend(["-kubernetes-version", self.options.kube_version.lstrip("v")])
        if self.options.schema_locations:
            cmd.extend(["-schema-location", "default"])
            for location in self.options.schema_locations:
                cmd.extend(["-schema-location", location])
        cmd.append(str(stage))
        result = self._exec(cmd)
        self._save(out_dir, "results.json", result.stdout)
        return parsers.parse_kubeconform(result.stdout)

    def _kube_linter(self, stage: Path, out_dir: Path) -> parsers.ToolOutcome:
        cmd = [self._executable("kube-linter"), "lint", str(stage), "--format", "json"]
        result = self._exec(cmd)
        self._save(out_dir, "results.json", result.stdout)
        return parsers.parse_kube_linter(result.stdout)

    def _kubernetes_policy_dir(self) -> Path:
        """The ``kubernetes/`` policy directory. The parent is never used: it also holds
        rules for other formats that would misfire on Kubernetes input."""
        resolved = OPAScanner()._resolve_policy_dir(str(self.root), self.options.policy_dir)
        if not resolved:
            raise ToolUnavailable(
                "No Kubernetes policies found. Pass --policy-dir, or set THOTH_ORG_POLICY "
                "to a policy repository with shared/policy/kubernetes/."
            )
        base = Path(resolved)
        candidate = base / "kubernetes"
        if candidate.is_dir():
            return candidate
        if base.name == "kubernetes":
            return base
        raise ToolUnavailable(f"No kubernetes/ directory under {base}")

    def _conftest(self, stage: Path, out_dir: Path) -> parsers.ToolOutcome:
        conftest = self._executable("conftest")
        policies = self._kubernetes_policy_dir()
        if not any(policies.glob("*.rego")):
            raise ToolUnavailable(f"No .rego files in {policies}")
        OPAScanner()._prepare_data_files(str(policies))
        cmd = [conftest, "test", "--policy", str(policies), "--output", "json", "--no-color", str(stage)]
        result = self._exec(cmd)
        self._save(out_dir, "results.json", result.stdout)
        return parsers.parse_conftest(result.stdout)

    def _kyverno(self, stage: Path, out_dir: Path) -> parsers.ToolOutcome:
        kyverno = self._executable("kyverno")
        policies = self._kubernetes_policy_dir() / "kyverno"
        if not policies.is_dir() or not any(policies.glob("*.y*ml")):
            raise ToolUnavailable(f"No Kyverno policies in {policies}")
        # Kyverno reads only the top level of a directory, so give it one combined file.
        combined = out_dir / "resources.yaml"
        documents = [
            path.read_text(encoding="utf-8", errors="replace").strip()
            for path in sorted(stage.rglob("*"))
            if path.is_file() and path.suffix.lower() in (".yaml", ".yml")
        ]
        combined.write_text("\n---\n".join(d for d in documents if d) + "\n", encoding="utf-8")
        cmd = [
            kyverno, "apply", str(policies), "--resource", str(combined),
            "--policy-report", "--output-format", "json", "--remove-color",
        ]
        result = self._exec(cmd)
        self._save(out_dir, "results.json", result.stdout)
        if not result.stdout.strip():
            # An empty report would read as "nothing wrong". Kyverno found nothing to evaluate.
            raise ToolFailure("kyverno produced no report for the staged manifests")
        return parsers.parse_kyverno(result.stdout)
