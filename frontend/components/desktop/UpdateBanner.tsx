"use client";

import { useAppUpdates } from "@/components/desktop/useAppUpdates";
import { Button } from "@/components/ui/Button";
import { bannerFor } from "@/lib/updates.mjs";

// The one primary action here; the shared Button is the secondary style.
const PRIMARY_BUTTON =
  "inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-2.5 py-1 text-xs font-medium text-stone-50 shadow-sm transition-colors hover:bg-stone-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-900";

const toneClass = {
  info: "border-stone-200 bg-white",
  success: "border-emerald-200 bg-emerald-50",
  error: "border-red-200 bg-red-50",
} as const;

/**
 * App-wide update notice in the desktop app (nothing in a browser). Shown only when
 * there is something to decide or report; a failed automatic check never shows here.
 */
export function UpdateBanner() {
  const { status, actionError, install, postpone, dismissOutcome } = useAppUpdates();
  const banner = bannerFor(status);
  if (!banner) return null;
  return (
    <section
      aria-label="App update"
      aria-live="polite"
      className={`mb-6 rounded-xl border px-5 py-4 text-sm shadow-[0_1px_2px_rgb(0_0_0/0.04)] ${toneClass[banner.tone]}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 className="font-semibold text-stone-900">{banner.title}</h2>
          <p className="text-stone-600">{banner.body}</p>
          {actionError ? (
            <p role="alert" className="text-red-800">
              {actionError}
            </p>
          ) : null}
        </div>
        <div className="flex shrink-0 gap-2">
          {banner.actions.includes("install") ? (
            <button type="button" onClick={install} className={PRIMARY_BUTTON}>
              Download and install
            </button>
          ) : null}
          {banner.actions.includes("postpone") ? <Button onClick={postpone}>Later</Button> : null}
          {banner.actions.includes("dismiss") ? (
            <Button onClick={dismissOutcome}>Dismiss</Button>
          ) : null}
        </div>
      </div>
      {banner.progress !== null ? (
        <div
          role="progressbar"
          aria-label="Download progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={banner.progress}
          className="mt-3 h-1.5 overflow-hidden rounded-full bg-stone-100"
        >
          <div
            className="h-full rounded-full bg-stone-900 transition-[width]"
            style={{ width: `${banner.progress}%` }}
          />
        </div>
      ) : null}
    </section>
  );
}
