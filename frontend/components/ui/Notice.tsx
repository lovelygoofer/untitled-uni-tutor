import { Icon, type IconName } from "@/components/ui/Icon";

export type NoticeTone = "info" | "ok" | "warning" | "error" | "neutral";

const tones: Record<NoticeTone, [string, IconName]> = {
  info: ["border-info bg-info-soft text-info", "info"],
  ok: ["border-ok bg-ok-soft text-ok", "check"],
  warning: ["border-warn bg-warn-soft text-warn", "alert"],
  error: ["border-danger bg-danger-soft text-danger", "alert"],
  neutral: ["border-edge bg-sunken text-body", "info"],
};

interface NoticeProps {
  tone?: NoticeTone;
  /** alert interrupts screen readers; status waits; note is plain supporting text. */
  role?: "alert" | "status" | "note";
  "aria-label"?: string;
  className?: string;
  children: React.ReactNode;
}

/** One message about the state of something: an error, a limit, a confirmation. */
export function Notice({ tone = "info", className = "", children, ...props }: NoticeProps) {
  const [colours, icon] = tones[tone];
  return (
    <div
      {...props}
      className={`flex gap-2.5 border-l-[3px] px-3 py-2 text-xs ${colours} ${className}`}
    >
      <Icon name={icon} className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
