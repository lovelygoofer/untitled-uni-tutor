import Link from "next/link";

import { PageHeader } from "@/components/ui/PageHeader";

export default function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" description="This page does not exist." />
      <Link
        href="/"
        className="text-sm text-stone-700 underline underline-offset-4 hover:text-stone-900"
      >
        Go to the dashboard
      </Link>
    </>
  );
}
