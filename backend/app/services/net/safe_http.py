"""A cautious HTTP client for importing course material (docs/specs/ocw-importer.md §7).

Everything the importer downloads goes through :class:`SafeFetcher`, which enforces:

* **URL policy** (§7.1): https only (http is upgraded), an exact host allowlist, no
  user-info, no non-default ports. Redirects are followed by hand, at most five hops,
  and every hop is checked again.
* **Public addresses only**: every address a host resolves to must be public, and the
  connection is made to the address that was checked, so DNS cannot swap in a private
  address between check and connect. Proxies are not supported: when ``HTTPS_PROXY``
  or ``ALL_PROXY`` is set, every request fails with ``proxy_not_supported`` before
  any connection is made (a proxy would resolve names itself, bypassing the check).
* **Politeness** (§7): robots.txt is fetched per host, cached for 24 hours and obeyed;
  at most one request per ``import_request_interval_seconds`` to a host, one at a time.
* **Limits** (D6): connect/read timeout, total time per file, a byte cap on every
  response, retries with 2/8/30 s backoff for timeouts, connection errors, 429 and
  5xx, honouring Retry-After up to five minutes.
* **Privacy**: a fixed user agent with no personal details, no cookies, no
  credentials.
"""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
import time
import urllib.robotparser
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpcore2
import httpx2

from app.core.config import APP_VERSION
from app.services.providers.base import ImportCancelled

# A context-local event affects only the import worker, never concurrent searches.
_cancel_event: ContextVar[threading.Event | None] = ContextVar("fetch_cancel", default=None)


@contextmanager
def cancellation_scope(event: threading.Event) -> Iterator[None]:
    token = _cancel_event.set(event)
    try:
        yield
    finally:
        _cancel_event.reset(token)


def check_cancellation() -> None:
    event = _cancel_event.get()
    if event is not None and event.is_set():
        raise ImportCancelled()


def _pause(seconds: float, sleep: Callable[[float], None]) -> None:
    check_cancellation()
    event = _cancel_event.get()
    if event is not None and sleep is time.sleep:
        event.wait(seconds)
    else:
        sleep(seconds)
    check_cancellation()


USER_AGENT = f"UntitledUniTutor/{APP_VERSION} (personal local course import)"
MAX_REDIRECTS = 5
RETRY_DELAYS = (2.0, 8.0, 30.0)
MAX_RETRY_AFTER = 300.0
ROBOTS_TTL_SECONDS = 24 * 3600
# After a 5xx robots.txt (treated as disallow-all), ask again sooner than a day.
ROBOTS_ERROR_TTL_SECONDS = 15 * 60
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
CHUNK_SIZE = 64 * 1024


