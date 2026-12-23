"use client";

import { useSyncExternalStore } from "react";

import { connectivitySummary, readOnline, subscribeConnectivity } from "@/lib/connectivity.mjs";

function subscribe(onChange: () => void) {
  return subscribeConnectivity(window, onChange);
}

/**
 * Whether the browser reports an internet connection. Local data never depends on
 * it; it only decides whether hosted AI, course import and external links can work.
 * The server render assumes online; the client corrects it on hydration.
 */
export function useOnline(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => readOnline(navigator),
    () => true,
  );
}

/** The app-wide online/offline indicator. */
export function ConnectivityIndicator() {
  const online = useOnline();
  const summary = connectivitySummary(online);
  return (
    <div
      role="status"
      aria-label={`Connection: ${summary.label}`}
      className={`rounded-lg px-2.5 py-1.5 text-xs leading-snug ${online ? "text-stone-500" : "bg-amber-50 text-amber-900 ring-1 ring-amber-200"}`}
    >
      <span className="flex items-center gap-1.5 font-medium">
        <span
          aria-hidden="true"
          className={`size-2 rounded-full ${online ? "bg-emerald-500" : "bg-amber-500"}`}
        />
        {summary.label}
      </span>
      {online ? null : <span className="mt-0.5 block">{summary.detail}</span>}
    </div>
  );
}
