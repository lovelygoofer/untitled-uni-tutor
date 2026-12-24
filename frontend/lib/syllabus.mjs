/**
 * The source syllabus and course specifications (#80). Pure helpers: the
 * components render their output as text only, never as HTML.
 */

/**
 * Consecutive list items become one list and consecutive table rows one table.
 * Source heading levels are shifted so the highest becomes `topLevel` (the panel
 * title is an h2), keeping their relative depth and staying within h6.
 */
export function syllabusSections(blocks, topLevel = 3) {
  const list = Array.isArray(blocks) ? blocks : [];
  const levels = list.filter((b) => b?.kind === "heading").map((b) => Number(b.level) || 6);
  const shallowest = levels.length ? Math.min(...levels) : 1;
  const sections = [];
  for (const block of list) {
    if (!block || typeof block !== "object") continue;
    const last = sections[sections.length - 1];
    if (block.kind === "heading" && block.text) {
      const level = Math.min(6, topLevel + ((Number(block.level) || 6) - shallowest));
      sections.push({ kind: "heading", level, text: block.text });
    } else if (block.kind === "list_item" && block.text) {
      if (last?.kind === "list") last.items.push(block.text);
      else sections.push({ kind: "list", items: [block.text] });
    } else if (block.kind === "table_row" && Array.isArray(block.cells)) {
      const row = { cells: block.cells.map(String), header: Boolean(block.header) };
      if (last?.kind === "table") last.rows.push(row);
      else sections.push({ kind: "table", rows: [row] });
    } else if (block.text) {
      sections.push({ kind: "paragraph", text: block.text });
    }
  }
  return sections;
}

/** What the Syllabus tab shows for `official_syllabus` (missing on older backends). */
export function syllabusView(official, courseUrl) {
  if (official?.status === "available") {
    const sections = syllabusSections(official.blocks);
    if (sections.length) {
      return { kind: "structured", sections, sourceUrl: official.source_url };
    }
    if (official.text) {
      return {
        kind: "text",
        paragraphs: official.text.split(/\n+/).filter((line) => line.trim()),
        sourceUrl: official.source_url,
        note: "This import kept the syllabus text without its headings. Refresh the course from the source to restore them.",
      };
    }
  }
  return {
    kind: "unavailable",
    sourceUrl: official?.source_url ?? courseUrl ?? null,
    message:
      (official?.reason ?? "The syllabus could not be read from the imported course.") +
      " Nothing else is shown in its place.",
    linkLabel: official?.item_id
      ? "Open the syllabus page on OCW"
      : "Look for it on the course site",
  };
}

/** Label/value rows for the Course specifications disclosure, skipping empty facts. */
export function specificationRows(specs) {
  if (!specs) return [];
  const join = (values) => (Array.isArray(values) ? values.filter(Boolean).join(", ") : "");
  const rows = [
    ["Course number", specs.course_number ?? ""],
    ["Also listed as", join(specs.extra_course_numbers)],
    ["As taught in", [specs.term, specs.year].filter(Boolean).join(" ")],
    ["Level", specs.level ?? ""],
    ["Instructors", join(specs.instructors)],
    ["Departments", join(specs.departments)],
    ["Topics", Array.isArray(specs.topics) ? specs.topics.filter(Boolean) : []],
    ["Learning resource types", join(specs.learning_resource_types)],
  ];
  return rows
    .filter(([, value]) => (Array.isArray(value) ? value.length : String(value).trim()))
    .map(([label, value]) => ({ label, value }));
}
