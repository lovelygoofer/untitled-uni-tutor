import type { Metadata } from "next";

import { AllAssignments } from "@/components/courses/AllAssignments";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Assignments" };

export default function AssignmentsPage() {
  return (
    <>
      <PageHeader
        title="Assignments"
        description="Problem sets, exams and your own tasks across all courses, nearest deadline first."
      />
      <AllAssignments />
    </>
  );
}
