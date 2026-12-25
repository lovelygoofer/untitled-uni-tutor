"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { AssignmentEvaluations } from "@/components/evaluations/AssignmentEvaluations";
import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { useKeepFocus } from "@/components/ui/useKeepFocus";
import { errorMessage } from "@/lib/api/client";
import {
  addTypedAnswer,
  discardSubmissionDraft,
  formatBytes,
  getSubmissionText,
  getUploadLimits,
  listSubmissions,
  openDraft,
  removeSubmissionFile,
  retrySubmissionExtraction,
  submitSubmission,
  uploadSubmissionFile,
  type Submission,
  type SubmissionFile,
} from "@/lib/api/courses";

import { createMutationGate } from "@/lib/assignments.mjs";
import { uploadLimitText, uploadProblem, type UploadLimits } from "@/lib/uploads.mjs";
import {
  canSubmitAttempt,
  initializeWriting,
  writeEditor,
  submitLoadedAttempt,
  pollDelay,
  discardAndReload,
} from "@/lib/submission-drafts.mjs";

const EXTRACTION_LABEL: Record<string, string> = {
  pending: "reading text…",
  succeeded: "text extracted",
  partial: "text partly extracted",
  needs_ocr: "image or scan: no text yet (OCR not available)",
  empty: "no text found",
  unsupported: "text extraction not supported for this type yet",
  failed: "text extraction failed",
  interrupted: "text extraction was interrupted when the app stopped",
  rejected: "file could not be read safely",
  not_requested: "stored",
};

function FileRow({
  file,
  editable,
  disabled,
  onRemove,
  onRetry,
}: {
  file: SubmissionFile;
  editable: boolean;
  disabled: boolean;
  onRemove: (id: string) => void;
  onRetry: (id: string) => void;
}) {
  const [text, setText] = useState<string | null>(null);
  const [textError, setTextError] = useState<string | null>(null);
  const [textLoading, setTextLoading] = useState(false);

  async function showText() {
    setTextLoading(true);
    setTextError(null);
    setText(null);
    try {
      const result = await getSubmissionText(file.id);
      setText(result.blocks.map((b) => b.text).join("\n") || "(no text)");
    } catch (e) {
      setTextError(errorMessage(e));
    } finally {
      setTextLoading(false);
    }
  }

  return (
    <li className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-2.5 py-2.5">
      <Icon name="notes" className="mt-0.5 size-4.5 text-brand" />
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="max-w-full min-w-0 font-medium break-all text-ink">
            {file.original_filename}
          </span>
          <span className="text-xs text-muted">
            {formatBytes(file.size_bytes)} ·{" "}
            {EXTRACTION_LABEL[file.extraction_status] ?? file.extraction_status}
          </span>
          <span className="flex flex-wrap items-center gap-3 text-xs sm:ml-auto">
            {file.extraction_id ? (
              <button
                type="button"
                className="link"
                disabled={textLoading}
                aria-label={`Show extracted text for ${file.original_filename}`}
                onClick={showText}
              >
                Show text
              </button>
            ) : null}
            {(file.extraction_retryable ??
            ["interrupted", "failed"].includes(file.extraction_status)) ? (
              <button
                type="button"
                className="link"
                disabled={disabled}
                aria-label={`Retry extraction for ${file.original_filename}`}
                onClick={() => onRetry(file.id)}
              >
                Retry extraction
              </button>
            ) : null}
            {editable ? (
              <button
                type="button"
                className="link text-danger! hover:text-danger!"
                disabled={disabled}
                aria-label={`Remove ${file.original_filename}`}
                onClick={() => onRemove(file.id)}
              >
                Remove
              </button>
            ) : null}
          </span>
        </div>
        {file.extraction_error?.message ? (
          <p className="mt-1 text-xs text-warn">
            <span>The file is saved.</span> Reading its text:{" "}
            <span>{file.extraction_error.message}</span>
          </p>
        ) : null}
        {textLoading ? <Loading label="Loading extracted text…" /> : null}
        {textError ? (
          <Notice tone="error" role="alert" className="mt-2">
            {textError}
          </Notice>
        ) : null}
        {text ? (
          <pre
            tabIndex={0}
            className="mt-2 max-h-56 overflow-auto rounded-lg border border-line bg-sunken p-3 font-mono text-xs break-all whitespace-pre-wrap text-body"
          >
            {text}
          </pre>
        ) : null}
      </div>
    </li>
  );
}

