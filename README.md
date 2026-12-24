# Untitled Uni Tutor

A local-first academic management platform for individually importing MIT OpenCourseWare courses, organizing their materials, managing coursework, and providing explainable AI-assisted grading.

**Requirements baseline:** v0.2.0  
**Current phase:** Phase 0 — foundation and OCW importer  
**First test course:** MIT 18.01SC — Single Variable Calculus

## Principles
- Local-first: academic records and files remain on the user's machine.
- Import one user-selected course at a time; never bulk-import the OCW catalog.
- Preserve the official syllabus while allowing a customizable personal schedule.
- Explain grading, partial credit, uncertainty, and feedback.
- Keep AI providers replaceable.
- SQLite is the source of truth; CSV supports portable tabular records; JSON backup/restore is planned for full-fidelity metadata.
- Preserve source URLs, attribution, and resource-level licensing metadata.

## Documentation
- [Product specification](docs/SPEC.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Agent instructions](AGENTS.md)
- [Decision log](docs/DECISIONS.md)
- [MIT OCW licensing and content-handling guide](docs/OCW-LICENSING.md)
- [HTTP API](docs/API.md)
- [AI providers: setup and keys](docs/AI.md)
- [Windows desktop app: install, back up, update, uninstall, build](docs/DESKTOP.md)
- [Initial database schema](database/schema.sql) (logical reference; the real schema is managed by Alembic migrations in `backend/alembic/`)

## Stack
- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind CSS 4 (`frontend/`)
- **Backend:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.1, Alembic (`backend/`)
- **Storage:** SQLite and the local filesystem (`data/`, not committed)

Exact versions are pinned in `backend/requirements*.txt` and `frontend/package-lock.json`.

## Repository layout
```
backend/            FastAPI application
  app/
    api/            HTTP routes (thin: they call services)
    core/           configuration and error handling
    db/             engine, sessions, base model, column types
    models/         SQLAlchemy models
    schemas/        Pydantic request/response models
    services/       application logic
    main.py         application entry point
  alembic/          database migrations
  tests/            pytest tests
frontend/           Next.js application
  app/              pages and layout
  components/       reusable UI components
  lib/              API client, hooks, configuration
desktop/            Windows desktop app: Tauri shell, packaging and checks (docs/DESKTOP.md)
data/               local database and files (created on first run, git-ignored)
database/           logical schema reference
docs/               specification, architecture, roadmap, decisions, API
```

## Getting started (Windows)
**Just want to use the app?** Install the Windows desktop app instead: no Python,
Node.js or terminal needed. See [docs/DESKTOP.md](docs/DESKTOP.md). The steps below are
for development in the browser, which works as before.

