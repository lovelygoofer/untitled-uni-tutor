"use client";

import Link from "next/link";
import { assignmentWorkspaceHref } from "@/lib/workspace.mjs";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useDeadlineClock } from "@/components/assignments/useDeadlineClock";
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
  displayDeadline,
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

const field = "block min-w-0 max-w-full w-full rounded border border-stone-300 bg-white p-2";
const button = "rounded border border-stone-300 px-3 py-2 disabled:opacity-50";
const label = (value: string) => value.replaceAll("_", " ");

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
      className="mt-3 space-y-2"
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
      <fieldset disabled={busy} className="space-y-2">
        <legend>Edit personal schedule</legend>
        <label className="block">
          Personal deadline (UTC; blank clears)
          <input
            name="deadline"
            type="datetime-local"
            className={field}
            value={draft.deadline}
            onChange={(event) => setDraft({ ...draft, deadline: event.target.value })}
          />
        </label>
        <label className="block">
          Completion status
          <select
            name="status"
            aria-label="Completion status"
            value={draft.status}
            className={field}
            onChange={(event) => setDraft({ ...draft, status: event.target.value as Status })}
          >
            {statuses.map((item) => (
              <option key={item} value={item}>
                {label(item)}
              </option>
            ))}
          </select>
        </label>
        {changed ? (
          <p className="text-sm text-amber-800">Unsaved changes — not yet stored.</p>
        ) : null}
        <button type="submit" className={button} disabled={!changed || busy}>
          Save changes
        </button>
        {changed ? (
          <button type="button" className={button} onClick={() => setDraft(undefined)}>
            Revert
          </button>
        ) : null}
        {canDelete(row) ? (
          <button
            type="button"
            className={button}
            disabled={busy}
            onClick={() => {
              if (busy) return;
              if (confirmDelete(row, (message) => window.confirm(message))) {
                void mutate(() => apiWrite<void>(assignmentPath(row.id), "DELETE"));
              }
            }}
          >
            Delete personal assignment
          </button>
        ) : null}
      </fieldset>
    </form>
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

  if (load.state !== "ready") {
    return (
      <section className="space-y-3">
        <p role="status">
          {load.state === "loading"
            ? "Loading coursework…"
            : load.state === "unavailable"
              ? "Coursework API unavailable. Start the backend with PR #41 integrated."
              : "Unable to load coursework."}
        </p>
        {load.message && <p role="alert">{load.message}</p>}
        {load.state !== "loading" && (
          <button className={button} onClick={() => void refresh()}>
            Retry
          </button>
        )}
      </section>
    );
  }

  const { assignments, courses } = load.data;
  const rows = filterAssignments(assignments, course, status);
  return (
    <div className="space-y-6">
      <p className="text-sm text-stone-600">
        Personal deadlines are entered and displayed in UTC (24-hour time). Official deadlines are
        shown exactly as supplied by the course source.
      </p>
      <p role="status">{notice}</p>
      <fieldset disabled={busy} className="space-y-4">
        <legend className="font-semibold">Create personal assignment</legend>
        {courses.length ? (
          <form
            className="space-y-3"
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
            <label className="block">
              Course
              <select name="course" required className={field}>
                {courses.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.course_number} {item.title}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              Title
              <input name="title" required maxLength={500} className={field} />
            </label>
            <label className="block">
              Type
              <select name="kind" className={field}>
                {kinds.map((kind) => (
                  <option key={kind} value={kind}>
                    {label(kind)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              Instructions
              <textarea name="instructions" maxLength={20000} className={field} />
            </label>
            <label className="block">
              Personal deadline (UTC)
              <input name="deadline" type="datetime-local" className={field} />
            </label>
            <button className={button} type="submit">
              Create assignment
            </button>
          </form>
        ) : (
          <p>Import a course before creating an assignment.</p>
        )}
      </fieldset>
      <section className="space-y-3">
        <h2 className="text-xl font-semibold">Coursework and personal deadlines</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <label>
            Filter by course
            <select className={field} value={course} onChange={(e) => setCourse(e.target.value)}>
              <option value="">All courses</option>
              {courses.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Completion status
            <select
              aria-label="Filter by completion status"
              className={field}
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">All statuses</option>
              {statuses.map((item) => (
                <option key={item} value={item}>
                  {label(item)}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button className={button} disabled={busy} onClick={() => void refresh()}>
          Refresh
        </button>
        {!rows.length && (
          <p role="status">
            {assignments.length ? "No matching assignments." : "No assignments yet."}
          </p>
        )}
        {groupByDeadline(rows, now).map(([state, items]) => (
          <section key={state} aria-label={`${state} assignments`} className="space-y-3">
            <h3 className="font-semibold">
              {state} ({items.length})
            </h3>
            <ul className="space-y-3">
              {items.map((row) => (
                <li key={row.id} className="rounded border border-stone-200 p-4">
                  <h4 className="font-semibold">{row.title}</h4>
                  <p>
                    {row.course?.title ??
                      courses.find((item) => item.id === row.course_id)?.title ??
                      "Course unavailable"}{" "}
                    · {label(row.kind)}
                  </p>
                  <p>Official deadline: {row.original_deadline ?? "Not supplied"}</p>
                  <p>
                    Personal deadline: {displayDeadline(row.personal_deadline)} ·{" "}
                    {deadlineState(row, now)}
                  </p>
                  <p>
                    Status: {label(row.completion_status)} ·{" "}
                    {row.needs_review ? "Needs review" : "No review flag"}
                  </p>
                  {row.instructions && (
                    <details>
                      <summary className="cursor-pointer">Assignment instructions</summary>
                      <p className="mt-2 leading-relaxed whitespace-pre-wrap">{row.instructions}</p>
                    </details>
                  )}
                  {assignmentWorkspaceHref(row.course_id, row.id) &&
                  courses.some((c) => c.id === row.course_id) ? (
                    <Link
                      className="underline"
                      href={assignmentWorkspaceHref(row.course_id, row.id)!}
                    >
                      Open assignment and submissions
                    </Link>
                  ) : (
                    <p>Course unavailable</p>
                  )}
                  <AssignmentEditor
                    row={row}
                    draft={drafts[row.id]}
                    onDraft={(draft) => setDrafts((all) => ({ ...all, [row.id]: draft }))}
                    busy={busy}
                    mutate={mutate}
                  />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </section>
    </div>
  );
}
