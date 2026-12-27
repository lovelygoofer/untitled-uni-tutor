# Version history and release guide

This document records the major product changes across the 1.x releases of **Untitled Uni Tutor**. It is intended as a user-facing guide to what changed, what each release is for, and what to expect when upgrading.

For installation and data-management instructions, see [the Windows desktop guide](DESKTOP.md). For signing, publishing and updater operations, see [the release guide](RELEASING.md).

## At a glance

| Version | Main theme | Status |
|---|---|---|
| **1.1.x** | The core learning workspace: course importing, coursework, submissions, AI-assisted study and evaluation, offline use, and the Windows desktop app | Historical 1.x feature baseline |
| **1.2.0** | Complete interface redesign and signed in-app updates | Released |
| **1.2.1** | Course-import download management: cancellation, queue ordering and download ETA | Code merged; release publication is a separate step |

> **Versioning note:** the repository history contains extensive merged feature work for the 1.1.x generation, but not a single comprehensive 1.1 release-note document. The 1.1 section below is therefore a consolidated summary of the merged implementation history, not a claim that every item first appeared in one specific patch release. The exact patch-by-patch release boundaries should be checked against GitHub Releases/tags.

---

## 1.1.x — Core learning workspace

**Purpose:** turn the initial application framework into a usable local-first university course workspace.

The 1.1.x generation established the main product capabilities.

### Course discovery and importing

- Search MIT OpenCourseWare courses by course number, title or course URL.
- Select a course edition and inspect its available resources before importing.
- Choose which eligible resources to download rather than blindly downloading everything.
- Keep source information, resource metadata and licensing information with imported material.
- Track import history and recover from interrupted or unsuccessful import workflows.
- Distinguish resources that have disappeared from the source course from resources that remain available.

### Course workspace and academic organization

- Organize an imported course around its overview, source syllabus, resources and assignments.
- Keep the official syllabus as the source reference while maintaining a personal study schedule and progress.
- Track assignment status and personal deadlines.
- Organize mixed coursework chronologically and distinguish deadline states.
- View course progress and academic activity from the dashboard.

### Submissions and document handling

- Submit written answers and supported files to assignments.
- Keep submission attempts and their history.
- Extract usable text from supported documents and learning materials, including PDF, plain text, Markdown, code and caption formats.
- Preserve source files and extracted content in local storage.
- Surface extraction limitations and failures rather than silently treating incomplete extraction as success.

### AI-assisted study and evaluation

- Use a provider-independent AI configuration rather than tying the application to one model provider.
- Generate summaries from eligible course materials and ask questions grounded in retrieved course sources.
- Request AI-assisted assignment evaluation and review its explanations and evidence.
- Distinguish evaluations based on official reference material from independent/provisional evaluations.
- Keep evaluation review actions and history separate from the original submission record.
- AI is optional; the core course workspace remains usable without configuring an AI provider.

External AI processing requires provider configuration and the applicable consent settings. See [AI setup](AI.md).

### Offline and desktop use

- Continue using previously imported course information and downloaded materials when offline.
- Run the application as a Windows desktop app, with a bundled local backend and per-user installation.
- Keep course data, submissions, settings and backups in the user's local application-data directory.

The desktop app and offline workflow are documented in [DESKTOP.md](DESKTOP.md).

### Reliability, accessibility and security improvements

The 1.1.x development cycle also included substantial reliability work, including:

- safer course and assignment mutations;
- import history and recovery improvements;
- preservation of unsubmitted answer drafts;
- keyboard accessibility and focus management;
- more truthful loading, empty, error and offline states;
- consistent deadline handling;
- local API hardening and safer resource navigation;
- clearer upload limits and extraction status reporting.

These are part of the cumulative 1.1.x baseline rather than a separate user-facing feature area.

---

## 1.2.0 — Interface redesign and automatic updates

**Main theme:** make the application more coherent to use and establish a secure, repeatable desktop update path.

### Full interface redesign

The frontend was redesigned across the major screens using a consistent visual system.

- **Dashboard and Academic Progress:** clearer views of deadlines, courses, progress and recent work.
- **My Courses and import:** the course library is foregrounded, with a clearer multi-step import wizard.
- **Course workspace:** clearer course navigation, progress information, resource rows and syllabus presentation.
- **Assignments, submissions and evaluations:** more legible status, deadline, mark and feedback presentation.
- **Resources:** clearer navigation to materials belonging to each course.
- **Settings:** a read-only view of the current AI configuration.
- **Shared states:** consistent loading, empty, error, offline and not-found presentation.

The redesign primarily changed presentation and interaction. It did not replace the underlying course, submission or evaluation data model.

### Signed in-app updates

Version 1.2.0 introduced the updater infrastructure for subsequent releases.

- The app checks the GitHub Releases update manifest in the background.
- A newer version can be offered through an update notice and the Settings update panel.
- The user chooses whether to download and install; updates are not installed without user action.
- Downloaded update artifacts are verified against the updater's compiled-in public key before installation.
- Release publication is driven by a version tag and a GitHub Actions workflow.
- The updater replaces program files while preserving the user's course database, downloaded materials, submissions, settings and backups.

**Important first-update rule:** installations made before the updater-enabled 1.2.0 release need to install 1.2.0 manually once. After that, later signed releases can be installed through the in-app updater.

