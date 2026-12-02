"""Least-privilege runtime for the Kiro headless provider.

Kiro runs with tools, and it reads repository content that an attacker may
control. That content can carry instructions (prompt injection). Three controls
limit what such instructions can reach:

1. Tool allowlist. ``--trust-tools`` lists exactly the tools the autonomy level
   permits. Anything else is not trusted and is refused in headless mode.
2. Scrubbed environment. Cloud credentials, CI tokens and other variables are
   not passed to the child process.
3. Sandbox copy. The agent works in a temporary copy of the project that leaves
   out VCS history, state files, key material and symlinks.

Limits: the agent still runs as your user. Files under ``$HOME`` (for example
``~/.aws``) stay readable to a trusted ``fs_read``. For untrusted repositories,
run thothctl in a container or VM that has no such files.

Operator-controlled settings (environment variables only, never read from the
repository being analyzed):

====================================  ==========================================
``THOTHCTL_KIRO_ALLOW_WEB=1``         also trust ``web_search`` and ``web_fetch``
``THOTHCTL_KIRO_ALLOW_SHELL=1``       trust ``execute_bash`` (needs level 4 and
                                      ``execute-shell`` listed explicitly)
``THOTHCTL_KIRO_SANDBOX=none``        work in the real directory (default: copy)
``THOTHCTL_KIRO_ENV_PASSTHROUGH``     comma-separated extra variables to pass on
``THOTHCTL_KIRO_EXTRA_TOOLS``         comma-separated extra trusted tools
``THOTHCTL_KIRO_UNSAFE_TRUST_ALL=1``  restore ``--trust-all-tools`` (not advised)
====================================  ==========================================
"""

import fnmatch
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional

from ..config.autonomy import AutonomyLevel

logger = logging.getLogger(__name__)

# thothctl capability name -> Kiro tool names (V2 names, accepted by kiro-cli
# in headless mode on both engines).
CAPABILITY_TOOLS: Dict[str, tuple] = {
    "read-file": ("fs_read", "grep", "glob"),
    "write-file": ("fs_write",),
    "execute-shell": ("execute_bash",),
    "web": ("web_search", "web_fetch"),
}

ENV_ALLOW_WEB = "THOTHCTL_KIRO_ALLOW_WEB"
ENV_ALLOW_SHELL = "THOTHCTL_KIRO_ALLOW_SHELL"
ENV_SANDBOX = "THOTHCTL_KIRO_SANDBOX"
ENV_PASSTHROUGH = "THOTHCTL_KIRO_ENV_PASSTHROUGH"
ENV_EXTRA_TOOLS = "THOTHCTL_KIRO_EXTRA_TOOLS"
ENV_UNSAFE_TRUST_ALL = "THOTHCTL_KIRO_UNSAFE_TRUST_ALL"

_TRUE = {"1", "true", "yes", "on"}


