import { Icon, type IconName } from "@/components/ui/Icon";

interface EmptyStateProps {
  title: string;
  description: string;
  icon?: IconName;
  /** Optional next step, e.g. a button link. */
  action?: React.ReactNode;
}

/** Shown where content will appear once data exists: what is missing and what to do. */
export function EmptyState({ title, description, icon, action }: EmptyStateProps) {
  return (
    <div className="flex gap-3.5 rounded-lg border border-dashed border-edge/60 px-4 py-4">
      {icon ? (
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-soft text-brand">
          <Icon name={icon} className="size-5" />
        </span>
      ) : null}
      <div className="min-w-0">
        <p className="font-medium text-ink">{title}</p>
        <p className="mt-0.5 max-w-prose text-xs text-muted">{description}</p>
        {action ? <div className="mt-3">{action}</div> : null}
      </div>
    </div>
  );
}
