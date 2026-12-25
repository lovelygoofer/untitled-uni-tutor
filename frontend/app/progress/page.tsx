import type { Metadata } from "next";

import { StudyOverview } from "@/components/courses/StudyOverview";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Academic Progress" };

export default function ProgressPage() {
  return (
    <>
      <PageHeader
        title="Academic Progress"
        description="Completion and personal deadlines for your courses."
      />
      <StudyOverview view="progress" />
    </>
  );
}
