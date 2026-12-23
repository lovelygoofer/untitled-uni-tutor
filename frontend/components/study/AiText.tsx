import { inlineSpans, textBlocks } from "@/lib/study.mjs";

function Inline({ text }: { text: string }) {
  return (
    <>
      {inlineSpans(text).map((span, i) =>
        span.strong ? (
          <strong key={i} className="font-semibold text-stone-900">
            {span.text}
          </strong>
        ) : (
          <span key={i}>{span.text}</span>
        ),
      )}
    </>
  );
}

/** AI-written text as headings, lists and paragraphs. Rendered as text, never as HTML. */
export function AiText({ text }: { text: string }) {
  return (
    <div className="space-y-2 text-sm leading-relaxed break-words text-stone-700">
      {textBlocks(text).map((block, i) => {
        if (block.type === "heading")
          return (
            <h4 key={i} className="pt-1 text-sm font-semibold text-stone-900">
              <Inline text={block.text} />
            </h4>
          );
        if (block.type === "list") {
          const List = block.ordered ? "ol" : "ul";
          return (
            <List
              key={i}
              className={`space-y-1 pl-5 ${block.ordered ? "list-decimal" : "list-disc"}`}
            >
              {block.items.map((item, j) => (
                <li key={j}>
                  <Inline text={item} />
                </li>
              ))}
            </List>
          );
        }
        return (
          <p key={i}>
            <Inline text={block.text} />
          </p>
        );
      })}
    </div>
  );
}
