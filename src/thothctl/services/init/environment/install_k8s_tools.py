"""Install the Kubernetes tooling used by ``scan iac`` (helm, kustomize, kubeconform, ...).

Each installer downloads a release binary, verifies its SHA-256 and writes it to a
directory on the user's PATH. No ``sudo`` is used and nothing is piped to a shell.

Destination, first match wins:

1. ``$THOTHCTL_BIN_DIR``
2. ``/usr/local/bin`` when it is writable
3. ``~/.local/bin`` (created if missing)
"""

import hashlib
import io
import logging
import os
import platform
import shutil
import stat
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, Dict, Optional

import requests
from colorama import Fore

logger = logging.getLogger(__name__)

TIMEOUT = 120
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
# The Snyk CLI is a single self-contained binary of several hundred MB.
SNYK_MAX_DOWNLOAD_BYTES = 600 * 1024 * 1024
BIN_DIR_ENV = "THOTHCTL_BIN_DIR"


class InstallError(RuntimeError):
    """Raised when a tool cannot be downloaded, verified or installed."""


def machine_arch() -> str:
    """Return the Go-style architecture name (``amd64`` or ``arm64``)."""
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "amd64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    raise InstallError(f"Unsupported CPU architecture: {machine}")


def _download(url: str, max_bytes: Optional[int] = None) -> bytes:
    """Download ``url`` into memory, refusing responses over ``max_bytes`` (default 200 MB)."""
    limit = MAX_DOWNLOAD_BYTES if max_bytes is None else max_bytes
    try:
        with requests.get(url, timeout=TIMEOUT, stream=True) as response:
            response.raise_for_status()
            chunks, size = [], 0
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise InstallError(f"Download too large: {url}")
                chunks.append(chunk)
    except requests.RequestException as exc:
        raise InstallError(f"Download failed for {url}: {exc}") from exc
    return b"".join(chunks)


def _text(url: str) -> str:
    return _download(url).decode("utf-8", errors="replace")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _checksum_from_listing(listing: str, filename: str) -> Optional[str]:
    """Find ``filename`` in ``<sha256>  <name>`` lines (sha256sum format)."""
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*./") == filename:
            return parts[0].lower()
    return None


def _github_asset_digest(repo: str, tag: str, asset: str) -> Optional[str]:
    """SHA-256 that GitHub publishes for a release asset, or None."""
    url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    # The token raises the API rate limit. It is sent to api.github.com only.
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        for item in response.json().get("assets", []):
            digest = item.get("digest") or ""
            if item.get("name") == asset and digest.startswith("sha256:"):
                return digest.split(":", 1)[1].lower()
    except (requests.RequestException, ValueError):
        logger.debug("No GitHub digest for %s %s %s", repo, tag, asset)
    return None


def _verify(data: bytes, expected: Optional[str], what: str) -> None:
    """Fail unless ``data`` matches ``expected``. A missing checksum is a failure."""
    if not expected:
        raise InstallError(f"No SHA-256 available to verify {what}. Refusing to install.")
    actual = sha256_hex(data)
    if actual != expected.lower():
        raise InstallError(
            f"SHA-256 mismatch for {what}: expected {expected.lower()}, got {actual}"
        )


def _extract_member(archive: bytes, member: str) -> bytes:
    """Return the bytes of one regular file named ``member`` from a tar.gz."""
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for info in tar.getmembers():
                if os.path.basename(info.name) == member and info.isreg():
                    extracted = tar.extractfile(info)
                    if extracted is not None:
                        return extracted.read()
    except tarfile.TarError as exc:
        raise InstallError(f"Invalid archive: {exc}") from exc
    raise InstallError(f"'{member}' not found in archive")


def destination_dir() -> Path:
    """Directory the binaries are written to."""
    override = os.environ.get(BIN_DIR_ENV)
    if override:
        path = Path(override).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path
    system = Path("/usr/local/bin")
    if system.is_dir() and os.access(system, os.W_OK):
        return system
    user = Path.home() / ".local" / "bin"
    user.mkdir(parents=True, exist_ok=True)
    return user


