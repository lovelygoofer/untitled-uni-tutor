"use client";

import { useAppUpdates } from "@/components/desktop/useAppUpdates";
import { Button } from "@/components/ui/Button";
import { Notice, type NoticeTone } from "@/components/ui/Notice";
import { bannerFor, type UpdateBanner as Banner } from "@/lib/updates.mjs";

const tones: Record<Banner["tone"], NoticeTone> = { info: "info", success: "ok", error: "error" };

/**
 * App-wide update notice in the desktop app (nothing in a browser). Shown only when
 * there is something to decide or report; a failed automatic check never shows here.
 */
export function UpdateBanner() {
  const { status, actionError, install, postpone, dismissOutcome } = useAppUpdates();
  const banner = bannerFor(status);
  if (!banner) return null;
  return (
    <section aria-label="App update" aria-live="polite" className="mb-6">
      <Notice tone={tones[banner.tone]} className="text-sm">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0 space-y-0.5">
            <h2 className="font-semibold text-ink">{banner.title}</h2>
            <p className="text-body">{banner.body}</p>
            {actionError ? (
              <p role="alert" className="text-danger">
                {actionError}
              </p>
            ) : null}
          </div>
          {banner.actions.length ? (
            <div className="flex shrink-0 flex-wrap gap-2">
              {banner.actions.includes("install") ? (
                <Button variant="primary" onClick={install}>
                  Download and install
                </Button>
              ) : null}
              {banner.actions.includes("postpone") ? (
                <Button onClick={postpone}>Later</Button>
              ) : null}
              {banner.actions.includes("dismiss") ? (
                <Button onClick={dismissOutcome}>Dismiss</Button>
              ) : null}
            </div>
          ) : null}
        </div>
        {banner.progress !== null ? (
          <div
            role="progressbar"
            aria-label="Download progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={banner.progress}
            className="mt-2 h-1.5 overflow-hidden rounded-sm bg-line"
          >
            <div className="h-full bg-brand" style={{ width: `${banner.progress}%` }} />
          </div>
        ) : null}
      </Notice>
    </section>
  );
}
