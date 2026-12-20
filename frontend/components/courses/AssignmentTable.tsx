"use client";

import Link from "next/link";
import { useState } from "react";

import { SubmissionPanel } from "@/components/courses/SubmissionPanel";
import { Button } from "@/components/ui/Button";
import { errorMessage } from "@/lib/api/client";
import {
  deleteAssignment,
  patchAssignment,
  resourceFileUrl,
  type Assignment,
  type CompletionStatus,
  type Resource,
} from "@/lib/api/courses";

const STATUS_LABELS: Record<CompletionStatus, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
  skipped: "Skipped",
};

/** `2026-12-30T17:00` in the browser's time zone, for <input type="datetime-local">. */
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function deadlineTone(a: Assignment): string {
  if (!a.personal_deadline || a.completion_status === "completed") return "text-stone-500";
  const ms = new Date(a.personal_deadline).getTime() - Date.now();
  if (ms < 0) return "text-red-700 font-medium";
  if (ms < 3 * 24 * 3600 * 1000) return "text-amber-800 font-medium";
  return "text-stone-700";
}

function ResourceLink({ resource, label }: { resource?: Resource; label: string }) {
  if (!resource) return null;
  const href = resource.file_id ? resourceFileUrl(resource.id) : (resource.original_url ?? "#");
  return (
    <a href={href} target="_blank" rel="noreferrer noopener" className="underline">
      {label}
      {resource.file_id ? "" : " (source)"}
    </a>
  );
}

function Row({
  assignment,
  resources,
  showCourse,
  onChange,
  onDelete,
}: {
  assignment: Assignment;
  resources: Map<string, Resource>;
  showCourse: boolean;
  onChange: (a: Assignment) => void;
  onDelete: (id: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [showSolution, setShowSolution] = useState(false);
  const [showSubmit, setShowSubmit] = useState(false);
  const a = assignment;

  async function update(body: Parameters<typeof patchAssignment>[1]) {
    setError(null);
    try {
      onChange(await patchAssignment(a.id, body));
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function remove() {
    setError(null);
    try {
      await deleteAssignment(a.id);
      onDelete(a.id);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <input
          type="checkbox"
          className="mt-1"
          aria-label={`Mark ${a.title} completed`}
          checked={a.completion_status === "completed"}
          onChange={(e) =>
            update({ completion_status: e.target.checked ? "completed" : "not_started" })
          }
        />
        <div className="min-w-48 flex-1">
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
                onClick={() => update({ needs_review: false })}
              >
                Looks right
              </button>
            ) : null}
            <button
              type="button"
              className="font-medium text-stone-700 underline"
              onClick={() => setShowSubmit(!showSubmit)}
              aria-expanded={showSubmit}
            >
              {showSubmit ? "Hide submission" : "Submit work"}
            </button>
          </p>
          {showSubmit ? (
            <SubmissionPanel
              assignmentId={a.id}
              onSubmitted={() =>
                onChange({
                  ...a,
                  completion_status: "completed",
                  completed_at: new Date().toISOString(),
                })
              }
            />
          ) : null}
        </div>
        <label className="text-xs text-stone-600">
          <span className="block">My deadline</span>
          <input
            type="datetime-local"
            className={`rounded border border-stone-300 px-2 py-1 text-xs ${deadlineTone(a)}`}
            defaultValue={toLocalInput(a.personal_deadline)}
            onBlur={(e) => {
              const value = e.target.value;
              if (value === toLocalInput(a.personal_deadline)) return;
              update(
                value
                  ? { personal_deadline: new Date(value).toISOString() }
                  : { clear_deadline: true },
              );
            }}
          />
        </label>
        <label className="text-xs text-stone-600">
          <span className="block">Status</span>
          <select
            className="rounded border border-stone-300 px-2 py-1 text-xs"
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
        {a.source === "user" ? (
          <Button onClick={remove} aria-label={`Delete ${a.title}`}>
            Delete
          </Button>
        ) : null}
      </div>
      {error ? <p className="mt-1 text-xs text-red-700">{error}</p> : null}
    </li>
  );
}

export function AssignmentTable({
  assignments,
  resources = [],
  showCourse = false,
  onChange,
}: {
  assignments: Assignment[];
  resources?: Resource[];
  showCourse?: boolean;
  onChange: (next: Assignment[]) => void;
}) {
  const byId = new Map(resources.map((r) => [r.id, r]));
  return (
    <ul className="divide-y divide-stone-100">
      {assignments.map((a) => (
        <Row
          key={a.id}
          assignment={a}
          resources={byId}
          showCourse={showCourse}
          onChange={(updated) =>
            onChange(assignments.map((x) => (x.id === updated.id ? { ...x, ...updated } : x)))
          }
          onDelete={(id) => onChange(assignments.filter((x) => x.id !== id))}
        />
      ))}
    </ul>
  );
}
