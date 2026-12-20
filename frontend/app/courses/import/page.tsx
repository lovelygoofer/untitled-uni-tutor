import type { Metadata } from "next";
import { Suspense } from "react";

import { ImportWizard } from "@/components/courses/ImportWizard";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Import a course" };

export default function ImportCoursePage() {
  return (
    <>
      <PageHeader
        title="Import a course"
        description="Find an MIT OpenCourseWare course, confirm the edition, then choose which openly licensed files to download. Everything else stays as a link to the source."
      />
      <Suspense fallback={null}>
        <ImportWizard />
      </Suspense>
    </>
  );
}
