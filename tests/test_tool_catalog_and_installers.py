"""Tool catalog and pinned installer tests."""

import hashlib
import io
import json
import zipfile

import pytest

from thothctl.core.version_tools import version_tools
from thothctl.services.init.environment import install_k8s_tools as ik

CATALOG = {t["name"]: t for t in json.loads(version_tools)}
SEMVER = r"^\d+\.\d+\.\d+$"


def test_catalog_has_versions_for_pinned_tools():
    import re

    for name in ("opa", "conftest", "tflint", "snyk", "helm", "kubectl", "trivy", "terraform"):
        assert re.match(SEMVER, CATALOG[name]["version"]), name


def test_every_pinned_installer_has_a_catalog_entry():
    for name in list(ik.BINARY_INSTALLERS) + list(ik.K8S_INSTALLERS):
        assert name in CATALOG, name


def test_helm_is_v4():
    assert CATALOG["helm"]["version"].startswith("4.")


@pytest.fixture
def bindir(monkeypatch, tmp_path):
    monkeypatch.setenv(ik.BIN_DIR_ENV, str(tmp_path / "bin"))
    return tmp_path / "bin"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_snyk_installs_when_checksum_matches(monkeypatch, bindir):
    payload = b"#!/bin/sh\necho 1.0\n"
    monkeypatch.setattr(ik, "_download", lambda url, max_bytes=0: payload)
    monkeypatch.setattr(ik, "_text", lambda url: f"{_sha(payload)}  snyk-linux\n")
    target = ik.install_snyk("1.2.3")
    assert target.read_bytes() == payload
    assert target.stat().st_mode & 0o111


def test_snyk_refuses_on_checksum_mismatch(monkeypatch, bindir):
    monkeypatch.setattr(ik, "_download", lambda url, max_bytes=0: b"tampered")
    monkeypatch.setattr(ik, "_text", lambda url: f"{_sha(b'original')}  snyk-linux\n")
    with pytest.raises(ik.InstallError, match="mismatch"):
        ik.install_snyk("1.2.3")
    assert not (bindir / "snyk").exists()


def test_opa_uses_github_digest_then_falls_back_to_sha_file(monkeypatch, bindir):
    payload = b"opa-binary"
    monkeypatch.setattr(ik, "_download", lambda url, max_bytes=0: payload)
    monkeypatch.setattr(ik, "_github_asset_digest", lambda *a: None)
    monkeypatch.setattr(ik, "_text", lambda url: f"{_sha(payload)} opa_linux_amd64_static")
    assert ik.install_opa("1.0.0").read_bytes() == payload


def test_missing_checksum_is_a_failure(monkeypatch, bindir):
    monkeypatch.setattr(ik, "_download", lambda url, max_bytes=0: b"x")
    monkeypatch.setattr(ik, "_github_asset_digest", lambda *a: None)
    monkeypatch.setattr(ik, "_text", lambda url: "")
    with pytest.raises(ik.InstallError):
        ik.install_conftest("0.1.0")


def test_tflint_extracts_binary_from_zip(monkeypatch, bindir):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("LICENSE", "x")
        zf.writestr("tflint", "BIN")
    archive = buf.getvalue()
    monkeypatch.setattr(ik, "_download", lambda url, max_bytes=0: archive)
    monkeypatch.setattr(ik, "_github_asset_digest", lambda *a: _sha(archive))
    assert ik.install_tflint("0.66.0").read_bytes() == b"BIN"


def test_unknown_pinned_tool_raises():
    with pytest.raises(ik.InstallError):
        ik.install_pinned_tool("nope", "1.0.0")


def test_install_tool_dispatch_uses_catalog_versions(monkeypatch):
    from thothctl.services.init.environment import install_tools as it

    calls = []
    monkeypatch.setattr(it, "install_pinned_tool", lambda name, ver: calls.append((name, ver)))
    versions = {n: c["version"] for n, c in CATALOG.items()}
    for name in ("snyk", "opa", "conftest", "tflint"):
        it.install_tool(tool_name=name, versions=versions)
    assert calls == [(n, CATALOG[n]["version"]) for n in ("snyk", "opa", "conftest", "tflint")]
