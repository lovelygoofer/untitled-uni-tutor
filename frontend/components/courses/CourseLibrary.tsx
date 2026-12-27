"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { CourseDirectory, type DirectoryState } from "@/components/courses/CourseDirectory";
import { PHASE_LABEL, RunStatusPill } from "@/components/courses/ImportWizard";
import { Button } from "@/components/ui/Button";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { errorMessage } from "@/lib/api/client";
import {
  cancelImport,
  listCourses,
  listImports,
  moveImport,
  type Course,
  type ImportRun,
} from "@/lib/api/courses";
import type { CourseSummary } from "@/lib/workspace.mjs";
import {
  etaLabel,
  importAction,
  queueGroups,
  createRequestTracker,
} from "@/lib/import-recovery.mjs";

export function toSummary(c: Course): CourseSummary {
  const p = c.progress;
  return {
    id: c.id,
    title: c.title,
    code: c.course_number,
    edition: [c.term, c.year].filter(Boolean).join(" ") || undefined,
    sourceUrl: c.original_url,
    progress: p,
    detail: p
      ? `${p.syllabus_completed}/${p.syllabus_total} sections done · ` +
        `${p.assignments_completed}/${p.assignments_total} assignments · ` +
        `${p.resources_downloaded} files saved`
      : undefined,
  };
}

