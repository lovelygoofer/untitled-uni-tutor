"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { RunStatusPill } from "@/components/courses/ImportWizard";
import { EmptyState } from "@/components/ui/EmptyState";
import { errorMessage } from "@/lib/api/client";
import {
  ACTIVE_RUN_STATUSES,
  listCourses,
  listImports,
  type Course,
  type ImportRun,
} from "@/lib/api/courses";

function Bar({ done, total }: { done: number; total: number }) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-stone-100" aria-hidden="true">
      <div className="h-full bg-emerald-500" style={{ width: `${pct}%` }} />
    </div>
  );
}

export function CourseList() {
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [runs, setRuns] = useState<ImportRun[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([listCourses(), listImports()])
      .then(([c, i]) => {
        setCourses(c.courses);
        setRuns(i.imports);
      })
      .catch((e) => setError(errorMessage(e)));
  }, []);

  const pending = runs.filter(
    (r) => ACTIVE_RUN_STATUSES.includes(r.status) || r.status === "awaiting_selection",
  );

  return (
    <div className="space-y-6">
      <div className="flex justify-end">
        <Link
          href="/courses/import"
          className="rounded-lg bg-stone-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-stone-700"
        >
          Import a course
        </Link>
      </div>
      {error ? (
        <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
          {error}
        </p>
      ) : null}
      {pending.length ? (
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
      {courses && courses.length === 0 ? (
        <EmptyState
          framed
          icon="courses"
          title="No courses imported"
          description="Import a course from MIT OpenCourseWare to get its syllabus, resources and assignments here."
        />
      ) : null}
      {courses && courses.length > 0 ? (
        <ul className="grid gap-4 md:grid-cols-2">
          {courses.map((c) => {
            const p = c.progress;
            return (
              <li key={c.id}>
                <Link
                  href={`/courses/${c.id}`}
                  className="block rounded-xl border border-stone-200 bg-white p-5 shadow-[0_1px_2px_rgb(0_0_0/0.04)] hover:border-stone-300"
                >
                  <p className="text-xs font-medium tracking-wide text-stone-500 uppercase">
                    {c.course_number} · {[c.term, c.year].filter(Boolean).join(" ")}
                  </p>
                  <p className="mt-1 font-serif text-xl text-stone-900">{c.title}</p>
                  <p className="mt-1 text-sm text-stone-600">{c.instructors.join(", ")}</p>
                  {p ? (
                    <div className="mt-4 space-y-1 text-xs text-stone-600">
                      <p>
                        {p.syllabus_completed}/{p.syllabus_total} sections done ·{" "}
                        {p.assignments_completed}/{p.assignments_total} assignments ·{" "}
                        {p.resources_downloaded} files
                      </p>
                      <Bar
                        done={p.syllabus_completed + p.assignments_completed}
                        total={p.syllabus_total + p.assignments_total}
                      />
                    </div>
                  ) : null}
                </Link>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
