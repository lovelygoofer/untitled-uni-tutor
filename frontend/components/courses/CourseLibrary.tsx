"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { CourseDirectory, type DirectoryState } from "@/components/courses/CourseDirectory";
import { RunStatusPill } from "@/components/courses/ImportWizard";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { errorMessage } from "@/lib/api/client";
import { listCourses, listImports, type Course, type ImportRun } from "@/lib/api/courses";
import type { CourseSummary } from "@/lib/workspace.mjs";
import { importAction, visibleImportRuns } from "@/lib/import-recovery.mjs";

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
    listImports(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setRuns(result.imports);
      })
      .catch((error) => {
        if (!controller.signal.aborted) setImportsError(errorMessage(error));
      });
    return () => controller.abort();
  }, []);

  const history = visibleImportRuns(runs ?? []);

  return (
    <div className="space-y-9">
      <CourseDirectory state={state} />
      {showImports && (
        <section aria-label="Recent import history" className="border-t-2 border-ink">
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
                  {r.source_url}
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
