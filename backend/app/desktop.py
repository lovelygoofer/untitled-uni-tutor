"""Backend launcher for the Windows desktop app (#54).

The desktop shell (``desktop/src-tauri``) starts this as a child process. It:

1. uses one per-user data folder for the database, course files, caches and logs
   (never the installation folder), and holds a lock on it so two copies of the app
   cannot share one database;
2. binds a free loopback port itself, so no other program can take it in between;
3. migrates the database, copying it to ``backups/`` first whenever it changes it,
   and refuses a database written by a newer version instead of touching it;
4. serves the API and the static frontend on that one loopback origin, keeping the
   U5 Host/Origin checks of ``app.core.local_security``;
5. stops when its standard input closes, which happens when the desktop app exits
   (or is killed), so the backend never outlives its window.

Progress goes to standard output as one JSON object per line; logs go to standard
error. Nothing secret is printed, and nothing secret is accepted on the command line:
API keys live in ``settings.env`` inside the data folder (or the environment).

Browser development is unchanged: ``python -m app.serve`` still runs the backend.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import multiprocessing
import os
import socket
import sqlite3
import sys
import threading
import time
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

APP_DIR_NAME = "UntitledUniTutor"
DATA_DIR_ENV = "UUT_DATA_DIR"
SETTINGS_FILE = "settings.env"
LOOPBACK = "127.0.0.1"

# Exit codes the desktop shell maps to messages (desktop/src-tauri/src/backend.rs).
EXIT_FAILED = 1
EXIT_ALREADY_RUNNING = 3
EXIT_DATABASE_NEWER = 4
EXIT_MIGRATION_FAILED = 5


class LaunchError(Exception):
    def __init__(self, code: str, message: str, exit_code: int = EXIT_FAILED) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code


def emit(event: str, out: IO[str] | None = None, **fields: Any) -> None:
    """One JSON line on standard output for the desktop shell."""
    stream = out or sys.stdout
    if stream is None:  # a windowed process without a console
        return
    try:
        stream.write(json.dumps({"event": event, **fields}) + "\n")
        stream.flush()
    except (BrokenPipeError, OSError, ValueError):
        pass  # the desktop shell has gone; it no longer needs progress


def default_data_dir() -> Path:
    """The per-user data folder: ``%LOCALAPPDATA%\\UntitledUniTutor`` on Windows.

    Local (not Roaming) application data: the database and course files can be large
    and must not be synchronised between machines by a domain profile.
    """
    override = os.environ.get(DATA_DIR_ENV)
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return (Path(base) / APP_DIR_NAME).resolve()


@dataclass(frozen=True)
class DataLayout:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "app.db"

    @property
    def storage(self) -> Path:
        return self.root / "storage"

    @property
    def work(self) -> Path:
        return self.root / "tmp"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def settings_file(self) -> Path:
        return self.root / SETTINGS_FILE

    @property
    def lock_file(self) -> Path:
        return self.root / "app.lock"

    def create(self) -> None:
        for folder in (self.root, self.storage, self.work, self.cache, self.backups, self.logs):
            folder.mkdir(parents=True, exist_ok=True)


class DataDirLock:
    """An exclusive, non-blocking lock on the data folder, released by the OS on exit."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.handle: IO[bytes] | None = None

    def acquire(self) -> bool:
        handle = open(self.path, "a+b")  # noqa: SIM115 - held for the process lifetime
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self) -> None:
        if self.handle is None:
            return
        with contextlib.suppress(OSError):
            if sys.platform == "win32":
                import msvcrt

                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        self.handle.close()
        self.handle = None


def configure_environment(layout: DataLayout, port: int, frontend_dir: Path | None) -> None:
    """Point the settings at the data folder; these override ``settings.env``.

    Real environment variables take priority over the env file, so a ``settings.env``
    can add API keys and preferences but cannot move the data, the frontend, the bind
    address or the allowed origin.
    """
    origin = f"http://{LOOPBACK}:{port}"
    os.environ.update(
        {
            "APP_ENV_FILE": str(layout.settings_file),
            "APP_ENV": "development",
            "APP_DATABASE_URL": f"sqlite:///{layout.database.as_posix()}",
            "APP_STORAGE_DIR": str(layout.storage),
            "APP_WORK_DIR": str(layout.work),
            "APP_CACHE_DIR": str(layout.cache),
            "APP_BIND_HOST": LOOPBACK,
            "APP_BIND_PORT": str(port),
            "APP_CORS_ORIGINS": origin,
        }
    )
    if frontend_dir is not None:
        os.environ["APP_FRONTEND_DIR"] = str(frontend_dir)
    else:
        os.environ.pop("APP_FRONTEND_DIR", None)


