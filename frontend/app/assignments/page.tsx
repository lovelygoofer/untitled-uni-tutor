import type { Metadata } from "next";

import { AssignmentBoard } from "@/components/assignments/AssignmentBoard";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Assignments" };

export default function AssignmentsPage() {
  return (
    <>
      <PageHeader
        title="Assignments"
        description="Manage coursework and personal deadlines across imported courses."
      />
      <AssignmentBoard />
    </>
  );
}
