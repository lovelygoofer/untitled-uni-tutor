# Offline study (#53)

Untitled Uni Tutor runs on your computer: the frontend (`localhost:3000`) talks only to the local backend (`localhost:8000`), and the backend reads courses, files, progress and history from SQLite and the FileStore. Losing the internet therefore does not stop ordinary studying. There is no service worker, no cloud sync and no second copy of your data in the browser: the local backend stays the single source of truth.

## What works offline

- Courses, course information, syllabus and course structure.
- Assignments and their instructions; personal deadlines, completion status and progress.
- Files saved during import (readings, notes, PDFs, captions) and their extracted text.
- Submissions, extracted submission text, evaluation history and reviews.
- Editing: deadlines, syllabus completion and planned dates, assignment status. Each edit is one request to the local backend and is saved immediately. Nothing is queued in the browser, so reconnecting has nothing to replay: it cannot overwrite your edits or create duplicates. Repeating the same edit is idempotent (for example, marking an assignment complete twice keeps the first completion time).

## What needs internet

| Shown as                                                                   | Meaning                                                                                                        |
| -------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `Saved locally · available offline`                                        | The backend checked that the file's bytes are stored on this computer (`local_file: true`).                    |
| `Saved copy missing from this computer · needs internet to download again` | The record says saved, but the bytes are gone or damaged. Opening it gives a clear `local_file_missing` error. |
| `External source · needs internet`                                         | Kept as a link on purpose (videos, restricted licences, very large files).                                     |
| `Not downloaded · needs internet`                                          | Discovered or selected during import, but never downloaded.                                                    |
| `Unavailable at source`                                                    | The source had no file.                                                                                        |

While offline these labels add `· unavailable while offline`. Source links stay visible so you can open them later.

- **Hosted AI** (summaries, course Q&A, evaluation): disabled offline with the explanation that the provider needs an internet connection. The provider, model and consent settings are unchanged, and the controls come back by themselves when the browser is online again. A locally run provider (`external: false` in `/api/ai/status`) is not blocked. No provider is switched and API keys stay on the backend.
- **Import and refresh**: searching OpenCourseWare, starting, resuming or retrying an import and _Refresh from source_ are disabled offline with a note saying why.

The sidebar shows the connection state (`Online` / `Offline`), based on the browser's `online`/`offline` events.

## Limitations

- The indicator uses the browser's `navigator.onLine`. A network that is connected but has no working internet (captive portal, blocked proxy) reads as online. Then a hosted AI request fails with _The AI provider could not be reached. Check your internet connection_, and nothing is saved.
- If the connection drops during an AI request, that request fails once and is not retried automatically.
- The backend and frontend must both be running locally. Opening the app when they are stopped does not work, online or offline.
- Importing courses or downloading more files cannot happen offline.

## Tests

**Automated (CI):**

- `backend/tests/test_offline_access.py` blocks every socket connection in the backend process and then reads courses, assignments, resources, saved files, submissions, extracted text, evaluation history and reviews. It also checks that edits persist across an app restart and repeat idempotently, and that a saved record without its bytes is reported as `local_file: false` / `local_file_missing`.
- `frontend/tests/connectivity.test.mjs` unit-tests the connectivity helpers, the AI offline rule and the resource labels.
- `frontend/browser/offline.mjs` drives the built frontend in Chromium against a fixture backend. It reports the browser as offline and refuses every non-localhost request. It covers the indicator, labels, disabled AI and import actions, edits and reloads while offline, a dropped request during browsing, reconnection without replayed requests, and a connection drop during an AI request.

**Real no-network run (done once while building #53; not part of CI):** the real backend (on a scratch database with a synthetic imported course and a hosted-provider configuration), `next start` and Chromium ran together inside a Linux network namespace whose only interface was loopback (`unshare -n`). In that run, `navigator.onLine` was `false` and connecting to any outside address failed with _Network is unreachable_. The steps below all behaved as described, apart from physically unplugging a network cable. No request left the computer, and a hosted AI request forced through the API failed in about a second with `503 unavailable` instead of hanging.

**Manual browser test (real network loss):**

1. Start the backend and frontend as usual, and import a course while online. Download at least one reading, and leave a video as a link.
2. Disconnect the network: turn off Wi-Fi, or unplug Ethernet. DevTools' _Offline_ throttling is **not** enough, because it also blocks `localhost`.
3. Reload `http://localhost:3000`. The sidebar says **Offline**.
4. Open the course. In _Resources_, the downloaded reading says _Saved locally · available offline_ and opens as a PDF. The video says _External source · needs internet · unavailable while offline_.
5. Open _AI summary_ and _Ask a question_: both say that internet is required, and their buttons are disabled. _Refresh from source_ is disabled.
6. Tick a syllabus item, change an assignment's status and save a personal deadline. Reload the page, then stop and restart the backend and frontend. The changes are still there.
7. Open _Submissions and evaluation_: earlier attempts, their extracted text and evaluations are readable, and _Evaluate_ is disabled.
8. Reconnect. The sidebar says **Online** and the AI controls are enabled again. Your edits are unchanged, and the backend log shows no repeated PATCH requests.
