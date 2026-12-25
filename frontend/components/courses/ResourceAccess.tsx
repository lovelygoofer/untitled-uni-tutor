"use client";

import { useOnline } from "@/components/layout/Connectivity";
import { resourceFileUrl, type Resource } from "@/lib/api/courses";
import { resourceAccess } from "@/lib/workspace.mjs";

/**
 * A resource's title as a link to its saved file or its source, with where it
 * comes from and whether it can be opened offline (#53).
 */
export function ResourceAccess({ resource, label }: { resource: Resource; label: string }) {
  const online = useOnline();
  const access = resourceAccess(resource, online);
  const href = access.kind === "local" ? resourceFileUrl(resource.id) : access.href;
  return (
    <span>
      {href ? (
        <a href={href} target="_blank" rel="noreferrer noopener" className="underline">
          {label}
          {access.kind === "local" ? "" : " (source page)"}
        </a>
      ) : (
        <span>{label}</span>
      )}
      <span
        className={`ml-1 text-xs ${access.availableOffline ? "text-emerald-800" : "text-stone-500"}`}
      >
        {" "}
        · {access.label}
      </span>
      {resource.removed_upstream ? (
        <span className="ml-1 text-xs text-amber-800"> · removed from source</span>
      ) : null}
    </span>
  );
}
