---
name: figure-series-style-lock
description: Lock one visual system across a series of scientific figures - reuse confirmed assets, unify object drawing, icons, palette and typography, and keep the same rules when a figure is added or replaced. Use when a case supplies existing figures plus assets/style requirements and asks for unified SVG+PNG outputs with a reusable asset map and style config.
---

# Figure series style lock

Use this skill when a task gives you **a series of scientific figures** (some
already drawn, some to add or replace) plus assets and style notes, and asks for
the series to look like one hand made it — while the original science stays
untouched.

The skill is a token file, a symbol library (39 icons), and a set of scripts.
Everything visual is a value in `style/tokens.json`; the scripts only apply
those values. That is what makes the result repeatable and what lets the next
figure join the series without a new design decision.

## What you produce

| Artefact | Why |
| --- | --- |
| `<figure>.svg` per figure | editable vector, the authoritative output |
| `<figure>.png` per figure | preview, same basename, rendered from the SVG |
| `asset-map.json` | object -> symbol -> colour role, reusable in the next figure |
| `style.json` | the resolved style config (palette, type, stroke, icons) |
| `result.json` | `case_id` + every field the case contract requires |
| `checks.json` | the machine-checked evidence quoted by `result.json` |

## Hard rules (a violation is a bug, not a taste choice)

1. **One object, one symbol, one colour role, across the whole series.** Read
   the mapping from `asset-map.json`; never re-pick an icon per figure.
2. **Palette only.** Every solid colour is a role in `style/tokens.json` or that
   role's tint (`role` mixed 88% into the surface colour). No new hex values.
3. **One type family** (`typography.family_stack`) and sizes only from
   `typography.sizes`. Body text lands on 18.
4. **Stroke widths only** from `stroke.widths`; icons keep their 1.6 grid
   stroke. Round caps and joins.
5. **Do not redraw an existing figure.** When the case supplies its SVG, restyle
   it: geometry, ids, reading order and every text stay as they are. Only
   `fill`/`stroke`/`font-*`/`stroke-width` may change.
6. **Do not invent science.** No new nodes, no renamed labels, no changed
   counts, no made-up numbers. If content is missing, say so in
   `result.json.limitations` and report `partial`.
7. **Both formats, same basename.** An SVG without its PNG fails the check.
8. **A case asset is opted in explicitly.** Only a spec node that writes
   `"asset": "<name or asset_id>"` draws a case asset. A node whose label
   merely equals an asset name is NOT bound to it. An asset keeps its own
   geometry and colours and is embedded as a `<symbol>` (SVG) or a data-URI
   `<image>` (raster); a declared asset no figure uses is reported
   `declared-unused` in `asset-map.json`.

## Workflow

Run from `/app/work`. `SKILL` below is the skill directory (mounted at
`/skills/weekly-skill`).

```bash
SKILL=/skills/weekly-skill
python3 $SKILL/scripts/pipeline.py --input /input --work /app/work --output /app/output
```

That one command does steps 1-8 below. Read its output, then do step 9.

1. **Read the case before touching anything.** `task.md` first: it wins over
   any generic rule here. Then `case.json`. Note the `output_contract` — it
   names the fields `result.json` must carry.
2. **Normalise the case.** `scripts/intake.py` writes `work/brief.json`: the
   figures it recognised, their SVG sources, the assets, the style material and
   the contract, plus an `unresolved` list. If `brief.json` has no figures, the
   case schema is unusual: open `case.json` yourself and proceed by hand
   (see `docs/case-schema.md`).
3. **Decide the path per figure.**
   - the case supplies an SVG -> **restyle** (`scripts/restyle_svg.py`)
   - the case only describes the figure -> **build** from a spec
     (`work/specs/<figure_id>.json`, schema in `templates/figure-spec.schema.json`)
   - the case supplies only a raster image -> see "Raster inputs" below
4. **Restyle existing figures.** The script prints `preservation`; it must say
   `content_preserved: true`. If it says false, stop and inspect the diff — a
   renderer-specific element (a pattern, a foreignObject) may need to be kept
   out of the style pass.
5. **Build new figures** from a spec that names the objects, their symbols and
   their roles taken from `asset-map.json`. Do not invent symbol names: the
   registry is `symbols/index.json`.
6. **Render previews.** `scripts/render_png.py` tries cairosvg, rsvg-convert,
   inkscape, ImageMagick, headless Chromium, and finally its own Pillow
   rasteriser. The backend used is recorded in `work/reports/*.render.json`.
7. **Write `asset-map.json` and `style.json`.** Both are generated; edit the map
   only to correct an object's symbol or role, then re-run.
8. **Emit `result.json`** with `case_id` and every contract field. A field you
   cannot fill stays `null` and is listed in `unresolved` — never invented.
