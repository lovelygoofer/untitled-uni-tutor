"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Button, buttonClass } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { errorMessage } from "@/lib/api/client";
import { listCourses, type Course } from "@/lib/api/courses";
import { courseHref } from "@/lib/workspace.mjs";

const SECTIONS = [
  ["lectures", "Lectures"],
  ["readings", "Readings"],
  ["resources", "All resources"],
] as const;

/** Ways into each course's materials. There is no combined index of resources yet. */
export function ResourceIndex() {
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    listCourses(controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) setCourses(r.courses);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e));
      });
    return () => controller.abort();
  }, [version]);

  if (error) {
    return (
      <Notice tone="error" role="alert">
        <p>{error}</p>
        <Button
          className="mt-2"
          onClick={() => {
            setError(null);
            setVersion((v) => v + 1);
          }}
        >
          Retry loading courses
        </Button>
      </Notice>
    );
  }
  if (!courses) return <Loading label="Loading courses…" lines={3} />;
  if (!courses.length) {
    return (
      <EmptyState
        icon="resources"
        title="No course materials yet"
        description="Lecture notes, readings and recordings appear here once you import a course."
        action={
          <Link href="/courses/import" className={buttonClass("primary")}>
            Find a course
          </Link>
        }
      />
    );
  }
  return (
    <ul className="-mt-7 divide-y divide-line border-b border-line">
      {courses.map((c) => {
        const base = courseHref(c.id);
        return (
          <li
            key={c.id}
            className="grid items-center gap-x-8 gap-y-3 py-4 md:grid-cols-[minmax(0,1fr)_auto]"
          >
            <div className="min-w-0">
              <p className="text-xs font-semibold text-brand">{c.course_number}</p>
              <p className="font-serif text-lg leading-snug text-ink">{c.title}</p>
              {c.progress ? (
                <p className="text-xs text-muted">
                  {c.progress.resources_total} resource
                  {c.progress.resources_total === 1 ? "" : "s"} · {c.progress.resources_downloaded}{" "}
                  saved on this computer
                </p>
              ) : null}
            </div>
            {base ? (
              <p className="flex flex-wrap gap-2">
                {SECTIONS.map(([id, label]) => (
                  <Link key={id} href={`${base}?section=${id}`} className={buttonClass()}>
                    {label}
                    <span className="sr-only"> of {c.title}</span>
                  </Link>
                ))}
              </p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
