import type { Metadata } from "next";

import { UpdateSettings } from "@/components/desktop/UpdateSettings";
import { AiConfiguration } from "@/components/system/AiConfiguration";
import { SystemStatus } from "@/components/system/SystemStatus";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { API_BASE_URL } from "@/lib/config";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <PageHeader
        title="Settings"
        description="How this installation is set up. These values are read from its configuration files and cannot be edited here yet."
      />
      <div className="grid items-start gap-8 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <AiConfiguration />
        <div className="grid items-start gap-8 md:grid-cols-2 xl:grid-cols-1">
          <SystemStatus />
          <Panel title="Connection" icon="link" headingId="connection-heading" variant="open">
            <dl className="space-y-1.5">
              <dt className="text-xs text-muted">Backend URL</dt>
              <dd className="rounded-lg border border-line bg-surface px-3 py-2 font-mono text-xs break-all text-ink">
                {API_BASE_URL || "This window's own address (desktop app)"}
              </dd>
            </dl>
            <p className="mt-3 text-xs text-muted">
              {API_BASE_URL
                ? "Set by NEXT_PUBLIC_API_BASE_URL in frontend/.env.local. Restart the frontend after changing it."
                : "The desktop app starts its own local backend on this computer and serves the app from it."}
            </p>
          </Panel>
          <UpdateSettings />
        </div>
      </div>
    </>
  );
}
