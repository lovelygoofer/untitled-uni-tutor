"""The importer's HTTP client: URL policy, address checks, politeness, limits."""

from __future__ import annotations

import httpx2
import pytest

from app.services.net.safe_http import (
    USER_AGENT,
    FetcherConfig,
    FetchError,
    PublicOnlyTransport,
    RateLimiter,
    SafeFetcher,
    UrlPolicy,
    _retry_after,
    is_public_address,
)


def fetcher_for(handler, **config) -> tuple[SafeFetcher, list[float]]:
    sleeps: list[float] = []
    fetcher = SafeFetcher(
        FetcherConfig(**config), transport=httpx2.MockTransport(handler), sleep=sleeps.append
    )
    return fetcher, sleeps


def robots_ok(handler):
    def wrapped(request):
        if request.url.path == "/robots.txt":
            return httpx2.Response(404)
        return handler(request)

    return wrapped


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://ocw.mit.edu/courses/x/", "https://ocw.mit.edu/courses/x/"),
        ("https://OCW.MIT.EDU/a?b=1#frag", "https://ocw.mit.edu/a?b=1"),
        ("https://ocw.mit.edu:443/a", "https://ocw.mit.edu/a"),
    ],
)
def test_allowed_urls_are_normalized(url, expected):
    assert UrlPolicy().check(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/",
        "https://ocw.mit.edu.evil.example/",
        "https://user:pw@ocw.mit.edu/",
        "https://ocw.mit.edu:8080/",
        "ftp://ocw.mit.edu/",
        "file:///etc/passwd",
        "https://127.0.0.1/",
        "https://www.youtube.com/watch?v=x",
        "not a url",
    ],
)
def test_disallowed_urls_are_refused(url):
    with pytest.raises(FetchError) as err:
        UrlPolicy().check(url)
    assert err.value.code == "url_not_allowed"


def test_suffix_hosts_allow_subdomains_only_when_configured():
    policy = UrlPolicy().with_hosts(suffixes=["archive.org"])
    assert policy.check("https://ia800.us.archive.org/x.mp4")
    with pytest.raises(FetchError):
        UrlPolicy().check("https://archive.org/x")


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("18.9.22.169", True),
        ("2606:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("::1", False),
        ("fd00::1", False),
        ("fe80::1", False),
        ("224.0.0.1", False),
        ("0.0.0.0", False),
        ("::ffff:127.0.0.1", False),
        ("100.64.0.1", False),
    ],
)
def test_public_address_check(address, public):
    assert is_public_address(address) is public


def test_hosts_resolving_to_private_addresses_are_never_contacted():
    connected = []

    def resolver(host, port):
        connected.append(host)
        return ["127.0.0.1"]

    fetcher = SafeFetcher(
        FetcherConfig(), transport=PublicOnlyTransport(resolver), sleep=lambda s: None
    )
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/courses/x/data.json", max_bytes=100)
    assert err.value.code == "private_address"
    assert connected == ["ocw.mit.edu"]


def test_mixed_public_and_private_answers_are_refused():
    fetcher = SafeFetcher(
        FetcherConfig(),
        transport=PublicOnlyTransport(lambda h, p: ["18.9.22.169", "10.0.0.1"]),
        sleep=lambda s: None,
    )
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/", max_bytes=100)
    assert err.value.code == "private_address"


def test_requests_carry_only_the_generic_user_agent():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx2.Response(200, json={"ok": True})

    fetcher, _ = fetcher_for(robots_ok(handler))
    assert fetcher.get_json("https://ocw.mit.edu/x", max_bytes=100) == {"ok": True}
    request = seen[-1]
    assert request.headers["user-agent"] == USER_AGENT
    assert "personal local course import" in USER_AGENT
    assert "@" not in USER_AGENT
    assert "cookie" not in request.headers


def test_redirects_are_checked_hop_by_hop():
    def handler(request):
        if request.url.path == "/a":
            return httpx2.Response(301, headers={"location": "/b"})
        if request.url.path == "/b":
            return httpx2.Response(302, headers={"location": "http://169.254.169.254/latest"})
        return httpx2.Response(200)

    fetcher, _ = fetcher_for(robots_ok(handler))
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/a", max_bytes=100)
    assert err.value.code == "url_not_allowed"


def test_redirect_loops_stop():
    fetcher, _ = fetcher_for(
        robots_ok(lambda r: httpx2.Response(302, headers={"location": r.url.path + "x"}))
    )
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/a", max_bytes=100)
    assert err.value.code == "too_many_redirects"


def test_declared_and_actual_sizes_are_capped():
    fetcher, _ = fetcher_for(
        robots_ok(
            lambda r: httpx2.Response(200, headers={"content-length": "5000"}, content=b"x" * 5000)
        )
    )
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/big", max_bytes=100)
    assert err.value.code == "too_large"

    fetcher, _ = fetcher_for(
        robots_ok(lambda r: httpx2.Response(200, content=iter([b"x" * 80] * 3)))
    )
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/stream", max_bytes=100)
    assert err.value.code == "too_large"


