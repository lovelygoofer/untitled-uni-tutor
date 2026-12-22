import type { Metadata } from "next";

import Link from "next/link";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Resources" };

export default function ResourcesPage() {
  return (
    <>
      <PageHeader
        title="Resources"
        description="Lecture notes, readings, videos and other course materials."
      />
      <p>
        Resources are available within each course. A combined resource index is not implemented
        yet.
      </p>
      <Link href="/courses" className="underline">
        Browse course resources
      </Link>
    </>
  );
}
