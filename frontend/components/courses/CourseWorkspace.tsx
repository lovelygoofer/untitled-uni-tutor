"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { useDeadlineClock } from "@/components/assignments/useDeadlineClock";
import { AssignmentTable, deadlineTone } from "@/components/courses/AssignmentTable";
import { RunStatusPill } from "@/components/courses/ImportWizard";
import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { CourseQuestions } from "@/components/study/CourseQuestions";
import { ResourceSummaries } from "@/components/study/ResourceSummaries";
import { StudyContext, useStudyContext } from "@/components/study/StudyContext";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { useKeepFocus } from "@/components/ui/useKeepFocus";
import { errorMessage } from "@/lib/api/client";
import {
  categoryLabel,
  createAssignment,
  deleteCourse,
  getCourse,
  getCourseResources,
  patchSyllabusItem,
  refreshCourse,
  type Assignment,
  type CourseWorkspace as Workspace,
  type Resource,
  type SyllabusItem,
} from "@/lib/api/courses";
import { getAiStatus, type AiStatus } from "@/lib/api/study";
import {
  createDeadline,
  createMutationGate,
  deadlineState,
  displayDeadline,
  scheduledAssignments,
} from "@/lib/assignments.mjs";
import { plannedDatePatch, updateCoursework, replaceRecord } from "@/lib/coursework.mjs";
import { deadlineTarget } from "@/lib/dashboard.mjs";
import { aiTaskNotice } from "@/lib/study.mjs";
import { OFFLINE_IMPORT } from "@/lib/connectivity.mjs";
import { useOnline } from "@/components/layout/Connectivity";
import {
  CourseSpecificationsDisclosure,
  OfficialSyllabusContent,
} from "@/components/courses/OfficialSyllabus";
import {
  courseIdFromPath,
  safeSourceUrl,
  sections,
  resourceCategory,
  splitRemoved,
  workspaceSection,
} from "@/lib/workspace.mjs";

type Tab = (typeof sections)[number]["id"];

const LECTURE_CATEGORIES = new Set([
  "lecture_notes",
  "lecture_video",
  "lecture_audio",
  "recitation_notes",
  "recitation_video",
  "worked_example",
]);
const READING_CATEGORIES = new Set(["reading"]);

function groupByCategory(resources: Resource[], keep: (category: string) => boolean) {
  const map = new Map<string, Resource[]>();
  for (const r of resources) {
    const category = resourceCategory(r);
    if (!keep(category)) continue;
    const list = map.get(category) ?? [];
    list.push(r);
    map.set(category, list);
  }
  return [...map.entries()].sort((a, b) => categoryLabel(a[0]).localeCompare(categoryLabel(b[0])));
}

function ResourceGroups({ groups, empty }: { groups: [string, Resource[]][]; empty: string }) {
  if (!groups.length) return <p className="text-sm text-stone-500">{empty}</p>;
  return (
    <div className="space-y-4">
      {groups.map(([category, items]) => (
        <Panel key={category} title={`${categoryLabel(category)} (${items.length})`}>
          <ul className="divide-y divide-stone-100">
            {items.map((r) => (
              <ResourceRow key={r.id} r={r} />
            ))}
          </ul>
        </Panel>
      ))}
    </div>
  );
}

/** Resources an earlier import had and the source no longer lists; saved copies still open. */
function RemovedResources({ items }: { items: Resource[] }) {
  if (!items.length) return null;
  return (
    <Panel title={`No longer at the source (${items.length})`}>
      <p className="mb-2 text-xs text-stone-500">
        The last refresh did not find these. They are kept for reference and not counted as current
        material. Files you saved stay on this computer.
      </p>
      <ul className="divide-y divide-stone-100">
        {items.map((r) => (
          <ResourceRow key={r.id} r={r} />
        ))}
      </ul>
    </Panel>
  );
}

