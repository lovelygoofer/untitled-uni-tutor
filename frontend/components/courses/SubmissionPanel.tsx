"use client";

import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/Button";
import { errorMessage } from "@/lib/api/client";
import {
  addTypedAnswer,
  discardSubmissionDraft,
  formatBytes,
  getSubmissionText,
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
import { canSubmitAttempt, readWriting, saveWriting, submitLoadedAttempt } from "@/lib/submission-drafts.mjs";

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
        <span className="font-medium text-stone-800">{file.original_filename}</span>
        <span className="text-xs text-stone-500">
          {formatBytes(file.size_bytes)} ·{" "}
          {EXTRACTION_LABEL[file.extraction_status] ?? file.extraction_status}
        </span>
        {file.extraction_id ? (
          <button type="button" className="text-xs text-stone-500 underline" disabled={textLoading} onClick={showText}>
            Show text
          </button>
        ) : null}
        {["interrupted", "failed"].includes(file.extraction_status) ? (
          <button
            type="button"
            className="text-xs text-stone-700 underline"
            disabled={disabled}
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
            onClick={() => onRemove(file.id)}
          >
            Remove
          </button>
        ) : null}
      </div>
      {textLoading ? <p role="status">Loading extracted text…</p> : null}
      {textError ? <p role="alert">{textError}</p> : null}
      {text ? (
        <pre className="mt-1 max-h-48 overflow-auto rounded bg-white p-2 text-xs whitespace-pre-wrap text-stone-700 ring-1 ring-stone-200">
          {text}
        </pre>
      ) : null}
    </li>
  );
}

