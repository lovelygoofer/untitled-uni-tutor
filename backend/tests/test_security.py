"""Local API hardening (decision U5, docs/specs/auth-multi-user.md section 10)."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import InsecureBindError, ensure_loopback_host, is_loopback_host
from app.main import create_app

HEADER = {"X-Requested-With": "untitled-uni-tutor"}


@pytest.fixture
def guarded() -> TestClient:
    app = create_app(Settings(env="test"))

    @app.post("/api/test-echo")
    def echo(payload: dict) -> dict:
        return payload

    @app.get("/api/test-ping")
    def ping() -> dict:
        return {"ok": True}

    return TestClient(app, base_url="http://localhost:8000")


def test_safe_requests_to_localhost_pass(guarded):
    assert guarded.get("/api/test-ping").status_code == 200
    assert guarded.get("/api/test-ping", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    assert guarded.get("/api/test-ping", headers={"Host": "[::1]:8000"}).status_code == 200


@pytest.mark.parametrize(
    "host", ["evil.example", "evil.example:8000", "localhost:9999", "10.0.0.5"]
)
def test_foreign_host_headers_are_rejected(guarded, host):
    response = guarded.get("/api/test-ping", headers={"Host": host})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "untrusted_host"


def test_json_post_with_header_passes(guarded):
    response = guarded.post("/api/test-echo", json={"a": 1}, headers=HEADER)
    assert response.status_code == 200 and response.json() == {"a": 1}


def test_post_without_custom_header_is_rejected(guarded):
    response = guarded.post("/api/test-echo", json={"a": 1})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "missing_csrf_header"


def test_cross_origin_form_post_is_rejected(guarded):
    response = guarded.post(
        "/api/test-echo",
        content=b"a=1",
        headers={
            "Origin": "https://evil.example",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "untrusted_origin"


def test_form_encoded_body_is_rejected_even_with_header(guarded):
    response = guarded.post(
        "/api/test-echo",
        content=b"a=1",
        headers={**HEADER, "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "unsupported_content_type"


def test_allowed_origin_passes(guarded):
    response = guarded.post(
        "/api/test-echo", json={"a": 1}, headers={**HEADER, "Origin": "http://localhost:3000"}
    )
    assert response.status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]"])
def test_loopback_hosts_are_accepted(host):
    assert is_loopback_host(host)
    ensure_loopback_host(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com", "::"])
def test_startup_refuses_non_loopback_hosts(host):
    with pytest.raises(InsecureBindError):
        ensure_loopback_host(host)
