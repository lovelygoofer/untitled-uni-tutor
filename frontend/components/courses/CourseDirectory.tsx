"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { buttonClass } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { Loading } from "@/components/ui/Loading";
import { Meter } from "@/components/ui/Meter";
import { Notice } from "@/components/ui/Notice";
import { courseHref, filterCourses, type CourseSummary } from "@/lib/workspace.mjs";

export type DirectoryState =
  | { status: "unavailable" }
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; courses: readonly CourseSummary[] };

export function CourseDirectory({ state }: { state: DirectoryState }) {
  return (
    <Suspense fallback={<Loading label="Loading courses…" lines={3} />}>
      <DirectoryContent state={state} />
    </Suspense>
  );
}

/** One catalogue entry: number, title and edition, then how far along it is. */
function CourseEntry({ course, query }: { course: CourseSummary; query: string }) {
  const p = course.progress;
  return (
    <li>
      <Link
        href={
          courseHref(course.id)
            ? `${courseHref(course.id)}?q=${encodeURIComponent(query)}`
            : "/courses"
        }
        className="group grid h-full grid-rows-[1fr_auto] rounded-lg border border-l-[3px] border-line border-l-brand bg-surface transition-colors hover:border-brand hover:bg-brand-soft/40"
      >
        <span className="block px-4 pt-3.5 pb-3">
          <span className="flex flex-wrap justify-between gap-x-3 text-xs">
            <span className="font-semibold text-brand">{course.code}</span>{" "}
            <span className="text-muted">{course.edition}</span>
          </span>
          <span className="mt-1 block font-serif text-xl leading-snug text-ink group-hover:underline">
            {course.title}
          </span>
        </span>
        {p ? (
          <span className="block border-t border-line px-4 pt-3 pb-3.5">
            <span className="grid grid-cols-2 gap-4">
              <Meter label="Pages" done={p.syllabus_completed} total={p.syllabus_total} />
              <Meter
                label="Assignments"
                done={p.assignments_completed}
                total={p.assignments_total}
              />
            </span>
            <span className="mt-2.5 block text-xs text-muted">
              {p.resources_downloaded} file{p.resources_downloaded === 1 ? "" : "s"} saved on this
              computer
            </span>
          </span>
        ) : null}
      </Link>
    </li>
  );
}

function DirectoryContent({ state }: { state: DirectoryState }) {
  const query = useSearchParams().get("q") ?? "";

  if (state.status === "unavailable") {
    return (
      <EmptyState
        icon="courses"
        title="Course library not connected yet"
        description="The course importer is being built. Imported courses will appear here once the library API is available."
      />
    );
  }
  if (state.status === "loading") return <Loading label="Loading courses…" lines={3} />;
  if (state.status === "error") {
    return (
      <Notice tone="error" role="alert">
        {state.message}
      </Notice>
    );
  }
  if (!state.courses.length) {
    return (
      <EmptyState
        icon="courses"
        title="No imported courses"
        description="Import an individual MIT OpenCourseWare course to start studying."
        action={
          <Link href="/courses/import" className={buttonClass("primary")}>
            Find a course
            <Icon name="arrow" className="size-3.5" />
          </Link>
        }
      />
    );
  }

  const courses = filterCourses(state.courses, query);
  return (
    <div className="space-y-4">
      {/* The icon sits inside the field; the label text stays readable above it. */}
      <label className="block max-w-md text-xs font-medium text-ink">
        Find a course
        <span className="relative mt-1 block">
          <Icon
            name="search"
            className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted"
          />
          <input
            value={query}
            onChange={(event) => {
              window.history.replaceState(
                null,
                "",
                `${window.location.pathname}?q=${encodeURIComponent(event.target.value)}`,
              );
            }}
            className="control pl-8.5"
            placeholder="Title, code or edition"
          />
        </span>
      </label>
      {courses.length ? (
        <ul className="grid gap-4 md:grid-cols-2">
          {courses.map((course) => (
            <CourseEntry key={course.id} course={course} query={query} />
          ))}
        </ul>
      ) : (
        <p role="status" className="border-t border-line py-6 text-muted">
          No courses match your search.
        </p>
      )}
    </div>
  );
}
