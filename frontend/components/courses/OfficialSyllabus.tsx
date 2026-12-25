"use client";

import { useOnline } from "@/components/layout/Connectivity";
import { Notice } from "@/components/ui/Notice";
import type { CourseSpecifications, OfficialSyllabus } from "@/lib/api/courses";
import { specificationRows, syllabusView, type SyllabusSection } from "@/lib/syllabus.mjs";
import { safeSourceUrl } from "@/lib/workspace.mjs";

function SourceAnchor({ href, children }: { href: string | null; children: React.ReactNode }) {
  const online = useOnline();
  const safe = href ? safeSourceUrl(href) : null;
  if (!safe) return null;
  return (
    <a href={safe} target="_blank" rel="noreferrer noopener" className="link text-xs">
      {children}
      {online ? "" : " (needs internet)"}
    </a>
  );
}

function Section({ section }: { section: SyllabusSection }) {
  switch (section.kind) {
    case "heading": {
      const Tag = `h${section.level}` as "h3" | "h4" | "h5" | "h6";
      const size =
        section.level <= 3
          ? "mt-8 border-b border-line pb-1 font-serif text-xl"
          : "mt-5 font-serif text-lg";
      return <Tag className={`font-semibold text-ink first:mt-0 ${size}`}>{section.text}</Tag>;
    }
    case "list":
      return (
        <ul className="ml-5 list-disc space-y-1 marker:text-muted">
          {section.items.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      );
    case "table": {
      const [first, ...rest] = section.rows;
      const head = first?.header ? first : null;
      const body = head ? rest : section.rows;
      return (
        <div
          className="my-4 max-w-full overflow-x-auto border border-line"
          tabIndex={0}
          role="group"
          aria-label="Table"
        >
          <table className="min-w-full border-collapse text-left text-sm">
            {head ? (
              <thead className="bg-sunken text-ink">
                <tr>
                  {head.cells.map((cell, i) => (
                    <th
                      key={i}
                      scope="col"
                      className="border-b border-line px-3 py-2 font-semibold"
                    >
                      {cell}
                    </th>
                  ))}
                </tr>
              </thead>
            ) : null}
            <tbody>
              {body.map((row, r) => (
                <tr key={r} className="border-b border-line align-top last:border-0">
                  {row.cells.map((cell, i) => (
                    <td key={i} className="px-3 py-2">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    default:
      return <p>{section.text}</p>;
  }
}

/** The source's syllabus page as text, in source order, with a link to the original. */
export function OfficialSyllabusContent({
  official,
  courseUrl,
}: {
  official: OfficialSyllabus | undefined;
  courseUrl: string;
}) {
  const view = syllabusView(official, courseUrl);
  if (view.kind === "unavailable") {
    return (
      <Notice tone="neutral" role="note">
        <p>{view.message}</p>
        <p className="mt-1">
          <SourceAnchor href={view.sourceUrl}>{view.linkLabel}</SourceAnchor>
        </p>
      </Notice>
    );
  }
  return (
    <article aria-label="Syllabus from the source" className="reading min-w-0 space-y-3">
      {view.kind === "structured"
        ? view.sections.map((section, i) => <Section key={i} section={section} />)
        : view.paragraphs.map((text, i) => <p key={i}>{text}</p>)}
      {view.kind === "text" ? <Notice tone="warning">{view.note}</Notice> : null}
      <p className="border-t border-line pt-3">
        <SourceAnchor href={view.sourceUrl}>Open the original syllabus on OCW</SourceAnchor>
      </p>
    </article>
  );
}

/** Catalogue facts about the course, in a keyboard-accessible disclosure. */
export function CourseSpecificationsDisclosure({
  specs,
}: {
  specs: CourseSpecifications | undefined;
}) {
  const rows = specificationRows(specs);
  if (!rows.length) return null;
  return (
    <details className="rounded-lg border border-line bg-surface px-4 py-3 sm:px-5">
      <summary className="font-serif text-lg font-semibold text-ink">Course specifications</summary>
      <dl className="mt-3 grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">
        {rows.map((row) => (
          <div key={row.label} className="contents">
            <dt className="text-xs text-muted sm:pt-0.5">{row.label}</dt>
            <dd className="min-w-0 break-words text-ink">
              {Array.isArray(row.value) ? (
                <ul className="space-y-0.5">
                  {row.value.map((v) => (
                    <li key={v}>{v}</li>
                  ))}
                </ul>
              ) : (
                row.value
              )}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 flex flex-wrap gap-3">
        <SourceAnchor href={specs?.original_url ?? null}>Course on OCW</SourceAnchor>
        <SourceAnchor href={specs?.license_url ?? null}>License</SourceAnchor>
      </p>
    </details>
  );
}
