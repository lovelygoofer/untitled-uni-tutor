"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, apiGet, apiWrite } from "@/lib/api/client";
import {
  assignmentPath,
  canDelete,
  createPath,
  deadlinePatch,
  createDeadline,
  deadlineState,
  displayDeadline,
  filterAssignments,
  kinds,
  statuses,
  type Assignment,
  type Course,
  type Kind,
  type Status,
} from "@/lib/assignments.mjs";

const field = "block w-full rounded border border-stone-300 bg-white p-2";
const button = "rounded border border-stone-300 px-3 py-2 disabled:opacity-50";
const label = (value: string) => value.replaceAll("_", " ");

function initialDeadline(row: Assignment) {
  const value = displayDeadline(row.personal_deadline);
  return value.endsWith("Z") ? value.slice(0, 16) : "";
}

type Data = { assignments: Assignment[]; courses: Course[] };
type Load =
  { state: "loading" | "unavailable" | "error"; message?: string } | { state: "ready"; data: Data };

export function AssignmentBoard() {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [course, setCourse] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [now, setNow] = useState(0);
  const lock = useRef(false);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const [a, c] = await Promise.all([
        apiGet<{ assignments: Assignment[] }>("/api/assignments", { signal }),
        apiGet<{ courses: Course[] }>("/api/courses", { signal }),
      ]);
      if (!Array.isArray(a.assignments) || !Array.isArray(c.courses)) {
        throw new Error("Unexpected coursework response.");
      }
      if (!signal?.aborted) {
        setLoad({ state: "ready", data: { assignments: a.assignments, courses: c.courses } });
        setNow(Date.now());
      }
    } catch (error) {
      if (signal?.aborted) return;
      const unavailable =
        error instanceof ApiError && (error.status === 404 || error.status === null);
      setLoad({
        state: unavailable ? "unavailable" : "error",
        message: error instanceof Error ? error.message : "Unable to load coursework.",
      });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => void refresh(controller.signal), 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [refresh]);

  async function mutate(action: () => Promise<unknown>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setNotice("");
    try {
      await action();
      setNotice("Change accepted by the backend. Refreshing records.");
      await refresh();
    } catch (error) {
      setNotice(
        (error instanceof Error ? error.message : "Request failed.") +
          " Refresh before retrying; the server may have received the change.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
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
        <h2 className="text-xl font-semibold">Coursework and upcoming deadlines</h2>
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
            <select className={field} value={status} onChange={(e) => setStatus(e.target.value)}>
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
        <ul className="space-y-3">
          {rows.map((row) => (
            <li key={row.id} className="rounded border border-stone-200 p-4">
              <h3 className="font-semibold">{row.title}</h3>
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
              {row.instructions && <p className="whitespace-pre-wrap">{row.instructions}</p>}
              <form
                key={JSON.stringify([row.personal_deadline, row.completion_status])}
                className="mt-3 space-y-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  const data = new FormData(event.currentTarget);
                  void mutate(() =>
                    apiWrite(assignmentPath(row.id), "PATCH", {
                      ...(String(data.get("deadline")) === initialDeadline(row)
                        ? {}
                        : deadlinePatch(String(data.get("deadline")))),
                      completion_status: String(data.get("status")) as Status,
                    }),
                  );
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
                      defaultValue={initialDeadline(row)}
                    />
                  </label>
                  <label className="block">
                    Completion status
                    <select name="status" defaultValue={row.completion_status} className={field}>
                      {statuses.map((item) => (
                        <option key={item} value={item}>
                          {label(item)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button type="submit" className={button}>
                    Save changes
                  </button>
                  {canDelete(row) && (
                    <button
                      type="button"
                      className={button}
                      onClick={() => {
                        if (window.confirm("Delete this personal assignment?")) {
                          void mutate(() => apiWrite<void>(assignmentPath(row.id), "DELETE"));
                        }
                      }}
                    >
                      Delete personal assignment
                    </button>
                  )}
                </fieldset>
              </form>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
