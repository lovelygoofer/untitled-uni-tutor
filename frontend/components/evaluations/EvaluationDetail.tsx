"use client";

import { AiText } from "@/components/study/AiText";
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
    return (
      <span className="rounded bg-red-100 px-1.5 py-0.5 text-[0.7rem] font-medium text-red-800">
        Failed
      </span>
    );
  }
  const label = modeLabel(evaluation);
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-[0.7rem] font-medium ${label.provisional ? "bg-amber-100 text-amber-900" : "bg-sky-100 text-sky-900"}`}
    >
      {label.text}
    </span>
  );
}

function References({ refs }: { refs: EvaluationReference[] }) {
  if (!refs.length) return null;
  return (
    <div className="mt-2">
      <p className="text-xs font-medium text-stone-600">References</p>
      <ul className="mt-1 space-y-1">
        {refs.map((r) => (
          <li key={r.id} className="text-xs break-words text-stone-600">
            <span className="mr-1 rounded bg-stone-200 px-1 text-stone-700">{r.id}</span>
            {r.label ?? r.title ?? r.kind} <span className="text-stone-400">({r.kind})</span>
            {r.excerpt ? (
              <blockquote className="mt-0.5 border-l-2 border-stone-300 pl-2 text-stone-500">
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
    <section
      aria-label={`${title} evaluation`}
      className="rounded-lg border border-stone-200 bg-white p-3"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h5 className="text-sm font-semibold text-stone-900">{title}</h5>
        <span className="text-sm text-stone-800">
          {verdict ? <span className="mr-2 text-xs text-stone-500">{verdict}</span> : null}
          {marks !== null ? (
            <span className="font-medium">{marks} marks</span>
          ) : (
            <span className="text-xs text-stone-500">Verdict only</span>
          )}
        </span>
      </div>
      {item.rationale ? (
        <div className="mt-1">
          <AiText text={item.rationale} />
        </div>
      ) : null}
      {item.correct_aspects.length ? (
        <ul className="mt-2 list-disc pl-5 text-xs text-emerald-900">
          {item.correct_aspects.map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      ) : null}
      {item.issues.length ? (
        <div className="mt-2">
          <p className="text-xs font-medium text-stone-600">Deductions and issues</p>
          <ul className="mt-1 space-y-1">
            {item.issues.map((issue, i) => (
              <li key={i} className="rounded bg-red-50 px-2 py-1 text-xs break-words text-red-900">
                <span className="font-medium">
                  {formatMarks(issue.marks_deducted) !== null && issue.marks_deducted !== 0
                    ? `−${formatMarks(issue.marks_deducted)} `
                    : ""}
                  {issue.severity} {issue.kind.replaceAll("_", " ")}:
                </span>{" "}
                {issue.description}
                {issue.evidence?.quote ? (
                  <span className="mt-0.5 block text-red-800">
                    Evidence: “{issue.evidence.quote}”
                  </span>
                ) : issue.evidence?.missing ? (
                  <span className="mt-0.5 block text-red-800">
                    Evidence: missing from the answer
                  </span>
                ) : null}
                {issue.references?.length ? (
                  <span className="block text-red-700">See {issue.references.join(", ")}</span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {item.criteria.length ? (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <caption className="text-left font-medium text-stone-600">Rubric criteria</caption>
            <thead className="text-stone-500">
              <tr>
                <th className="py-0.5 pr-2 font-normal">Criterion</th>
                <th className="py-0.5 pr-2 font-normal whitespace-nowrap">Marks</th>
                <th className="py-0.5 font-normal">Comment</th>
              </tr>
            </thead>
            <tbody>
              {item.criteria.map((c, i) => (
                <tr key={i} className="border-t border-stone-100 align-top">
                  <td className="py-0.5 pr-2 break-words">
                    {c.criterion}
                    {c.source ? <span className="text-stone-400"> ({c.source})</span> : null}
                  </td>
                  <td className="py-0.5 pr-2 whitespace-nowrap">
                    {itemMarks({ marks: c.marks_awarded, max_marks: c.max_marks }) ?? "–"}
                  </td>
                  <td className="py-0.5 break-words">{c.comment}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {item.solution_comparison ? (
        <p className="mt-2 text-xs break-words text-stone-600">
          <span className="font-medium">Compared with the solution:</span>{" "}
          {item.solution_comparison}
        </p>
      ) : null}
      <References refs={item.references} />
      {item.confidence || item.uncertainty || flags.length ? (
        <p className="mt-2 text-xs break-words text-stone-500">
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
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-stone-600">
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
      <p className="rounded-lg bg-stone-100 px-3 py-2 text-xs font-medium text-stone-700">
        {evaluation.label}
      </p>

      {evaluation.state === "failed" ? (
        <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
          This evaluation failed and has no result: {evaluation.error?.message ?? "unknown error"}
        </div>
      ) : (
        <>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
            <dt className="text-stone-500">Total</dt>
            <dd className="font-medium text-stone-900">
              {total ? `${total.text} marks` : "Not available (no valid computed total)"}
            </dd>
            <dt className="text-stone-500">Basis</dt>
            <dd className="text-stone-700">
              {[
                evaluation.basis.rubric ? "official rubric" : "no official rubric",
                evaluation.basis.solution ? "official solution" : "no official solution",
                evaluation.basis.independent ? "independent judgement" : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </dd>
            <dt className="text-stone-500">Confidence</dt>
            <dd className="text-stone-700">
              {c.overall ?? "unknown"} overall (sources {c.source ?? "unknown"}, AI{" "}
              {c.model ?? "unknown"})
            </dd>
          </dl>
          {evaluation.provisional_reasons.length ? (
            <div className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
              <p className="font-medium">Why this is provisional</p>
              <ul className="mt-1 list-disc pl-5">
                {evaluation.provisional_reasons.map((r, i) => (
                  <li key={i}>{reasonText(r, REASON_LABELS)}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {evaluation.notes.length ? (
            <ul className="list-disc pl-5 text-xs text-stone-600">
              {evaluation.notes.map((n, i) => (
                <li key={i}>{reasonText(n, NOTE_LABELS)}</li>
              ))}
            </ul>
          ) : null}
          {evaluation.strengths.length || evaluation.improvements.length ? (
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <p className="text-xs font-medium text-emerald-800">Strengths</p>
                <ul className="mt-1 list-disc pl-5 text-xs text-stone-700">
                  {evaluation.strengths.map((s, i) => (
                    <li key={i} className="break-words">
                      {s.item_key ? <span className="text-stone-400">{s.item_key}: </span> : null}
                      {s.text}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="text-xs font-medium text-amber-800">Areas for improvement</p>
                <ul className="mt-1 list-disc pl-5 text-xs text-stone-700">
                  {evaluation.improvements.map((s, i) => (
                    <li key={i} className="break-words">
                      {s.item_key ? <span className="text-stone-400">{s.item_key}: </span> : null}
                      {s.text}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ) : null}
          <div className="space-y-3">
            {evaluation.questions.map((q) => (
              <div key={q.key} className="space-y-2">
                {q.parts.length ? (
                  <p className="text-sm font-semibold text-stone-800">
                    Question {q.key}
                    {itemMarks(q) !== null ? (
                      <span className="ml-2 font-normal text-stone-600">{itemMarks(q)} marks</span>
                    ) : null}
                  </p>
                ) : null}
                {q.graded || !q.parts.length ? (
                  <ItemView
                    item={q}
                    title={q.key === "whole" ? "Whole submission" : `Question ${q.key}`}
                  />
                ) : null}
                <div className="space-y-2 sm:pl-3">
                  {q.parts.map((p) => (
                    <ItemView key={p.key} item={p} title={`Part ${p.key}`} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
      <p className="text-xs break-words text-stone-400">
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
