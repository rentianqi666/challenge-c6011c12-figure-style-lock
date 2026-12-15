#!/usr/bin/env python3
"""finalize.py - last-pass safety net for an output directory.

The pipeline already restyles the figures it produced, but an agent may also
author a figure by hand (or receive one from outside the case). This script
runs the style lock over **every** `*.svg` in the output directory, renders a
PNG next to each of them, and makes sure `result.json` lists every figure.

It is idempotent: restyling an already-locked SVG changes nothing (the style
block and background are replaced in place), so it is safe to run it several
times, and safe to run it after the pipeline.

    python3 scripts/finalize.py --output /app/output --work /app/work \
        --case /input/case.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pgstyle  # noqa: E402
import render_png  # noqa: E402
import restyle_svg  # noqa: E402


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def preserved(before: dict, after: dict) -> bool:
    return (
        before["texts"] == after["texts"]
        and before["ids"] == after["ids"]
        and all(
            before["census"].get(key, 0) == after["census"].get(key, 0)
            for key in ("path", "line", "polyline", "polygon", "rect", "circle", "ellipse")
        )
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Restyle + render every SVG in the output directory")
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--scale", type=float, default=2.0)
    parser.add_argument("--all", action="store_true", help="process every SVG under --output, not only the manifest figures")
    args = parser.parse_args(argv)

    tokens = pgstyle.load_tokens(args.tokens)
    output = Path(args.output)
    work = Path(args.work) if args.work else output.parent / "work"
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    result_before = load_json(output / "result.json", None)
    manifest_svgs = []
    if isinstance(result_before, dict) and isinstance(result_before.get("figures"), list):
        for figure in result_before["figures"]:
            if isinstance(figure, dict) and isinstance(figure.get("svg"), str):
                manifest_svgs.append(output / figure["svg"])
    if manifest_svgs and not args.all:
        # only the figures the manifest names: an icon / resource / nested asset
        # that happens to live in the output directory is not a finished figure
        svgs = sorted({path for path in manifest_svgs if path.is_file()})
    else:
        svgs = sorted(output.rglob("*.svg"))
    reports = []
    for svg in svgs:
        relative = svg.relative_to(output)
        text = svg.read_text(encoding="utf-8-sig", errors="replace")
        try:
            restyled, _ = pgstyle.restyle_svg(text, tokens)
        except Exception as error:
            reports.append({"svg": str(relative), "status": "unparsable", "error": str(error)})
            continue
        before = restyle_svg.content_signature(text)
        after = restyle_svg.content_signature(restyled)
        if restyled != text:
            svg.write_text(restyled, encoding="utf-8")
        png = svg.with_suffix(".png")
        try:
            render = render_png.render(svg, png, scale=args.scale)
            backend = render.get("backend")
        except Exception as error:
            backend = None
            reports.append({"svg": str(relative), "status": "render_failed", "error": str(error)})
        reports.append(
            {
                "svg": str(relative),
                "png": str(png.relative_to(output)),
                "content_preserved": preserved(before, after),
                "changed": restyled != text,
                "render_backend": backend,
                "fingerprint": pgstyle.fingerprint(restyled, tokens),
            }
        )

    # make result.json list every figure, without touching fields it already has
    result_path = output / "result.json"
    result = load_json(result_path, None)
    case = load_json(Path(args.case)) if args.case and Path(args.case).is_file() else {}
    case = case or {}
    if not isinstance(result, dict):
        result = {
            "schema_version": "pgstyle/result@1",
            "case_id": (case.get("case_id") or case.get("caseId") or case.get("id") or "unknown-case"),
            "status": "partial",
            "figures": [],
            "assets": [],
            "style": "style.json",
            "limitations": ["result.json was created by finalize.py; fill the contract fields by hand"],
            "unresolved": [],
        }
    figures = result.get("figures")
    if not isinstance(figures, list):
        figures = []
    by_svg = {str(item.get("svg")): item for item in figures if isinstance(item, dict) and item.get("svg")}
    for entry in reports:
        if "png" not in entry:
            continue
        svg_name = entry["svg"]
        png_name = entry["png"]
        if svg_name in by_svg:
            by_svg[svg_name]["png"] = png_name
        else:
            figures.append(
                {
                    "figure_id": Path(svg_name).stem,
                    "svg": svg_name,
                    "png": png_name,
                    "mode": "finalize",
                    "content_preserved": entry.get("content_preserved"),
                }
            )
    result["figures"] = figures
    artifacts = result.get("artifacts")
    if isinstance(artifacts, list):
        for entry in reports:
            for key in ("svg", "png"):
                if entry.get(key) and entry[key] not in artifacts:
                    artifacts.append(entry[key])
        result["artifacts"] = sorted(set(artifacts))
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    report = {
        "schema_version": "pgstyle/finalize@1",
        "status": "ok" if all("error" not in item for item in reports) else "partial",
        "output": str(output),
        "svg_count": len(svgs),
        "selection": "manifest" if (manifest_svgs and not args.all) else "all-svg",
        "figures": reports,
    }
    (work / "finalize.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "ok" else 3


if __name__ == "__main__":
    raise SystemExit(main())
