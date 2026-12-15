#!/usr/bin/env python3
"""assets.py - register the case-provided assets and embed them in figures.

The case may ship the icons / pictures that the figures are supposed to use.
Recording their path in `asset-map.json` is not using them: the figure has to
render the asset. This module turns every usable case asset into an SVG symbol
with a stable id, so the builder can `<use>` it exactly like a library icon and
the asset map can be read back from the finished SVG.

SVG assets keep their own geometry and colours (ids are prefixed to avoid
collisions). Raster assets are embedded as a data-URI `<image>` inside the
symbol; they are not vectorised, and the asset map records that.
"""

from __future__ import annotations

import base64
import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pgstyle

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

        width = number(root.get("width"), "24")
        height = number(root.get("height"), "24")
        view = "0 0 %s %s" % (width, height)
    children = []
    for child in list(root):
        children.append(ET.tostring(child, encoding="unicode"))
    return view, _prefix_ids("\n".join(children), prefix)


def load_registry(brief: dict, input_dir: Path, case: dict | None = None) -> dict:
    """Build {asset_key: record} for every asset the case declares.

    ``brief["assets"]`` is produced by intake.py; when intake missed an entry
    the case dict is also scanned for asset-shaped records (asset_id / file).
    """
    declared = list(brief.get("assets", []) or [])
    if not declared and isinstance(case, dict):
        for key in ("assets", "materials", "resources"):
            value = case.get(key)
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict) and (
                        item.get("file") or item.get("path") or item.get("svg") or item.get("image")
                    ):
                        declared.append(
                            {
                                "name": item.get("name") or item.get("id") or item.get("asset_id"),
                                "asset_id": item.get("asset_id") or item.get("id"),
                                "value": item.get("file") or item.get("path") or item.get("svg") or item.get("image"),
                            }
                        )
                if declared:
                    break

    registry: dict = {}
    for index, asset in enumerate(declared, 1):
        name = asset.get("name") or asset.get("id") or asset.get("asset_id") or ("asset-%d" % index)
        raw_id = asset.get("asset_id") or asset.get("id") or name
        key = "asset-" + slug(raw_id)
        path_value = asset.get("resolved") or asset.get("value") or asset.get("path")
        record = {
            "asset_id": key,
            "name": str(name),
            "declared_path": str(path_value) if path_value else None,
            "source_path": None,
            "declared": True,
            "kind": None,
            "sha256": None,
            "mime": None,
            "symbol_id": "case-" + key,
            "view_box": None,
            "status": "unresolved",
        }
        candidate = Path(path_value) if path_value else None
        if candidate is not None and not candidate.is_file():
            relative = input_dir / path_value
            if relative.is_file():
                candidate = relative
        if candidate is not None and candidate.is_file():
            data = candidate.read_bytes()
            suffix = candidate.suffix.lower()
            record["source_path"] = str(candidate)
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
                record["_data_uri"] = "data:%s;base64,%s" % (
                    record["mime"],
                    base64.b64encode(data).decode("ascii"),
                )
                record["status"] = "ready"
            else:
                record["kind"] = suffix.lstrip(".") or "unknown"
                record["status"] = "unsupported-kind"
        registry[key] = record
    return registry


def public_record(record: dict) -> dict:
    return {key: value for key, value in record.items() if key not in PRIVATE_FIELDS}


def symbol_def(record: dict) -> str:
    """SVG `<symbol>` markup for one ready asset."""
    if record.get("status") != "ready":
        return ""
    symbol_id = record["symbol_id"]
    view = record.get("view_box") or "0 0 24 24"
    if record.get("kind") == "svg":
        inner = record.get("_inner", "")
    else:
        inner = (
            '<image x="0" y="0" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" href="%s"/>'
            % record.get("_data_uri", "")
        )
    return '<symbol id="%s" viewBox="%s">\n%s\n</symbol>' % (symbol_id, view, inner)


def defs_for(records) -> str:
    out = []
    for record in records:
        markup = symbol_def(record)
        if markup:
            out.append(markup)
    return "\n".join(out)


def find_asset(registry: dict, value: str):
    """Resolve a name / asset_id / symbol id to a registry record."""
    if not value:
        return None
    wanted = normalise_name(value)
    for key, record in registry.items():
        names = {normalise_name(record.get("name")), normalise_name(record.get("asset_id")), normalise_name(key)}
        if wanted in names or value == record.get("symbol_id"):
            return record
    return None
