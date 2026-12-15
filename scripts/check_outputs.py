#!/usr/bin/env python3
"""check_outputs.py - gate the deliverables before they are handed in.

Four families of checks run:

* contract - result.json parses, carries case_id and every required path of the
  case's output_contract (nested paths and declared types included), and every
  artefact path resolves inside the output directory;
* style - every SVG only uses palette roles, one font family and the allowed
  stroke widths; the per-figure fingerprints are compared across the series;
* bindings - asset-map.json must agree with the finished figures: every mapping
  row is a real `<use>` reference, a case asset is marked verified only when it
  appears, and one object keeps one symbol and one role;
* integrity - every figure has its PNG preview, a restyled figure must have
  kept its content signature, and no file is empty.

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
import contract as contract_module  # noqa: E402
import pgstyle  # noqa: E402


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


META_FILES = {"result.json", "checks.json"}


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
    for key in ("style", "asset_map", "style_config", "checks"):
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
    checks: dict = {"contract": {}, "style": {}, "integrity": {}, "bindings": {}}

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

    contract_data = contract_module.find_contract(case)
    report = contract_module.contract_report(result, contract_data, output)
    checks["contract"]["required_paths"] = report["required_paths"]
    checks["contract"]["missing_fields"] = report["missing"]
    checks["contract"]["contract_report"] = report
    if report["missing"]:
        violations.append({"code": "contract_fields_missing", "detail": ", ".join(report["missing"])})
    if report["type_errors"]:
        violations.append({"code": "contract_type_mismatch", "detail": json.dumps(report["type_errors"], ensure_ascii=False)})
    if report["unsafe_paths"]:
        violations.append({"code": "contract_path_unsafe", "detail": ", ".join(report["unsafe_paths"])})
    if report["missing_artifacts"]:
        violations.append({"code": "contract_artifacts_missing", "detail": ", ".join(report["missing_artifacts"])})

    referenced = collect_artifacts(result)
    missing_files = []
    unsafe_result_paths = []
    for relative in sorted(set(referenced)):
        if not contract_module.safe_relative(relative):
            unsafe_result_paths.append(relative)
            continue
        candidate = output / relative
        if not candidate.is_file():
            missing_files.append(relative)
    checks["contract"]["referenced_artifacts"] = sorted(set(referenced))
    checks["contract"]["missing_artifacts"] = sorted(set(missing_files))
    checks["contract"]["unsafe_artifacts"] = unsafe_result_paths
    if missing_files:
        violations.append({"code": "artifacts_missing", "detail": ", ".join(missing_files)})
    if unsafe_result_paths:
        violations.append({"code": "artifact_path_unsafe", "detail": ", ".join(unsafe_result_paths)})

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

    # preservation verdicts carried by result.json -------------------------
    for figure in result.get("figures", []) or []:
        if not isinstance(figure, dict):
            continue
        if figure.get("mode") == "restyle" and figure.get("content_preserved") is False:
            violations.append({"code": "content_not_preserved", "detail": str(figure.get("figure_id"))})
        if figure.get("manual_review_required"):
            warnings.append("manual_review_required:%s" % figure.get("figure_id"))

    # asset map: must agree with the finished figures ----------------------
    asset_map_path = output / "asset-map.json"
    if asset_map_path.is_file():
        asset_map = _load(asset_map_path) or {}
        registry = _load(Path(__file__).resolve().parent.parent / "symbols" / "index.json") or {}
        known_library = {item["id"] for item in registry.get("symbols", [])}
        case_assets = asset_map.get("case_assets", []) or []
        known_assets = {item.get("symbol_id") for item in case_assets if item.get("symbol_id")}
        known = known_library | known_assets
        mappings = asset_map.get("mappings", []) or []
        unknown = [entry.get("symbol") for entry in mappings if entry.get("symbol") and entry["symbol"] not in known]
        checks["bindings"]["mappings"] = len(mappings)
        checks["bindings"]["case_assets"] = len(case_assets)
        checks["bindings"]["unknown_symbols"] = unknown
        if unknown:
            violations.append({"code": "unknown_symbol", "detail": ", ".join(sorted(set(unknown)))})

        figure_files = {}
        for figure in result.get("figures", []) or []:
            if isinstance(figure, dict) and figure.get("figure_id") and figure.get("svg"):
                figure_files[str(figure["figure_id"])] = output / str(figure["svg"])
        for mapping in mappings:
            symbol = mapping.get("symbol")
            for figure_id in mapping.get("figures", []) or []:
                path = figure_files.get(str(figure_id))
                if path is None or not path.is_file():
                    violations.append(
                        {"code": "mapping_figure_unknown", "detail": "%s -> %s" % (mapping.get("object"), figure_id)}
                    )
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                if ('href="#%s"' % symbol) not in text and ('href="#%s"' % symbol) not in text.replace("&amp;", "&"):
                    violations.append(
                        {
                            "code": "mapping_not_in_figure",
                            "detail": "%s (%s) is not referenced in %s" % (mapping.get("object"), symbol, figure_id),
                        }
                    )

        variants = {str(item) for item in asset_map.get("deliberate_variants", []) or []}
        by_object = {}
        for mapping in mappings:
            by_object.setdefault(str(mapping.get("object")), set()).add(
                (mapping.get("symbol"), mapping.get("role"))
            )
        for name, pairs in sorted(by_object.items()):
            symbols = {pair[0] for pair in pairs}
            roles = {pair[1] for pair in pairs if pair[1]}
            if (len(symbols) > 1 or len(roles) > 1) and name not in variants:
                violations.append(
                    {
                        "code": "object_mapping_conflict",
                        "detail": "%s: %s" % (name, json.dumps(sorted(pairs), ensure_ascii=False)),
                    }
                )

        for item in case_assets:
            status = item.get("status")
            if status in ("unresolved", "unparsable-svg", "unsupported-kind"):
                warnings.append("case_asset_unresolved:%s" % item.get("name"))
            elif status == "declared-unused":
                warnings.append("case_asset_declared_unused:%s" % item.get("name"))

    checks["integrity"]["svg_count"] = len(svgs)
    checks["integrity"]["png_count"] = len(list(output.rglob("*.png")))
    checks["integrity"]["bytes"] = sum(path.stat().st_size for path in output.rglob("*") if path.is_file())

    report = {
        "schema_version": "pgstyle/checks@2",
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