/** External link, only for http(s) URLs without credentials; plain text otherwise. */
function SourceLink({
  href,
  className,
  children,
}: {
  href: string | null | undefined;
  className?: string;
  children: React.ReactNode;
}) {
  const safe = href ? safeSourceUrl(href) : null;
  if (!safe) return <span className={className}>{children}</span>;
  return (
    <a href={safe} target="_blank" rel="noreferrer noopener" className={className}>
      {children}
    </a>
  );
}

function ResourceRow({ r }: { r: Resource }) {
  const study = useStudyContext();
  const [open, setOpen] = useState(false);
  const panelId = `summaries-${r.id}`;
  return (
    <li className="py-1.5 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="min-w-0">
          <ResourceAccess resource={r} label={r.title} />
          <span className="ml-2 text-xs text-stone-500">
            {categoryLabel(resourceCategory(r))}
            {safeSourceUrl(r.external_urls.youtube) ? (
              <>
                {" · "}
                <SourceLink href={r.external_urls.youtube} className="underline">
                  video
                </SourceLink>
              </>
            ) : null}
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-2 text-xs text-stone-400">
          {r.license_name ??
            (r.rights_class === "restricted" ? "All rights reserved" : "Licence unknown")}
          {study ? (
            <Button
              aria-expanded={open}
              aria-controls={panelId}
              aria-label={`AI summary of ${r.title}`}
              onClick={() => setOpen(!open)}
            >
              AI summary
            </Button>
          ) : null}
        </span>
      </div>
      {study && open ? (
        <div id={panelId}>
          <ResourceSummaries
            courseId={study.courseId}
            resource={r}
            aiNotice={study.summaryNotice}
          />
        </div>
      ) : null}
    </li>
  );
}

