"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";

import { deadlineTone } from "@/components/assignments/DeadlineList";
import { KIND_LABELS, STATUS_LABELS, STATUS_TONES } from "@/components/assignments/status";
import { SubmissionPanel } from "@/components/courses/SubmissionPanel";
import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Notice } from "@/components/ui/Notice";
import { StatusIndicator } from "@/components/ui/StatusIndicator";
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
import {
  canDelete,
  createMutationGate,
  confirmDelete,
  deadlineState,
  formatDeadline,
} from "@/lib/assignments.mjs";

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
  const problems = a.problem_resource_id ? resources.get(a.problem_resource_id) : undefined;
  const solution = a.solution_resource_id ? resources.get(a.solution_resource_id) : undefined;
  const closed = a.completion_status === "completed" || a.completion_status === "skipped";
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
    <li ref={rowRef} className="py-5">
      <div className="grid gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,1fr)_15.5rem]">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted">
            {showCourse && a.course ? (
              <Link href={`/courses/${a.course.id}`} className="link">
                {a.course.course_number}
              </Link>
            ) : null}
            <span className="font-semibold text-clay">{KIND_LABELS[a.kind] ?? a.kind}</span>
            <StatusIndicator
              tone={STATUS_TONES[a.completion_status]}
              label={STATUS_LABELS[a.completion_status]}
            />
          </p>
          <p
            className={`mt-1 font-serif text-lg leading-snug font-semibold ${closed ? "text-muted" : "text-ink"}`}
          >
            {a.title}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            {a.original_deadline
              ? `Original due date: ${a.original_deadline}`
              : "No original due date"}
          </p>
          {a.needs_review ? (
            <Notice tone="warning" className="mt-2.5 max-w-xl">
              Suggested from the course; please check that it is an assignment.{" "}
              <button
                type="button"
                className="link"
                disabled={busy || submissionBusy}
                onClick={() => update({ needs_review: false })}
              >
                Looks right
              </button>
            </Notice>
          ) : null}
          {a.instructions ? (
            <details className="mt-2.5">
              <summary className="text-xs font-medium text-ink">Assignment instructions</summary>
              <p className="reading mt-2 border-l-[3px] border-line pl-4 whitespace-pre-wrap">
                {a.instructions}
              </p>
            </details>
          ) : null}
          {problems || a.solution_resource_id ? (
            <div className="mt-3 flex flex-wrap items-start gap-x-8 gap-y-3">
              {problems ? <ResourceAccess resource={problems} label="Problems" /> : null}
              {a.solution_resource_id && resources.size ? (
                showSolution ? (
                  solution ? (
                    <ResourceAccess resource={solution} label="Solution" />
                  ) : null
                ) : (
                  <Button onClick={() => setShowSolution(true)}>Reveal solution</Button>
                )
              ) : null}
            </div>
          ) : null}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button
              disabled={busy || submissionBusy}
              onClick={() => setShowSubmit(!showSubmit)}
              aria-expanded={showSubmit}
            >
              <Icon name="upload" className="size-3.5" />
              {showSubmit ? "Hide submissions" : "Submissions and evaluation"}
            </Button>
            {canDelete(a) ? (
              <Button
                variant="danger"
                disabled={busy || submissionBusy}
                onClick={remove}
                aria-label={`Delete ${a.title}`}
              >
                Delete
              </Button>
            ) : null}
            {busy ? (
              <p role="status" className="text-xs text-muted">
                Saving…
              </p>
            ) : null}
          </div>
        </div>

        <div className="grid content-start gap-3 text-xs sm:grid-cols-2 lg:grid-cols-1">
          <label className="font-medium text-ink">
            <span className="block">Status</span>
            <select
              className="control control-sm mt-1"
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
          <div>
            <label className="font-medium text-ink">
              <span className="block">My deadline (UTC; blank clears)</span>
              <input
                type="datetime-local"
                className="control control-sm mt-1"
                value={edit.value}
                disabled={busy || submissionBusy}
                onChange={(e) => setDraft(e.target.value)}
              />
            </label>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-muted">
              <StatusIndicator tone={deadlineTone(a, now)} label={deadlineState(a, now)} />
              <span>Saved: {formatDeadline(a.personal_deadline)}</span>
            </p>
            {edit.dirty ? (
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-warn">
                Unsaved draft
                <Button
                  variant="primary"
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
              </div>
            ) : null}
          </div>
        </div>
      </div>
      {showSubmit ? (
        <SubmissionPanel
          assignmentId={a.id}
          disabled={busy}
          onBusyChange={setSubmissionBusy}
          onSubmitted={refreshSubmitted}
        />
      ) : null}
      {refreshError && (
        <Notice tone="warning" role="alert" className="mt-3">
          <p>Submitted, but assignment status could not be refreshed. {refreshError}</p>
          <Button
            className="mt-2"
            disabled={busy || submissionBusy}
            onClick={() => void run(refreshSubmitted)}
          >
            Reload status
          </Button>
        </Notice>
      )}
      {error ? (
        <Notice tone="error" role="alert" className="mt-3">
          {error}
        </Notice>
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
    <ul className="-my-5 divide-y divide-line">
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
