"use client";

import { useOnline } from "@/components/layout/Connectivity";
import { Icon, type IconName } from "@/components/ui/Icon";
import { resourceFileUrl, type Resource } from "@/lib/api/courses";
import { resourceAccess } from "@/lib/workspace.mjs";

/** How the resource opens, as a small mark; the words beside it say the same. */
const ACCESS: Record<ReturnType<typeof resourceAccess>["kind"], [IconName, string]> = {
  local: ["check", "text-ok"],
  missing: ["alert", "text-warn"],
  unavailable: ["alert", "text-warn"],
  not_downloaded: ["download", "text-muted"],
  external: ["external", "text-muted"],
  none: ["info", "text-muted"],
};

/**
 * A resource's title as a link to its saved file or its source, with where it
 * comes from and whether it can be opened offline (#53).
 */
export function ResourceAccess({
  resource,
  label,
  children,
}: {
  resource: Resource;
  label: string;
  /** Further metadata, on the same line as the access note. */
  children?: React.ReactNode;
}) {
  const online = useOnline();
  const access = resourceAccess(resource, online);
  const href = access.kind === "local" ? resourceFileUrl(resource.id) : access.href;
  const [icon, tone] = ACCESS[access.kind];
  return (
    <span className="block min-w-0">
      {href ? (
        <a
          href={href}
          target="_blank"
          rel="noreferrer noopener"
          className="font-medium text-ink underline decoration-edge/50 underline-offset-[0.2em] hover:text-brand hover:decoration-current"
        >
          {label}
          {access.kind === "local" ? "" : " (source page)"}
        </a>
      ) : (
        <span className="font-medium text-ink">{label}</span>
      )}
      <span className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted">
        <span className={`inline-flex items-center gap-1 ${tone}`}>
          <span className="sr-only"> · </span>
          <Icon name={icon} className="size-3.5 shrink-0" />
          <span>{access.label}</span>
        </span>
        {resource.removed_upstream ? (
          <span className="text-warn">
            <span className="sr-only"> · </span>removed from source
          </span>
        ) : null}
        {children}
      </span>
    </span>
  );
}