def env_flag(name: str, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Return True when the environment variable is set to a true-like value."""
    environ = os.environ if environ is None else environ
    return environ.get(name, "").strip().lower() in _TRUE


def _split(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


# ── Tool allowlist ───────────────────────────────────────────────────────────


def resolve_trusted_tools(
    level: AutonomyLevel,
    environ: Optional[Mapping[str, str]] = None,
) -> List[str]:
    """Map an autonomy level to the Kiro tools that may run without a prompt.

    * ``read-file`` and ``write-file`` follow the level's allow and deny lists.
    * ``execute-shell`` needs level 4, an explicit ``execute-shell`` entry (the
      ``*`` wildcard does not count) and ``THOTHCTL_KIRO_ALLOW_SHELL=1``.
    * ``web`` needs ``THOTHCTL_KIRO_ALLOW_WEB=1`` and no deny entry. It is the
      channel through which data could leave, so the repository cannot enable it.
    """
    environ = os.environ if environ is None else environ
    tools: List[str] = []

    def add(names: Iterable[str]) -> None:
        for name in names:
            if name not in tools:
                tools.append(name)

    for capability, names in CAPABILITY_TOOLS.items():
        if capability in level.denied_tools:
            continue
        if capability == "web":
            allowed = env_flag(ENV_ALLOW_WEB, environ)
        elif capability == "execute-shell":
            allowed = (
                level.level >= 4
                and capability in level.allowed_tools
                and env_flag(ENV_ALLOW_SHELL, environ)
            )
        else:
            allowed = level.is_tool_allowed(capability)
        if allowed:
            add(names)

    for extra in _split(environ.get(ENV_EXTRA_TOOLS, "")):
        # A bare '*' or whitespace would trust everything. Refuse those.
        if extra == "*" or any(ch.isspace() for ch in extra):
            logger.warning("Ignoring unsafe %s entry %r", ENV_EXTRA_TOOLS, extra)
            continue
        add([extra])

    return tools


def trust_arguments(
    level: AutonomyLevel, environ: Optional[Mapping[str, str]] = None
) -> List[str]:
    """Return the kiro-cli arguments that set tool trust."""
    environ = os.environ if environ is None else environ
    if env_flag(ENV_UNSAFE_TRUST_ALL, environ):
        logger.warning(
            "%s is set: Kiro will run every tool without confirmation. "
            "Repository content can then run commands on this machine.",
            ENV_UNSAFE_TRUST_ALL,
        )
        return ["--trust-all-tools"]
    # '--trust-tools=' with an empty list trusts no tools.
    return [f"--trust-tools={','.join(resolve_trusted_tools(level, environ))}"]


# ── Environment scrubbing ────────────────────────────────────────────────────

_ENV_ALLOW_EXACT = {
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE", "TERM", "TZ",
    "TMPDIR", "TEMP", "TMP", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "no_proxy", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "WSL_DISTRO_NAME",
    # Windows needs these to start a process.
    "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PATHEXT", "COMSPEC",
}
# KIRO_* carries the headless API key and Kiro settings.
_ENV_ALLOW_PREFIXES = ("LC_", "KIRO_")


def scrubbed_env(
    environ: Optional[Mapping[str, str]] = None,
    passthrough: Iterable[str] = (),
) -> Dict[str, str]:
    """Return a minimal environment for the Kiro child process.

    Allow-list based, so a new credential variable is dropped by default.
    """
    environ = os.environ if environ is None else environ
    extra = set(passthrough) | set(_split(environ.get(ENV_PASSTHROUGH, "")))
    return {
        key: value
        for key, value in environ.items()
        if key in _ENV_ALLOW_EXACT
        or key in extra
        or key.startswith(_ENV_ALLOW_PREFIXES)
    }


# ── Sandbox copy ─────────────────────────────────────────────────────────────

_EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", ".terraform", ".terragrunt-cache", "node_modules",
    ".venv", "venv", "__pycache__", ".aws", ".ssh", ".gnupg", "cdk.out",
}
_EXCLUDED_FILE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.tfstate",
    "*.tfstate.*", "*.tfvars", "*.tfvars.json", "credentials", "credentials.*",
    "*.enc", "id_rsa*", "id_ed25519*", ".netrc", ".npmrc", ".pypirc", "kubeconfig",
    "*.kubeconfig", "terraform.rc", ".terraformrc",
)
# Kiro loads MCP servers, hooks and agent definitions from the workspace. A
# repository could use them to run commands when Kiro starts, so only the agent
# the operator selected is copied.
_EXCLUDED_REL_DIRS = {".kiro/settings", ".kiro/hooks"}
_AGENTS_REL_DIR = ".kiro/agents"
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 100_000_000


@dataclass
class Sandbox:
    """A temporary working copy of the project for the agent."""

    path: str
    copied_files: int = 0
    skipped_files: int = 0

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


def _is_unsafe_root(src: Path) -> bool:
    """A project root of '/' or the home directory is never copied."""
    home = Path.home().resolve()
    return src == Path(src.anchor) or src == home or src in home.parents


def create_sandbox(
    src: str,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    keep_agent: Optional[str] = None,
) -> Sandbox:
    """Copy ``src`` into a temp directory, leaving out secrets and VCS data.

    ``keep_agent`` names the one ``.kiro/agents/<name>.*`` file to include.
    """
    root = Path(src).resolve()
    sandbox = Sandbox(path=tempfile.mkdtemp(prefix="thothctl-kiro-"))
    os.chmod(sandbox.path, 0o700)

    if _is_unsafe_root(root):
        logger.warning(
            "Not copying %s into the Kiro sandbox (too broad). Using an empty directory.",
            root,
        )
        return sandbox

    total = 0
    for current, dirs, files in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(current, root)
        dirs[:] = [
            d
            for d in dirs
            if d not in _EXCLUDED_DIRS
            and not os.path.islink(os.path.join(current, d))
            and os.path.join(rel_dir, d).replace(os.sep, "/").removeprefix("./")
            not in _EXCLUDED_REL_DIRS
        ]
        target_dir = sandbox.path if rel_dir == "." else os.path.join(sandbox.path, rel_dir)
        os.makedirs(target_dir, exist_ok=True)

        for name in files:
            source = os.path.join(current, name)
            in_agents = rel_dir.replace(os.sep, "/") == _AGENTS_REL_DIR
            if in_agents and os.path.splitext(name)[0] != keep_agent:
                sandbox.skipped_files += 1
                continue
            if (
                os.path.islink(source)
                or any(fnmatch.fnmatch(name, p) for p in _EXCLUDED_FILE_PATTERNS)
                or not os.path.isfile(source)
            ):
                sandbox.skipped_files += 1
                continue
            size = os.path.getsize(source)
            if size > max_file_bytes:
                sandbox.skipped_files += 1
                continue
            if total + size > max_total_bytes:
                logger.warning(
                    "Kiro sandbox reached %d bytes; remaining files were not copied.",
                    max_total_bytes,
                )
                return sandbox
            shutil.copy2(source, os.path.join(target_dir, name))
            total += size
            sandbox.copied_files += 1

    logger.info(
        "Kiro sandbox ready: %d files copied, %d skipped (%s)",
        sandbox.copied_files, sandbox.skipped_files, sandbox.path,
    )
    return sandbox
