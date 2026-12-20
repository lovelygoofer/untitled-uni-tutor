import type { Metadata } from "next";

import { CourseDirectory } from "@/components/courses/CourseDirectory";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "My Courses" };

export default function CoursesPage() {
  return (
    <>
      <PageHeader title="My Courses" description="Your individually imported MIT OCW courses." />
      <CourseDirectory state={{ status: "unavailable" }} />
    </>
  );
}
