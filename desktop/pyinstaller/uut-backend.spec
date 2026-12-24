# PyInstaller spec for the packaged desktop backend (#54).
# Built by desktop/scripts/build.py; run from the repository root.
# One folder (not one file): faster start, no unpacking to a temp folder each launch.
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND_OUT = Path(os.environ.get("UUT_FRONTEND_OUT", ROOT / "frontend" / "out"))
if not (FRONTEND_OUT / "index.html").is_file():
    raise SystemExit(f"Build the frontend first (npm run build:desktop): {FRONTEND_OUT}")

# Alembic reads migration scripts from files at run time (bytecode caches left out).
ALEMBIC = BACKEND / "alembic"
datas = [
    (str(f), str(Path("backend/alembic") / f.parent.relative_to(ALEMBIC)))
    for f in sorted(ALEMBIC.rglob("*"))
    if f.is_file() and "__pycache__" not in f.parts
]
datas.append((str(FRONTEND_OUT), "frontend"))
datas += collect_data_files("tzdata")
datas += collect_data_files("certifi")

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + collect_submodules("alembic", filter=lambda name: ".testing" not in name)
    + collect_submodules("anthropic")
    + collect_submodules("openai")
)

a = Analysis(
    [str(ROOT / "desktop" / "pyinstaller" / "entry.py")],
    pathex=[str(BACKEND)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "tests", "tkinter", "ruff", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="uut-backend",
    console=True,  # started hidden (CREATE_NO_WINDOW) by the desktop shell
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="uut-backend", upx=False)
