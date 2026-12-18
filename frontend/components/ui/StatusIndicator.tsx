export type StatusTone = "ok" | "warning" | "error" | "neutral";

const dotClass: Record<StatusTone, string> = {
  ok: "bg-emerald-600",
  warning: "bg-amber-500",
  error: "bg-red-600",
  neutral: "bg-stone-400",
};

interface StatusIndicatorProps {
  tone: StatusTone;
  label: string;
}

/** A coloured dot with a text label (the label carries the meaning, not the colour). */
export function StatusIndicator({ tone, label }: StatusIndicatorProps) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-stone-800">
      <span aria-hidden="true" className={`size-2 shrink-0 rounded-full ${dotClass[tone]}`} />
      {label}
    </span>
  );
}
