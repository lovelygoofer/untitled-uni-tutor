"use client";

import { useAppUpdates } from "@/components/desktop/useAppUpdates";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { StatusIndicator } from "@/components/ui/StatusIndicator";
import { settingsFor } from "@/lib/updates.mjs";

/** "App updates" in Settings: version, status and a manual check (desktop app only). */
export function UpdateSettings() {
  const { status, actionError, check, install } = useAppUpdates();
  if (!status) return null;
  const view = settingsFor(status);
  return (
    <Panel
      title="App updates"
      icon="refresh"
      headingId="updates-heading"
      action={<StatusIndicator tone={view.tone} label={view.label} />}
    >
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        <dt className="text-stone-500">Installed version</dt>
        <dd className="text-stone-800">{status.currentVersion}</dd>
        {status.availableVersion ? (
          <>
            <dt className="text-stone-500">Available version</dt>
            <dd className="text-stone-800">{status.availableVersion}</dd>
          </>
        ) : null}
      </dl>
      {view.detail ? <p className="mt-3 text-xs text-stone-500">{view.detail}</p> : null}
      {actionError ? (
        <p role="alert" className="mt-2 text-xs text-red-800">
          {actionError}
        </p>
      ) : null}
      <div className="mt-4 flex flex-wrap gap-2">
        {view.canInstall ? <Button onClick={install}>Download and install</Button> : null}
        <Button onClick={check} disabled={!view.canCheck}>
          Check for updates
        </Button>
      </div>
      <p className="mt-3 text-xs text-stone-500">
        Updates are downloaded from the project&apos;s releases and checked against its signing key
        before anything is installed. Nothing installs until you choose to. Your courses, files and
        settings are kept.
      </p>
    </Panel>
  );
}
