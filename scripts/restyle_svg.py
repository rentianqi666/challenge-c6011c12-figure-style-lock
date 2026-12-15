#!/usr/bin/env python3
"""restyle_svg.py - bring an existing figure SVG onto the locked style.

This is the preferred path whenever the case supplies the figure itself: the
geometry, ids, groups, text and reading order are kept byte-for-byte, and only
paint, type and stroke attributes change. Nothing is re-drawn, so the original
scientific content cannot drift.

The preservation audit compares more than element counts: every geometry
attribute (coordinates, path data, points, markers), every text node, every
text position, the id sequence and the root layout (viewBox / width / height)
must be identical before and after. Any difference is reported per component.

    python3 scripts/restyle_svg.py input.svg --out work/fig-01.svg --report work/fig-01.report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pgstyle  # noqa: E402


INJECTED_IDS = {"pgstyle", "pgstyle-bg"}
GEOMETRY_TAGS = (
    "path",
    "line",
    "polyline",
    "polygon",
    "rect",
    "circle",
    "ellipse",
    "use",
    "image",
    "g",
    "symbol",
)
GEOMETRY_ATTRS = (
    "d",
    "x",
    "y",
    "width",
    "height",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "points",
    "transform",
    "viewBox",
    "preserveAspectRatio",
    "marker-start",
    "marker-mid",
    "marker-end",
    "href",
)
EFFECT_TAGS = ("linearGradient", "radialGradient", "pattern", "filter", "mask", "clipPath", "foreignObject", "image")


def _tag(element) -> str:
    return element.tag.split("}")[-1] if isinstance(element.tag, str) else ""


def _strip_injected(root) -> None:
    for parent in list(root.iter()):
        for child in list(parent):
            if _tag(child) == "style" or (child.get("id") in INJECTED_IDS):
                parent.remove(child)


def content_signature(svg_text: str) -> dict:
    """Semantic signature of the *content*: texts, ids, geometry attributes,
    text positions and the root layout, with the restyler's own style block
    and background rectangle excluded."""
    root = pgstyle.parse_svg(svg_text)
    _strip_injected(root)

    census: dict[str, int] = {}
    geometry: list = []
    effects: set = set()
    for element in pgstyle.iter_elements(root):
        name = _tag(element)
        census[name] = census.get(name, 0) + 1
        if name in EFFECT_TAGS:
            effects.add(name)
        if name in GEOMETRY_TAGS:
            geometry.append(
                (
                    name,
                    tuple((attr, element.get(attr)) for attr in GEOMETRY_ATTRS if element.get(attr) is not None),
                )
            )
    texts = ["".join(e.itertext()).strip() for e in pgstyle.iter_elements(root) if _tag(e) in ("text", "tspan")]
    text_positions = [
        (
            e.get("x"),
            e.get("y"),
            e.get("dx"),
            e.get("dy"),
            e.get("text-anchor"),
        )
        for e in pgstyle.iter_elements(root)
        if _tag(e) == "text"
    ]
    ids = [e.get("id") for e in pgstyle.iter_elements(root) if e.get("id")]
    layout = {
        "viewBox": root.get("viewBox"),
        "width": root.get("width"),
        "height": root.get("height"),
    }
    return {
        "census": census,
        "texts": texts,
        "ids": ids,
        "geometry": geometry,
        "text_positions": text_positions,
        "layout": layout,
        "effects": sorted(effects),
    }


def audit(before: dict, after: dict) -> dict:
    """Component-wise preservation verdict for one restyle pass."""
    result = {
        "texts_identical": before["texts"] == after["texts"],
        "ids_identical": before["ids"] == after["ids"],
        "geometry_attributes_identical": before["geometry"] == after["geometry"],
        "text_positions_identical": before["text_positions"] == after["text_positions"],
        "layout_identical": before["layout"] == after["layout"],
        "census_identical": before["census"] == after["census"],
        "effects_present": before.get("effects", []),
    }
    result["content_preserved"] = all(
        result[key]
        for key in (
            "texts_identical",
            "ids_identical",
            "geometry_attributes_identical",
            "text_positions_identical",
            "layout_identical",
        )
    )
    result["manual_review_required"] = bool(result["effects_present"]) or not result["census_identical"]
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Restyle an SVG onto the locked style")
    parser.add_argument("input")
    parser.add_argument("--out", required=True)
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)

    tokens = pgstyle.load_tokens(args.tokens)
    source = Path(args.input).read_text(encoding="utf-8-sig")
    before = content_signature(source)
    restyled, report = pgstyle.restyle_svg(source, tokens)
    after = content_signature(restyled)
    preserved = audit(before, after)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(restyled, encoding="utf-8")

    result = {
        "status": "ok",
        "input": str(args.input),
        "output": str(args.out),
        "preservation": preserved,
        "restyle": {k: v for k, v in report.items() if k != "colors_used"},
        "fingerprint": pgstyle.fingerprint(restyled, tokens),
    }
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "output": str(args.out), "preservation": preserved, "fingerprint": result["fingerprint"]}, ensure_ascii=False))
    return 0 if preserved["content_preserved"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
