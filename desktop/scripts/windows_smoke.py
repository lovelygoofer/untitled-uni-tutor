"""Install-and-launch check of the Windows desktop app on a real Windows machine (#54).

    python desktop/scripts/windows_smoke.py --installer OLD.exe --upgrade NEW.exe
        [--ui-check desktop/scripts/ui_check.mjs] [--screenshots DIR]

Used by .github/workflows/desktop.yml on a fresh windows-latest runner. It changes the
machine (installs, launches, upgrades and uninstalls the app, and seeds a synthetic
data folder), so run it only on a disposable machine or VM. It refuses to start if
the per-user data folder already exists.

Steps, each failing loudly:
 1. seed %LOCALAPPDATA%\\UntitledUniTutor with an invented course at an older schema;
 2. silent per-user install; shortcut and installation folder checks;
 3. launch from the installed executable; the backend becomes ready, migrates with a
    backup, listens on 127.0.0.1 only, keeps the U5 checks, and serves the frontend;
 4. the frontend changes a course page through the bundled backend (Playwright);
 5. close the window: the shell and backend both exit;
 6. relaunch: the change is still there; a second launch reports "already running";
 7. silent upgrade to a newer installer: data kept, new version runs;
 8. installed files hold no secrets, databases or .env files;
 9. silent uninstall, even with "delete application data" ticked: the program is
    gone, the data folder and database are kept.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import winreg  # this check only runs on Windows
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from scripts.desktop_fixture import COURSE_ID, ITEM_ID  # noqa: E402
from scripts.desktop_fixture import create as create_fixture  # noqa: E402

LOCAL = Path(os.environ["LOCALAPPDATA"])
DATA = LOCAL / "UntitledUniTutor"
LOG = DATA / "logs" / "backend.log"
EXE_NAME = "untitled-uni-tutor.exe"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
CANARY = os.environ.get("UUT_SECRET_CANARY", "")
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def step(text: str) -> None:
    print(f"\n=== {text}", flush=True)


def check(condition: bool, text: str) -> None:
    print(("PASS " if condition else "FAIL ") + text, flush=True)
    if not condition:
        raise SystemExit(f"check failed: {text}")


def request(
    url: str, method: str = "GET", body: dict | None = None, headers: dict | None = None
) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, method=method, data=data, headers=headers or {})
    try:
        with NO_PROXY.open(req, timeout=15) as response:
            raw = response.read().decode()
            status = response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read().decode(), error.code
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def u5(origin: str) -> dict:
    return {
        "Origin": origin,
        "Content-Type": "application/json",
        "X-Requested-With": "untitled-uni-tutor",
    }


def installed() -> dict:
    """The app's per-user uninstall registry entry."""
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as root:
        for index in range(winreg.QueryInfoKey(root)[0]):
            name = winreg.EnumKey(root, index)
            with winreg.OpenKey(root, name) as key:
                try:
                    display = winreg.QueryValueEx(key, "DisplayName")[0]
                except OSError:
                    continue
                if display == "Untitled Uni Tutor":
                    values = {}
                    for value in ("DisplayVersion", "InstallLocation", "UninstallString"):
                        try:
                            values[value] = winreg.QueryValueEx(key, value)[0]
                        except OSError:
                            values[value] = None
                    return values
    return {}


def install_dir() -> Path:
    entry = installed()
    location = (entry.get("InstallLocation") or "").strip('"')
    if location and (Path(location) / EXE_NAME).is_file():
        return Path(location)
    matches = [p.parent for p in LOCAL.rglob(EXE_NAME) if DATA not in p.parents]
    check(len(matches) == 1, f"one installed {EXE_NAME} found ({matches})")
    return matches[0]


def run_installer(installer: Path) -> None:
    result = subprocess.run([str(installer.resolve()), "/S"], timeout=600)
    check(result.returncode == 0, f"silent install of {installer.name} exits 0")
    time.sleep(3)


def log_events(offset: int) -> list[dict]:
    if not LOG.exists():
        return []
    text = LOG.read_bytes()[offset:].decode("utf-8", "replace")
    events = []
    for line in text.splitlines():
        if line.startswith("[desktop] "):
            try:
                events.append(json.loads(line.removeprefix("[desktop] ")))
            except ValueError:
                pass
    return events


def log_size() -> int:
    return LOG.stat().st_size if LOG.exists() else 0


