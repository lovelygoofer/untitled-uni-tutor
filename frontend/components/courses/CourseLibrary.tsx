"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { CourseDirectory, type DirectoryState } from "@/components/courses/CourseDirectory";
import { RunStatusPill } from "@/components/courses/ImportWizard";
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
    <div className="space-y-6">
      {showImports && (
        <section aria-label="Recent import history" className="space-y-2">
          <h2 className="text-sm font-semibold text-stone-800">Recent imports</h2>
          {runs === null && !importsError ? <p role="status">Loading import history…</p> : null}
          {importsError ? (
            <p role="alert" className="text-sm text-red-700">
              Import history unavailable: {importsError}. Refresh this page to try again.
            </p>
          ) : null}
          {runs && !history.length ? (
            <p className="text-sm text-stone-500">No recent imports.</p>
          ) : null}
          <ul className="space-y-2">
            {history.map((r) => (
              <li
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50/60 px-4 py-3 text-sm"
              >
                <span className="truncate text-stone-800">{r.source_url}</span>
                <span className="flex items-center gap-3">
                  <RunStatusPill status={r.status} />
                  <Link href={`/courses/import?run=${r.id}`} className="underline">
                    {importAction(r.status)}
                  </Link>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <CourseDirectory state={state} />
    </div>
  );
}
