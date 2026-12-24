"use client";

import { useOnline } from "@/components/layout/Connectivity";
import type { CourseSpecifications, OfficialSyllabus } from "@/lib/api/courses";
import { specificationRows, syllabusView, type SyllabusSection } from "@/lib/syllabus.mjs";
import { safeSourceUrl } from "@/lib/workspace.mjs";

function SourceAnchor({ href, children }: { href: string | null; children: React.ReactNode }) {
  const online = useOnline();
  const safe = href ? safeSourceUrl(href) : null;
  if (!safe) return null;
  return (
    <a
      href={safe}
      target="_blank"
      rel="noreferrer noopener"
      className="text-xs text-stone-600 underline"
    >
      {children}
      {online ? "" : " (needs internet)"}
    </a>
  );
}

function Section({ section }: { section: SyllabusSection }) {
  switch (section.kind) {
    case "heading": {
      const Tag = `h${section.level}` as "h3" | "h4" | "h5" | "h6";
      const size = section.level <= 3 ? "text-base" : "text-sm";
      return (
        <Tag className={`mt-4 font-semibold text-stone-900 first:mt-0 ${size}`}>{section.text}</Tag>
      );
    }
    case "list":
      return (
        <ul className="ml-5 list-disc space-y-1 text-sm text-stone-700">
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
        <div className="max-w-full overflow-x-auto">
          <table className="min-w-full border-collapse text-left text-sm text-stone-700">
            {head ? (
              <thead>
                <tr>
                  {head.cells.map((cell, i) => (
                    <th
                      key={i}
                      scope="col"
                      className="border-b border-stone-200 px-2 py-1 font-medium"
                    >
                      {cell}
                    </th>
                  ))}
                </tr>
              </thead>
            ) : null}
            <tbody>
              {body.map((row, r) => (
                <tr key={r} className="border-b border-stone-100">
                  {row.cells.map((cell, i) => (
                    <td key={i} className="px-2 py-1">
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
      return <p className="text-sm text-stone-700">{section.text}</p>;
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
      <div className="space-y-2" role="note">
        <p className="text-sm text-stone-600">{view.message}</p>
        <SourceAnchor href={view.sourceUrl}>{view.linkLabel}</SourceAnchor>
      </div>
    );
  }
  return (
    <article aria-label="Syllabus from the source" className="min-w-0 space-y-2">
      {view.kind === "structured"
        ? view.sections.map((section, i) => <Section key={i} section={section} />)
        : view.paragraphs.map((text, i) => (
            <p key={i} className="text-sm text-stone-700">
              {text}
            </p>
          ))}
      {view.kind === "text" ? <p className="text-xs text-amber-800">{view.note}</p> : null}
      <p className="pt-2">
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
    <details className="rounded-xl border border-stone-200/80 bg-white px-5 py-3 shadow-[0_1px_2px_rgb(0_0_0/0.04)] lg:col-span-2">
      <summary className="cursor-pointer rounded text-sm font-semibold text-stone-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-500">
        Course specifications
      </summary>
      <dl className="mt-3 grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[12rem_1fr]">
        {rows.map((row) => (
          <div key={row.label} className="contents">
            <dt className="text-stone-500">{row.label}</dt>
            <dd className="min-w-0 break-words text-stone-800">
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
