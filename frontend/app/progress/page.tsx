import type { Metadata } from "next";

import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Academic Progress" };

export default function ProgressPage() {
  return (
    <>
      <PageHeader
        title="Academic Progress"
        description="Completion, grades and records for your courses."
      />
      <EmptyState
        framed
        icon="progress"
        title="No academic records"
        description="Progress and grades are recorded once you start working through a course."
      />
    </>
  );
}
