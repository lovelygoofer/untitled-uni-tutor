"use client";

import Link from "next/link";
import { assignmentWorkspaceHref } from "@/lib/workspace.mjs";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { deadlineTone } from "@/components/assignments/DeadlineList";
import { KIND_LABELS, STATUS_LABELS, STATUS_TONES } from "@/components/assignments/status";
import { useDeadlineClock } from "@/components/assignments/useDeadlineClock";
import { Button, buttonClass } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator } from "@/components/ui/StatusIndicator";
import { ApiError, apiGet, apiWrite } from "@/lib/api/client";
import {
  assignmentPath,
  canDelete,
  confirmDelete,
  createPath,
  deadlinePatch,
  createDeadline,
  createMutationGate,
  createRequestVersion,
  deadlineState,
  formatDeadline,
  filterAssignments,
  groupByDeadline,
  kinds,
  persistedEditValues,
  statuses,
  type Assignment,
  type Course,
  type Kind,
  type Status,
} from "@/lib/assignments.mjs";

type Data = { assignments: Assignment[]; courses: Course[] };
type Load =
  { state: "loading" | "unavailable" | "error"; message?: string } | { state: "ready"; data: Data };

type Draft = ReturnType<typeof persistedEditValues>;

function AssignmentEditor({
  row,
  draft: edited,
  onDraft: setDraft,
  busy,
  mutate,
}: {
  row: Assignment;
  /** Held by the board: a card moves to another group, and remounts, when a deadline passes. */
  draft: Draft | undefined;
  onDraft: (draft: Draft | undefined) => void;
  busy: boolean;
  mutate: (action: () => Promise<unknown>) => Promise<boolean | null>;
}) {
  const persisted = persistedEditValues(row);
  const draft = edited ?? persisted;
  const changed = draft.deadline !== persisted.deadline || draft.status !== persisted.status;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (busy || !changed) return;
        void mutate(() =>
          apiWrite(assignmentPath(row.id), "PATCH", {
            ...(draft.deadline === persisted.deadline ? {} : deadlinePatch(draft.deadline)),
            completion_status: draft.status,
          }),
        ).then((saved) => {
          if (saved) setDraft(undefined);
        });
      }}
    >
      <fieldset disabled={busy} className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-1">
        <legend className="sr-only">Edit personal schedule</legend>
        <label className="block font-medium text-ink">
          Completion status
          <select
            name="status"
            aria-label="Completion status"
            value={draft.status}
            className="control control-sm mt-1"
            onChange={(event) => setDraft({ ...draft, status: event.target.value as Status })}
          >
            {statuses.map((item) => (
              <option key={item} value={item}>
                {STATUS_LABELS[item]}
              </option>
            ))}
          </select>
        </label>
        <label className="block font-medium text-ink">
          Personal deadline (UTC; blank clears)
          <input
            name="deadline"
            type="datetime-local"
            className="control control-sm mt-1"
            value={draft.deadline}
            onChange={(event) => setDraft({ ...draft, deadline: event.target.value })}
          />
        </label>
        <div className="space-y-2 sm:col-span-2 lg:col-span-1">
          {changed ? <p className="text-warn">Unsaved changes — not yet stored.</p> : null}
          <div className="flex flex-wrap gap-1.5">
            <Button type="submit" variant="primary" disabled={!changed || busy}>
              Save changes
            </Button>
            {changed ? <Button onClick={() => setDraft(undefined)}>Revert</Button> : null}
          </div>
        </div>
      </fieldset>
    </form>
  );
}

