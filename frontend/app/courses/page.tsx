import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { CourseLibrary } from "@/components/courses/CourseLibrary";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "My Courses" };

export default function CoursesPage() {
  return (
    <>
      <PageHeader title="My Courses" description="Your individually imported MIT OCW courses." />
      <div className="mb-6 flex justify-end">
        <Link
          href="/courses/import"
          className="rounded-lg bg-stone-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-stone-700"
        >
          Import a course
        </Link>
      </div>
      <Suspense fallback={<p role="status">Loading courses…</p>}>
        <CourseLibrary />
      </Suspense>
    </>
  );
}
