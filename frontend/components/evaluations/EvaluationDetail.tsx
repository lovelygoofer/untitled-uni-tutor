"use client";

import { AiText } from "@/components/study/AiText";
import { Notice } from "@/components/ui/Notice";
import { StatusIndicator } from "@/components/ui/StatusIndicator";
import type { Evaluation, EvaluationItem, EvaluationReference } from "@/lib/api/evaluations";
import {
  formatMarks,
  itemMarks,
  modeLabel,
  NOTE_LABELS,
  REASON_LABELS,
  reasonText,
  validTotal,
  verdictLabel,
} from "@/lib/evaluations.mjs";

export const shortId = (id: string) => id.slice(0, 8);

/** The evaluation's mode, or "Failed" for an attempt that produced no result. */
export function ModeBadge({
  evaluation,
}: {
  evaluation: { mode: string; provisional: boolean; state?: string };
}) {
  if (evaluation.state === "failed") {
    return <StatusIndicator tone="error" label="Failed" />;
  }
  const label = modeLabel(evaluation);
  return <StatusIndicator tone={label.provisional ? "warning" : "info"} label={label.text} />;
}

function References({ refs }: { refs: EvaluationReference[] }) {
  if (!refs.length) return null;
  return (
    <div className="mt-2">
      <p className="text-xs font-semibold text-ink">References</p>
      <ul className="mt-1 space-y-1">
        {refs.map((r) => (
          <li key={r.id} className="text-xs break-words text-body">
            <span className="mr-1 rounded-md bg-info-soft px-1 font-semibold text-info">
              {r.id}
            </span>
            {r.label ?? r.title ?? r.kind} <span className="text-muted">({r.kind})</span>
            {r.excerpt ? (
              <blockquote className="mt-1 border-l-[3px] border-line pl-3 font-serif text-muted">
                {r.excerpt}
              </blockquote>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ItemView({ item, title }: { item: EvaluationItem; title: string }) {
  const marks = itemMarks(item);
  const verdict = verdictLabel(item.verdict);
  const flags = [
    item.answer_found === false ? "No answer was found for this item." : null,
    item.ambiguous_question ? "The question was ambiguous." : null,
    item.alternative_method ? "An alternative method was used." : null,
    item.suspected_instructions_in_submission
      ? "Text aimed at the grader was found in the submission and ignored."
      : null,
  ].filter(Boolean);
  return (
    <section aria-label={`${title} evaluation`} className="border-t border-line pt-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h5 className="font-serif text-lg font-semibold text-ink">{title}</h5>
        <span className="text-sm text-ink">
          {verdict ? <span className="mr-2 text-xs text-muted">{verdict}</span> : null}
          {marks !== null ? (
            <span className="font-semibold tabular-nums">{marks} marks</span>
          ) : (
            <span className="text-xs text-muted">Verdict only</span>
          )}
        </span>
      </div>
      {item.rationale ? (
        <div className="mt-1">
          <AiText text={item.rationale} />
        </div>
      ) : null}
      {item.correct_aspects.length ? (
        <ul className="mt-3 list-disc pl-5 text-xs text-ok">
          {item.correct_aspects.map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      ) : null}
      {item.issues.length ? (
        <div className="mt-2">
          <p className="text-xs font-semibold text-ink">Deductions and issues</p>
          <ul className="mt-1 space-y-1">
            {item.issues.map((issue, i) => (
              <li
                key={i}
                className="border-l-[3px] border-danger bg-danger-soft px-3 py-2 text-xs break-words text-danger"
              >
                <span className="font-medium">
                  {formatMarks(issue.marks_deducted) !== null && issue.marks_deducted !== 0
                    ? `−${formatMarks(issue.marks_deducted)} `
                    : ""}
                  {issue.severity} {issue.kind.replaceAll("_", " ")}:
                </span>{" "}
                {issue.description}
                {issue.evidence?.quote ? (
                  <span className="mt-0.5 block text-danger">
                    Evidence: “{issue.evidence.quote}”
                  </span>
                ) : issue.evidence?.missing ? (
                  <span className="mt-0.5 block text-danger">
                    Evidence: missing from the answer
                  </span>
                ) : null}
                {issue.references?.length ? (
                  <span className="block text-danger">See {issue.references.join(", ")}</span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {item.criteria.length ? (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <caption className="pb-1 text-left font-semibold text-ink">Rubric criteria</caption>
            <thead className="border-b border-ink text-ink">
              <tr>
                <th className="py-1.5 pr-4 font-semibold">Criterion</th>
                <th className="py-1.5 pr-4 font-semibold whitespace-nowrap">Marks</th>
                <th className="py-1.5 font-semibold">Comment</th>
              </tr>
            </thead>
            <tbody>
              {item.criteria.map((c, i) => (
                <tr key={i} className="border-t border-line align-top">
                  <td className="py-1.5 pr-4 break-words">
                    {c.criterion}
                    {c.source ? <span className="text-muted"> ({c.source})</span> : null}
                  </td>
                  <td className="py-1.5 pr-4 whitespace-nowrap">
                    {itemMarks({ marks: c.marks_awarded, max_marks: c.max_marks }) ?? "–"}
                  </td>
                  <td className="py-1.5 break-words">{c.comment}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {item.solution_comparison ? (
        <p className="mt-2 text-xs break-words text-body">
          <span className="font-semibold text-ink">Compared with the solution:</span>{" "}
          {item.solution_comparison}
        </p>
      ) : null}
      <References refs={item.references} />
      {item.confidence || item.uncertainty || flags.length ? (
        <p className="mt-2 text-xs break-words text-muted">
          {item.confidence ? `AI confidence: ${item.confidence}. ` : ""}
          {item.uncertainty ? `Uncertainty: ${item.uncertainty} ` : ""}
          {flags.join(" ")}
        </p>
      ) : null}
    </section>
  );
}

/** The full evaluation. Read-only: reviews never change it. */
export function EvaluationDetail({
  evaluation,
  attemptNumber,
}: {
  evaluation: Evaluation;
  attemptNumber: number | null;
}) {
  const total = validTotal(evaluation);
  const c = evaluation.confidence;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <ModeBadge evaluation={evaluation} />
        <span>
          Evaluation {shortId(evaluation.id)} of attempt {attemptNumber ?? "?"} ·{" "}
          {new Date(evaluation.created_at).toLocaleString()}
        </span>
        {evaluation.supersedes_evaluation_id ? (
          <span>· reassessment of {shortId(evaluation.supersedes_evaluation_id)}</span>
        ) : null}
        {evaluation.superseded_by.length ? (
          <span>· reassessed by {evaluation.superseded_by.map(shortId).join(", ")}</span>
        ) : null}
      </div>
      <Notice tone="neutral">{evaluation.label}</Notice>

      {evaluation.state === "failed" ? (
        <Notice tone="error" role="alert">
          This evaluation failed and has no result: {evaluation.error?.message ?? "unknown error"}
        </Notice>
      ) : (
        <>
          <dl className="grid gap-x-8 gap-y-4 border-y border-line py-4 sm:grid-cols-[auto_minmax(0,1fr)]">
            <div className="sm:pr-8">
              <dt className="text-xs text-muted">Total</dt>
              <dd
                className={
                  total
                    ? "font-serif text-3xl leading-tight font-semibold text-ink"
                    : "font-medium text-ink"
                }
              >
                {total ? `${total.text} marks` : "Not available (no valid computed total)"}
              </dd>
            </div>
            <div className="grid content-center gap-x-4 gap-y-1 text-xs sm:grid-cols-[auto_minmax(0,1fr)]">
              <dt className="text-muted">Basis</dt>
              <dd>
                {[
                  evaluation.basis.rubric ? "official rubric" : "no official rubric",
                  evaluation.basis.solution ? "official solution" : "no official solution",
                  evaluation.basis.independent ? "independent judgement" : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </dd>
              <dt className="text-muted">Confidence</dt>
              <dd>
                {c.overall ?? "unknown"} overall (sources {c.source ?? "unknown"}, AI{" "}
                {c.model ?? "unknown"})
              </dd>
            </div>
          </dl>
          {evaluation.provisional_reasons.length ? (
            <Notice tone="warning">
              <p className="font-medium">Why this is provisional</p>
              <ul className="mt-1 list-disc pl-5">
                {evaluation.provisional_reasons.map((r, i) => (
                  <li key={i}>{reasonText(r, REASON_LABELS)}</li>
                ))}
              </ul>
            </Notice>
          ) : null}
          {evaluation.notes.length ? (
            <ul className="list-disc pl-5 text-xs text-body">
              {evaluation.notes.map((n, i) => (
                <li key={i}>{reasonText(n, NOTE_LABELS)}</li>
              ))}
            </ul>
          ) : null}
          {evaluation.strengths.length || evaluation.improvements.length ? (
            <div className="grid gap-6 md:grid-cols-2">
              <div>
                <p className="border-b-2 border-ok pb-1 text-xs font-semibold text-ok">Strengths</p>
                <ul className="mt-2 list-disc space-y-1 pl-5 marker:text-muted">
                  {evaluation.strengths.map((s, i) => (
                    <li key={i} className="break-words">
                      {s.item_key ? <span className="text-muted">{s.item_key}: </span> : null}
                      {s.text}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="border-b-2 border-warn pb-1 text-xs font-semibold text-warn">
                  Areas for improvement
                </p>
                <ul className="mt-2 list-disc space-y-1 pl-5 marker:text-muted">
                  {evaluation.improvements.map((s, i) => (
                    <li key={i} className="break-words">
                      {s.item_key ? <span className="text-muted">{s.item_key}: </span> : null}
                      {s.text}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ) : null}
          <div className="space-y-6">
            {evaluation.questions.map((q) => (
              <div key={q.key} className="space-y-2">
                {q.parts.length ? (
                  <p className="border-b-2 border-ink pb-1.5 font-serif text-xl font-semibold text-ink">
                    Question {q.key}
                    {itemMarks(q) !== null ? (
                      <span className="ml-2 font-sans text-xs font-medium text-muted">
                        {itemMarks(q)} marks
                      </span>
                    ) : null}
                  </p>
                ) : null}
                {q.graded || !q.parts.length ? (
                  <ItemView
                    item={q}
                    title={q.key === "whole" ? "Whole submission" : `Question ${q.key}`}
                  />
                ) : null}
                <div className="space-y-5 sm:pl-4">
                  {q.parts.map((p) => (
                    <ItemView key={p.key} item={p} title={`Part ${p.key}`} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
      <p className="text-2xs break-words text-muted">
        {evaluation.provider ?? "provider unknown"} · {evaluation.model ?? "model unknown"} ·{" "}
        {evaluation.prompt_version ?? ""} · {evaluation.operation_ids.length} AI call
        {evaluation.operation_ids.length === 1 ? "" : "s"}
        {evaluation.reassessment_reason
          ? ` · reassessment reason: ${evaluation.reassessment_reason}`
          : ""}
      </p>
    </div>
  );
}