/** Loads imported courses into the CourseDirectory and lists imports still in progress. */
export function CourseLibrary({ showImports = true }: { showImports?: boolean }) {
  const [state, setState] = useState<DirectoryState>({ status: "loading" });
  const [runs, setRuns] = useState<ImportRun[] | null>(null);
  const [importsError, setImportsError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const locked = useRef(false);
  const tracker = useRef(createRequestTracker());

  // Refresh course cards when metadata or saved resources finish changing.
  const courseRevision = (runs ?? [])
    .filter((run) => run.course_id)
    .map((run) => `${run.id}:${run.status}:${run.progress.downloaded ?? 0}`)
    .join("|");
  useEffect(() => {
    const controller = new AbortController();
    listCourses(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) {
          setState({ status: "ready", courses: result.courses.map(toSummary) });
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted) setState({ status: "error", message: errorMessage(error) });
      });
    return () => controller.abort();
  }, [courseRevision]);

  useEffect(() => {
    if (!showImports || busy) return;
    const controller = new AbortController();
    const request = tracker.current;
    const token = request.begin();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await listImports(controller.signal);
        if (request.isCurrent(token) && !controller.signal.aborted) {
          setRuns(result.imports);
          setImportsError(null);
        }
      } catch (error) {
        if (request.isCurrent(token) && !controller.signal.aborted)
          setImportsError(errorMessage(error));
      } finally {
        if (request.isCurrent(token) && !controller.signal.aborted)
          timer = setTimeout(() => void poll(), 1500);
      }
    }
    void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
      request.invalidate();
    };
  }, [showImports, busy, refreshVersion]);

  async function mutate(action: () => Promise<ImportRun>) {
    if (locked.current) return;
    locked.current = true;
    tracker.current.invalidate();
    setBusy(true);
    setActionError(null);
    try {
      const changed = await action();
      setRuns(
        (previous) => previous?.map((run) => (run.id === changed.id ? changed : run)) ?? null,
      );
      // The other queue positions may have changed too; refresh the whole snapshot before enabling controls.
      const result = await listImports();
      setRuns(result.imports);
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      locked.current = false;
      setBusy(false);
      setRefreshVersion((version) => version + 1);
    }
  }

  const { active, queued, history } = queueGroups(runs ?? []);

  return (
    <div className="space-y-9">
      <CourseDirectory state={state} />
      {showImports && (
        <section
          id="downloads"
          aria-label="Recent import history"
          className="border-t-2 border-ink"
        >
          <h2 className="pt-2.5 pb-2 font-serif text-lg font-semibold text-ink">
            Download management
          </h2>
          {actionError ? (
            <Notice tone="error" role="alert">
              {actionError}
            </Notice>
          ) : null}
          <h3 className="mt-3 font-semibold text-ink">Currently importing</h3>
          {runs && !active.length ? <p className="text-xs text-muted">No active import.</p> : null}
          <ul className="divide-y divide-line">
            {active.map((run) => (
              <li key={run.id} className="space-y-2 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Link
                    className="link [overflow-wrap:anywhere]"
                    href={`/courses/import?run=${run.id}`}
                  >
                    {run.progress.title ?? run.source_url}
                  </Link>
                  <RunStatusPill status={run.status} />
                </div>
                <p className="text-sm text-body">
                  {run.status === "cancelling"
                    ? "Stopping safely"
                    : (PHASE_LABEL[run.progress.phase ?? ""] ?? run.progress.phase)}
                  {run.status === "downloading"
                    ? ` · ${run.progress.downloaded ?? 0} of ${run.progress.total ?? 0} files saved · ${etaLabel(run.progress.eta_seconds)}`
                    : ""}
                </p>
                {(run.progress.total ?? 0) > 0 ? (
                  <progress
                    className="w-full"
                    aria-label="Import progress"
                    value={run.progress.done ?? 0}
                    max={run.progress.total}
                  />
                ) : null}
                <Button
                  disabled={busy || run.status === "cancelling"}
                  onClick={() => void mutate(() => cancelImport(run.id))}
                >
                  Cancel
                </Button>
              </li>
            ))}
          </ul>
          <h3 className="mt-4 font-semibold text-ink">Up next</h3>
          {runs && !queued.length ? <p className="text-xs text-muted">No queued imports.</p> : null}
          <ol className="divide-y divide-line">
            {queued.map((run, index) => (
              <li key={run.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <div className="min-w-0">
                  <Link
                    className="link [overflow-wrap:anywhere]"
                    href={`/courses/import?run=${run.id}`}
                  >
                    {index + 1}. {run.progress.title ?? run.source_url}
                  </Link>
                  <p className="text-xs text-muted">
                    {run.progress.queue_phase === "download"
                      ? etaLabel(run.progress.eta_seconds, true)
                      : "Waiting to read course metadata"}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    disabled={busy || index === 0}
                    onClick={() => void mutate(() => moveImport(run.id, "up"))}
                  >
                    Move up
                  </Button>
                  <Button
                    disabled={busy || index === queued.length - 1}
                    onClick={() => void mutate(() => moveImport(run.id, "down"))}
                  >
                    Move down
                  </Button>
                  <Button disabled={busy} onClick={() => void mutate(() => cancelImport(run.id))}>
                    Remove
                  </Button>
                </div>
              </li>
            ))}
          </ol>
          <h2 className="pt-2.5 pb-2 font-serif text-lg font-semibold text-ink">Recent imports</h2>
          {runs === null && !importsError ? <Loading label="Loading import history…" /> : null}
          {importsError ? (
            <Notice tone="error" role="alert">
              Import history unavailable: {importsError}. Refresh this page to try again.
            </Notice>
          ) : null}
          {runs && !history.length ? (
            <p className="text-xs text-muted">No recent imports.</p>
          ) : null}
          <ul className="divide-y divide-line">
            {history.map((r) => (
              <li
                key={r.id}
                className="grid items-center gap-x-4 gap-y-1.5 py-2.5 sm:grid-cols-[minmax(0,1fr)_auto_7.5rem]"
              >
                <span className="truncate text-xs text-body" title={r.source_url}>
                  {r.progress.title ?? r.source_url}
                </span>
                <span>
                  <RunStatusPill status={r.status} />
                </span>
                <Link
                  href={`/courses/import?run=${r.id}`}
                  className="link justify-self-start text-xs sm:justify-self-end"
                >
                  {importAction(r.status)}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
