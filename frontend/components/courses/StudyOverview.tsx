"use client";

import { useEffect, useState } from "react";

import { deadlineTone } from "@/components/courses/AssignmentTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Panel } from "@/components/ui/Panel";
import { errorMessage } from "@/lib/api/client";
import { listAssignments, listCourses, type Assignment, type Course } from "@/lib/api/courses";

/** Upcoming personal deadlines and overall completion, across imported courses. */
export function StudyOverview() {
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([listCourses(controller.signal), listAssignments()])
      .then(([c, a]) => {
        setCourses(c.courses);
        setAssignments(a.assignments);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e));
      });
    return () => controller.abort();
  }, []);

  const upcoming = assignments
    .filter((a) => a.personal_deadline && !["completed", "skipped"].includes(a.completion_status))
    .sort((a, b) => (a.personal_deadline ?? "").localeCompare(b.personal_deadline ?? ""))
    .slice(0, 8);
  const totals = (courses ?? []).reduce(
    (t, c) => ({
      sections: t.sections + (c.progress?.syllabus_total ?? 0),
      sectionsDone: t.sectionsDone + (c.progress?.syllabus_completed ?? 0),
      work: t.work + (c.progress?.assignments_total ?? 0),
      workDone: t.workDone + (c.progress?.assignments_completed ?? 0),
    }),
    { sections: 0, sectionsDone: 0, work: 0, workDone: 0 },
  );

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Upcoming deadlines" icon="calendar">
        {error ? (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        ) : null}
        {upcoming.length ? (
          <ul className="divide-y divide-stone-100">
            {upcoming.map((a) => (
              <li key={a.id} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                <span>
                  <span className="font-medium text-stone-900">{a.title}</span>
                  {a.course ? (
                    <span className="ml-2 text-xs text-stone-500">{a.course.course_number}</span>
                  ) : null}
                </span>
                <span className={`text-xs ${deadlineTone(a)}`}>
                  {new Date(a.personal_deadline as string).toLocaleString()}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            title="Nothing scheduled"
            description="Set personal deadlines on assignments; OCW courses publish no due dates."
          />
        )}
      </Panel>
      <Panel title="Study progress" icon="progress">
        {courses?.length ? (
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <dt className="text-stone-500">Syllabus sections done</dt>
            <dd>
              {totals.sectionsDone} of {totals.sections}
            </dd>
            <dt className="text-stone-500">Assignments done</dt>
            <dd>
              {totals.workDone} of {totals.work}
            </dd>
          </dl>
        ) : (
          <EmptyState
            title="No progress yet"
            description="Import a course and mark sections and assignments as done."
          />
        )}
      </Panel>
    </div>
  );
}
