"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { splitRemoved } from "@/lib/workspace.mjs";
import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { Button, buttonClass } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
import { ResourceTypeIcon } from "@/components/ui/ResourceTypeIcon";
import { useOnline } from "@/components/layout/Connectivity";
import { OFFLINE_IMPORT } from "@/lib/connectivity.mjs";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator, type StatusTone } from "@/components/ui/StatusIndicator";
import { errorMessage } from "@/lib/api/client";
import {
  createActionLock,
  etaLabel,
  createPollConnection,
  createRequestTracker,
  isNotFound,
  matchLabel,
  searchResultsFor,
} from "@/lib/import-recovery.mjs";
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

import { safeSourceUrl } from "@/lib/workspace.mjs";

const POLL_MS = 1500;

const RUN_LABEL: Record<string, [StatusTone, string]> = {
  pending: ["neutral", "Queued"],
  queued: ["neutral", "Queued"],
  cancelling: ["warning", "Cancelling"],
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

export const PHASE_LABEL: Record<string, string> = {
  queued: "Waiting to start",
  metadata: "Reading course information",
  parsing: "Saving course metadata",
  pages: "Reading syllabus pages",
  resources: "Reading resource details",
  downloading: "Downloading files",
  processing: "Processing saved resource",
};

export function RunStatusPill({ status }: { status: string }) {
  const [tone, label] = RUN_LABEL[status] ?? ["neutral", status];
  return <StatusIndicator tone={tone} label={label} />;
}

function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <Notice tone="error" role="alert" className="mt-3">
      {message}
    </Notice>
  );
}

// ---------------------------------------------------------------- steps

const STEPS = ["Find course", "Confirm edition", "Read course", "Choose files", "Download"];

/** Where in the import the page is. A stopped run stays at the step it stopped in. */
function currentStep(run: ImportRun | null, edition: EditionCandidate | null): number {
  if (!run) return edition ? 1 : 0;
  if (run.status === "awaiting_selection") return 3;
  if (
    run.report.downloads ||
    run.status === "downloading" ||
    run.progress.queue_phase === "download"
  )
    return 4;
  return run.progress.phase === "downloading" ? 4 : 2;
}