def check_paths_inside(settings: Any, layout: DataLayout) -> None:
    """Refuse to start if any data path left the data folder (e.g. a stray override)."""
    root = layout.root.resolve()
    from sqlalchemy.engine import make_url

    database = Path(make_url(settings.resolved_database_url).database or "")
    for path in (
        database,
        settings.resolved_storage_dir,
        settings.resolved_work_dir,
        settings.resolved_cache_dir,
    ):
        if not Path(path).resolve().is_relative_to(root):
            raise LaunchError("bad_paths", f"A data path is outside the data folder: {path}")


def backup_database(database: Path, backups: Path, label: str) -> Path:
    """A consistent copy of the SQLite database (online backup API), never overwriting."""
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = backups / f"app-{label}-{stamp}.db"
    counter = 1
    while target.exists():
        counter += 1
        target = backups / f"app-{label}-{stamp}-{counter}.db"
    source = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    try:
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()
    return target


@dataclass(frozen=True)
class DatabaseOutcome:
    action: str  # "created" | "current" | "migrated"
    from_revision: str | None
    to_revision: str | None
    backup: Path | None


def prepare_database(database: Path, backups: Path, out: IO[str] | None = None) -> DatabaseOutcome:
    """Create or migrate the database to this version's schema, safely.

    * no database yet: create it at the latest schema;
    * already current: change nothing;
    * older: copy it to ``backups/`` first, then migrate;
    * written by a newer version (unknown revision) or not this app's database:
      refuse, leaving the file untouched.
    """
    from alembic import command
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from alembic.util import CommandError

    from app.core.config import BACKEND_DIR
    from app.db.session import create_db_engine

    url = f"sqlite:///{database.as_posix()}"
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    script = ScriptDirectory.from_config(config)
    head = script.get_current_head()

    existed = database.exists() and database.stat().st_size > 0
    current: str | None = None
    if existed:
        engine = create_db_engine(url)
        try:
            with engine.connect() as connection:
                current = MigrationContext.configure(connection).get_current_revision()
                tables = set(connection.dialect.get_table_names(connection))
        finally:
            engine.dispose()
        if current is None and tables - {"alembic_version"}:
            raise LaunchError(
                "database_unknown",
                f"{database} is not an Untitled Uni Tutor database. It was left unchanged.",
                EXIT_MIGRATION_FAILED,
            )
        if current == head:
            return DatabaseOutcome("current", current, head, None)
        if current is not None:
            try:
                script.get_revision(current)
            except CommandError:
                raise LaunchError(
                    "database_newer",
                    "Your data was saved by a newer version of Untitled Uni Tutor. "
                    "Install that version (or a later one) again; your data was not changed.",
                    EXIT_DATABASE_NEWER,
                ) from None

    backup = None
    if existed:
        backup = backup_database(database, backups, current or "unversioned")
        emit("migrating", out, from_revision=current, to_revision=head, backup=str(backup))
    try:
        command.upgrade(config, "head")
    except Exception as exc:
        restore = f" A copy from before the update is at {backup}." if backup else ""
        raise LaunchError(
            "migration_failed",
            f"Updating your data to this version failed ({type(exc).__name__}).{restore}",
            EXIT_MIGRATION_FAILED,
        ) from exc
    return DatabaseOutcome("migrated" if existed else "created", current, head, backup)


def bind_socket(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sock.bind((LOOPBACK, port))
    sock.listen(128)
    sock.set_inheritable(False)
    return sock


def wait_until_healthy(server: Any, port: int, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not server.should_exit:
        if server.started:
            request = urllib.request.Request(f"http://{LOOPBACK}:{port}/api/health")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with contextlib.suppress(OSError, ValueError):
                with opener.open(request, timeout=5) as response:
                    if json.load(response).get("status") == "ok":
                        return True
        time.sleep(0.1)
    return False


def watch_stdin(server: Any, stream: IO[str]) -> None:
    """Stop the server when the desktop shell closes our standard input."""
    with contextlib.suppress(Exception):
        for line in stream:
            if line.strip() == "shutdown":
                break
    server.should_exit = True


@contextlib.contextmanager
def held_lock(layout: DataLayout) -> Iterator[None]:
    lock = DataDirLock(layout.lock_file)
    if not lock.acquire():
        raise LaunchError(
            "already_running",
            "Untitled Uni Tutor is already running. Switch to its open window.",
            EXIT_ALREADY_RUNNING,
        )
    try:
        yield
    finally:
        lock.release()


def bundled_frontend_dir() -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] / "frontend"))
    candidate = base / "frontend" if getattr(sys, "frozen", False) else base / "out"
    return candidate if (candidate / "index.html").is_file() else None


