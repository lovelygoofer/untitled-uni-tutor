# Untitled Uni Tutor

**Version 1.0 baseline · Version 1.2.0 feature work merged; release pending** · **A personal, local-first university learning workspace.**

Untitled Uni Tutor turns individual university courses into a structured, self-paced study environment. Import a course, organize its syllabus and learning materials, manage assignments and deadlines, submit your work, and use optional AI tools to help you understand material and review your progress.

It is designed for independent learners who want the structure of a university course without needing to build their own tracking system.

> **Non-commercial project.** Untitled Uni Tutor uses the [PolyForm Noncommercial License 1.0.0](LICENSE.md). The license is intended for non-commercial use and includes a specific permitted-use provision for listed organizations, including educational institutions, regardless of funding source. It does not grant a general commercial-use license. MIT OpenCourseWare materials and other imported resources remain subject to their own licenses and restrictions; see [content licensing](docs/OCW-LICENSING.md).

## What you can do

- **Build your own course library.** Search for and import one MIT OpenCourseWare course at a time. Review the course edition and resource inventory before choosing what to download.
- **Follow a structured syllabus.** Keep the source syllabus available while tracking your own progress and personal study dates.
- **Manage coursework.** View assignments, set personal deadlines, track completion, and keep course work in one place.
- **Submit and review work.** Upload supported documents or enter written answers. Keep submission history and review AI-assisted evaluations with marks, explanations, feedback and confidence information.
- **Study with optional AI tools.** Generate summaries of eligible course materials and ask questions grounded in retrieved course sources. Assignment evaluation can use available rubric information; results without an official rubric are labelled provisional.
- **Keep your work local.** Course records, downloaded materials and submissions are stored on your computer. No account or hosted project server is required.
- **Continue offline.** Previously imported course information and downloaded materials remain available when the internet is unavailable. Course imports and hosted AI features need an internet connection.

AI features are optional and require a separately configured provider and API key. External AI use is controlled by consent settings. Read [AI setup and provider details](docs/AI.md) before sending course materials or personal submissions to an external provider.

## Get the Windows desktop app

The recommended way to use Untitled Uni Tutor is the Windows desktop installer. It opens in its own window and starts the local backend automatically. You do not need to install Python or Node.js or use a terminal.

