"use client";

import { Fragment, useId, useMemo, useRef, useState } from "react";

import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import type { Resource } from "@/lib/api/courses";
import { askCourse, type CourseAnswer } from "@/lib/api/study";
import { createMutationGate } from "@/lib/assignments.mjs";
import {
  citationSegments,
  classifyAnswer,
  formatTokens,
  MAX_QUESTION_CHARS,
  sourceAnchor,
  studyError,
} from "@/lib/study.mjs";

interface Entry {
  id: string;
  courseId: string;
  question: string;
  response: CourseAnswer | null;
  failure: ReturnType<typeof studyError> | null;
}

function Citations({ entry, ids }: { entry: Entry; ids: string[] }) {
  return (
    <sup className="mx-0.5 text-[0.7rem]">
      [
      {ids.map((id, i) => (
        <Fragment key={id}>
          {i ? ", " : ""}
          <a
            href={`#${sourceAnchor(entry.id, id)}`}
            className="font-medium text-stone-900 underline"
            aria-label={`Source ${id}`}
          >
            {id}
          </a>
        </Fragment>
      ))}
      ]
    </sup>
  );
}

function Answer({ entry, response }: { entry: Entry; response: CourseAnswer }) {
  return (
    <p className="text-sm leading-relaxed break-words whitespace-pre-line text-stone-800">
      {citationSegments(response.answer ?? "", response.sources).map((segment, i) =>
        segment.type === "cite" ? (
          <Citations key={i} entry={entry} ids={segment.ids} />
        ) : (
          <span key={i}>{segment.text}</span>
        ),
      )}
    </p>
  );
}

function Sources({
  entry,
  response,
  resources,
}: {
  entry: Entry;
  response: CourseAnswer;
  resources: Map<string, Resource>;
}) {
  return (
    <ol className="mt-3 space-y-2" aria-label="Cited course sources">
      {response.sources.map((source) => {
        const resource = resources.get(source.resource_id);
        return (
          <li
            key={source.id}
            id={sourceAnchor(entry.id, source.id)}
            className="scroll-mt-6 rounded-lg border border-stone-200 bg-stone-50 p-3 text-xs target:border-stone-500"
          >
            <p className="font-medium break-words text-stone-800">
              <span className="mr-1 rounded bg-stone-200 px-1 py-0.5 text-stone-700">
                {source.id}
              </span>
              {resource ? (
                <ResourceAccess resource={resource} label={source.resource_title} />
              ) : (
                <span>{source.resource_title}</span>
              )}
              {source.location.label ? (
                <span className="ml-1 font-normal text-stone-500">· {source.location.label}</span>
              ) : null}
            </p>
            <blockquote className="mt-1 border-l-2 border-stone-300 pl-2 break-words text-stone-600">
              {source.excerpt}
            </blockquote>
          </li>
        );
      })}
    </ol>
  );
}

function EntryView({ entry, resources }: { entry: Entry; resources: Map<string, Resource> }) {
  const { response, failure } = entry;
  const verdict = response ? classifyAnswer(response) : null;
  const tokens = formatTokens(response?.usage);
  return (
    <li className="rounded-xl border border-stone-200 bg-white p-4">
      <p className="text-xs font-medium tracking-wide text-stone-500 uppercase">Question</p>
      <p className="mt-0.5 text-sm break-words whitespace-pre-line text-stone-900">
        {entry.question}
      </p>
      <div className="mt-3">
        {!response && !failure ? (
          <p role="status" className="text-sm text-stone-500">
            Searching this course&apos;s materials and drafting an answer…
          </p>
        ) : null}
        {failure ? (
          <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
            <p className="font-medium">No answer: {failure.title}</p>
            {failure.message ? <p className="mt-0.5 break-words">{failure.message}</p> : null}
          </div>
        ) : null}
        {response && verdict?.kind === "answered" ? (
          <>
            <p className="mb-1 text-xs font-medium tracking-wide text-emerald-800 uppercase">
              Answer from course materials
            </p>
            <Answer entry={entry} response={response} />
            <Sources entry={entry} response={response} resources={resources} />
          </>
        ) : null}
        {response && verdict?.kind === "insufficient" ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            <p className="font-medium">Not enough evidence in this course to answer.</p>
            <p className="mt-0.5 text-xs">{verdict.message}</p>
          </div>
        ) : null}
        {response && verdict?.kind === "invalid" ? (
          <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
            {verdict.message}
          </div>
        ) : null}
      </div>
      {response ? (
        <p className="mt-3 border-t border-stone-100 pt-2 text-xs break-words text-stone-500">
          Searched {response.resources_searched} resource
          {response.resources_searched === 1 ? "" : "s"} with text
          {response.resources_without_text
            ? ` (${response.resources_without_text} without usable text)`
            : ""}
          {response.provider ? ` · ${response.provider} · ${response.model}` : " · no AI call"}
          {response.removed_citations
            ? ` · ${response.removed_citations} invalid citation${response.removed_citations === 1 ? "" : "s"} removed`
            : ""}
          {tokens ? ` · ${tokens}` : ""} · {response.prompt_version}
        </p>
      ) : null}
    </li>
  );
}

