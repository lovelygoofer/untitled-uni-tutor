import { Icon, type IconName } from "@/components/ui/Icon";

interface PanelProps {
  title: string;
  /** Optional icon shown before the title. */
  icon?: IconName;
  /** One line under the title. */
  description?: string;
  /** Optional element shown at the right of the title, e.g. a status or button. */
  action?: React.ReactNode;
  children: React.ReactNode;
  /** id for the heading, so the section can be labelled for screen readers. */
  headingId?: string;
  /**
   * sheet: a white sheet, for forms and primary content (default).
   * open: a ruled heading directly on the page, for supporting content.
   */
  variant?: "sheet" | "open";
}

/** A titled section of a page. */
export function Panel({
  title,
  icon,
  description,
  action,
  children,
  headingId,
  variant = "sheet",
}: PanelProps) {
  const sheet = variant === "sheet";
  return (
    <section
      aria-labelledby={headingId}
      className={sheet ? "rounded-lg border border-line bg-surface" : "border-t-2 border-ink"}
    >
      <div
        className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2 ${sheet ? "border-b border-line px-4 py-3 sm:px-5" : "pt-2.5 pb-2"}`}
      >
        <div className="min-w-0">
          <h2
            id={headingId}
            className="flex items-center gap-2 font-serif text-lg leading-snug font-semibold text-ink"
          >
            {icon ? <Icon name={icon} className="size-4.5 shrink-0 text-brand" /> : null}
            {title}
          </h2>
          {description ? <p className="mt-0.5 text-xs text-muted">{description}</p> : null}
        </div>
        {action}
      </div>
      <div className={sheet ? "px-4 py-4 sm:px-5" : ""}>{children}</div>
    </section>
  );
}
