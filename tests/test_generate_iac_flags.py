"""generate iac: --apply writes, failures exit non-zero, and the cause is named (BUG-6, BUG-7)."""

from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from thothctl.commands.generate.commands.iac import cli
from thothctl.services.generate.intent.intent_service import IntentToIaCService as RealService
from thothctl.services.generate.intent.models import GeneratedFile, IntentResult


class FakeService:
    last_apply = None
    result = IntentResult(success=True, files=[GeneratedFile("main.tf", 'resource "x" "y" {}')])
    init_error = None

    def __init__(self, **kwargs):
        if FakeService.init_error:
            raise FakeService.init_error
        payload = SimpleNamespace(
            project_config="", iac_rules="", project_overview="", existing_patterns="",
            org_policies="", total_tokens_estimate=0, project_type="terraform",
        )
        self.context_builder = SimpleNamespace(build_context=lambda d, t: payload)

    def generate(self, **kwargs):
        FakeService.last_apply = kwargs["apply"]
        return FakeService.result


@pytest.fixture(autouse=True)
def fake_service(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "thothctl.services.generate.intent.intent_service.IntentToIaCService", FakeService
    )
    monkeypatch.setattr(
        "thothctl.services.generate.intent.generation_history.save_generation_run",
        lambda **kwargs: None,
    )
    FakeService.last_apply = None
    FakeService.init_error = None
    FakeService.result = IntentResult(
        success=True, files=[GeneratedFile("main.tf", 'resource "x" "y" {}')]
    )
    monkeypatch.chdir(tmp_path)


def run(*args):
    return CliRunner().invoke(cli, ["-i", "an s3 bucket", *args], obj={}, catch_exceptions=False)


def test_default_is_dry_run():
    result = run()
    assert result.exit_code == 0, result.output
    assert FakeService.last_apply is False
    assert "nothing was written" in " ".join(result.output.split()).lower()


def test_apply_alone_writes():
    result = run("--apply")
    assert result.exit_code == 0, result.output
    assert FakeService.last_apply is True


def test_no_dry_run_writes():
    run("--no-dry-run")
    assert FakeService.last_apply is True


def test_generation_failure_exits_nonzero():
    FakeService.result = IntentResult(success=False, error="Generation failed: boom")
    result = run()
    assert result.exit_code == 1
    assert "boom" in result.output


def test_provider_init_failure_exits_nonzero():
    FakeService.init_error = RuntimeError("no provider")
    result = run()
    assert result.exit_code == 1
    assert "no provider" in result.output


def test_provider_failure_cause_is_reported():
    gen = SimpleNamespace(
        explanation="Generation failed: openai package required. Install with: pip install openai",
        raw_response="openai package required. Install with: pip install openai",
    )
    assert RealService._no_files_error(gen).startswith("Generation failed: openai")
    empty = SimpleNamespace(explanation="", raw_response="")
    assert "no files" in RealService._no_files_error(empty)


def test_openai_is_a_declared_dependency():
    import tomllib
    from pathlib import Path

    deps = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["dependencies"]
    assert any(d.startswith("openai") for d in deps)
