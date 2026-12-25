"""Check or set the app version in every place it is declared.

    python desktop/scripts/version.py check [--tag v1.2.0]
    python desktop/scripts/version.py set 1.2.0

``check`` fails unless every declaration below holds the same X.Y.Z version (and, with
``--tag``, unless the tag is exactly ``v`` + that version). The release workflow runs it
on the pushed tag. ``set`` rewrites them all; use it when preparing a release, in the
release-preparation pull request, never on its own on main.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")

TEXT_FILES = {
    # file: (pattern with one group around the version, replacement template)
    "backend/app/core/config.py": (r'^APP_VERSION = "([^"]+)"$', 'APP_VERSION = "{v}"'),
    "desktop/src-tauri/Cargo.toml": (r'^version = "([^"]+)"$', 'version = "{v}"'),
    "desktop/src-tauri/Cargo.lock": (
        r'^name = "untitled-uni-tutor"\nversion = "([^"]+)"$',
        'name = "untitled-uni-tutor"\nversion = "{v}"',
    ),
}
JSON_FILES = {
    "desktop/src-tauri/tauri.conf.json": [("version",)],
    "desktop/package.json": [("version",)],
    "frontend/package.json": [("version",)],
    "desktop/package-lock.json": [("version",), ("packages", "", "version")],
    "frontend/package-lock.json": [("version",), ("packages", "", "version")],
}


def declared() -> dict[str, str]:
    found = {}
    for name, (pattern, _) in TEXT_FILES.items():
        match = re.search(pattern, (ROOT / name).read_text(encoding="utf-8"), re.MULTILINE)
        found[name] = match.group(1) if match else "(missing)"
    for name, paths in JSON_FILES.items():
        data = json.loads((ROOT / name).read_text(encoding="utf-8"))
        for path in paths:
            value = data
            for key in path:
                value = value.get(key, {}) if isinstance(value, dict) else {}
            found[f"{name}:{'.'.join(path) or 'version'}"] = (
                value if isinstance(value, str) else "(missing)"
            )
    return found


def check(tag: str | None) -> list[str]:
    found = declared()
    versions = set(found.values())
    problems = []
    if len(versions) != 1:
        problems += [f"{name}: {version}" for name, version in sorted(found.items())]
        problems.insert(0, "versions differ:")
        return problems
    (version,) = versions
    if not SEMVER.match(version):
        problems.append(f"version {version!r} is not X.Y.Z")
    if tag is not None and tag != f"v{version}":
        problems.append(f"tag {tag!r} does not match the declared version {version!r}")
    return problems


def set_version(version: str) -> None:
    """Rewrite only the version strings, keeping each file's formatting."""
    if not SEMVER.match(version):
        raise SystemExit(f"not X.Y.Z: {version}")
    for name, (pattern, template) in TEXT_FILES.items():
        path = ROOT / name
        text, count = re.subn(
            pattern,
            template.format(v=version),
            path.read_text(encoding="utf-8"),
            count=1,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise SystemExit(f"version not found in {name}")
        path.write_text(text, encoding="utf-8")
    for name, paths in JSON_FILES.items():
        path = ROOT / name
        # The declarations are the first "version" keys in these files (top level, then
        # the root package in a lockfile); the result is checked below.
        text, count = re.subn(
            r'("version":\s*")[^"]*(")',
            rf"\g<1>{version}\g<2>",
            path.read_text(encoding="utf-8"),
            count=len(paths),
        )
        if count != len(paths):
            raise SystemExit(f"version not found in {name}")
        path.write_text(text, encoding="utf-8")
    remaining = check(f"v{version}")
    if remaining:
        raise SystemExit("\n".join(["could not set every version:", *remaining]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--tag")
    s = sub.add_parser("set")
    s.add_argument("version")
    n = sub.add_parser("current", help="print the declared version (all must agree)")
    n.add_argument("--next-patch", action="store_true", help="print the next patch version instead")
    args = parser.parse_args()
    if args.command == "current":
        problems = check(None)
        if problems:
            raise SystemExit("\n".join(problems))
        version = next(iter(declared().values()))
        if args.next_patch:
            major, minor, patch = version.split(".")
            version = f"{major}.{minor}.{int(patch) + 1}"
        print(version)
        return
    if args.command == "set":
        set_version(args.version)
        print(f"set version {args.version}")
        return
    problems = check(args.tag)
    for problem in problems:
        print(problem)
    if problems:
        sys.exit(1)
    version = next(iter(declared().values()))
    print(f"OK version {version}" + (f" matches {args.tag}" if args.tag else ""))


if __name__ == "__main__":
    main()