function BoardRow({
  row,
  course,
  linked,
  now,
  ...editor
}: {
  row: Assignment;
  course: Course | undefined;
  /** False once the course has been removed: there is no workspace to open. */
  linked: boolean;
  now: number;
} & Omit<Parameters<typeof AssignmentEditor>[0], "row">) {
  const href = linked ? assignmentWorkspaceHref(row.course_id, row.id) : null;
  const tone = deadlineTone(row, now);
  return (
    <li className="grid gap-x-8 gap-y-4 py-5 lg:grid-cols-[minmax(0,1fr)_15.5rem]">
      <div className="min-w-0">
        <p className="text-xs text-muted">
          <span className="font-semibold text-clay">{KIND_LABELS[row.kind] ?? row.kind}</span> ·{" "}
          {course?.title ?? "Course unavailable"}
        </p>
        <h4 className="mt-0.5 font-serif text-lg leading-snug font-semibold text-ink">
          {row.title}
        </h4>
        <p className="mt-1.5 flex flex-wrap gap-1.5">
          <StatusIndicator
            tone={STATUS_TONES[row.completion_status]}
            label={STATUS_LABELS[row.completion_status]}
          />
          {row.needs_review ? <StatusIndicator tone="warning" label="Needs review" /> : null}
        </p>
        <p
          className={`mt-2.5 text-xs ${tone === "error" ? "font-semibold text-danger" : tone === "warning" ? "font-semibold text-warn" : "text-body"}`}
        >
          Personal deadline: {formatDeadline(row.personal_deadline)} · {deadlineState(row, now)}
        </p>
        <p className="text-xs text-muted">
          Official deadline: {row.original_deadline ?? "Not supplied"}
        </p>
        {row.instructions && (
          <details className="mt-2.5">
            <summary className="text-xs font-medium text-ink">Assignment instructions</summary>
            <p className="reading mt-2 border-l-[3px] border-line pl-4 whitespace-pre-wrap">
              {row.instructions}
            </p>
          </details>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {href ? (
            <Link className={buttonClass()} href={href}>
              Open assignment and submissions
              <Icon name="arrow" className="size-3.5" />
            </Link>
          ) : (
            <p className="text-xs text-warn">Course unavailable</p>
          )}
          {canDelete(row) ? (
            <Button
              variant="danger"
              disabled={editor.busy}
              onClick={() => {
                if (editor.busy) return;
                if (confirmDelete(row, (message) => window.confirm(message))) {
                  void editor.mutate(() => apiWrite<void>(assignmentPath(row.id), "DELETE"));
                }
              }}
            >
              Delete personal assignment
            </Button>
          ) : null}
        </div>
      </div>
      <AssignmentEditor row={row} {...editor} />
    </li>
  );
}

export function AssignmentBoard() {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [course, setCourse] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [drafts, setDrafts] = useState<Record<string, Draft | undefined>>({});
  const now = useDeadlineClock();
  const gate = useMemo(() => createMutationGate(), []);
  const requestVersion = useMemo(() => createRequestVersion(), []);
  const pendingRead = useRef<AbortController | null>(null);

  const refresh = useCallback(
    async (afterWrite = false): Promise<boolean> => {
      if (gate.isBusy() && !afterWrite) return false;

      pendingRead.current?.abort();
      const controller = new AbortController();
      pendingRead.current = controller;
      const token = requestVersion.next();

      try {
        const [a, c] = await Promise.all([
          apiGet<{ assignments: Assignment[] }>("/api/assignments", {
            signal: controller.signal,
          }),
          apiGet<{ courses: Course[] }>("/api/courses", { signal: controller.signal }),
        ]);
        if (!Array.isArray(a.assignments) || !Array.isArray(c.courses)) {
          throw new Error("Unexpected coursework response.");
        }
        if (controller.signal.aborted || !requestVersion.isCurrent(token)) return false;
        setLoad({ state: "ready", data: { assignments: a.assignments, courses: c.courses } });
        return true;
      } catch (error) {
        if (controller.signal.aborted || !requestVersion.isCurrent(token)) return false;
        const unavailable =
          error instanceof ApiError && (error.status === 404 || error.status === null);
        const message = error instanceof Error ? error.message : "Unable to load coursework.";
        // A failed reload must not erase the last verified server response.
        setLoad((previous) =>
          previous.state === "ready"
            ? previous
            : { state: unavailable ? "unavailable" : "error", message },
        );
        setNotice("Could not refresh coursework: " + message);
        return false;
      } finally {
        if (pendingRead.current === controller) pendingRead.current = null;
      }
    },
    [gate, requestVersion],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => {
      window.clearTimeout(timer);
      requestVersion.invalidate();
      pendingRead.current?.abort();
    };
  }, [refresh, requestVersion]);

  async function mutate(action: () => Promise<unknown>): Promise<boolean | null> {
    const result = await gate.run(async () => {
      requestVersion.invalidate();
      pendingRead.current?.abort();
      setBusy(true);
      setNotice("");
      try {
        await action();
        const reloaded = await refresh(true);
        setNotice(
          reloaded
            ? "Saved and refreshed from the backend."
            : "The backend accepted the change, but refreshing failed. Use Refresh to verify it.",
        );
        return true;
      } catch (error) {
        setNotice(
          "Change not confirmed: " +
            (error instanceof Error ? error.message : "Request failed.") +
            " Your entries are kept: save again, or revert them.",
        );
        return false;
      } finally {
        setBusy(false);
      }
    });
    return result.started ? result.value : null;
  }

  if (load.state === "loading") return <Loading label="Loading coursework…" lines={4} />;
  if (load.state !== "ready") {
    return (
      <Notice tone="error" role="alert">
        <p className="font-semibold">
          {load.state === "unavailable"
            ? "The coursework API is unavailable. Check that the backend is running."
            : "Unable to load coursework."}
        </p>
        {load.message ? <p>{load.message}</p> : null}
        <Button className="mt-2" onClick={() => void refresh()}>
          Retry
        </Button>
      </Notice>
    );
  }

  const { assignments, courses } = load.data;
  const rows = filterAssignments(assignments, course, status);
  const failed = /^(Change not confirmed|Could not refresh|The backend accepted)/.test(notice);
  return (
    <div className="grid items-start gap-x-10 gap-y-9 xl:grid-cols-[minmax(0,1fr)_18rem]">
      <section className="min-w-0" aria-labelledby="coursework-heading">
        <h2 id="coursework-heading" className="sr-only">
          Coursework and personal deadlines
        </h2>
        <div className="flex flex-wrap items-end gap-3 text-xs font-medium text-ink">
          <label className="min-w-0 flex-1 basis-44">
            Filter by course
            <select
              className="control mt-1"
              value={course}
              onChange={(e) => setCourse(e.target.value)}
            >
              <option value="">All courses</option>
              {courses.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.title}
                </option>
              ))}
            </select>
          </label>
          <label className="min-w-0 flex-1 basis-36">
            Completion status
            <select
              aria-label="Filter by completion status"
              className="control mt-1"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">All statuses</option>
              {statuses.map((item) => (
                <option key={item} value={item}>
                  {STATUS_LABELS[item]}
                </option>
              ))}
            </select>
          </label>
          <Button size="md" disabled={busy} onClick={() => void refresh()}>
            <Icon name="refresh" className={busy ? "size-4 animate-spin" : "size-4"} />
            Refresh
          </Button>
        </div>
        <p className="mt-3 text-xs text-muted">
          Personal deadlines are entered and displayed in UTC (24-hour time). Official deadlines are
          shown exactly as supplied by the course source.
        </p>
        <div role="status" className="mt-3">
          {notice ? <Notice tone={failed ? "warning" : "ok"}>{notice}</Notice> : null}
        </div>
        {!rows.length && (
          <div role="status" className="mt-4">
            <EmptyState
              icon="assignments"
              title={assignments.length ? "No matching assignments." : "No assignments yet."}
              description={
                assignments.length
                  ? "Change the course or status filter to see more."
                  : "Coursework found in an imported course is listed here, together with your own."
              }
            />
          </div>
        )}
        <div className="mt-6 space-y-9">
          {groupByDeadline(rows, now).map(([state, items]) => (
            <section key={state} aria-label={`${state} assignments`}>
              <h3
                className={`flex items-baseline gap-2 border-b-2 pb-1.5 font-serif text-xl font-semibold ${state === "Overdue" ? "border-danger text-danger" : "border-ink text-ink"}`}
              >
                {state}{" "}
                <span className="font-sans text-xs font-medium text-muted">({items.length})</span>
              </h3>
              <ul className="divide-y divide-line">
                {items.map((row) => (
                  <BoardRow
                    key={row.id}
                    row={row}
                    course={
                      courses.find((item) => item.id === row.course_id) ?? row.course ?? undefined
                    }
                    linked={courses.some((c) => c.id === row.course_id)}
                    now={now}
                    draft={drafts[row.id]}
                    onDraft={(draft) => setDrafts((all) => ({ ...all, [row.id]: draft }))}
                    busy={busy}
                    mutate={mutate}
                  />
                ))}
              </ul>
            </section>
          ))}
        </div>
      </section>

      <Panel title="New assignment" icon="plus">
        {courses.length ? (
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              const data = new FormData(form);
              void mutate(async () => {
                const title = String(data.get("title")).trim();
                if (!title) throw new Error("Title is required.");
                const deadline = String(data.get("deadline"));
                await apiWrite(createPath(String(data.get("course"))), "POST", {
                  title,
                  kind: String(data.get("kind")) as Kind,
                  instructions: String(data.get("instructions")),
                  ...createDeadline(deadline),
                });
                form.reset();
              });
            }}
          >
            <fieldset
              disabled={busy}
              className="grid gap-3.5 text-xs font-medium text-ink md:max-xl:grid-cols-2"
            >
              <legend className="sr-only">Create personal assignment</legend>
              <label className="block">
                Course
                <select name="course" required className="control mt-1">
                  {courses.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.course_number} {item.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                Title
                <input name="title" required maxLength={500} className="control mt-1" />
              </label>
              <label className="block">
                Type
                <select name="kind" className="control mt-1">
                  {kinds.map((kind) => (
                    <option key={kind} value={kind}>
                      {KIND_LABELS[kind]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                Personal deadline (UTC)
                <input name="deadline" type="datetime-local" className="control mt-1" />
              </label>
              <label className="block md:max-xl:col-span-2">
                Instructions
                <textarea
                  name="instructions"
                  maxLength={20000}
                  rows={4}
                  className="control mt-1 resize-y"
                />
              </label>
              <Button type="submit" variant="primary" size="md" className="justify-self-start">
                Create assignment
              </Button>
            </fieldset>
          </form>
        ) : (
          <p className="text-xs text-muted">Import a course before creating an assignment.</p>
        )}
      </Panel>
    </div>
  );
}
