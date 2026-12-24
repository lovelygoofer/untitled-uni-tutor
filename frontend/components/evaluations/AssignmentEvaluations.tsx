"use client";

import { useEffect, useMemo, useState } from "react";

import { EvaluationDetail, ModeBadge, shortId } from "@/components/evaluations/EvaluationDetail";
import { EvaluationReviewPanel, FailureNote } from "@/components/evaluations/EvaluationReviewPanel";
import { Button } from "@/components/ui/Button";
import type { Submission } from "@/lib/api/courses";
import {
  createEvaluation,
  getAssignmentResult,
  getEvaluation,
  listEvaluations,
  type AssignmentResult,
  type Evaluation,
  type EvaluationSummary,
} from "@/lib/api/evaluations";
import { getAiStatus, type AiStatus } from "@/lib/api/study";
import { createMutationGate } from "@/lib/assignments.mjs";
import {
  comparable,
  compareItems,
  evaluationBody,
  evaluationError,
  historyByAttempt,
  MAX_CONTEXT,
  MAX_REASON,
  NOT_OFFICIAL,
  reviewLabel,
  validTotal,
  type EvaluationFailure,
  failureStillApplies,
  pendingExtraction,
} from "@/lib/evaluations.mjs";
import { aiTaskNotice } from "@/lib/study.mjs";
import { useOnline } from "@/components/layout/Connectivity";

type Histories = Record<string, EvaluationSummary[]>;

function ResultBanner({ result }: { result: AssignmentResult | null }) {
  if (!result) return null;
  const e = result.evaluation;
  const total = e ? validTotal(e) : null;
  if (result.status === "none" || !e) {
    return <p className="text-xs text-stone-500">No evaluation counts as your result yet.</p>;
  }
  return (
    <div
      role="note"
      aria-label="Assignment result"
      className={`rounded-lg px-3 py-2 text-xs ${result.status === "accepted" ? "bg-emerald-50 text-emerald-900" : "bg-stone-100 text-stone-700"}`}
    >
      <p className="font-medium">
        {result.status === "accepted"
          ? (result.label ?? "Accepted by you")
          : `Latest evaluation, ${reviewLabel(e.review_state).toLowerCase()} (not accepted)`}
      </p>
      <p className="mt-0.5">
        Attempt {e.attempt_number ?? "?"} · evaluation {shortId(e.id)} ·{" "}
        {total ? `${total.text} marks` : "no total"}
      </p>
    </div>
  );
}

function HistoryRow({
  entry,
  open,
  onOpen,
}: {
  entry: EvaluationSummary;
  open: boolean;
  onOpen: () => void;
}) {
  const total = validTotal(entry);
  return (
    <li className="flex flex-wrap items-center gap-2 py-1.5 text-xs text-stone-700">
      <span className="font-medium text-stone-900">Evaluation {shortId(entry.id)}</span>
      <span>{new Date(entry.created_at).toLocaleString()}</span>
      {entry.state === "failed" ? (
        <ModeBadge evaluation={entry} />
      ) : (
        <>
          <ModeBadge evaluation={entry} />
          <span>{total ? `${total.text} marks` : "no total"}</span>
          <span className="rounded bg-white px-1.5 py-0.5 ring-1 ring-stone-200">
            {reviewLabel(entry.review_state)}
          </span>
        </>
      )}
      {entry.is_latest ? <span className="text-stone-500">latest</span> : null}
      {entry.supersedes_evaluation_id ? (
        <span className="text-stone-500">
          reassessment of {shortId(entry.supersedes_evaluation_id)}
        </span>
      ) : null}
      <Button aria-expanded={open} onClick={onOpen}>
        {open ? "Close" : "Open"}
        <span className="sr-only"> evaluation {shortId(entry.id)}</span>
      </Button>
      {entry.state === "failed" && entry.error?.message ? (
        <span className="w-full break-words text-red-700">{entry.error.message}</span>
      ) : null}
    </li>
  );
}

