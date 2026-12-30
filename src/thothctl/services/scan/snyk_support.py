"""Snyk IaC support: token lookup, CLI invocation and result parsing (R1.13).

Snyk is a hosted service. ``snyk iac test`` uploads the IaC it scans to Snyk's API,
so it is off by default and only runs when ``-t snyk`` is requested.

Token lookup order:

1. ``SNYK_TOKEN`` environment variable.
2. The ``snyk`` credential of a space (``~/.thothcf/spaces/<space>/credentials/snyk.enc``),
   saved with ``thothctl scan snyk-token``. The decryption password comes from
   ``THOTH_SPACE_PASSWORD``. Without it, an interactive terminal is prompted and a
   non-interactive run (CI) gets no token instead of hanging.

Exit codes of ``snyk iac test``: 0 no issues, 1 issues found, 2 failure, 3 no supported files.
"""

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ...utils.safe_env import scrubbed_env

SNYK_CREDENTIAL_TYPE = "snyk"
SNYK_TIMEOUT_SECONDS = 600
INSTALL_HINT = "Install it with `thothctl init env` (tool: snyk) or see https://docs.snyk.io/snyk-cli/install-or-update-the-snyk-cli"
TOKEN_HINT = (
    "Set SNYK_TOKEN, or save a token for a space with `thothctl scan snyk-token --space <name>`."
)
SEVERITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
_QUOTA = re.compile(r"limit reached|quota|too many requests|rate limit|\b429\b", re.I)
_AUTH = re.compile(r"authentication|unauthori[sz]ed|invalid.*token|\b401\b|\b403\b", re.I)


@dataclass
class SnykParsed:
    findings: List[Dict] = field(default_factory=list)
    files_clean: int = 0
    ignored: int = 0
    error: str = ""


@dataclass
class SnykRun:
    """Outcome of one ``snyk iac test`` run."""

    status: str  # COMPLETE, SKIPPED, NO_TARGETS, FAIL
    message: str = ""
    parsed: SnykParsed = field(default_factory=SnykParsed)
    raw_json: str = ""


def resolve_token(space: Optional[str] = None) -> Optional[str]:
    """Return the Snyk token from the environment or a space, or None."""
    token = os.environ.get("SNYK_TOKEN", "").strip()
    if token:
        return token

    if space is None:
        try:
            from ...common.common import get_active_space

            space = get_active_space()
        except Exception:
            space = None
    if not space:
        return None

    creds_file = (
        Path.home() / ".thothcf" / "spaces" / space / "credentials"
        / f"{SNYK_CREDENTIAL_TYPE}.enc"
    )
    if not creds_file.is_file():
        return None

    password = os.environ.get("THOTH_SPACE_PASSWORD")
    if password is None and not sys.stdin.isatty():
        return None  # never block a pipeline on a password prompt

    try:
        from ...utils.crypto import load_credentials

        creds = load_credentials(space, SNYK_CREDENTIAL_TYPE, password)
    except (FileNotFoundError, ValueError, OSError):
        return None
    value = str(creds.get("token", "")).strip()
    return value or None


def snyk_environment(token: str) -> Dict[str, str]:
    """Minimal environment for the Snyk process, with the token and org settings."""
    env = scrubbed_env(passthrough=("SNYK_CFG_ORG", "SNYK_API", "SNYK_CFG_API"))
    env["SNYK_TOKEN"] = token
    env["SNYK_DISABLE_ANALYTICS"] = "1"
    return env


def _severity(value: object) -> str:
    text = str(value or "").upper()
    return text if text in SEVERITIES else "MEDIUM"


def _entries(data: object) -> List[Dict]:
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    return [data] if isinstance(data, dict) else []


def parse_snyk_json(text: str, severity_floor: Optional[str] = None) -> SnykParsed:
    """Parse ``snyk iac test --json``: one object, or a list with one object per file."""
    parsed = SnykParsed()
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        parsed.error = f"Snyk produced invalid JSON: {exc}"
        return parsed

    order = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    floor = order.index(severity_floor.upper()) if severity_floor and severity_floor.upper() in order else 0

    for entry in _entries(data):
        if entry.get("error") and "infrastructureAsCodeIssues" not in entry:
            parsed.error = str(entry.get("error"))
            continue
        target = str(entry.get("targetFile") or entry.get("path") or "")
        issues = entry.get("infrastructureAsCodeIssues") or []
        kept = 0
        for issue in issues:
            if issue.get("isIgnored"):
                parsed.ignored += 1
                continue
            severity = _severity(issue.get("severity"))
            if order.index(severity) < floor:
                continue
            kept += 1
            path = issue.get("cloudConfigPath") or []
            line = issue.get("lineNumber")
            parsed.findings.append(
                {
                    "id": str(issue.get("id", "snyk")),
                    "severity": severity,
                    "title": str(issue.get("title", "")),
                    "resource": ".".join(str(p) for p in path),
                    "file": target,
                    "line": line if isinstance(line, int) and line > 0 else 0,
                }
            )
        if kept == 0:
            parsed.files_clean += 1
    return parsed


def classify_failure(text: str) -> str:
    """SKIPPED for quota or rate limits (no verdict), FAIL for everything else."""
    return "SKIPPED" if _QUOTA.search(text or "") else "FAIL"


def run_snyk(
    snyk: str,
    target: str,
    token: str,
    severity_threshold: Optional[str] = None,
    extra_args: Optional[List[str]] = None,
    timeout: int = SNYK_TIMEOUT_SECONDS,
) -> SnykRun:
    """Run ``snyk iac test --json`` on ``target`` and classify the result."""
    cmd = [snyk, "iac", "test", "--json"]
    if severity_threshold:
        cmd.append(f"--severity-threshold={severity_threshold.lower()}")
    cmd.extend(extra_args or [])
    cmd.append(str(target))

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=snyk_environment(token),
            cwd=str(Path(target).parent if Path(target).is_file() else target),
        )
    except subprocess.TimeoutExpired:
        return SnykRun("FAIL", f"snyk timed out after {timeout}s")
    except OSError as exc:
        return SnykRun("FAIL", f"could not run snyk: {exc}")

    stdout = result.stdout or ""
    detail = (result.stderr or stdout).strip()

    if result.returncode == 3:
        return SnykRun("NO_TARGETS", "Snyk found no supported IaC files", raw_json=stdout)

    if result.returncode in (0, 1):
        parsed = parse_snyk_json(stdout, None)
        if parsed.error:
            return SnykRun(classify_failure(parsed.error), parsed.error, parsed, stdout)
        # Exit code 1 with no parsable issues would be an unexplained failure: do not pass it.
        if result.returncode == 1 and not parsed.findings and not parsed.ignored:
            return SnykRun("FAIL", "snyk reported issues but none could be parsed", parsed, stdout)
        return SnykRun("COMPLETE", "", parsed, stdout)

    # Exit 2 and anything else: read the error message Snyk put in the JSON, if any.
    message = detail
    try:
        for entry in _entries(json.loads(stdout)):
            if entry.get("error"):
                message = str(entry["error"])
                break
    except (json.JSONDecodeError, TypeError):
        pass
    message = (message or f"snyk exited with code {result.returncode}").splitlines()[0][:300]
    status = classify_failure(message)
    if status == "FAIL" and _AUTH.search(message):
        message = f"{message}. {TOKEN_HINT}"
    return SnykRun(status, message, raw_json=stdout)
