import type { Metadata } from "next";

import { CourseList } from "@/components/courses/CourseList";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "My Courses" };

export default function CoursesPage() {
  return (
    <>
      <PageHeader
        title="My Courses"
        description="Courses you have imported from MIT OpenCourseWare."
      />
      <CourseList />
    </>
  );
}
