"""Snyk IaC scanner (optional, hosted service).

Runs ``snyk iac test`` for Terraform, CloudFormation and Kubernetes files. Snyk
uploads the scanned IaC to its API, so this scanner never runs unless it is
requested with ``-t snyk``. A missing quota, token or network is reported as
SKIPPED or FAIL, never as a pass.
"""

import html
import logging
import os
from datetime import datetime
from typing import Dict, Optional

from ....core.cli_ui import ScannerUI
from ....utils.platform_utils import find_executable
from ..snyk_support import (
    INSTALL_HINT,
    TOKEN_HINT,
    resolve_token,
    run_snyk,
)
from .scanners import ScannerPort


class SnykScanner(ScannerPort):
    """Snyk IaC scanner."""

    def __init__(self):
        self.ui = ScannerUI("Snyk")
        self.logger = logging.getLogger(__name__)

    @staticmethod
    def _result(status: str, message: str = "") -> Dict:
        return {
            "status": status,
            "error": message,
            "report_path": "",
            "report_data": {},
            "issues_count": 0,
            "findings": [],
        }

    def scan(
        self,
        directory: str,
        reports_dir: str,
        options: Optional[Dict] = None,
        tftool: str = "tofu",
    ) -> Dict[str, str]:
        options = options or {}
        snyk = find_executable("snyk")
        if not snyk:
            message = f"snyk not found. {INSTALL_HINT}"
            self.ui.show_error(message)
            return self._result("FAIL", message)

        token = resolve_token(options.get("_space"))
        if not token:
            self.ui.show_error(f"No Snyk token. {TOKEN_HINT}")
            return self._result("FAIL", f"No Snyk token. {TOKEN_HINT}")

        abs_dir = os.path.abspath(directory)
        self.ui.show_info(
            "Snyk is a hosted service: the IaC in this directory is sent to Snyk for analysis."
        )
        run = run_snyk(
            snyk,
            abs_dir,
            token,
            severity_threshold=options.get("snyk_severity_threshold"),
        )

        if run.status != "COMPLETE":
            # SKIPPED (quota) and NO_TARGETS are not a pass. The CLI reports them as such.
            (self.ui.show_warning if run.status in ("SKIPPED", "NO_TARGETS") else self.ui.show_error)(
                run.message
            )
            return self._result(run.status, run.message)

        report_dir = os.path.join(os.path.abspath(reports_dir), "snyk")
        os.makedirs(report_dir, exist_ok=True)
        json_path = os.path.join(report_dir, "snyk-results.json")
        with open(json_path, "w", encoding="utf-8") as handle:
            handle.write(run.raw_json)

        parsed = run.parsed
        failed = len(parsed.findings)
        report_data = {
            "passed_count": parsed.files_clean,
            "failed_count": failed,
            "skipped_count": parsed.ignored,
            "error_count": 0,
            "warning_count": 0,
        }
        self._write_html(report_dir, report_data, parsed.findings)
        self.ui.show_success(f"Snyk scan completed: {failed} issues")
        return {
            "status": "COMPLETE",
            "error": "",
            "report_path": report_dir,
            "report_data": report_data,
            "issues_count": failed,
            "findings": parsed.findings,
        }

    @staticmethod
    def _write_html(report_dir: str, report_data: Dict, findings: list) -> None:
        html_dir = os.path.join(report_dir, "html_reports")
        os.makedirs(html_dir, exist_ok=True)
        esc = lambda value: html.escape(str(value))  # noqa: E731
        rows = "".join(
            f'<tr><td><span class="sev {esc(f.get("severity", "")).lower()}">{esc(f.get("severity", ""))}</span></td>'
            f'<td><code>{esc(f.get("id", ""))}</code></td><td>{esc(f.get("title", ""))}</td>'
            f'<td>{esc(f.get("file", ""))}:{esc(f.get("line", 0))}</td><td>{esc(f.get("resource", ""))}</td></tr>'
            for f in findings
        )
        failed = report_data["failed_count"]
        body = (
            "<table><thead><tr><th>Severity</th><th>Rule</th><th>Title</th><th>File</th>"
            f"<th>Resource</th></tr></thead><tbody>{rows}</tbody></table>"
            if findings
            else '<p style="color:#10b981;font-weight:600">No issues found</p>'
        )
        page = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Snyk IaC Scan Results</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;padding:20px;background:#f3f4f6;color:#111827}}
.container{{max-width:1100px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden}}
.header{{background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;padding:24px}}
.content{{padding:24px}} table{{width:100%;border-collapse:collapse;font-size:.83rem}}
th{{background:#f3f4f6;padding:10px;text-align:left;font-size:.75rem;text-transform:uppercase;color:#6b7280}}
td{{padding:8px 10px;border-top:1px solid #e5e7eb}}
.sev{{padding:2px 8px;border-radius:10px;font-size:.7rem;font-weight:600}}
.sev.critical,.sev.high{{background:#fef2f2;color:#dc2626}} .sev.medium{{background:#fffbeb;color:#b45309}}
.sev.low{{background:#fefce8;color:#92400e}} code{{background:#f3f4f6;padding:2px 4px;border-radius:3px}}
.footer{{padding:16px;background:#f9fafb;font-size:.75rem;color:#9ca3af;text-align:center}}
</style></head><body><div class="container">
<div class="header"><h1>Security Scan Results (Snyk IaC)</h1>
<p>Scanned {datetime.now().strftime("%Y-%m-%d %H:%M")}: {failed} issues, {report_data["passed_count"]} files without issues, {report_data["skipped_count"]} ignored</p></div>
<div class="content">{body}</div>
<div class="footer">Generated by ThothCTL</div></div></body></html>"""
        with open(os.path.join(html_dir, "index.html"), "w", encoding="utf-8") as handle:
            handle.write(page)
