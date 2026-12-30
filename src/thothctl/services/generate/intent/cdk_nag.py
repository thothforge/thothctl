"""cdk-nag in the generation loop.

cdk-nag is a CDK Aspect: it runs while ``cdk synth`` builds the app and reports rule
findings as annotations (``[Error at /Stack/Bucket/Resource] AwsSolutions-S1: ...``).
Errors fail the synth. Two things are needed for it to protect generated code:

1. the app must apply a rule pack (checked statically, here), and
2. its findings must reach the self-correction loop (parsed from the synth output).
"""

import os
import re
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from .models import Violation

NAG_MODES = ("required", "warn", "off")
DEFAULT_MODE = "required"

SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".mjs", ".cjs", ".py", ".java", ".cs", ".go"}
SKIP_DIRS = {"node_modules", "cdk.out", ".git", "__pycache__", "dist", "build", "test", "tests"}
MAX_FINDINGS = 40

_PACK = re.compile(
    r"(AwsSolutions|HIPAASecurity|NIST80053R[45]|PCIDSS321|Serverless)Checks"
)
_IMPORT = re.compile(r"cdk[-_]nag")
_RULE_ID = r"[A-Za-z][A-Za-z0-9.]*-[A-Za-z0-9]+"
# Older CDK CLI: [Error at /MyStack/Bucket/Resource] AwsSolutions-S1: The S3 Bucket has ...
_FINDING = re.compile(
    rf"\[(Error|Warning) at ([^\]]*)\]\s+({_RULE_ID}):\s*(.*)"
)
# Current CDK CLI:
#   ERROR AwsSolutions-S1: The S3 Bucket has ... (Construct Annotations)
#      AppStack/Bucket/Resource
#      Rule Construct-Annotations::error-annotation
_CLI_FINDING = re.compile(
    rf"^\s*(ERROR|WARN(?:ING)?)\s+({_RULE_ID}):\s*(.*?)(?:\s*\(Construct Annotations\))?\s*$"
)
_ANNOTATION_RULE = re.compile(r"^\s+Rule\s+\S*::\S*annotation\s*$")
_TRAILERS = {"found errors", "synthesis finished with errors", "synthesis finished with warnings"}


def resolve_mode(value: Optional[str] = None) -> str:
    """How strictly cdk-nag is required, from an explicit value or THOTH_CDK_NAG.

    ``required`` (default): an app without cdk-nag is a HIGH violation.
    ``warn``: it is a MEDIUM violation and findings never block.
    ``off``: the app need not apply cdk-nag (findings are still reported if it does).
    """
    mode = (value or os.environ.get("THOTH_CDK_NAG") or DEFAULT_MODE).strip().lower()
    return mode if mode in NAG_MODES else DEFAULT_MODE


def nag_applied(*directories: Optional[str]) -> bool:
    """True if app code in any directory imports cdk-nag and applies a rule pack."""
    for directory in directories:
        if not directory or not os.path.isdir(directory):
            continue
        for root, dirs, files in os.walk(directory):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                if Path(name).suffix not in SOURCE_SUFFIXES:
                    continue
                try:
                    text = Path(root, name).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if _IMPORT.search(text) and _PACK.search(text):
                    return True
    return False


def missing_violation(mode: str) -> Optional[Violation]:
    """The violation for an app that does not apply cdk-nag, or None when ``off``."""
    if mode == "off":
        return None
    return Violation(
        check_id="CDK_NAG_MISSING",
        severity="HIGH" if mode == "required" else "MEDIUM",
        resource="app",
        message=(
            "cdk-nag is not applied. Add the cdk-nag dependency and, in the app entry "
            "point, Aspects.of(app).add(new AwsSolutionsChecks({ verbose: true }))."
        ),
        tool="cdk-nag",
    )


def parse_findings(text: str) -> Tuple[List[Violation], str]:
    """Split synth output into cdk-nag findings and the remaining text."""
    findings: List[Violation] = []
    rest: List[str] = []
    lines = (text or "").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        old = _FINDING.search(line)
        new = None if old else _CLI_FINDING.match(line)
        if not (old or new):
            rest.append(line)
            index += 1
            continue

        if old:
            level, path, rule_id, message = old.groups()
            index += 1
        else:
            level, rule_id, message = new.groups()
            path = ""
            index += 1
            # The construct path and rule name follow, indented.
            while index < len(lines) and lines[index].startswith((" ", "\t")):
                detail = lines[index].strip()
                if _ANNOTATION_RULE.match(lines[index]):
                    pass
                elif detail and not path:
                    path = detail
                index += 1

        if len(findings) < MAX_FINDINGS:
            findings.append(
                Violation(
                    check_id=rule_id,
                    severity="HIGH" if level.lower() == "error" else "MEDIUM",
                    resource=path.strip(),
                    message=message.strip(),
                    tool="cdk-nag",
                )
            )
    return findings, "\n".join(rest)


def is_boilerplate(text: str) -> bool:
    """True when the remaining synth output is only cdk's summary trailer."""
    meaningful = [
        line.strip()
        for line in (text or "").splitlines()
        if line.strip() and line.strip().lower() not in _TRAILERS
    ]
    return not meaningful


def downgrade(violations: Iterable[Violation], mode: str) -> List[Violation]:
    """In ``warn`` mode findings never block generation."""
    out = []
    for violation in violations:
        if mode == "warn" and violation.severity == "HIGH":
            violation.severity = "MEDIUM"
        out.append(violation)
    return out
