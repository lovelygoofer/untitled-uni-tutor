"""U5 boundary tests; mutation routes exist only in this test module."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.serve import run

ORIGIN = "http://localhost:3000"
HEADERS = {
    "Origin": ORIGIN,
    "Content-Type": "application/json",
    "X-Requested-With": "untitled-uni-tutor",
}


@pytest.fixture
def local_client():
    app = create_app(Settings(env="test"))

    @app.api_route("/api/test-write", methods=["POST", "PUT", "PATCH", "DELETE"])
    def write():
        return {"called": True}

    return TestClient(app, base_url="http://localhost:8000")


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_allowed_write(local_client, method):
    response = local_client.request(method, "/api/test-write", headers=HEADERS, json={})
    assert response.json() == {"called": True}


@pytest.mark.parametrize(
    ("header", "value", "status", "code"),
    [
        ("Origin", None, 403, "invalid_origin"),
        ("Origin", "null", 403, "invalid_origin"),
        ("Origin", "http://localhost:3001", 403, "invalid_origin"),
        ("Origin", "http://evil.example", 403, "invalid_origin"),
        ("Origin", ORIGIN + ", http://evil.example", 403, "invalid_origin"),
        ("Content-Type", None, 415, "json_required"),
        ("Content-Type", "text/plain", 415, "json_required"),
        ("Content-Type", "application/x-www-form-urlencoded", 415, "json_required"),
        ("Content-Type", "multipart/form-data", 415, "json_required"),
        ("Content-Type", "application/jsonx", 415, "json_required"),
        ("X-Requested-With", None, 403, "request_header_required"),
        ("X-Requested-With", "wrong", 403, "request_header_required"),
    ],
)
def test_rejected_write(local_client, header, value, status, code):
    headers = dict(HEADERS)
    if value is None:
        del headers[header]
    else:
        headers[header] = value
    response = local_client.post("/api/test-write", headers=headers, content=b"{}")
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "localhost.evil.example",
        "localhost:9000",
        "localhost:8000,evil.example",
        "localhost:8000@evil.example",
    ],
)
def test_bad_host(local_client, host):
    response = local_client.get("/api/openapi.json", headers={"Host": host})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_host"


def test_duplicate_origin(local_client):
    headers = [*HEADERS.items(), ("Origin", ORIGIN)]
    assert local_client.post("/api/test-write", headers=headers).status_code == 403


def test_forwarded_host_not_trusted(local_client):
    response = local_client.get(
        "/api/openapi.json", headers={"Host": "evil.example", "X-Forwarded-Host": "localhost:8000"}
    )
    assert response.status_code == 400


def test_preflight(local_client):
    headers = {
        "Origin": ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-requested-with",
    }
    response = local_client.options("/api/test-write", headers=headers)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    headers["Origin"] = "http://evil.example"
    assert local_client.options("/api/test-write", headers=headers).status_code == 403


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.1", "evil.example"])
def test_unsafe_binding_rejected(host):
    with pytest.raises(ValidationError):
        Settings(bind_host=host)


@pytest.mark.parametrize("origin", ["*", "null", "http://evil.example", "http://localhost:3000/"])
def test_unsafe_origin_configuration_rejected(origin):
    with pytest.raises(ValidationError):
        Settings(cors_origins=origin)


def test_launcher_disables_proxy_headers(monkeypatch):
    calls = []
    monkeypatch.setattr("app.serve.uvicorn.run", lambda *args, **kwargs: calls.append(kwargs))
    run(Settings(env="test"))
    assert calls == [{"host": "127.0.0.1", "port": 8000, "reload": False, "proxy_headers": False}]


def test_production_refused():
    with pytest.raises(RuntimeError, match="authenticated"):
        run(Settings(env="production"))
