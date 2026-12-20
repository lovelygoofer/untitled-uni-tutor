import type { Metadata } from "next";
import { Suspense } from "react";

import { CourseWorkspaceRoute } from "@/components/courses/CourseWorkspace";

export const metadata: Metadata = { title: "Course" };

export default function CoursePage() {
  return (
    <Suspense fallback={<p className="text-sm text-stone-500">Loading course…</p>}>
      <CourseWorkspaceRoute />
    </Suspense>
  );
}
