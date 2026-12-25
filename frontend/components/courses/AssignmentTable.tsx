"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";

import { SubmissionPanel } from "@/components/courses/SubmissionPanel";
import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { Button } from "@/components/ui/Button";
import { useKeepFocus } from "@/components/ui/useKeepFocus";
import { errorMessage } from "@/lib/api/client";
import {
  deleteAssignment,
  getCourse,
  patchAssignment,
  type Assignment,
  type CompletionStatus,
  type Resource,
} from "@/lib/api/courses";

import {
  deadlineEdit,
  saveDeadline,
  replaceRecord,
  submittedAssignment,
} from "@/lib/coursework.mjs";
import { canDelete, createMutationGate, confirmDelete, deadlineState } from "@/lib/assignments.mjs";

const STATUS_LABELS: Record<CompletionStatus, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
  skipped: "Skipped",
};

export function deadlineTone(a: Assignment, now: number): string {
  const state = deadlineState(a, now);
  if (state === "Overdue") return "text-red-700 font-medium";
  if (state !== "Upcoming") return "text-stone-500";
  if (deadlineState(a, now + 3 * 24 * 3600 * 1000) === "Overdue")
    return "text-amber-800 font-medium";
  return "text-stone-700";
}

function ResourceLink({ resource, label }: { resource?: Resource; label: string }) {
  if (!resource) return null;
  return <ResourceAccess resource={resource} label={label} />;
}

