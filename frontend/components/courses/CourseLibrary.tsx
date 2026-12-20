"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { CourseDirectory, type DirectoryState } from "@/components/courses/CourseDirectory";
import { RunStatusPill } from "@/components/courses/ImportWizard";
import { errorMessage } from "@/lib/api/client";
import {
  ACTIVE_RUN_STATUSES,
  listCourses,
  listImports,
  type Course,
  type ImportRun,
} from "@/lib/api/courses";
import type { CourseSummary } from "@/lib/workspace.mjs";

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
  const [runs, setRuns] = useState<ImportRun[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([listCourses(controller.signal), listImports(controller.signal)])
      .then(([c, i]) => {
        setState({ status: "ready", courses: c.courses.map(toSummary) });
        setRuns(i.imports);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setState({ status: "error", message: errorMessage(e) });
      });
    return () => controller.abort();
  }, []);

  const pending = runs.filter(
    (r) => ACTIVE_RUN_STATUSES.includes(r.status) || r.status === "awaiting_selection",
  );

  return (
    <div className="space-y-6">
      {showImports && pending.length ? (
        <ul className="space-y-2">
          {pending.map((r) => (
            <li
              key={r.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50/60 px-4 py-3 text-sm"
            >
              <span className="truncate text-stone-800">{r.source_url}</span>
              <span className="flex items-center gap-3">
                <RunStatusPill status={r.status} />
                <Link href={`/courses/import?run=${r.id}`} className="underline">
                  {r.status === "awaiting_selection" ? "Choose downloads" : "View progress"}
                </Link>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <CourseDirectory state={state} />
    </div>
  );
}
