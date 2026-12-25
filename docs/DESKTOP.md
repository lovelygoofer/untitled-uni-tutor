# Windows desktop app (#54)

Untitled Uni Tutor installs like any other Windows program. It opens in its own
window, and its local backend starts and stops with that window. You don't need
Python, Node.js or a terminal. The app itself is the same one used in the browser;
desktop packaging adds a window, a launcher and an installer.

- [For students: install, use, back up, update, uninstall](#for-students)
- [Troubleshooting](#troubleshooting)
- [For contributors: how it works and how to build it](#for-contributors)

## For students

### Install
1. Download `Untitled Uni Tutor_<version>_x64-setup.exe`.
2. Double-click it. It installs for your Windows account only, so you don't need
   administrator rights. It goes into `%LOCALAPPDATA%\Untitled Uni Tutor`.
3. Windows SmartScreen may warn about an unrecognised app, because the installer is
   not code-signed yet (see [limitations](#known-limitations)). Choose
   **More info → Run anyway** only if you got the file from this project.

The installer adds **Untitled Uni Tutor** to the Start Menu. It uses Microsoft Edge
WebView2, which Windows 10 and 11 already include; if it is missing, the installer
downloads it.

### Launch and close
- Start **Untitled Uni Tutor** from the Start Menu (or a desktop shortcut if you made one).
  A short "Starting…" page appears, then the app.
- Close the window to quit. The local backend stops with it; nothing keeps running
  in the background.
- If you open the app while it is already open, the second window says so. Use the
  window that is already open.

### Where your data lives
Everything you create stays on this computer, in your own Windows profile:

```
%LOCALAPPDATA%\UntitledUniTutor\
  app.db         your courses, progress, deadlines, submissions and evaluations
  storage\       course files and uploads
  backups\       automatic copies of app.db made before each update of its format
  logs\          backend.log, for troubleshooting
  cache\, tmp\   temporary data the app can rebuild
  settings.env   optional settings, such as AI keys (you create this file)
```

Paste `%LOCALAPPDATA%\UntitledUniTutor` into File Explorer's address bar to open it.
This folder is separate from the program folder, so updates and uninstalls leave it
alone. Other Windows accounts on the same PC each get their own folder.

### AI keys (optional)
AI features are off until you set them up (see [AI.md](AI.md)). In the desktop app,
put settings in `%LOCALAPPDATA%\UntitledUniTutor\settings.env`, one per line, for
example:

```
APP_AI_PROVIDER=anthropic
APP_AI_ALLOW_EXTERNAL=true
APP_AI_ANTHROPIC_API_KEY=your-key-here
APP_AI_ANTHROPIC_MODEL=model-name-here
```

Then restart the app. The key stays in this file and is read only by the local backend.
The app never puts it in the program files, the frontend, the logs or a command line.
`settings.env` can't change where your data is stored or which addresses the app
accepts; the app always sets those itself.

### Back up and restore
**Back up:** close the app, then copy the whole `%LOCALAPPDATA%\UntitledUniTutor` folder
to a USB drive, another disk or a cloud folder. Closing first ensures the copy of
`app.db` is complete. Leave out `cache\`, `tmp\` and `logs\` if you want a smaller
backup.

**Restore:** close the app, then put the copied folder back at
`%LOCALAPPDATA%\UntitledUniTutor`. Rename the current folder first rather than
deleting it, then start the app.

**Automatic copies:** before a new version updates the format of your database, the
app saves a copy as `backups\app-<old version>-<date>.db`. To go back to one, close
the app, rename `app.db` to `app.db.broken`, copy the backup to `app.db`, and reinstall
the version that matches it. The app never deletes these copies; delete old ones
yourself when you no longer need them.

### Update
The app checks for a newer version shortly after it starts and twice a day while it is
open. When there is one, a banner shows your version and the new one:
- **Download and install** downloads the update and checks its signature. The app then
  closes, a small installer window runs, and the app reopens and says "Updated to
  version X".
- **Later** hides the banner for a few days. **Settings → App updates** still offers the
  update and has **Check for updates**.

Nothing is installed until you choose it. If you're offline or the update service can't
be reached, the app works as normal and Settings says so. If a download is interrupted
or an update fails its signature check, nothing is changed and you can try again.

You can also download a newer installer from the project's
[releases](https://github.com/lovelygoofer/untitled-uni-tutor/releases) and run it with
the app closed. Either way, the update replaces the program and leaves your data folder
alone. On first start, the new version updates your
database if needed, after saving a copy in `backups\`. While that happens, the startup
page says "Updating your data".

Going back to an older version after an update is not automatic. An older version
refuses to open a database written by a newer one, and leaves it unchanged; it does not
risk damaging it. Reinstall the newer version, or restore a matching backup as
described above.

### Uninstall
Use **Settings → Apps → Installed apps → Untitled Uni Tutor → Uninstall** (or
`uninstall.exe` in the program folder). This removes the program only. **Your data
folder `%LOCALAPPDATA%\UntitledUniTutor` is kept**, so a later reinstall finds your
courses again.

The uninstaller has a "Delete the application data" box. It removes only the window's
browser cache (`%LOCALAPPDATA%\io.github.lovelygoofer.untitleduniutor`), never your
academic data. To remove your data too, back it up if you might want it later, then
delete `%LOCALAPPDATA%\UntitledUniTutor` yourself.

## Troubleshooting
If the app can't start, the window explains why, shows your data folder and log file,
and offers **Try again**. Your data is not deleted in any of these cases.

| Message | What to do |
|---|---|
| Already running | Use the window that is already open. If you can't find it, sign out of Windows and back in. |
| Saved by a newer version | Install that version again (or a later one), or restore a backup that matches this version. |
| Could not be updated for this version | Send the log (`logs\backend.log`) with a bug report. A copy from before the update is in `backups\`. |
| The app's backend is missing | Reinstall; your data is kept. |
| Did not start in time / stopped unexpectedly | Try again. If it keeps happening, check `logs\backend.log`. Antivirus software sometimes blocks new programs. |
| A blank window | Install or repair Microsoft Edge WebView2 Runtime. |

The log never contains your API keys or the content of your documents. It may
contain file names and course identifiers.

## For contributors

### Why Tauri, and how it fits together
I evaluated Tauri 2 and used it: it reuses the existing frontend and backend unchanged
and adds no browser engine of its own. The installed app is three pieces:

```
untitled-uni-tutor.exe  (Tauri shell, Rust, desktop/src-tauri)
  │ starts, hidden, with UUT_DATA_DIR in its environment
  ▼
backend\uut-backend.exe (PyInstaller folder: Python + FastAPI app + the static
  │                      frontend export + Alembic migrations; backend/app/desktop.py)
  │ serves the API and the frontend on http://127.0.0.1:<free port>
  ▼
the window shows that address (WebView2)
```

- **Frontend:** `npm run build:desktop` writes a static export (`NEXT_OUTPUT=export`)
  to `frontend/out`. Every page already loads its data in the browser, so no Node.js
  server is needed. Static export doesn't support Cache Components, so the export turns
  them off. Course pages share one exported page (`/courses/_`) and read the course id
  from the URL. Browser development (`npm run dev`, `next start`) is unchanged.
- **Same origin:** the backend serves those files itself when `APP_FRONTEND_DIR` is set
  (`backend/app/api/frontend.py`). The page and the API share one origin, so the U5
  Host, Origin, JSON and request-header checks apply unchanged. No extra CORS origin
  or exception was added.
- **Launcher (`backend/app/desktop.py`):**
  - It locks the data folder, so two copies can't share one database.
  - It binds a free port on 127.0.0.1 itself, so no other program can take the port
    in between.
  - It sets the data paths, the bind address and the allowed origin. These override
    `settings.env`.
  - It migrates the database, with a backup first. It refuses an unknown (newer)
    revision or a foreign database, leaving the file untouched.
  - It reports progress as JSON lines on standard output.
  - It stops when its standard input closes.
- **Shell (`desktop/src-tauri/src/backend.rs`):**
  - It starts the backend with `CREATE_NO_WINDOW` and writes the backend's output to
    `logs\backend.log`, rotating it at 5 MB.
  - The bundled startup page (`desktop/ui`) is the only page allowed to call the two
    Tauri commands. The app page served from 127.0.0.1 gets no Tauri access.
  - Navigation stays on the startup page and the local backend. Other http(s) links,
    including `target="_blank"`, open in the user's browser.
  - On exit, it closes the backend's standard input, waits up to 10 seconds, then ends
    the backend. If the shell itself is killed, the pipe closes and the backend stops
    on its own.
- **Installer:** Tauri's NSIS bundler, per-user (`installMode: currentUser`). There are
  no services, scheduled tasks or autostart entries.

### Build it on Windows
Requirements:
- Python 3.13
- Node.js 22 or 24
- Rust (stable, via rustup) with the MSVC build tools
- WebView2, which Windows 10/11 already include

```powershell
cd backend; python -m venv .venv; .venv\Scripts\Activate.ps1
python -m pip install -r requirements-desktop.txt; cd ..
cd frontend; npm ci; cd ..
cd desktop; npm ci; cd ..
python desktop\scripts\build.py
```

The installer is written to `desktop\src-tauri\target\release\bundle\nsis\`. Useful
options:
- `--skip-frontend` / `--skip-backend`: reuse earlier build steps.
- `--no-bundle`: compile the shell without an installer.
- `--version X.Y.Z`: build an installer at another version, for testing upgrades (CI uses the next patch version: `python desktop/scripts/version.py current --next-patch`).

Two checks you can run without the shell:
- `desktop\src-tauri\backend-dist\uut-backend.exe --self-check` parses a generated
  DOCX and PDF in the spawned worker, the part of a frozen build most likely to break.
- `python -m app.desktop --data-dir <folder>` (from `backend/`, after
  `npm run build:desktop`) runs the desktop backend from source.

Set `UUT_DATA_DIR` to start the app against another data folder, for example a copy
for testing. Don't run the browser-development backend against the desktop data
folder while the app is open.

### Tests
| Kind | Where | What it shows |
|---|---|---|
| Backend unit and integration | `backend/tests/test_desktop.py` (Linux and Windows CI) | Data folder and path confinement; `settings.env` can't move data or widen access; lock; create, keep, migrate with backup; newer and foreign databases refused untouched; frontend routing and path traversal; U5 checks with the frontend mounted; and a real backend process: start, migrate, refuse a second copy, write, stop on stdin close, restart, data kept. |
| Frontend unit | `frontend/tests/desktop.test.mjs` | Course id taken from the URL in the static build. |
| Packaging checks | `.github/workflows/desktop.yml` | Builds the installer on `windows-latest`. Runs the frozen backend's `--self-check`. Scans the bundle and the frontend export for planted secrets, databases and `.env` files. |
| Real installation on Windows | `desktop/scripts/windows_smoke.py` in the same workflow | Silent install, Start Menu shortcut, launch from the installed exe, ready, migration backup, 127.0.0.1-only listener, U5 checks, the frontend saving a change through the bundled backend (`ui_check.mjs`), closing the window stops the backend, relaunch keeps data, a second copy is refused, silent upgrade to the next patch version keeps data, installed files and logs hold no secrets, no key on the backend command line, uninstall keeps the data folder. |

| In-app updates on Windows | `desktop/scripts/windows_update_check.py` in the same workflow | With a throwaway signing key and a local release server: the update service is down at startup (the app works, no banner), no release, malformed metadata, same version, an update signed by another key (refused), an interrupted download (refused), **Later**, then a real update confirmed in Settings: the app closes, the installer runs, the new version reopens and reports it, and the database, files, progress and `settings.env` are unchanged. See [RELEASING.md](RELEASING.md). |
| Update UI logic | `frontend/tests/updates.test.mjs` | When the banner appears, what Settings says, progress, and that failed automatic checks never interrupt. |

The CI runner shows the window in its own desktop session. Screenshots and logs are
uploaded as the `desktop-check` artifact. The workflow does not click through the
graphical installer pages; that is a manual check.

### Known limitations
- **Not code-signed:** SmartScreen warns on first run until the project has a signing
  certificate.
- **Updates start with the first signed release:** copies installed before the first
  release built with the updater key (planned: 1.2.0) must install that release by hand
  once. See [RELEASING.md](RELEASING.md).
- **Size:** about 120 MB installed, mostly the Python runtime and the document parsers.
- **Windows only:** macOS and Linux builds work in principle but are not packaged or
  tested here.
- **No in-app backup button:** backup is copying the data folder, and restore is copying
  it back.
- **Course import and proxies:** the importer still refuses to work through a proxy, as
  it does in the browser app.