function Compare({ options }: { options: ReturnType<typeof comparable> }) {
  const [leftId, setLeftId] = useState(options[0]?.id ?? "");
  const [rightId, setRightId] = useState(options[1]?.id ?? "");
  const [loaded, setLoaded] = useState<Record<string, Evaluation>>({});
  const [error, setError] = useState<EvaluationFailure | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    for (const id of [leftId, rightId]) {
      if (!id || loaded[id]) continue;
      getEvaluation(id, controller.signal)
        .then((e) => setLoaded((m) => ({ ...m, [id]: e })))
        .catch((e) => {
          if (!controller.signal.aborted) setError(evaluationError(e));
        });
    }
    return () => controller.abort();
  }, [leftId, rightId, loaded]);

  const label = (o: (typeof options)[number]) =>
    `Attempt ${o.attempt_number ?? "?"} · ${shortId(o.id)} · ${new Date(o.created_at).toLocaleDateString()}${o.is_latest ? " (latest)" : ""}`;
  const left = loaded[leftId] ?? null;
  const right = loaded[rightId] ?? null;
  const rows = left && right ? compareItems(left, right) : [];
  const lt = left ? validTotal(left) : null;
  const rt = right ? validTotal(right) : null;
  return (
    <details className="rounded-lg border border-stone-200 bg-white px-3 py-2">
      <summary className="cursor-pointer text-xs font-medium text-stone-700">
        Compare evaluations
      </summary>
      <div className="mt-2 flex flex-wrap gap-2 text-xs">
        <label className="min-w-0">
          <span className="block text-stone-500">Evaluation A</span>
          <select
            value={leftId}
            onChange={(e) => setLeftId(e.target.value)}
            className="max-w-full rounded border border-stone-300 px-1 py-0.5"
          >
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {label(o)}
              </option>
            ))}
          </select>
        </label>
        <label className="min-w-0">
          <span className="block text-stone-500">Evaluation B</span>
          <select
            value={rightId}
            onChange={(e) => setRightId(e.target.value)}
            className="max-w-full rounded border border-stone-300 px-1 py-0.5"
          >
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {label(o)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error ? <FailureNote failure={error} label="Could not load an evaluation" /> : null}
      {left && right ? (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left text-xs" aria-label="Evaluation comparison">
            <thead className="text-stone-500">
              <tr>
                <th className="py-0.5 pr-2 font-normal">Item</th>
                <th className="py-0.5 pr-2 font-normal">A</th>
                <th className="py-0.5 pr-2 font-normal">B</th>
                <th className="py-0.5 font-normal">A − B</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key} className="border-t border-stone-100">
                  <td className="py-0.5 pr-2">{r.key}</td>
                  <td className="py-0.5 pr-2">
                    {r.left ? [r.left.marks, r.left.verdict].filter(Boolean).join(" · ") : "—"}
                  </td>
                  <td className="py-0.5 pr-2">
                    {r.right ? [r.right.marks, r.right.verdict].filter(Boolean).join(" · ") : "—"}
                  </td>
                  <td className="py-0.5">
                    {r.delta === null ? "" : r.delta > 0 ? `+${r.delta}` : String(r.delta)}
                  </td>
                </tr>
              ))}
              <tr className="border-t border-stone-300 font-medium">
                <td className="py-0.5 pr-2">Total</td>
                <td className="py-0.5 pr-2">{lt?.text ?? "not available"}</td>
                <td className="py-0.5 pr-2">{rt?.text ?? "not available"}</td>
                <td className="py-0.5">
                  {lt && rt && lt.max === rt.max
                    ? `${lt.total - rt.total > 0 ? "+" : ""}${Math.round((lt.total - rt.total) * 100) / 100}`
                    : ""}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      ) : leftId && rightId ? (
        <p role="status" className="mt-2 text-xs text-stone-500">
          Loading evaluations…
        </p>
      ) : null}
    </details>
  );
}

function Reassess({
  evaluation,
  busy,
  onRequest,
}: {
  evaluation: Evaluation;
  busy: boolean;
  onRequest: (reason: string) => Promise<boolean>;
}) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="space-y-1 rounded-lg border border-stone-200 bg-white p-3"
      onSubmit={async (e) => {
        e.preventDefault();
        if (await onRequest(reason)) setReason("");
      }}
    >
      <label className="block text-xs text-stone-600">
        <span className="block font-medium">Request a reassessment (optional reason)</span>
        <textarea
          value={reason}
          maxLength={MAX_REASON}
          rows={2}
          disabled={busy}
          onChange={(e) => setReason(e.target.value)}
          className="mt-1 w-full rounded border border-stone-300 px-2 py-1 text-sm"
        />
      </label>
      <p className="text-xs text-stone-500">
        A reassessment is a new evaluation of this attempt that records it supersedes{" "}
        {shortId(evaluation.id)}. This evaluation is kept unchanged.
      </p>
      <Button type="submit" disabled={busy}>
        Request reassessment
      </Button>
    </form>
  );
}

