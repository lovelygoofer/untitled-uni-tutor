/** A named loading state; `lines` sketches the rows that are about to appear. */
export function Loading({ label, lines = 0 }: { label: string; lines?: number }) {
  return (
    <div>
      <p role="status" className="flex items-center gap-2 text-xs text-muted">
        <span
          aria-hidden="true"
          className="size-3.5 shrink-0 animate-spin rounded-full border-2 border-line border-t-brand"
        />
        {label}
      </p>
      {lines ? (
        <div aria-hidden="true" className="mt-4 animate-pulse space-y-4">
          {Array.from({ length: lines }, (_, i) => (
            <div key={i} className="space-y-2">
              <div className="h-3.5 w-3/5 rounded-sm bg-line" />
              <div className="h-2.5 w-2/5 rounded-sm bg-sunken" />
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
