"""Optional request guards for the ThothCTL HTTP MCP server.

Defaults suit the common case, a server on the developer's machine:

* No authentication (a bearer token is opt-in).
* Browser requests are rejected unless their ``Origin`` is allow-listed.
  Non-browser MCP clients send no ``Origin`` header and are unaffected. This
  stops a web page from POSTing to ``/execute`` on localhost (CSRF).
* When bound to a loopback address, the ``Host`` header must be a loopback
  name. This stops DNS-rebinding attacks.

Enable a token with ``--auth-token`` or ``THOTHCTL_MCP_TOKEN`` when exposing
the server beyond the local machine (for example behind AgentCore or a gateway).
"""

import hmac
import json
import os
from typing import Iterable, Optional

TOKEN_ENV = "THOTHCTL_MCP_TOKEN"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
# Left unauthenticated so probes and health checks keep working.
OPEN_PATHS = {"/health"}


def is_loopback(host: str) -> bool:
    """Return True when ``host`` is a loopback bind address."""
    return host.strip("[]").lower() in LOOPBACK_HOSTS


def resolve_token(cli_token: Optional[str] = None) -> Optional[str]:
    """Return the configured bearer token, or None when auth is disabled."""
    return (cli_token or os.environ.get(TOKEN_ENV) or "").strip() or None


def _hostname(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):  # [::1]:8080
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class MCPSecurityMiddleware:
    """Pure ASGI middleware applying the guards described in the module doc."""

    def __init__(
        self,
        app,
        *,
        bind_host: str = "localhost",
        token: Optional[str] = None,
        allowed_origins: Iterable[str] = (),
    ):
        self.app = app
        self.token = token
        self.allowed_origins = {o.rstrip("/").lower() for o in allowed_origins}
        self.check_host = is_loopback(bind_host)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}

        if self.check_host and _hostname(headers.get("host", "")) not in LOOPBACK_HOSTS:
            await self._reject(send, 403, "Host not allowed")
            return

        origin = headers.get("origin")
        if (
            origin is not None
            and "*" not in self.allowed_origins
            and origin.rstrip("/").lower() not in self.allowed_origins
        ):
            await self._reject(send, 403, "Origin not allowed")
            return

        if self.token and scope["path"] not in OPEN_PATHS:
            scheme, _, supplied = headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                supplied.strip().encode(), self.token.encode()
            ):
                await self._reject(send, 401, "Unauthorized", www_authenticate=True)
                return

        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(send, status: int, message: str, www_authenticate: bool = False):
        body = json.dumps({"error": message, "status": "error"}).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        if www_authenticate:
            headers.append((b"www-authenticate", b"Bearer"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