/** AI-assisted evaluation of submitted attempts, their history, and the student's review. */
export function AssignmentEvaluations({
  assignmentId,
  submissions,
  disabled = false,
}: {
  assignmentId: string;
  submissions: Submission[];
  disabled?: boolean;
}) {
  const [histories, setHistories] = useState<Histories>({});
  const [historyError, setHistoryError] = useState<EvaluationFailure | null>(null);
  const [result, setResult] = useState<AssignmentResult | null>(null);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const [version, setVersion] = useState(0);
  const [pending, setPending] = useState<string | null>(null);
  const [failure, setFailure] = useState<{ submissionId: string; error: EvaluationFailure } | null>(
    null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [loadedOpen, setLoadedOpen] = useState<{
    id: string;
    evaluation: Evaluation | null;
    error: EvaluationFailure | null;
  } | null>(null);
  const [context, setContext] = useState("");
  const gate = useMemo(() => createMutationGate(), []);
  const ids = submissions.map((s) => s.id).join(",");
  const online = useOnline();
  const aiNotice = aiTaskNotice(aiStatus, "assignment_evaluation", online);

  useEffect(() => {
    const controller = new AbortController();
    getAiStatus(controller.signal).then(setAiStatus, () => setAiStatus(null));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const list = ids ? ids.split(",") : [];
    Promise.all(list.map((id) => listEvaluations(id, controller.signal)))
      .then((all) => {
        if (controller.signal.aborted) return;
        setHistoryError(null);
        setHistories(Object.fromEntries(list.map((id, i) => [id, all[i].evaluations])));
      })
      .catch((e) => {
        if (!controller.signal.aborted) setHistoryError(evaluationError(e));
      });
    getAssignmentResult(assignmentId, controller.signal).then(
      (value) => {
        if (!controller.signal.aborted) setResult(value);
      },
      () => {
        if (!controller.signal.aborted) setResult(null);
      },
    );
    return () => controller.abort();
  }, [assignmentId, ids, version]);

  useEffect(() => {
    if (!openId) return;
    const controller = new AbortController();
    getEvaluation(openId, controller.signal)
      .then((evaluation) => {
        if (!controller.signal.aborted)
          setLoadedOpen({ id: openId, evaluation, error: null });
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setLoadedOpen({ id: openId, evaluation: null, error: evaluationError(e) });
      });
    return () => controller.abort();
  }, [openId, version]);
  const current = loadedOpen?.id === openId ? loadedOpen : null;
  const opened = current?.evaluation ?? null;
  const openError = current?.error ?? null;

  async function evaluate(
    submissionId: string,
    options: { supersedes?: string; reason?: string } = {},
  ) {
    if (gate.isBusy() || disabled) return false;
    setPending(submissionId);
    setFailure(null);
    setNotice(null);
    let ok = false;
    try {
      await gate.run(async () => {
        const created = await createEvaluation(
          submissionId,
          evaluationBody({ contextNote: context, ...options }),
        );
        if (created.submission_id !== submissionId) {
          throw new Error("The backend returned an evaluation of a different attempt.");
        }
        setNotice(
          created.state === "completed"
            ? `Evaluation ${shortId(created.id)} is ready.`
            : `Evaluation ${shortId(created.id)} failed.`,
        );
        setOpenId(created.id);
        ok = true;
      });
    } catch (e) {
      const error = evaluationError(e);
      setFailure({ submissionId, error });
      // A failed AI attempt is stored as its own evaluation; show it in the history.
      if (error.evaluationId) setOpenId(error.evaluationId);
    } finally {
      setPending(null);
      setVersion((v) => v + 1);
    }
    return ok;
  }

  const groups = historyByAttempt(submissions, histories);
  const options = comparable(submissions, histories);
  const attemptOf = new Map(submissions.map((s) => [s.id, s.attempt_number]));
  const blocked = Boolean(pending) || disabled || Boolean(aiNotice);

  return (
    <section
      aria-label="AI-assisted evaluation"
      className="mt-3 space-y-3 border-t border-stone-200 pt-3"
    >
      <div>
        <h4 className="text-sm font-semibold text-stone-900">AI-assisted evaluation</h4>
        <p className="text-xs text-stone-500">
          {NOT_OFFICIAL} Every evaluation is kept; new ones never replace earlier ones.
        </p>
      </div>
      <ResultBanner result={result} />
      {aiNotice ? (
        <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Evaluation is unavailable: {aiNotice}
        </p>
      ) : null}
      <label className="block text-xs text-stone-600">
        <span className="block">Note for the evaluator (optional, sent with the next request)</span>
        <textarea
          value={context}
          maxLength={MAX_CONTEXT}
          rows={2}
          disabled={Boolean(pending)}
          onChange={(e) => setContext(e.target.value)}
          className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 text-xs"
        />
      </label>
      {notice ? (
        <p role="status" className="text-xs text-emerald-800">
          {notice}
        </p>
      ) : null}
      {historyError ? (
        <div className="space-y-1">
          <FailureNote failure={historyError} label="Evaluation history could not be loaded" />
          <Button onClick={() => setVersion((v) => v + 1)}>Retry loading evaluations</Button>
        </div>
      ) : null}

      {groups.map(({ submission, evaluations }) => {
        const extracting = pendingExtraction(submission);
        return (
          <section
            key={submission.id}
            aria-label={`Attempt ${submission.attempt_number} evaluations`}
            className="rounded-lg border border-stone-200 bg-white p-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-semibold text-stone-800">
                Attempt {submission.attempt_number}
                <span className="ml-1 font-normal text-stone-500">
                  (submission {shortId(submission.id)})
                </span>
              </p>
              <Button
                disabled={blocked || extracting.length > 0}
                aria-busy={pending === submission.id}
                onClick={() => void evaluate(submission.id)}
              >
                {pending === submission.id
                  ? "Evaluating…"
                  : evaluations?.length
                    ? `Evaluate attempt ${submission.attempt_number} again`
                    : `Evaluate attempt ${submission.attempt_number}`}
              </Button>
            </div>
            {pending === submission.id ? (
              <p role="status" className="mt-1 text-xs text-stone-600">
                Evaluating attempt {submission.attempt_number}… Each question is graded separately;
                this can take several minutes.
              </p>
            ) : null}
            {extracting.length ? (
              <p role="status" className="mt-1 text-xs text-stone-600">
                Waiting for text extraction ({extracting.join(", ")}). Evaluation can start when it
                has finished.
              </p>
            ) : null}
            {failure?.submissionId === submission.id &&
            failureStillApplies(failure.error, submission) ? (
              <div className="mt-2">
                <FailureNote failure={failure.error} label="Evaluation failed" />
              </div>
            ) : null}
            {evaluations === null ? (
              historyError ? null : (
                <p role="status" className="mt-1 text-xs text-stone-500">
                  Loading evaluations…
                </p>
              )
            ) : evaluations.length ? (
              <ul className="mt-1 divide-y divide-stone-100">
                {evaluations.map((entry) => (
                  <HistoryRow
                    key={entry.id}
                    entry={entry}
                    open={openId === entry.id}
                    onOpen={() => setOpenId(openId === entry.id ? null : entry.id)}
                  />
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-xs text-stone-500">Not evaluated yet.</p>
            )}
          </section>
        );
      })}

      {openId ? (
        <section
          aria-label={`Evaluation ${shortId(openId)}`}
          className="space-y-3 rounded-lg border border-stone-300 bg-white p-3"
        >
          {openError ? (
            <FailureNote failure={openError} label="The evaluation could not be loaded" />
          ) : !opened ? (
            <p role="status" className="text-xs text-stone-500">
              Loading evaluation…
            </p>
          ) : (
            <>
              <EvaluationDetail
                evaluation={opened}
                attemptNumber={attemptOf.get(opened.submission_id) ?? null}
              />
              <EvaluationReviewPanel
                key={opened.id}
                evaluation={opened}
                onReviewed={() => setVersion((v) => v + 1)}
              />
              {opened.state === "completed" && !aiNotice ? (
                <Reassess
                  evaluation={opened}
                  busy={blocked}
                  onRequest={(reason) =>
                    evaluate(opened.submission_id, { supersedes: opened.id, reason })
                  }
                />
              ) : null}
            </>
          )}
        </section>
      ) : null}

      {options.length >= 2 ? (
        <Compare key={options.map((o) => o.id).join()} options={options} />
      ) : null}
    </section>
  );
}
