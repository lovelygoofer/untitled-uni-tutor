interface PanelProps {
  title: string;
  /** Optional element shown at the right of the title, e.g. a status or button. */
  action?: React.ReactNode;
  children: React.ReactNode;
  /** id for the heading, so the section can be labelled for screen readers. */
  headingId?: string;
}

/** A bordered section with a small heading. */
export function Panel({ title, action, children, headingId }: PanelProps) {
  return (
    <section aria-labelledby={headingId} className="rounded-lg border border-stone-200 bg-white">
      <div className="flex items-center justify-between gap-3 border-b border-stone-200 px-4 py-3">
        <h2 id={headingId} className="text-sm font-semibold text-stone-900">
          {title}
        </h2>
        {action}
      </div>
      <div className="px-4 py-4">{children}</div>
    </section>
  );
}
