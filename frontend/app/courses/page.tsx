import type { Metadata } from "next";

import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "My Courses" };

export default function CoursesPage() {
  return (
    <>
      <PageHeader
        title="My Courses"
        description="Courses you have imported from MIT OpenCourseWare."
      />
      <EmptyState
        framed
        icon="courses"
        title="No courses imported"
        description="Course import is not available yet. Once it is, each imported course will have its own workspace here."
      />
    </>
  );
}
