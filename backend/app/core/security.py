"""Local API hardening (docs/specs/auth-multi-user.md section 4, decision U5).

"Local only" does not mean "safe from the browser": any web page the user visits can
make the browser send requests to ``http://localhost:8000``. These checks are applied
together, as defence in depth; none of them alone is sufficient CSRF protection:

1. The backend only listens on a loopback address (``ensure_loopback_host``, used by
   ``python -m app``). There is no authenticated remote mode, so anything else is refused.
2. **Host header check** against DNS rebinding: only ``localhost``, ``127.0.0.1`` and
   ``[::1]`` are accepted, with the configured port when a port is given.
3. **Unsafe methods** (POST, PUT, PATCH, DELETE) must carry the custom header
   ``X-Requested-With: untitled-uni-tutor`` (which forces a CORS preflight), must send a
   JSON body when they send a body, and must not come from an ``Origin`` outside
   ``APP_CORS_ORIGINS``.
4. CORS never uses a wildcard (``main.py``).
"""

from __future__ import annotations

import ipaddress
import re

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import error_response

CSRF_HEADER = "x-requested-with"
CSRF_HEADER_VALUE = "untitled-uni-tutor"
LOOPBACK_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
JSON_CONTENT_TYPES = ("application/json",)
# Raw file uploads (submission files) are the one non-JSON body. They still need the
# custom header and an allowed origin, which a cross-site form cannot provide.
UPLOAD_CONTENT_TYPE = "application/octet-stream"
UPLOAD_PATH = re.compile(r"^/api/submissions/[0-9a-f-]{36}/files$")


class InsecureBindError(RuntimeError):
    pass


def is_loopback_host(host: str) -> bool:
    host = host.strip().strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def ensure_loopback_host(host: str) -> None:
    """Refuse to listen on a non-loopback address: no authenticated remote mode exists."""
    if not is_loopback_host(host):
        raise InsecureBindError(
            f"Refusing to listen on {host!r}. The app has no authentication, so it only "
            "listens on 127.0.0.1 (localhost). Remote access is not supported."
        )


def _split_host_header(value: str) -> tuple[str, int | None]:
    value = value.strip().lower()
    if value.startswith("["):  # [::1]:8000
        end = value.find("]")
        if end == -1:
            return value, None
        host, rest = value[1:end], value[end + 1 :]
        port = rest[1:] if rest.startswith(":") else ""
    elif value.count(":") == 1:
        host, port = value.split(":", 1)
    else:
        host, port = value, ""
    if not port:
        return host, None
    try:
        return host, int(port)
    except ValueError:
        return host, -1


class LocalApiGuard:
    """ASGI middleware applying the Host check and the unsafe-method checks."""

    def __init__(self, app: ASGIApp, *, port: int, allowed_origins: list[str]) -> None:
        self.app = app
        self.port = port
        self.allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        problem = self._check(scope["method"].upper(), headers, scope.get("path", ""))
        if problem is not None:
            code, message = problem
            await error_response(403, code, message)(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _check(
        self, method: str, headers: dict[str, str], path: str = ""
    ) -> tuple[str, str] | None:
        host, port = _split_host_header(headers.get("host", ""))
        if host not in LOOPBACK_HOSTNAMES or (port is not None and port != self.port):
            return "untrusted_host", "Requests must be addressed to localhost."
        if method in SAFE_METHODS:
            return None
        origin = headers.get("origin")
        if origin is not None and origin not in self.allowed_origins:
            return "untrusted_origin", "Requests from this origin are not allowed."
        if headers.get(CSRF_HEADER) != CSRF_HEADER_VALUE:
            return "missing_csrf_header", "State-changing requests need the app's header."
        has_body = int(headers.get("content-length") or 0) > 0 or "transfer-encoding" in headers
        if has_body:
            content_type = headers.get("content-type", "").split(";")[0].strip().lower()
            upload = content_type == UPLOAD_CONTENT_TYPE and UPLOAD_PATH.match(path)
            if content_type not in JSON_CONTENT_TYPES and not upload:
                return "unsupported_content_type", "Request bodies must be JSON."
        return None
