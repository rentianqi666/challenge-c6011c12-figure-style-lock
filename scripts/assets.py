#!/usr/bin/env python3
"""assets.py - register the case-provided assets as embeddable SVG symbols.

The case may ship icons or pictures that a figure is supposed to use. This
module turns each usable asset into a symbol with a stable id so the builder
can reference it with `<use>` and the asset map can be read back from the
finished SVG.

Only an explicit `"asset": "<name or asset_id>"` on a spec node uses an asset;
nothing is matched from a node's label. An asset is never re-coloured: its
geometry and colours are content, so they are embedded as they are. Raster
assets stay raster (data-URI `<image>` inside the symbol); they are not
vectorised.
"""

from __future__ import annotations

import base64
import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

PRIVATE_FIELDS = ("_inner", "_data_uri")


def slug(value) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "-", str(value)).strip("-")
    return cleaned or "asset"


def normalise_name(value) -> str:
    return re.sub(r"[\s_\-]+", " ", str(value or "").strip().lower())


def image_size(data: bytes, suffix: str) -> tuple[int, int]:
    """Intrinsic size for PNG / JPEG without a third-party library."""
    try:
        if suffix == ".png" and data[:8] == b"\x89PNG\r\n\x1a\n":
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            if width and height:
                return width, height
        if suffix in (".jpg", ".jpeg"):
            index = 2
            while index + 9 < len(data):
                if data[index] != 0xFF:
                    index += 1
                    continue
                marker = data[index + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                    height = int.from_bytes(data[index + 5:index + 7], "big")
                    width = int.from_bytes(data[index + 7:index + 9], "big")
                    if width and height:
                        return width, height
                    break
                length = int.from_bytes(data[index + 2:index + 4], "big")
                index += 2 + max(2, length)
    except Exception:
        pass
    return 100, 100


def _prefix_ids(inner: str, prefix: str) -> str:
    ids = re.findall(r'\bid="([^"]+)"', inner)
    for old in sorted(set(ids), key=len, reverse=True):
        new = prefix + "-" + old
        inner = inner.replace('id="%s"' % old, 'id="%s"' % new)
        inner = inner.replace("url(#%s)" % old, "url(#%s)" % new)
        inner = inner.replace('href="#%s"' % old, 'href="#%s"' % new)
    return inner


def svg_payload(text: str, prefix: str) -> tuple[str, str]:
    """Return (viewBox, inner markup) of an SVG asset, ids prefixed."""
    root = ET.fromstring(text)
    view = root.get("viewBox")
    if not view:
        def number(value, default):
            match = re.match(r"^\s*(-?[\d.]+)", str(value or ""))
            return match.group(1) if match else default

        view = "0 0 %s %s" % (number(root.get("width"), "24"), number(root.get("height"), "24"))
    children = [ET.tostring(child, encoding="unicode") for child in list(root)]
    return view, _prefix_ids("\n".join(children), prefix)


def _trusted_path(value, input_dir: Path):
    """Resolve an asset path only inside the case input directory."""
    if not value:
        return None
    base = input_dir.resolve()
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = input_dir / value
    try:
        resolved = candidate.resolve()
    except Exception:
        return None
    try:
        resolved.relative_to(base)
    except ValueError:
        return None
    return resolved if resolved.is_file() else None


def load_registry(brief: dict, input_dir: Path) -> dict:
    """Build {asset_key: record} from the assets intake recorded in brief.json."""
    registry: dict = {}
    for index, asset in enumerate(brief.get("assets", []) or [], 1):
        name = asset.get("name") or asset.get("id") or ("asset-%d" % index)
        declared_id = asset.get("asset_id") or asset.get("assetId") or asset.get("id") or None
        key = "asset-" + slug(declared_id or name)
        if key in registry:
            # two assets with the same name/id must stay two records so a
            # reference to that name is reported as ambiguous, not guessed
            key = "%s-%d" % (key, index)
        record = {
            "asset_id": key,
            "declared_id": str(declared_id) if declared_id else None,
            "name": str(name),
            "declared_path": asset.get("value"),
            "source_path": None,
            "kind": None,
            "sha256": None,
            "mime": None,
            "symbol_id": "case-" + key,
            "view_box": None,
            "status": "unresolved",
        }
        candidate = _trusted_path(asset.get("resolved") or asset.get("value"), input_dir)
        if candidate is not None:
            data = candidate.read_bytes()
            suffix = candidate.suffix.lower()
            record["source_path"] = str(candidate)
            record["file_name"] = candidate.name
            record["sha256"] = hashlib.sha256(data).hexdigest()
            if suffix == ".svg":
                try:
                    view, inner = svg_payload(data.decode("utf-8-sig", errors="replace"), "case-" + key)
                    record["kind"] = "svg"
                    record["view_box"] = view
                    record["_inner"] = inner
                    record["status"] = "ready"
                except Exception as error:
                    record["status"] = "unparsable-svg"
                    record["error"] = str(error)
            elif suffix in MIME:
                width, height = image_size(data, suffix)
                record["kind"] = "raster"
                record["mime"] = MIME[suffix]
                record["view_box"] = "0 0 %d %d" % (width, height)
                record["_data_uri"] = "data:%s;base64,%s" % (record["mime"], base64.b64encode(data).decode("ascii"))
                record["status"] = "ready"
            else:
                record["kind"] = suffix.lstrip(".") or "unknown"
                record["status"] = "unsupported-kind"
        registry[key] = record
    return registry


def public_record(record: dict) -> dict:
    return {key: value for key, value in record.items() if key not in PRIVATE_FIELDS}


def _asset_tokens(record: dict, key: str) -> set:
    tokens = {
        normalise_name(record.get("name")),
        normalise_name(record.get("asset_id")),
        normalise_name(record.get("declared_id")),
        normalise_name(key),
        normalise_name(record.get("symbol_id")),
    }
    source = record.get("source_path")
    if source:
        tokens.add(normalise_name(Path(source).name))
        tokens.add(normalise_name(Path(source).stem))
    tokens.discard("")
    return tokens


def find_assets(registry: dict, value) -> list:
    """All records an explicit asset reference matches.

    A reference may be the asset name, the case's asset_id, the registered
    symbol id, or the asset's file name / stem. Returning every match lets the
    caller refuse an ambiguous reference instead of silently picking one.
    """
    if not value or not registry:
        return []
    wanted = {
        normalise_name(value),
        normalise_name(Path(str(value)).name),
        normalise_name(Path(str(value)).stem),
    }
    wanted.discard("")
    matches = []
    for key, record in registry.items():
        if wanted & _asset_tokens(record, key):
            matches.append(record)
    return matches


def find_asset(registry: dict, value):
    """The single matching record, or None when missing or ambiguous."""
    matches = find_assets(registry, value)
    return matches[0] if len(matches) == 1 else None


def symbol_def(record: dict) -> str:
    """SVG `<symbol>` markup for one ready asset."""
    if record.get("status") != "ready":
        return ""
    view = record.get("view_box") or "0 0 24 24"
    if record.get("kind") == "svg":
        inner = record.get("_inner", "")
    else:
        inner = '<image x="0" y="0" width="100%%" height="100%%" preserveAspectRatio="xMidYMid meet" href="%s"/>' % record.get(
            "_data_uri", ""
        )
    return '<symbol id="%s" viewBox="%s">\n%s\n</symbol>' % (record["symbol_id"], view, inner)


def defs_for(records) -> str:
    out = []
    for record in records:
        markup = symbol_def(record)
        if markup:
            out.append(markup)
    return "\n".join(out)
