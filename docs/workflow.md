# Workflow

The pipeline is one command, but the decisions inside it are the part that
matters. This document spells them out in the order the agent has to take them.

```
/input/task.md + /input/case.json
        |
        v
 [1] read the task        task.md wins over every generic rule
        |
        v
 [2] intake.py            brief.json: figures, assets, style, contract, unresolved
        |
        v
 [3] extract_style.py     explicit rules / reference image -> tokens override + provenance
 [3b] assets.py           case assets -> embeddable symbols (svg) or data-URI image (raster)
        |
        v
 [4] per figure: which path?
        |                        \                         \
   has SVG                  has only a description     has only a raster
        |                        \                         \
   restyle (keep geometry)   build from a spec       wrap_raster (embed, no redraw)
        |                        /                         /
        v                       v                         v
 [5] render_png.py       SVG -> PNG (six backends)
        |
        v
 [6] asset-map.json + style.json   (read back from the finished SVG)
        |
        v
 [7] result.json (case_id + contract fields + contract_report)
        |
        v
 [8] check_outputs.py  --violations--> fix the token/spec/case style, re-run
        |
        v
 [9] status = success / partial / failed, decided by the evidence
```

Exit codes of `pipeline.py`: **0** success, **4** partial, **2** failed, **1**
checker failed, **3** a restyle changed the content signature.

## Step 1 - read the task first

`task.md` carries the case's own vocabulary: which figure is "the reference",
which objects must keep their count, which labels must not change. When it
contradicts this skill, the task wins; when it is silent, this skill applies.

Record three things before running anything:

- the **deliverable list** (file names, formats, one folder?);
- the **preservation list** (node counts, panel order, labels, arrows);
- the **style source** (explicit rules, reference image, or defaults).

## Step 2 - normalise an unfamiliar case

```bash
python3 scripts/intake.py --input /input --work /app/work
```

`brief.json` is deliberately verbose: it keeps the JSON path of every value it
found, so a wrong guess is easy to trace. `unresolved` is the to-do list.

## Step 3 - style and assets

```bash
python3 scripts/extract_style.py --case /input/case.json --input /input --work /app/work
```

- **explicit rules** in the case win: palette values, font family, stroke width;
- **a reference SVG** gives its most frequent chromatic colours, its most
  common font-family and its most common stroke-width;
- a **reference raster** gives dominant colours only (fonts cannot be measured
  from pixels);
- every changed value is written to `work/style.override.json` with source,
  method and confidence, and later to `style.json.override`.

`assets.py` registers every declared asset. SVG assets become a `<symbol>`
whose id is `case-asset-<id>` (their ids are prefixed to avoid collisions);
raster assets become a symbol wrapping a data-URI `<image>`. A declared asset
whose file cannot be read stays `unresolved` and is reported as a warning — it
is never silently replaced by a library icon.

## Step 4 - pick the path per figure

| What the case gives | Path | Why |
| --- | --- | --- |
| an SVG of the figure | `restyle_svg.py` | geometry survives, so the science cannot drift |
| text/prose describing the figure | `build_figure.py` from a spec | the spec restates the content from the case |
| a raster image only | `wrap_raster.py` | the pixels stay; margins/title/caption are unified |

**Never restyle a figure by rewriting its paths.** The audit compares texts,
ids, every geometry attribute, text positions and the root layout. If
`content_preserved` is false the figure is not accepted: inspect
`work/reports/<figure>.restyle.json` and list the component that changed.
Preserved gradients / patterns / masks / images set
`manual_review_required: true` — they are kept untouched, never flattened.

## Step 5 - render previews

The PNG is a rendering of the same SVG, never a second drawing. That is why the
preview cannot disagree with the vector output. Backend order and the fallback's
limits are in `scripts/render_png.py` and in SKILL.md "Limits".

## Step 6 - the two reusable artefacts

`asset-map.json` answers "which icon is this object, and in which colour".
Every row comes from a real `<use>` reference; a declared case asset that no
figure uses is `declared-unused`. `style.json` answers "what does the series
look like", with the provenance of every override.

## Step 7 - the result

`result.json` is what the platform reads. `case_id` is mandatory, and so is
every path in the case's `output_contract` — nested paths and declared types
included. `contract_report` records what was checked: required paths, missing
paths, type errors, unsafe paths and missing artefacts. Fields that cannot be
filled are `null` and listed in `unresolved`; they are never guessed.

## Step 8 - the gate

```bash
python3 scripts/finalize.py --output /app/output --work /app/work --case /input/case.json
python3 scripts/check_outputs.py --output /app/output --case /input/case.json \
    --report /app/work/checks.json
```

`finalize.py` only touches the figures `result.json` lists — an icon or resource
that happens to live in the output directory is left alone (`--all` overrides
that deliberately).

Exit 0 only. Every violation names the file and the rule; fix the input, not the
output.

## Step 9 - close honestly

- `success`: every figure produced with an SVG and a PNG, checks pass, no
  contract gap, nothing unresolved.
- `partial`: some figures produced, or a check/contract gap; the rest listed
  with the reason.
- `failed`: nothing usable produced; the reason is in `limitations`.

A `partial` with an accurate reason scores better than a `success` that hides a
missing figure, because the verifier renders the files that exist.
