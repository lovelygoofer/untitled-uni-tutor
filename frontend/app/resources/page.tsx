import type { Metadata } from "next";

import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Resources" };

export default function ResourcesPage() {
  return (
    <>
      <PageHeader
        title="Resources"
        description="Lecture notes, readings, videos and other course materials."
      />
      <EmptyState
        framed
        icon="resources"
        title="No resources"
        description="Resources are listed here after a course is imported and its materials are selected."
      />
    </>
  );
}