def run(args: argparse.Namespace) -> int:
    layout = DataLayout(Path(args.data_dir).resolve() if args.data_dir else default_data_dir())
    layout.create()
    frontend = Path(args.frontend_dir).resolve() if args.frontend_dir else bundled_frontend_dir()
    with held_lock(layout):
        sock = bind_socket(args.port)
        port = sock.getsockname()[1]
        configure_environment(layout, port, frontend)

        import uvicorn

        from app.core.config import Settings, get_settings

        # Also when the config module was imported before the environment was set.
        Settings.model_config["env_file"] = layout.settings_file
        get_settings.cache_clear()
        settings = get_settings()
        check_paths_inside(settings, layout)
        emit("starting", data_dir=str(layout.root), version=_version())
        outcome = prepare_database(layout.database, layout.backups)
        emit("database", action=outcome.action, revision=outcome.to_revision)

        from app.main import create_app

        config = uvicorn.Config(
            create_app(settings),
            host=LOOPBACK,
            port=port,
            proxy_headers=False,
            server_header=False,
            access_log=False,
            log_level="info",
            lifespan="on",
        )
        server = uvicorn.Server(config)
        if args.stdin_shutdown:
            threading.Thread(target=watch_stdin, args=(server, sys.stdin), daemon=True).start()

        def announce() -> None:
            if wait_until_healthy(server, port):
                emit("ready", url=f"http://{LOOPBACK}:{port}/", port=port)
            elif not server.should_exit:
                emit("error", code="unhealthy", message="The local backend did not become ready.")
                server.should_exit = True

        threading.Thread(target=announce, daemon=True).start()
        server.run(sockets=[sock])
        emit("stopped")
        return 0


def self_check() -> int:
    """Packaging check: parse a DOCX and a PDF in the spawned worker, then exit.

    The worker re-runs this executable (multiprocessing ``spawn``), which is the part
    of a frozen build most likely to break. Uses only generated, invented files.
    """
    import tempfile

    import docx
    import pypdfium2

    from app.services.extraction.types import ExtractionLimits, ParseHints
    from app.services.extraction.worker import WorkerJob, run_in_worker

    marker = "Desktop packaging self-check"
    results = {}
    with tempfile.TemporaryDirectory(prefix="uut-self-check-") as folder:
        work = Path(folder)
        document = docx.Document()
        document.add_paragraph(marker)
        document.save(work / "check.docx")
        pdf = pypdfium2.PdfDocument.new()
        pdf.new_page(200, 200)
        pdf.save(work / "check.pdf")
        pdf.close()
        for kind in ("docx", "pdf"):
            job = WorkerJob(
                kind, str(work / f"check.{kind}"), ExtractionLimits(), ParseHints(), 2048, folder
            )
            output = run_in_worker(job, timeout_seconds=120)
            results[kind] = output.status
            if kind == "docx" and marker not in " ".join(block.text for block in output.blocks):
                results[kind] = f"{output.status} (text missing)"
    ok = results.get("docx") != "failed" and "missing" not in results["docx"]
    ok = ok and results.get("pdf") != "failed"
    emit("self_check", ok=ok, results=results)
    return 0 if ok else EXIT_FAILED


def _version() -> str:
    from app.core.config import APP_VERSION

    return APP_VERSION


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Untitled Uni Tutor desktop backend.")
    parser.add_argument("--data-dir", help=f"Data folder (default: ${DATA_DIR_ENV} or per-user)")
    parser.add_argument("--frontend-dir", help="Static frontend export to serve")
    parser.add_argument("--port", type=int, default=0, help="Loopback port (default: any free)")
    parser.add_argument("--self-check", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--stdin-shutdown",
        action="store_true",
        help="Stop when standard input closes (used by the desktop shell)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()  # the extraction worker spawns this executable
    args = parse_args(argv)
    if args.self_check:
        return self_check()
    try:
        return run(args)
    except LaunchError as exc:
        emit("error", code=exc.code, message=exc.message)
        print(f"error: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except OSError as exc:
        emit("error", code="os_error", message=f"The local backend could not start: {exc}")
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