type PanelProps = {
  assignmentId: string;
  onSubmitted: () => Promise<void>;
  disabled?: boolean;
  onBusyChange?: (busy: boolean) => void;
};

export function SubmissionPanel(props: PanelProps) {
  return <AssignmentSubmissionPanel key={props.assignmentId} {...props} />;
}

function AssignmentSubmissionPanel({
  assignmentId,
  onSubmitted,
  disabled = false,
  onBusyChange,
}: PanelProps) {
  const [submissions, setSubmissions] = useState<Submission[] | null>(null);
  // Submitted attempts as last loaded: kept while the list reloads, so the evaluation
  // panel (and any challenge being typed) is not torn down by a submission action.
  const [submitted, setSubmitted] = useState<Submission[]>([]);
  const [writing, setWriting] = useState(() =>
    initializeWriting(() => window.sessionStorage, assignmentId),
  );
  const typed = writing.text;
  const writingReady = writing.error === null;
  const [pollAgain, setPollAgain] = useState(false);
  const [reading, setReading] = useState(false);

  function changeWriting(value: string) {
    setWriting(writeEditor(() => window.sessionStorage, assignmentId, writing, value));
  }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const gate = useMemo(() => createMutationGate(), []);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [message, setMessage] = useState("");
  const panelRef = useRef<HTMLDivElement>(null);
  const rememberFocus = useKeepFocus(
    panelRef,
    busy || reading || (submissions === null && !loadError),
  );

  useEffect(() => {
    if (busy) return;
    let cancelled = false;
    Promise.resolve()
      .then(() => {
        if (!cancelled) setReading(true);
        return listSubmissions(assignmentId);
      })
      .then((r) => {
        if (!cancelled) {
          setSubmissions(r.submissions);
          setSubmitted(r.submissions.filter((s) => s.status !== "draft"));
          setLoadError(null);
          setPollAgain(
            r.submissions.some((s) => s.files.some((f) => f.extraction_status === "pending")),
          );
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setSubmissions(null);
          setLoadError(errorMessage(e));
        }
      })
      .finally(() => {
        if (!cancelled) setReading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [assignmentId, reloadKey, busy]);

  const [limits, setLimits] = useState<UploadLimits | null | undefined>(undefined);
  useEffect(() => {
    let cancelled = false;
    getUploadLimits()
      .then((value) => {
        if (!cancelled) setLimits(value);
      })
      .catch(() => {
        if (!cancelled) setLimits(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Text extraction runs in the background; check again until it has finished.
  useEffect(() => {
    const delay = pollDelay(pollAgain, busy || reading, Boolean(loadError));
    if (delay === null) return;
    const timer = setTimeout(() => setReloadKey((k) => k + 1), delay);
    return () => clearTimeout(timer);
  }, [pollAgain, submissions, busy, reading, reloadKey, loadError]);

  const draft = submissions?.find((s) => s.status === "draft") ?? null;
  /** Whether files and typed answers can be added right now. */
  const filesReady = !busy && !reading && !disabled && writingReady && submissions !== null;
  const past = submissions?.filter((s) => s.status !== "draft") ?? [];

  /** `done` is announced to screen readers once the action has succeeded. */
  async function run(fn: () => Promise<unknown>, done: string) {
    if (disabled || reading || !writingReady || submissions === null || gate.isBusy()) return;
    rememberFocus();
    setBusy(true);
    onBusyChange?.(true);
    setError(null);
    setMessage("");
    try {
      // Invalidate the old draft immediately. The read effect reloads when busy clears.
      setSubmissions(null);
      await gate.run(fn);
      setMessage(done);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setReloadKey((k) => k + 1);
      setBusy(false);
      onBusyChange?.(false);
    }
  }

  /** Whether the files fit the configured limits; says why when they do not. */
  function withinLimits(files: FileList | null): boolean {
    const problem = uploadProblem([...(files ?? [])], limits ?? null, draft?.files.length ?? 0);
    if (problem) setError(problem);
    return problem === null;
  }

  async function ensureDraft(): Promise<Submission> {
    return draft ?? (await openDraft(assignmentId));
  }

  function onFiles(files: FileList | null) {
    if (!files?.length) return;
    const list = [...files];
    void run(
      async () => {
        const d = await ensureDraft();
        for (const file of list) await uploadSubmissionFile(d.id, file);
      },
      list.length === 1 ? `Added ${list[0].name}.` : `Added ${list.length} files.`,
    );
  }

  return (
    <div
      ref={panelRef}
      role="group"
      aria-label="Submissions"
      tabIndex={-1}
      className="mt-4 max-w-full min-w-0 space-y-6 rounded-lg border border-line bg-paper p-4 sm:p-5"
    >
      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-ink">
          {draft ? `Attempt ${draft.attempt_number} (draft)` : "Submit your work"}
        </h3>
        {draft?.files.length ? (
          <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-3">
            {draft.files.map((f) => (
              <FileRow
                key={f.id}
                file={f}
                editable
                disabled={busy || reading || disabled}
                onRemove={(id) => void run(() => removeSubmissionFile(id), "File removed.")}
                onRetry={(id) =>
                  void run(() => retrySubmissionExtraction(id), "Extraction restarted.")
                }
              />
            ))}
          </ul>
        ) : null}
        <div className="grid gap-4 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <div className="flex flex-col">
            <label
              className={`flex flex-1 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed px-3 py-5 text-center text-xs font-medium transition-colors focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-brand ${filesReady ? "cursor-pointer border-edge bg-surface text-brand hover:border-brand hover:bg-brand-soft" : "cursor-not-allowed border-line bg-sunken text-muted"}`}
            >
              <Icon name="upload" className="size-5" />
              Add files (PDF, Word, images, text)
              <input
                type="file"
                multiple
                className="sr-only"
                disabled={!filesReady}
                onChange={(e) => {
                  if (withinLimits(e.target.files)) onFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </label>
            <p className="mt-1.5 text-xs text-muted">
              {limits === undefined ? "Checking upload limits…" : uploadLimitText(limits)}
            </p>
          </div>
          <div>
            <label className="block text-xs font-medium text-ink">
              <span className="block">Or type your answer (Markdown, LaTeX allowed)</span>
              <textarea
                // Not while reading: extraction is polled, and typing must not be interrupted.
                disabled={busy || disabled || !writingReady || submissions === null}
                value={typed}
                onChange={(e) => changeWriting(e.target.value)}
                rows={5}
                className="control mt-1 resize-y font-mono text-xs"
              />
            </label>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Button
                disabled={!filesReady || !typed.trim()}
                onClick={() =>
                  void run(async () => {
                    const d = await ensureDraft();
                    await addTypedAnswer(d.id, typed);
                    changeWriting("");
                  }, "Answer added.")
                }
              >
                Add typed answer
              </Button>
              {typed.trim() ? (
                <Button
                  variant="danger"
                  disabled={busy || disabled}
                  onClick={() => {
                    if (window.confirm("Discard the unadded typed answer?")) changeWriting("");
                  }}
                >
                  Discard unadded answer
                </Button>
              ) : null}
            </div>
          </div>
        </div>
        {typed.trim() ? (
          <Notice tone="warning" role="status">
            Unadded answer: add it before submitting, or explicitly discard it.{" "}
            {writingReady
              ? "Writing is kept in this browser tab across reloads."
              : "Writing could not be saved. Copy it before leaving."}
          </Notice>
        ) : null}
        {writing.error ? (
          <Notice tone="error" role="alert">
            <p>
              Writing storage unavailable: {writing.error}. Copy any visible answer before leaving.
            </p>
            <Button
              className="mt-2"
              onClick={() =>
                setWriting(
                  writing.initialized
                    ? writeEditor(() => window.sessionStorage, assignmentId, writing, typed)
                    : initializeWriting(() => window.sessionStorage, assignmentId),
                )
              }
            >
              Retry writing storage
            </Button>
          </Notice>
        ) : null}
        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
          {draft ? (
            <>
              <Button
                variant="primary"
                size="md"
                disabled={
                  busy || reading || disabled || !writingReady || !canSubmitAttempt(draft, typed)
                }
                onClick={() =>
                  void run(async () => {
                    await submitLoadedAttempt(draft, typed, submitSubmission, onSubmitted);
                  }, `Attempt ${draft.attempt_number} submitted.`)
                }
              >
                Submit attempt {draft.attempt_number}
              </Button>
              <Button
                variant="danger"
                disabled={busy || reading || disabled || !writingReady || Boolean(typed.trim())}
                onClick={() => {
                  if (
                    window.confirm(
                      "Discard this draft and its attached files? Submitted attempts are not affected.",
                    )
                  ) {
                    void run(async () => {
                      await discardAndReload(draft.id, discardSubmissionDraft, () =>
                        listSubmissions(assignmentId),
                      );
                    }, "Draft discarded.");
                  }
                }}
              >
                Discard draft
              </Button>
            </>
          ) : null}
          <span role="status" className="text-xs text-muted">
            {busy ? "Working…" : message}
          </span>
          <Button
            variant="quiet"
            className="sm:ml-auto"
            disabled={busy || disabled}
            onClick={() => setReloadKey((k) => k + 1)}
          >
            <Icon name="refresh" className="size-3.5" />
            Refresh submissions and extraction
          </Button>
        </div>
        {submissions === null && !loadError && !busy ? (
          <Loading label="Loading submissions…" />
        ) : null}
        {loadError ? (
          <Notice tone="error" role="alert">
            <p>{loadError}</p>
            <Button className="mt-2" disabled={busy} onClick={() => setReloadKey((k) => k + 1)}>
              Reload submissions
            </Button>
          </Notice>
        ) : null}
        {error ? (
          <Notice tone="error" role="alert">
            Submission action failed: {error}
          </Notice>
        ) : null}
      </section>
      {past.length ? (
        <section className="space-y-3">
          <h3 className="border-t-2 border-ink pt-2 font-serif text-lg font-semibold text-ink">
            Submitted attempts
          </h3>
          {past.map((s) => (
            <div key={s.id} className="rounded-lg border border-line bg-surface">
              <p className="border-b border-line px-3 py-2 text-xs text-muted">
                <span className="font-semibold text-ink">Attempt {s.attempt_number}</span> ·
                submitted {s.submitted_at ? new Date(s.submitted_at).toLocaleString() : ""}
              </p>
              <ul className="divide-y divide-line px-3">
                {s.files.map((f) => (
                  <FileRow
                    key={f.id}
                    file={f}
                    editable={false}
                    disabled={busy || disabled}
                    onRemove={() => undefined}
                    onRetry={(id) =>
                      void run(() => retrySubmissionExtraction(id), "Extraction restarted.")
                    }
                  />
                ))}
              </ul>
            </div>
          ))}
        </section>
      ) : null}
      {submitted.length ? (
        <AssignmentEvaluations
          assignmentId={assignmentId}
          submissions={submitted}
          disabled={disabled}
        />
      ) : null}
    </div>
  );
}
