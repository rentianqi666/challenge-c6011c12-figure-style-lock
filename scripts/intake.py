#!/usr/bin/env python3
"""intake.py - turn an unknown case.json into a reviewable brief.

The case format varies between test cases, so this script never assumes one
schema. It walks the JSON, records where each interesting value lives, and
prints a `brief.json` with:

* the case id and every figure-like entry it could find, with the source file
  resolved against the input directory when one exists;
* every asset-like entry (name plus path or keyword);
* the style material verbatim (palette, fonts, rules) for the style pass;
* the output contract, so the emit step knows which fields are mandatory;
* an `unresolved` list naming what a human still has to decide.

Nothing is invented: a field that is not in the case is simply absent, and the
brief says which figure has no SVG or spec yet.

    python3 scripts/intake.py --input /input --work /app/work
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

MEDIA = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".pdf", ".tif", ".tiff")
FIGURE_HINTS = ("figure", "fig", "panel", "plate", "图", "插图", "图稿")
ASSET_HINTS = ("asset", "material", "素材", "icon", "图标", "资源")
STYLE_HINTS = ("style", "palette", "color", "colour", "font", "typography", "样式", "配色", "字体", "规范")
CONTRACT_HINTS = ("output_contract", "outputcontract", "contract", "deliverable", "交付", "输出")


def walk(value, path="$"):
    """Yield (json_path, value) for every node, depth-first."""
    yield path, value
    if isinstance(value, dict):
        for key, item in value.items():
            yield from walk(item, "%s.%s" % (path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from walk(item, "%s[%d]" % (path, index))


FIGURE_ID_KEYS = ("figure_id", "figureId", "fig_id", "figId", "panel_id")
FIGURE_CONTAINER_KEYS = ("figures", "figure_formats", "panels", "figureFormats")
LIST_CONTAINER_RE = re.compile(r"\.(figures|panels|items|plates)\[\d+\]$")
ASSET_LIST_RE = re.compile(r"\.(assets|materials|resources|assets_list)\[\d+\]$")


def looks_like_figure(entry: dict, path: str) -> bool:
    """A figure is an entry with an explicit figure id, or an item of a figures list."""
    if not isinstance(entry, dict):
        return False
    if any(key in entry for key in FIGURE_CONTAINER_KEYS):
        return False
    if any(key in entry for key in FIGURE_ID_KEYS):
        return True
    return bool(LIST_CONTAINER_RE.search(path)) and any(key in entry for key in ("id", "name", "title"))


def looks_like_asset(entry: dict, path: str) -> bool:
    if not isinstance(entry, dict):
        return False
    if "assets" in entry:
        return False
    if ASSET_LIST_RE.search(path):
        return True
    return any(key in entry for key in ("asset_id", "assetId"))


def resolve(path_value: str, base: Path) -> str | None:
    if not path_value:
        return None
    candidate = Path(path_value)
    if candidate.is_file():
        return str(candidate)
    if not candidate.is_absolute():
        joined = base / candidate
        if joined.is_file():
            return str(joined)
    return None


def basename(value) -> str:
    text = str(value)
    return re.split(r"[\\/]", text)[-1]


def find_case(input_dir: Path) -> Path | None:
    for name in ("case.json", "task_input.json", "input.json"):
        candidate = input_dir / name
        if candidate.is_file():
            return candidate
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Normalise a case.json into a brief")
    parser.add_argument("--input", required=True, help="input directory (e.g. /input)")
    parser.add_argument("--work", required=True, help="work directory for brief.json")
    parser.add_argument("--case", default=None, help="explicit case.json path")
    args = parser.parse_args(argv)

    input_dir = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case) if args.case else find_case(input_dir)
    case = {}
    if case_path and case_path.is_file():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except Exception as error:
            case = {"_unparsed": str(error)}

    figures: list[dict] = []
    assets: list[dict] = []
    style_material: dict = {}
    contract: dict = {}
    seen_figures = set()

    for path, value in walk(case):
        key = path.split(".")[-1].split("[")[0].lower()
        if isinstance(value, dict):
            if looks_like_figure(value, path):
                identifier = (
                    value.get("figure_id")
                    or value.get("figureId")
                    or value.get("id")
                    or value.get("name")
                    or value.get("title")
                )
                sources = []
                for candidate_path, candidate in walk(value):
                    if isinstance(candidate, str) and candidate.lower().endswith(MEDIA):
                        resolved = resolve(candidate, input_dir)
                        sources.append({"value": candidate, "resolved": resolved, "json_path": candidate_path})
                spec = None
                for candidate_key, candidate in value.items():
                    if "spec" in str(candidate_key).lower() and isinstance(candidate, str) and candidate.lower().endswith(".json"):
                        spec = {"value": candidate, "resolved": resolve(candidate, input_dir), "key": str(candidate_key)}
                        break
                entry = {
                    "figure_id": str(identifier) if identifier is not None else "figure-%d" % (len(figures) + 1),
                    "json_path": path,
                    "sources": sources,
                    "spec": spec,
                    "raw_keys": sorted(str(k) for k in value.keys()),
                }
                key_id = (entry["figure_id"], path)
                if key_id not in seen_figures:
                    seen_figures.add(key_id)
                    figures.append(entry)
            if looks_like_asset(value, path):
                for candidate_path, candidate in walk(value):
                    if isinstance(candidate, str) and candidate.lower().endswith(MEDIA):
                        assets.append(
                            {
                                "name": value.get("name") or value.get("id") or basename(candidate),
                                "asset_id": value.get("asset_id") or value.get("assetId") or value.get("id"),
                                "json_path": candidate_path,
                                "value": candidate,
                                "resolved": resolve(candidate, input_dir),
                            }
                        )
        if key and any(hint in key for hint in STYLE_HINTS) and path.count(".") <= 2:
            style_material[path] = value
        if key and any(hint in key for hint in CONTRACT_HINTS):
            if isinstance(value, (dict, list)):
                contract[path] = value

    files = sorted(
        str(path.relative_to(input_dir))
        for path in input_dir.rglob("*")
        if path.is_file() and (path.suffix.lower() in MEDIA or path.suffix.lower() in (".json", ".csv", ".txt", ".md"))
    )

    unresolved = []
    for figure in figures:
        if not figure["sources"]:
            if not figure.get("spec"):
                unresolved.append("%s has neither an SVG/PNG source nor a spec in case.json" % figure["figure_id"])
            elif not figure["spec"].get("resolved"):
                unresolved.append("%s names a spec that does not exist under %s" % (figure["figure_id"], input_dir))
        elif not any(source["resolved"] for source in figure["sources"]):
            unresolved.append("%s names a source that does not exist under %s" % (figure["figure_id"], input_dir))
    if not contract:
        unresolved.append("no output_contract found: fall back to the default result.json schema")
    if not figures:
        unresolved.append("no figure entries recognised in case.json: read case.json manually")

    brief = {
        "schema_version": "pgstyle/brief@1",
        "case_path": str(case_path) if case_path else None,
        "case_id": (case.get("case_id") or case.get("caseId") or case.get("id") or case.get("task_id")) if isinstance(case, dict) else None,
        "input_dir": str(input_dir),
        "figures": figures,
        "assets": assets,
        "style_material": style_material,
        "output_contract": contract,
        "input_files": files,
        "unresolved": unresolved,
        "case_keys": sorted(str(key) for key in case.keys()) if isinstance(case, dict) else [],
    }
    out = work / "brief.json"
    out.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "brief": str(out), "figures": len(figures), "assets": len(assets), "unresolved": unresolved}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
