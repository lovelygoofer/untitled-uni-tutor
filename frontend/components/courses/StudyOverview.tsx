"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { DeadlineList } from "@/components/assignments/DeadlineList";
import { STATUS_LABELS, STATUS_TONES } from "@/components/assignments/status";
import { useDeadlineClock } from "@/components/assignments/useDeadlineClock";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Loading } from "@/components/ui/Loading";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator } from "@/components/ui/StatusIndicator";
import { errorMessage } from "@/lib/api/client";
import { listAssignments, listCourses, type Assignment, type Course } from "@/lib/api/courses";
import { formatDay, recentWork, scheduledAssignments } from "@/lib/assignments.mjs";
import { dashboardState, deadlineHref } from "@/lib/dashboard.mjs";
import { courseHref } from "@/lib/workspace.mjs";

function LoadFailed({
  message,
  retry,
  onRetry,
}: {
  message: string | null;
  retry: string;
  onRetry: () => void;
}) {
  return (
    <Notice tone="error" role="alert">
      <p>{message}</p>
      <Button className="mt-2" onClick={onRetry}>
        {retry}
      </Button>
    </Notice>
  );
}

function RecentWork({ items, courses }: { items: Assignment[]; courses: Course[] | null }) {
  return (
    <Panel title="Recent work" icon="assignments" variant="open">
      {items.length ? (
        <ul className="divide-y divide-line">
          {items.map((a) => {
            const href = deadlineHref(a, courses);
            return (
              <li key={a.id} className="py-2.5 first:pt-1">
                {href ? (
                  <Link
                    href={href}
                    className="font-medium text-ink hover:text-brand hover:underline"
                  >
                    {a.title}
                  </Link>
                ) : (
                  <span className="text-ink">{a.title}</span>
                )}
                <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                  <StatusIndicator
                    tone={STATUS_TONES[a.completion_status]}
                    label={STATUS_LABELS[a.completion_status]}
                  />
                  {a.course?.course_number}
                  {a.completion_status === "completed" ? (
                    <span>{formatDay(a.completed_at)}</span>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="pt-1 text-xs text-muted">
          Assignments you start or finish are listed here, so you can pick up where you left off.
        </p>
      )}
    </Panel>
  );
}

/** Completion course by course, for the progress page. */
function CourseProgressList({ courses }: { courses: Course[] }) {
  return (
    <Panel title="By course" icon="courses">
      <ul className="divide-y divide-line">
        {courses.map((c) => (
          <li
            key={c.id}
            className="grid gap-x-8 gap-y-3 py-4 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]"
          >
            <Link href={courseHref(c.id) ?? "/courses"} className="group min-w-0">
              <span className="block text-xs font-semibold text-brand">{c.course_number}</span>
              <span className="font-serif text-lg leading-snug text-ink group-hover:underline">
                {c.title}
              </span>
            </Link>
            {c.progress ? (
              <div className="grid content-center gap-3 sm:grid-cols-2">
                <Meter
                  label="Course pages"
                  done={c.progress.syllabus_completed}
                  total={c.progress.syllabus_total}
                />
                <Meter
                  label="Assignments"
                  done={c.progress.assignments_completed}
                  total={c.progress.assignments_total}
                />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/**
 * Overdue and upcoming personal deadlines, recent work and completion, across imported
 * courses. The dashboard places its course list and system status beside them; the
 * progress page adds completion course by course.
 */
export function StudyOverview({
  view,
  library,
  status,
}: {
  view: "dashboard" | "progress";
  library?: React.ReactNode;
  status?: React.ReactNode;
}) {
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

  const scheduled = scheduledAssignments(assignments ?? [], now).slice(0, 8);
  const totals = (courses ?? []).reduce(
    (t, c) => ({
      sections: t.sections + (c.progress?.syllabus_total ?? 0),
      sectionsDone: t.sectionsDone + (c.progress?.syllabus_completed ?? 0),
      work: t.work + (c.progress?.assignments_total ?? 0),
      workDone: t.workDone + (c.progress?.assignments_completed ?? 0),
    }),
    { sections: 0, sectionsDone: 0, work: 0, workDone: 0 },
  );
  const deadlineState = dashboardState(assignments === null ? null : scheduled, assignmentError);
  const progressState = dashboardState(courses, courseError);

  const deadlines = (
    <Panel
      title="Personal deadlines"
      icon="calendar"
      action={
        <Link href="/assignments" className="link text-xs">
          All assignments
        </Link>
      }
    >
      {deadlineState === "error" ? (
        <LoadFailed
          message={assignmentError}
          retry="Retry deadlines"
          onRetry={() => {
            setAssignmentError(null);
            setAssignments(null);
            setAssignmentVersion((v) => v + 1);
          }}
        />
      ) : deadlineState === "loading" ? (
        <Loading label="Loading deadlines…" lines={3} />
      ) : deadlineState === "ready" ? (
        <DeadlineList items={scheduled} courses={courses} now={now} />
      ) : (
        <EmptyState
          icon="calendar"
          title="Nothing scheduled"
          description="Set personal deadlines on assignments; OCW courses publish no due dates."
        />
      )}
    </Panel>
  );

  const progress = (
    <Panel title="Study progress" icon="progress" variant="open">
      {progressState === "error" ? (
        <LoadFailed
          message={courseError}
          retry="Retry progress"
          onRetry={() => {
            setCourseError(null);
            setCourses(null);
            setCourseVersion((v) => v + 1);
          }}
        />
      ) : progressState === "loading" ? (
        <Loading label="Loading progress…" lines={2} />
      ) : progressState === "ready" ? (
        <div className="space-y-4 pt-1">
          <Meter
            label="Course pages done"
            done={totals.sectionsDone}
            total={totals.sections}
            text={`${totals.sectionsDone} of ${totals.sections}`}
          />
          <Meter
            label="Assignments done"
            done={totals.workDone}
            total={totals.work}
            text={`${totals.workDone} of ${totals.work}`}
          />
        </div>
      ) : (
        <EmptyState
          icon="progress"
          title="No progress yet"
          description="Import a course and mark sections and assignments as done."
        />
      )}
    </Panel>
  );

  const recent = assignments?.length ? (
    <RecentWork items={recentWork(assignments)} courses={courses} />
  ) : null;

  return (
    <div className="grid items-start gap-x-10 gap-y-8 xl:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="min-w-0 space-y-8">
        {view === "dashboard" ? (
          <>
            {deadlines}
            {library}
          </>
        ) : (
          <>
            {courses?.length ? <CourseProgressList courses={courses} /> : null}
            {deadlines}
          </>
        )}
      </div>
      <div className="grid min-w-0 items-start gap-8 md:grid-cols-2 xl:grid-cols-1">
        {progress}
        {recent}
        {status}
      </div>
    </div>
  );
}
