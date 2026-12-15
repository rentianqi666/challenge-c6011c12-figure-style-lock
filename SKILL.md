---
name: figure-series-style-lock
description: Lock one visual system across a series of scientific figures - use the assets and style rules the case supplies, keep object drawing, icons, palette and typography consistent, and keep the same rules when a figure is added or replaced. Use when a case supplies existing figures plus assets/style requirements and asks for unified SVG+PNG outputs with a reusable asset map and style config.
---

# Figure series style lock

Use this skill when a task gives you **a series of scientific figures** (some
already drawn, some to add or replace) plus assets and style notes, and asks for
the series to look like one hand made it — while the original science stays
untouched.

The skill is a token file, a 39-icon library, an asset registry, and a set of
scripts. What the **case** supplies (its assets, its explicit style rules, its
reference image) takes precedence; the token file and the icon library are the
fallback, not the answer.

## What you produce

| Artefact | Why |
| --- | --- |
| `<figure>.svg` per figure | editable vector, the authoritative output |
| `<figure>.png` per figure | preview, same basename, rendered from the SVG |
| `asset-map.json` | object -> symbol -> colour role, **read back from the finished SVG** |
| `style.json` | the resolved style config, with the provenance of every override |
| `result.json` | `case_id` + every field the case contract requires + `contract_report` |
| `checks.json` | the machine-checked evidence quoted by `result.json` |

## Hard rules (a violation is a bug, not a taste choice)

