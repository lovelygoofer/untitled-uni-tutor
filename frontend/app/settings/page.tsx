import type { Metadata } from "next";

import { UpdateSettings } from "@/components/desktop/UpdateSettings";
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
        description="Application configuration. Settings become editable here as features are added."
      />
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Panel title="Connection" icon="link" headingId="connection-heading">
          <dl className="space-y-1.5 text-sm">
            <dt className="text-stone-500">Backend URL</dt>
            <dd className="rounded-lg bg-stone-50 px-3 py-2 font-mono text-[13px] break-all text-stone-800 ring-1 ring-stone-200/70 ring-inset">
              {API_BASE_URL || "This window's own address (desktop app)"}
            </dd>
          </dl>
          <p className="mt-3 text-xs text-stone-500">
            {API_BASE_URL
              ? "Set by NEXT_PUBLIC_API_BASE_URL in frontend/.env.local. Restart the frontend after changing it."
              : "The desktop app starts its own local backend on this computer and serves the app from it."}
          </p>
        </Panel>
        <SystemStatus />
        <UpdateSettings />
      </div>
    </>
  );
}
