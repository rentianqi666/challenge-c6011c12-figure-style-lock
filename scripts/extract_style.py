#!/usr/bin/env python3
"""extract_style.py - derive a case-specific style override from the case.

The default tokens are a fallback, not the answer. This module reads what the
case actually says about style, in this order:

1. explicit rules in `case.json` (palette values, font family, stroke width);
2. colours / font / stroke width measured on a reference SVG;
3. dominant colours sampled from a reference raster (Pillow optional).

Every value that changes is recorded with its source, the method and a
confidence, so `style.json` can explain itself. Values that cannot be derived
are left at the default and listed in `unresolved`.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

STYLE_KEYS = (
    "style",
    "style_rules",
    "style_config",
    "reference_style",
    "theme",
    "palette",
    "typography",
    "font",
    "fonts",
    "colors",
    "colours",
)
REFERENCE_HINTS = ("reference", "style", "theme", "palette", "sample", "example")
CHROMATIC_HINTS = ("primary", "secondary", "accent", "success", "info", "warning", "danger")
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def _is_chromatic(value: str) -> bool:
    rgb = []
    text = value.lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        return False
    rgb = [int(text[i:i + 2], 16) for i in (0, 2, 4)]
    return max(rgb) - min(rgb) >= 24 and max(rgb) < 248


def _hex(value):
    if isinstance(value, str) and HEX_RE.match(value.strip()):
        text = value.strip()
        if len(text) == 4:
            text = "#" + "".join(ch * 2 for ch in text[1:])
        return text.upper()
    return None


def _record(provenance, path, value, source, method, confidence):
    provenance[path] = {
        "value": value,
        "source": source,
        "method": method,
        "confidence": confidence,
    }


def _apply_palette(tokens, value, provenance, source, method, confidence, default_override=False):
    palette = tokens["palette"]["roles"]
    order = [role for role in tokens["palette"].get("order", []) if role not in ("surface", "panel", "rule", "ink", "muted")]
    applied = False
    if isinstance(value, dict):
        for key, item in value.items():
            hex_value = _hex(item)
            if hex_value and key in palette:
                palette[key] = hex_value
                _record(provenance, "palette.%s" % key, hex_value, "%s.%s" % (source, key), method, confidence)
                applied = True
    elif isinstance(value, list):
        colors = [item for item in (_hex(entry) for entry in value) if item]
        for role, hex_value in zip(order, colors):
            palette[role] = hex_value
            _record(provenance, "palette.%s" % role, hex_value, source, method, confidence)
            applied = True
    elif default_override:
        colors = []
        if isinstance(value, dict):
            colors = [item for item in (_hex(entry) for entry in value.values()) if item]
        if colors:
            for role, hex_value in zip(order, colors):
                palette[role] = hex_value
                _record(provenance, "palette.%s" % role, hex_value, source, method, confidence)
                applied = True
    return applied


def _apply_font(tokens, value, provenance, source, method):
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value if item)
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if not _looks_like_font_family(text):
        return False
    if "sans-serif" not in text.lower() and "serif" not in text.lower():
        text = text + ", sans-serif"
    if method == "explicit_rule" and "typography.family_stack" in provenance:
        return False
    tokens["typography"]["family_stack"] = text
    _record(provenance, "typography.family_stack", text, source, method, 1.0 if method == "explicit_rule" else 0.7)
    return True


def _looks_like_font_family(text: str) -> bool:
    """Reject prose that happens to live under a key called `font`."""
    lowered = text.lower()
    if not text or len(text) > 60:
        return False
    if any(character in text for character in ":;。，、"):
        return False
    prose = (
        " for ",
        " all ",
        " the ",
        " and ",
        " with ",
        " labels",
        " body",
        " title",
        " heavier",
        " same ",
        " should ",
        " must ",
        " family for",
    )
    if any(marker in lowered for marker in prose):
        return False
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if not parts or len(parts) > 6:
        return False
    for part in parts:
        if len(part) > 30 or len(part.split()) > 3:
            return False
    return True


def _apply_width(tokens, value, provenance, source, method):
    try:
        width = float(value)
    except (TypeError, ValueError):
        return False
    if not (0.2 <= width <= 20):
        return False
    widths = {"hairline": round(width / 2.0, 3), "regular": round(width, 3), "emphasis": round(width * 1.5, 3)}
    tokens["stroke"]["widths"] = widths
    for name, number in widths.items():
        _record(provenance, "stroke.widths.%s" % name, number, source, method, 1.0 if method == "explicit_rule" else 0.7)
    return True


def _collect_style_material(case: dict, brief: dict | None) -> list[tuple[str, object]]:
    material: list[tuple[str, object]] = []
    if isinstance(brief, dict):
        for path, value in (brief.get("style_material") or {}).items():
            material.append((str(path), value))
    if isinstance(case, dict):
        for key in STYLE_KEYS:
            if key in case:
                material.append(("$." + key, case[key]))
        for key in ("reference_style", "reference", "references"):
            value = case.get(key)
            if isinstance(value, (str, dict, list)):
                material.append(("$." + key, value))
    # de-duplicate by json text
    seen = set()
    unique = []
    for path, value in material:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
        if text in seen:
            continue
        seen.add(text)
        unique.append((path, value))
    return unique


def _reference_files(material, input_dir: Path) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []

    def walk(value, source):
        if isinstance(value, str):
            lowered = value.lower()
            if lowered.endswith((".svg", ".png", ".jpg", ".jpeg")):
                candidate = Path(value)
                if not candidate.is_file():
                    candidate = input_dir / value
                if candidate.is_file():
                    found.append((source, candidate))
        elif isinstance(value, dict):
            for key, item in value.items():
                walk(item, "%s.%s" % (source, key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, "%s[%d]" % (source, index))

    for path, value in material:
        lowered = path.lower()
        if any(hint in lowered for hint in REFERENCE_HINTS):
            walk(value, path)
    # a reference file can also be a bare string in an unusual place: scan case-level media strings
    seen = set()
    unique = []
    for source, path in found:
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        unique.append((source, path))
    return unique


def _svg_statistics(text: str) -> dict:
    colors: dict[str, int] = {}
    fonts: dict[str, int] = {}
    widths: dict[str, int] = {}
    for match in re.findall(r'(?:fill|stroke)="(#[0-9a-fA-F]{3,6})"', text):
        if _is_chromatic(match):
            value = _hex(match)
            colors[value] = colors.get(value, 0) + 1
    for match in re.findall(r'font-family="([^"]+)"', text):
        family = re.sub(r"\s+", " ", match.replace("&quot;", '"').replace("&apos;", "'")).strip()
        if family:
            fonts[family] = fonts.get(family, 0) + 1
    for match in re.findall(r'stroke-width="([0-9.]+)"', text):
        widths[match] = widths.get(match, 0) + 1
    return {"colors": colors, "fonts": fonts, "widths": widths}


def _raster_palette(path: Path) -> list[str]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as image:
            small = image.convert("RGB").resize((64, 64))
            quantized = small.quantize(colors=8)
            palette = quantized.getpalette() or []
            counts = sorted(quantized.getcolors() or [], reverse=True)
        colors = []
        for count, index in counts:
            rgb = palette[index * 3:index * 3 + 3]
            if len(rgb) != 3:
                continue
            value = "#%02X%02X%02X" % tuple(rgb)
            if _is_chromatic(value):
                colors.append(value)
        return colors[:5]
    except Exception:
        return []


def _media_strings(case: dict) -> list[str]:
    found: list[str] = []

    def walk(value):
        if isinstance(value, str):
            lowered = value.lower()
            if lowered.endswith((".svg", ".png", ".jpg", ".jpeg")):
                found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(case)
    return found


def extract(case: dict, input_dir: Path, tokens: dict, brief: dict | None = None) -> tuple[dict, dict, list]:
    """Return (tokens_override_applied, provenance, unresolved)."""
    merged = copy.deepcopy(tokens)
    provenance: dict = {}
    unresolved: list[str] = []
    material = _collect_style_material(case, brief)

    # 1. explicit rules ------------------------------------------------
    explicit_palette = False
    for path, value in material:
        key = path.split(".")[-1].split("[")[0].lower()
        if key in ("palette", "colors", "colours") and isinstance(value, (dict, list)):
            if _apply_palette(merged, value, provenance, path, "explicit_rule", 1.0):
                explicit_palette = True
        if key in ("font", "fonts", "font_family", "fontfamily", "family"):
            if _apply_font(merged, value, provenance, path, "explicit_rule"):
                pass
        if key in ("stroke_width", "strokewidth", "line_width", "linewidth", "stroke"):
            candidate = value.get("width") if isinstance(value, dict) else value
            if candidate is not None:
                _apply_width(merged, candidate, provenance, path, "explicit_rule")
        if isinstance(value, dict) and "palette" in value:
            if _apply_palette(merged, value["palette"], provenance, path + ".palette", "explicit_rule", 1.0):
                explicit_palette = True
        if isinstance(value, dict) and ("font_family" in value or "font" in value):
            candidate = value.get("font_family") or value.get("font")
            if isinstance(candidate, str):
                _apply_font(merged, candidate, provenance, path, "explicit_rule")
        if isinstance(value, dict):
            for stroke_key in ("stroke_width", "strokeWidth", "line_width", "lineWidth", "stroke"):
                if stroke_key not in value:
                    continue
                candidate = value[stroke_key]
                if isinstance(candidate, dict):
                    candidate = candidate.get("width")
                if isinstance(candidate, (int, float, str)) and not isinstance(candidate, bool):
                    _apply_width(merged, candidate, provenance, "%s.%s" % (path, stroke_key), "explicit_rule")
                break

    # 2. reference files -----------------------------------------------
    references = _reference_files(material, input_dir)
    if not references:
        for candidate in _media_strings(case):
            if any(hint in candidate.lower() for hint in REFERENCE_HINTS):
                path = Path(candidate) if Path(candidate).is_file() else input_dir / candidate
                if path.is_file():
                    references.append((candidate, path))
                    break

    reference_done = False
    for source, path in references:
        if path.suffix.lower() == ".svg":
            stats = _svg_statistics(path.read_text(encoding="utf-8-sig", errors="replace"))
            if stats["colors"]:
                ordered = [value for value, _ in sorted(stats["colors"].items(), key=lambda item: (-item[1], item[0]))]
                if explicit_palette:
                    # keep explicit roles, but make sure the reference colours are not lost
                    unresolved.append("reference colours found in %s but explicit palette wins" % path.name)
                else:
                    _apply_palette(merged, ordered[:5], provenance, str(path.name), "frequency_on_reference_svg", 0.8)
            if stats["fonts"]:
                family = sorted(stats["fonts"].items(), key=lambda item: (-item[1], item[0]))[0][0]
                if "typography.family_stack" not in provenance:
                    _apply_font(merged, family, provenance, str(path.name), "frequency_on_reference_svg")
            if stats["widths"]:
                width = sorted(stats["widths"].items(), key=lambda item: (-item[1], item[0]))[0][0]
                if "stroke.widths.regular" not in provenance:
                    _apply_width(merged, width, provenance, str(path.name), "frequency_on_reference_svg")
            reference_done = True
        elif path.suffix.lower() in (".png", ".jpg", ".jpeg"):
            colors = _raster_palette(path)
            if colors and not explicit_palette:
                _apply_palette(merged, colors, provenance, str(path.name), "dominant_colour_on_reference_raster", 0.5)
                reference_done = True
            elif not colors:
                unresolved.append("could not sample colours from %s (Pillow missing or image unreadable)" % path.name)

    if not reference_done and not provenance:
        unresolved.append("no explicit style rule and no readable reference image: default tokens are used")

    return merged, provenance, unresolved