You need:
- **Python 3.11 or newer** (3.12 or 3.13 recommended) from [python.org](https://www.python.org/downloads/). Tick "Add python.exe to PATH" during installation.
- **Node.js 20.9 or newer** (an LTS release such as 22 or 24) from [nodejs.org](https://nodejs.org/).
- **Git**.

The commands below are for **PowerShell**. Run the backend and frontend in two separate terminal windows.

### 1. Backend
From the repository root:

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

If PowerShell refuses to run `Activate.ps1`, allow local scripts once with
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and try again.

Optional: copy the example configuration to change defaults (database path, allowed origins):

```powershell
Copy-Item ..\.env.example ..\.env
```

Create or update the database (creates `data/app.db`):

```powershell
alembic upgrade head
```

Start the API:

```powershell
python -m app.serve --reload
```

Use the supported launcher (not raw Uvicorn or a reverse proxy); it validates the bind address and disables proxy headers. See [local API security](docs/API.md#local-api-security-u5).

The API runs at http://localhost:8000. Opening that address in a browser shows a short page confirming the backend is running, with links to the health check (http://localhost:8000/api/health, which checks the database), the interactive API docs (http://localhost:8000/api/docs) and the dashboard. The app itself is the frontend, at http://localhost:3000 by default (the first entry of `APP_CORS_ORIGINS`).

Next time, you only need `cd backend`, `.\.venv\Scripts\Activate.ps1` and `python -m app.serve --reload` (plus `alembic upgrade head` after pulling changes that add migrations).

### 2. Frontend
In a second terminal, from the repository root:

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Open http://localhost:3000. The **System status** panel on the dashboard shows whether the backend and database are reachable. Restart `npm run dev` after editing `.env.local`.

### macOS / Linux
Same steps, with `python3 -m venv .venv`, `source .venv/bin/activate` and `cp` instead of `Copy-Item`.

## Using the app

1. Start the backend and the frontend as above, then open http://localhost:3000.
2. **Courses → Import a course.** Search by course number (`18.01`), title words or an `ocw.mit.edu/courses/...` URL. Pick an edition and confirm it; nothing is downloaded before you confirm.
3. When reading finishes, review the inventory: each resource shows its type, license, availability and the proposed action. Openly licensed files are downloaded into `data/`; restricted, unknown and unavailable ones, and videos, are kept as links. Change the selection and start the downloads; the report lists what was downloaded, linked, skipped or failed, and **Retry** fetches only the failures.
4. Open the course: the **Syllabus** tab tracks completion and planned dates, **Assignments** lets you set your own deadlines (OCW publishes none), reveal solutions and submit work (file uploads or a typed answer; text is extracted from PDF, Word and other supported files), and **Resources** opens the downloaded files.
5. **Refresh** re-reads a course from OCW and keeps your progress; **Remove** deletes the course and the files only it used.

Imports need direct internet access to `ocw.mit.edu`; requests are limited to one per second and follow its robots.txt. Outgoing proxies are not supported: if `HTTPS_PROXY` or `ALL_PROXY` is set for the backend, imports stop with a `proxy_not_supported` message before connecting, because a proxy would bypass the app's check that it only connects to public servers. Start the backend without those variables.

## Where your data lives

By default the database and stored files are in `data/` inside your checkout (`data/app.db` and `data/storage/`). They are set by `APP_DATABASE_URL` and `APP_STORAGE_DIR` in `.env`; relative paths are resolved from the repository root.

**More than one person on the same PC:** give each person their own Windows account. Either each account uses its own checkout, or each account points the two settings at a folder in its own profile, which Windows already keeps private to that account. For example, in that account's `.env`:

```
APP_DATABASE_URL=sqlite:///C:/Users/<you>/AppData/Local/UntitledUniTutor/app.db
APP_STORAGE_DIR=C:/Users/<you>/AppData/Local/UntitledUniTutor/storage
```

Create the folder first (SQLite does not create missing folders), then run `alembic upgrade head` in that account. Never point two accounts at the same folder. The app has no logins or in-app profiles (D-019, U4); the Windows account is the boundary between people.

## Database migrations
Run Alembic from the `backend` folder with the virtual environment active.

| Task | Command |
|---|---|
| Apply all migrations | `alembic upgrade head` |
| Show the current revision | `alembic current` |
| Create a migration after changing models | `alembic revision --autogenerate -m "describe the change"` |
| Check models and migrations match | `alembic check` |
| Undo the last migration | `alembic downgrade -1` |

Always review an autogenerated migration before committing it. To start over with an empty database, stop the backend, delete `data/app.db`, and run `alembic upgrade head` again (this erases your local data).

## Checks
Backend (in `backend/`, virtual environment active):

```powershell
pytest
ruff check .
ruff format --check .
python scripts/audit_dependencies.py
```

The last command checks the document-parsing dependencies against their reviewed licence baseline (`docs/EXTRACTION.md`). GitHub Actions runs these backend checks on Linux and Windows for every pull request (`.github/workflows/ci.yml`).

Frontend (in `frontend/`):

```powershell
npm run check
```

`npm run check` runs ESLint, Prettier, the TypeScript checker and a production build. Run `npm run format` to fix formatting.

## Phase 0 target
Start locally, search for an individual MIT OCW course, confirm its edition, import syllabus/resource metadata, selectively download permitted resources, and display the course workspace. Reliability comes before visual polish.
