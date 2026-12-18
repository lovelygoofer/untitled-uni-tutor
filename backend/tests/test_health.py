from pathlib import Path

from app.db.session import create_db_engine
from app.services.health import get_head_revision
from tests.conftest import build_client


def test_health_reports_ok_when_database_is_migrated(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"]["name"] == "Untitled Uni Tutor"
    assert body["app"]["environment"] == "test"
    assert body["database"]["status"] == "ok"
    assert body["database"]["error"] is None
    assert body["database"]["current_revision"] == get_head_revision()
    assert body["database"]["migrations_up_to_date"] is True
    assert body["checked_at"]


def test_health_is_degraded_when_migrations_have_not_run(database_url):
    # A brand-new, empty database is reachable but has no schema yet.
    for client in build_client(create_db_engine(database_url)):
        body = client.get("/api/health").json()

    assert body["status"] == "degraded"
    assert body["database"]["status"] == "ok"
    assert body["database"]["current_revision"] is None
    assert body["database"]["migrations_up_to_date"] is False


def test_health_is_degraded_when_database_cannot_be_opened(tmp_path: Path):
    # A directory cannot be opened as a SQLite file, so connecting fails for real.
    unopenable = tmp_path / "not-a-database"
    unopenable.mkdir()
    engine = create_db_engine(f"sqlite:///{unopenable}")

    for client in build_client(engine):
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["database"]["status"] == "unavailable"
    assert "unable to open database file" in body["database"]["error"]
    assert body["database"]["migrations_up_to_date"] is None


def test_cors_allows_local_frontend(client):
    response = client.get("/api/health", headers={"Origin": "http://localhost:3000"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_cors_rejects_unknown_origin(client):
    response = client.get("/api/health", headers={"Origin": "http://evil.example"})

    assert "access-control-allow-origin" not in response.headers
