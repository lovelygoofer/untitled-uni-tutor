import type { Metadata } from "next";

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
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Connection" headingId="connection-heading">
          <dl className="space-y-1 text-sm">
            <dt className="text-stone-500">Backend URL</dt>
            <dd className="font-mono break-all text-stone-800">{API_BASE_URL}</dd>
          </dl>
          <p className="mt-3 text-xs text-stone-500">
            Set by NEXT_PUBLIC_API_BASE_URL in frontend/.env.local. Restart the frontend after
            changing it.
          </p>
        </Panel>
        <SystemStatus />
      </div>
    </>
  );
}
