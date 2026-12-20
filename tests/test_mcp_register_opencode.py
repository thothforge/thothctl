"""Tests for `thothctl mcp register --client opencode`."""

import json

from click.testing import CliRunner

from thothctl.commands.mcp.commands.register import cli


def _run(tmp_path, monkeypatch, *args):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    return CliRunner().invoke(cli, ["--client", "opencode", *args])


def test_workspace_creates_opencode_json(tmp_path, monkeypatch):
    result = _run(tmp_path, monkeypatch, "--scope", "workspace")
    assert result.exit_code == 0, result.output
    data = json.loads((tmp_path / "opencode.json").read_text())
    assert data["mcp"]["thothctl"] == {
        "type": "local",
        "command": ["thothctl", "mcp", "server", "--stdio"],
        "enabled": True,
    }


def test_global_uses_xdg_and_preserves_existing(tmp_path, monkeypatch):
    cfg = tmp_path / "xdg" / "opencode" / "opencode.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"theme": "dark", "mcp": {"other": {"type": "local"}}}))
    result = _run(tmp_path, monkeypatch, "--scope", "global")
    assert result.exit_code == 0, result.output
    data = json.loads(cfg.read_text())
    assert data["theme"] == "dark"
    assert "other" in data["mcp"] and "thothctl" in data["mcp"]


def test_jsonc_is_not_rewritten(tmp_path, monkeypatch):
    jsonc = tmp_path / "opencode.jsonc"
    jsonc.write_text("// comment\n{}")
    _run(tmp_path, monkeypatch, "--scope", "workspace")
    assert jsonc.read_text() == "// comment\n{}"
    assert not (tmp_path / "opencode.json").exists()