class FetchError(Exception):
    """A request the policy refused or the server could not satisfy.

    ``code`` is stable and shown to the user: ``url_not_allowed``,
    ``robots_disallowed``, ``robots_unreachable``, ``proxy_not_supported``,
    ``private_address``, ``too_many_redirects``,
    ``too_large``, ``timeout``, ``connection_error``, ``http_<status>``,
    ``invalid_json``.
    """

    def __init__(self, code: str, message: str, *, url: str, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.url = url
        self.status = status

    @property
    def unavailable(self) -> bool:
        """True when the resource is simply not obtainable (401/403/404/410)."""
        return self.status in {401, 403, 404, 410}


@dataclass(frozen=True)
class UrlPolicy:
    """Which URLs may be fetched. Hosts match exactly; suffixes match subdomains too."""

    hosts: frozenset[str] = frozenset({"ocw.mit.edu"})
    host_suffixes: frozenset[str] = frozenset()

    def with_hosts(self, *hosts: str, suffixes: Iterable[str] = ()) -> UrlPolicy:
        return UrlPolicy(self.hosts | set(hosts), self.host_suffixes | set(suffixes))

    def host_allowed(self, host: str) -> bool:
        host = host.lower().rstrip(".")
        if host in self.hosts:
            return True
        return any(host == s or host.endswith("." + s) for s in self.host_suffixes)

    def check(self, url: str) -> str:
        """Return the normalized URL, or raise ``FetchError(url_not_allowed)``."""
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError as exc:
            raise FetchError("url_not_allowed", "The URL is malformed.", url=url) from exc
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            raise FetchError("url_not_allowed", "Only https URLs can be fetched.", url=url)
        if parts.username is not None or parts.password is not None:
            raise FetchError("url_not_allowed", "URLs with credentials are refused.", url=url)
        host = (parts.hostname or "").lower().rstrip(".")
        if not host or not self.host_allowed(host):
            raise FetchError(
                "url_not_allowed", f"The host {host or '(none)'} is not allowed.", url=url
            )
        if port not in (None, 80, 443):
            raise FetchError("url_not_allowed", "Non-standard ports are refused.", url=url)
        path = parts.path or "/"
        return urlunsplit(("https", host, path, parts.query, ""))


def is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
        or not ip.is_global
    )


Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class PublicOnlyBackend(httpcore2.NetworkBackend):
    """Resolves a host, refuses it unless every address is public, then connects to it."""

    def __init__(self, resolver: Resolver = system_resolver) -> None:
        self._resolver = resolver
        self._inner = httpcore2.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore2.NetworkStream:
        try:
            addresses = self._resolver(host, port)
        except OSError as exc:
            raise httpcore2.ConnectError(f"could not resolve {host}") from exc
        if not addresses:
            raise httpcore2.ConnectError(f"could not resolve {host}")
        if not all(is_public_address(a) for a in addresses):
            raise PrivateAddressError(host)
        last: Exception | None = None
        for address in addresses:
            try:
                return self._inner.connect_tcp(
                    address, port, timeout, local_address, socket_options
                )
            except httpcore2.ConnectError as exc:
                last = exc
        assert last is not None
        raise last

    def connect_unix_socket(self, *args: Any, **kwargs: Any) -> httpcore2.NetworkStream:
        raise httpcore2.ConnectError("unix sockets are not used")

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class PrivateAddressError(httpcore2.ConnectError):
    def __init__(self, host: str) -> None:
        super().__init__(f"{host} resolves to a non-public address")
        self.host = host


class PublicOnlyTransport(httpx2.HTTPTransport):
    """An HTTPTransport whose connection pool only reaches public addresses."""

    def __init__(self, resolver: Resolver = system_resolver) -> None:
        super().__init__(trust_env=False)
        self._pool = httpcore2.ConnectionPool(
            ssl_context=httpx2.create_ssl_context(),
            max_connections=4,
            network_backend=PublicOnlyBackend(resolver),
        )


PROXY_ENV_VARS = ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")
PROXY_MESSAGE = (
    "Course import does not work through a proxy: a proxy resolves addresses itself, so "
    "the app could not make sure it only connects to public servers. Unset "
    + "/".join(PROXY_ENV_VARS[::2])
    + " for the backend (or start it without them) and try again."
)


def proxy_configured() -> bool:
    return any(os.environ.get(name) for name in PROXY_ENV_VARS)


class ProxyConfiguredError(Exception):
    """A proxy is configured; the importer refuses to send anything."""


class ProxyRefusingTransport(httpx2.BaseTransport):
    """Used when a proxy is configured: every request fails before any connection.

    Proxies are not supported (fail closed): going through one would skip the
    public-address check and IP pinning that ``PublicOnlyTransport`` provides.
    """

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        raise ProxyConfiguredError(PROXY_MESSAGE)


def default_transport() -> httpx2.BaseTransport:
    if proxy_configured():
        return ProxyRefusingTransport()
    return PublicOnlyTransport()