1. Open the [Desktop workflow on GitHub Actions](https://github.com/lovelygoofer/untitled-uni-tutor/actions/workflows/desktop.yml).
2. Open the latest successful run on the `main` branch.
3. Under **Artifacts**, download the Windows installer ZIP.
4. Extract the ZIP and run the `*_x64-setup.exe` installer.
5. Launch **Untitled Uni Tutor** from the Windows Start Menu.

The workflow artifact is a build download and may expire. When a versioned release is published, use the installer attached to that release instead. From the first signed release on, the app offers later versions itself (see [releasing and updates](docs/RELEASING.md)). The installer is currently unsigned, so Windows SmartScreen may identify it as an unrecognised app. Only use installers obtained from this repository.

For full installation, backup, update, restore, uninstall and troubleshooting instructions, see **[Windows desktop guide](docs/DESKTOP.md)**.

## First steps

1. Launch the desktop app and open **Courses**.
2. Choose **Import a course** and search by course number, title, or an MIT OCW course URL.
3. Select the course edition. Review the resource inventory and its license information before choosing downloads.
4. Open the imported course. Use **Syllabus** to plan your progress, **Assignments** to manage work and deadlines, and **Resources** to access course materials.
5. Submit a written answer or supported file from an assignment. You can review your submission history and, when configured, request an AI-assisted evaluation.
6. Try course summaries or grounded Q&A when AI is configured and you have enabled the required external-processing consent.

Course imports require direct internet access to MIT OpenCourseWare. The importer follows its request limits and robots.txt policy. It does not support outgoing proxies; if a proxy is configured for the backend, imports stop rather than bypassing the app's public-server checks.

## AI configuration

AI is optional. Without a configured provider, you can still use the local course library, syllabus, assignments, submissions, downloaded resources and progress tracking.

To enable AI in the desktop app:

1. Choose a supported provider and obtain an API key from that provider.
2. Close Untitled Uni Tutor.
3. Create `settings.env` in `%LOCALAPPDATA%\\UntitledUniTutor`.
4. Add the provider settings, following the current examples in [AI setup](docs/AI.md).
5. Restart the app and review the app's AI consent settings before using external AI features.

Example configuration (replace the placeholder with your own key and a model supported by your provider):

```dotenv
APP_AI_PROVIDER=anthropic
APP_AI_ALLOW_EXTERNAL=true
APP_AI_ANTHROPIC_API_KEY=your-key-here
APP_AI_ANTHROPIC_MODEL=model-name-here
```

Keep `settings.env` private. Never commit it, share it, or paste your API key into an issue or support request. The key is read by the local backend; it should not be placed in frontend code.

See [AI providers and configuration](docs/AI.md) for supported providers, consent behavior and troubleshooting.

## Your data and privacy

The Windows desktop app stores its data in your Windows user profile:

```text
%LOCALAPPDATA%\\UntitledUniTutor
  app.db       courses, progress, deadlines, submissions and evaluations
  storage\\    downloaded course files and your uploads
  backups\\    database backups created before database-format updates
  logs\\       local troubleshooting logs
  settings.env optional AI provider configuration
```

Your academic data is local to your computer by default. AI features can send selected material or submissions to the external provider you configure, but only when the relevant external-AI settings and consent requirements permit it. Review the provider's privacy and retention terms before enabling that workflow.

**Back up your work:** close the app and copy the whole `%LOCALAPPDATA%\\UntitledUniTutor` folder to a safe location. To restore, close the app and put the saved folder back in the same location. The app keeps this data folder when you uninstall the program. See the [desktop guide](docs/DESKTOP.md) for details.

## MIT OpenCourseWare and other learning materials

Untitled Uni Tutor is an independent project and is not affiliated with, endorsed by, or sponsored by MIT.

MIT OpenCourseWare's standard license is generally **Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)**, but individual resources may have different restrictions, third-party notices or all-rights-reserved status. The importer therefore treats rights at the resource level:

- Resources confirmed as reusable may be offered for selective download, subject to their terms.
- Restricted, unknown or externally hosted resources may remain link-only.
- Source URLs, license information and attribution notices should be retained.
- A course being hosted on MIT OCW does not mean every linked item can be copied or redistributed.

The app's software license does not replace or override the license of any imported material. Users are responsible for respecting the terms that apply to each resource. Read the full [MIT OCW content licensing and handling guide](docs/OCW-LICENSING.md) before redistributing course materials or using them in another context.

## Documentation

| Guide | What it covers |
|---|---|
| [Windows desktop app](docs/DESKTOP.md) | Install, launch, back up, restore, update, uninstall and troubleshoot |
| [AI setup](docs/AI.md) | Providers, API keys, consent and AI configuration |
| [MIT OCW licensing](docs/OCW-LICENSING.md) | Resource rights, attribution, restricted content and importer policy |
| [Product specification](docs/SPEC.md) | Product behavior and requirements |
| [Architecture](docs/ARCHITECTURE.md) | Application structure and technical design |
| [HTTP API](docs/API.md) | Local API endpoints and security model |
| [Decisions](docs/DECISIONS.md) | Recorded product and technical decisions |
| [Version history](docs/VERSION-HISTORY.md) | Consolidated guide to the 1.1.x, 1.2.0 and 1.2.1 feature sets |
| [Version 1.2.0 release status](docs/V1.2.0-RELEASE-STATUS.md) | Merged UI redesign and signed updater; remaining release steps |\n| [Version 2.0 plan](docs/V2-OPEN-COURSE-LIBRARY-PLAN.md) | Future expansion into a multi-provider open university course library |

## For contributors

The Windows desktop app is the recommended end-user experience. Contributors can also run the existing browser-based development setup.

### Technology

- **Desktop:** Tauri 2, Rust and a per-user Windows installer
- **Frontend:** Next.js, React, TypeScript and Tailwind CSS
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy and Alembic
- **Storage:** SQLite and the local filesystem
- **AI:** provider-independent orchestration with supported external providers

### Run locally on Windows

Requirements: Python 3.11+, Node.js 20.9+, and Git. Use PowerShell from the repository root.

**Backend** (first terminal):

```powershell
cd backend
py -3 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
python -m app.serve --reload
```

**Frontend** (second terminal):

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Open http://localhost:3000. The backend API is available at http://localhost:8000. Use the supported backend launcher rather than raw Uvicorn or a reverse proxy; see [local API security](docs/API.md#local-api-security-u5).

For macOS or Linux, use `python3 -m venv .venv`, `source .venv/bin/activate` and `cp` in place of the Windows commands. Desktop packaging is currently documented for Windows.

### Repository layout

```text
backend/       FastAPI application, services, migrations and backend tests
frontend/      Next.js application and browser interface
desktop/       Tauri shell, Windows packaging and desktop build scripts
docs/          Product, architecture, API, AI, licensing and desktop guides
database/      Logical database schema reference
```

### License

The application source code is provided under the **PolyForm Noncommercial License 1.0.0**. Its permitted purposes are noncommercial, with a specific provision for listed organizations such as educational institutions regardless of funding source. Third-party dependencies and imported educational resources remain subject to their own licenses. See [LICENSE.md](LICENSE.md) and [third-party content licensing](docs/OCW-LICENSING.md).

---

Untitled Uni Tutor is an independent, non-commercial learning project. It is provided as-is, without a promise of uninterrupted operation or suitability for a particular academic purpose.