export function SubmissionPanel({
  assignmentId,
  onSubmitted,
  disabled = false,
  onBusyChange,
}: {
  assignmentId: string;
  onSubmitted: () => Promise<void>;
  disabled?: boolean;
  onBusyChange?: (busy: boolean) => void;
}) {
  const [submissions, setSubmissions] = useState<Submission[] | null>(null);
  const [typed, setTyped] = useState("");
  const [writingReady, setWritingReady] = useState(false);
  const [writingError, setWritingError] = useState<string | null>(null);
  const [pollAgain, setPollAgain] = useState(false);

  useEffect(() => {
    try {
      setTyped(readWriting(window.sessionStorage, assignmentId));
      setWritingReady(true);
    } catch (e) {
      setWritingError(errorMessage(e));
    }
  }, [assignmentId]);

  function changeWriting(value: string) {
    try {
      saveWriting(window.sessionStorage, assignmentId, value);
      setTyped(value);
      setWritingError(null);
    } catch (e) {
      setWritingError(errorMessage(e));
    }
  }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const gate = useMemo(() => createMutationGate(), []);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (busy) return;
    let cancelled = false;
    listSubmissions(assignmentId)
      .then((r) => {
        if (!cancelled) {
          setSubmissions(r.submissions);
          setLoadError(null);
          setPollAgain(r.submissions.some((s) => s.files.some((f) => f.extraction_status === "pending")));
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setSubmissions(null);
          setLoadError(errorMessage(e));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [assignmentId, reloadKey, busy]);

  // Text extraction runs in the background; check again until it has finished.
  useEffect(() => {
    if (!pollAgain || busy) return;
    const timer = setTimeout(() => setReloadKey((k) => k + 1), 1500);
    return () => clearTimeout(timer);
  }, [pollAgain, submissions, busy, reloadKey, loadError]);

  const draft = submissions?.find((s) => s.status === "draft") ?? null;
  const past = submissions?.filter((s) => s.status !== "draft") ?? [];

  async function run(fn: () => Promise<unknown>) {
    if (disabled || !writingReady || submissions === null || gate.isBusy()) return;
    setBusy(true);
    onBusyChange?.(true);
    setError(null);
    try {
      // Invalidate the old draft immediately. The read effect reloads when busy clears.
      setSubmissions(null);
      await gate.run(fn);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setReloadKey((k) => k + 1);
      setBusy(false);
      onBusyChange?.(false);
    }
  }

  async function ensureDraft(): Promise<Submission> {
    return draft ?? (await openDraft(assignmentId));
  }

  function onFiles(files: FileList | null) {
    if (!files?.length) return;
    const list = [...files];
    void run(async () => {
      const d = await ensureDraft();
      for (const file of list) await uploadSubmissionFile(d.id, file);
    });
  }

  return (
    <div className="mt-3 rounded-lg bg-stone-50 p-3">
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
              disabled={busy || disabled}
              onRemove={(id) => void run(() => removeSubmissionFile(id))}
              onRetry={(id) => void run(() => retrySubmissionExtraction(id))}
            />
          ))}
        </ul>
      ) : null}
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <label className="cursor-pointer text-xs font-medium text-stone-700 underline">
          Add files (PDF, Word, images, text)
          <input
            type="file"
            multiple
            className="sr-only"
            disabled={busy || disabled || !writingReady || submissions === null}
            onChange={(e) => {
              onFiles(e.target.files);
              e.target.value = "";
            }}
          />
        </label>
      </div>
      <label className="mt-2 block text-xs text-stone-600">
        <span className="block">Or type your answer (Markdown, LaTeX allowed)</span>
        <textarea
          disabled={busy || disabled || !writingReady || submissions === null}
          value={typed}
          onChange={(e) => changeWriting(e.target.value)}
          rows={3}
          className="mt-1 w-full rounded border border-stone-300 bg-white px-2 py-1 font-mono text-xs"
        />
      </label>
      <div className="mt-2 flex flex-wrap gap-2">
        <Button
          disabled={busy || disabled || !writingReady || submissions === null || !typed.trim()}
          onClick={() =>
            void run(async () => {
              const d = await ensureDraft();
              await addTypedAnswer(d.id, typed);
              changeWriting("");
            })
          }
        >
          Add typed answer
        </Button>
        {draft ? (
          <Button
            disabled={busy || disabled || !writingReady || !canSubmitAttempt(draft, typed)}
            onClick={() =>
              void run(async () => {
                await submitLoadedAttempt(draft, typed, submitSubmission, onSubmitted);
              })
            }
          >
            Submit attempt {draft.attempt_number}
          </Button>
        ) : null}
        {busy ? <span className="text-xs text-stone-500">Working…</span> : null}
      </div>
      {typed.trim() ? (
        <div role="status" className="text-xs text-stone-700">
          Unadded answer: add it before submitting, or explicitly discard it. Writing is kept in this browser tab across reloads.
          <Button disabled={busy || disabled} onClick={() => {
            if (window.confirm("Discard the unadded typed answer?")) changeWriting("");
          }}>Discard unadded answer</Button>
        </div>
      ) : null}
      {writingError ? <p role="alert">Writing storage unavailable: {writingError}</p> : null}
      {draft ? (
        <Button disabled={busy || disabled || !writingReady || Boolean(typed.trim())} onClick={() => {
          if (window.confirm("Discard this draft and its attached files? Submitted attempts are not affected.")) {
            void run(() => discardSubmissionDraft(draft.id));
          }
        }}>Discard draft</Button>
      ) : null}
      <Button disabled={busy || disabled} onClick={() => setReloadKey((k) => k + 1)}>Refresh submissions and extraction</Button>
      {submissions === null && !loadError && !busy ? <p role="status">Loading submissions…</p> : null}
      {loadError ? (
        <>
          {" "}
          <p role="alert">{loadError}</p>
          <Button disabled={busy} onClick={() => setReloadKey((k) => k + 1)}>
            Reload submissions
          </Button>
        </>
      ) : null}
      {error ? <p className="mt-2 text-xs text-red-700">{error}</p> : null}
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
                    onRetry={(id) => void run(() => retrySubmissionExtraction(id))}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
