# Student workflow audit

Audited [main at bbddaa9fa78d26cdffb25f670adaef5bd54caf39](https://github.com/lovelygoofer/untitled-uni-tutor/tree/bbddaa9fa78d26cdffb25f670adaef5bd54caf39). Documentation only. Screenshots show synthetic data.

## 1. Executive summary

**I would not rely on this build as my only coursework record.** A student can submit a file while leaving the written answer behind, then lose that answer on reload. A refresh can look clean while a required reading is still unavailable. The sidebar can say there are no materials even with five files saved. These failures are more serious than the date styling.

The live database had zero courses. Searching for 18.01SC in the real UI hit the backend's proxy safeguard. The cloud network returned HTTP 403 for the public course metadata. No proxy checks were weakened. The [importer study](../../specs/ocw-importer.md) distinguishes **18.01SC Fall 2010** from **18.01 Fall 2006**. Confirm the source URL before attributing findings to either edition. The supplied text referenced two images but no image files were available.

**Evidence key.** Browser means Chromium driven with Playwright, en-US, America/New_York, Next development server and FastAPI. For populated tests a second loopback API used separate SQLite, storage and scratch paths, the repository's `backend/tests/fake_ocw.py` transport and inline import runner. The browser routed API calls to that instance. The ordinary application handled coursework, files and submissions. Start with 99.123 Synthetic Systems, Fall 2025, full scan, download six. This fixture deliberately returns one 404. “Controlled” below means additional edge cases introduced only in the disposable database or transport. No synthetic title, count, date or classification is evidence about a live MIT edition.

## 2. Confirmed findings by severity

Each entry was reproduced by the method indicated. The last sentence or path identifies the likely cause. Frontend course component paths below are relative to `frontend/components/courses/`. Severity reflects student impact. The P0 concerns loss of uncommitted writing, with no evidence of corruption of saved submissions.

### QA-01 · P0 · Submission silently omits visible writing

**Browser, Assignments → Submit work, #45.** Attach a text file, type a final solution, skip Add typed answer, submit and reload. Expect the answer to be included or submission blocked until the student resolves it. Instead the textarea retained the text after success, then went blank on reload. Attempt 1 had one file in SQLite. An explicitly added answer became a separate file in attempt 2. In `SubmissionPanel.tsx`, submit only checks the draft's files and sends its ID. The text lives in component state. Test hide, navigation, reload and failed saves as well as submit.

### QA-02 · P1 · Dashboard denies existing progress after one request fails

**Browser, controlled network, #46.** Abort GET /api/assignments with a populated course and load Dashboard. The course card showed 1/4 sections and 1/2 assignments alongside “No progress yet”, “Nothing scheduled” and an error. Expect independent loading and retry states with trustworthy totals. `StudyOverview.tsx` couples the requests with Promise.all and renders empty defaults even on failure. [Evidence](failure.png)

### QA-03 · P1 · Sidebar destinations falsely claim the student has no data

**Browser, Resources and Academic Progress, #49.** With five saved files and completed work, open each sidebar destination. “No resources” and “No academic records” contradict the workspace. Show actual data, or clearly identify unavailable views and link to the populated workspace. Both `frontend/app/resources/page.tsx` and `frontend/app/progress/page.tsx` render unconditional empty states. [Global resources](emptyresources.png) · [Course totals](Lectures.png)

### QA-04 · P1 · Refresh drops unresolved downloads from the report

**Browser and SQLite, Import report.** Import the fixture, retry the 404, refresh from source, leave Missing File unchecked and finish. The first report correctly shows five downloads, four links and one unavailable. Refresh says “Everything stays as links” despite five cached files. The final report says Completed, five already downloaded, four links, zero skipped, zero unavailable. Only nine of ten are accounted for. SQLite still says unavailable. Separate this run's outcomes from unresolved course inventory and retain recovery options. In `backend/app/services/imports/service.py`, _complete mixes current-run buckets with stored counts. `ImportWizard.tsx` uses selection size for the footer. [First report](report.png) · [Refresh](refresh.png)

### QA-05 · P1 · Reading availability is misleading

**Browser, Readings and Resources, #46.** Compare the 404 Missing File with Huge Reading and Mystery Handout. All three say “link”. In a controlled row with no URL, the same label appeared beside plain text. Expect explicit unavailable, oversized, restricted, remote and saved states with reasons. `CourseWorkspace.tsx` ResourceRow reduces status to downloaded versus link even when SourceLink rejects the destination. [Readings](Readings.png)

### QA-06 · P1 · Lecture 19 precedes Lecture 2

**Controlled browser and API, Lectures.** In the test DB add 248 distinct lecture_notes linked to the same syllabus page, titled Lecture 1 - QA through Lecture 248 - QA. Open Lectures. The sequence starts 1, 10, 100 and 19 precedes 2. Expect 2 before 19 for this numbered series. `backend/app/api/routes/courses.py` orders by category and title. Grouping preserves that order. In `backend/app/services/providers/ocw/web.py`, order_pages has navigation and parent information, but the list does not use it. Preserve meaningful page/link order where known, then natural-sort comparable titles within a sequence with stable ties. Never globally rank unrelated numbers. [Ordering](ordering.png)

### QA-07 · P1 · Assignment type overrides chronology

**Browser and controlled dates, course Assignments and global board.** Without personal deadlines, Exam 1 comes before Problem Set 1 and both have sequence 1. With controlled original dates of February 10 and January 10, 2027 respectively, both screens still put February first. Expect a chronological course view and a deadline-first personal queue with meaningful course order for ties and unscheduled work. Do not invent dates. `backend/app/services/providers/ocw/classify.py` pair_assignments restarts numbering per kind. Both queries in `backend/app/api/routes/courses.py` use kind before sequence. The fixture alone cannot establish real exam placement. [Workspace](chronology.png) · [Board](official.png)

### QA-08 · P1 · Deadline can shift silently and overdue work looks upcoming

**Browser, #47 and #46.** Save March 14, 2027 at 02:30 in New York. The workspace silently saves 03:30 across the spring clock change. Reject nonexistent times or obtain explicit confirmation. A separate valid January 1, 2026 23:45 saved as January 2 04:45Z, correctly representing the same instant. The board calls it Overdue while Dashboard and Overview list it under Upcoming without an explicit overdue label. The dashboard item offers no assignment link. `frontend/lib/coursework.mjs` uses local Date normalization. `StudyOverview.tsx` and `CourseWorkspace.tsx` filter by status without excluding past dates. [Dashboard](dashboard.png) · [Board](board.png)

### QA-09 · P1 · Date edit changes syllabus progress

**Controlled browser, Syllabus.** Mark one of four sections complete and mark a different row removed_upstream in the test DB. Load, change only the active section's planned date, reload. The badge went **1/3 → 1/4 → 1/3**. Expect the active denominator and numerator to remain stable. The API progress query excludes removed items while `frontend/lib/coursework.mjs` counts the entire returned array after a patch. Keep historical rows accessible. [After edit](counter.png)

### QA-10 · P2 · Captions disappear or look like notes

**Controlled browser and parser, #49.** Add one captions and one transcript row alongside the numbered notes. Neither title appeared under course Resources. Expanding the linked syllabus item exposed the caption. `CourseWorkspace.tsx` filters HIDDEN_CATEGORIES even for Resources. Separately, call resource_from_json with title Lecture 2, type Lecture Notes and file /courses/test/lecture2.vtt. With text/vtt the result was captions. With missing MIME or text/plain it was kind other, category lecture_notes. `kind_for` in the OCW classifier lacks filename evidence. Use reliable metadata and conservative VTT/SRT fallback, expose recognizable labels and keep captions separate from notes. Verify against a real source before migrating existing classifications.

### QA-11 · P2 · Refresh leaves removed materials looking current

**Controlled browser and SQLite, inventory and Lectures.** Repeat the same edition import after adding the 250 QA resources above. The transport omits them. The database flagged all 250 removed_upstream, but the inventory reported 260 resources and Lectures still showed 251. Lecture 19 looked like an ordinary link. Preserve saved history while labelling and separating removed entries from current totals. ImportService marks the rows, but the resource query and ResourceRow do not separate them. This is distinct from duplicates. There was one course and 260 distinct resource UIDs.

### QA-12 · P2 · Long filenames break the page

**Browser, SubmissionPanel, #48.** Attach a file named integration- followed by 115 x characters and .txt. Before upload the assignment page fit. After upload document widths were 951, 951, 1231, 1231 and 1440 px at viewport widths 360, 390, 768, 1024 and 1440 respectively. Expect no horizontal page scrolling. FileRow’s unbroken filename lacks wrapping and minimum-width constraints. [360 px](overflow.png)

### QA-13 · P2 · Keyboard focus and workspace location

**Browser, #48 and #49.** Focus Lectures and press Right Arrow. Focus stays on Lectures despite role=tab. Focusing the upload input produces a 1 px target with no parent outline. Reload Syllabus and the workspace returns to Overview. Expect usable arrow navigation or ordinary buttons, a visible file-picker focus indicator and a restorable section. See the local tab state and buttons in `CourseWorkspace.tsx` and sr-only input in `SubmissionPanel.tsx`.

### QA-14 · P2 · Schedule fields lack an unambiguous shared presentation

**Browser, Syllabus, #47.** Open the empty planned-date fields in US Chromium, enter January 1, edit to January 2 and clear. Native month-first fields differ from the board's ISO UTC and the course's local timestamps. Storage round-tripped correctly. Expect an unambiguous visible date such as 2 Jan 2027 and format guidance, including when empty. `CourseWorkspace.tsx` delegates presentation to input type=date. Keep date-only values as YYYY-MM-DD and never shift them through UTC. Native placeholders vary by browser. [Fields](dates.png)

### QA-15 · P2 · Backend health test depends on the developer database

**Automated, developer reliability.** Run the startup cleanup failure test with APP_DATABASE_URL pointing to a migrated temporary SQLite database and again with a blank temporary database. The unmigrated fixture expects degraded in both. With the migrated setting health returned ok. `backend/app/main.py` uses supplied settings for lifespan while `backend/app/db/session.py` and health dependencies use cached global configuration. See `backend/tests/test_storage_startup.py` and `tests/conftest.py` under backend. Isolate the probe to the supplied database. This does not demonstrate a false healthy result in normal single-database deployment.

## 3. Suspicions and open questions

- **S1, count semantics.** The [small fixture](Lectures.png) showed Lectures 3 = two notes plus one video. The stress case showed 251 = 250 notes plus one video. These totals reconciled. A discrepancy with the notes heading alone is not an arithmetic defect. Compare category, kind, UID and removed flags for the reported edition.
- **S2, course sequence.** Navigation comes before naturally sorted residual paths. Deeply nested non-navigation children could drift from their parents. The four test sections followed navigation. Verify with the real sitemap and page links.
- **S3, ambiguous local times.** The spring gap was reproduced. Autumn repeated-hour selection, non-US browsers and second-precision round-trips need independent tests. No confirmed stored date-only shift.
- **S4, import accessibility.** The progressbar in ImportWizard lacks an explicit accessible name in source. The inline runner finished too quickly for screen-reader verification.

## 4. UX and design criticism

Show a student's next task and its course destination together. Label mixed totals as materials and break down notes, video and accessibility files. Distinguish the source page from the local file and explain why a download is missing. Keep the submitted contents visible before confirmation. Avoid two competing completion controls. The inventory rendered a huge synthetic file as 953674.3 MB. Use an appropriate unit and show the configured limit. The global board's raw UTC milliseconds are difficult to scan.

## 5. Successful checks

- The empty dashboard reported no courses and healthy schema 0005. Search showed two editions and a related course, term, year, instructor and licence. Back to results retained the query and three results. Refresh preserved five local files, syllabus progress, personal work, typed draft and submissions. Retry preserved the five downloaded items and reported the persistent 404.
- Syllabus expansion, edits, clearing and completion persisted. Course creation of a personal task, global clearing, cancel and confirm delete worked. Only the personal task exposed deletion. A forced assignment request failure retained an unsaved draft and retry succeeded. A controlled official date remained unchanged after setting a personal date.
- Upload, text extraction, preview, explicit typed draft, second attempt and completion persisted. A retry recovered an interrupted extraction after correcting the temporary runner's multiprocessing guard. This interruption was a harness artifact. A skipped task remained skipped with null completed_at after submission. An aborted submission list request disabled editing and Reload submissions restored it.
- Course links inspected had noopener and noreferrer. The saved lecture endpoint returned HTTP 200, inline application/pdf and 45 bytes. It also responded during a browser external-HTTPS block, with loopback available. This verifies local delivery only. The fixture PDF is a stub.
- Checked document width at all five requested sizes for edition results, syllabus, assignment views and long-name submission. Only the long-name case showed page overflow in those measurements.
- Node 24, npm test in frontend **26/26 passed**. Python 3.12, python -m pytest -q in backend **298 passed, 1 failed** with the migrated default, **299 passed, 1 warning** using a blank temporary APP_DATABASE_URL. The isolated startup test also failed with a migrated disposable database. Browser checks were exploratory, not a new automated suite.

## 6. Not verified

No live MIT import, original screenshots, genuine course archive, full 2,000-plus-resource inventory, remote playback, actual PDF readability, full offline restart or long-running cancellation. No claim of complete keyboard, screen-reader, touch, Windows or cross-browser coverage. The browser widths measure overflow, not every control's usability. No changes proposed to offline scope (#53) or Windows packaging (#54).

## 7. Implementation order

1. Prevent silent omission and loss, including navigation and failed submissions. Retest with saved and unadded answers together.
2. Correct inventory accounting and stale-resource states. Fix location and loading messages that falsely imply missing data. Stabilize the isolated backend test.
3. Align active progress counts, separate date-only values from instants and resolve DST entry before changing presentation.
4. Restore source order for lectures and mixed assignments. Verify caption labels and counts using the confirmed edition.
5. Finish responsive and keyboard fixes. Repeat the same journey on a real import with a safe database copy.

## 8. Minimum before daily use

Require a trustworthy submission receipt, honest missing-material indicators, stable progress, an actionable overdue list, unambiguous scheduling and course-ordered study materials. Until then, keep a separate copy of written answers and verify file availability before studying offline.
