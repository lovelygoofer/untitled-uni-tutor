import Link from "next/link";

import { buttonClass } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";

export default function NotFound() {
  return (
    <>
      <PageHeader
        title="Page not found"
        description="This page does not exist. It may have been part of a course you removed."
      />
      <div className="flex flex-wrap gap-3">
        <Link href="/" className={buttonClass("primary", "md")}>
          Go to the dashboard
        </Link>
        <Link href="/courses" className={buttonClass("secondary", "md")}>
          My Courses
        </Link>
      </div>
    </>
  );
}
