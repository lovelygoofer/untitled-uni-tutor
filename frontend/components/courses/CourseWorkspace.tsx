"use client";

import Link from "next/link";
import { useState } from "react";

import { StudyOverview } from "@/components/courses/StudyOverview";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { safeSourceUrl, sections, type CourseSummary } from "@/lib/workspace.mjs";

export function CourseWorkspace({ course }: { course?: CourseSummary }) {
  const [active, setActive] = useState("overview");
  const section = sections.find((item) => item.id === active) ?? sections[0];
  const source = course?.sourceUrl ? safeSourceUrl(course.sourceUrl) : null;

  return (
    <>
      <Link href="/courses" className="mb-4 inline-block text-sm text-stone-600 underline">
        Back to My Courses
      </Link>
      <PageHeader
        title={course?.title ?? "Course workspace"}
        description={
          course
            ? [course.code, course.edition].filter(Boolean).join(" · ")
            : "Course details cannot be loaded until the course API is connected."
        }
      />
      {source ? (
        <a href={source} target="_blank" rel="noopener noreferrer" className="mb-4 block underline">
          Original course source
        </a>
      ) : null}
      <nav aria-label="Course sections" className="mb-6 flex flex-wrap gap-2">
        {sections.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={active === item.id}
            aria-controls="course-section"
            onClick={() => setActive(item.id)}
            className={
              "rounded-lg px-3 py-2 text-sm " +
              (active === item.id
                ? "bg-stone-900 text-white"
                : "border border-stone-200 bg-white text-stone-700")
            }
          >
            {item.label}
          </button>
        ))}
      </nav>
      <div id="course-section" className="space-y-4" aria-live="polite">
        <Panel title={section.label} headingId="course-section-heading">
          <EmptyState
            title="Course records not connected"
            description={section.description + " This section awaits the corresponding read API."}
          />
        </Panel>
        {active === "overview" ? <StudyOverview /> : null}
      </div>
    </>
  );
}