1. **A case asset the figure needs must actually be rendered.** If the case ships
   an icon or picture, pass it to a node as `"asset": "<name or asset_id>"` (or
   give the node the asset's exact label). The asset keeps its own geometry and
   colours and is embedded as a `<symbol>`/`<image>`. Writing its path into
   `asset-map.json` without rendering it is not using it.
2. **The case's style wins**: explicit rules > reference image > the existing
   figures > this skill's default tokens. `style.json.override` records where
   each changed value came from; never silently keep the default when the case
   said otherwise.
3. **One object, one symbol, one colour role, across the whole series.** The
   mapping is read back from the `<use>` elements in the finished figures; a
   declared case asset that no figure uses is marked `declared-unused`.
4. **Palette only.** Every solid colour is a role in `style/tokens.json` or that
   role's tint (`role` mixed 88% into the surface colour). No new hex values.
5. **One type family** (`typography.family_stack`) and sizes only from
   `typography.sizes`. Body text lands on 18.
6. **Stroke widths only** from `stroke.widths`; icons keep their 1.6 grid
   stroke. Round caps and joins.
7. **Do not redraw an existing figure.** When the case supplies its SVG, restyle
   it: geometry attributes, ids, every text, text positions and the root layout
   (viewBox/width/height) must stay identical. Only `fill`/`stroke`/`font-*`/
   `stroke-width` may change.
8. **Do not flatten effects.** Gradients, patterns, masks, filters and embedded
   images are preserved; they may encode data. They are listed for manual review
   in `reports/<figure>.restyle.json`.
9. **Do not invent science.** No new nodes, no renamed labels, no changed
   counts, no made-up numbers. If content is missing, say so in
   `result.json.limitations` and report `partial`.
10. **Both formats, same basename.** An SVG without its PNG fails the check.
11. **Honest status.** `result.json.status` is `success` only when every figure
    has an SVG and a PNG, `check_outputs.py` exits 0, the contract report has no
    missing field, and `unresolved` is empty. Anything else is `partial` or
    `failed`, with the reason recorded.

## Workflow

Run from `/app/work`. `SKILL` below is the skill directory (mounted at
`/skills/weekly-skill`).

```bash
SKILL=/skills/weekly-skill
python3 $SKILL/scripts/pipeline.py --input /input --work /app/work --output /app/output
```

One command does steps 1-8. Read its output, fix what `unresolved` names, then
step 9.

Exit codes: **0** success, **4** partial (some figure missing or a check
failed), **2** failed (no figure produced), **1** checker failed, **3** a
restyle changed the content signature.

1. **Read the case before touching anything.** `task.md` first: it wins over
   any generic rule here. Then `case.json`. Note the `output_contract` — the
   checker understands `required_fields` / `required` / `fields` /
   `properties` / `items` and dotted paths such as `figures[].svg`.
2. **Normalise the case.** `scripts/intake.py` writes `work/brief.json`: the
   figures it recognised, their SVG sources, the assets, the style material and
   the contract, plus an `unresolved` list. If `brief.json` has no figures, the
   case schema is unusual: open `case.json` yourself and proceed by hand
   (see `docs/case-schema.md`).
3. **Style.** `extract_style.py` reads explicit rules and reference images into
   a tokens override with provenance (`work/style.override.json`,
   `style.json.override`). It will not turn a sentence into a font name; if a
   value looks like prose it is ignored and stays as the default.
4. **Assets.** `assets.py` registers every case asset as an SVG symbol
   (`case-asset-<id>`), SVG assets keeping their own markup, raster assets as a
   data-URI `<image>`. `work/assets-registry.json` records path, sha256, kind.
5. **Decide the path per figure.**
   - the case supplies an SVG -> **restyle** (`scripts/restyle_svg.py`)
   - the case only describes the figure -> **build** from a spec
     (`work/specs/<figure_id>.json`, schema in `templates/figure-spec.schema.json`)
   - the case supplies only a raster image -> `scripts/wrap_raster.py`
6. **Restyle existing figures.** The audit compares texts, ids, geometry
   attributes, text positions and layout before/after. `content_preserved` is
   the AND of those; `manual_review_required` flags preserved effects.
7. **Build new figures** from a spec that names the objects, their case assets
   (`"asset": "T cell"`) or library symbols (`"symbol": "sym-cell"`), and their
   roles. Do not invent symbol names: the registry is `symbols/index.json`.
8. **Write `asset-map.json` and `style.json`.** Both are generated from the
   finished artefacts; never hand-write a mapping that the SVG does not show.
9. **Finalize, then check.** `finalize.py` restyles the figures listed in
   `result.json` (only those — an icon or resource that happens to be in the
   output directory is left alone), renders their PNGs and keeps the manifest
   in sync. It is idempotent.
   ```bash
   python3 $SKILL/scripts/finalize.py --output /app/output --work /app/work \
       --case /input/case.json
   python3 $SKILL/scripts/check_outputs.py --output /app/output --case /input/case.json \
       --report /app/work/checks.json
   ```
   Exit 0 is the only acceptable result before handing in. Each violation names
   a file and a rule; fix the value in the token file, the spec or the case
   style, never by hand-editing the SVG.
10. **Honest close.** `success` / `partial` / `failed` per rule 11, with reasons
    in `limitations` and `unresolved`.

## Case assets

```json
{"id": "n3", "label": "T cell", "asset": "T cell", "role": "success"}
```

- `asset` may be the asset's name, its `asset_id`, or its registered symbol id.
- If a node has no `symbol`/`asset` but its **label equals** an asset name, the
  asset is used automatically.
- A legend item can carry `asset` the same way.
- The asset map records `source: case-provided`, the file path and sha256, the
  element id of the `<use>`, and `render_mode` (`embedded-svg` or
  `embedded-raster`). Assets that no figure uses are `declared-unused`.

## Style precedence when the case is vague

1. explicit style rules in the case (palette, font, line weights, layout);
2. a reference SVG / image in the case (colours, font, stroke width measured);
3. the style already used by the majority of the supplied figures;
4. this skill's defaults in `style/tokens.json`.

Never mix 1 and 4 inside one series. If the case's palette conflicts with the
tokens, `extract_style.py` writes the case values **into** the resolved tokens;
`style.json` stays the single truthful record.

## Raster inputs

If a figure only exists as PNG/JPEG/PDF:

1. `scripts/wrap_raster.py` embeds the image unchanged in the series canvas and
   restyles only margins, title and caption; the asset map and
   `result.json.limitations` state that the scientific content is a raster copy;
2. if the case text enumerates the objects, labels and counts, rebuild the
   figure as a spec and state in `limitations` that the layout was rebuilt from
   the description, not traced;
3. never trace or regenerate the figure with an image model — that changes
   node counts and labels.

## Reusing the lock in the next case

1. Copy `style/tokens.json`, `symbols/` and `scripts/` unchanged.
2. Copy `asset-map.json` and keep every object that appears again — same
   symbol, same role.
3. Add only the new objects; when nothing matches, use `sym-sample` **with its
   own label** rather than stretching an unrelated icon.
4. Re-run the pipeline and confirm the fingerprints in `checks.json` are
   unchanged.

## Files

```
SKILL.md                     this file
SUBMISSION.md                task/design/evidence write-up
style/tokens.json            the default visual truth (fallback only)
symbols/symbols.svg          the 24px icon grid shared by every figure
symbols/index.json           object keyword -> symbol
scripts/pipeline.py          one command: intake -> style -> assets -> figures -> map -> result -> check
scripts/intake.py            unknown case.json -> brief.json
scripts/extract_style.py     explicit rules / reference image -> tokens override + provenance
scripts/assets.py            case assets -> embeddable symbols + registry
scripts/restyle_svg.py       restyle an existing SVG without touching geometry; semantic audit
scripts/build_figure.py      compose a new figure from a spec; case assets first
scripts/wrap_raster.py       raster figure -> SVG wrapper (no redraw, no vectorisation)
scripts/render_png.py        SVG -> PNG, six backends
scripts/contract.py          output_contract parsing, nested paths, types, path safety
scripts/check_outputs.py     contract + style + bindings + integrity gate
scripts/emit_result.py       result.json assembly
scripts/finalize.py          restyle + PNG + manifest sync for the listed figures
scripts/pgstyle.py           tokens, colour-role resolution, fingerprints, size ladder
docs/workflow.md             the workflow with the decision points spelled out
docs/consistency-rules.md    what "unified" means here, rule by rule
docs/case-schema.md          reading an unfamiliar case.json (assets and contracts included)
docs/troubleshooting.md      the failures seen in practice and their fix
prompts/image-model.md       when and how to use a generative image model
templates/                   spec schema + a filled example
tests/sample-case/           self-made two-figure case WITH case assets (SVG)
tests/sample-case-b/         self-made nested-panel case (different case.json shape)
```

## Limits (state these, do not paper over them)

- The Pillow fallback ignores gradients, filters, masks, clip paths and dash
  patterns in the *preview*; the SVG is the authoritative artefact and keeps
  them. Install cairosvg or librsvg when those features matter.
- Raster assets and wrapped raster figures are not vectorised; they stay
  pixels inside the SVG, and the asset map says so.
- Colour-role resolution is hue/lightness based; add an alias to
  `palette.aliases` when a case colour must land on a specific role.
- Reference-image style extraction is a measurement (frequency of colours /
  font / stroke width), not a design-system reader. Fonts and line widths are
  only recovered from a reference SVG, not from a raster.
- The builder handles node-link schematics, panels, legends, notes and scale
  bars. It is not a general chart engine: for a quantitative chart, keep the
  chart's own geometry and restyle it instead.
