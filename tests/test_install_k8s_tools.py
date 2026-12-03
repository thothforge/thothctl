"""Installers for the Kubernetes tools: checksum verification and safe installation."""

import hashlib
import io
import os
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

from thothctl.services.init.environment import install_k8s_tools as k8s


def tarball(member="tool", content=b"#!/bin/sh\necho hi\n", prefix=""):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo(prefix + member)
        info.size = len(content)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(autouse=True)
def bin_dir(tmp_path, monkeypatch):
    target = tmp_path / "bin"
    monkeypatch.setenv(k8s.BIN_DIR_ENV, str(target))
    monkeypatch.setattr(k8s, "machine_arch", lambda: "amd64")
    return target


class TestVerification:
    def test_matching_checksum_installs_an_executable(self, bin_dir):
        archive = tarball("kube-linter")
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value=sha(archive)
        ):
            path = k8s.install_kube_linter("0.8.3")
        assert path == bin_dir / "kube-linter"
        assert os.access(path, os.X_OK)
        assert path.read_bytes() == b"#!/bin/sh\necho hi\n"

    def test_mismatching_checksum_installs_nothing(self, bin_dir):
        archive = tarball("kube-linter")
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value="0" * 64
        ):
            with pytest.raises(k8s.InstallError, match="mismatch"):
                k8s.install_kube_linter("0.8.3")
        assert not (bin_dir / "kube-linter").exists()

    def test_missing_checksum_is_a_failure_not_a_skip(self, bin_dir):
        archive = tarball("kube-linter")
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value=None
        ):
            with pytest.raises(k8s.InstallError, match="Refusing to install"):
                k8s.install_kube_linter("0.8.3")
        assert not (bin_dir / "kube-linter").exists()

    def test_no_temporary_files_are_left_behind(self, bin_dir):
        archive = tarball("kyverno")
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value=sha(archive)
        ):
            k8s.install_kyverno("1.20.0")
        assert [p.name for p in bin_dir.iterdir()] == ["kyverno"]

    def test_existing_binary_is_replaced_atomically(self, bin_dir):
        bin_dir.mkdir()
        (bin_dir / "kyverno").write_text("old")
        archive = tarball("kyverno", b"new")
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value=sha(archive)
        ):
            k8s.install_kyverno("1.20.0")
        assert (bin_dir / "kyverno").read_bytes() == b"new"


class TestSourcesOfChecksums:
    def test_helm_uses_the_published_sha256sum_file(self, bin_dir):
        archive = tarball("helm", prefix="linux-amd64/")
        listing = f"{sha(archive)}  helm-v3.22.1-linux-amd64.tar.gz\n"
        with patch.object(k8s, "_download", return_value=archive), patch.object(k8s, "_text", return_value=listing):
            assert k8s.install_helm("3.22.1").name == "helm"

    def test_kustomize_falls_back_to_checksums_txt(self, bin_dir):
        archive = tarball("kustomize")
        listing = f"{sha(archive)}  kustomize_v5.8.3_linux_amd64.tar.gz\n"
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value=None
        ), patch.object(k8s, "_text", return_value=listing):
            assert k8s.install_kustomize("5.8.3").name == "kustomize"

    def test_kubeconform_falls_back_to_checksums_file(self, bin_dir):
        archive = tarball("kubeconform")
        listing = f"{sha(archive)}  kubeconform-linux-amd64.tar.gz\n"
        with patch.object(k8s, "_download", return_value=archive), patch.object(
            k8s, "_github_asset_digest", return_value=None
        ), patch.object(k8s, "_text", return_value=listing):
            assert k8s.install_kubeconform("0.8.0").name == "kubeconform"

    def test_kubectl_is_a_bare_binary_with_a_sidecar_checksum(self, bin_dir):
        binary = b"\x7fELFkubectl"
        with patch.object(k8s, "_download", return_value=binary), patch.object(k8s, "_text", return_value=sha(binary)):
            path = k8s.install_kubectl("1.37.3")
        assert path.read_bytes() == binary

    def test_kyverno_uses_x86_64_in_its_asset_name(self, bin_dir):
        archive = tarball("kyverno")
        seen = {}

        def digest(repo, tag, asset):
            seen["asset"] = asset
            return sha(archive)

        with patch.object(k8s, "_download", return_value=archive), patch.object(k8s, "_github_asset_digest", digest):
            k8s.install_kyverno("1.20.0")
        assert seen["asset"] == "kyverno-cli_v1.20.0_linux_x86_64.tar.gz"


