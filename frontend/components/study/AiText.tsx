import { inlineSpans, textBlocks } from "@/lib/study.mjs";

function Inline({ text }: { text: string }) {
  return (
    <>
      {inlineSpans(text).map((span, i) =>
        span.strong ? (
          <strong key={i} className="font-semibold text-ink">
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
    <div className="reading space-y-3 break-words">
      {textBlocks(text).map((block, i) => {
        if (block.type === "heading")
          return (
            <h4 key={i} className="pt-1 font-serif text-lg leading-snug font-semibold text-ink">
              <Inline text={block.text} />
            </h4>
          );
        if (block.type === "list") {
          const List = block.ordered ? "ol" : "ul";
          return (
            <List
              key={i}
              className={`space-y-1.5 pl-5 marker:text-muted ${block.ordered ? "list-decimal" : "list-disc"}`}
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