def launch(exe: Path, until: set[str], timeout: float = 240) -> tuple[subprocess.Popen, list]:
    offset = log_size()
    process = subprocess.Popen([str(exe)], cwd=exe.parent)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        events = log_events(offset)
        if any(e.get("event") in until for e in events):
            return process, events
        if process.poll() is not None:
            break
        time.sleep(0.5)
    print(LOG.read_text("utf-8", "replace")[-4000:] if LOG.exists() else "(no log)")
    raise SystemExit(f"the app did not reach {until}")


def backend_pids() -> list[int]:
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq uut-backend.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
    ).stdout
    return [int(row.split('","')[1]) for row in out.splitlines() if row.startswith('"uut-backend')]


def listening(port: int) -> list[str]:
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    return [
        line.split()[1]
        for line in out.splitlines()
        if "LISTENING" in line and line.split()[1].endswith(f":{port}")
    ]


def close_window(process: subprocess.Popen) -> None:
    """Close the window the way a user does (WM_CLOSE), not by killing it."""
    subprocess.run(["taskkill", "/PID", str(process.pid)], capture_output=True)
    try:
        process.wait(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        raise SystemExit("the app did not close after WM_CLOSE") from None


def close(process: subprocess.Popen) -> None:
    close_window(process)
    deadline = time.monotonic() + 30
    while backend_pids() and time.monotonic() < deadline:
        time.sleep(0.5)
    check(not backend_pids(), "closing the window stops the backend")


def screenshot(folder: Path | None, name: str) -> None:
    if folder is None:
        return
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{name}.png"
    script = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
        "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
        "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
        "$g=[System.Drawing.Graphics]::FromImage($i);"
        "$g.CopyFromScreen($b.Left,$b.Top,0,0,$i.Size);"
        f"$i.Save('{target}');"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True)
    print(f"screenshot: {target} ({target.exists()})")


def completion(base: str) -> str:
    status, course = request(f"{base}/api/courses/{COURSE_ID}")
    check(status == 200, "course is readable through the bundled backend")
    return {i["id"]: i for i in course["syllabus"]}[ITEM_ID]["completion_status"]


def scan_installed(folder: Path) -> None:
    from scan_secrets import scan

    problems = scan([folder])
    check(not problems, f"no API keys, canary, databases or .env files installed {problems}")


