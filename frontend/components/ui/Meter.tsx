/** A labelled count with a bar. The text says it all; the bar is decoration. */
export function Meter({
  label,
  done,
  total,
  text = `${done}/${total}`,
}: {
  label: string;
  done: number;
  total: number;
  text?: string;
}) {
  const percent = total > 0 ? Math.min(100, (done / total) * 100) : 0;
  return (
    <span className="block">
      <span className="flex items-baseline justify-between gap-3 text-xs">
        <span className="text-muted">{label}</span> <Count>{text}</Count>
      </span>
      <span aria-hidden="true" className="mt-1 block h-1.5 overflow-hidden rounded-sm bg-line">
        <span className="block h-full bg-brand" style={{ width: `${percent}%` }} />
      </span>
    </span>
  );
}

function Count({ children }: { children: React.ReactNode }) {
  return <span className="font-medium whitespace-nowrap text-ink tabular-nums">{children}</span>;
}
