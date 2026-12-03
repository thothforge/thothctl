"""Minimal process environment for tools that read untrusted repository content.

Only variables on an allow-list are passed to the child process, so cloud
credentials, CI tokens and similar values never reach a renderer, a linter or an
AI agent that processes content from the repository being analyzed.
"""

import os
from typing import Dict, Iterable, Mapping, Optional

ENV_ALLOW_EXACT = {
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE", "TERM", "TZ",
    "TMPDIR", "TEMP", "TMP", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "no_proxy", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "WSL_DISTRO_NAME",
    # Windows needs these to start a process.
    "SYSTEMROOT", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PATHEXT", "COMSPEC",
}
DEFAULT_PREFIXES = ("LC_",)


def scrubbed_env(
    environ: Optional[Mapping[str, str]] = None,
    passthrough: Iterable[str] = (),
    prefixes: Iterable[str] = DEFAULT_PREFIXES,
) -> Dict[str, str]:
    """Return ``environ`` reduced to the allow-list, plus ``passthrough`` names.

    ``prefixes`` allows whole families of variables (for example ``LC_``).
    """
    environ = os.environ if environ is None else environ
    extra = set(passthrough)
    allowed_prefixes = tuple(prefixes)
    return {
        key: value
        for key, value in environ.items()
        if key in ENV_ALLOW_EXACT or key in extra or key.startswith(allowed_prefixes)
    }
