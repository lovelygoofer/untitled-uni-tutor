"""End-to-end check of in-app updates on a real Windows machine.

    python desktop/scripts/windows_update_check.py --installer OLD.exe --update NEW.exe
        --update-version 0.1.1 --foreign-signature OTHER.sig --ui desktop/scripts/update_ui.mjs
        [--screenshots DIR]

Used by .github/workflows/desktop.yml after windows_smoke.py, on a disposable runner.
OLD.exe must be built to check http://127.0.0.1:8765/latest.json and to trust the test
key that signed NEW.exe (``NEW.exe.sig``); OTHER.sig is NEW.exe signed by a different
key. The script serves releases from a local test server (update_server.py) and drives
the app's own window over the DevTools protocol (update_ui.mjs).

Steps, each failing loudly:
 1. install OLD over an existing data folder; remember the user's data;
 2. start with the update service unreachable: the app works, no banner, Settings explains;
 3. no release published (404), malformed metadata, and the same version: no update offered;
 4. an update whose signature is from another key: refused, nothing installed;
 5. an interrupted download: refused, nothing installed; "Later" hides the banner;
 6. the real update, confirmed in the banner: the app closes, the installer runs, the
    new version reopens and reports the update; every piece of user data is unchanged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from windows_smoke import (  # noqa: E402
    DATA,
    EXE_NAME,
    ITEM_ID,
    backend_pids,
    check,
    completion,
    install_dir,
    installed,
    launch,
    log_events,
    log_size,
    run_installer,
    screenshot,
    step,
)

PORT = 8765
CDP_PORT = 9333


def app_pids() -> list[int]:
    out = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
    ).stdout
    return [int(row.split('","')[1]) for row in out.splitlines() if row.startswith(f'"{EXE_NAME}')]


def snapshot() -> dict:
    """The user's data as it should survive an update."""
    with sqlite3.connect(DATA / "app.db") as db:
        tables = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'"
            )
        ]
        counts = {
            table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] for table in tables
        }
        item = db.execute(
            "SELECT completion_status FROM syllabus_items WHERE id = ?", (ITEM_ID,)
        ).fetchone()
        revision = db.execute("SELECT version_num FROM alembic_version").fetchone()
    settings = DATA / "settings.env"
    storage = sorted(
        (str(p.relative_to(DATA)), hashlib.sha256(p.read_bytes()).hexdigest())
        for p in (DATA / "storage").rglob("*")
        if p.is_file()
    )
    return {
        "counts": counts,
        "item": item,
        "revision": revision,
        "settings": hashlib.sha256(settings.read_bytes()).hexdigest()
        if settings.exists()
        else None,
        "storage": storage,
        "created": (DATA / "app.db").stat().st_ctime,
        "backups": sorted(p.name for p in (DATA / "backups").glob("*")),
    }


def ui(args, base: str, action: str, text: str | None = None) -> None:
    command = ["node", str(args.ui), str(CDP_PORT), base, action] + ([text] if text else [])
    result = subprocess.run(command, timeout=600)
    check(result.returncode == 0, f"app window: {action} {text or ''}".strip())