class RateLimiter:
    """At most one request per ``interval`` seconds to each host, process-wide."""

    def __init__(
        self,
        interval: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.interval = interval
        self._clock = clock
        self._sleep = sleep
        self._next: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        with self._lock:
            now = self._clock()
            ready = self._next.get(host, now)
            delay = max(0.0, ready - now)
            self._next[host] = max(now, ready) + self.interval
        if delay:
            _pause(delay, self._sleep)


@dataclass
class FetchResult:
    url: str
    status: int
    headers: dict[str, str]
    content: bytes = b""

    def json(self) -> Any:
        try:
            return json.loads(self.content)
        except (UnicodeDecodeError, ValueError) as exc:
            raise FetchError(
                "invalid_json", "The response is not valid JSON.", url=self.url
            ) from exc


@dataclass
class _RobotsEntry:
    parser: urllib.robotparser.RobotFileParser
    fetched_at: float
    ttl: float = ROBOTS_TTL_SECONDS
    # True when robots.txt could not be read (5xx): everything is disallowed.
    unreachable: bool = False


@dataclass
class FetcherConfig:
    request_interval: float = 1.0
    timeout: float = 30.0
    file_total_seconds: float = 600.0
    policy: UrlPolicy = field(default_factory=UrlPolicy)
    obey_robots: bool = True


class SafeFetcher:
    """Fetches allowed URLs politely. Thread-safe; share one per process."""

    def __init__(
        self,
        config: FetcherConfig | None = None,
        *,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.config = config or FetcherConfig()
        self._sleep = sleep
        self._clock = clock
        self._limiter = limiter or RateLimiter(
            self.config.request_interval, clock=clock, sleep=sleep
        )
        self._client = httpx2.Client(
            transport=transport or default_transport(),
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            follow_redirects=False,
            timeout=httpx2.Timeout(self.config.timeout),
            trust_env=False,
        )
        self._robots: dict[str, _RobotsEntry] = {}
        self._robots_lock = threading.Lock()

    def close(self) -> None:
        self._client.close()

    # -- public API -------------------------------------------------------------

    def get(self, url: str, *, max_bytes: int, policy: UrlPolicy | None = None) -> FetchResult:
        """GET a URL and read the whole body (at most ``max_bytes``)."""
        with self.stream(url, max_bytes=max_bytes, policy=policy) as (result, chunks):
            result.content = b"".join(chunks)
        return result

    def get_json(self, url: str, *, max_bytes: int, policy: UrlPolicy | None = None) -> Any:
        return self.get(url, max_bytes=max_bytes, policy=policy).json()

    @contextmanager
    def stream(
        self, url: str, *, max_bytes: int, policy: UrlPolicy | None = None
    ) -> Iterator[tuple[FetchResult, Iterator[bytes]]]:
        """Open a URL and yield ``(result, chunks)``; the body is capped and timed."""
        check_cancellation()
        policy = policy or self.config.policy
        response, final_url = self._open_following_redirects(url, policy)
        try:
            check_cancellation()
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise FetchError(
                    "too_large",
                    f"The file is larger than the {max_bytes}-byte limit.",
                    url=final_url,
                )
            result = FetchResult(final_url, response.status_code, dict(response.headers))
            yield result, self._capped(response, final_url, max_bytes)
        except httpx2.TimeoutException as exc:
            raise FetchError("timeout", "The server took too long to send data.", url=url) from exc
        except httpx2.TransportError as exc:
            raise FetchError("connection_error", "The download was interrupted.", url=url) from exc
        finally:
            response.close()

    # -- internals ----------------------------------------------------------------

    def _capped(self, response: httpx2.Response, url: str, max_bytes: int) -> Iterator[bytes]:
        deadline = self._clock() + self.config.file_total_seconds
        total = 0
        for chunk in _raw_chunks(response):
            check_cancellation()
            total += len(chunk)
            if total > max_bytes:
                raise FetchError(
                    "too_large", f"The file is larger than the {max_bytes}-byte limit.", url=url
                )
            if self._clock() > deadline:
                raise FetchError("timeout", "The download took longer than allowed.", url=url)
            yield chunk
        check_cancellation()

    def _open_following_redirects(self, url: str, policy: UrlPolicy) -> tuple[httpx2.Response, str]:
        current = policy.check(url)
        for _hop in range(MAX_REDIRECTS + 1):
            check_cancellation()
            self._check_robots(current)
            response = self._send_with_retries(current)
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                response.close()
                if not location:
                    raise FetchError(
                        "http_" + str(response.status_code),
                        "A redirect had no target.",
                        url=current,
                    )
                current = policy.check(urljoin(current, location))
                continue
            if response.status_code >= 400:
                status = response.status_code
                response.close()
                raise FetchError(
                    f"http_{status}",
                    f"The server answered HTTP {status}.",
                    url=current,
                    status=status,
                )
            return response, current
        raise FetchError("too_many_redirects", "Too many redirects.", url=url)

    def _send_with_retries(self, url: str) -> httpx2.Response:
        host = urlsplit(url).hostname or ""
        attempt = 0
        while True:
            check_cancellation()
            self._limiter.wait(host)
            check_cancellation()
            delay: float | None = None
            try:
                request = self._client.build_request("GET", url)
                response = self._client.send(request, stream=True)
            except ProxyConfiguredError as exc:
                raise FetchError("proxy_not_supported", PROXY_MESSAGE, url=url) from exc
            except PrivateAddressError as exc:
                raise FetchError(
                    "private_address", "The host resolves to a non-public address.", url=url
                ) from exc
            except httpx2.TimeoutException as exc:
                if attempt >= len(RETRY_DELAYS):
                    raise FetchError(
                        "timeout", "The server did not respond in time.", url=url
                    ) from exc
            except httpx2.TransportError as exc:
                if isinstance(exc.__cause__, PrivateAddressError) or isinstance(
                    exc.__context__, PrivateAddressError
                ):
                    raise FetchError(
                        "private_address", "The host resolves to a non-public address.", url=url
                    ) from exc
                if attempt >= len(RETRY_DELAYS):
                    raise FetchError("connection_error", "Could not connect.", url=url) from exc
            else:
                if (event := _cancel_event.get()) is not None and event.is_set():
                    response.close()
                    raise ImportCancelled()
                if response.status_code not in RETRYABLE_STATUS or attempt >= len(RETRY_DELAYS):
                    return response
                delay = _retry_after(response.headers.get("retry-after"))
                response.close()
            _pause(delay if delay is not None else RETRY_DELAYS[attempt], self._sleep)
            attempt += 1

    def _check_robots(self, url: str) -> None:
        if not self.config.obey_robots:
            return
        parts = urlsplit(url)
        host = parts.hostname or ""
        with self._robots_lock:
            entry = self._robots.get(host)
            if entry is None or self._clock() - entry.fetched_at > entry.ttl:
                entry = self._fetch_robots(host)
                self._robots[host] = entry
        if entry.unreachable:
            raise FetchError(
                "robots_unreachable",
                "The site's robots.txt could not be read, so nothing is fetched from it for now.",
                url=url,
            )
        if not entry.parser.can_fetch(USER_AGENT, url):
            raise FetchError("robots_disallowed", "robots.txt does not allow this URL.", url=url)

    def _fetch_robots(self, host: str) -> _RobotsEntry:
        """Fetch and parse robots.txt, following RFC 9309's failure rules.

        * 2xx: parsed and obeyed.
        * 401/403: treated as disallow-all (stricter than the RFC requires).
        * Other 4xx ("unavailable"): no rules, allow all.
        * 5xx after retries, or the server cannot be reached: disallow all (fail closed).
          A 5xx is cached briefly; a connection failure is not cached at all, so the
          next request asks again.
        """
        robots_url = f"https://{host}/robots.txt"
        parser = urllib.robotparser.RobotFileParser(robots_url)
        try:
            response = self._send_with_retries(robots_url)
        except FetchError as exc:
            if exc.code not in {"connection_error", "timeout"}:
                raise  # e.g. private_address: a policy refusal, reported as such
            raise FetchError(
                "robots_unreachable",
                "The site's robots.txt could not be reached, so nothing is fetched from it.",
                url=robots_url,
            ) from exc
        now = self._clock()
        try:
            status = response.status_code
            if status >= 500:
                parser.disallow_all = True
                return _RobotsEntry(parser, now, ROBOTS_ERROR_TTL_SECONDS, unreachable=True)
            if status in {401, 403}:
                parser.disallow_all = True
            elif status >= 400 or status in {301, 302, 303, 307, 308}:
                parser.allow_all = True
            else:
                body = b""
                for chunk in _raw_chunks(response):
                    check_cancellation()
                    body += chunk
                    if len(body) > 512 * 1024:
                        break
                parser.parse(body.decode("utf-8", "replace").splitlines())
        finally:
            response.close()
        return _RobotsEntry(parser, now)


def _raw_chunks(response: httpx2.Response) -> Iterator[bytes]:
    # Responses that are already in memory (e.g. from a mock transport) cannot be
    # streamed a second time; slice their content instead.
    if response.is_stream_consumed:
        content = response.content
        for start in range(0, len(content), CHUNK_SIZE):
            yield content[start : start + CHUNK_SIZE]
        return
    yield from response.iter_raw()


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return min(float(value), MAX_RETRY_AFTER)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, min(when.timestamp() - time.time(), MAX_RETRY_AFTER))
