"use client";

import { useEffect, useState } from "react";

import { AssignmentTable } from "@/components/courses/AssignmentTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Panel } from "@/components/ui/Panel";
import { errorMessage } from "@/lib/api/client";
import { listAssignments, type Assignment } from "@/lib/api/courses";

export function AllAssignments() {
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listAssignments()
      .then((r) => setAssignments(r.assignments))
      .catch((e) => setError(errorMessage(e)));
  }, []);

  if (error) {
    return (
      <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
        {error}
      </p>
    );
  }
  if (!assignments) return <p className="text-sm text-stone-500">Loading…</p>;
  if (!assignments.length) {
    return (
      <EmptyState
        framed
        icon="assignments"
        title="No assignments"
        description="Assignments come from imported courses, or you can add your own in a course workspace."
      />
    );
  }
  const open = assignments.filter(
    (a) => a.completion_status !== "completed" && a.completion_status !== "skipped",
  );
  const closed = assignments.filter((a) => !open.includes(a));
  return (
    <div className="space-y-6">
      <Panel title={`To do (${open.length})`} icon="calendar">
        <AssignmentTable
          assignments={open}
          showCourse
          onChange={(next) => setAssignments([...next, ...closed])}
        />
      </Panel>
      {closed.length ? (
        <Panel title={`Done or skipped (${closed.length})`} icon="assignments">
          <AssignmentTable
            assignments={closed}
            showCourse
            onChange={(next) => setAssignments([...open, ...next])}
          />
        </Panel>
      ) : null}
    </div>
  );
}
