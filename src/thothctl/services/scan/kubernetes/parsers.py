"""Parse the output of Kubernetes scan tools into one common shape.

Each parser takes the tool's raw output and returns a ``ToolOutcome``. Findings
use the same keys as every other scanner (id, severity, title, resource, file,
line). ``_kind`` and ``_name`` are internal hints used to recover the source
file of an object and are removed before results leave the runner.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")
_CHECK_ID = re.compile(r"\b(K8S-\d{3})\b")


@dataclass
class ToolOutcome:
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    warnings: int = 0
    findings: List[Dict] = field(default_factory=list)


class ParseError(ValueError):
    """The tool produced output that is not in the expected format."""


def extract_json(text: str):
    """Decode the first JSON object or array in ``text``, ignoring any text before it."""
    decoder = json.JSONDecoder()
    for match in re.finditer(r"^[\[{]", text, re.MULTILINE):
        try:
            value, _ = decoder.raw_decode(text[match.start():])
            return value
        except json.JSONDecodeError:
            continue
    raise ParseError("no JSON found in tool output")


def normalize_severity(value: Optional[str], default: str = "MEDIUM") -> str:
    upper = (value or "").strip().upper()
    return upper if upper in SEVERITIES else default


def resource_label(kind: str = "", name: str = "", namespace: str = "") -> str:
    """``Kind/name``, prefixed with the namespace when one is set and is not ``default``."""
    label = "/".join(part for part in (kind, name) if part)
    if namespace and namespace != "default" and label:
        return f"{namespace}/{label}"
    return label


def _finding(
    id_: str,
    severity: str,
    title: str,
    kind: str = "",
    name: str = "",
    namespace: str = "",
    file: str = "",
    line: int = 0,
) -> Dict:
    return {
        "id": id_,
        "severity": severity,
        "title": title,
        "resource": resource_label(kind, name, namespace),
        "file": file,
        "line": line or 0,
        "_kind": kind,
        "_name": name,
    }


def parse_checkov(text: str) -> ToolOutcome:
    """Checkov ``-o json`` for the kubernetes framework."""
    data = extract_json(text)
    if isinstance(data, list):  # one entry per framework
        data = next((d for d in data if d.get("check_type") == "kubernetes"), data[0] if data else {})
    results = data.get("results", {})
    summary = data.get("summary", {})
    outcome = ToolOutcome(
        passed=int(summary.get("passed", len(results.get("passed_checks", [])))),
        failed=int(summary.get("failed", len(results.get("failed_checks", [])))),
        skipped=int(summary.get("skipped", len(results.get("skipped_checks", [])))),
        errors=int(summary.get("parsing_errors", 0)),
    )
    for check in results.get("failed_checks", []):
        parts = str(check.get("resource", "")).split(".", 2)
        kind = name = namespace = ""
        if len(parts) == 3:
            kind, namespace, name = parts
        elif len(parts) == 2:
            kind, name = parts
        lines = check.get("file_line_range") or [0]
        outcome.findings.append(
            _finding(
                str(check.get("check_id", "")),
                normalize_severity(check.get("severity")),
                str(check.get("check_name", "")),
                kind, name, namespace,
                file=str(check.get("file_path", "")),
                line=lines[0],
            )
        )
    return outcome


def _split_resource(value: str):
    """Split ``Kind/name`` or ``Kind.name`` into its parts. Unknown shapes give two empty strings."""
    match = re.match(r"^([A-Za-z]+)[/.](.+)$", value)
    return (match.group(1), match.group(2)) if match else ("", "")


def parse_trivy(text: str) -> ToolOutcome:
    """Trivy ``config --format json``."""
    data = extract_json(text)
    outcome = ToolOutcome()
    for result in data.get("Results") or []:
        summary = result.get("MisconfSummary") or {}
        outcome.passed += summary.get("Successes", 0)
        outcome.failed += summary.get("Failures", 0)
        for misconf in result.get("Misconfigurations") or []:
            if misconf.get("Status") == "PASS":
                continue
            cause = misconf.get("CauseMetadata") or {}
            kind, name = _split_resource(str(cause.get("Resource", "")))
            if not kind:  # Kubernetes results name the object in the message
                named = re.search(r"of ([A-Z][A-Za-z]+) '([^']+)'", str(misconf.get("Message", "")))
                kind, name = (named.group(1), named.group(2)) if named else ("", "")
            outcome.findings.append(
                _finding(
                    str(misconf.get("AVDID") or misconf.get("ID", "")),
                    normalize_severity(misconf.get("Severity")),
                    str(misconf.get("Title", "")),
                    kind, name,
                    file=str(result.get("Target", "")),
                    line=cause.get("StartLine", 0),
                )
            )
    return outcome


def parse_kubeconform(text: str) -> ToolOutcome:
    """kubeconform ``-output json -summary``. Invalid and error resources are findings."""
    data = extract_json(text)
    summary = data.get("summary", {})
    outcome = ToolOutcome(
        passed=int(summary.get("valid", 0)),
        failed=int(summary.get("invalid", 0)),
        errors=int(summary.get("errors", 0)),
        skipped=int(summary.get("skipped", 0)),
    )
    for item in data.get("resources", []):
        status = item.get("status", "")
        if status not in ("statusInvalid", "statusError"):
            continue
        outcome.findings.append(
            _finding(
                "kubeconform-invalid" if status == "statusInvalid" else "kubeconform-error",
                "HIGH",
                str(item.get("msg", "")) or "Resource does not match its schema",
                str(item.get("kind", "")),
                str(item.get("name", "")),
                file=str(item.get("filename", "")),
            )
        )
    return outcome


def parse_kube_linter(text: str) -> ToolOutcome:
    """kube-linter ``lint --format json``."""
    data = extract_json(text)
    reports = data.get("Reports") or []
    checks = data.get("Checks") or []
    failing_checks = {r.get("Check") for r in reports}
    outcome = ToolOutcome(
        failed=len(reports),
        passed=max(len(checks) - len(failing_checks), 0),
    )
    for report in reports:
        obj = (report.get("Object") or {})
        k8s = obj.get("K8sObject") or {}
        gvk = k8s.get("GroupVersionKind") or {}
        message = (report.get("Diagnostic") or {}).get("Message", "")
        outcome.findings.append(
            _finding(
                str(report.get("Check", "")),
                "MEDIUM",
                message or str(report.get("Remediation", "")),
                str(gvk.get("Kind", "")),
                str(k8s.get("Name", "")),
                str(k8s.get("Namespace", "")),
                file=str((obj.get("Metadata") or {}).get("FilePath", "")),
            )
        )
    return outcome


def parse_conftest(text: str) -> ToolOutcome:
    """conftest ``--output json``. Failures are findings. Warnings are reported but do not fail."""
    data = extract_json(text)
    outcome = ToolOutcome()
    for entry in data if isinstance(data, list) else [data]:
        outcome.passed += int(entry.get("successes", 0))
        for kind_key, severity in (("failures", "HIGH"), ("warnings", "LOW")):
            for item in entry.get(kind_key) or []:
                message = str(item.get("msg", ""))
                match = _CHECK_ID.search(message)
                resource = re.search(r"\b([A-Z][A-Za-z]+)/([\w.\-]+)", message)
                outcome.findings.append(
                    _finding(
                        match.group(1) if match else "policy",
                        severity,
                        message,
                        resource.group(1) if resource else "",
                        resource.group(2) if resource else "",
                        file=str(entry.get("filename", "")),
                    )
                )
                if kind_key == "failures":
                    outcome.failed += 1
                else:
                    outcome.warnings += 1
    return outcome


def parse_kyverno(text: str) -> ToolOutcome:
    """Kyverno CLI ``apply --policy-report --output-format json``.

    The CLI reports a ``Warn`` validation action as ``fail``, so the policy's
    ``severity`` annotation decides: ``low`` and ``info`` results are warnings and do
    not fail the gate, the same as warning rules in the Rego policies.
    """
    data = extract_json(text)
    outcome = ToolOutcome()
    for result in data.get("results") or []:
        status = result.get("result")
        severity = normalize_severity(result.get("severity"), default="MEDIUM")
        if status == "pass":
            outcome.passed += 1
            continue
        if status == "skip":
            outcome.skipped += 1
            continue
        if status == "error":
            outcome.errors += 1
        elif status == "warn" or severity in ("LOW", "INFO"):
            outcome.warnings += 1
            severity = "LOW"
        else:
            outcome.failed += 1
        message = str(result.get("message", ""))
        match = _CHECK_ID.search(message)
        for res in result.get("resources") or [{}]:
            outcome.findings.append(
                _finding(
                    match.group(1) if match else str(result.get("policy", "")),
                    severity,
                    message or str(result.get("policy", "")),
                    str(res.get("kind", "")),
                    str(res.get("name", "")),
                    str(res.get("namespace", "")),
                )
            )
    return outcome
