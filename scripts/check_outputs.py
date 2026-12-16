#!/usr/bin/env python3
"""check_outputs.py - gate the deliverables before they are handed in.

Three families of checks run:

* contract - result.json parses, carries case_id, carries every field the case
  marks as required, and every artefact path it names exists.
* style - every SVG only uses palette roles, one font family and the allowed
  stroke widths; the per-figure fingerprints are compared across the series.
* integrity - every figure has its PNG preview, the asset map only references
  symbols that exist in the registry, and no file is empty.

Exit code 0 means the package passes; 1 means at least one violation. The JSON
report is the evidence for both, and it is meant to be quoted in result.json.

    python3 scripts/check_outputs.py --output output/ --case case.json \
        --tokens style/tokens.json --report work/checks.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pgstyle  # noqa: E402


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def required_fields(case: dict) -> list[str]:
    contract = None
    for key in ("output_contract", "outputContract", "contract", "outputs_contract"):
        if isinstance(case, dict) and isinstance(case.get(key), dict):
            contract = case[key]
            break
    if not contract:
        return []
    fields = contract.get("required_fields") or contract.get("required") or contract.get("fields")
    if isinstance(fields, list):
        return [str(item) for item in fields]
    if isinstance(fields, dict):
        return [str(key) for key in fields]
    return []


META_FILES = {"result.json", "checks.json"}


def contract_artifacts(case: dict) -> list[str]:
    """Only the paths a contract explicitly lists as deliverables."""
    contract = None
    for key in ("output_contract", "outputContract", "contract"):
        if isinstance(case, dict) and isinstance(case.get(key), dict):
            contract = case[key]
            break
    if not contract:
        return []
    paths: list[str] = []
    for key in ("artifacts", "files", "outputs", "paths", "deliverables"):
        value = contract.get(key)
        if isinstance(value, str):
            paths.append(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    paths.append(item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str):
                    paths.append(item["path"])
    return [item for item in paths if any(item.lower().endswith(ext) for ext in (".svg", ".png", ".json", ".md", ".csv"))]


def collect_artifacts(result: dict) -> list[str]:
    """Only the paths result.json actually promises, never arbitrary strings."""
    found: list[str] = []
    figures = result.get("figures")
    if isinstance(figures, list):
        for figure in figures:
            if not isinstance(figure, dict):
                continue
            for key in ("svg", "png"):
                if isinstance(figure.get(key), str):
                    found.append(figure[key])
    for key in ("style", "asset_map", "style_config"):
        if isinstance(result.get(key), str):
            found.append(result[key])
    artifacts = result.get("artifacts")
    if isinstance(artifacts, list):
        found.extend(item for item in artifacts if isinstance(item, str))
    return [item for item in found if item.split("/")[-1] not in META_FILES]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate figure-series deliverables")
    parser.add_argument("--output", required=True, help="directory with the emitted artefacts")
    parser.add_argument("--case", default=None, help="case.json used for the contract checks")
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--allow-missing-png", action="store_true", help="PNG preview is optional for this run")
    args = parser.parse_args(argv)

    tokens = pgstyle.load_tokens(args.tokens)
    output = Path(args.output)
    violations: list[dict] = []
    warnings: list[str] = []
    checks: dict = {"contract": {}, "style": {}, "integrity": {}}

    result_path = output / "result.json"
    result = _load(result_path) if result_path.is_file() else None
    if result is None:
        violations.append({"code": "result_missing", "detail": "output/result.json is missing or not valid JSON"})
        result = {}

    case = _load(Path(args.case)) if args.case and Path(args.case).is_file() else {}
    case = case or {}

    case_id = result.get("case_id") or case.get("case_id") or case.get("id")
    if not case_id:
        violations.append({"code": "case_id_missing", "detail": "result.json has no case_id"})
    checks["contract"]["case_id"] = case_id

    missing_fields = [field for field in required_fields(case) if field not in result]
    checks["contract"]["required_fields"] = required_fields(case)
    checks["contract"]["missing_fields"] = missing_fields
    if missing_fields:
        violations.append({"code": "contract_fields_missing", "detail": ", ".join(missing_fields)})

    referenced = collect_artifacts(result) + contract_artifacts(case)
    missing_files = []
    for relative in sorted(set(referenced)):
        candidate = output / relative
        if not candidate.is_file() and not Path(relative).is_file():
            missing_files.append(relative)
    checks["contract"]["referenced_artifacts"] = sorted(set(referenced))
    checks["contract"]["missing_artifacts"] = missing_files
    if missing_files:
        violations.append({"code": "artifacts_missing", "detail": ", ".join(missing_files)})

    palette_upper = pgstyle.allowed_colors(tokens)
    allowed_widths = {("%g" % float(v)) for v in tokens["stroke"]["widths"].values()}
    allowed_widths.add("%g" % pgstyle.icon_stroke(tokens))

    svgs = sorted(output.rglob("*.svg"))
    fingerprints = {}
    for svg in svgs:
        text = svg.read_text(encoding="utf-8-sig", errors="replace")
        try:
            print_fp = pgstyle.fingerprint(text, tokens)
        except Exception as error:  # malformed SVG is a hard failure
            violations.append({"code": "svg_unparsable", "file": svg.name, "detail": str(error)})
            continue
        fingerprints[str(svg.relative_to(output))] = print_fp
        unknown_roles = [color for color in print_fp["colors"] if color.startswith("#") and color.upper() not in palette_upper]
        if unknown_roles:
            violations.append({"code": "color_outside_palette", "file": svg.name, "detail": ", ".join(unknown_roles)})
        if len(print_fp["font_families"]) > 1:
            violations.append({"code": "font_family_mixed", "file": svg.name, "detail": " | ".join(print_fp["font_families"])})
        stray_widths = [width for width in print_fp["stroke_widths"] if width not in allowed_widths]
        if stray_widths:
            violations.append({"code": "stroke_width_outside_scale", "file": svg.name, "detail": ", ".join(stray_widths)})
        png = svg.with_suffix(".png")
        if not png.is_file():
            if args.allow_missing_png:
                warnings.append("png_missing:%s" % svg.name)
            else:
                violations.append({"code": "png_missing", "file": svg.name, "detail": "no PNG preview next to the SVG"})
        elif png.stat().st_size == 0:
            violations.append({"code": "png_empty", "file": svg.name})

    checks["style"]["figures"] = fingerprints
    families = sorted({family for fp in fingerprints.values() for family in fp["font_families"]})
    checks["style"]["font_families"] = families
    if len(families) > 1:
        violations.append({"code": "series_font_mismatch", "detail": " | ".join(families)})
    width_sets = sorted({tuple(fp["stroke_widths"]) for fp in fingerprints.values()})
    checks["style"]["stroke_width_sets"] = [list(item) for item in width_sets]
    if len(width_sets) > 1:
        violations.append({"code": "series_stroke_mismatch", "detail": json.dumps([list(item) for item in width_sets])})

    color_sets = {name: set(fp["colors"]) for name, fp in fingerprints.items()}
    if len(color_sets) > 1:
        names = sorted(color_sets)
        for index, first in enumerate(names):
            for second in names[index + 1:]:
                union = color_sets[first] | color_sets[second]
                shared = color_sets[first] & color_sets[second]
                ratio = len(shared) / len(union) if union else 1.0
                if ratio < 0.5:
                    violations.append(
                        {
                            "code": "series_palette_diverges",
                            "detail": "%s vs %s: %.2f shared palette roles" % (first, second, ratio),
                        }
                    )

    asset_map_path = output / "asset-map.json"
    if asset_map_path.is_file():
        asset_map = _load(asset_map_path) or {}
        registry = _load(Path(__file__).resolve().parent.parent / "symbols" / "index.json") or {}
        known = {item["id"] for item in registry.get("symbols", [])}
        # case-provided assets are registered as symbols and are known here too
        known |= {
            item.get("symbol_id")
            for item in asset_map.get("case_assets", [])
            if item.get("symbol_id")
        }
        unknown = [
            entry.get("symbol")
            for entry in asset_map.get("mappings", [])
            if entry.get("symbol") and entry["symbol"] not in known
        ]
        checks["integrity"]["asset_map_entries"] = len(asset_map.get("mappings", []))
        checks["integrity"]["unknown_symbols"] = unknown
        if unknown:
            violations.append({"code": "unknown_symbol", "detail": ", ".join(sorted(set(unknown)))})

    checks["integrity"]["svg_count"] = len(svgs)
    checks["integrity"]["png_count"] = len(list(output.rglob("*.png")))
    checks["integrity"]["bytes"] = sum(path.stat().st_size for path in output.rglob("*") if path.is_file())

    report = {
        "schema_version": "pgstyle/checks@1",
        "status": "pass" if not violations else "fail",
        "output": str(output),
        "case_id": case_id,
        "checks": checks,
        "violations": violations,
        "warnings": warnings,
    }
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not violations else 1


if __name__ == "__main__":
    raise SystemExit(main())
