"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator } from "@/components/ui/StatusIndicator";
import { errorMessage } from "@/lib/api/client";
import { getAiStatus, type AiStatus } from "@/lib/api/study";
import { aiTaskRows } from "@/lib/study.mjs";

/** Read-only: which AI features can run and where their text goes (GET /api/ai/status). */
export function AiConfiguration() {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getAiStatus(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setStatus(value);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e));
      });
    return () => controller.abort();
  }, [version]);

  const rows = aiTaskRows(status);
  return (
    <Panel
      title="AI features"
      icon="ask"
      description="Optional. Everything else in the app works without AI."
    >
      {error ? (
        <Notice tone="error" role="alert">
          <p>AI configuration could not be read: {error}</p>
          <Button
            className="mt-2"
            onClick={() => {
              setError(null);
              setVersion((v) => v + 1);
            }}
          >
            Retry
          </Button>
        </Notice>
      ) : !status ? (
        <Loading label="Reading AI configuration…" lines={3} />
      ) : (
        <>
          <p className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-ink">External AI providers</span>
            <StatusIndicator
              tone={status.allow_external ? "info" : "neutral"}
              label={status.allow_external ? "Allowed" : "Not allowed"}
            />
          </p>
          {rows.length ? (
            <ul className="mt-3 divide-y divide-line border-t border-line">
              {rows.map((row) => (
                <li key={row.task} className="py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium text-ink">{row.label}</span>
                    <StatusIndicator
                      tone={row.ready ? "ok" : "warning"}
                      label={row.ready ? "Ready" : "Not ready"}
                    />
                  </div>
                  <p className="text-xs text-muted">
                    {row.model}
                    {row.where ? ` · ${row.where}` : ""}
                  </p>
                  {row.problem ? <p className="mt-1 text-xs text-warn">{row.problem}</p> : null}
                </li>
              ))}
            </ul>
          ) : null}
          <p className="border-t border-line pt-3 text-xs text-muted">
            Providers and keys are set in the backend&apos;s own settings file, never in this page.
          </p>
        </>
      )}
    </Panel>
  );
}
