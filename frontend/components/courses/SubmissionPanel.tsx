"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { AssignmentEvaluations } from "@/components/evaluations/AssignmentEvaluations";
import { Button } from "@/components/ui/Button";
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
    <li className="py-1.5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="max-w-full min-w-0 font-medium break-all text-stone-800">
          {file.original_filename}
        </span>
        <span className="text-xs text-stone-500">
          {formatBytes(file.size_bytes)} ·{" "}
          {EXTRACTION_LABEL[file.extraction_status] ?? file.extraction_status}
        </span>
        {file.extraction_id ? (
          <button
            type="button"
            className="text-xs text-stone-500 underline"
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
            className="text-xs text-stone-700 underline"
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
            className="text-xs text-red-700 underline"
            disabled={disabled}
            aria-label={`Remove ${file.original_filename}`}
            onClick={() => onRemove(file.id)}
          >
            Remove
          </button>
        ) : null}
      </div>
      {file.extraction_error?.message ? (
        <p className="text-xs text-amber-800">
          The file is saved. Reading its text: {file.extraction_error.message}
        </p>
      ) : null}
      {textLoading ? <p role="status">Loading extracted text…</p> : null}
      {textError ? <p role="alert">{textError}</p> : null}
      {text ? (
        <pre className="mt-1 max-h-48 overflow-auto rounded bg-white p-2 text-xs break-all whitespace-pre-wrap text-stone-700 ring-1 ring-stone-200">
          {text}
        </pre>
      ) : null}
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
      className="mt-3 max-w-full min-w-0 rounded-lg bg-stone-50 p-3"
    >
      <p className="text-xs font-semibold text-stone-700">
        {draft ? `Attempt ${draft.attempt_number} (draft)` : "Submit your work"}
      </p>
      {draft?.files.length ? (
        <ul className="mt-1 divide-y divide-stone-200">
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
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <label className="cursor-pointer rounded px-2 py-1 text-xs font-medium text-stone-700 underline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-stone-900">
          Add files (PDF, Word, images, text)
          <input
            type="file"
            multiple
            className="sr-only"
            disabled={busy || reading || disabled || !writingReady || submissions === null}
            onChange={(e) => {
              if (withinLimits(e.target.files)) onFiles(e.target.files);
              e.target.value = "";
            }}
          />
        </label>
      </div>
      <p className="text-xs text-stone-600">
        {limits === undefined ? "Checking upload limits…" : uploadLimitText(limits)}
      </p>
      <label className="mt-2 block text-xs text-stone-600">
        <span className="block">Or type your answer (Markdown, LaTeX allowed)</span>
        <textarea
          // Not while reading: extraction is polled, and typing must not be interrupted.
          disabled={busy || disabled || !writingReady || submissions === null}
          value={typed}
          onChange={(e) => changeWriting(e.target.value)}
          rows={3}
          className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 font-mono text-xs"
        />
      </label>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button
          disabled={
            busy || reading || disabled || !writingReady || submissions === null || !typed.trim()
          }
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
        {draft ? (
          <Button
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
        ) : null}
        <span role="status" className="text-xs text-stone-600">
          {busy ? "Working…" : message}
        </span>
      </div>
      {typed.trim() ? (
        <div role="status" className="text-xs text-stone-700">
          Unadded answer: add it before submitting, or explicitly discard it.{" "}
          {writingReady
            ? "Writing is kept in this browser tab across reloads."
            : "Writing could not be saved. Copy it before leaving."}
          <Button
            disabled={busy || disabled}
            onClick={() => {
              if (window.confirm("Discard the unadded typed answer?")) changeWriting("");
            }}
          >
            Discard unadded answer
          </Button>
        </div>
      ) : null}
      {writing.error ? (
        <div role="alert">
          Writing storage unavailable: {writing.error}. Copy any visible answer before leaving.
          <Button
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
        </div>
      ) : null}
      {draft ? (
        <Button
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
      ) : null}
      <Button disabled={busy || disabled} onClick={() => setReloadKey((k) => k + 1)}>
        Refresh submissions and extraction
      </Button>
      {submissions === null && !loadError && !busy ? (
        <p role="status">Loading submissions…</p>
      ) : null}
      {loadError ? (
        <>
          {" "}
          <p role="alert">{loadError}</p>
          <Button disabled={busy} onClick={() => setReloadKey((k) => k + 1)}>
            Reload submissions
          </Button>
        </>
      ) : null}
      {error ? (
        <p role="alert" className="mt-2 text-xs text-red-700">
          Submission action failed: {error}
        </p>
      ) : null}
      {past.length ? (
        <div className="mt-3 border-t border-stone-200 pt-2">
          {past.map((s) => (
            <div key={s.id} className="mt-1">
              <p className="text-xs text-stone-600">
                Attempt {s.attempt_number} · submitted{" "}
                {s.submitted_at ? new Date(s.submitted_at).toLocaleString() : ""}
              </p>
              <ul className="divide-y divide-stone-200">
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
        </div>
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