def test_retries_use_backoff_and_retry_after():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx2.Response(429, headers={"retry-after": "7"})
        if calls["n"] == 2:
            return httpx2.Response(503)
        return httpx2.Response(200, content=b"ok")

    fetcher, sleeps = fetcher_for(robots_ok(handler))
    assert fetcher.get("https://ocw.mit.edu/x", max_bytes=100).content == b"ok"
    assert 7.0 in sleeps and 8.0 in sleeps


def test_retries_give_up_after_three():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx2.Response(500)

    fetcher, sleeps = fetcher_for(robots_ok(handler))
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/x", max_bytes=100)
    assert err.value.code == "http_500"
    assert calls["n"] == 4
    assert {2.0, 8.0, 30.0} <= set(sleeps)


def test_client_errors_are_not_retried_and_mark_unavailable():
    fetcher, sleeps = fetcher_for(robots_ok(lambda r: httpx2.Response(403)))
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/x", max_bytes=100)
    assert err.value.unavailable
    assert not [s for s in sleeps if s >= 2]


def test_robots_disallow_is_obeyed_and_cached():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx2.Response(200, content=b"ok")

    fetcher, _ = fetcher_for(handler)
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/private/x", max_bytes=100)
    assert err.value.code == "robots_disallowed"
    fetcher.get("https://ocw.mit.edu/public", max_bytes=100)
    assert calls.count("/robots.txt") == 1
    assert "/private/x" not in calls


def test_rate_limiter_spaces_requests_per_host():
    now = [100.0]
    sleeps: list[float] = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(1.0, clock=lambda: now[0], sleep=sleep)
    limiter.wait("ocw.mit.edu")
    limiter.wait("ocw.mit.edu")
    limiter.wait("other.example")
    limiter.wait("ocw.mit.edu")
    assert sleeps == [1.0, 1.0]


def test_retry_after_is_capped():
    assert _retry_after("10") == 10.0
    assert _retry_after("100000") == 300.0
    assert _retry_after("garbage") is None
    assert _retry_after(None) is None


@pytest.mark.parametrize("status", [500, 503])
def test_robots_server_error_blocks_the_page(status):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx2.Response(status)
        return httpx2.Response(200, content=b"ok")

    fetcher, _ = fetcher_for(handler)
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/courses/x/", max_bytes=100)
    assert err.value.code == "robots_unreachable"
    assert "/courses/x/" not in calls
    # Cached briefly: a second page does not hammer robots.txt again.
    before = calls.count("/robots.txt")
    with pytest.raises(FetchError):
        fetcher.get("https://ocw.mit.edu/courses/y/", max_bytes=100)
    assert calls.count("/robots.txt") == before


def test_robots_server_error_is_asked_again_after_a_short_wait():
    now = [0.0]
    state = {"robots": 503}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx2.Response(state["robots"])
        return httpx2.Response(200, content=b"ok")

    fetcher = SafeFetcher(
        FetcherConfig(),
        transport=httpx2.MockTransport(handler),
        sleep=lambda s: None,
        clock=lambda: now[0],
    )
    with pytest.raises(FetchError):
        fetcher.get("https://ocw.mit.edu/a", max_bytes=100)
    state["robots"] = 404
    now[0] += 16 * 60
    assert fetcher.get("https://ocw.mit.edu/a", max_bytes=100).content == b"ok"


def test_robots_unreachable_blocks_the_page():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            raise httpx2.ConnectError("down", request=request)
        return httpx2.Response(200, content=b"ok")

    fetcher, _ = fetcher_for(handler)
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/courses/x/", max_bytes=100)
    assert err.value.code == "robots_unreachable"
    assert "/courses/x/" not in calls


def test_robots_not_found_allows_the_page():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx2.Response(404)
        return httpx2.Response(200, content=b"ok")

    fetcher, _ = fetcher_for(handler)
    assert fetcher.get("https://ocw.mit.edu/courses/x/", max_bytes=100).content == b"ok"


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"])
def test_a_configured_proxy_is_refused_before_any_connection(monkeypatch, name):
    import socket

    for var in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(name, "http://proxy.example:3128")

    def no_network(*args, **kwargs):
        raise AssertionError("no connection or lookup may happen with a proxy configured")

    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)

    fetcher = SafeFetcher(FetcherConfig(), sleep=lambda s: None)
    with pytest.raises(FetchError) as err:
        fetcher.get("https://ocw.mit.edu/courses/x/", max_bytes=100)
    assert err.value.code == "proxy_not_supported"
    assert "proxy" in err.value.message.lower()


def test_without_a_proxy_the_pinning_transport_is_used(monkeypatch):
    from app.services.net.safe_http import default_transport

    for var in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    assert isinstance(default_transport(), PublicOnlyTransport)
