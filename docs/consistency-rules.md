# Consistency rules

"Unified style" is not a feeling here. It is a short list of properties that can
be read off a file, checked mechanically, and quoted as evidence.

## 1. Colour: roles, not hex values

A figure may only use:

- a palette role from `style/tokens.json` (`ink`, `muted`, `rule`, `surface`,
  `panel`, `primary`, `secondary`, `accent`, `success`, `info`, `neutral`), or
- that role's **tint**: `role` mixed 88% into `surface`.

Anything else is a violation (`color_outside_palette`). The reason a tint is a
first-class value and not an exception: filled shapes (node boxes, panel
backgrounds) need a light fill that a stroke role cannot give, and computing it
from the role keeps one source of truth.

Semantics are fixed across the series:

| Role | Means |
| --- | --- |
| `ink` | text and connector lines |
| `muted` | secondary text, edge labels |
| `rule` | hairlines, panel outlines |
| `primary` | the subject of the figure |
| `secondary` | the counterpart / intervention |
| `success` | the read-out / the thing being measured |
| `accent`, `info`, `neutral` | remaining categories, in that order |

A role never changes meaning between figures. If figure 1 paints T cells
`primary`, figure 2 paints T cells `primary` too.

## 2. Type

- One family: `typography.family_stack`.
- Sizes only from `typography.sizes` (34/24/20/18/15/14).
- Body text sits on 18. The restyler anchors a figure's **median** text size to
  18 and scales the other sizes by the same ratio, then snaps to the scale, so
  two figures with different original hierarchies end up on the same ladder.

Why median and not "largest is title": in a figure whose largest text is a node
label, "largest is title" would turn the label into a headline. Median text is
body text in almost every figure.

## 3. Stroke

- Widths only 1 / 2 / 3 (`stroke.widths`).
- Icons keep their own 1.6 grid stroke; it is checked separately and never
  compared between figures, because a figure without icons cannot have it.
- Symbol definitions inside `<defs>` are skipped by the style pass: the icon
  grid is a separate system from the figure's stroke ladder, and snapping a
  symbol's 1.6px stroke to 2px would silently break the icon grid.
- Round caps and joins everywhere.

## 4. Geometry and layout

- Canvas margins 64, gutter 32, corner radius 12, icon box 40 on a 24 grid.
- Panel label upper-left; legend at the bottom; notes at the bottom, left.
- Figures in one series keep the same canvas aspect unless the case says
  otherwise.

## 5. Content preservation

For a restyled figure the check is machine-verifiable: the census of `text`
nodes, the set of ids, and the count of every geometry element must be identical
before and after. The only additions are the style block and the background
rectangle, both tagged with ids the checker excludes.

For a built figure the spec is the record: `node_count`, panel ids and the
symbol list are written to `work/reports/<figure>.build.json`.

## 6. What is deliberately *not* enforced

- **Exact colour sets across figures.** A figure can legitimately use three
  roles and another five. The check compares them with a Jaccard ratio and only
  complains below 0.5, which catches "a different palette per figure" without
  punishing "one figure needed an extra category".
- **Pixel similarity.** Two figures are not supposed to look alike; they are
  supposed to look like they belong together.
- **Chart geometry.** A chart keeps its own axes and marks; this skill changes
  its paint and type, not its data.