class TestGithubToken:
    def digest(self, monkeypatch, token):
        sent = {}

        class Response:
            def raise_for_status(self): pass
            def json(self): return {"assets": [{"name": "a.tgz", "digest": "sha256:" + "ab" * 32}]}

        def fake_get(url, headers=None, timeout=None):
            sent["url"], sent["headers"] = url, headers
            return Response()

        if token:
            monkeypatch.setenv("GITHUB_TOKEN", token)
        else:
            monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        with patch("requests.get", fake_get):
            assert k8s._github_asset_digest("o/r", "v1", "a.tgz") == "ab" * 32
        return sent

    def test_token_is_sent_to_the_api(self, monkeypatch):
        sent = self.digest(monkeypatch, "tok")
        assert sent["url"].startswith("https://api.github.com/")
        assert sent["headers"] == {"Authorization": "Bearer tok"}

    def test_no_token_no_header(self, monkeypatch):
        assert self.digest(monkeypatch, None)["headers"] == {}

    def test_token_is_never_sent_when_downloading_binaries(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "tok")
        calls = []

        class Response:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def raise_for_status(self): pass
            def iter_content(self, chunk_size): yield b"x"

        def fake_get(url, **kwargs):
            calls.append(kwargs)
            return Response()

        with patch("requests.get", fake_get):
            k8s._download("https://github.com/o/r/releases/download/v1/a.tgz")
        assert "headers" not in calls[0]


class TestHelpers:
    def test_checksum_listing_parsing(self):
        text = "aa  other.tar.gz\nBB *./wanted.tar.gz\n"
        assert k8s._checksum_from_listing(text, "wanted.tar.gz") == "bb"
        assert k8s._checksum_from_listing(text, "absent.tar.gz") is None

    def test_extract_requires_a_regular_file(self):
        with pytest.raises(k8s.InstallError, match="not found"):
            k8s._extract_member(tarball("other"), "tool")

    def test_extract_finds_a_member_in_a_subdirectory(self):
        assert k8s._extract_member(tarball("helm", b"x", "linux-amd64/"), "helm") == b"x"

    def test_corrupt_archive(self):
        with pytest.raises(k8s.InstallError, match="Invalid archive"):
            k8s._extract_member(b"not an archive", "tool")

    def test_destination_prefers_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv(k8s.BIN_DIR_ENV, str(tmp_path / "custom"))
        assert k8s.destination_dir() == tmp_path / "custom"

    def test_destination_uses_user_directory_when_system_is_not_writable(self, tmp_path, monkeypatch):
        monkeypatch.delenv(k8s.BIN_DIR_ENV)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        with patch("os.access", return_value=False):
            assert k8s.destination_dir() == tmp_path / ".local" / "bin"

    def test_unsupported_architecture(self, monkeypatch):
        monkeypatch.undo()
        with patch("platform.machine", return_value="riscv64"), pytest.raises(k8s.InstallError):
            k8s.machine_arch()

    def test_unknown_tool(self):
        with pytest.raises(k8s.InstallError, match="Unknown"):
            k8s.install_k8s_tool("nope", "1.0.0")

    def test_failure_names_the_tool_and_version(self, bin_dir):
        with patch.object(k8s, "_download", side_effect=k8s.InstallError("offline")):
            with pytest.raises(k8s.InstallError, match="kyverno 1.20.0: offline"):
                k8s.install_k8s_tool("kyverno", "1.20.0")

    def test_oversized_download_is_refused(self, monkeypatch):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def raise_for_status(self): pass
            def iter_content(self, chunk_size): yield b"x" * 20
        monkeypatch.setattr(k8s, "MAX_DOWNLOAD_BYTES", 10)
        with patch("requests.get", return_value=Response()), pytest.raises(k8s.InstallError, match="too large"):
            k8s._download("https://example.invalid/x")
