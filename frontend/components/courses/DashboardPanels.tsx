"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { deadlineTone } from "@/components/courses/AssignmentTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Panel } from "@/components/ui/Panel";
import { errorMessage } from "@/lib/api/client";
import { listAssignments, listCourses, type Assignment, type Course } from "@/lib/api/courses";

export function DashboardPanels() {
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([listCourses(), listAssignments()])
      .then(([c, a]) => {
        setCourses(c.courses);
        setAssignments(a.assignments);
      })
      .catch((e) => setError(errorMessage(e)));
  }, []);

  const upcoming = assignments
    .filter((a) => a.personal_deadline && !["completed", "skipped"].includes(a.completion_status))
    .slice(0, 8);

  return (
    <>
      <Panel
        title="Courses"
        icon="courses"
        headingId="courses-heading"
        action={
          <Link href="/courses/import" className="text-xs font-medium text-stone-700 underline">
            Import a course
          </Link>
        }
      >
        {error ? <p className="text-sm text-red-700">{error}</p> : null}
        {courses && courses.length === 0 ? (
          <EmptyState
            icon="courses"
            title="No courses yet"
            description="Import a course from MIT OpenCourseWare to get started."
          />
        ) : null}
        {courses?.length ? (
          <ul className="divide-y divide-stone-100">
            {courses.map((c) => (
              <li key={c.id} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                <Link
                  href={`/courses/${c.id}`}
                  className="font-medium text-stone-900 hover:underline"
                >
                  {c.course_number} · {c.title}
                </Link>
                {c.progress ? (
                  <span className="text-xs text-stone-500">
                    {c.progress.syllabus_completed}/{c.progress.syllabus_total} sections ·{" "}
                    {c.progress.assignments_completed}/{c.progress.assignments_total} assignments
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </Panel>
      <Panel title="Upcoming deadlines" icon="calendar" headingId="deadlines-heading">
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
            icon="calendar"
            title="Nothing scheduled"
            description="Set your own deadlines on assignments; OCW courses do not publish due dates."
          />
        )}
      </Panel>
    </>
  );
}
