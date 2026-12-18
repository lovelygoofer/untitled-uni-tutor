"use client";

import { useEffect } from "react";

import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";

/** Shown when a page fails to render. The sidebar stays usable. */
export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <>
      <PageHeader title="Something went wrong" description="This page could not be displayed." />
      <p className="mb-4 text-sm break-words text-stone-600">{error.message}</p>
      <Button onClick={reset}>Try again</Button>
    </>
  );
}
