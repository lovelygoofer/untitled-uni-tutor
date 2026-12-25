"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { DeadlineList } from "@/components/assignments/DeadlineList";
import { useDeadlineClock } from "@/components/assignments/useDeadlineClock";
import { AssignmentTable } from "@/components/courses/AssignmentTable";
import { RunStatusPill } from "@/components/courses/ImportWizard";
import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { CourseQuestions } from "@/components/study/CourseQuestions";
import { ResourceSummaries } from "@/components/study/ResourceSummaries";
import { StudyContext, useStudyContext } from "@/components/study/StudyContext";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { Loading } from "@/components/ui/Loading";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { Panel } from "@/components/ui/Panel";
import { ResourceTypeIcon } from "@/components/ui/ResourceTypeIcon";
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
  formatDay,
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
const FIGURE = "text-right font-medium text-ink tabular-nums";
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
  if (!groups.length)
    return (
      <EmptyState
        icon="resources"
        title={empty}
        description="Check Resources for everything this course publishes, or its page on OCW."
      />
    );
  return (
    <div className="space-y-8">
      {groups.map(([category, items]) => (
        <Panel key={category} title={`${categoryLabel(category)} (${items.length})`} variant="open">
          <ul className="divide-y divide-line border-t border-line">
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
    <Panel
      title={`No longer at the source (${items.length})`}
      description="The last refresh did not find these. They are kept for reference and not counted as current material. Files you saved stay on this computer."
      variant="open"
    >
      <ul className="divide-y divide-line border-t border-line">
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
    <li className="py-3">
      <div className="grid grid-cols-[2rem_minmax(0,1fr)] items-start gap-x-3 gap-y-2 md:grid-cols-[2rem_minmax(0,1fr)_auto]">
        <ResourceTypeIcon category={resourceCategory(r)} />
        <ResourceAccess resource={r} label={r.title}>
          <span>{categoryLabel(resourceCategory(r))}</span>
          <span>
            {r.license_name ??
              (r.rights_class === "restricted" ? "All rights reserved" : "Licence unknown")}
          </span>
          {safeSourceUrl(r.external_urls.youtube) ? (
            <SourceLink href={r.external_urls.youtube} className="link">
              Watch the video
            </SourceLink>
          ) : null}
        </ResourceAccess>
        {study ? (
          <Button
            variant="quiet"
            className="col-start-2 justify-self-start max-md:-ml-2.5 md:col-start-3"
            aria-expanded={open}
            aria-controls={panelId}
            aria-label={`AI summary of ${r.title}`}
            onClick={() => setOpen(!open)}
          >
            <Icon name="ask" className="size-3.5" />
            AI summary
          </Button>
        ) : null}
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
    <li ref={rowRef} className="py-3" style={{ paddingLeft: `min(${depth * 1.25}rem, 8vw)` }}>
      <div className="grid grid-cols-[1.0625rem_minmax(0,1fr)] items-start gap-x-3 gap-y-2 md:grid-cols-[1.0625rem_minmax(0,1fr)_12.5rem]">
        <input
          type="checkbox"
          className="mt-1"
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
          className="group min-w-0 rounded-sm text-left"
        >
          <span
            className={`group-hover:underline ${done ? "text-muted line-through decoration-edge" : depth ? "text-ink" : "font-medium text-ink"}`}
          >
            {item.title}
          </span>{" "}
          {current.length ? (
            <span className="ml-1 text-xs whitespace-nowrap text-muted">
              {current.length} resource{current.length === 1 ? "" : "s"}
            </span>
          ) : null}
          {item.removed_upstream ? (
            <span className="ml-1.5 text-xs text-warn">removed from source</span>
          ) : null}
        </button>
        <form
          className="col-start-2 text-xs text-muted md:col-start-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (dateChanged) void savePlannedDate(dateDraft);
          }}
        >
          <label>
            <span className="sr-only">Planned date for {item.title}</span>
            <input
              type="date"
              className="control control-sm max-w-44"
              disabled={pending}
              value={dateDraft ?? savedDate}
              onChange={(e) => setDateDraft(e.target.value)}
            />
          </label>
          {/* The input's own order depends on the browser, so the saved date is in words. */}
          <span className="mt-1 block">
            Planned: {savedDate ? formatDay(savedDate) : "not set"}
          </span>
          {dateChanged ? (
            <span className="mt-1 flex flex-wrap items-center gap-1.5 text-warn">
              {dateDraft ? "Unsaved" : "Unsaved: blank clears"}
              <Button
                type="submit"
                variant="primary"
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
        <Notice tone="error" role="alert" className="mt-2">
          {error}
        </Notice>
      ) : null}
      {open ? (
        <div className="mt-3 min-w-0 border-l-[3px] border-line pl-4 md:ml-1.5 md:pl-5.5">
          {item.description ? <p className="reading">{item.description}</p> : null}
          {item.body_text ? (
            <p
              className="reading mt-2 max-h-96 overflow-auto whitespace-pre-line"
              tabIndex={0}
              role="group"
              aria-label={`Text of ${item.title}`}
            >
              {item.body_text}
            </p>
          ) : null}
          {resources.length ? (
            <ul className="mt-2 divide-y divide-line">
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
              className="link mt-2 inline-block text-xs"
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
      className="-mx-4 mt-4 -mb-4 flex flex-wrap items-end gap-3 border-t border-line bg-sunken px-4 py-4 sm:-mx-5 sm:px-5"
    >
      <label className="min-w-0 flex-1 basis-56 text-xs font-medium text-ink">
        <span className="block">New assignment</span>
        <input
          disabled={pending}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
          maxLength={500}
          className="control mt-1"
          placeholder="e.g. Review lecture 3"
        />
      </label>
      <label className="text-xs font-medium text-ink">
        <span className="block">Deadline (UTC)</span>
        <input
          type="datetime-local"
          disabled={pending}
          value={deadline}
          onChange={(e) => setDeadline(e.target.value)}
          className="control mt-1"
        />
      </label>
      <Button type="submit" size="md" disabled={pending || !title.trim()}>
        {pending ? "Adding…" : "Add"}
      </Button>
      {error ? (
        <Notice tone="error" role="alert" className="w-full">
          {error}
        </Notice>
      ) : null}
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
      <Notice tone="error" role="alert">
        <p>Course unavailable: {error}</p>
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <Button
            onClick={() => {
              setError(null);
              setLoadVersion((v) => v + 1);
            }}
          >
            Retry loading course
          </Button>
          <Link href={backHref} className="link">
            Return to My Courses
          </Link>
        </div>
      </Notice>
    );
  }
  if (!course) return <Loading label="Loading course…" lines={4} />;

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
      <div>
        <header className="rounded-t-lg border border-t-4 border-line border-t-brand bg-surface px-4 pt-4 pb-5 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
            <Link href={backHref} className="link inline-flex items-center gap-1.5 text-xs">
              <Icon name="back" className="size-3.5" />
              My Courses
            </Link>
            {course.last_import ? (
              <Link
                href={`/courses/import?run=${course.last_import.id}`}
                className="link flex items-center gap-2 text-xs"
              >
                Last import <RunStatusPill status={course.last_import.status} />
              </Link>
            ) : null}
          </div>
          <div className="mt-4 grid items-end gap-x-10 gap-y-5 lg:grid-cols-[minmax(0,1fr)_15rem]">
            <div className="min-w-0">
              <p className="flex flex-wrap items-baseline gap-x-3 text-xs text-muted">
                <span className="text-sm font-semibold text-brand">{course.course_number}</span>
                {[course.term, course.year].filter(Boolean).length ? (
                  <span>{[course.term, course.year].filter(Boolean).join(" ")}</span>
                ) : null}
                {course.level ? <span>{course.level}</span> : null}
              </p>
              <h1 className="mt-1 font-serif text-3xl tracking-tight text-ink md:text-title">
                {course.title}
              </h1>
              {course.instructors.length ? (
                <p className="mt-2">{course.instructors.join(", ")}</p>
              ) : null}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
              <Meter label="Pages" done={p.syllabus_completed} total={p.syllabus_total} />
              <Meter
                label="Assignments"
                done={p.assignments_completed}
                total={p.assignments_total}
              />
            </div>
          </div>
          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
            <SourceLink
              href={course.original_url}
              className="link inline-flex items-center gap-1.5 text-xs"
            >
              <Icon name="external" className="size-3.5" />
              <span>Course on OCW{online ? "" : " (needs internet)"}</span>
            </SourceLink>
            <span className="flex flex-wrap gap-2 sm:ml-auto">
              <Button onClick={refresh} disabled={busy || !online}>
                <Icon name="refresh" className="size-3.5" />
                Refresh from source
              </Button>
              <Button variant="danger" onClick={remove} disabled={busy}>
                Remove course
              </Button>
            </span>
          </div>
          {online ? null : (
            <Notice tone="warning" role="note" className="mt-3">
              {OFFLINE_IMPORT}
            </Notice>
          )}
          {error ? (
            <Notice tone="error" role="alert" className="mt-3">
              {error}
            </Notice>
          ) : null}
        </header>

        <nav
          aria-label="Course sections"
          className="grid grid-cols-2 rounded-b-lg border-x border-b border-line bg-sunken max-sm:divide-y max-sm:divide-line sm:grid-cols-4 xl:flex xl:px-3"
        >
          {sections.map((section) => {
            const active = tab === section.id;
            return (
              <button
                key={section.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  const next = new URLSearchParams(params.toString());
                  next.set("section", section.id);
                  window.history.replaceState(null, "", `?${next.toString()}`);
                }}
                className={`flex items-baseline gap-1.5 border-b-[3px] px-3 py-2.5 text-left whitespace-nowrap transition-colors ${active ? "border-b-mark! bg-surface font-semibold text-ink" : "border-b-transparent text-body hover:bg-surface hover:text-ink"}`}
              >
                {section.label}
                {counts[section.id] ? (
                  <span className="text-2xs font-medium text-muted tabular-nums">
                    {counts[section.id]}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>

        <div id="course-section" className="mt-7 space-y-8">
          {tab === "overview" ? (
            <div className="grid items-start gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_15rem]">
              <div className="min-w-0 space-y-8">
                {course.description ? (
                  <Panel title="About this course" variant="open">
                    <p className="reading">{course.description}</p>
                  </Panel>
                ) : null}
                <Panel title="Personal deadlines" icon="calendar">
                  {scheduled.length ? (
                    <DeadlineList items={scheduled} courses={null} now={now} />
                  ) : (
                    <EmptyState
                      icon="calendar"
                      title="No personal deadlines yet"
                      description="Set them in Assignments; OCW publishes none."
                    />
                  )}
                </Panel>
                <CourseSpecificationsDisclosure specs={course.specifications} />
              </div>
              <Panel title="Study progress" icon="progress" variant="open">
                <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-2">
                  <dt className="text-muted">Course pages done</dt>
                  <dd className={FIGURE}>
                    {p.syllabus_completed} of {p.syllabus_total}
                  </dd>
                  <dt className="text-muted">Assignments done</dt>
                  <dd className={FIGURE}>
                    {p.assignments_completed} of {p.assignments_total}
                  </dd>
                  <dt className="text-muted">Files saved</dt>
                  <dd className={FIGURE}>{p.resources_downloaded}</dd>
                  {p.resources_removed ? (
                    <>
                      <dt className="text-muted">No longer at the source</dt>
                      <dd className={FIGURE}>{p.resources_removed} kept in Resources</dd>
                    </>
                  ) : null}
                </dl>
              </Panel>
            </div>
          ) : null}

          {tab === "lectures" ? (
            <>
              {groups.lectures.length ? (
                <p className="text-muted">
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
            <Panel
              title="Course pages and your progress"
              description="Your progress and planned dates for each page of the course. They are kept separately from the source and survive a refresh."
            >
              {course.syllabus.length ? (
                <ol className="-my-3 divide-y divide-line">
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
                <p className="text-muted">This course has no pages to track; see Resources.</p>
              )}
            </Panel>
          ) : null}

          {tab === "assignments" ? (
            <Panel
              title="Assignments"
              description="OCW courses do not publish due dates, so none are invented. Set your own deadlines; solutions stay hidden until you reveal them."
            >
              {deadlineTarget(course.assignments, assignmentId) === "missing" ? (
                <Notice tone="warning" role="alert" className="mb-4">
                  This assignment is no longer available. Other assignments are shown below.
                </Notice>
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
                <EmptyState
                  icon="assignments"
                  title="No assignments yet."
                  description="Add your own below to give this course some deadlines."
                />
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
                <p className="border-t border-line pt-3 text-xs text-muted">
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
