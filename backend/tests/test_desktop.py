"""Desktop backend launcher (#54): data folder, migrations, frontend, lifecycle."""

import json
import os
import sqlite3
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app import desktop
from app.core.config import BACKEND_DIR, Settings
from app.main import create_app
from scripts.desktop_fixture import COURSE_ID, ITEM_ID, ITEM_TITLE
from scripts.desktop_fixture import create as create_fixture

U5 = {
    "X-Requested-With": "untitled-uni-tutor",
    "Content-Type": "application/json",
}


def head_revision() -> str:
    from alembic.script import ScriptDirectory

    return ScriptDirectory(str(BACKEND_DIR / "alembic")).get_current_head()


def revision_of(database: Path) -> str:
    with sqlite3.connect(database) as connection:
        return connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]


@pytest.fixture
def frontend(tmp_path: Path) -> Path:
    root = tmp_path / "out"
    (root / "courses" / "_").mkdir(parents=True)
    (root / "_next" / "static").mkdir(parents=True)
    (root / "index.html").write_text("<p>dashboard</p>")
    (root / "404.html").write_text("<p>not found</p>")
    (root / "courses.html").write_text("<p>courses</p>")
    (root / "courses" / "_.html").write_text("<p>course page</p>")
    (root / "courses" / "_.txt").write_text("rsc course")
    (root / "courses" / "_" / "__next._tree.txt").write_text("rsc tree")
    (root / "courses" / "__next.courses.__PAGE__.txt").write_text("rsc courses")
    (root / "courses" / "import.html").write_text("<p>import</p>")
    (root / "_next" / "static" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside the frontend folder")
    return root


class TestDataFolder:
    def test_windows_default_is_local_app_data(self, monkeypatch, tmp_path):
        monkeypatch.delenv(desktop.DATA_DIR_ENV, raising=False)
        monkeypatch.setattr(desktop.sys, "platform", "win32")
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        assert desktop.default_data_dir() == (tmp_path / "Local" / "UntitledUniTutor").resolve()

    def test_override_for_tests_and_portable_use(self, monkeypatch, tmp_path):
        monkeypatch.setenv(desktop.DATA_DIR_ENV, str(tmp_path / "elsewhere"))
        assert desktop.default_data_dir() == (tmp_path / "elsewhere").resolve()

    def test_every_data_path_is_inside_the_data_folder(self, monkeypatch, tmp_path):
        layout = desktop.DataLayout(tmp_path / "data")
        layout.create()
        layout.settings_file.write_text(
            # settings.env can add preferences, but cannot move data or widen access.
            "APP_DATABASE_URL=sqlite:///C:/elsewhere.db\nAPP_STORAGE_DIR=/elsewhere\n"
            "APP_BIND_HOST=::1\nAPP_CORS_ORIGINS=http://localhost:3000\n"
            "APP_AI_PROVIDER=fake\n"
        )
        monkeypatch.setattr(desktop.os, "environ", dict(os.environ))
        desktop.configure_environment(layout, 51234, None)
        settings = Settings(_env_file=layout.settings_file)
        desktop.check_paths_inside(settings, layout)
        database = make_url(settings.resolved_database_url).database
        assert Path(database) == layout.database  # "C:" is encoded in the URL on Windows
        assert settings.resolved_storage_dir == layout.storage
        assert settings.bind_host == "127.0.0.1" and settings.bind_port == 51234
        assert settings.cors_origin_list == ["http://127.0.0.1:51234"]
        assert settings.ai_provider == "fake"

    def test_refuses_paths_outside(self, tmp_path):
        layout = desktop.DataLayout(tmp_path / "data")
        settings = Settings(
            database_url=f"sqlite:///{(tmp_path / 'other.db').as_posix()}",
            storage_dir=layout.storage,
            work_dir=layout.work,
            cache_dir=layout.cache,
        )
        with pytest.raises(desktop.LaunchError) as error:
            desktop.check_paths_inside(settings, layout)
        assert error.value.code == "bad_paths"

    def test_one_app_per_data_folder(self, tmp_path):
        first = desktop.DataDirLock(tmp_path / "app.lock")
        second = desktop.DataDirLock(tmp_path / "app.lock")
        assert first.acquire()
        try:
            # flock is per open file description, so this also holds within one process.
            assert not second.acquire()
        finally:
            first.release()
        assert second.acquire()
        second.release()


class TestDatabase:
    def test_creates_a_new_database(self, tmp_path):
        outcome = desktop.prepare_database(tmp_path / "app.db", tmp_path / "backups")
        assert outcome.action == "created" and outcome.backup is None
        assert revision_of(tmp_path / "app.db") == head_revision()
        assert list((tmp_path / "backups").glob("*")) == []

    def test_current_database_is_left_alone(self, tmp_path):
        database = create_fixture(tmp_path)
        before = database.read_bytes()
        outcome = desktop.prepare_database(database, tmp_path / "backups")
        assert outcome.action == "current" and outcome.backup is None
        assert database.read_bytes() == before

    def test_older_database_is_backed_up_then_migrated(self, tmp_path):
        database = create_fixture(tmp_path, revision="0009")
        events: list[dict] = []

        class Sink:
            def write(self, line):
                events.append(json.loads(line))

            def flush(self):
                pass

        outcome = desktop.prepare_database(database, tmp_path / "backups", Sink())
        assert outcome.action == "migrated" and outcome.from_revision == "0009"
        assert revision_of(database) == head_revision()
        assert revision_of(outcome.backup) == "0009"
        assert outcome.backup.parent == tmp_path / "backups"
        with sqlite3.connect(outcome.backup) as connection:
            assert connection.execute("SELECT title FROM syllabus_items").fetchone() == (
                ITEM_TITLE,
            )
        with sqlite3.connect(database) as connection:
            assert connection.execute("SELECT id FROM courses").fetchone() == (COURSE_ID,)
        assert events[0]["event"] == "migrating" and events[0]["backup"] == str(outcome.backup)

    def test_backups_never_overwrite_each_other(self, tmp_path):
        database = create_fixture(tmp_path / "d")
        first = desktop.backup_database(database, tmp_path / "b", "x")
        second = desktop.backup_database(database, tmp_path / "b", "x")
        assert first != second and first.exists() and second.exists()

    def test_newer_database_is_refused_untouched(self, tmp_path):
        database = create_fixture(tmp_path)
        with sqlite3.connect(database) as connection:
            connection.execute("UPDATE alembic_version SET version_num = '9999'")
        before = database.read_bytes()
        with pytest.raises(desktop.LaunchError) as error:
            desktop.prepare_database(database, tmp_path / "backups")
        assert error.value.code == "database_newer"
        assert error.value.exit_code == desktop.EXIT_DATABASE_NEWER
        assert database.read_bytes() == before

    def test_foreign_database_is_refused_untouched(self, tmp_path):
        database = tmp_path / "app.db"
        with sqlite3.connect(database) as connection:
            connection.execute("CREATE TABLE notes (x TEXT)")
        before = database.read_bytes()
        with pytest.raises(desktop.LaunchError) as error:
            desktop.prepare_database(database, tmp_path / "backups")
        assert error.value.code == "database_unknown"
        assert database.read_bytes() == before


class TestFrontendOnTheApiOrigin:
    @pytest.fixture
    def client(self, frontend, tmp_path):
        settings = Settings(
            env="test",
            database_url=f"sqlite:///{(tmp_path / 'f.db').as_posix()}",
            bind_port=51234,
            cors_origins="http://127.0.0.1:51234",
            frontend_dir=frontend,
        )
        with TestClient(create_app(settings), base_url="http://127.0.0.1:51234") as client:
            yield client

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("/", "dashboard"),
            ("/courses", "courses"),
            ("/courses/import", "import"),
            ("/courses/0b9c7a4e-1111-4222-8333-444455556666", "course page"),
            ("/courses/0b9c7a4e-1111-4222-8333-444455556666.txt", "rsc course"),
            ("/courses/0b9c7a4e-1111-4222-8333-444455556666/__next._tree.txt", "rsc tree"),
            ("/courses/__next.courses.__PAGE__.txt", "rsc courses"),
            ("/_next/static/app.js", "console.log(1)"),
        ],
    )
    def test_serves_exported_pages(self, client, path, body):
        response = client.get(path)
        assert response.status_code == 200, path
        assert body in response.text
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]

    def test_static_assets_are_immutable_and_pages_are_not(self, client):
        assert "immutable" in client.get("/_next/static/app.js").headers["cache-control"]
        assert client.get("/courses").headers["cache-control"] == "no-cache"

    @pytest.mark.parametrize(
        "path", ["/nothing", "/../secret.txt", "/%2e%2e/secret.txt", "/.hidden", "/a\\b"]
    )
    def test_unknown_and_escaping_paths_are_not_found(self, client, path):
        response = client.get(path)
        assert response.status_code == 404
        assert "outside the frontend" not in response.text

    def test_api_keeps_json_errors(self, client):
        response = client.get("/api/nope")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert client.get("/api/health").json()["status"] in {"ok", "degraded"}

    def test_u5_protections_stay_active(self, client):
        assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
        assert (
            client.post(
                "/api/imports", json={}, headers={"Content-Type": "application/json"}
            ).status_code
            == 403
        )
        foreign = {**U5, "Origin": "http://localhost:3000"}
        assert client.post("/api/imports", json={}, headers=foreign).status_code == 403
        same = {**U5, "Origin": "http://127.0.0.1:51234", "Content-Type": "text/plain"}
        assert client.post("/api/imports", content="{}", headers=same).status_code == 415

    def test_landing_page_without_a_frontend(self, tmp_path):
        settings = Settings(env="test", database_url=f"sqlite:///{(tmp_path / 'l.db').as_posix()}")
        with TestClient(create_app(settings), base_url="http://localhost:8000") as client:
            assert "Untitled Uni Tutor" in client.get("/", headers={"Accept": "text/html"}).text

    def test_requires_an_export(self, tmp_path):
        with pytest.raises(RuntimeError):
            create_app(Settings(env="test", frontend_dir=tmp_path))


