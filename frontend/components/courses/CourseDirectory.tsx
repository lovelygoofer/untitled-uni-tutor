"use client";

import Link from "next/link";
import { useState } from "react";

import { EmptyState } from "@/components/ui/EmptyState";
import { courseHref, filterCourses, type CourseSummary } from "@/lib/workspace.mjs";

export type DirectoryState =
  | { status: "unavailable" }
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; courses: readonly CourseSummary[] };

export function CourseDirectory({ state }: { state: DirectoryState }) {
  const [query, setQuery] = useState(() => typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("q") ?? "");

  if (state.status === "unavailable") {
    return (
      <EmptyState
        icon="courses"
        title="Course library not connected yet"
        description="The course importer is being built. Imported courses will appear here once the library API is available."
      />
    );
  }
  if (state.status === "loading") {
    return <p role="status">Loading courses…</p>;
  }
  if (state.status === "error") {
    return <p role="alert">{state.message}</p>;
  }
  if (!state.courses.length) {
    return (
      <EmptyState
        icon="courses"
        title="No imported courses"
        description="Import an individual MIT OpenCourseWare course to start studying."
      />
    );
  }

  const courses = filterCourses(state.courses, query);
  return (
    <div className="space-y-4">
      <label className="block text-sm font-medium">
        Find a course
        <input
          value={query}
          onChange={(event) => { setQuery(event.target.value); window.history.replaceState(null, "", `/courses?q=${encodeURIComponent(event.target.value)}`); }}
          className="mt-2 block w-full rounded-lg border border-stone-300 bg-white p-2"
          placeholder="Title, code or edition"
        />
      </label>
      {courses.length ? (
        <ul className="grid gap-3 sm:grid-cols-2">
          {courses.map((course) => (
            <li key={course.id}>
              <Link
                href={courseHref(course.id) ? `${courseHref(course.id)}?q=${encodeURIComponent(query)}` : "/courses"}
                className="block rounded-lg border border-stone-200 bg-white p-4 hover:border-stone-500"
              >
                <p className="text-xs text-stone-500">{course.code}</p>
                <p className="font-medium">{course.title}</p>
                <p className="text-sm text-stone-600">{course.edition}</p>
                {course.detail ? (
                  <p className="mt-2 text-xs text-stone-500">{course.detail}</p>
                ) : null}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p role="status" className="text-sm text-stone-600">
          No courses match your search.
        </p>
      )}
    </div>
  );
}