def write_manifest(server: Path, installer: Path, version: str, signature: str) -> None:
    (server / "latest.json").write_text(
        json.dumps(
            {
                "version": version,
                "notes": "Test release",
                "pub_date": "2026-01-01T00:00:00Z",
                "platforms": {
                    "windows-x86_64": {
                        "signature": signature,
                        "url": f"http://127.0.0.1:{PORT}/files/{installer.name}",
                    }
                },
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--update", type=Path, required=True)
    parser.add_argument("--update-version", required=True)
    parser.add_argument("--foreign-signature", type=Path, required=True)
    parser.add_argument("--ui", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()

    server = Path(tempfile.mkdtemp(prefix="uut-updates-"))
    (server / "files").mkdir()
    shutil.copy2(args.update, server / "files" / args.update.name)
    good_signature = Path(f"{args.update}.sig").read_text().strip()
    foreign_signature = args.foreign_signature.read_text().strip()
    # The app's own window is driven over the DevTools protocol; the variable is
    # inherited by the app the installer reopens.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"

    step("1. install the version that checks for updates, over existing data")
    check((DATA / "app.db").is_file(), "existing data folder from earlier use")
    run_installer(args.installer)
    exe = install_dir() / EXE_NAME
    old_version = installed().get("DisplayVersion")
    print("installed version:", old_version)
    before = snapshot()
    print("user data:", json.dumps(before, indent=1)[:1500])

    step("2. update service unreachable at startup")
    process, events = launch(exe, {"ready", "error"})
    check("ready" in [e["event"] for e in events], "app starts while the update service is down")
    base = next(e for e in events if e["event"] == "ready")["url"].rstrip("/")
    check(completion(base) == before["item"][0], "the app works normally")
    ui(args, base, "settings", "Couldn't reach the update service")
    ui(args, base, "no-banner")
    screenshot(args.screenshots, "u1-service-down")

    server_process = subprocess.Popen(
        [sys.executable, str(HERE / "update_server.py"), str(server), "--port", str(PORT)]
    )
    try:
        time.sleep(2)
        step("3. no update offered: no release, malformed metadata, same version")
        ui(args, base, "check", "no release information")
        (server / "latest.json").write_text('{"version": "9.9.9", "platforms": {')
        ui(args, base, "check", "can't read")
        write_manifest(server, args.update, old_version, good_signature)
        ui(args, base, "check", "Up to date")
        ui(args, base, "no-banner")

        step("4. an update signed by a different key is refused")
        write_manifest(server, args.update, args.update_version, foreign_signature)
        ui(args, base, "check", f"Version {args.update_version} available")
        ui(args, base, "banner", f"Version {args.update_version} is ready to install")
        ui(args, base, "install", "could not be verified")
        check(installed().get("DisplayVersion") == old_version, "nothing installed")
        check(completion(base) == before["item"][0], "the app keeps working")
        screenshot(args.screenshots, "u2-signature-refused")

        step("5. an interrupted download is refused; Later hides the banner")
        write_manifest(server, args.update, args.update_version, good_signature)
        ui(args, base, "check", f"Version {args.update_version} available")
        (server / "interrupt").touch()
        ui(args, base, "banner", "Download and install")
        ui(args, base, "install", "download was interrupted")
        (server / "interrupt").unlink()
        check(installed().get("DisplayVersion") == old_version, "nothing installed")
        ui(args, base, "postpone")
        ui(args, base, "no-banner")

        step("6. the real update, confirmed by the user (from Settings, after Later)")
        ui(args, base, "check", f"Version {args.update_version} available")
        offset = log_size()
        ui(args, base, "install-and-exit")
        try:
            process.wait(timeout=120)
        except subprocess.TimeoutExpired:
            raise SystemExit("the app did not close for the installer") from None
        check(True, "the app closed for the installer")
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            if installed().get("DisplayVersion") == args.update_version and app_pids():
                break
            time.sleep(2)
        check(
            installed().get("DisplayVersion") == args.update_version,
            f"version {old_version} -> {installed().get('DisplayVersion')}",
        )
        check(bool(app_pids()), "the installer reopened the app")
        deadline = time.monotonic() + 240
        ready = []
        while time.monotonic() < deadline and not ready:
            ready = [e for e in log_events(offset) if e.get("event") == "ready"]
            time.sleep(1)
        check(bool(ready), "the updated app's backend is ready")
        base = ready[-1]["url"].rstrip("/")
        ui(args, base, "banner", f"Updated to version {args.update_version}")
        screenshot(args.screenshots, "u3-updated")
        ui(args, base, "dismiss")
        check(completion(base) == before["item"][0], "progress kept across the update")
    finally:
        server_process.terminate()

    for pid in app_pids():
        subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True)
    deadline = time.monotonic() + 60
    while (app_pids() or backend_pids()) and time.monotonic() < deadline:
        time.sleep(1)
    check(not app_pids() and not backend_pids(), "the updated app and its backend closed")

    after = snapshot()
    for key in ("counts", "item", "revision", "settings", "storage", "created"):
        check(after[key] == before[key], f"user data unchanged by the update: {key}")
    check(set(before["backups"]) <= set(after["backups"]), "existing backups kept")
    print("\nALL UPDATE CHECKS PASSED")


if __name__ == "__main__":
    main()
