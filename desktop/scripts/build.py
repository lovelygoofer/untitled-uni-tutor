"""Build the Windows desktop app (#54): frontend export, backend bundle, installer.

    python desktop/scripts/build.py [--skip-frontend] [--no-bundle] [--version X.Y.Z]

Run from any folder with the backend's build environment active (``pip install -r
backend/requirements-desktop.txt``) and the frontend's and desktop's npm packages
installed. Steps:

1. ``npm run build:desktop`` in ``frontend/`` (static export to ``frontend/out``);
2. PyInstaller bundles the backend and that export into one folder;
3. the folder is staged as the Tauri resource ``desktop/src-tauri/backend-dist``;
4. ``tauri build`` compiles the shell and writes the NSIS installer to
   ``desktop/src-tauri/target/release/bundle/nsis/``.

Nothing here reads ``.env`` files or API keys; the result contains none.

Updates: when ``UUT_UPDATER_PUBKEY`` is set (the updater's public key, the content of
the ``.pub`` file), the app is built to check ``UUT_UPDATER_ENDPOINT`` (default: the
project's latest GitHub Release) and to install only updates signed by that key. If
``TAURI_SIGNING_PRIVATE_KEY`` (and ``TAURI_SIGNING_PRIVATE_KEY_PASSWORD``) is also set,
the installer is signed for the updater too (``.sig`` next to it), as releases need.
The private key is passed to ``tauri build`` only. Without a public key the app is
built without update checks. See docs/RELEASING.md.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "desktop"
TAURI = DESKTOP / "src-tauri"
WORK = DESKTOP / "build"
STAGE = TAURI / "backend-dist"
DEFAULT_ENDPOINT = (
    "https://github.com/lovelygoofer/untitled-uni-tutor/releases/latest/download/latest.json"
)
SIGNING_VARIABLES = ("TAURI_SIGNING_PRIVATE_KEY", "TAURI_SIGNING_PRIVATE_KEY_PASSWORD")
LOCAL_TEST_PREFIXES = ("http://127.0.0.1:", "http://localhost:")


def updater_config(environ: dict[str, str]) -> dict | None:
    """The config merged into ``tauri build`` for a build that checks for updates."""
    pubkey = environ.get("UUT_UPDATER_PUBKEY", "").strip()
    if not pubkey:
        return None
    endpoint = environ.get("UUT_UPDATER_ENDPOINT", "").strip() or DEFAULT_ENDPOINT
    updater: dict = {
        "pubkey": pubkey,
        "endpoints": [endpoint],
        # A small progress window; the user has already confirmed the update.
        "windows": {"installMode": "passive"},
        # The signature must name the version latest.json announces, so an older signed
        # installer can't be offered under a newer version number.
        "requireSignedVersion": True,
    }
    if endpoint.startswith(LOCAL_TEST_PREFIXES):
        # Only for update tests against a server on this machine.
        updater["dangerousInsecureTransportProtocol"] = True
    elif not endpoint.startswith("https://"):
        raise SystemExit(f"The update endpoint must use https: {endpoint}")
    # With the private key, the installer is also signed so that other copies can update
    # to it (releases). Without it, this copy still checks for and verifies updates.
    sign = bool(environ.get("TAURI_SIGNING_PRIVATE_KEY"))
    return {"bundle": {"createUpdaterArtifacts": sign}, "plugins": {"updater": updater}}


def run(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print("+", " ".join(command), flush=True)
    executable = shutil.which(command[0]) or command[0]
    subprocess.run([executable, *command[1:]], cwd=cwd, check=True, env=env)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-frontend", action="store_true")
    parser.add_argument("--skip-backend", action="store_true")
    parser.add_argument("--no-bundle", action="store_true", help="compile without an installer")
    parser.add_argument("--version", help="override the app version (upgrade tests)")
    args = parser.parse_args()

    # The signing key is for ``tauri build`` only, never the frontend or backend builds.
    unsigned_env = {k: v for k, v in os.environ.items() if k not in SIGNING_VARIABLES}

    if not args.skip_frontend:
        run(["npm", "run", "build:desktop"], ROOT / "frontend", unsigned_env)

    if not args.skip_backend:
        run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--clean",
                "--distpath",
                str(WORK / "dist"),
                "--workpath",
                str(WORK / "work"),
                str(DESKTOP / "pyinstaller" / "uut-backend.spec"),
            ],
            ROOT,
            unsigned_env,
        )
        # Only ever replace our own staging folder.
        if STAGE.exists():
            assert STAGE.resolve().parent == TAURI.resolve()
            shutil.rmtree(STAGE)
        shutil.copytree(WORK / "dist" / "uut-backend", STAGE)

    # Installers from earlier builds (or a restored CI cache) must not be mistaken for
    # this one: start with an empty bundle folder.
    bundle = TAURI / "target" / "release" / "bundle"
    if bundle.exists():
        assert bundle.resolve().is_relative_to(TAURI.resolve())
        shutil.rmtree(bundle)

    command = ["npx", "tauri", "build"]
    if args.no_bundle:
        command.append("--no-bundle")
    if args.version:
        command += ["--config", json.dumps({"version": args.version})]
    updates = updater_config(dict(os.environ))
    if updates:
        WORK.mkdir(parents=True, exist_ok=True)
        merged = WORK / "updater.conf.json"
        merged.write_text(json.dumps(updates, indent=2))
        command += ["--config", str(merged)]
        endpoint = updates["plugins"]["updater"]["endpoints"][0]
        signed = "signed" if updates["bundle"]["createUpdaterArtifacts"] else "not signed"
        print(f"Building with update checks against {endpoint} (installer {signed})")
    else:
        print("Building without update checks (UUT_UPDATER_PUBKEY not set)")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("APP_AI_", "ANTHROPIC_", "OPENAI_"))
    }
    run(command, DESKTOP, env)


if __name__ == "__main__":
    main()
