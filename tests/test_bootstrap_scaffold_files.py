"""Bootstrap scaffolds only the common project files (no Amazon Q files)."""

import subprocess
from pathlib import Path

import pytest

from thothctl.services.project.bootstrap.bootstrap_service import ProjectBootstrapService

COMMON = {".gitignore", "README.md", ".pre-commit-config.yaml"}


@pytest.fixture
def service():
    return ProjectBootstrapService()


def test_scaffold_check_lists_only_common_files_when_clone_fails(service, monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr(subprocess, "run", fail)
    changes = service._check_scaffold_files(Path("."), "https://example.invalid/t.git", set(), False)
    assert set(changes["new_files"]) == COMMON


def test_scaffold_check_ignores_amazonq_dir_in_template(service, monkeypatch, tmp_path):
    def fake_clone(cmd, **kwargs):
        target = Path(cmd[-1])
        (target / ".amazonq").mkdir(parents=True)
        (target / ".amazonq" / "project.json").write_text("{}")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_clone)
    changes = service._check_scaffold_files(tmp_path, "https://example.invalid/t.git", set(), False)
    assert set(changes["new_files"]) == COMMON


def test_fallback_files_are_written_without_amazonq(service, tmp_path):
    service._create_basic_files(tmp_path, sorted(COMMON))
    assert {p.name for p in tmp_path.iterdir()} == COMMON
    assert "Amazon" not in (tmp_path / "README.md").read_text()
    assert not (tmp_path / ".amazonq").exists()
