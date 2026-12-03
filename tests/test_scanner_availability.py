"""A scanner that is missing or cannot run must never read as a pass."""

import io
import os
import stat
import sys
from unittest.mock import patch

from rich.console import Console

from thothctl.commands.scan.commands.iac import RestoredIaCScanCommand
from thothctl.services.scan.scan_service import ScanService
from thothctl.services.scan.scanners.checkov import CheckovScanner
from thothctl.utils.platform_utils import find_executable


def _fake_tool(directory, name):
    path = directory / name
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class TestFindExecutable:
    def test_finds_tool_next_to_interpreter_when_not_on_path(self, tmp_path, monkeypatch):
        """pipx installs `thothctl[scan]` into its own venv, which is not on PATH."""
        venv_bin = tmp_path / "venv" / "bin"
        venv_bin.mkdir(parents=True)
        tool = _fake_tool(venv_bin, "checkov")
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))
        monkeypatch.setattr(sys, "executable", str(venv_bin / "python"))
        # The real scripts directory can contain a checkov of its own (CI installs one).
        with patch("sysconfig.get_path", return_value=str(empty)):
            assert find_executable("checkov") == str(tool)

    def test_interpreter_directory_wins_over_the_scripts_directory(self, tmp_path, monkeypatch):
        first, second = tmp_path / "first", tmp_path / "second"
        first.mkdir()
        second.mkdir()
        wanted = _fake_tool(first, "checkov")
        _fake_tool(second, "checkov")
        monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
        monkeypatch.setattr(sys, "executable", str(first / "python"))
        with patch("sysconfig.get_path", return_value=str(second)):
            assert find_executable("checkov") == str(wanted)

    def test_prefers_path_over_interpreter_directory(self, tmp_path, monkeypatch):
        on_path = tmp_path / "onpath"
        on_path.mkdir()
        tool = _fake_tool(on_path, "checkov")
        monkeypatch.setenv("PATH", str(on_path))
        assert find_executable("checkov") == str(tool)

    def test_returns_none_when_absent(self, tmp_path, monkeypatch):
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))
        monkeypatch.setattr(sys, "executable", str(empty / "python"))
        with patch("sysconfig.get_path", return_value=str(empty)):
            assert find_executable("definitely-not-installed") is None

    def test_ignores_non_executable_file(self, tmp_path, monkeypatch):
        venv_bin = tmp_path / "bin"
        venv_bin.mkdir()
        (venv_bin / "checkov").write_text("not executable")
        monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
        monkeypatch.setattr(sys, "executable", str(venv_bin / "python"))
        with patch("sysconfig.get_path", return_value=str(tmp_path / "nowhere")):
            assert find_executable("checkov") is None


class TestCheckovCommand:
    def test_command_uses_resolved_path(self):
        with patch(
            "thothctl.services.scan.scanners.checkov.find_executable",
            return_value="/venv/bin/checkov",
        ):
            assert CheckovScanner()._build_command("/dir", {})[0] == "/venv/bin/checkov"

    def test_missing_checkov_error_names_the_extra(self):
        with patch(
            "thothctl.services.scan.scanners.checkov.find_executable", return_value=None
        ):
            result = CheckovScanner().scan("/dir", "/reports")
        assert result["status"] == "FAIL"
        assert 'pip install "thothctl[scan]"' in result["error"]


class TestMissingScannerIsNotAPass:
    def test_scan_service_reports_fail_when_checkov_missing(self, tmp_path):
        (tmp_path / "main.tf").write_text('resource "null_resource" "r" {}')
        with patch(
            "thothctl.services.scan.scan_service.find_executable", return_value=None
        ):
            results = ScanService().execute_scans(
                directory=str(tmp_path),
                reports_dir=str(tmp_path / "Reports"),
                selected_tools=["checkov"],
                options={},
            )
        assert results["checkov"]["status"] == "FAIL"
        assert 'thothctl[scan]' in results["checkov"]["error"]
        assert results["summary"]["total_issues"] == 0

    def _render(self, results):
        buffer = io.StringIO()
        command = RestoredIaCScanCommand()
        command.console = Console(file=buffer, width=120, force_terminal=False)
        command._display_original_results(results)
        return buffer.getvalue()

    def test_display_does_not_claim_success_when_a_tool_failed(self):
        out = self._render(
            {
                "checkov": {"status": "FAIL", "error": "not found"},
                "summary": {"total_issues": 0},
            }
        )
        assert "Scan incomplete" in out
        assert "checkov" in out
        assert "All security checks passed" not in out

    def test_display_still_reports_clean_scan(self):
        out = self._render(
            {
                "checkov": {"status": "COMPLETE", "report_path": "N/A"},
                "summary": {"total_issues": 0},
            }
        )
        assert "All security checks passed successfully" in out
        assert "Scan incomplete" not in out
