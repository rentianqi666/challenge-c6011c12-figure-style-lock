# Troubleshooting

Failures seen while building this skill, with the fix that actually worked.

## `spawn EPERM` / `spawn UNKNOWN` from a CLI wrapper

A sandboxed process may not open the pipes a child process needs. Two separate
things produce this:

- the agent sandbox forbidding piped `spawn` — run the command with the wider
  permission, or call the tool directly instead of through a wrapper;
- an operating-system application-control policy (Smart App Control, WDAC,
  AppLocker) refusing to start an unsigned binary — no permission change helps,
  the binary itself is blocked.

Symptom of the second: the error names the file, and running the `.exe`
directly prints "An Application Control policy has blocked this file". Check
`HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState`
(`1` = Smart App Control enforcing). Fix: use a machine that does not block it,
or a signed build. Do not disable a system policy to get one dataset.

## `unicodeDecodeError: 'gbk' codec can't decode byte ...`

A `subprocess.run(..., text=True)` on a Chinese-locale Windows decodes child
output as GBK. Always pass `encoding="utf-8", errors="replace"`. Done in
`render_png.py`.

## `Unexpected UTF-8 BOM` when reading case.json or a spec

A Windows editor or PowerShell's `Set-Content -Encoding UTF8` writes a BOM, and
plain `encoding="utf-8"` keeps it, so `json.loads` fails on the first character.
Every reader in this skill uses `utf-8-sig`, which accepts the file with or
without a BOM. If you add a new reader, use `utf-8-sig` too.

## A hand-authored figure broke the series style

Run `finalize.py` on the output directory. It restyles every SVG in place —
palette roles, font family, font ladder, stroke widths — renders the PNG, and
records the result in `result.json`; nothing needs to be rewritten by hand.

## The PNG looks wrong but the SVG is right

Almost always the fallback rasteriser: gradients, filters, masks, clip paths,
dash patterns and `foreignObject` are approximated or skipped there. Check
`work/reports/<figure>.render.json` for `"backend": "pillow-fallback"` and the
`notes` list. Install `cairosvg` (`pip install cairosvg`) or `librsvg` and
re-render; the SVG does not change.

## A colour that should be blue came out grey

The role resolver ranks chromatic values by hue and achromatic ones by
lightness. A very desaturated blue (`#dfe6ee`) reads as light grey and lands on
`rule`. If that is wrong for a case, add the exact value to
`palette.aliases`: `"#dfe6ee": "primary"`. An alias always wins.

## `content_preserved: false`

The restyler added the style block and the background rectangle; the checker
excludes both. A `false` therefore means the source used something the pass
could not carry:

- `<foreignObject>` (HTML inside SVG) — keep it, restyle around it;
- `<image>` (an embedded raster) — the raster stays, note it in `limitations`;
- pattern/gradient fills — replaced by the gradient's mean colour; if the
  gradient *is* the data (a heat map), exclude that element from the pass and
  note it.

## `series_palette_diverges`

Two figures share less than half their colour roles. Usually one figure kept an
old palette because it was copied in rather than restyled. Restyle it, or record
the extra roles in `asset-map.json` so the divergence is intentional and
visible.

## `contract_fields_missing`

`result.json` lacks a field the contract names. Open the contract, fill the
field by hand, and record in `unresolved` how it was derived. A null field and a
`partial` status is the honest fallback.

## The same object got two icons

The keyword matcher takes the longest matching keyword. `T cell` matches
`sym-cell`; `cell cluster` matches `sym-cell-cluster`. When an object is still
ambiguous, write the mapping explicitly in `asset-map.json` and re-run — the map
is authoritative, the matcher only proposes.

## Two runs produce different files

Every script is deterministic: no clock, no randomness, no locale-dependent
formatting. If output differs, something read the environment — usually a temp
path in a report, or `PGSTYLE_*` variables. Diff the two runs' `checks.json`
fingerprints first; they localise the divergence to a figure.

## A case asset shows up as `declared-unused`

The asset was registered but no figure references it. In a spec node put
`"asset": "<asset name or asset_id>"`, or give the node exactly the asset's
name as its label (the builder matches labels to asset names). A legend item
can use `"asset"` the same way. Do not put the asset path into the map by
hand: the map is read back from the finished SVG.

## `contract_fields_missing` / `contract_type_mismatch`

`contract.py` reads `required_fields`, `fields`, `required`, `properties` and
`items`, and resolves dotted paths (`figures[].svg`). A field that exists but
is `null` counts as missing. Fill the field from the artefacts, or leave it
null and accept `partial` — never invent a value. `contract_report` in
`result.json` lists the required paths, what is missing, type errors, unsafe
paths and missing artefacts.

## The figures look fine but `status` is `partial`

That is the intended signal. `success` needs all of: every figure has an SVG
and a PNG, `check_outputs.py` exits 0, `contract_report.missing` is empty, and
`unresolved` is empty. Read `checks.json` — it names the file and the rule.

## `content_not_preserved` after a restyle

The audit compares texts, ids, every geometry attribute, text positions and the
root layout. A difference means the source had something the style pass cannot
carry (a `<foreignObject>`, a `pattern` fill, an element that was rewritten by
another tool in between). Look at `work/reports/<figure>.restyle.json` for the
component that changed; do not "fix" it by editing the output SVG.

## A gradient or pattern was not flattened to a flat colour

By design. Effects may encode data (a heat map is the obvious case), so they
are preserved and listed under `manual_review_required`. Only if a case
explicitly asks for decorative gradients to be flattened, set
`effects.flatten_gradients = true` in the resolved tokens.
