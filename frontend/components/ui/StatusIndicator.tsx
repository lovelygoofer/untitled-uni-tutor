export type StatusTone = "ok" | "warning" | "error" | "neutral" | "info";

const pillClass: Record<StatusTone, string> = {
  ok: "bg-ok-soft text-ok",
  warning: "bg-warn-soft text-warn",
  error: "bg-danger-soft text-danger",
  neutral: "bg-sunken text-body",
  info: "bg-info-soft text-info",
};

interface StatusIndicatorProps {
  tone: StatusTone;
  label: string;
}

/** A coloured tag with a text label (the label carries the meaning, not the colour). */
export function StatusIndicator({ tone, label }: StatusIndicatorProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-2xs font-semibold ${pillClass[tone]}`}
    >
      <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full bg-current" />
      {label}
    </span>
  );
}
