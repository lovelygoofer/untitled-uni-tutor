import { Icon, type IconName } from "@/components/ui/Icon";

interface PanelProps {
  title: string;
  /** Optional icon shown before the title. */
  icon?: IconName;
  /** Optional element shown at the right of the title, e.g. a status or button. */
  action?: React.ReactNode;
  children: React.ReactNode;
  /** id for the heading, so the section can be labelled for screen readers. */
  headingId?: string;
}

/** A card-like section with a small heading. */
export function Panel({ title, icon, action, children, headingId }: PanelProps) {
  return (
    <section
      aria-labelledby={headingId}
      className="rounded-xl border border-stone-200/80 bg-white shadow-[0_1px_2px_rgb(0_0_0/0.04)]"
    >
      <div className="flex items-center justify-between gap-3 px-5 pt-4 pb-3">
        <h2 id={headingId} className="flex items-center gap-2 text-sm font-semibold text-stone-900">
          {icon ? <Icon name={icon} className="size-4 text-stone-400" /> : null}
          {title}
        </h2>
        {action}
      </div>
      <div className="px-5 pb-5">{children}</div>
    </section>
  );
}