function Steps({ current }: { current: number }) {
  return (
    <ol aria-label="Import steps" className="mb-7 grid grid-cols-5 gap-1.5 sm:gap-3">
      {STEPS.map((step, i) => (
        <li
          key={step}
          aria-current={i === current ? "step" : undefined}
          className={`border-t-4 pt-1.5 text-2xs leading-tight sm:text-xs ${i < current ? "border-brand text-brand" : i === current ? "border-mark font-semibold text-ink" : "border-line text-muted"}`}
        >
          <span className="block tabular-nums sm:inline">{i + 1}</span>{" "}
          <span className={i === current ? "" : "max-sm:sr-only"}>{step}</span>
          {i < current ? <span className="sr-only"> (done)</span> : null}
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------- search

function EditionCard({
  edition,
  query,
  onChoose,
}: {
  edition: EditionCandidate;
  query: string;
  onChoose: (e: EditionCandidate) => void;
}) {
  return (
    <li className="grid items-start gap-x-6 gap-y-3 py-5 sm:grid-cols-[minmax(0,1fr)_auto]">
      <div className="min-w-0">
        <p className="flex flex-wrap items-baseline gap-x-3 text-xs text-muted">
          <span className="text-sm font-semibold text-brand">{edition.course_number}</span>
          <span>{[edition.term, edition.year].filter(Boolean).join(" ") || "Term unknown"}</span>
          {edition.level ? <span>{edition.level}</span> : null}
        </p>
        <p className="mt-0.5 font-serif text-xl leading-snug font-semibold text-ink">
          {edition.title}
        </p>
        {edition.instructors.length ? <p>{edition.instructors.join(", ")}</p> : null}
        <p className="mt-1.5 text-xs font-medium text-info">
          {matchLabel(edition, query)}
          {edition.extra_course_numbers?.length
            ? ` · also listed as ${edition.extra_course_numbers.join(", ")}`
            : ""}
        </p>
        {edition.note ? <p className="mt-1 text-xs text-warn">{edition.note}</p> : null}
        {safeSourceUrl(edition.source_url) ? (
          <a
            href={safeSourceUrl(edition.source_url)!}
            target="_blank"
            rel="noreferrer noopener"
            className="mt-1 block truncate text-xs text-muted underline hover:text-ink"
          >
            {edition.source_url}
          </a>
        ) : (
          <span className="text-xs text-muted">No usable source URL</span>
        )}
      </div>
      <Button onClick={() => onChoose(edition)}>Choose this edition</Button>
    </li>
  );
}

function SearchStep({
  onChoose,
  query,
  onQueryChange,
  results,
  resultQuery,
  onResults,
}: {
  onChoose: (e: EditionCandidate) => void;
  query: string;
  onQueryChange: (query: string) => void;
  results: EditionCandidate[] | null;
  resultQuery: string;
  onResults: (query: string, results: EditionCandidate[]) => void;
}) {
  const online = useOnline();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tracker = useRef(createRequestTracker());
  const controller = useRef<AbortController | null>(null);
  const matched = searchResultsFor(query, resultQuery, results);

  useEffect(() => {
    const requestTracker = tracker.current;
    return () => {
      requestTracker.invalidate();
      controller.current?.abort();
    };
  }, []);

  async function search(event: React.FormEvent) {
    event.preventDefault();
    if (!query.trim() || busy) return;
    const requested = query.trim();
    const version = tracker.current.begin();
    controller.current?.abort();
    const nextController = new AbortController();
    controller.current = nextController;
    setBusy(true);
    setError(null);
    try {
      const response = await searchOcw(requested, nextController.signal);
      if (tracker.current.isCurrent(version)) onResults(requested, response.candidates);
    } catch (error) {
      if (tracker.current.isCurrent(version)) setError(errorMessage(error));
    } finally {
      if (tracker.current.isCurrent(version)) setBusy(false);
    }
  }

  return (
    <Panel title="Find the course" icon="search">
      <form onSubmit={search} className="flex flex-wrap gap-2">
        <label htmlFor="ocw-query" className="w-full text-xs font-medium text-ink">
          Course number, title or OCW address
        </label>
        <input
          id="ocw-query"
          value={query}
          onChange={(event) => {
            tracker.current.invalidate();
            controller.current?.abort();
            setBusy(false);
            onQueryChange(event.target.value);
          }}
          placeholder="18.01, single variable calculus, or https://ocw.mit.edu/courses/…"
          className="control min-h-10 flex-1 basis-56"
        />
        <Button
          variant="primary"
          size="md"
          type="submit"
          disabled={busy || !online || !query.trim()}
        >
          {busy ? "Searching…" : "Search"}
        </Button>
      </form>
      {online ? null : (
        <Notice tone="warning" role="note" className="mt-3">
          {OFFLINE_IMPORT}
        </Notice>
      )}
      {busy ? (
        <div className="mt-5">
          <Loading
            label="Searching OpenCourseWare politely. Initial results may take up to a minute."
            lines={3}
          />
        </div>
      ) : null}
      <ErrorNote message={error} />
      {matched && matched.length === 0 ? (
        <p role="status" className="mt-5 border-t border-line pt-4 text-muted">
          No course matched. Try the course number or paste the course address.
        </p>
      ) : null}
      {matched && matched.length > 0 ? (
        <ul className="mt-5 -mb-5 divide-y divide-line border-t border-line">
          {matched.map((edition) => (
            <EditionCard
              key={edition.provider_course_uid}
              edition={edition}
              query={resultQuery}
              onChoose={(choice) => {
                if (searchResultsFor(query, resultQuery, results)?.includes(choice))
                  onChoose(choice);
              }}
            />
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
  const online = useOnline();
  const [busy, setBusy] = useState(false);
  const actionLock = useRef(createActionLock());
  const [fullScan, setFullScan] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    if (actionLock.current.isLocked()) return;
    setBusy(true);
    setError(null);
    await actionLock.current.run(async () => {
      try {
        onStarted(await startImport(edition, fullScan));
      } catch (error) {
        setError(errorMessage(error));
      } finally {
        setBusy(false);
      }
    });
  }

  return (
    <Panel title="Confirm the edition" icon="courses">
      <dl className="grid gap-x-6 sm:grid-cols-[9rem_minmax(0,1fr)] sm:gap-y-2 [&>dd]:max-sm:mb-2.5 [&>dt]:text-xs [&>dt]:sm:pt-0.5">
        <dt className="text-muted">Course</dt>
        <dd className="font-serif text-xl leading-snug font-semibold text-ink">
          {edition.course_number} · {edition.title}
        </dd>
        <dt className="text-muted">Term</dt>
        <dd>{[edition.term, edition.year].filter(Boolean).join(" ") || "Unknown"}</dd>
        <dt className="text-muted">Level</dt>
        <dd>{edition.level ?? "Unknown"}</dd>
        <dt className="text-muted">Instructors</dt>
        <dd>{edition.instructors.join(", ") || "Not listed"}</dd>
        <dt className="text-muted">Resource types</dt>
        <dd>{edition.resource_types.join(", ") || "Not listed"}</dd>
        <dt className="text-muted">Downloads</dt>
        <dd>{edition.download_available ? "Offered by OCW" : "Not offered: links only"}</dd>
        <dt className="text-muted">Licence</dt>
        <dd className="break-all">{edition.license_url ?? "Unknown"}</dd>
        <dt className="text-muted">Source</dt>
        <dd className="break-all">
          {safeSourceUrl(edition.source_url) ? (
            <a
              href={safeSourceUrl(edition.source_url)!}
              target="_blank"
              rel="noreferrer noopener"
              className="link"
            >
              {edition.source_url}
            </a>
          ) : (
            <span>No usable source URL</span>
          )}
        </dd>
      </dl>
      {edition.description ? (
        <p className="reading mt-4 border-t border-line pt-4">{edition.description}</p>
      ) : null}
      {edition.note ? (
        <Notice tone="warning" className="mt-3">
          {edition.note}
        </Notice>
      ) : null}
      <label className="mt-4 flex items-start gap-2.5 border-t border-line pt-4">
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
      <p className="mt-4 text-xs text-muted">
        Nothing is saved until you confirm. Reading the course takes a few minutes; you choose what
        to download afterwards.
      </p>
      <ErrorNote message={error} />
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button variant="primary" size="md" onClick={confirm} disabled={busy || !online}>
          {busy ? "Starting…" : "Confirm and read course"}
        </Button>
        <Button size="md" onClick={onBack} disabled={busy}>
          Back to results
        </Button>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------- progress

function ProgressPanel({
  run,
  busy,
  onAction,
}: {
  run: ImportRun;
  busy: boolean;
  onAction: (action: (id: string) => Promise<ImportRun>, id: string) => Promise<void>;
}) {
  const online = useOnline();
  const [error, setError] = useState<string | null>(null);
  const { phase = "queued", done = 0, total = 0 } = run.progress;
  const percent = total > 0 ? Math.round((done / total) * 100) : null;
  const active = ACTIVE_RUN_STATUSES.includes(run.status);

  async function act(fn: (id: string) => Promise<ImportRun>) {
    setError(null);
    try {
      await onAction(fn, run.id);
    } catch (error) {
      setError(errorMessage(error));
    }
  }

  return (
    <Panel
      title="Import progress"
      icon="refresh"
      action={
        <span role="status">
          <RunStatusPill status={run.status} />
        </span>
      }
    >
      {active ? (
        <>
          <p className="font-serif text-lg text-ink">
            {run.status === "cancelling" ? "Stopping safely" : (PHASE_LABEL[phase] ?? phase)}
            {total > 0 ? ` (${done} of ${total})` : "…"}
          </p>
          <div
            className="mt-3 h-2.5 overflow-hidden rounded-sm bg-line"
            role="progressbar"
            aria-label={`Import progress: ${PHASE_LABEL[phase] ?? phase}`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent ?? undefined}
          >
            <div className="h-full bg-brand transition-all" style={{ width: `${percent ?? 5}%` }} />
          </div>
          {run.status === "downloading" ? (
            <p className="mt-2 text-sm text-body">
              {run.progress.downloaded ?? 0} of {total} files saved ·{" "}
              {etaLabel(run.progress.eta_seconds)}
            </p>
          ) : null}
          <p className="mt-3 text-xs text-muted">
            OpenCourseWare is read at one request per second. You can leave this page; the import
            keeps running while the app is open.
          </p>
        </>
      ) : null}
      {run.error ? <ErrorNote message={run.error} /> : null}
      {run.status === "cancelled" && run.report.downloads?.remaining ? (
        <p className="mt-3 text-sm text-body">
          {run.report.downloads.remaining} selected download
          {run.report.downloads.remaining === 1 ? " remains" : "s remain"} unfinished. Retry /
          resume continues with them.
        </p>
      ) : null}
      <ErrorNote message={error} />
      <div className="mt-4 flex flex-wrap gap-2">
        {active && run.status !== "cancelling" ? (
          <Button disabled={busy} onClick={() => void act(cancelImport)}>
            Cancel
          </Button>
        ) : null}
        {["failed", "interrupted", "cancelled", "completed_with_errors"].includes(run.status) ? (
          <Button
            variant="primary"
            disabled={busy || !online}
            onClick={() => void act(retryImport)}
          >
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
  actionBusy,
  onSelection,
}: {
  run: ImportRun;
  actionBusy: boolean;
  onSelection: (id: string, ids: string[]) => Promise<void>;
}) {
  const online = useOnline();
  const [resources, setResources] = useState<Resource[] | null>(null);
  const [removedCount, setRemovedCount] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showLinks, setShowLinks] = useState(true);
  const [loadVersion, setLoadVersion] = useState(0);
  const inventoryTracker = useRef(createRequestTracker());
  const selectionLock = useRef(createActionLock());

  useEffect(() => {
    const tracker = inventoryTracker.current;
    const version = tracker.begin();
    getInventory(run.id)
      .then((inventory) => {
        if (!tracker.isCurrent(version)) return;
        // Only what the source lists now can be chosen; the rest stays in the workspace.
        const { current, removed } = splitRemoved(inventory.resources);
        setResources(current);
        setRemovedCount(removed.length);
        setError(null);
        setSelected(
          new Set(
            current
              .filter(
                (resource) =>
                  resource.proposed_action === "download" &&
                  resource.download_status === "selected",
              )
              .map((resource) => resource.id),
          ),
        );
      })
      .catch((error) => {
        if (tracker.isCurrent(version)) setError(errorMessage(error));
      });
    return () => tracker.invalidate();
  }, [run.id, loadVersion]);

  function retryInventory() {
    setError(null);
    setResources(null);
    setLoadVersion((value) => value + 1);
  }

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

  const unknownSizes = (resources ?? []).filter(
    (r) => selected.has(r.id) && r.expected_size_bytes === null,
  ).length;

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
    if (actionBusy || selectionLock.current.isLocked()) return;
    setBusy(true);
    setError(null);
    await selectionLock.current.run(async () => {
      try {
        await onSelection(run.id, [...selected]);
      } catch (error) {
        setError(errorMessage(error));
      } finally {
        setBusy(false);
      }
    });
  }

  return (
    <Panel title="Choose what to download" icon="download">
      {run.report.warnings?.length ? (
        <Notice tone="warning" className="mb-4">
          <ul className="space-y-1">
            {run.report.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </Notice>
      ) : null}
      {resources === null && !error ? <Loading label="Loading inventory…" lines={4} /> : null}
      {resources ? (
        <>
          <p>
            {resources.length} resources found: {counts.download} can be downloaded, {counts.link}{" "}
            stay as links (restricted, unknown licence, videos or not files)
            {counts.downloaded ? `, ${counts.downloaded} already downloaded` : ""}.
          </p>
          {removedCount ? (
            <p className="mt-1 text-muted">
              {removedCount} from an earlier import {removedCount === 1 ? "is" : "are"} no longer at
              the source. {removedCount === 1 ? "It stays" : "They stay"} in the course with any
              saved files.
            </p>
          ) : null}
          <label className="mt-3 flex items-center gap-2">
            <input
              type="checkbox"
              checked={showLinks}
              onChange={(e) => setShowLinks(e.target.checked)}
            />
            Show link-only resources
          </label>
          <div className="mt-6 space-y-8">
            {groups.map(([category, items]) => {
              const downloadable = items.filter((r) => r.proposed_action === "download");
              const allOn =
                downloadable.length > 0 && downloadable.every((r) => selected.has(r.id));
              return (
                <section key={category}>
                  <div className="flex items-center justify-between gap-3 border-b-2 border-ink pb-1.5">
                    <h3 className="font-serif text-lg font-semibold text-ink">
                      {categoryLabel(category)}{" "}
                      <span className="font-sans text-xs font-medium text-muted">
                        ({items.length})
                      </span>
                    </h3>
                    {downloadable.length ? (
                      <button
                        type="button"
                        className="link text-xs"
                        disabled={busy || actionBusy}
                        onClick={() => toggleGroup(items, !allOn)}
                      >
                        {allOn ? "Select none" : "Select all"}
                      </button>
                    ) : null}
                  </div>
                  <ul className="divide-y divide-line">
                    {items.map((r) => (
                      <li
                        key={r.id}
                        className={`flex items-start gap-3 py-3 ${selected.has(r.id) ? "-mx-2 bg-brand-soft/50 px-2" : ""}`}
                      >
                        <input
                          type="checkbox"
                          aria-label={`Download ${r.title}`}
                          className="mt-2"
                          disabled={busy || actionBusy || r.proposed_action !== "download"}
                          checked={selected.has(r.id) || r.proposed_action === "downloaded"}
                          onChange={() => toggle(r.id)}
                        />
                        <ResourceTypeIcon category={r.category} />
                        <div className="min-w-0 flex-1">
                          <ResourceAccess resource={r} label={r.title} />
                          <p className="text-xs text-muted">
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
          <div className="sticky bottom-0 -mx-4 mt-6 -mb-4 flex flex-wrap items-center gap-3 border-t border-line bg-sunken px-4 py-3 sm:-mx-5 sm:px-5">
            <Button
              variant="primary"
              size="md"
              onClick={submit}
              disabled={busy || actionBusy || !online || resources === null}
            >
              {busy || actionBusy
                ? "Starting downloads…"
                : selected.size
                  ? `Download ${selected.size} file${selected.size === 1 ? "" : "s"}`
                  : "Finish without downloading"}
            </Button>
            <span className="text-xs text-muted">
              {selected.size
                ? `${formatBytes(selectedBytes)} known${unknownSizes ? ` · ${unknownSizes} unknown size` : ""}`
                : "Everything stays as links."}
            </span>
          </div>
        </>
      ) : null}
      <ErrorNote message={error} />
      {error ? (
        <Button className="mt-3" disabled={busy || actionBusy} onClick={retryInventory}>
          Retry loading inventory
        </Button>
      ) : null}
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
    ...(d.removed_upstream
      ? ([["No longer at the source (kept)", d.removed_upstream]] as [string, number][])
      : []),
  ];
  return (
    <Panel title="Import report" icon="resources" action={<RunStatusPill status={run.status} />}>
      <dl className="grid max-w-md grid-cols-[minmax(0,1fr)_auto] gap-x-6 gap-y-1.5">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-body">{label}</dt>
            <dd className="text-right font-semibold text-ink tabular-nums">{value ?? 0}</dd>
          </div>
        ))}
      </dl>
      {problems.length ? (
        <>
          <h3 className="mt-6 border-b border-line pb-1.5 font-serif text-lg font-semibold text-ink">
            Problems
          </h3>
          <ul className="mt-2.5 space-y-1.5">
            {problems.map((p) => (
              <li key={p.resource_id}>
                <span className="font-medium">{p.title}</span>:{" "}
                <span className="text-body">
                  {p.status}
                  {p.reason ? ` (${p.reason})` : ""}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {run.course_id ? (
        <Link href={`/courses/${run.course_id}`} className={`${buttonClass("primary", "md")} mt-6`}>
          Open the course
          <Icon name="arrow" />
        </Link>
      ) : null}
    </Panel>
  );
}

// ---------------------------------------------------------------- wizard

// The last search, so leaving the importer and coming back does not repeat a slow search.
// Kept in memory only: a reload starts empty, with the query still in the address.
let lastSearch: { query: string; results: EditionCandidate[] } | null = null;

export function ImportWizard() {
  const router = useRouter();
  const params = useSearchParams();
  const runParam = params.get("run");
  const [edition, setEdition] = useState<EditionCandidate | null>(null);
  const [run, setRun] = useState<ImportRun | null>(null);
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const [restoreState, setRestoreState] = useState<"loading" | "ready" | "not_found" | "error">(
    runParam ? "loading" : "ready",
  );
  const [restoreVersion, setRestoreVersion] = useState(0);
  const [pollError, setPollError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [query, setQuery] = useState(() => params.get("q") ?? lastSearch?.query ?? "");
  const [results, setResults] = useState<EditionCandidate[] | null>(
    () => lastSearch?.results ?? null,
  );
  const [resultQuery, setResultQuery] = useState(() => lastSearch?.query ?? "");
  const restoreTracker = useRef(createRequestTracker());
  const pollTracker = useRef(createRequestTracker());
  const pollConnection = useRef(createPollConnection());
  const actionLock = useRef(createActionLock());

  const showRun = useCallback(
    (next: ImportRun) => {
      pollTracker.current.invalidate();
      setRun(next);
      setPollError(null);
      setRestoreState("ready");
      setRestoreError(null);
      if (next.id !== runParam)
        router.replace(
          `/courses/import?run=${encodeURIComponent(next.id)}&q=${encodeURIComponent(query)}`,
        );
    },
    [router, runParam, query],
  );

  // An already-loaded run must not be replaced by a redundant, potentially older GET.
  const runId = run?.id;
  // Navigating directly to a run or refreshing its URL restores that exact run.
  useEffect(() => {
    if (!runParam || runId === runParam) return;
    const controller = new AbortController();
    const tracker = restoreTracker.current;
    const token = tracker.begin();
    getImport(runParam, controller.signal)
      .then((restored) => {
        if (!tracker.isCurrent(token) || controller.signal.aborted) return;
        setRun(restored);
        setRestoreState("ready");
        setRestoreError(null);
      })
      .catch((error) => {
        if (!tracker.isCurrent(token) || controller.signal.aborted) return;
        setRestoreState(isNotFound(error) ? "not_found" : "error");
        setRestoreError(errorMessage(error));
      });
    return () => {
      controller.abort();
      tracker.invalidate();
    };
  }, [runParam, restoreVersion, runId]);

  // Sequential polling: wait for each response before scheduling another request.
  const status = run?.status;
  useEffect(() => {
    if (!runId || !status || !ACTIVE_RUN_STATUSES.includes(status) || actionBusy) return;
    const controller = new AbortController();
    const tracker = pollTracker.current;
    const token = tracker.begin();
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function poll() {
      try {
        const updated = await getImport(runId!, controller.signal);
        if (!cancelled && tracker.isCurrent(token)) {
          setRun(updated);
          setPollError(pollConnection.current.recover());
        }
      } catch (error) {
        if (!cancelled && tracker.isCurrent(token)) {
          setPollError(pollConnection.current.fail(errorMessage(error)));
        }
      } finally {
        if (!cancelled && tracker.isCurrent(token)) {
          timer = setTimeout(() => void poll(), POLL_MS);
        }
      }
    }
    timer = setTimeout(() => void poll(), POLL_MS);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      controller.abort();
      tracker.invalidate();
    };
  }, [runId, status, actionBusy]);

  async function action(fn: (id: string) => Promise<ImportRun>, id: string) {
    if (actionLock.current.isLocked()) return;
    pollTracker.current.invalidate();
    // Navigation to another run invalidates any result from this in-flight action.
    const token = restoreTracker.current.begin();
    setActionBusy(true);
    setActionError(null);
    try {
      await actionLock.current.run(async () => {
        try {
          const result = await fn(id);
          if (restoreTracker.current.isCurrent(token)) showRun(result);
        } catch (error) {
          if (restoreTracker.current.isCurrent(token)) setActionError(errorMessage(error));
        }
      });
    } finally {
      setActionBusy(false);
    }
  }

  async function selection(id: string, ids: string[]) {
    await action((currentId) => submitSelection(currentId, ids), id);
  }

  if (runParam && (restoreState !== "ready" || run?.id !== runParam)) {
    return (
      <Panel title="Restore import" icon="refresh">
        {restoreState === "loading" || (restoreState === "ready" && run?.id !== runParam) ? (
          <Loading label="Loading the saved import run…" />
        ) : (
          <>
            <ErrorNote
              message={
                restoreState === "not_found"
                  ? "This import run was not found."
                  : (restoreError ?? "Could not restore this import run.")
              }
            />
            <div className="mt-3 flex flex-wrap gap-3">
              <Button
                onClick={() => {
                  setRestoreState("loading");
                  setRestoreVersion((version) => version + 1);
                }}
              >
                Retry loading
              </Button>
              <Link href="/courses" className="link">
                Return to My Courses
              </Link>
            </div>
          </>
        )}
      </Panel>
    );
  }

  if (run) {
    return (
      <div className="max-w-4xl space-y-6">
        <div className="flex flex-wrap gap-4 text-sm">
          <Link className="link" href="/courses#downloads">
            Manage download queue
          </Link>
          <Link
            className="link"
            href="/courses/import"
            onClick={() => {
              restoreTracker.current.invalidate();
              pollTracker.current.invalidate();
              setRun(null);
              setEdition(null);
            }}
          >
            Import another course
          </Link>
        </div>
        <Steps current={currentStep(run, null)} />
        <ErrorNote message={pollError} />
        <ErrorNote message={actionError} />
        {pollError ? (
          <Button disabled={actionBusy} onClick={() => void action(getImport, run.id)}>
            Check status now
          </Button>
        ) : null}
        {run.status === "awaiting_selection" ? (
          <>
            <InventoryStep run={run} actionBusy={actionBusy} onSelection={selection} />
            <Button disabled={actionBusy} onClick={() => void action(cancelImport, run.id)}>
              Cancel import
            </Button>
          </>
        ) : ["completed", "completed_with_errors"].includes(run.status) && run.report.downloads ? (
          <>
            <ReportPanel run={run} />
            {run.status === "completed_with_errors" ? (
              <ProgressPanel run={run} busy={actionBusy} onAction={action} />
            ) : null}
          </>
        ) : (
          <ProgressPanel run={run} busy={actionBusy} onAction={action} />
        )}
      </div>
    );
  }

  return (
    <div className="max-w-4xl">
      <Steps current={currentStep(null, edition)} />
      {edition ? (
        <ConfirmStep edition={edition} onBack={() => setEdition(null)} onStarted={showRun} />
      ) : (
        <SearchStep
          query={query}
          onQueryChange={(value) => {
            setQuery(value);
            window.history.replaceState(null, "", `/courses/import?q=${encodeURIComponent(value)}`);
          }}
          results={results}
          resultQuery={resultQuery}
          onResults={(submitted, candidates) => {
            lastSearch = { query: submitted, results: candidates };
            setResultQuery(submitted);
            setResults(candidates);
          }}
          onChoose={setEdition}
        />
      )}
    </div>
  );
}
