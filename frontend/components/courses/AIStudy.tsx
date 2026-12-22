"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { ResourceAccess } from "@/components/courses/ResourceAccess";
import type { Resource } from "@/lib/api/courses";
import { askCourse, generateSummary, summaries, studyError, type Answer, type Summary } from "@/lib/api/study";

export function AIStudy({ courseId, resources }: { courseId: string; resources: Resource[] }) {
  const [resource, setResource] = useState("");
  const [history, setHistory] = useState<Summary[] | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  async function run(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(studyError(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function load() {
    const result = await summaries(courseId, resource);
    if (!Array.isArray(result.summaries)) throw new Error("Invalid summary history response");
    setHistory(result.summaries);
  }
  return (
    <section className="min-w-0 space-y-3 rounded border border-stone-200 p-3">
      <h2 className="font-medium">AI study tools</h2>
      <p className="text-xs text-stone-600">Requests use the configured backend AI provider and its external AI consent settings.</p>
      <label className="block">
        Resource for summary
        <select aria-label="Resource for summary" className="block w-full min-w-0 rounded border p-2" disabled={busy} value={resource} onChange={(e) => { setResource(e.target.value); setHistory(null); }}>
          <option value="">Choose resource</option>
          {resources.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
        </select>
      </label>
      <div className="flex flex-wrap gap-2">
        <Button disabled={!resource || busy} onClick={() => void run(load)}>View summary history</Button>
        <Button disabled={!resource || busy} onClick={() => void run(async () => { await generateSummary(courseId, resource); await load(); })}>Generate summary</Button>
      </div>
      {history?.length === 0 && <p>No summaries yet.</p>}
      {history?.map((s) => <details key={s.id} className="border-t py-2"><summary>{s.created_at} · {s.provider}/{s.model} {s.is_latest ? "(latest)" : ""}</summary><p>Extraction: {s.source.extraction_status}{s.source.partial ? " (partial)" : ""}</p><p className="whitespace-pre-wrap">{s.text}</p></details>)}
      <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void run(async () => { setAnswer(null); const result = await askCourse(courseId, question.trim()); if (!Array.isArray(result.sources) || !["answered", "insufficient_evidence"].includes(result.status)) throw new Error("Invalid question response"); setAnswer(result); }); }}>
        <label className="block">Ask this course<textarea className="block w-full rounded border p-2" value={question} maxLength={2000} disabled={busy} onChange={(e) => setQuestion(e.target.value)} /></label>
        <button className="rounded border px-3 py-2" disabled={busy || !question.trim()}>Ask question</button>
      </form>
      {answer && <div className="space-y-2" aria-live="polite">{answer.status === "insufficient_evidence" ? <p>Insufficient evidence in course materials: {answer.reason}</p> : <p className="whitespace-pre-wrap">{answer.answer}</p>}{answer.sources.map((s) => { const r = resources.find((r) => r.id === s.resource_id); return <div key={s.id} className="border-t pt-2"><p>{s.id}: {s.resource_title} · {s.location?.label}</p>{r && <ResourceAccess resource={r} label="Open source" />}<p>{s.excerpt}</p></div>; })}{answer.removed_citations > 0 && <p>Invalid citations removed: {answer.removed_citations}</p>}</div>}
      {busy && <p role="status">Working with AI…</p>}
      {error && <p role="alert" className="text-red-700">{error}</p>}
    </section>
  );
}
