import Link from "next/link";

import type { StatusTone } from "@/components/ui/StatusIndicator";
import type { Assignment, Course } from "@/lib/api/courses";
import { deadlineState, formatDay, formatDeadline } from "@/lib/assignments.mjs";
import { deadlineHref } from "@/lib/dashboard.mjs";

const SOON_MS = 3 * 24 * 3600 * 1000;

/** Overdue, due within three days, or neither; the text always names the state. */
export function deadlineTone(
  a: Pick<Assignment, "personal_deadline" | "completion_status">,
  now: number,
): StatusTone {
  const state = deadlineState(a, now);
  if (state === "Overdue") return "error";
  if (state !== "Upcoming") return "neutral";
  return deadlineState(a, now + SOON_MS) === "Overdue" ? "warning" : "ok";
}

const LEAF: Partial<Record<StatusTone, string>> = {
  error: "border-danger text-danger",
  warning: "border-warn text-warn",
};
const STATE: Partial<Record<StatusTone, string>> = {
  error: "font-semibold text-danger",
  warning: "font-semibold text-warn",
};

/** Scheduled work as an agenda: the day, what is due, and how it stands. */
export function DeadlineList({
  items,
  courses,
  now,
}: {
  items: Assignment[];
  /** Known courses; work of a course that is gone is listed without a link. */
  courses: Course[] | null;
  now: number;
}) {
  return (
    <ul className="divide-y divide-line">
      {items.map((a) => {
        const tone = deadlineTone(a, now);
        const [day, month] = formatDay(new Date(a.personal_deadline!).toISOString()).split(" ");
        const href = deadlineHref(a, courses);
        return (
          <li
            key={a.id}
            className="grid grid-cols-[2.75rem_minmax(0,1fr)] items-center gap-x-3.5 gap-y-0.5 py-3 first:pt-0 last:pb-0 sm:grid-cols-[2.75rem_minmax(0,1fr)_auto]"
          >
            <span
              aria-hidden="true"
              className={`row-span-2 border-t-[3px] bg-sunken py-1 text-center leading-none sm:row-span-1 ${LEAF[tone] ?? "border-brand text-ink"}`}
            >
              <span className="block font-serif text-lg leading-none font-semibold">{day}</span>
              <span className="mt-0.5 block text-2xs leading-none font-medium">{month}</span>
            </span>
            <span className="min-w-0">
              {href ? (
                <Link href={href} className="font-medium text-ink hover:text-brand hover:underline">
                  {a.title}
                </Link>
              ) : (
                <span className="text-ink">{a.title} · Course unavailable</span>
              )}
              {a.course ? (
                <span className="block text-xs text-muted">
                  {a.course.course_number} {a.course.title}
                </span>
              ) : null}
            </span>
            <span
              className={`col-start-2 text-xs sm:col-start-3 sm:text-right ${STATE[tone] ?? "text-muted"}`}
            >
              {deadlineState(a, now)} · {formatDeadline(a.personal_deadline)}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
