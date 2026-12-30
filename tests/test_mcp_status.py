"""`mcp status` verifies client registrations from their config files (BUG-5)."""

import json

import pytest
from click.testing import CliRunner

from thothctl.commands.mcp.commands.status import cli, find_registration


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr("requests.get", _no_server)


def _no_server(*args, **kwargs):
    import requests

    raise requests.exceptions.ConnectionError()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_no_registration_and_no_q_does_not_fail(tmp_path):
    result = CliRunner().invoke(cli, ["--port", "9"])
    assert result.exit_code == 0, result.output
    assert "not registered" in result.output


def test_kiro_workspace_registration_found(tmp_path):
    write(tmp_path / ".kiro/settings/mcp.json", {"mcpServers": {"thothctl": {}}})
    found, _ = find_registration("kiro", "thothctl", str(tmp_path))
    assert [scope for scope, _ in found] == ["workspace"]


def test_opencode_registration_found(tmp_path):
    write(tmp_path / "opencode.json", {"mcp": {"thothctl": {"type": "local"}}})
    found, _ = find_registration("opencode", "thothctl", str(tmp_path))
    assert [scope for scope, _ in found] == ["workspace"]


def test_other_server_name_is_not_a_match(tmp_path):
    write(tmp_path / "opencode.json", {"mcp": {"other": {}}})
    assert find_registration("opencode", "thothctl", str(tmp_path))[0] == []


def test_client_flag_exits_one_when_missing():
    result = CliRunner().invoke(cli, ["--client", "kiro", "--port", "9"])
    assert result.exit_code == 1


def test_client_flag_exits_zero_when_registered(tmp_path):
    write(tmp_path / ".kiro/settings/mcp.json", {"mcpServers": {"thothctl": {}}})
    result = CliRunner().invoke(cli, ["--client", "kiro", "--port", "9"])
    assert result.exit_code == 0, result.output
    assert "registered" in result.output


def test_amazonq_is_no_longer_a_client():
    result = CliRunner().invoke(cli, ["--client", "amazonq", "--port", "9"])
    assert result.exit_code == 2  # click rejects the choice
    assert "amazonq" in result.output


def test_jsonc_cannot_be_verified(tmp_path):
    (tmp_path / "opencode.jsonc").write_text("// c\n{}")
    found, note = find_registration("opencode", "thothctl", str(tmp_path))
    assert found == [] and "JSONC" in note
