"""``GET /`` identifies the backend and links to health, docs and the frontend (#81)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import APP_VERSION, Settings, get_settings
from app.main import create_app


def client_for(settings: Settings) -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app, base_url="http://localhost:8000")


@pytest.fixture
def client(tmp_path) -> Iterator[TestClient]:
    settings = Settings(env="test", storage_dir=tmp_path / "s", cache_dir=tmp_path / "c")
    with client_for(settings) as c:
        yield c


def test_root_is_a_landing_page_with_health_docs_and_frontend_links(client):
    response = client.get("/", headers={"Accept": "text/html"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "script" not in response.headers["content-security-policy"]
    html = response.text
    assert "Untitled Uni Tutor backend API" in html
    assert f"version {APP_VERSION}" in html
    assert 'href="/api/health"' in html and 'href="/api/docs"' in html
    assert 'href="http://localhost:3000"' in html
    assert "the development default" in html
    assert "<script" not in html
    # The page does not check the database, so it says nothing about its health.
    lowered = html.lower()
    assert "database is" not in lowered and "healthy" not in lowered
    assert client.head("/").status_code == 200


def test_json_clients_get_the_same_links(client):
    data = client.get("/", headers={"Accept": "application/json"}).json()
    assert data == {
        "name": "Untitled Uni Tutor",
        "service": "backend API",
        "version": APP_VERSION,
        "status": "running",
        "health": "/api/health",
        "docs": "/api/docs",
        "frontend": "http://localhost:3000",
        "frontend_is_default": True,
    }


def test_the_configured_frontend_address_is_used_and_escaped(tmp_path):
    settings = Settings(
        env="test",
        storage_dir=tmp_path / "s",
        cache_dir=tmp_path / "c",
        cors_origins="http://127.0.0.1:4321,http://localhost:3000",
        ai_anthropic_api_key="sk-test-never-shown",
    )
    with client_for(settings) as client:
        html = client.get("/").text
    assert 'href="http://127.0.0.1:4321"' in html
    assert "APP_CORS_ORIGINS" in html and "development default" not in html
    assert "sk-test-never-shown" not in html


def test_health_and_docs_still_work(client):
    assert client.get("/api/health").status_code in {200, 503}
    assert client.get("/api/health").json()["app"]["name"] == "Untitled Uni Tutor"
    docs = client.get("/api/docs")
    assert docs.status_code == 200 and "swagger" in docs.text.lower()
    assert client.get("/api/openapi.json").status_code == 200
    assert "/" not in client.get("/api/openapi.json").json()["paths"]


def test_other_unknown_paths_still_answer_404(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_the_local_host_check_still_applies(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
