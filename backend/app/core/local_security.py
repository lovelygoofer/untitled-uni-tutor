"""Local HTTP boundary (D-019/U5); not authentication."""

import re

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import error_response

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
REQUEST_HEADER = b"x-requested-with"
REQUEST_VALUE = b"untitled-uni-tutor"
JSON_TYPE = re.compile(
    rb'application/json(?:[ \t]*;[ \t]*charset[ \t]*=[ \t]*(?:utf-8|"utf-8"))?', re.I
)


class LocalSecurityMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.hosts = {
            f"{host}:{settings.bind_port}".encode()
            for host in ("localhost", "127.0.0.1", "[::1]")
        }
        if settings.bind_port == 80:
            self.hosts.update({b"localhost", b"127.0.0.1", b"[::1]"})
        self.origins = {origin.encode("ascii") for origin in settings.cors_origin_list}
        self.origins.update(b"http://" + host for host in self.hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        def values(name: bytes) -> list[bytes]:
            return [value for key, value in scope["headers"] if key.lower() == name]

        hosts = values(b"host")
        origins = values(b"origin")
        method = scope["method"]
        error = None
        if len(hosts) != 1 or hosts[0].lower() not in self.hosts:
            error = (400, "invalid_host", "Host is not an allowed local API authority.")
        elif method not in SAFE_METHODS or (
            method == "OPTIONS" and values(b"access-control-request-method")
        ):
            if len(origins) != 1 or origins[0] not in self.origins:
                error = (403, "invalid_origin", "An allowed local Origin is required.")
            elif method != "OPTIONS":
                types = values(b"content-type")
                if len(types) != 1 or not JSON_TYPE.fullmatch(types[0]):
                    error = (415, "json_required", "Content-Type must be application/json.")
                elif values(REQUEST_HEADER) != [REQUEST_VALUE]:
                    error = (
                        403,
                        "request_header_required",
                        "Required request header is missing or invalid.",
                    )

        if error:
            await error_response(*error)(scope, receive, send)
            return
        await self.app(scope, receive, send)