/** Ask questions answered only from this course's extracted materials, with citations. */
export function CourseQuestions({
  courseId,
  resources,
  aiNotice,
}: {
  courseId: string;
  resources: Resource[];
  aiNotice: string | null;
}) {
  const [question, setQuestion] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [pending, setPending] = useState(false);
  const gate = useMemo(() => createMutationGate(), []);
  const counter = useRef(0);
  const fieldId = useId();
  const byId = useMemo(() => new Map(resources.map((r) => [r.id, r])), [resources]);
  const trimmed = question.trim();

  async function ask(event: React.FormEvent) {
    event.preventDefault();
    if (gate.isBusy() || !trimmed || trimmed.length > MAX_QUESTION_CHARS) return;
    counter.current += 1;
    const entry: Entry = {
      id: `${counter.current}`,
      courseId,
      question: trimmed,
      response: null,
      failure: null,
    };
    const update = (patch: Partial<Entry>) =>
      setEntries((list) => list.map((e) => (e.id === entry.id ? { ...e, ...patch } : e)));
    setPending(true);
    setEntries((list) => [entry, ...list]);
    try {
      await gate.run(async () => {
        const response = await askCourse(courseId, entry.question);
        update({ response });
        setQuestion("");
      });
    } catch (e) {
      update({ failure: studyError(e) });
    } finally {
      setPending(false);
    }
  }

  // Entries always belong to this course; a different course gets a fresh component.
  const visible = entries.filter((e) => e.courseId === courseId);

  return (
    <div className="space-y-4">
      <Panel title="Ask about this course" icon="courses">
        <form onSubmit={ask} className="space-y-2">
          <label htmlFor={fieldId} className="block text-xs text-stone-600">
            Questions are answered only from this course&apos;s saved and extracted materials, with
            citations. Answers are not saved.
          </label>
          <textarea
            id={fieldId}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={pending}
            rows={3}
            maxLength={MAX_QUESTION_CHARS}
            placeholder="e.g. What is the base case of a recursive function?"
            className="w-full resize-y rounded-lg border border-stone-300 px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-stone-900"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-stone-500">
              {question.length}/{MAX_QUESTION_CHARS}
            </span>
            <Button
              type="submit"
              disabled={pending || !trimmed || Boolean(aiNotice)}
              aria-busy={pending}
            >
              {pending ? "Asking…" : "Ask"}
            </Button>
          </div>
          {aiNotice ? (
            <p role="note" className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
              Course Q&amp;A is unavailable: {aiNotice}
            </p>
          ) : null}
        </form>
      </Panel>
      {visible.length ? (
        <ol className="space-y-3" aria-label="Questions asked in this session">
          {visible.map((entry) => (
            <EntryView key={entry.id} entry={entry} resources={byId} />
          ))}
        </ol>
      ) : (
        <p className="text-sm text-stone-500">
          No questions yet. Ask about anything covered by this course&apos;s materials.
        </p>
      )}
    </div>
  );
}