def backend_command_lines() -> list[str]:
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='uut-backend.exe'\" "
        "| ForEach-Object { $_.CommandLine }"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True
    ).stdout
    return [line for line in out.splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--upgrade", type=Path, required=True)
    parser.add_argument("--upgrade-version", required=True)
    parser.add_argument("--ui-check", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()

    step("1. seed an existing data folder (older schema, synthetic course)")
    if DATA.exists():
        raise SystemExit(f"{DATA} exists; this check only runs on a clean machine")
    create_fixture(DATA, revision="0009")
    check((DATA / "app.db").is_file(), f"seeded {DATA / 'app.db'}")
    if CANARY:
        # A key the user configured: it must reach neither logs nor command lines.
        (DATA / "settings.env").write_text(f"APP_AI_ANTHROPIC_API_KEY={CANARY}\n")

    step("2. silent per-user install")
    run_installer(args.installer)
    folder = install_dir()
    exe = folder / EXE_NAME
    check(exe.is_file(), f"installed executable {exe}")
    check(DATA not in folder.parents and folder != DATA, "installation and data folders differ")
    check((folder / "backend" / "uut-backend.exe").is_file(), "bundled backend installed")
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
    shortcuts = list(start_menu.rglob("Untitled Uni Tutor*.lnk"))
    check(bool(shortcuts), f"Start Menu shortcut {shortcuts}")
    first_version = installed().get("DisplayVersion")
    print("installed version:", first_version, "at", folder)

    step("3. launch from the installed executable")
    process, events = launch(exe, {"ready", "error"})
    kinds = [e["event"] for e in events]
    check("ready" in kinds, f"backend ready ({kinds})")
    migrating = next(e for e in events if e["event"] == "migrating")
    check(Path(migrating["backup"]).is_file(), f"backup before migration {migrating['backup']}")
    check(Path(migrating["backup"]).parent == DATA / "backups", "backup is in the data folder")
    ready = next(e for e in events if e["event"] == "ready")
    base, port = ready["url"].rstrip("/"), ready["port"]
    check(base == f"http://127.0.0.1:{port}", f"loopback URL {base}")
    check(listening(port) == [f"127.0.0.1:{port}"], f"listens on 127.0.0.1 only: {listening(port)}")
    status, health = request(f"{base}/api/health")
    check(status == 200 and health["status"] == "ok", f"health ok {health}")
    check(health["database"]["migrations_up_to_date"] is True, "schema up to date")
    status, page = request(f"{base}/courses/{COURSE_ID}")
    check(status == 200 and "<html" in str(page).lower(), "frontend served by the backend")
    check(
        request(f"{base}/", headers={"Host": "evil.example"})[0] == 400, "U5: foreign Host refused"
    )
    foreign = u5("http://localhost:3000")
    check(
        request(f"{base}/api/imports", "POST", {}, foreign)[0] == 403, "U5: foreign Origin refused"
    )
    no_header = {"Origin": base, "Content-Type": "application/json"}
    check(
        request(f"{base}/api/imports", "POST", {}, no_header)[0] == 403,
        "U5: request header required",
    )
    check((DATA / "app.db").is_file() and (DATA / "storage").is_dir(), "data in %LOCALAPPDATA%")
    command_lines = backend_command_lines()
    print("backend command line:", command_lines)
    check(bool(command_lines), "backend process found")
    check(not any(CANARY and CANARY in line for line in command_lines), "no key on command line")
    time.sleep(3)
    screenshot(args.screenshots, "1-launched")

    step("4. the frontend changes data through the bundled backend")
    check(completion(base) == "not_started", "page starts not done")
    if args.ui_check:
        result = subprocess.run(["node", str(args.ui_check), base, COURSE_ID], timeout=180)
        check(result.returncode == 0, "Playwright UI check against the bundled app")
    else:
        status, _ = request(
            f"{base}/api/syllabus-items/{ITEM_ID}",
            "PATCH",
            {"completion_status": "completed"},
            u5(base),
        )
        check(status == 200, "page marked done through the API")
    check(completion(base) == "completed", "change saved")

    step("5. close the window")
    close(process)
    check(not listening(port), "port closed after exit")

    step("6. relaunch: data persists; a second copy is refused")
    process, events = launch(exe, {"ready", "error"})
    database = next(e for e in events if e["event"] == "database")
    check(database["action"] == "current", "no migration on relaunch")
    base = next(e for e in events if e["event"] == "ready")["url"].rstrip("/")
    check(completion(base) == "completed", "change kept across restart")
    second, second_events = launch(exe, {"error"}, timeout=120)
    errors = [e for e in second_events if e["event"] == "error"]
    check(errors and errors[0]["code"] == "already_running", f"second copy refused {errors}")
    time.sleep(2)
    screenshot(args.screenshots, "2-second-copy")
    if second.poll() is None:
        close_window(second)
    check(completion(base) == "completed", "first copy unaffected by the second")
    close(process)

    step("7. silent upgrade")
    db_before = sqlite3.connect(DATA / "app.db").execute("SELECT count(*) FROM courses").fetchone()
    run_installer(args.upgrade)
    check(
        installed().get("DisplayVersion") == args.upgrade_version,
        f"version {first_version} -> {installed().get('DisplayVersion')}",
    )
    folder = install_dir()
    exe = folder / EXE_NAME
    process, events = launch(exe, {"ready", "error"})
    base = next(e for e in events if e["event"] == "ready")["url"].rstrip("/")
    check(completion(base) == "completed", "data kept across upgrade")
    db_after = sqlite3.connect(DATA / "app.db").execute("SELECT count(*) FROM courses").fetchone()
    check(db_before == db_after, "course count unchanged by upgrade")
    screenshot(args.screenshots, "3-upgraded")
    close(process)

    step("8. installed files hold no secrets")
    scan_installed(folder)

    if CANARY:
        logs = "".join(p.read_text("utf-8", "replace") for p in (DATA / "logs").glob("*"))
        check(CANARY not in logs, "the configured API key is not in the logs")

    step("9. silent uninstall keeps academic data")
    uninstaller = folder / "uninstall.exe"
    check(uninstaller.is_file(), f"uninstaller {uninstaller}")
    # /DELETEAPPDATA ticks "Delete the application data": even then, academic data stays.
    subprocess.run([str(uninstaller), "/S", "/DELETEAPPDATA"], timeout=300)
    deadline = time.monotonic() + 60
    while (folder / EXE_NAME).exists() and time.monotonic() < deadline:
        time.sleep(1)
    check(not (folder / EXE_NAME).exists(), "program removed")
    check((DATA / "app.db").is_file(), "database kept after uninstall")
    with sqlite3.connect(DATA / "app.db") as connection:
        row = connection.execute(
            "SELECT completion_status FROM syllabus_items WHERE id = ?", (ITEM_ID,)
        ).fetchone()
    check(row == ("completed",), "academic data intact after uninstall")
    check(any((DATA / "backups").glob("app-0009-*.db")), "migration backup kept")
    print("\nALL DESKTOP CHECKS PASSED")


if __name__ == "__main__":
    main()