def _write_binary(name: str, data: bytes) -> Path:
    """Write ``data`` as an executable named ``name`` atomically."""
    target_dir = destination_dir()
    target = target_dir / name
    fd, tmp = tempfile.mkstemp(dir=target_dir, prefix=f".{name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, os.stat(tmp).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(tmp, target)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return target


def _finish(name: str, version: str, target: Path) -> Path:
    print(f"{Fore.MAGENTA}✅ {name} {version} installed to {target}{Fore.RESET}")
    if shutil.which(name) is None or Path(shutil.which(name)).resolve() != target.resolve():
        directory = target.parent
        if str(directory) not in os.environ.get("PATH", "").split(os.pathsep):
            print(
                f"{Fore.YELLOW}⚠  {directory} is not on your PATH. "
                f"Add it: export PATH=\"{directory}:$PATH\"{Fore.RESET}"
            )
    return target


# ── Tool installers ──────────────────────────────────────────────────────────


def install_helm(version: str) -> Path:
    """Helm from get.helm.sh (checksum file published next to the archive)."""
    arch = machine_arch()
    archive = f"helm-v{version}-linux-{arch}.tar.gz"
    base = f"https://get.helm.sh/{archive}"
    data = _download(base)
    expected = _checksum_from_listing(_text(base + ".sha256sum"), archive)
    _verify(data, expected, archive)
    return _finish("helm", version, _write_binary("helm", _extract_member(data, "helm")))


def install_kustomize(version: str) -> Path:
    """Kustomize from kubernetes-sigs/kustomize."""
    arch = machine_arch()
    tag = f"kustomize/v{version}"
    archive = f"kustomize_v{version}_linux_{arch}.tar.gz"
    url = (
        "https://github.com/kubernetes-sigs/kustomize/releases/download/"
        f"kustomize%2Fv{version}/{archive}"
    )
    data = _download(url)
    expected = _github_asset_digest("kubernetes-sigs/kustomize", tag, archive)
    if not expected:
        listing = _text(
            "https://github.com/kubernetes-sigs/kustomize/releases/download/"
            f"kustomize%2Fv{version}/checksums.txt"
        )
        expected = _checksum_from_listing(listing, archive)
    _verify(data, expected, archive)
    return _finish(
        "kustomize", version, _write_binary("kustomize", _extract_member(data, "kustomize"))
    )


def install_kubeconform(version: str) -> Path:
    """kubeconform from yannh/kubeconform."""
    arch = machine_arch()
    archive = f"kubeconform-linux-{arch}.tar.gz"
    url = f"https://github.com/yannh/kubeconform/releases/download/v{version}/{archive}"
    data = _download(url)
    expected = _github_asset_digest("yannh/kubeconform", f"v{version}", archive)
    if not expected:
        listing = _text(
            f"https://github.com/yannh/kubeconform/releases/download/v{version}/CHECKSUMS"
        )
        expected = _checksum_from_listing(listing, archive)
    _verify(data, expected, archive)
    return _finish(
        "kubeconform",
        version,
        _write_binary("kubeconform", _extract_member(data, "kubeconform")),
    )


def install_kube_linter(version: str) -> Path:
    """kube-linter from stackrox/kube-linter (checksum from the GitHub asset digest)."""
    arch = machine_arch()
    archive = "kube-linter-linux.tar.gz" if arch == "amd64" else "kube-linter-linux_arm64.tar.gz"
    url = f"https://github.com/stackrox/kube-linter/releases/download/v{version}/{archive}"
    data = _download(url)
    expected = _github_asset_digest("stackrox/kube-linter", f"v{version}", archive)
    _verify(data, expected, archive)
    return _finish(
        "kube-linter",
        version,
        _write_binary("kube-linter", _extract_member(data, "kube-linter")),
    )


def install_kyverno(version: str) -> Path:
    """Kyverno CLI from kyverno/kyverno."""
    arch = "x86_64" if machine_arch() == "amd64" else "arm64"
    archive = f"kyverno-cli_v{version}_linux_{arch}.tar.gz"
    base = f"https://github.com/kyverno/kyverno/releases/download/v{version}"
    data = _download(f"{base}/{archive}")
    expected = _github_asset_digest("kyverno/kyverno", f"v{version}", archive)
    if not expected:
        expected = _checksum_from_listing(_text(f"{base}/checksums.txt"), archive)
    _verify(data, expected, archive)
    return _finish(
        "kyverno", version, _write_binary("kyverno", _extract_member(data, "kyverno"))
    )


def install_kubectl(version: str) -> Path:
    """kubectl from dl.k8s.io (checksum file published next to the binary)."""
    arch = machine_arch()
    url = f"https://dl.k8s.io/release/v{version}/bin/linux/{arch}/kubectl"
    data = _download(url)
    expected = _text(url + ".sha256").split()[0].lower()
    _verify(data, expected, f"kubectl v{version}")
    return _finish("kubectl", version, _write_binary("kubectl", data))


K8S_INSTALLERS: Dict[str, Callable[[str], Path]] = {
    "helm": install_helm,
    "kustomize": install_kustomize,
    "kubeconform": install_kubeconform,
    "kube-linter": install_kube_linter,
    "kyverno": install_kyverno,
    "kubectl": install_kubectl,
}


# ── Other pinned scanner and policy tools ────────────────────────────────────
# Same rules as above: pinned version, SHA-256 verified, no sudo, no shell.


def _extract_zip_member(archive: bytes, member: str) -> bytes:
    """Return the bytes of one regular file named ``member`` from a zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            for info in zf.infolist():
                if os.path.basename(info.filename) == member and not info.is_dir():
                    return zf.read(info)
    except zipfile.BadZipFile as exc:
        raise InstallError(f"Invalid archive: {exc}") from exc
    raise InstallError(f"'{member}' not found in archive")


def install_opa(version: str) -> Path:
    """OPA static binary from open-policy-agent/opa."""
    arch = machine_arch()
    asset = f"opa_linux_{arch}_static"
    base = f"https://github.com/open-policy-agent/opa/releases/download/v{version}"
    data = _download(f"{base}/{asset}")
    expected = _github_asset_digest("open-policy-agent/opa", f"v{version}", asset)
    if not expected:
        expected = _text(f"{base}/{asset}.sha256").split()[0].lower()
    _verify(data, expected, asset)
    return _finish("opa", version, _write_binary("opa", data))


def install_conftest(version: str) -> Path:
    """Conftest from open-policy-agent/conftest."""
    arch = "x86_64" if machine_arch() == "amd64" else "arm64"
    asset = f"conftest_{version}_Linux_{arch}.tar.gz"
    base = f"https://github.com/open-policy-agent/conftest/releases/download/v{version}"
    data = _download(f"{base}/{asset}")
    expected = _github_asset_digest("open-policy-agent/conftest", f"v{version}", asset)
    if not expected:
        expected = _checksum_from_listing(_text(f"{base}/checksums.txt"), asset)
    _verify(data, expected, asset)
    return _finish(
        "conftest", version, _write_binary("conftest", _extract_member(data, "conftest"))
    )


def install_tflint(version: str) -> Path:
    """tflint from terraform-linters/tflint (zip archive)."""
    asset = f"tflint_linux_{machine_arch()}.zip"
    base = f"https://github.com/terraform-linters/tflint/releases/download/v{version}"
    data = _download(f"{base}/{asset}")
    expected = _github_asset_digest("terraform-linters/tflint", f"v{version}", asset)
    if not expected:
        expected = _checksum_from_listing(_text(f"{base}/checksums.txt"), asset)
    _verify(data, expected, asset)
    return _finish(
        "tflint", version, _write_binary("tflint", _extract_zip_member(data, "tflint"))
    )


def install_snyk(version: str) -> Path:
    """Snyk CLI from static.snyk.io (checksum file published next to the binary)."""
    asset = "snyk-linux" if machine_arch() == "amd64" else "snyk-linux-arm64"
    base = f"https://static.snyk.io/cli/v{version}"
    data = _download(f"{base}/{asset}", SNYK_MAX_DOWNLOAD_BYTES)
    expected = _text(f"{base}/{asset}.sha256").split()[0].lower()
    _verify(data, expected, f"{asset} v{version}")
    return _finish("snyk", version, _write_binary("snyk", data))


BINARY_INSTALLERS: Dict[str, Callable[[str], Path]] = {
    "opa": install_opa,
    "conftest": install_conftest,
    "tflint": install_tflint,
    "snyk": install_snyk,
}


def install_pinned_tool(name: str, version: str) -> Path:
    """Install one of the pinned scanner/policy tools."""
    installer = BINARY_INSTALLERS.get(name)
    if installer is None:
        raise InstallError(f"Unknown tool: {name}")
    print(f"{Fore.MAGENTA}Installing {name} {version}{Fore.RESET}")
    try:
        return installer(version)
    except (InstallError, OSError) as exc:
        raise InstallError(f"{name} {version}: {exc}") from exc


def install_k8s_tool(name: str, version: str) -> Path:
    """Install one Kubernetes tool. Exits with a message on failure, like the other installers."""
    installer = K8S_INSTALLERS.get(name)
    if installer is None:
        raise InstallError(f"Unknown Kubernetes tool: {name}")
    print(f"{Fore.MAGENTA}Installing {name} {version}{Fore.RESET}")
    try:
        return installer(version)
    except (InstallError, OSError) as exc:
        raise InstallError(f"{name} {version}: {exc}") from exc