def start(data_dir: Path, frontend: Path) -> tuple[subprocess.Popen, dict]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("APP_")}
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.desktop",
            "--data-dir",
            str(data_dir),
            "--frontend-dir",
            str(frontend),
            "--stdin-shutdown",
        ],
        cwd=BACKEND_DIR,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    events = {}
    for line in process.stdout:
        event = json.loads(line)
        events[event["event"]] = event
        if event["event"] in {"ready", "error"}:
            break
    return process, events


def call(url: str, method: str = "GET", body: dict | None = None) -> dict:
    origin = url.split("/api/")[0]
    request = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={**U5, "Origin": origin} if body is not None else {},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=10) as response:
        return json.load(response)


def stop(process: subprocess.Popen) -> int:
    process.stdin.close()  # what the desktop shell does when its window closes
    return process.wait(timeout=30)


def test_lifecycle_persistence_and_single_instance(tmp_path, frontend):
    data = tmp_path / "data"
    create_fixture(data, revision="0009")

    process, events = start(data, frontend)
    try:
        assert "ready" in events, events
        base = events["ready"]["url"].rstrip("/")
        assert base.startswith("http://127.0.0.1:")
        assert events["database"]["action"] == "migrated"
        assert call(f"{base}/api/health")["database"]["migrations_up_to_date"] is True

        second, second_events = start(data, frontend)
        assert second.wait(timeout=30) == desktop.EXIT_ALREADY_RUNNING
        assert second_events["error"]["code"] == "already_running"

        call(f"{base}/api/syllabus-items/{ITEM_ID}", "PATCH", {"completion_status": "completed"})
    finally:
        assert stop(process) == 0

    process, events = start(data, frontend)
    try:
        assert events["database"]["action"] == "current"
        base = events["ready"]["url"].rstrip("/")
        course = call(f"{base}/api/courses/{COURSE_ID}")
        items = {item["id"]: item for item in course["syllabus"]}
        assert items[ITEM_ID]["completion_status"] == "completed"
    finally:
        assert stop(process) == 0
    assert len(list((data / "backups").glob("app-0009-*.db"))) == 1


def test_progress_lines_survive_a_closed_pipe():
    class Closed:
        def write(self, _line):
            raise BrokenPipeError

        def flush(self):
            raise BrokenPipeError

    desktop.emit("stopped", Closed())  # no exception: the shell has already gone
