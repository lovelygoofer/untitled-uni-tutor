"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator, type StatusTone } from "@/components/ui/StatusIndicator";
import { errorMessage } from "@/lib/api/client";
import {
  ACTIVE_RUN_STATUSES,
  cancelImport,
  categoryLabel,
  formatBytes,
  getImport,
  getInventory,
  retryImport,
  searchOcw,
  startImport,
  submitSelection,
  type EditionCandidate,
  type ImportRun,
  type Resource,
} from "@/lib/api/courses";

const POLL_MS = 1500;

const RUN_LABEL: Record<string, [StatusTone, string]> = {
  pending: ["neutral", "Queued"],
  acquiring: ["warning", "Reading course"],
  parsing: ["warning", "Saving course"],
  awaiting_selection: ["ok", "Ready for your selection"],
  downloading: ["warning", "Downloading"],
  completed: ["ok", "Completed"],
  completed_with_errors: ["warning", "Completed with errors"],
  failed: ["error", "Failed"],
  cancelled: ["neutral", "Cancelled"],
  interrupted: ["error", "Interrupted"],
};

const PHASE_LABEL: Record<string, string> = {
  queued: "Waiting to start",
  metadata: "Reading course information",
  pages: "Reading syllabus pages",
  resources: "Reading resource details",
  downloading: "Downloading files",
};

export function RunStatusPill({ status }: { status: string }) {
  const [tone, label] = RUN_LABEL[status] ?? ["neutral", status];
  return <StatusIndicator tone={tone} label={label} />;
}

function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
      {message}
    </p>
  );
}

