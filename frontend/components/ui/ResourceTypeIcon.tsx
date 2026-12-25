import { Icon, type IconName } from "@/components/ui/Icon";

const GREEN = "bg-brand-soft text-brand";
const PLUM = "bg-plum-soft text-plum";
const BLUE = "bg-info-soft text-info";
const CLAY = "bg-clay-soft text-clay";
const PLAIN = "bg-sunken text-muted";

/** One mark per kind of material: notes green, recordings plum, reading blue, work clay. */
const TYPES: Record<string, [IconName, string]> = {
  syllabus: ["reading", BLUE],
  reading: ["reading", BLUE],
  lecture_notes: ["notes", GREEN],
  recitation_notes: ["notes", GREEN],
  worked_example: ["notes", GREEN],
  lecture_video: ["video", PLUM],
  recitation_video: ["video", PLUM],
  lecture_audio: ["audio", PLUM],
  captions: ["captions", PLAIN],
  problem_set: ["problem", CLAY],
  problem_set_solution: ["check", CLAY],
  project: ["problem", CLAY],
  exam: ["exam", CLAY],
  exam_solution: ["check", CLAY],
  exam_supplement: ["exam", CLAY],
  tool: ["tool", PLAIN],
};

/** Decorative: the category is always written next to it. */
export function ResourceTypeIcon({ category }: { category: string }) {
  const [name, colours] = TYPES[category] ?? ["resources", PLAIN];
  return (
    <span
      aria-hidden="true"
      className={`grid size-8 shrink-0 place-items-center rounded-lg ${colours}`}
    >
      <Icon name={name} className="size-4.5" />
    </span>
  );
}
