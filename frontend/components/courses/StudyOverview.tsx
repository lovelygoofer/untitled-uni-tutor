"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import {
  deadlineTime,
  deadlineState as classifyDeadline,
  displayDeadline,
} from "@/lib/assignments.mjs";
import { deadlineTone, useDeadlineClock } from "@/components/courses/AssignmentTable";
import { Button } from "@/components/ui/Button";
import { dashboardState, deadlineHref } from "@/lib/dashboard.mjs";
import { EmptyState } from "@/components/ui/EmptyState";
import { Panel } from "@/components/ui/Panel";
import { errorMessage } from "@/lib/api/client";
import { listAssignments, listCourses, type Assignment, type Course } from "@/lib/api/courses";

/** Upcoming personal deadlines and overall completion, across imported courses. */
export function StudyOverview() {
  const now = useDeadlineClock();
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [courseError, setCourseError] = useState<string | null>(null);
  const [assignmentError, setAssignmentError] = useState<string | null>(null);
  const [courseVersion, setCourseVersion] = useState(0);
  const [assignmentVersion, setAssignmentVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    listCourses(controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) setCourses(r.courses);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setCourseError(errorMessage(e));
      });
    return () => controller.abort();
  }, [courseVersion]);

  useEffect(() => {
    let cancelled = false;
    listAssignments()
      .then((r) => {
        if (!cancelled) setAssignments(r.assignments);
      })
      .catch((e) => {
        if (!cancelled) setAssignmentError(errorMessage(e));
      });
    return () => {
      cancelled = true;
    };
  }, [assignmentVersion]);

  const upcoming = (assignments ?? [])
    .filter((a) => ["Overdue", "Upcoming"].includes(classifyDeadline(a, now)))
    .sort((a, b) => (deadlineTime(a.personal_deadline) ?? 0) - (deadlineTime(b.personal_deadline) ?? 0))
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

  const deadlineState = dashboardState(assignments === null ? null : upcoming, assignmentError);
  const progressState = dashboardState(courses, courseError);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Personal deadlines" icon="calendar">
        {deadlineState === "error" ? (
          <div role="alert">
            <p>{assignmentError}</p>
            <Button
              onClick={() => {
                setAssignmentError(null);
                setAssignments(null);
                setAssignmentVersion((v) => v + 1);
              }}
            >
              Retry deadlines
            </Button>
          </div>
        ) : deadlineState === "loading" ? (
          <p role="status">Loading deadlines…</p>
        ) : deadlineState === "ready" ? (
          <ul className="divide-y divide-stone-100">
            {upcoming.map((a) => (
              <li key={a.id} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                <span>
                  {deadlineHref(a, courses) ? (
                    <Link
                      href={deadlineHref(a, courses)!}
                      className="font-medium text-stone-900 underline"
                    >
                      {a.title}
                    </Link>
                  ) : (
                    <span>{a.title} · Course unavailable</span>
                  )}
                  {a.course ? (
                    <span className="ml-2 text-xs text-stone-500">{a.course.course_number}</span>
                  ) : null}
                </span>
                <span className={`text-xs ${deadlineTone(a, now)}`}>
                  {classifyDeadline(a, now)} · {displayDeadline(a.personal_deadline)}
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
        {progressState === "error" ? (
          <div role="alert">
            <p>{courseError}</p>
            <Button
              onClick={() => {
                setCourseError(null);
                setCourses(null);
                setCourseVersion((v) => v + 1);
              }}
            >
              Retry progress
            </Button>
          </div>
        ) : progressState === "loading" ? (
          <p role="status">Loading progress…</p>
        ) : progressState === "ready" ? (
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <dt className="text-stone-500">Course pages done</dt>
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
