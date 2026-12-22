"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import type { Resource } from "@/lib/api/courses";
import { evaluate, evaluations, evaluationDetail, studyError, type Evaluation } from "@/lib/api/study";

const disclaimer = "AI-assisted evaluation. Not an official grade.";
function Detail({ value }: { value: unknown }) {
  if (value == null) return null;
  if (Array.isArray(value)) return <ul className="list-disc pl-4">{value.map((item, i) => <li key={i}><Detail value={item} /></li>)}</ul>;
  if (typeof value === "object") return <dl className="space-y-1 border-l pl-2">{Object.entries(value).map(([key, item]) => <div key={key}><dt className="font-medium">{key.replaceAll("_", " ")}</dt><dd><Detail value={item} /></dd></div>)}</dl>;
  return <span className="whitespace-pre-wrap">{String(value)}</span>;
}
export function EvaluationPanel({ submissionId, resources, disabled }: { submissionId: string; resources: Resource[]; disabled?: boolean }) {
  const [history, setHistory] = useState<Evaluation[] | null>(null);
  const [result, setResult] = useState<Evaluation | null>(null);
  const [structure, setStructure] = useState("");
  const [rubric, setRubric] = useState("");
  const [solution, setSolution] = useState("");
  const [supersedes, setSupersedes] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  async function run(action: () => Promise<void>) {
    if (lock.current || disabled) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try { await action(); } catch (e) { setError(studyError(e)); } finally { lock.current = false; setBusy(false); }
  }
  async function load() {
    const data = await evaluations(submissionId);
    if (!Array.isArray(data.evaluations)) throw new Error("Invalid evaluation history response");
    setHistory(data.evaluations);
  }
  return <section className="min-w-0 space-y-2 rounded border p-3 text-sm">
    <h3 className="font-medium">AI evaluation</h3><p>{disclaimer}</p>
    <p>Without question structure, evaluation uses the whole submission as one item (or reuses the previous structure on reassessment). Feedback may be provisional.</p>
    <label className="block">Question structure (optional JSON array)<textarea className="block w-full rounded border p-2" rows={4} value={structure} disabled={busy || disabled} onChange={(e) => setStructure(e.target.value)} placeholder={'[{"key":"1","parts":[{"key":"a","prompt":"Question text","max_marks":2}]}]'} /></label>
    <label className="block">Official rubric<select aria-label="Official rubric" className="block w-full min-w-0 rounded border p-2" value={rubric} disabled={busy || disabled} onChange={(e) => setRubric(e.target.value)}><option value="">No rubric selected</option>{resources.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}</select></label>
    <label className="block">Official solution<select aria-label="Official solution" className="block w-full min-w-0 rounded border p-2" value={solution} disabled={busy || disabled} onChange={(e) => setSolution(e.target.value)}><option value="">No solution selected</option>{resources.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}</select></label>
    <label className="block">Reassess previous evaluation<select aria-label="Reassess previous evaluation" className="block w-full min-w-0 rounded border p-2" value={supersedes} disabled={busy || disabled} onChange={(e) => setSupersedes(e.target.value)}><option value="">New evaluation</option>{history?.map((h) => <option key={h.id} value={h.id}>{h.created_at} · {h.state}</option>)}</select></label>
    {supersedes && <label className="block">Reassessment reason<textarea className="block w-full rounded border p-2" maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} disabled={busy || disabled} /></label>}
    <div className="flex flex-wrap gap-2"><Button disabled={busy || disabled} onClick={() => void run(load)}>Load evaluation history</Button><Button disabled={busy || disabled} onClick={() => void run(async () => {
      const questions: unknown = structure.trim() ? JSON.parse(structure) : undefined;
      if (questions !== undefined && (!Array.isArray(questions) || !questions.length)) throw new Error("Enter a nonempty question array or leave it blank.");
      try { setResult(await evaluate(submissionId, { questions, rubric_resource_id: rubric || undefined, solution_resource_id: solution || undefined, supersedes_evaluation_id: supersedes || undefined, reassessment_reason: supersedes ? reason : undefined })); } finally { await load(); }
    })}>{supersedes ? "Reassess" : "Generate evaluation"}</Button></div>
    {history?.length === 0 && <p>No evaluations yet.</p>}
    {history?.map((h) => <div key={h.id} className="border-t pt-2"><p>{h.created_at} · {h.state} · {h.mode} · {h.provider}/{h.model}</p><Detail value={h.error} /><Button disabled={busy || disabled} onClick={() => void run(async () => setResult(await evaluationDetail(h.id)))}>View evaluation {h.id}</Button></div>)}
    {result && <div aria-live="polite" className="space-y-2 border-t pt-2"><p>{disclaimer}</p><p>{result.state} · {result.mode} · {result.provisional ? "Provisional" : "Not provisional"}</p><Detail value={result} /></div>}
    {busy && <p role="status">Loading evaluation…</p>}{error && <p role="alert" className="text-red-700">{error}</p>}
  </section>;
}
