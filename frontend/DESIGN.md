# Interface design

The look is "chalkboard and paper": a board-green frame for navigation, white sheets on cool paper for work. Tokens and base styles are in `app/globals.css`; shared components are in `components/ui/`. Use them instead of raw palette classes (`gray-200`, `red-700`) or one-off styles.

## Colour

Colour carries meaning, and the text always says the same thing.

| Token                                              | Use                                                                         |
| -------------------------------------------------- | --------------------------------------------------------------------------- |
| `ink`, `body`, `muted`                             | Titles, text, supporting text                                               |
| `paper`, `surface`, `sunken`, `line`, `edge`       | Page, sheet, inset area, rules, control borders                             |
| `board`, `chalk`, `mark`                           | Navigation frame; `mark` (yellow) means "you are here"                      |
| `brand`                                            | Main actions, links, progress                                               |
| `ok`, `warn`, `danger`, `info` (each with `-soft`) | Done or saved; soon or needs attention; overdue or failed; AI and reference |
| `plum`, `clay`                                     | Recordings; assessed work (see `ResourceTypeIcon`)                          |

Text pairs meet 4.5:1 and control borders 3:1. Check both when changing a token.

## Type

System fonts only, so the app works without internet. Serif (`font-serif`) is for titles; sans is for the interface. Long course text uses the `reading` class (17px, 70 characters wide).

## Components

- `Panel`: `sheet` for primary content and forms, `open` (a ruled heading on the page) for supporting content. Avoid nesting sheets.
- `Button`: one `primary` per form or view; `secondary` by default; `quiet` and `danger` for row actions. `buttonClass()` styles links that act as buttons.
- `control`, `control-sm`, `link`: form fields and text links.
- `Notice`, `Loading`, `EmptyState`: messages, named loading states, and what to do next when there is nothing. Do not write bare status paragraphs.
- `StatusIndicator`, `Meter`, `ResourceTypeIcon`: states, counts, kinds of material. Completion labels and colours are in `components/assignments/status.ts`.

Keep the global focus outline visible, and check new screens at 360, 768, 1024 and 1440 px.
