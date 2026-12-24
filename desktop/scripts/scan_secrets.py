"""Fail if packaged files contain API keys, a build-time canary, databases or .env files.

    python desktop/scripts/scan_secrets.py FOLDER [FOLDER ...]

Used on the staged backend bundle, the frontend export and the installed app (#54).
Set UUT_SECRET_CANARY to a value that was planted in .env files and the build
environment; it must not appear in any packaged file. Archives that PyInstaller
compresses cannot be searched byte for byte; their contents come only from the data
files listed in desktop/pyinstaller/uut-backend.spec, and no .env file is among them.
"""

import os
import re
import sys
from pathlib import Path

KEY_PATTERNS = [
    re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}"),
    re.compile(rb"sk-proj-[A-Za-z0-9_-]{20,}"),
]
FORBIDDEN_NAMES = {".env", ".env.local", "settings.env"}
FORBIDDEN_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


def scan(folders: list[Path]) -> list[str]:
    canary = os.environ.get("UUT_SECRET_CANARY", "").encode()
    patterns = KEY_PATTERNS + ([re.compile(re.escape(canary))] if canary else [])
    problems = []
    count = 0
    for folder in folders:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            count += 1
            if path.name in FORBIDDEN_NAMES:
                problems.append(f"{path}: settings file packaged")
            if path.suffix in FORBIDDEN_SUFFIXES:
                problems.append(f"{path}: database packaged")
            data = path.read_bytes()
            problems += [f"{path}: matches {p.pattern[:24]!r}" for p in patterns if p.search(data)]
    print(f"scanned {count} files in {len(folders)} folder(s); canary set: {bool(canary)}")
    return problems


def main() -> None:
    folders = [Path(arg) for arg in sys.argv[1:]]
    missing = [f for f in folders if not f.is_dir()]
    if not folders or missing:
        raise SystemExit(f"usage: scan_secrets.py FOLDER...; missing: {missing}")
    problems = scan(folders)
    for problem in problems:
        print("FAIL", problem)
    if problems:
        raise SystemExit(1)
    print("PASS no secrets, databases or settings files")


if __name__ == "__main__":
    main()
