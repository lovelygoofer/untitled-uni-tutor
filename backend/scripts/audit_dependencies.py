"""Repeatable licence and bundled-binary check for the document-extraction stack.

Decision F2 asks for the parser packages and their bundled native binaries to be
re-audited whenever a pin or a platform wheel changes. This script compares what is
installed with the reviewed baseline in ``dependency-audit.json`` and fails on any
difference, so a change cannot slip through unreviewed:

* every audited package is installed at the reviewed version, matching its pin in
  ``requirements.txt``;
* its declared licence is unchanged;
* every runtime dependency of the audited packages is itself in the baseline;
* the licence markers found inside its native binaries (for example a statically
  linked GNU libiconv) match what was reviewed for this platform.

It reads package metadata and scans binaries for text; it never imports or runs them.
A passing run is not legal advice: a new finding still needs a person to review it
(see docs/EXTRACTION.md), and then ``--update`` records the reviewed state.

Usage, from ``backend/``::

    python scripts/audit_dependencies.py            # check; exit 1 on any difference
    python scripts/audit_dependencies.py --report   # also print the full inventory
    python scripts/audit_dependencies.py --update   # record the current state (after review)
"""

from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import re
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
BASELINE = BACKEND / "dependency-audit.json"
REQUIREMENTS = BACKEND / "requirements.txt"

NATIVE = re.compile(r"\.(so(\.\d+)*|pyd|dll|dylib)$", re.IGNORECASE)
# Text that points at copyleft code inside a binary. A hit is a prompt to review.
MARKERS: dict[str, re.Pattern[bytes]] = {
    "libiconv": re.compile(rb"libiconv"),
    "gpl-text": re.compile(rb"GNU General Public License|\bGPL-?[23]"),
    "lgpl-text": re.compile(rb"GNU Lesser General Public License|\bLGPL"),
}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pinned_versions() -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*([A-Za-z0-9_.-]+)(\[[^\]]*\])?==([^\s;#]+)", line)
        if match:
            pins[canonical(match.group(1))] = match.group(3)
    return pins


def declared_license(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    text = meta.get("License-Expression") or meta.get("License") or ""
    text = text.strip().splitlines()[0] if text.strip() else ""
    if not text:
        classifiers = [c for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
        text = "; ".join(c.split(" :: ")[-1] for c in classifiers)
    return text


def runtime_requirements(dist: metadata.Distribution) -> list[str]:
    """Names of the dependencies this platform installs (extras are left out)."""
    try:
        from packaging.requirements import Requirement
    except ImportError:  # pragma: no cover - packaging ships with pytest and pip
        Requirement = None  # noqa: N806
    names = []
    for spec in dist.requires or []:
        if "extra ==" in spec.replace("extra==", "extra =="):
            continue
        if Requirement is not None:
            requirement = Requirement(spec)
            if requirement.marker is not None and not requirement.marker.evaluate():
                continue
            names.append(canonical(requirement.name))
        else:
            names.append(canonical(re.split(r"[\s;<>=!~\[(]", spec, maxsplit=1)[0]))
    return names


def binary_markers(dist: metadata.Distribution) -> tuple[list[str], list[str]]:
    binaries, found = [], set()
    for file in dist.files or []:
        if not NATIVE.search(str(file)):
            continue
        binaries.append(str(file))
        data = Path(str(file.locate())).read_bytes()
        found.update(name for name, pattern in MARKERS.items() if pattern.search(data))
    return sorted(binaries), sorted(found)


def inspect(name: str) -> dict[str, Any] | None:
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return None
    binaries, markers = binary_markers(dist)
    return {
        "version": dist.version,
        "license": declared_license(dist),
        "requires": runtime_requirements(dist),
        "binaries": binaries,
        "markers": markers,
    }


def check(baseline: dict[str, Any], *, report: bool) -> list[str]:
    problems: list[str] = []
    pins = pinned_versions()
    packages: dict[str, Any] = baseline["packages"]
    for name, reviewed in packages.items():
        current = inspect(name)
        if current is None:
            problems.append(f"{name}: not installed")
            continue
        if report:
            print(f"{name} {current['version']}  licence: {current['license']}")
            for binary in current["binaries"]:
                print(f"    native: {binary}")
            print(f"    markers: {', '.join(current['markers']) or 'none'}")
        if current["version"] != reviewed["version"]:
            problems.append(
                f"{name}: installed {current['version']}, reviewed {reviewed['version']}"
            )
        pin = pins.get(name)
        if pin is not None and pin != reviewed["version"]:
            problems.append(
                f"{name}: pinned {pin} in requirements.txt, reviewed {reviewed['version']}"
            )
        if current["license"] != reviewed["license"]:
            problems.append(
                f"{name}: licence now {current['license']!r}, reviewed {reviewed['license']!r}"
            )
        for dependency in current["requires"]:
            if dependency not in packages:
                problems.append(f"{name}: depends on {dependency}, which has not been reviewed")
        by_platform: dict[str, list[str]] = reviewed.get("markers", {})
        if sys.platform not in by_platform:
            problems.append(
                f"{name}: binaries not yet reviewed on {sys.platform} "
                f"(found markers: {current['markers'] or 'none'})"
            )
        elif current["markers"] != sorted(by_platform[sys.platform]):
            problems.append(
                f"{name}: binary markers on {sys.platform} are {current['markers']}, "
                f"reviewed {sorted(by_platform[sys.platform])}"
            )
    return problems


def update(baseline: dict[str, Any]) -> None:
    for name, reviewed in baseline["packages"].items():
        current = inspect(name)
        if current is None:
            raise SystemExit(f"{name} is not installed; cannot record it")
        reviewed["version"] = current["version"]
        reviewed["license"] = current["license"]
        reviewed.setdefault("markers", {})[sys.platform] = current["markers"]
    BASELINE.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    print(f"Recorded the current state for {sys.platform} in {BASELINE.name}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", action="store_true", help="print the full inventory")
    parser.add_argument("--update", action="store_true", help="record the reviewed state")
    args = parser.parse_args()
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    if args.update:
        update(baseline)
        return 0
    problems = check(baseline, report=args.report)
    if problems:
        print("Dependency audit: differences from the reviewed baseline:")
        for problem in problems:
            print(f"  - {problem}")
        print("Review them (docs/EXTRACTION.md, decision F2), then run with --update.")
        return 1
    print(f"Dependency audit: {len(baseline['packages'])} packages match the reviewed baseline "
          f"on {sys.platform}.")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
