import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { CourseLibrary } from "@/components/courses/CourseLibrary";
import { buttonClass } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Loading } from "@/components/ui/Loading";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "My Courses" };

export default function CoursesPage() {
  return (
    <>
      <PageHeader
        title="My Courses"
        description="Your individually imported MIT OCW courses."
        action={
          <Link href="/courses/import" className={buttonClass("primary", "md")}>
            <Icon name="plus" />
            Import a course
          </Link>
        }
      />
      <Suspense fallback={<Loading label="Loading courses…" lines={3} />}>
        <CourseLibrary />
      </Suspense>
    </>
  );
}