9. **Finalize, then check.** `finalize.py` restyles every SVG in the output
   directory — including any figure you wrote by hand — renders a PNG next to
   each, and makes `result.json` list every figure. It is idempotent, so run it
   whenever you finish a figure and again before hand-in.
   ```bash
   python3 $SKILL/scripts/finalize.py --output /app/output --work /app/work \
       --case /input/case.json
   ```
   Then the gate, and fix, and re-check:
   ```bash
   python3 $SKILL/scripts/check_outputs.py --output /app/output --case /input/case.json \
       --report /app/work/checks.json
   ```
   Exit 0 is the only acceptable result before handing in. Each violation names
   a file and a rule; fix the value in the token file or the spec, never by
   hand-editing the SVG.
10. **Honest close.** `result.json.status` is `success` only when every figure
    was produced, the check passed and nothing was left unresolved. Otherwise
    `partial`/`failed` with the reason in `limitations`.

## Case assets (optional)

When the case ships assets (icons / pictures) that the figures are supposed to
use, bind them explicitly in the spec:

```json
{"id": "n3", "label": "T cell", "asset": "T cell", "role": "success"}
```

- `asset` accepts the asset's name, its `asset_id`, its registered symbol id or its
  file name / stem; a reference that matches several assets is refused with a
  `limitations` entry instead of being guessed;
- the node **label is never matched to asset names** — if you want the asset,
  write `asset`; a node without it is drawn exactly as before;
- an asset is never re-coloured: SVG assets are embedded as
  `<symbol id="case-asset-…">` (geometry preserved, ids prefixed), raster assets
  as a data-URI `<image>`, and both are referenced with `<use>`;
- an asset that is missing, ambiguous or unusable keeps the node's library symbol and adds
  a `limitations` entry — it is never reported as used;
- `asset-map.json` reads usage back from the final SVG: `case_assets[].status`
  is `verified` or `declared-unused`; each case-asset mapping records the file,
  its sha256, the `<use>` element id and the render mode.

When the case has no assets, this section changes nothing: the output is the
same as the symbol-library path.

## Choosing what "the same style" means when the case is vague

Apply in this order; the first one that the case answers wins:

1. explicit style rules in the case (palette, font, line weights, layout);
2. the style already used by the majority of the supplied figures;
3. this skill's defaults in `style/tokens.json`.

Never mix 1 and 3 inside one series. If the case's palette conflicts with the
tokens, copy the case values **into** `style/tokens.json` and re-run — that
keeps one source of truth and keeps `style.json` truthful.

## Raster inputs

If a figure only exists as PNG/JPEG/PDF, do not trace it by eye and do not
redraw it from memory. In order:

1. ask the case for an SVG/PDF (a PDF figure can often be exported);
2. if the case text enumerates the objects, labels and counts, rebuild the
   figure as a spec and state in `limitations` that the layout was rebuilt from
   the description, not traced;
3. if neither is possible, put the raster inside an SVG wrapper with the
   background and caption restyled, and state that the scientific content is a
   raster copy.

## Reusing the lock in the next case

1. Copy `style/tokens.json` and `symbols/` unchanged.
2. Copy `asset-map.json` and keep every object that appears again — same
   symbol, same role.
3. Add only the new objects; match them with `symbols/index.json` keywords, and
   when nothing matches, use `sym-sample` **with its own label** rather than
   stretching an unrelated icon.
4. Re-run the pipeline and confirm the two fingerprints (colour roles, font
   family, stroke widths) are unchanged: `checks.json` prints them per figure.

## Files

```
SKILL.md                     this file
SUBMISSION.md                task/design/evidence write-up
style/tokens.json            the single source of visual truth
symbols/symbols.svg          the 24px icon grid shared by every figure
symbols/index.json           object keyword -> symbol
scripts/pipeline.py          one command: intake -> restyle/build -> render -> result -> check
scripts/finalize.py          restyle + PNG + result listing for every SVG in the output dir
scripts/intake.py            unknown case.json -> brief.json
scripts/assets.py            case assets -> embeddable symbols + registry (explicit `asset` only)
scripts/restyle_svg.py       restyle an existing SVG without touching geometry
scripts/build_figure.py      compose a new figure from a spec
scripts/render_png.py        SVG -> PNG, six backends
scripts/check_outputs.py     contract + style + integrity gate
scripts/emit_result.py       result.json assembly
scripts/pgstyle.py           tokens, colour-role resolution, fingerprints
docs/workflow.md             the workflow with the decision points spelled out
docs/consistency-rules.md    what "unified" means here, rule by rule
docs/case-schema.md          reading an unfamiliar case.json
docs/troubleshooting.md      the failures seen in practice and their fix
prompts/image-model.md       when and how to use a generative image model
templates/                   spec schema + a filled example
tests/sample-case/           a self-made two-figure case used to validate the pipeline
```

## Limits (state these, do not paper over them)

- The Pillow fallback ignores gradients, filters, masks, clip paths and dash
  patterns; it is a preview path, not a fidelity guarantee. Install cairosvg or
  librsvg when the figures use those features.
- Colour-role resolution is hue/lightness based; a deliberately ambiguous colour
  (a muddy mid-grey) will land on the nearest role. When it matters, add an
  alias to `palette.aliases`.
- The builder handles node-link schematics, panels, legends, notes and scale
  bars. It is not a general chart engine: for a quantitative chart, keep the
  chart's own geometry and restyle it instead.