function Row({
  assignment,
  now,
  resources,
  showCourse,
  onChange,
  onDelete,
}: {
  assignment: Assignment;
  now: number;
  resources: Map<string, Resource>;
  showCourse: boolean;
  onChange: (a: Assignment) => void;
  onDelete: (id: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [showSolution, setShowSolution] = useState(false);
  const [showSubmit, setShowSubmit] = useState(false);
  const a = assignment;
  const gate = useMemo(() => createMutationGate(), []);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<string | null>(null);
  const [submissionBusy, setSubmissionBusy] = useState(false);
  const edit = deadlineEdit(a.personal_deadline, draft);
  const rowRef = useRef<HTMLLIElement>(null);
  const rememberFocus = useKeepFocus(rowRef, busy);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  async function refreshSubmitted() {
    try {
      onChange(await submittedAssignment(a, getCourse));
      setRefreshError(null);
    } catch (e) {
      setRefreshError(errorMessage(e));
    }
  }

  async function run(action: () => Promise<void>) {
    if (submissionBusy || gate.isBusy()) return;
    rememberFocus();
    setBusy(true);
    setError(null);
    try {
      await gate.run(action);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function update(body: Parameters<typeof patchAssignment>[1]) {
    return run(async () => onChange(await patchAssignment(a.id, body)));
  }

  function remove() {
    if (submissionBusy || gate.isBusy() || !confirmDelete(a, (message) => window.confirm(message)))
      return;
    return run(async () => {
      await deleteAssignment(a.id);
      onDelete(a.id);
    });
  }

  return (
    <li ref={rowRef} className="py-3">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-full lg:basis-64">
          <p
            className={`text-sm font-medium ${a.completion_status === "completed" ? "text-stone-400 line-through" : "text-stone-900"}`}
          >
            {a.title}
          </p>
          <p className="text-xs text-stone-500">
            {showCourse && a.course ? (
              <>
                <Link href={`/courses/${a.course.id}`} className="underline">
                  {a.course.course_number}
                </Link>{" "}
                ·{" "}
              </>
            ) : null}
            {a.kind.replace("_", " ")}
            {a.needs_review ? " · suggested from the course, please review" : ""}
            {a.original_deadline
              ? ` · original due: ${a.original_deadline}`
              : " · no original deadline"}
          </p>
          {a.instructions ? (
            <details className="my-2 text-sm">
              <summary className="cursor-pointer font-medium">Assignment instructions</summary>
              <p className="mt-2 leading-relaxed whitespace-pre-wrap">{a.instructions}</p>
            </details>
          ) : null}
          <p className="mt-1 flex flex-wrap gap-3 text-xs">
            <ResourceLink
              resource={a.problem_resource_id ? resources.get(a.problem_resource_id) : undefined}
              label="Problems"
            />
            {a.solution_resource_id && resources.size ? (
              showSolution ? (
                <ResourceLink resource={resources.get(a.solution_resource_id)} label="Solution" />
              ) : (
                <button
                  type="button"
                  className="text-stone-500 underline"
                  onClick={() => setShowSolution(true)}
                >
                  Reveal solution
                </button>
              )
            ) : null}
            {a.needs_review ? (
              <button
                type="button"
                className="text-stone-500 underline"
                disabled={busy || submissionBusy}
                onClick={() => update({ needs_review: false })}
              >
                Looks right
              </button>
            ) : null}
            <button
              type="button"
              className="font-medium text-stone-700 underline"
              disabled={busy || submissionBusy}
              onClick={() => setShowSubmit(!showSubmit)}
              aria-expanded={showSubmit}
            >
              {showSubmit ? "Hide submissions" : "Submissions and evaluation"}
            </button>
          </p>
          {showSubmit ? (
            <SubmissionPanel
              assignmentId={a.id}
              disabled={busy}
              onBusyChange={setSubmissionBusy}
              onSubmitted={refreshSubmitted}
            />
          ) : null}
        </div>
        <label className="text-xs text-stone-600">
          <span className="block">My deadline (UTC; blank clears)</span>
          <input
            type="datetime-local"
            className={`max-w-full rounded border border-stone-300 px-2 py-1 text-xs ${deadlineTone(a, now)}`}
            value={edit.value}
            disabled={busy || submissionBusy}
            onChange={(e) => setDraft(e.target.value)}
          />
          <span className="block">Saved: {edit.persisted || "Not set"} (UTC)</span>
          <span className="block">{deadlineState(a, now)}</span>
          {edit.dirty ? (
            <span className="block">
              Unsaved draft
              <Button
                disabled={busy || submissionBusy}
                onClick={() =>
                  void run(async () =>
                    onChange(
                      await saveDeadline(
                        edit.value,
                        (body) => patchAssignment(a.id, body),
                        () => setDraft(null),
                      ),
                    ),
                  )
                }
              >
                Save / retry
              </Button>
              <Button
                disabled={busy || submissionBusy}
                onClick={() => {
                  setDraft(null);
                  setError(null);
                }}
              >
                Revert
              </Button>
            </span>
          ) : null}
        </label>
        <label className="text-xs text-stone-600">
          <span className="block">Status</span>
          <select
            className="rounded border border-stone-300 px-2 py-1 text-xs"
            disabled={busy || submissionBusy}
            aria-label={`Status for ${a.title}`}
            value={a.completion_status}
            onChange={(e) => update({ completion_status: e.target.value as CompletionStatus })}
          >
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {canDelete(a) ? (
          <Button
            disabled={busy || submissionBusy}
            onClick={remove}
            aria-label={`Delete ${a.title}`}
          >
            Delete
          </Button>
        ) : null}
      </div>
      {refreshError && (
        <div role="alert">
          Submitted, but assignment status could not be refreshed. {refreshError}
          <Button disabled={busy || submissionBusy} onClick={() => void run(refreshSubmitted)}>
            Reload status
          </Button>
        </div>
      )}
      {busy ? <p role="status">Saving…</p> : null}
      {error ? (
        <p role="alert" className="mt-1 text-xs text-red-700">
          {error}
        </p>
      ) : null}
    </li>
  );
}

export function AssignmentTable({
  assignments,
  now,
  resources = [],
  showCourse = false,
  onChange,
}: {
  assignments: Assignment[];
  /** From useDeadlineClock in the view that loads the assignments. */
  now: number;
  resources?: Resource[];
  showCourse?: boolean;
  onChange: (update: (previous: Assignment[]) => Assignment[]) => void;
}) {
  const byId = new Map(resources.map((r) => [r.id, r]));
  return (
    <ul className="divide-y divide-stone-100">
      {assignments.map((a) => (
        <Row
          key={a.id}
          assignment={a}
          now={now}
          resources={byId}
          showCourse={showCourse}
          onChange={(updated) => onChange(replaceRecord(updated))}
          onDelete={(id) => onChange((assignments) => assignments.filter((x) => x.id !== id))}
        />
      ))}
    </ul>
  );
}
