"""Tests for the optional HTTP MCP guards (Host/Origin checks and bearer token)."""

import pytest

pytest.importorskip("starlette")
pytest.importorskip("httpx")

from starlette.testclient import TestClient  # noqa: E402

from thothctl.services.mcp.security import is_loopback, resolve_token  # noqa: E402
from thothctl.services.mcp.simple_http_server import SimpleHTTPMCPServer  # noqa: E402


def _client(host="localhost", **kwargs):
    app = SimpleHTTPMCPServer(host=host, port=8080, **kwargs).create_app()
    return TestClient(app, base_url=f"http://{host}:8080")


def test_default_has_no_auth(monkeypatch):
    monkeypatch.delenv("THOTHCTL_MCP_TOKEN", raising=False)
    assert _client().get("/tools").status_code == 200


def test_non_browser_client_without_origin_allowed():
    assert _client().get("/health").status_code == 200


def test_foreign_origin_rejected_by_default():
    r = _client().post("/execute", json={}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_allowed_origin_accepted():
    c = _client(allowed_origins=["https://app.example"])
    r = c.get("/tools", headers={"Origin": "https://app.example"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "https://app.example"


def test_dns_rebinding_host_rejected_on_loopback():
    r = _client().get("/tools", headers={"Host": "attacker.example:8080"})
    assert r.status_code == 403


def test_token_required_when_configured():
    c = _client(auth_token="s3cret")
    assert c.get("/tools").status_code == 401
    assert c.get("/tools", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/tools", headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_health_stays_open_with_token():
    assert _client(auth_token="s3cret").get("/health").status_code == 200


def test_token_from_env(monkeypatch):
    monkeypatch.setenv("THOTHCTL_MCP_TOKEN", "envtok")
    assert resolve_token(None) == "envtok"
    assert resolve_token("cli") == "cli"


def test_non_loopback_bind_skips_host_check():
    c = _client(host="0.0.0.0", auth_token="t")
    r = c.get("/tools", headers={"Host": "mcp.internal", "Authorization": "Bearer t"})
    assert r.status_code == 200
    assert not is_loopback("0.0.0.0")
