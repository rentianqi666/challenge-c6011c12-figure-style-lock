# Figure series style lock

Skill for **Agentic Science Playground · challenge-c6011c12 — 科研绘图：系列图的素材与风格统一**.

It keeps a series of scientific figures visually consistent — the same object drawn
the same way, the same icons, palette and typography — and keeps the rules usable
when a figure is added or replaced later.

- Entry point: [`SKILL.md`](SKILL.md)
- Task / design / evidence write-up: [`SUBMISSION.md`](SUBMISSION.md)
- Visual source of truth: [`style/tokens.json`](style/tokens.json)
- Icon grid: [`symbols/symbols.svg`](symbols/symbols.svg)
- One-command pipeline: `python3 scripts/pipeline.py --input /input --work /app/work --output /app/output`

The package is text-only (Markdown, JSON, SVG, Python) and runs on the Python
standard library; PNG previews use the first available rasteriser, with a
Pillow fallback.