function SyllabusRow({
  item,
  depth,
  resources,
  onChange,
}: {
  item: SyllabusItem;
  depth: number;
  resources: Resource[];
  onChange: (i: SyllabusItem) => void;
}) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const gate = useMemo(() => createMutationGate(), []);
  const [pending, setPending] = useState(false);
  const rowRef = useRef<HTMLLIElement>(null);
  const rememberFocus = useKeepFocus(rowRef, pending);
  const done = item.completion_status === "completed";
  const savedDate = item.personal_scheduled_date ?? "";
  const [dateDraft, setDateDraft] = useState<string | null>(null);
  const dateChanged = dateDraft !== null && dateDraft !== savedDate;
  const { current, removed } = splitRemoved(resources);

  async function update(body: Parameters<typeof patchSyllabusItem>[1]) {
    if (gate.isBusy()) return;
    rememberFocus();
    setPending(true);
    setError(null);
    try {
      await gate.run(async () => onChange(await patchSyllabusItem(item.id, body)));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPending(false);
    }
  }

  /** Saved on request only: while a year is being typed, the input already has a value. */
  async function savePlannedDate(value: string) {
    if (gate.isBusy()) return;
    setPending(true);
    setError(null);
    try {
      await gate.run(async () => {
        onChange(await patchSyllabusItem(item.id, plannedDatePatch(value)));
        setDateDraft(null);
      });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <li ref={rowRef} className="py-2" style={{ paddingLeft: `min(${depth * 1.25}rem, 8vw)` }}>
      <div className="flex flex-wrap items-center gap-3">
        <input
          type="checkbox"
          aria-label={`Mark ${item.title} done`}
          disabled={pending}
          checked={done}
          onChange={(e) =>
            update({ completion_status: e.target.checked ? "completed" : "not_started" })
          }
        />
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className={`min-w-0 flex-1 text-left text-sm ${done ? "text-stone-400 line-through" : "text-stone-900"} hover:underline`}
        >
          {item.title}
          {current.length ? (
            <span className="ml-2 text-xs text-stone-500 no-underline">
              {current.length} resource{current.length === 1 ? "" : "s"}
            </span>
          ) : null}
          {item.removed_upstream ? (
            <span className="ml-2 text-xs text-amber-700">removed from source</span>
          ) : null}
        </button>
        <form
          className="text-xs text-stone-500"
          onSubmit={(e) => {
            e.preventDefault();
            if (dateChanged) void savePlannedDate(dateDraft);
          }}
        >
          <label>
            <span className="sr-only">Planned date for {item.title}</span>
            <input
              type="date"
              className="rounded border border-stone-200 px-1.5 py-0.5 text-xs"
              disabled={pending}
              value={dateDraft ?? savedDate}
              onChange={(e) => setDateDraft(e.target.value)}
            />
          </label>
          {/* The input's own order depends on the browser, so the saved date is spelled out. */}
          <span className="block">
            Planned: {savedDate ? `${savedDate} (year-month-day)` : "not set"}
          </span>
          {dateChanged ? (
            <span className="flex flex-wrap items-center gap-1">
              {dateDraft ? "Unsaved" : "Unsaved: blank clears"}
              <Button
                type="submit"
                disabled={pending}
                aria-label={`Save planned date for ${item.title}`}
              >
                Save
              </Button>
              <Button
                disabled={pending}
                aria-label={`Revert planned date for ${item.title}`}
                onClick={() => {
                  setDateDraft(null);
                  setError(null);
                }}
              >
                Revert
              </Button>
            </span>
          ) : null}
        </form>
      </div>
      {error ? (
        <p role="alert" className="text-xs text-red-700">
          {error}
        </p>
      ) : null}
      {open ? (
        <div className="mt-2 ml-2 min-w-0 rounded-lg bg-stone-50 p-3">
          {item.description ? <p className="text-sm text-stone-700">{item.description}</p> : null}
          {item.body_text ? (
            <p className="mt-2 max-h-64 overflow-auto text-sm whitespace-pre-line text-stone-600">
              {item.body_text}
            </p>
          ) : null}
          {resources.length ? (
            <ul className="mt-2 divide-y divide-stone-200">
              {[...current, ...removed].map((r) => (
                <ResourceRow key={r.id} r={r} />
              ))}
            </ul>
          ) : null}
          {safeSourceUrl(item.source_url) ? (
            <a
              href={safeSourceUrl(item.source_url)!}
              target="_blank"
              rel="noreferrer noopener"
              className="mt-2 inline-block text-xs text-stone-500 underline"
            >
              Open on OCW
            </a>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function NewAssignmentForm({
  courseId,
  onCreated,
}: {
  courseId: string;
  onCreated: (assignment: Assignment) => void;
}) {
  const [title, setTitle] = useState("");
  const [deadline, setDeadline] = useState("");
  const [error, setError] = useState<string | null>(null);

  const gate = useMemo(() => createMutationGate(), []);
  const [pending, setPending] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (gate.isBusy()) return;
    setPending(true);
    setError(null);
    try {
      await gate.run(async () => {
        const created = await createAssignment(courseId, {
          title,
          ...createDeadline(deadline),
        });
        setTitle("");
        setDeadline("");
        onCreated(created);
      });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="mt-4 flex flex-wrap items-end gap-2 border-t border-stone-100 pt-4"
    >
      <label className="min-w-0 flex-1 basis-48 text-xs text-stone-600">
        <span className="block">New assignment</span>
        <input
          disabled={pending}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
          maxLength={500}
          className="w-full rounded border border-stone-300 px-2 py-1 text-sm"
          placeholder="e.g. Review lecture 3"
        />
      </label>
      <label className="text-xs text-stone-600">
        <span className="block">Deadline (UTC)</span>
        <input
          type="datetime-local"
          disabled={pending}
          value={deadline}
          onChange={(e) => setDeadline(e.target.value)}
          className="rounded border border-stone-300 px-2 py-1 text-xs"
        />
      </label>
      <Button type="submit" disabled={pending || !title.trim()}>
        {pending ? "Adding…" : "Add"}
      </Button>
      {error ? <p className="w-full text-xs text-red-700">{error}</p> : null}
    </form>
  );
}

export function CourseWorkspace({
  courseId,
  assignmentId = null,
}: {
  courseId: string;
  assignmentId?: string | null;
}) {
  const router = useRouter();
  const [course, setCourse] = useState<Workspace | null>(null);
  const [resources, setResources] = useState<Resource[]>([]);
  const [error, setError] = useState<string | null>(null);
  const params = useSearchParams();
  const tab = workspaceSection(params.get("section"), assignmentId);
  const backHref = `/courses?q=${encodeURIComponent(params.get("q") ?? "")}`;
  const [loadVersion, setLoadVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const online = useOnline();
  const now = useDeadlineClock();

  useEffect(() => {
    const controller = new AbortController();
    // Readiness only; if it cannot be read, the backend still refuses what it must.
    getAiStatus(controller.signal).then(setAiStatus, () => setAiStatus(null));
    return () => controller.abort();
  }, []);
  const study = useMemo(
    () => ({ courseId, summaryNotice: aiTaskNotice(aiStatus, "course_summary", online) }),
    [courseId, aiStatus, online],
  );

  function updateAssignments(update: (previous: Assignment[]) => Assignment[]) {
    setCourse(updateCoursework(courseId, "assignments", update));
  }

  useEffect(() => {
    let cancelled = false;
    Promise.all([getCourse(courseId), getCourseResources(courseId)])
      .then(([c, r]) => {
        if (cancelled) return;
        setError(null);
        setCourse(c);
        setResources(r.resources);
      })
      .catch((e) => {
        if (!cancelled) setError(errorMessage(e));
      });
    return () => {
      cancelled = true;
    };
  }, [courseId, loadVersion]);

  const byItem = useMemo(() => {
    const map = new Map<string, Resource[]>();
    for (const r of resources) {
      if (!r.syllabus_item_id) continue;
      const list = map.get(r.syllabus_item_id) ?? [];
      list.push(r);
      map.set(r.syllabus_item_id, list);
    }
    return map;
  }, [resources]);

  const depthOf = useMemo(() => {
    const parents = new Map((course?.syllabus ?? []).map((i) => [i.id, i.parent_id]));
    return (id: string) => {
      let depth = 0;
      let current = parents.get(id);
      while (current && depth < 6) {
        depth += 1;
        current = parents.get(current);
      }
      return depth;
    };
  }, [course?.syllabus]);

  const groups = useMemo(() => {
    const { current, removed } = splitRemoved(resources);
    const lecture = (c: string) => LECTURE_CATEGORIES.has(c);
    const reading = (c: string) => READING_CATEGORIES.has(c);
    return {
      lectures: groupByCategory(current, lecture),
      readings: groupByCategory(current, reading),
      resources: groupByCategory(current, () => true),
      removed: {
        lectures: removed.filter((r) => lecture(resourceCategory(r))),
        readings: removed.filter((r) => reading(resourceCategory(r))),
        resources: removed,
      },
    };
  }, [resources]);

  async function refresh() {
    if (!online) return;
    setBusy(true);
    setError(null);
    try {
      const run = await refreshCourse(courseId);
      router.push(`/courses/import?run=${run.id}`);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  async function remove() {
    if (
      !window.confirm(
        "Remove this course, your progress and submissions for it, and its downloaded files from this computer?",
      )
    )
      return;
    setBusy(true);
    try {
      await deleteCourse(courseId);
      router.push(backHref);
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  if (error && !course) {
    return (
      <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
        Course unavailable: {error}{" "}
        <Button
          onClick={() => {
            setError(null);
            setLoadVersion((v) => v + 1);
          }}
        >
          Retry loading course
        </Button>
        <Link href={backHref} className="underline">
          Return to My Courses
        </Link>
      </div>
    );
  }
  if (!course)
    return (
      <p role="status" className="text-sm text-stone-500">
        Loading course…
      </p>
    );

  const p = course.progress;
  const counts: Partial<Record<Tab, string>> = {
    syllabus: `${p.syllabus_completed}/${p.syllabus_total}`,
    lectures: String(groups.lectures.reduce((n, [, items]) => n + items.length, 0)),
    readings: String(groups.readings.reduce((n, [, items]) => n + items.length, 0)),
    assignments: `${p.assignments_completed}/${p.assignments_total}`,
    resources: `${p.resources_downloaded} saved`,
  };
  const scheduled = scheduledAssignments(course.assignments, now).slice(0, 5);

  return (
    <StudyContext.Provider value={study}>
      <div className="space-y-6">
        <header>
          <Link href="/courses" className="text-xs text-stone-500 underline">
            ← My Courses
          </Link>
          <p className="mt-3 text-xs font-medium tracking-wide text-stone-500 uppercase">
            {course.course_number} · {[course.term, course.year].filter(Boolean).join(" ")}
            {course.level ? ` · ${course.level}` : ""}
          </p>
          <h1 className="mt-1 font-serif text-3xl tracking-tight text-stone-900 md:text-4xl">
            {course.title}
          </h1>
          <p className="mt-2 text-sm text-stone-600">{course.instructors.join(", ")}</p>
          {course.description ? (
            <p className="mt-3 max-w-3xl text-sm leading-relaxed text-stone-600">
              {course.description}
            </p>
          ) : null}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <SourceLink href={course.original_url} className="text-xs text-stone-600 underline">
              Course on OCW{online ? "" : " (needs internet)"}
            </SourceLink>
            <Button onClick={refresh} disabled={busy || !online}>
              Refresh from source
            </Button>
            <Button onClick={remove} disabled={busy}>
              Remove course
            </Button>
            {course.last_import ? (
              <Link
                href={`/courses/import?run=${course.last_import.id}`}
                className="flex items-center gap-2 text-xs text-stone-600"
              >
                Last import <RunStatusPill status={course.last_import.status} />
              </Link>
            ) : null}
          </div>
          {online ? null : (
            <p role="note" className="mt-2 text-xs text-amber-900">
              {OFFLINE_IMPORT}
            </p>
          )}
          {error ? <p className="mt-2 text-sm text-red-700">{error}</p> : null}
        </header>

        <nav
          aria-label="Course sections"
          className="flex flex-wrap gap-1 border-b border-stone-200"
        >
          {sections.map((section) => (
            <button
              key={section.id}
              type="button"
              aria-current={tab === section.id ? "page" : undefined}
              onClick={() => {
                const next = new URLSearchParams(params.toString());
                next.set("section", section.id);
                window.history.replaceState(null, "", `?${next.toString()}`);
              }}
              className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === section.id ? "border-stone-900 font-medium text-stone-900" : "border-transparent text-stone-500 hover:text-stone-800"}`}
            >
              {section.label}
              {counts[section.id] ? (
                <span className="ml-1 text-xs text-stone-400">{counts[section.id]}</span>
              ) : null}
            </button>
          ))}
        </nav>

        <div id="course-section" className="space-y-4">
          {tab === "overview" ? (
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Study progress" icon="progress">
                <dl className="grid grid-cols-2 gap-3 text-sm">
                  <dt className="text-stone-500">Course pages done</dt>
                  <dd>
                    {p.syllabus_completed} of {p.syllabus_total}
                  </dd>
                  <dt className="text-stone-500">Assignments done</dt>
                  <dd>
                    {p.assignments_completed} of {p.assignments_total}
                  </dd>
                  <dt className="text-stone-500">Files saved</dt>
                  <dd>{p.resources_downloaded}</dd>
                  {p.resources_removed ? (
                    <>
                      <dt className="text-stone-500">No longer at the source</dt>
                      <dd>{p.resources_removed} kept in Resources</dd>
                    </>
                  ) : null}
                </dl>
              </Panel>
              <Panel title="Personal deadlines" icon="calendar">
                {scheduled.length ? (
                  <ul className="divide-y divide-stone-100 text-sm">
                    {scheduled.map((a) => (
                      <li key={a.id} className="flex justify-between gap-3 py-1.5">
                        <span>{a.title}</span>
                        <span className={`text-xs ${deadlineTone(a, now)}`}>
                          {deadlineState(a, now)} · {displayDeadline(a.personal_deadline)}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-stone-500">
                    No personal deadlines yet. Set them in Assignments; OCW publishes none.
                  </p>
                )}
              </Panel>
              <CourseSpecificationsDisclosure specs={course.specifications} />
            </div>
          ) : null}

          {tab === "lectures" ? (
            <>
              {" "}
              {groups.lectures.length ? (
                <p className="text-sm text-stone-600">
                  Lecture materials: {counts.lectures} in total (
                  {groups.lectures
                    .map(([category, items]) => `${categoryLabel(category)} ${items.length}`)
                    .join(", ")}
                  ). Captions and transcripts are listed in Resources.
                </p>
              ) : null}
              <ResourceGroups
                groups={groups.lectures}
                empty="No lecture materials in this course."
              />
              <RemovedResources items={groups.removed.lectures} />
            </>
          ) : null}

          {tab === "readings" ? (
            <>
              {" "}
              <ResourceGroups groups={groups.readings} empty="No readings in this course." />
              <RemovedResources items={groups.removed.readings} />
            </>
          ) : null}

          {tab === "syllabus" ? (
            <Panel title="Syllabus">
              <OfficialSyllabusContent
                official={course.official_syllabus}
                courseUrl={course.original_url}
              />
            </Panel>
          ) : null}

          {tab === "syllabus" ? (
            <Panel title="Course pages and your progress">
              <p className="mb-2 text-xs text-stone-500">
                Your progress and planned dates for each page of the course. They are kept
                separately from the source and survive a refresh.
              </p>
              {course.syllabus.length ? (
                <ol className="divide-y divide-stone-100">
                  {course.syllabus.map((item) => (
                    <SyllabusRow
                      key={item.id}
                      item={item}
                      depth={depthOf(item.id)}
                      resources={byItem.get(item.id) ?? []}
                      onChange={(updated) => {
                        setCourse(updateCoursework(courseId, "syllabus", replaceRecord(updated)));
                      }}
                    />
                  ))}
                </ol>
              ) : (
                <p className="text-sm text-stone-500">
                  This course has no pages to track; see Resources.
                </p>
              )}
            </Panel>
          ) : null}

          {tab === "assignments" ? (
            <Panel title="Assignments">
              <p className="mb-2 text-xs text-stone-500">
                OCW courses do not publish due dates, so none are invented. Set your own deadlines;
                solutions stay hidden until you reveal them.
              </p>
              {deadlineTarget(course.assignments, assignmentId) === "missing" ? (
                <p role="alert">
                  This assignment is no longer available. Other assignments are shown below.
                </p>
              ) : null}
              {course.assignments.length ? (
                <AssignmentTable
                  now={now}
                  assignments={
                    assignmentId
                      ? [...course.assignments].sort(
                          (a, b) => Number(b.id === assignmentId) - Number(a.id === assignmentId),
                        )
                      : course.assignments
                  }
                  resources={resources}
                  onChange={updateAssignments}
                />
              ) : (
                <p className="text-sm text-stone-500">No assignments yet.</p>
              )}
              <NewAssignmentForm
                courseId={course.id}
                onCreated={(created) => updateAssignments((previous) => [...previous, created])}
              />
            </Panel>
          ) : null}

          <div hidden={tab !== "questions"}>
            <CourseQuestions
              courseId={course.id}
              resources={resources}
              aiNotice={aiTaskNotice(aiStatus, "course_qa", online)}
            />
          </div>

          {tab === "resources" ? (
            <>
              <ResourceGroups groups={groups.resources} empty="No resources." />
              <RemovedResources items={groups.removed.resources} />
              {course.attribution_text ? (
                <p className="text-xs leading-relaxed text-stone-500">
                  Attribution: {course.attribution_text}
                </p>
              ) : null}
            </>
          ) : null}
        </div>
      </div>
    </StudyContext.Provider>
  );
}

/** Reads the course id from the address (``/courses/<id>``). */
export function CourseWorkspaceRoute() {
  const params = useParams<{ courseId: string }>();
  // The desktop build serves one exported page for every course, so the URL is
  // the source of truth for the id (#54); the route parameter is the fallback.
  const courseId = courseIdFromPath(usePathname()) ?? params.courseId;
  const assignmentId = useSearchParams().get("assignment");
  return (
    <CourseWorkspace
      key={courseId + ":" + (assignmentId ?? "")}
      courseId={courseId}
      assignmentId={assignmentId}
    />
  );
}