function PrimaryButton(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-stone-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-900 disabled:cursor-not-allowed disabled:opacity-50 ${props.className ?? ""}`}
    />
  );
}

// ---------------------------------------------------------------- search

function EditionCard({
  edition,
  onChoose,
}: {
  edition: EditionCandidate;
  onChoose: (e: EditionCandidate) => void;
}) {
  return (
    <li className="rounded-lg border border-stone-200 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-stone-900">
            {edition.course_number} · {edition.title}
          </p>
          <p className="mt-0.5 text-sm text-stone-600">
            {[edition.term, edition.year].filter(Boolean).join(" ") || "Term unknown"}
            {edition.level ? ` · ${edition.level}` : ""}
            {edition.instructors.length ? ` · ${edition.instructors.join(", ")}` : ""}
          </p>
          {edition.note ? <p className="mt-1 text-xs text-amber-800">{edition.note}</p> : null}
          <a
            href={edition.source_url}
            target="_blank"
            rel="noreferrer noopener"
            className="mt-1 block truncate text-xs text-stone-500 underline"
          >
            {edition.source_url}
          </a>
        </div>
        <Button onClick={() => onChoose(edition)}>Choose this edition</Button>
      </div>
    </li>
  );
}

function SearchStep({ onChoose }: { onChoose: (e: EditionCandidate) => void }) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<EditionCandidate[] | null>(null);

  async function search(event: React.FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setResults((await searchOcw(query.trim())).candidates);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="1. Find the course" icon="courses">
      <form onSubmit={search} className="flex flex-wrap gap-2">
        <label htmlFor="ocw-query" className="sr-only">
          Course number, title or OCW address
        </label>
        <input
          id="ocw-query"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="18.01, single variable calculus, or https://ocw.mit.edu/courses/…"
          className="min-w-64 flex-1 rounded-lg border border-stone-300 px-3 py-2 text-sm focus:border-stone-500 focus:outline-none"
        />
        <PrimaryButton type="submit" disabled={busy || !query.trim()}>
          {busy ? "Searching…" : "Search"}
        </PrimaryButton>
      </form>
      {busy ? (
        <p className="mt-3 text-sm text-stone-500">
          Searching OpenCourseWare politely (one request per second); this can take up to 20 seconds
          the first time.
        </p>
      ) : null}
      <ErrorNote message={error} />
      {results && results.length === 0 ? (
        <p className="mt-4 text-sm text-stone-600">
          No course matched. Try the course number (e.g. 6.0001) or paste the course address.
        </p>
      ) : null}
      {results && results.length > 0 ? (
        <ul className="mt-4 space-y-3">
          {results.map((r) => (
            <EditionCard key={r.provider_course_uid} edition={r} onChoose={onChoose} />
          ))}
        </ul>
      ) : null}
    </Panel>
  );
}

// ---------------------------------------------------------------- confirm

function ConfirmStep({
  edition,
  onBack,
  onStarted,
}: {
  edition: EditionCandidate;
  onBack: () => void;
  onStarted: (run: ImportRun) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [fullScan, setFullScan] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      onStarted(await startImport(edition, fullScan));
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <Panel title="2. Confirm the edition" icon="courses">
      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[10rem_1fr]">
        <dt className="text-stone-500">Course</dt>
        <dd className="font-medium text-stone-900">
          {edition.course_number} · {edition.title}
        </dd>
        <dt className="text-stone-500">Term</dt>
        <dd>{[edition.term, edition.year].filter(Boolean).join(" ") || "Unknown"}</dd>
        <dt className="text-stone-500">Level</dt>
        <dd>{edition.level ?? "Unknown"}</dd>
        <dt className="text-stone-500">Instructors</dt>
        <dd>{edition.instructors.join(", ") || "Not listed"}</dd>
        <dt className="text-stone-500">Resource types</dt>
        <dd>{edition.resource_types.join(", ") || "Not listed"}</dd>
        <dt className="text-stone-500">Downloads</dt>
        <dd>{edition.download_available ? "Offered by OCW" : "Not offered: links only"}</dd>
        <dt className="text-stone-500">Licence</dt>
        <dd className="break-all">{edition.license_url ?? "Unknown"}</dd>
        <dt className="text-stone-500">Source</dt>
        <dd className="break-all">
          <a
            href={edition.source_url}
            target="_blank"
            rel="noreferrer noopener"
            className="underline"
          >
            {edition.source_url}
          </a>
        </dd>
      </dl>
      {edition.description ? (
        <p className="mt-4 text-sm leading-relaxed text-stone-600">{edition.description}</p>
      ) : null}
      {edition.note ? <p className="mt-3 text-sm text-amber-800">{edition.note}</p> : null}
      <label className="mt-4 flex items-start gap-2 text-sm text-stone-700">
        <input
          type="checkbox"
          checked={fullScan}
          onChange={(e) => setFullScan(e.target.checked)}
          className="mt-0.5"
        />
        <span>
          Full scan: also fetch details of resources no page links to (video captions, transcripts).
          Large courses can take 30–40 minutes.
        </span>
      </label>
      <p className="mt-4 text-sm text-stone-600">
        Nothing is saved until you confirm. Reading the course takes a few minutes; you choose what
        to download afterwards.
      </p>
      <ErrorNote message={error} />
      <div className="mt-5 flex gap-2">
        <PrimaryButton onClick={confirm} disabled={busy}>
          {busy ? "Starting…" : "Confirm and read course"}
        </PrimaryButton>
        <Button onClick={onBack} disabled={busy}>
          Back to results
        </Button>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- progress

function ProgressPanel({ run, onChange }: { run: ImportRun; onChange: (r: ImportRun) => void }) {
  const [error, setError] = useState<string | null>(null);
  const { phase = "queued", done = 0, total = 0 } = run.progress;
  const percent = total > 0 ? Math.round((done / total) * 100) : null;
  const active = ACTIVE_RUN_STATUSES.includes(run.status);

  async function act(fn: (id: string) => Promise<ImportRun>) {
    setError(null);
    try {
      onChange(await fn(run.id));
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <Panel title="Import progress" icon="refresh" action={<RunStatusPill status={run.status} />}>
      {active ? (
        <>
          <p className="text-sm text-stone-700">
            {PHASE_LABEL[phase] ?? phase}
            {total > 0 ? ` (${done} of ${total})` : "…"}
          </p>
          <div
            className="mt-3 h-2 overflow-hidden rounded-full bg-stone-100"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent ?? undefined}
          >
            <div
              className="h-full bg-stone-800 transition-all"
              style={{ width: `${percent ?? 5}%` }}
            />
          </div>
          <p className="mt-3 text-xs text-stone-500">
            OpenCourseWare is read at one request per second. You can leave this page; the import
            keeps running while the app is open.
          </p>
        </>
      ) : null}
      {run.error ? <ErrorNote message={run.error} /> : null}
      {run.status === "cancelled" && run.report.downloads?.remaining ? (
        <p className="mt-3 text-sm text-stone-600">
          {run.report.downloads.remaining} selected download
          {run.report.downloads.remaining === 1 ? " was" : "s were"} not started. Retry / resume
          continues with them.
        </p>
      ) : null}
      <ErrorNote message={error} />
      <div className="mt-4 flex gap-2">
        {active ? <Button onClick={() => act(cancelImport)}>Cancel</Button> : null}
        {["failed", "interrupted", "cancelled", "completed_with_errors"].includes(run.status) ? (
          <Button onClick={() => act(retryImport)}>
            {run.status === "completed_with_errors" ? "Retry failed downloads" : "Retry / resume"}
          </Button>
        ) : null}
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- inventory

function RightsLabel({ resource }: { resource: Resource }) {
  if (resource.rights_class === "open_license") {
    return <span>{resource.license_name ?? "Open licence"}</span>;
  }
  if (resource.rights_class === "restricted") return <span>All rights reserved</span>;
  return <span>Unknown licence</span>;
}

function InventoryStep({
  run,
  onSubmitted,
}: {
  run: ImportRun;
  onSubmitted: (r: ImportRun) => void;
}) {
  const [resources, setResources] = useState<Resource[] | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showLinks, setShowLinks] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getInventory(run.id)
      .then((inv) => {
        if (cancelled) return;
        setResources(inv.resources);
        setSelected(
          new Set(
            inv.resources
              .filter((r) => r.proposed_action === "download" && r.download_status === "selected")
              .map((r) => r.id),
          ),
        );
      })
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [run.id]);

  const groups = useMemo(() => {
    const map = new Map<string, Resource[]>();
    for (const r of resources ?? []) {
      if (!showLinks && r.proposed_action === "link") continue;
      const list = map.get(r.category) ?? [];
      list.push(r);
      map.set(r.category, list);
    }
    return [...map.entries()].sort((a, b) =>
      categoryLabel(a[0]).localeCompare(categoryLabel(b[0])),
    );
  }, [resources, showLinks]);

  const counts = useMemo(() => {
    const c = { download: 0, link: 0, downloaded: 0 };
    for (const r of resources ?? []) c[r.proposed_action ?? "link"] += 1;
    return c;
  }, [resources]);

  const selectedBytes = (resources ?? [])
    .filter((r) => selected.has(r.id))
    .reduce((sum, r) => sum + (r.expected_size_bytes ?? 0), 0);

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleGroup(items: Resource[], on: boolean) {
    setSelected((prev) => {
      const next = new Set(prev);
      for (const r of items) {
        if (r.proposed_action !== "download") continue;
        if (on) next.add(r.id);
        else next.delete(r.id);
      }
      return next;
    });
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      onSubmitted(await submitSelection(run.id, [...selected]));
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <Panel title="3. Choose what to download" icon="resources">
      {run.report.warnings?.length ? (
        <ul className="mb-4 space-y-1 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          {run.report.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      ) : null}
      {resources === null && !error ? (
        <p className="text-sm text-stone-500">Loading inventory…</p>
      ) : null}
      {resources ? (
        <>
          <p className="text-sm text-stone-700">
            {resources.length} resources found: {counts.download} can be downloaded, {counts.link}{" "}
            stay as links (restricted, unknown licence, videos or not files)
            {counts.downloaded ? `, ${counts.downloaded} already downloaded` : ""}.
          </p>
          <label className="mt-3 flex items-center gap-2 text-sm text-stone-600">
            <input
              type="checkbox"
              checked={showLinks}
              onChange={(e) => setShowLinks(e.target.checked)}
            />
            Show link-only resources
          </label>
          <div className="mt-4 space-y-5">
            {groups.map(([category, items]) => {
              const downloadable = items.filter((r) => r.proposed_action === "download");
              const allOn =
                downloadable.length > 0 && downloadable.every((r) => selected.has(r.id));
              return (
                <section key={category}>
                  <div className="flex items-center justify-between border-b border-stone-200 pb-1">
                    <h3 className="text-sm font-semibold text-stone-800">
                      {categoryLabel(category)}{" "}
                      <span className="font-normal text-stone-500">({items.length})</span>
                    </h3>
                    {downloadable.length ? (
                      <button
                        type="button"
                        className="text-xs text-stone-600 underline"
                        onClick={() => toggleGroup(items, !allOn)}
                      >
                        {allOn ? "Select none" : "Select all"}
                      </button>
                    ) : null}
                  </div>
                  <ul className="divide-y divide-stone-100">
                    {items.map((r) => (
                      <li key={r.id} className="flex items-start gap-3 py-2 text-sm">
                        <input
                          type="checkbox"
                          aria-label={`Download ${r.title}`}
                          className="mt-1"
                          disabled={r.proposed_action !== "download"}
                          checked={selected.has(r.id) || r.proposed_action === "downloaded"}
                          onChange={() => toggle(r.id)}
                        />
                        <div className="min-w-0 flex-1">
                          <a
                            href={r.original_url ?? "#"}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="font-medium text-stone-900 hover:underline"
                          >
                            {r.title}
                          </a>
                          <p className="text-xs text-stone-500">
                            {r.kind}
                            {r.expected_size_bytes
                              ? ` · ${formatBytes(r.expected_size_bytes)}`
                              : ""}
                            {" · "}
                            <RightsLabel resource={r} />
                            {r.rights_source === "course_fallback" ? " (course licence)" : ""}
                            {r.proposed_action === "downloaded" ? " · already downloaded" : ""}
                            {r.proposal_reason ? ` · ${r.proposal_reason}` : ""}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
          <div className="sticky bottom-0 mt-5 flex flex-wrap items-center gap-3 border-t border-stone-200 bg-white pt-4">
            <PrimaryButton onClick={submit} disabled={busy}>
              {busy
                ? "Starting downloads…"
                : selected.size
                  ? `Download ${selected.size} file${selected.size === 1 ? "" : "s"}`
                  : "Finish without downloading"}
            </PrimaryButton>
            <span className="text-xs text-stone-500">
              {selected.size ? `about ${formatBytes(selectedBytes)}` : "Everything stays as links."}
            </span>
          </div>
        </>
      ) : null}
      <ErrorNote message={error} />
    </Panel>
  );
}

// ---------------------------------------------------------------- report

function ReportPanel({ run }: { run: ImportRun }) {
  const d = run.report.downloads ?? {};
  const problems = (run.report.items ?? []).filter((i) => i.status !== "downloaded");
  const rows: [string, number | undefined][] = [
    ["Downloaded", d.downloaded],
    ["Already downloaded", d.already_downloaded],
    ["Skipped (not selected)", d.skipped],
    ["Kept as links", d.link_only],
    ["Downloaded but text not extractable", d.unsupported],
    ["Unavailable at source", d.unavailable],
    ["Failed", d.failed],
  ];
  return (
    <Panel title="Import report" icon="resources" action={<RunStatusPill status={run.status} />}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-[16rem_auto]">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-stone-600">{label}</dt>
            <dd className="font-medium text-stone-900">{value ?? 0}</dd>
          </div>
        ))}
      </dl>
      {problems.length ? (
        <>
          <h3 className="mt-5 text-sm font-semibold text-stone-800">Problems</h3>
          <ul className="mt-2 space-y-1 text-sm">
            {problems.map((p) => (
              <li key={p.resource_id}>
                <span className="font-medium">{p.title}</span>:{" "}
                <span className="text-stone-600">
                  {p.status}
                  {p.reason ? ` (${p.reason})` : ""}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {run.course_id ? (
        <Link
          href={`/courses/${run.course_id}`}
          className="mt-5 inline-flex rounded-lg bg-stone-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-stone-700"
        >
          Open the course
        </Link>
      ) : null}
    </Panel>
  );
}

// ---------------------------------------------------------------- wizard

export function ImportWizard() {
  const router = useRouter();
  const params = useSearchParams();
  const runParam = params.get("run");
  const [edition, setEdition] = useState<EditionCandidate | null>(null);
  const [run, setRun] = useState<ImportRun | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const showRun = useCallback(
    (next: ImportRun) => {
      setRun(next);
      if (next.id !== runParam) router.replace(`/courses/import?run=${next.id}`);
    },
    [router, runParam],
  );

  // Load the run named in the address (e.g. after a page reload).
  useEffect(() => {
    if (!runParam || run?.id === runParam) return;
    getImport(runParam)
      .then(setRun)
      .catch((e) => setLoadError(errorMessage(e)));
  }, [runParam, run?.id]);

  // Poll while the worker is busy.
  const status = run?.status;
  const runId = run?.id;
  useEffect(() => {
    if (!runId || !status || !ACTIVE_RUN_STATUSES.includes(status)) return;
    const controller = new AbortController();
    const timer = setInterval(() => {
      getImport(runId, controller.signal)
        .then(setRun)
        .catch(() => undefined);
    }, POLL_MS);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [runId, status]);

  if (loadError) return <ErrorNote message={loadError} />;

  if (run) {
    return (
      <div className="space-y-6">
        {run.status === "awaiting_selection" ? (
          <InventoryStep run={run} onSubmitted={showRun} />
        ) : ["completed", "completed_with_errors"].includes(run.status) && run.report.downloads ? (
          <>
            <ReportPanel run={run} />
            {run.status === "completed_with_errors" ? (
              <ProgressPanel run={run} onChange={showRun} />
            ) : null}
          </>
        ) : (
          <ProgressPanel run={run} onChange={showRun} />
        )}
      </div>
    );
  }

  return edition ? (
    <ConfirmStep edition={edition} onBack={() => setEdition(null)} onStarted={showRun} />
  ) : (
    <SearchStep onChoose={setEdition} />
  );
}
