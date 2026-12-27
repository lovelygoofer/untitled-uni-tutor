# Course download management

My Courses → Download management lists the active phase, waiting phases in priority order,
and recent runs (including runs awaiting resource selection). Open a run to confirm files,
retry/resume, or see its report. Imports continue on navigation. Each edition is individually
confirmed; no bulk import or additional concurrent network worker is introduced.

* SQLite `import_runs.status = queued` and `progress_json.queue_phase/queue_order` are the
  authoritative waiting queue. No schema migration or storage path change. A single
  process-local worker claims the head under the service control lock, executes it and
  releases the slot before claiming the next. No slot is held during resource selection.
* POST /api/imports/{id}/move?direction=up|down swaps waiting neighbors; if the phase
  has started it returns 409. Existing selection, retry and cancellation endpoints remain.
  GET /api/imports includes all waiting/active/selection-required runs plus recent terminal
  runs (limit applies to terminal history). Clients must handle queued and cancelling.
* Cancellation of a waiting run is immediate. An active run exposes cancelling until
  cleanup finishes. Cancellation is cooperative at network chunks, request/retry boundaries,
  metadata loops and extraction subprocess polling. A blocked synchronous socket operation
  is bounded by the configured HTTP timeout; cancellation does not close the shared HTTP
  client or interrupt another request. FileStore removes the partial temp file on cancellation.
  Once a complete blob has been finalized, its reference is committed; previously saved files
  are never removed by cancellation. A cancelled extraction may leave a valid saved file
  without extracted text.
* Waiting runs survive restart, retaining their chosen priority. A previously active phase
  becomes interrupted and needs explicit Retry; partial resources are recovered by the
  existing startup recovery. The queue is resumed on normal startup. This is a single-app
  process design; multiple independent backend processes using one database are unsupported.
* ETA is download-work only, using actual received bytes, known sizes (including response
  Content-Length), and completed resource durations for unknown sizes. It excludes future
  extraction time and queue wait, rounds for display, and expires after ten seconds without
  updated progress. A recent completed import may supply an approximate download-only
  estimate for queued confirmed selections; otherwise the estimate is unknown.
