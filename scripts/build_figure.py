#!/usr/bin/env python3
"""build_figure.py - compose a new figure from a JSON spec with the locked style.

Use this for a figure the case asks to *add* or *replace*. For a figure that
already ships as SVG, ``restyle_svg.py`` is the correct tool: it keeps the
original geometry, which is what "preserve the scientific content" means.

Spec (all fields optional except figure_id):

    {
      "figure_id": "fig-02",
      "title": "Signalling cascade",
      "subtitle": "…",
      "width": 1600, "height": 1200,
      "panels": [
        {"id": "A", "title": "…",
         "nodes": [{"id": "n1", "label": "…", "symbol": "sym-cell",
                    "role": "primary", "sublabel": "…"}],
         "edges": [{"from": "n1", "to": "n2", "label": "…", "style": "solid"}]}
      ],
      "legend": [{"role": "primary", "label": "…", "symbol": "sym-cell"}],
      "notes": ["…"],
      "scale_bar": {"length": 120, "label": "100 µm"}
    }

Node positions are computed on a fixed grid unless a node carries x/y in
canvas coordinates, so two runs on the same spec produce the same bytes.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assets  # noqa: E402
import pgstyle  # noqa: E402


def wrap_text(text: str, limit: int) -> list[str]:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return [text]
    words = text.split(" ")
    lines, current = [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if len(candidate) <= limit:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def symbol_defs(symbols_svg: Path, wanted: set[str]) -> str:
    if not symbols_svg.is_file():
        return ""
    tree = ET.parse(symbols_svg)
    out = []
    for element in tree.getroot().iter():
        if element.tag.split("}")[-1] == "symbol" and element.get("id") in wanted:
            out.append(ET.tostring(element, encoding="unicode"))
    return "\n".join(out)


def build(spec: dict, tokens: dict, symbols_svg: Path, asset_registry: dict | None = None) -> tuple[str, dict]:
    canvas = tokens["canvas"]
    width = float(spec.get("width") or canvas["width"])
    height = float(spec.get("height") or canvas["height"])
    margin = float(canvas["margin"])
    gutter = float(canvas["gutter"])
    palette = pgstyle.roles(tokens)
    sizes = tokens["typography"]["sizes"]
    widths = tokens["stroke"]["widths"]
    radius = float(tokens["geometry"]["corner_radius"])
    icon = float(tokens["geometry"]["icon_size"])
    family = tokens["typography"]["family_stack"]

    def txt(x, y, content, size, fill, weight=400, anchor="start"):
        return (
            '<text x="%.2f" y="%.2f" font-family="%s" font-size="%g" font-weight="%d" fill="%s" '
            'text-anchor="%s">%s</text>'
            % (x, y, pgstyle.escape_text(family), size, weight, fill, anchor, pgstyle.escape_text(content))
        )

    def lines_at(x, y, lines, size, fill, weight=400, anchor="middle"):
        return "\n".join(
            txt(x, y + index * size * 1.25, line, size, fill, weight, anchor) for index, line in enumerate(lines)
        )

    used_symbols: set[str] = set()
    used_assets: dict = {}
    asset_warnings: list[str] = []

    def explicit_asset(node):
        """Only an explicit `asset` / `asset_id` binds a case asset. The node
        label is never matched against asset names: that would let an
        unrelated reference image be drawn as an icon."""
        for key in ("asset", "asset_id"):
            if not node.get(key):
                continue
            matches = assets.find_assets(asset_registry or {}, node.get(key))
            where = node.get("label") or node.get("id") or "node"
            if not matches:
                asset_warnings.append("asset %r requested by %r is not declared by the case" % (node.get(key), where))
                return None
            if len(matches) > 1:
                asset_warnings.append(
                    "asset %r requested by %r is ambiguous (%d matches: %s); keeping the node's library symbol"
                    % (node.get(key), where, len(matches), ", ".join(str(item.get("name")) for item in matches))
                )
                return None
            record = matches[0]
            if record.get("status") != "ready":
                asset_warnings.append("asset %r requested by %r is not usable (%s)" % (node.get(key), where, record.get("status")))
                return None
            return record
        return None

    panels = spec.get("panels") or [{"id": "A", "nodes": [], "edges": []}]
    for panel in panels:
        for node in panel.get("nodes", []):
            record = explicit_asset(node)
            node["_resolved_symbol"] = record["symbol_id"] if record else node.get("symbol")
            if node["_resolved_symbol"]:
                used_symbols.add(node["_resolved_symbol"])
            if record is not None:
                used_assets[record["symbol_id"]] = record
    for item in spec.get("legend", []):
        record = explicit_asset(item)
        item["_resolved_symbol"] = record["symbol_id"] if record else item.get("symbol")
        if item["_resolved_symbol"]:
            used_symbols.add(item["_resolved_symbol"])
        if record is not None:
            used_assets[record["symbol_id"]] = record

    body: list[str] = []
    cursor_y = margin

    title = spec.get("title")
    if title:
        title_lines = wrap_text(title, 58)
        body.append(lines_at(margin, cursor_y + sizes["title"], title_lines, sizes["title"], palette["ink"], 700, "start"))
        cursor_y += sizes["title"] * 1.25 * len(title_lines) + 10
    subtitle = spec.get("subtitle")
    if subtitle:
        subtitle_lines = wrap_text(subtitle, 84)
        body.append(lines_at(margin, cursor_y + sizes["subtitle"] * 0.8, subtitle_lines, sizes["subtitle"], palette["muted"], 400, "start"))
        cursor_y += sizes["subtitle"] * 1.25 * len(subtitle_lines) + 16
    if title or subtitle:
        cursor_y += 8

    notes = spec.get("notes") or []
    footer_height = (len(notes) * sizes["caption"] * 1.45) + 16
    legend_height = (sizes["label"] * 2.2) if spec.get("legend") else 0
    available = height - margin - footer_height - legend_height - cursor_y
    panel_gap = gutter
    panel_height = max(150.0, (available - panel_gap * (len(panels) - 1)) / max(1, len(panels)))

    for panel_index, panel in enumerate(panels):
        top = cursor_y + panel_index * (panel_height + panel_gap)
        left = margin
        panel_width = width - 2 * margin
        body.append(
            '<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%g" fill="%s" stroke="%s" stroke-width="%g"/>'
            % (left, top, panel_width, panel_height, radius, palette["panel"], palette["rule"], widths["hairline"])
        )
        label = str(panel.get("id", chr(65 + panel_index)))
        body.append(txt(left + 16, top + 16 + sizes["panel"], label, sizes["panel"], palette["ink"], 700))
        if panel.get("title"):
            body.append(txt(left + 16 + 26, top + 16 + sizes["panel"], panel["title"], sizes["panel"], palette["muted"]))

        nodes = panel.get("nodes", [])
        columns = max(1, len(nodes))
        padding = float(tokens["geometry"]["panel_padding"])
        inner_left = left + padding
        inner_width = panel_width - 2 * padding
        slot = inner_width / columns
        box_width = min(220.0, slot * 0.74)
        box_height = min(150.0, panel_height - 80)
        box_top = top + 56
        positions = {}

        for column, node in enumerate(nodes):
            cx = inner_left + slot * (column + 0.5)
            cy = box_top + box_height / 2
            if node.get("x") is not None and node.get("y") is not None:
                cx, cy = float(node["x"]), float(node["y"])
            positions[node.get("id", column)] = (cx, cy)
            role = node.get("role") or tokens["palette"]["order"][column % len(tokens["palette"]["order"])]
            accent = pgstyle.role_hex(tokens, role) if role in palette else palette["primary"]
            body.append(
                '<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%g" fill="%s" stroke="%s" stroke-width="%g"/>'
                % (cx - box_width / 2, cy - box_height / 2, box_width, box_height, radius,
                   pgstyle.tint(tokens, role if role in palette else "primary"), accent, widths["regular"])
            )
            symbol = node.get("_resolved_symbol")
            if symbol:
                if symbol.startswith("case-asset-"):
                    body.append(
                        '<use id="use-%s-%s" href="#%s" x="%.2f" y="%.2f" width="%g" height="%g" color="%s"/>'
                        % (symbol, pgstyle.escape_text(node.get("id", column)), symbol,
                           cx - icon / 2, cy - box_height / 2 + 14, icon, icon, accent)
                    )
                else:
                    body.append(
                        '<use href="#%s" x="%.2f" y="%.2f" width="%g" height="%g" color="%s"/>'
                        % (symbol, cx - icon / 2, cy - box_height / 2 + 14, icon, icon, accent)
                    )
            label_lines = wrap_text(node.get("label", ""), 18)
            label_top = cy - box_height / 2 + icon + 18 + sizes["label"]
            body.append(lines_at(cx, label_top, label_lines, sizes["label"], palette["ink"], 700))
            sublabel = node.get("sublabel")
            if sublabel:
                body.append(
                    lines_at(cx, label_top + len(label_lines) * sizes["label"] * 1.25,
                             wrap_text(sublabel, 20), sizes["caption"], palette["muted"])
                )

        for edge in panel.get("edges", []):
            start = positions.get(edge.get("from"))
            end = positions.get(edge.get("to"))
            if not start or not end:
                continue
            x1, x2 = start[0] + box_width / 2, end[0] - box_width / 2
            y1 = y2 = (start[1] + end[1]) / 2
            if x2 <= x1:
                x1, x2 = start[0], end[0]
                y1, y2 = start[1] + box_height / 2, end[1] - box_height / 2
            dash = ' stroke-dasharray="6 6"' if edge.get("style") == "dashed" else ""
            body.append(
                '<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%g"%s/>'
                % (x1, y1, x2 - 2, y2, palette["ink"], widths["regular"], dash)
            )
            if edge.get("arrow", True):
                angle = 0.0 if abs(y2 - y1) < 1e-6 else 90.0
                body.append(
                    '<path d="%s" fill="%s" stroke="none"/>'
                    % (pgstyle.arrow_head_path(x2 - 2, y2, angle, float(tokens["geometry"]["arrow_head"])), palette["ink"])
                )
            if edge.get("label"):
                body.append(
                    txt((x1 + x2) / 2, y1 - 10, edge["label"], sizes["caption"], palette["muted"], 400, "middle")
                )

    legend_top = height - margin - footer_height - legend_height + 12
    legend = spec.get("legend") or []
    if legend:
        cursor = margin
        for item in legend:
            role = item.get("role") or "neutral"
            color = palette.get(role, palette["neutral"])
            legend_symbol = item.get("_resolved_symbol")
            if legend_symbol:
                if legend_symbol.startswith("case-asset-"):
                    body.append(
                        '<use id="use-%s-legend-%d" href="#%s" x="%.2f" y="%.2f" width="26" height="26" color="%s"/>'
                        % (legend_symbol, len(body), legend_symbol, cursor, legend_top - 20, color)
                    )
                else:
                    body.append('<use href="#%s" x="%.2f" y="%.2f" width="26" height="26" color="%s"/>' % (legend_symbol, cursor, legend_top - 20, color))
            body.append(txt(cursor + 34, legend_top - 1, item.get("label", ""), sizes["label"], palette["ink"]))
            cursor += 34 + max(90.0, len(str(item.get("label", ""))) * sizes["label"] * 0.62) + 28

    for index, note in enumerate(notes):
        body.append(
            txt(margin, height - margin - footer_height + 22 + index * sizes["caption"] * 1.45, note, sizes["caption"], palette["muted"])
        )

    scale_bar = spec.get("scale_bar")
    if scale_bar:
        bar_left = width - margin - float(scale_bar.get("length", 120))
        bar_y = height - margin - 6
        body.append(
            '<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%g"/>'
            % (bar_left, bar_y, bar_left + float(scale_bar.get("length", 120)), bar_y, palette["ink"], widths["emphasis"])
        )
        body.append(txt(bar_left + float(scale_bar.get("length", 120)), bar_y - 8, scale_bar.get("label", ""), sizes["caption"], palette["ink"], 400, "end"))

    defs = symbol_defs(symbols_svg, used_symbols)
    if used_assets:
        asset_markup = assets.defs_for(used_assets.values())
        if asset_markup:
            defs = "\n".join(part for part in (defs, asset_markup) if part)
    svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        'width="%g" height="%g" viewBox="0 0 %g %g" role="img" aria-label="%s">\n'
        "<defs>\n%s\n</defs>\n"
        "%s\n</svg>\n"
    ) % (
        width, height, width, height,
        pgstyle.escape_text(spec.get("title") or spec.get("figure_id", "figure")),
        defs,
        "\n".join(body),
    )
    # Run the builder's own output through the same style pass the restyler
    # uses, so a built figure and a restyled figure are byte-identical in
    # everything the lock controls, and finalize.py is a no-op on both.
    svg, _ = pgstyle.restyle_svg(svg, tokens)
    manifest = {
        "figure_id": spec.get("figure_id"),
        "width": width,
        "height": height,
        "panels": [
            {"id": panel.get("id"), "nodes": [node.get("id") for node in panel.get("nodes", [])], "edges": len(panel.get("edges", []))}
            for panel in panels
        ],
        "node_count": sum(len(panel.get("nodes", [])) for panel in panels),
        "nodes": [
            {
                "node_id": node.get("id"),
                "label": node.get("label"),
                "symbol": node.get("_resolved_symbol"),
            }
            for panel in panels
            for node in panel.get("nodes", [])
        ],
        "symbols": sorted(used_symbols),
        "case_assets": [
            {
                "asset_id": record.get("asset_id"),
                "name": record.get("name"),
                "symbol_id": symbol_id,
                "kind": record.get("kind"),
                "source_path": record.get("source_path"),
                "sha256": record.get("sha256"),
            }
            for symbol_id, record in sorted(used_assets.items())
        ],
        "asset_warnings": asset_warnings,
        "source": "built",
    }
    return svg, manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build a figure SVG from a JSON spec")
    parser.add_argument("spec", help="figure spec JSON")
    parser.add_argument("--out", required=True, help="output SVG path")
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--symbols", default=None)
    parser.add_argument("--assets", default=None, help="assets registry JSON (asset_id -> record)")
    parser.add_argument("--manifest", default=None, help="write a layout manifest JSON")
    args = parser.parse_args(argv)

    tokens = pgstyle.load_tokens(args.tokens)
    symbols = Path(args.symbols) if args.symbols else Path(__file__).resolve().parent.parent / "symbols" / "symbols.svg"
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
    registry = json.loads(Path(args.assets).read_text(encoding="utf-8-sig")) if args.assets else None
    svg, manifest = build(spec, tokens, symbols, registry)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(svg, encoding="utf-8")
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "svg": str(args.out), "bytes": len(svg.encode("utf-8")), "manifest": manifest}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
