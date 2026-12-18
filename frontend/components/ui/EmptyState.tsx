import { Icon, type IconName } from "@/components/ui/Icon";

interface EmptyStateProps {
  title: string;
  description: string;
  icon?: IconName;
  /** Draw a dashed frame; use when the empty state is not already inside a Panel. */
  framed?: boolean;
}

/** Shown where content will appear once data exists. */
export function EmptyState({ title, description, icon, framed = false }: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center px-6 text-center ${
        framed
          ? "rounded-xl border border-dashed border-stone-300 bg-white/60 py-16"
          : "rounded-lg bg-stone-50 py-10"
      }`}
    >
      {icon ? (
        <span className="mb-3 grid size-10 place-items-center rounded-full bg-white text-stone-500 shadow-sm ring-1 ring-stone-200">
          <Icon name={icon} className="size-5" />
        </span>
      ) : null}
      <p className="text-sm font-medium text-stone-800">{title}</p>
      <p className="mt-1 max-w-sm text-sm leading-relaxed text-stone-500">{description}</p>
    </div>
  );
}
