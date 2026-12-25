import type { Metadata } from "next";

import { ResourceIndex } from "@/components/courses/ResourceIndex";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Resources" };

export default function ResourcesPage() {
  return (
    <>
      <PageHeader
        title="Resources"
        description="Lecture notes, readings, videos and other materials, course by course. A combined index across courses is not implemented yet."
      />
      <ResourceIndex />
    </>
  );
}
