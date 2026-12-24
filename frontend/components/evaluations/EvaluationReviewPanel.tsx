"use client";

import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/Button";
import {
  createReview,
  listReviews,
  type Evaluation,
  type ReviewAction,
  type ReviewHistory,
} from "@/lib/api/evaluations";
import { createMutationGate } from "@/lib/assignments.mjs";
import {
  challengeableItems,
  evaluationError,
  MAX_COMMENT,
  readChallengeDraft,
  reviewBody,
  reviewLabel,
  saveChallengeDraft,
  type ChallengeDraft,
  type EvaluationFailure,
} from "@/lib/evaluations.mjs";

export function FailureNote({ failure, label }: { failure: EvaluationFailure; label: string }) {
  return (
    <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
      <p className="font-medium">
        {label}: {failure.title}
      </p>
      {failure.message ? <p className="mt-0.5 break-words">{failure.message}</p> : null}
      {failure.items.length ? (
        <ul className="mt-1 list-disc pl-4">
          {failure.items.map((item, i) => (
            <li key={i} className="break-words">
              {item}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

const storage = () => (typeof window === "undefined" ? null : window.sessionStorage);

/** Accept, challenge or dismiss an evaluation; see its review history. */
export function EvaluationReviewPanel({
  evaluation,
  onReviewed,
}: {
  evaluation: Evaluation;
  onReviewed: () => void;
}) {
  const [history, setHistory] = useState<ReviewHistory | null>(null);
  const [loadError, setLoadError] = useState<EvaluationFailure | null>(null);
  const [version, setVersion] = useState(0);
  const [pending, setPending] = useState<ReviewAction | null>(null);
  const [failure, setFailure] = useState<EvaluationFailure | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [challenging, setChallenging] = useState(false);
  const [draft, setDraft] = useState<ChallengeDraft>(() =>
    readChallengeDraft(storage, evaluation.id),
  );
  const gate = useMemo(() => createMutationGate(), []);
  const items = useMemo(() => challengeableItems(evaluation), [evaluation]);

  useEffect(() => {
    const controller = new AbortController();
    listReviews(evaluation.submission_id, evaluation.id, controller.signal)
      .then((h) => {
        if (controller.signal.aborted) return;
        setLoadError(null);
        setHistory(h);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setLoadError(evaluationError(e));
      });
    return () => controller.abort();
  }, [evaluation.submission_id, evaluation.id, version]);

  function updateDraft(next: ChallengeDraft) {
    setDraft(next);
    saveChallengeDraft(storage, evaluation.id, next);
  }

  async function act(action: ReviewAction) {
    if (gate.isBusy()) return;
    const built =
      action === "challenged"
        ? reviewBody(action, draft.comment, draft.items)
        : { body: { action } };
    if (built.error !== undefined) {
      setFailure({ code: null, title: built.error, message: null, items: [], evaluationId: null });
      return;
    }
    if (
      action === "dismissed" &&
      !window.confirm(
        "Dismiss this evaluation? It stays in your history but no longer counts as your result. You can accept it again later.",
      )
    )
      return;
    setPending(action);
    setFailure(null);
    setSuccess(null);
    try {
      await gate.run(async () => {
        const saved = await createReview(evaluation.submission_id, evaluation.id, built.body);
        if (action === "challenged") {
          updateDraft({ comment: "", items: {} });
          setChallenging(false);
        }
        setSuccess(`Recorded: ${reviewLabel(saved.review_state).toLowerCase()}.`);
        setVersion((v) => v + 1);
        onReviewed();
      });
    } catch (e) {
      // The typed challenge stays in the form (and in this tab's storage).
      setFailure(evaluationError(e));
      setVersion((v) => v + 1);
    } finally {
      setPending(null);
    }
  }

  if (evaluation.state !== "completed") {
    return (
      <p className="text-xs text-stone-500">
        A failed evaluation is never a result, so it cannot be reviewed.
      </p>
    );
  }

  const allowed = history?.allowed_actions ?? [];
  const busy = pending !== null;

  return (
    <section
      aria-label="Your review of this evaluation"
      className="space-y-2 rounded-lg border border-stone-200 bg-stone-50 p-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h5 className="text-sm font-semibold text-stone-900">Your review</h5>
        {history ? (
          <span className="rounded bg-white px-1.5 py-0.5 text-xs text-stone-700 ring-1 ring-stone-200">
            {reviewLabel(history.review_state)}
          </span>
        ) : null}
      </div>
      <p className="text-xs text-stone-600">
        Your review records your decision. The AI evaluation above is never changed; a reassessment
        is a new, separate evaluation.
      </p>
      {loadError ? (
        <div className="space-y-1">
          <FailureNote failure={loadError} label="Review history could not be loaded" />
          <Button onClick={() => setVersion((v) => v + 1)}>Retry loading reviews</Button>
        </div>
      ) : !history ? (
        <p role="status" className="text-xs text-stone-500">
          Loading review history…
        </p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {allowed.includes("accepted") ? (
              <Button disabled={busy} onClick={() => void act("accepted")}>
                {pending === "accepted" ? "Accepting…" : "Accept evaluation"}
              </Button>
            ) : null}
            {allowed.includes("challenged") ? (
              <Button
                disabled={busy}
                aria-expanded={challenging}
                onClick={() => setChallenging(!challenging)}
              >
                {history.review_state === "challenged"
                  ? "Add to challenge"
                  : "Challenge evaluation"}
              </Button>
            ) : null}
            {allowed.includes("dismissed") ? (
              <Button disabled={busy} onClick={() => void act("dismissed")}>
                {pending === "dismissed" ? "Dismissing…" : "Dismiss evaluation"}
              </Button>
            ) : null}
            {!allowed.length ? (
              <span className="text-xs text-stone-500">No review action is available.</span>
            ) : null}
          </div>
          {challenging && allowed.includes("challenged") ? (
            <form
              className="space-y-2 rounded-lg bg-white p-3 ring-1 ring-stone-200"
              onSubmit={(e) => {
                e.preventDefault();
                void act("challenged");
              }}
            >
              <label className="block text-xs text-stone-600">
                <span className="block font-medium">Why do you disagree? (overall)</span>
                <textarea
                  value={draft.comment}
                  maxLength={MAX_COMMENT}
                  disabled={busy}
                  rows={3}
                  onChange={(e) => updateDraft({ ...draft, comment: e.target.value })}
                  className="mt-1 w-full rounded border border-stone-300 px-2 py-1 text-sm"
                />
              </label>
              {items.length ? (
                <details className="text-xs text-stone-600">
                  <summary className="cursor-pointer font-medium">
                    Challenge specific questions or parts
                  </summary>
                  <div className="mt-2 space-y-2">
                    {items.map((item) => (
                      <label key={item.key} className="block">
                        <span className="block">
                          {item.key}
                          {item.marks ? ` (${item.marks})` : ""}
                        </span>
                        <textarea
                          value={draft.items[item.key] ?? ""}
                          maxLength={MAX_COMMENT}
                          disabled={busy}
                          rows={2}
                          aria-label={`Argument for ${item.key}`}
                          onChange={(e) =>
                            updateDraft({
                              ...draft,
                              items: { ...draft.items, [item.key]: e.target.value },
                            })
                          }
                          className="mt-0.5 w-full rounded border border-stone-300 px-2 py-1 text-sm"
                        />
                      </label>
                    ))}
                  </div>
                </details>
              ) : null}
              <p className="text-xs text-stone-500">
                A challenge records your argument. To have it graded again, request a reassessment
                below.
              </p>
              <Button type="submit" disabled={busy}>
                {pending === "challenged" ? "Sending challenge…" : "Send challenge"}
              </Button>
            </form>
          ) : null}
          {success ? (
            <p role="status" className="text-xs text-emerald-800">
              {success}
            </p>
          ) : null}
          {failure ? <FailureNote failure={failure} label="Review not recorded" /> : null}
          {history.reviews.length ? (
            <div>
              <p className="text-xs font-medium text-stone-600">Review history</p>
              <ol className="mt-1 space-y-1">
                {history.reviews.map((r) => (
                  <li key={r.id} className="text-xs break-words text-stone-600">
                    {new Date(r.created_at).toLocaleString()}: {reviewLabel(r.previous_state)} →{" "}
                    <span className="font-medium text-stone-800">{reviewLabel(r.action)}</span>
                    {r.comment ? ` — “${r.comment}”` : ""}
                    {r.item_challenges.length ? (
                      <ul className="list-disc pl-5">
                        {r.item_challenges.map((c) => (
                          <li key={c.item_key}>
                            {c.item_key}: {c.argument}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </li>
                ))}
              </ol>
            </div>
          ) : (
            <p className="text-xs text-stone-500">Not reviewed yet.</p>
          )}
        </>
      )}
    </section>
  );
}