See [RELEASING.md](RELEASING.md) for the release pipeline and [DESKTOP.md](DESKTOP.md) for end-user update instructions.

---

## 1.2.1 — Course download management

**Main theme:** make course imports easier to control when several courses or large resource sets are involved.

### Import cancellation

- A user can cancel an active course import/download.
- Cancellation is propagated through metadata retrieval, streamed downloads, retry waits, resource ingestion and extraction polling.
- The app distinguishes cancelled work from failed work.
- Files that were already safely committed are preserved; unfinished work is not presented as completed.

Cancellation is cooperative. If a synchronous network operation is currently blocked, cancellation may take until that operation reaches its configured timeout.

### Persistent import queue

- Multiple course imports can be placed in a queue.
- The queue is FIFO by default and supports manual reordering.
- Queued items can be removed.
- Duplicate protection prevents the same course import from being queued repeatedly.
- Waiting queue entries survive an application restart.
- If the app is interrupted during an active phase, that phase requires an explicit retry rather than being silently resumed as if it had completed.

Only one active import phase runs at a time. A course awaiting a user selection does not occupy the active import slot.

### Download ETA

- The import interface can show an estimated remaining download time when it has enough observed transfer data.
- Estimates use observed progress and recent successful samples.
- Stale or insufficient estimates are hidden rather than displaying false precision.
- The estimate covers the download phase only. It does not include queue wait time or later processing/extraction time.
- Downloads with unknown sizes may need sample progress before an estimate becomes available.

See [DOWNLOAD_MANAGEMENT.md](DOWNLOAD_MANAGEMENT.md) for the detailed behavior and limitations.

**Release status:** the v1.2.1 implementation was merged in PR [#98](https://github.com/lovelygoofer/untitled-uni-tutor/pull/98). Merging the code does not itself publish the installer. The version bump and signed `v1.2.1` release must be completed through the normal release process before the installed app can receive it.

---

## What stays the same across these versions

- **Local-first storage:** course data and user work remain on the user's computer by default.
- **Optional AI:** the app's non-AI course and coursework features do not require an AI provider.
- **External processing is explicit:** using a configured AI provider may send selected content outside the device, subject to the app's consent settings.
- **Course materials have their own rights:** the application's software license does not override the licenses or restrictions of MIT OCW or third-party resources.
- **Updates preserve user data:** the desktop updater is designed to update program files, not erase the user's application-data directory.

For the exact data location, backup and restore procedure, read [DESKTOP.md](DESKTOP.md) and [STORAGE.md](STORAGE.md).

## Related documentation

- [Windows desktop guide](DESKTOP.md)
- [AI setup and provider behavior](AI.md)
- [Course download management](DOWNLOAD_MANAGEMENT.md)
- [Release and updater operations](RELEASING.md)
- [Version 1.2.0 release status](V1.2.0-RELEASE-STATUS.md)
- [Version 2.0 open course library plan](V2-OPEN-COURSE-LIBRARY-PLAN.md)

## Historical implementation references

The following merged pull requests are useful starting points for auditing the implementation:

- **1.1.x core foundations and workflows:** [#33](https://github.com/lovelygoofer/untitled-uni-tutor/pull/33), [#36](https://github.com/lovelygoofer/untitled-uni-tutor/pull/36), [#38](https://github.com/lovelygoofer/untitled-uni-tutor/pull/38), [#39](https://github.com/lovelygoofer/untitled-uni-tutor/pull/39), [#40](https://github.com/lovelygoofer/untitled-uni-tutor/pull/40), [#41](https://github.com/lovelygoofer/untitled-uni-tutor/pull/41), [#42](https://github.com/lovelygoofer/untitled-uni-tutor/pull/42).
- **1.1.x AI, offline and integration work:** [#71](https://github.com/lovelygoofer/untitled-uni-tutor/pull/71), [#72](https://github.com/lovelygoofer/untitled-uni-tutor/pull/72), [#73](https://github.com/lovelygoofer/untitled-uni-tutor/pull/73), [#74](https://github.com/lovelygoofer/untitled-uni-tutor/pull/74), [#75](https://github.com/lovelygoofer/untitled-uni-tutor/pull/75), [#76](https://github.com/lovelygoofer/untitled-uni-tutor/pull/76), [#77](https://github.com/lovelygoofer/untitled-uni-tutor/pull/77), [#79](https://github.com/lovelygoofer/untitled-uni-tutor/pull/79), [#88](https://github.com/lovelygoofer/untitled-uni-tutor/pull/88).
- **1.1.x reliability and UX refinements before 1.2.0:** [#90](https://github.com/lovelygoofer/untitled-uni-tutor/pull/90), [#91](https://github.com/lovelygoofer/untitled-uni-tutor/pull/91), [#92](https://github.com/lovelygoofer/untitled-uni-tutor/pull/92), [#93](https://github.com/lovelygoofer/untitled-uni-tutor/pull/93), [#94](https://github.com/lovelygoofer/untitled-uni-tutor/pull/94).
- **1.2.0:** [#95](https://github.com/lovelygoofer/untitled-uni-tutor/pull/95), [#96](https://github.com/lovelygoofer/untitled-uni-tutor/pull/96), [#97](https://github.com/lovelygoofer/untitled-uni-tutor/pull/97).
- **1.2.1:** [#98](https://github.com/lovelygoofer/untitled-uni-tutor/pull/98).
