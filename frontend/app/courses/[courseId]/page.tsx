import type { Metadata } from "next";
import { Suspense } from "react";

import { CourseWorkspaceRoute } from "@/components/courses/CourseWorkspace";

export const metadata: Metadata = { title: "Course" };

/**
 * The static desktop build (#54) exports one copy of this page, at `/courses/_`.
 * The local backend serves it for every course id, and the workspace reads the
 * real id from the URL (see `courseIdFromPath`).
 */
export function generateStaticParams() {
  return [{ courseId: "_" }];
}

export default function CoursePage() {
  return (
    <Suspense fallback={<p className="text-sm text-stone-500">Loading course…</p>}>
      <CourseWorkspaceRoute />
    </Suspense>
  );
}
