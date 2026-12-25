"use client";

import { Button } from "@/components/ui/Button";
import { Icon } from "@/components/ui/Icon";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator, type StatusTone } from "@/components/ui/StatusIndicator";
import type { HealthResponse } from "@/lib/api/health";
import { API_BASE_URL } from "@/lib/config";
import { useHealthCheck } from "@/lib/hooks/useHealthCheck";

interface StatusRow {
  label: string;
  tone: StatusTone;
  value: string;
  note?: string;
}

function rowsFromHealth(health: HealthResponse): StatusRow[] {
  const { database } = health;
  const rows: StatusRow[] = [
    { label: "Backend API", tone: "ok", value: `Reachable (v${health.app.version})` },
  ];

  if (database.status === "ok") {
    rows.push({ label: "Database", tone: "ok", value: "Connected" });
    rows.push(
      database.migrations_up_to_date
        ? {
            label: "Schema",
            tone: "ok",
            value: `Up to date (${database.current_revision ?? "none"})`,
          }
        : {
            label: "Schema",
            tone: "warning",
            value: "Needs migration",
            note: `Database is at ${database.current_revision ?? "no revision"}; latest is ${database.head_revision ?? "unknown"}. Run "alembic upgrade head" in the backend folder.`,
          },
    );
  } else {
    rows.push({
      label: "Database",
      tone: "error",
      value: "Unavailable",
      note: database.error ?? undefined,
    });
    rows.push({ label: "Schema", tone: "neutral", value: "Unknown" });
  }
  return rows;
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleTimeString();
}

/** Shows whether the backend and its database are reachable, using GET /api/health. */
export function SystemStatus() {
  const { state, retry } = useHealthCheck();

  let rows: StatusRow[];
  let footer: string;
  if (state.kind === "loading") {
    rows = [
      { label: "Backend API", tone: "neutral", value: "Checking…" },
      { label: "Database", tone: "neutral", value: "Checking…" },
      { label: "Schema", tone: "neutral", value: "Checking…" },
    ];
    footer = `Contacting ${API_BASE_URL}`;
  } else if (state.kind === "error") {
    rows = [
      { label: "Backend API", tone: "error", value: "Unreachable", note: state.error.message },
      { label: "Database", tone: "neutral", value: "Unknown" },
      { label: "Schema", tone: "neutral", value: "Unknown" },
    ];
    footer = API_BASE_URL;
  } else {
    rows = rowsFromHealth(state.data);
    footer = `${API_BASE_URL} · checked ${formatTime(state.data.checked_at)}`;
  }

  return (
    <Panel
      title="System status"
      icon="server"
      headingId="system-status-heading"
      variant="open"
      action={
        <Button onClick={retry} disabled={state.kind === "loading"}>
          <Icon
            name="refresh"
            className={`size-3.5 ${state.kind === "loading" ? "animate-spin" : ""}`}
          />
          {state.kind === "loading" ? "Checking…" : "Check again"}
        </Button>
      }
    >
      <dl className="divide-y divide-line" aria-live="polite" aria-busy={state.kind === "loading"}>
        {rows.map((row) => (
          <div key={row.label} className="py-2.5 first:pt-0">
            <div className="flex items-center justify-between gap-4">
              <dt className="text-xs text-muted">{row.label}</dt>
              <dd>
                <StatusIndicator tone={row.tone} label={row.value} />
              </dd>
            </div>
            {row.note ? <p className="mt-1.5 text-xs break-words text-muted">{row.note}</p> : null}
          </div>
        ))}
      </dl>
      <p className="border-t border-line pt-2.5 font-mono text-2xs break-all text-muted">
        {footer}
      </p>
    </Panel>
  );
}
