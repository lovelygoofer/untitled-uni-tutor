import type { CourseSpecifications, OfficialSyllabus, SyllabusBlock } from "./api/courses";

export type SyllabusSection =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "table"; rows: { cells: string[]; header: boolean }[] };

export function syllabusSections(
  blocks: SyllabusBlock[] | null | undefined,
  topLevel?: number,
): SyllabusSection[];

export type SyllabusView =
  | { kind: "structured"; sections: SyllabusSection[]; sourceUrl: string | null }
  | { kind: "text"; paragraphs: string[]; sourceUrl: string | null; note: string }
  | { kind: "unavailable"; sourceUrl: string | null; message: string; linkLabel: string };

export function syllabusView(
  official: OfficialSyllabus | null | undefined,
  courseUrl: string | null | undefined,
): SyllabusView;

export function specificationRows(
  specs: CourseSpecifications | null | undefined,
): { label: string; value: string | string[] }[];
