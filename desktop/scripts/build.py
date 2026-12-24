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

    if not args.skip_frontend:
        run(["npm", "run", "build:desktop"], ROOT / "frontend")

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
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("APP_AI_", "ANTHROPIC_", "OPENAI_"))
    }
    run(command, DESKTOP, env)


if __name__ == "__main__":
    main()
