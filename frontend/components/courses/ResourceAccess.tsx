import { resourceFileUrl, type Resource } from "@/lib/api/courses";
import { resourceAccess } from "@/lib/workspace.mjs";

export function ResourceAccess({ resource, label }: { resource: Resource; label: string }) {
  const access = resourceAccess(resource);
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
      <span className="ml-1 text-xs text-stone-500"> · {access.label}</span>
    </span>
  );
}
