import type { StatusTone } from "@/components/ui/StatusIndicator";
import type { CompletionStatus } from "@/lib/api/courses";

/** How a completion status is written and coloured, the same on every screen. */
export const STATUS_LABELS: Record<CompletionStatus, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
  skipped: "Skipped",
};

export const STATUS_TONES: Record<CompletionStatus, StatusTone> = {
  not_started: "neutral",
  in_progress: "info",
  completed: "ok",
  skipped: "neutral",
};

export const KIND_LABELS: Record<string, string> = {
  problem_set: "Problem set",
  exam: "Exam",
  project: "Project",
  other: "Other work",
};
