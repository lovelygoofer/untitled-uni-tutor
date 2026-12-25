"use client";

import { useEffect } from "react";

import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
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
      <Notice tone="error" role="alert" className="mb-5 max-w-2xl">
        {error.message}
      </Notice>
      <Button variant="primary" size="md" onClick={reset}>
        Try again
      </Button>
    </>
  );
}
