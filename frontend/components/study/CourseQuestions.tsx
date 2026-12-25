"use client";

import { Fragment, useId, useMemo, useRef, useState } from "react";

import { ResourceAccess } from "@/components/courses/ResourceAccess";
import { Button } from "@/components/ui/Button";
import { Loading } from "@/components/ui/Loading";
import { Notice } from "@/components/ui/Notice";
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
    <sup className="mx-0.5 font-sans text-2xs">
      [
      {ids.map((id, i) => (
        <Fragment key={id}>
          {i ? ", " : ""}
          <a
            href={`#${sourceAnchor(entry.id, id)}`}
            className="font-semibold text-info underline"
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
    <p className="reading break-words whitespace-pre-line text-ink">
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
    <ol
      className="mt-5 divide-y divide-line border-y border-line"
      aria-label="Cited course sources"
    >
      {response.sources.map((source) => {
        const resource = resources.get(source.resource_id);
        return (
          <li
            key={source.id}
            id={sourceAnchor(entry.id, source.id)}
            className="grid scroll-mt-6 grid-cols-[2rem_minmax(0,1fr)] gap-x-3 px-1 py-3 text-xs target:bg-info-soft"
          >
            <span className="grid size-7 place-items-center rounded-lg bg-info-soft text-2xs font-semibold text-info">
              {source.id}
            </span>
            <div className="min-w-0 break-words">
              {resource ? (
                <ResourceAccess resource={resource} label={source.resource_title}>
                  {source.location.label ? <span>{source.location.label}</span> : null}
                </ResourceAccess>
              ) : (
                <>
                  <span className="font-medium text-ink">{source.resource_title}</span>
                  {source.location.label ? (
                    <span className="block text-muted">{source.location.label}</span>
                  ) : null}
                </>
              )}
              <blockquote className="mt-2 border-l-[3px] border-line pl-3 font-serif text-sm text-body">
                {source.excerpt}
              </blockquote>
            </div>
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
    <li className="rounded-lg border border-line bg-surface px-4 py-4 sm:px-5">
      <p className="text-xs font-semibold text-muted">Question</p>
      <p className="mt-0.5 font-serif text-xl leading-snug break-words whitespace-pre-line text-ink">
        {entry.question}
      </p>
      <div className="mt-4">
        {!response && !failure ? (
          <Loading label="Searching this course's materials and drafting an answer…" lines={2} />
        ) : null}
        {failure ? (
          <Notice tone="error" role="alert">
            <p className="font-medium">No answer: {failure.title}</p>
            {failure.message ? <p className="mt-0.5 break-words">{failure.message}</p> : null}
          </Notice>
        ) : null}
        {response && verdict?.kind === "answered" ? (
          <>
            <p className="mb-1.5 text-xs font-semibold text-ok">Answer from course materials</p>
            <Answer entry={entry} response={response} />
            <Sources entry={entry} response={response} resources={resources} />
          </>
        ) : null}
        {response && verdict?.kind === "insufficient" ? (
          <Notice tone="warning">
            <p className="font-medium">Not enough evidence in this course to answer.</p>
            <p className="mt-0.5 text-xs">{verdict.message}</p>
          </Notice>
        ) : null}
        {response && verdict?.kind === "invalid" ? (
          <Notice tone="error" role="alert">
            {verdict.message}
          </Notice>
        ) : null}
      </div>
      {response ? (
        <p className="mt-4 text-2xs break-words text-muted">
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
      <Panel title="Ask about this course" icon="ask">
        <form onSubmit={ask} className="space-y-2">
          <label htmlFor={fieldId} className="block text-xs text-muted">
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
            className="control resize-y"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted">
              {question.length}/{MAX_QUESTION_CHARS}
            </span>
            <Button
              type="submit"
              variant="primary"
              size="md"
              disabled={pending || !trimmed || Boolean(aiNotice)}
              aria-busy={pending}
            >
              {pending ? "Asking…" : "Ask"}
            </Button>
          </div>
          {aiNotice ? (
            <Notice tone="warning" role="note">
              Course Q&amp;A is unavailable: {aiNotice}
            </Notice>
          ) : null}
        </form>
      </Panel>
      {visible.length ? (
        <ol className="space-y-5" aria-label="Questions asked in this session">
          {visible.map((entry) => (
            <EntryView key={entry.id} entry={entry} resources={byId} />
          ))}
        </ol>
      ) : (
        <p className="text-muted">
          No questions yet. Ask about anything covered by this course&apos;s materials.
        </p>
      )}
    </div>
  );
}
