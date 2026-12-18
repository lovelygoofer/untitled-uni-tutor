import type { Metadata } from "next";

import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Assignments" };

export default function AssignmentsPage() {
  return (
    <>
      <PageHeader
        title="Assignments"
        description="Problem sets and other coursework across your courses."
      />
      <EmptyState
        framed
        icon="assignments"
        title="No assignments"
        description="Assignments come from imported courses, so there is nothing to show yet."
      />
    </>
  );
}
