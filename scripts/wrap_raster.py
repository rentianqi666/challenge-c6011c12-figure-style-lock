#!/usr/bin/env python3
"""wrap_raster.py - put a raster figure inside an SVG wrapper without redrawing it.

When a figure only exists as PNG/JPEG and the case does not enumerate its
structure, redrawing it is the one thing that can silently change the science.
This wrapper keeps the pixels (embedded as a data URI), adds the series canvas
margins, title and caption in the locked typography, and records that the
scientific content is a raster copy.

It does not vectorise: nothing inside the image becomes editable.

    python3 scripts/wrap_raster.py figures/fig-01.png --out output/fig-01.svg \
        --caption "Original figure, caption restyled"
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assets  # noqa: E402
import pgstyle  # noqa: E402


def wrap(image_path: Path, tokens: dict, title: str | None = None, caption: str | None = None, margin: float | None = None):
    data = image_path.read_bytes()
    suffix = image_path.suffix.lower()
    mime = assets.MIME.get(suffix, "image/png")
    image_width, image_height = assets.image_size(data, suffix)
    canvas = tokens["canvas"]
    margin = float(margin if margin is not None else canvas["margin"])
    family = tokens["typography"]["family_stack"]
    sizes = tokens["typography"]["sizes"]
    palette = pgstyle.roles(tokens)
    title_height = (sizes["title"] * 1.35 + 16) if title else 0
    caption_height = (sizes["caption"] * 1.6 + 16) if caption else 0
    width = image_width + 2 * margin
    height = image_height + 2 * margin + title_height + caption_height
    data_uri = "data:%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))

    body = []
    if title:
        body.append(
            '<text x="%.2f" y="%.2f" font-family="%s" font-size="%g" font-weight="700" fill="%s">%s</text>'
            % (margin, margin + sizes["title"] * 0.9, pgstyle.escape_text(family), sizes["title"], palette["ink"], pgstyle.escape_text(title))
        )
    image_top = margin + title_height
    body.append(
        '<image x="%.2f" y="%.2f" width="%d" height="%d" preserveAspectRatio="xMidYMid meet" href="%s"/>'
        % (margin, image_top, image_width, image_height, data_uri)
    )
    if caption:
        body.append(
            '<text x="%.2f" y="%.2f" font-family="%s" font-size="%g" fill="%s">%s</text>'
            % (
                margin,
                image_top + image_height + margin * 0.6 + sizes["caption"],
                pgstyle.escape_text(family),
                sizes["caption"],
                palette["muted"],
                pgstyle.escape_text(caption),
            )
        )

    svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" width="%g" height="%g" viewBox="0 0 %g %g" role="img" aria-label="%s">\n'
        "%s\n</svg>\n"
    ) % (
        width,
        height,
        width,
        height,
        pgstyle.escape_text(title or image_path.stem),
        "\n".join(body),
    )
    svg, _ = pgstyle.restyle_svg(svg, tokens)
    info = {
        "figure_id": image_path.stem,
        "source": str(image_path),
        "svg": None,
        "mode": "raster-wrapper",
        "raster_size": [image_width, image_height],
        "content_preserved": True,
        "manual_review_required": False,
        "limitations": [
            "Scientific content is the embedded raster image; only canvas, margins, title and caption were restyled."
        ],
    }
    return svg, info


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Wrap a raster figure in the locked SVG canvas")
    parser.add_argument("image")
    parser.add_argument("--out", required=True)
    parser.add_argument("--title", default=None)
    parser.add_argument("--caption", default=None)
    parser.add_argument("--margin", type=float, default=None)
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--manifest", default=None)
    args = parser.parse_args(argv)

    tokens = pgstyle.load_tokens(args.tokens)
    svg, info = wrap(Path(args.image), tokens, title=args.title, caption=args.caption, margin=args.margin)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(svg, encoding="utf-8")
    info["svg"] = args.out
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", **info}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
