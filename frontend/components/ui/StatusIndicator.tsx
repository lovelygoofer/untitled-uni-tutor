export type StatusTone = "ok" | "warning" | "error" | "neutral";

const pillClass: Record<StatusTone, string> = {
  ok: "bg-emerald-50 text-emerald-800 ring-emerald-600/15",
  warning: "bg-amber-50 text-amber-900 ring-amber-600/20",
  error: "bg-red-50 text-red-800 ring-red-600/15",
  neutral: "bg-stone-100 text-stone-600 ring-stone-500/10",
};

const dotClass: Record<StatusTone, string> = {
  ok: "bg-emerald-500",
  warning: "bg-amber-500",
  error: "bg-red-500",
  neutral: "bg-stone-400",
};

interface StatusIndicatorProps {
  tone: StatusTone;
  label: string;
}

/** A coloured pill with a text label (the label carries the meaning, not the colour). */
export function StatusIndicator({ tone, label }: StatusIndicatorProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${pillClass[tone]}`}
    >
      <span aria-hidden="true" className={`size-1.5 shrink-0 rounded-full ${dotClass[tone]}`} />
      {label}
    </span>
  );
}
