"use client";

import { useEffect, useMemo, useState } from "react";

import { AiText } from "@/components/study/AiText";
import { Button } from "@/components/ui/Button";
import type { Resource } from "@/lib/api/courses";
import { createSummary, listSummaries, type ResourceSummary } from "@/lib/api/study";
import { createMutationGate } from "@/lib/assignments.mjs";
import {
  addSummary,
  formatTokens,
  LONG_SUMMARY_CHARS,
  studyError,
  summaryEligibility,
  summaryMatches,
} from "@/lib/study.mjs";

type Failure = ReturnType<typeof studyError>;

function ErrorNote({ failure, label }: { failure: Failure; label: string }) {
  return (
    <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
      <p className="font-medium">
        {label}: {failure.title}
      </p>
      {failure.message ? <p className="mt-0.5 break-words">{failure.message}</p> : null}
    </div>
  );
}

function Provenance({ summary }: { summary: ResourceSummary }) {
  const tokens = formatTokens(summary.usage);
  const s = summary.source;
  return (
    <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-t border-stone-100 pt-2 text-xs text-stone-500">
      <dt>Source</dt>
      <dd className="break-words">
        {summary.resource_title} · extracted text {s.extraction_status}
        {s.partial ? " (partial: only part of the file's text was available)" : ""} ·{" "}
        {s.char_count.toLocaleString("en-US")} characters in {s.chunk_count} part
        {s.chunk_count === 1 ? "" : "s"}
      </dd>
      <dt>Generated</dt>
      <dd className="break-words">
        {new Date(summary.created_at).toLocaleString()} by {summary.provider} · {summary.model}
      </dd>
      <dt>Details</dt>
      <dd className="break-words">
        {summary.prompt_version} · {summary.operation_ids.length} AI call
        {summary.operation_ids.length === 1 ? "" : "s"}
        {tokens ? ` · ${tokens}` : ""}
      </dd>
    </dl>
  );
}

function SummaryCard({ summary }: { summary: ResourceSummary }) {
  const long = summary.text.length > LONG_SUMMARY_CHARS;
  const [expanded, setExpanded] = useState(false);
  const bodyId = `summary-body-${summary.id}`;
  return (
    <article className="rounded-lg border border-stone-200 bg-white p-3">
      <div
        id={bodyId}
        className={long && !expanded ? "relative max-h-72 overflow-hidden" : undefined}
      >
        <AiText text={summary.text} />
        {long && !expanded ? (
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-white" />
        ) : null}
      </div>
      {long ? (
        <Button
          className="mt-2"
          aria-controls={bodyId}
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Show less" : "Show the full summary"}
        </Button>
      ) : null}
      <Provenance summary={summary} />
    </article>
  );
}

/** AI summaries of one course resource: generate, read, and see earlier versions. */
export function ResourceSummaries({
  courseId,
  resource,
  aiNotice,
}: {
  courseId: string;
  resource: Resource;
  aiNotice: string | null;
}) {
  const eligibility = summaryEligibility(resource);
  const [history, setHistory] = useState<ResourceSummary[] | null>(null);
  const [loadError, setLoadError] = useState<Failure | null>(null);
  const [loadVersion, setLoadVersion] = useState(0);
  const [pending, setPending] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const gate = useMemo(() => createMutationGate(), []);

  useEffect(() => {
    const controller = new AbortController();
    listSummaries(courseId, resource.id, controller.signal)
      .then((r) => {
        if (controller.signal.aborted) return;
        setLoadError(null);
        setHistory(r.summaries.filter((s) => summaryMatches(s, courseId, resource.id)));
      })
      .catch((e) => {
        if (!controller.signal.aborted) setLoadError(studyError(e));
      });
    return () => controller.abort();
  }, [courseId, resource.id, loadVersion]);

  async function generate() {
    if (gate.isBusy() || history === null || loadError) return;
    setPending(true);
    setFailure(null);
    try {
      await gate.run(async () => {
        const created = await createSummary(courseId, resource.id);
        if (!summaryMatches(created, courseId, resource.id)) {
          throw new Error("The backend returned a summary for a different resource.");
        }
        setHistory((previous) => addSummary(previous ?? [], created));
      });
    } catch (e) {
      setFailure(studyError(e));
    } finally {
      setPending(false);
    }
  }

  const [latest, ...older] = history ?? [];
  const blocked = !eligibility.eligible || Boolean(aiNotice);

  return (
    <div className="mt-2 min-w-0 space-y-3 rounded-lg bg-stone-50 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          onClick={generate}
          disabled={pending || blocked || history === null || Boolean(loadError)}
          aria-busy={pending}
        >
          {pending ? "Summarizing…" : latest ? "Generate a new summary" : "Generate summary"}
        </Button>
        <span className="text-xs text-stone-500">
          AI-written from this file&apos;s extracted text. Check it against the material.
        </span>
      </div>
      {!eligibility.eligible ? (
        <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Cannot summarize: {eligibility.message}
        </p>
      ) : eligibility.message ? (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
          {eligibility.message}
        </p>
      ) : null}
      {aiNotice && eligibility.eligible ? (
        <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
          AI summaries are unavailable: {aiNotice}
        </p>
      ) : null}
      {pending ? (
        <p role="status" className="text-xs text-stone-600">
          Summarizing {resource.title}… Long files are summarized in parts and can take a few
          minutes.
        </p>
      ) : null}
      {failure ? <ErrorNote failure={failure} label="Summary not created" /> : null}

      {loadError ? (
        <div className="space-y-2">
          <ErrorNote failure={loadError} label="Earlier summaries could not be loaded" />
          <Button
            onClick={() => {
              setLoadError(null);
              setHistory(null);
              setLoadVersion((v) => v + 1);
            }}
          >
            Retry loading summaries
          </Button>
        </div>
      ) : history === null ? (
        <p role="status" className="text-xs text-stone-500">
          Loading summaries…
        </p>
      ) : !latest ? (
        <p className="text-xs text-stone-500">No summaries of this resource yet.</p>
      ) : (
        <>
          <section aria-label={`Current summary of ${resource.title}`}>
            <h3 className="mb-1 text-xs font-medium tracking-wide text-stone-500 uppercase">
              Current summary
            </h3>
            <SummaryCard summary={latest} />
          </section>
          {older.length ? (
            <details className="rounded-lg border border-stone-200 bg-white px-3 py-2">
              <summary className="cursor-pointer text-xs font-medium text-stone-700">
                Earlier summaries ({older.length})
              </summary>
              <ol className="mt-2 space-y-3">
                {older.map((s) => (
                  <li key={s.id}>
                    <SummaryCard summary={s} />
                  </li>
                ))}
              </ol>
            </details>
          ) : null}
        </>
      )}
    </div>
  );
}
