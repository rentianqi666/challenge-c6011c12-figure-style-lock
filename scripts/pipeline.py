#!/usr/bin/env python3
"""pipeline.py - run the whole figure-series style lock for one case.

    python3 scripts/pipeline.py --input /input --work /app/work --output /app/output

Order of operations:

1. intake      - normalise an unknown case.json into brief.json
2. style       - explicit case rules / reference image -> tokens override (with provenance)
3. assets      - register case-provided assets as embeddable SVG symbols
4. figures     - restyle existing SVGs (geometry untouched) or build from specs
                 (case assets are used first; library icons are the fallback)
5. asset-map   - read back from the finished SVG `<use>` bindings, never guessed
6. render      - one PNG next to every SVG
7. result      - case_id + contract fields; the checker decides success/partial/failed
8. checks      - gate; non-zero exit code on any violation

Exit codes: 0 success, 1 check failed, 2 failed, 4 partial (some figure missing),
3 restyle audit failed (content not preserved).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import assets  # noqa: E402
import build_figure  # noqa: E402
import check_outputs  # noqa: E402
import contract  # noqa: E402
import emit_result  # noqa: E402
import extract_style  # noqa: E402
import intake  # noqa: E402
import pgstyle  # noqa: E402
import render_png  # noqa: E402
import restyle_svg  # noqa: E402

USE_RE = re.compile(r"<use\b[^>]*>")
ATTR_RE = re.compile(r'([A-Za-z_][\w:.-]*)="([^"]*)"')


def safe_name(value) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value)).strip("-")
    return cleaned or "figure"


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def match_symbol(name: str, registry: dict) -> str:
    text = str(name).lower()
    best, best_length = None, 0
    for symbol in registry.get("symbols", []):
        for keyword in symbol.get("keywords", []):
            if str(keyword).lower() in text and len(str(keyword)) > best_length:
                best, best_length = symbol["id"], len(str(keyword))
    return best or registry.get("default", "sym-sample")


def use_bindings(svg_text: str, role_by_hex: dict) -> list[dict]:
    """Every `<use>` in the finished figure with its symbol, id and colour role."""
    out = []
    for tag in USE_RE.findall(svg_text):
        attrs = dict(ATTR_RE.findall(tag))
        href = attrs.get("href") or attrs.get("xlink:href") or ""
        if not href.startswith("#"):
            continue
        out.append(
            {
                "symbol": href[1:],
                "role": role_by_hex.get((attrs.get("color") or "").upper()),
                "element_id": attrs.get("id"),
                "reference": href,
            }
        )
    return out


def figure_spec_path(work: Path, input_dir: Path, figure_id: str):
    for candidate in (
        work / "specs" / (safe_name(figure_id) + ".json"),
        input_dir / "specs" / (safe_name(figure_id) + ".json"),
        work / "specs" / (safe_name(figure_id) + ".figure.json"),
    ):
        if candidate.is_file():
            return candidate
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run the figure-series style lock pipeline")
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--case", default=None)
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--scale", type=float, default=2.0)
    parser.add_argument("--skip-check", action="store_true")
    args = parser.parse_args(argv)

    input_dir = Path(args.input)
    work = Path(args.work)
    output = Path(args.output)
    (work / "figures").mkdir(parents=True, exist_ok=True)
    (work / "reports").mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    symbols_dir = HERE.parent / "symbols"
    library = load_json(symbols_dir / "index.json", {"symbols": [], "default": "sym-sample"})

    intake.main(["--input", str(input_dir), "--work", str(work)] + (["--case", args.case] if args.case else []))
    brief = load_json(work / "brief.json", {}) or {}
    case = load_json(Path(brief.get("case_path"))) if brief.get("case_path") else {}
    case = case or {}
    case_id = brief.get("case_id") or case.get("case_id") or "unknown-case"

    # style: case rules and reference images win over the defaults
    default_tokens = pgstyle.load_tokens(args.tokens)
    tokens, provenance, style_unresolved = extract_style.extract(case, input_dir, default_tokens, brief)
    (work / "style.override.json").write_text(
        json.dumps({"provenance": provenance, "unresolved": style_unresolved}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # case assets: registered as symbols with a stable id
    registry = assets.load_registry(brief, input_dir, case)
    (work / "assets-registry.json").write_text(
        json.dumps({key: assets.public_record(record) for key, record in registry.items()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    figures: list[dict] = []
    unresolved: list[str] = []
    limitations: list[str] = list(style_unresolved)
    manifests: dict = {}
    audits: dict = {}

    layout = load_json(work / "mapping.json", {}) or {}

    def target_for(figure_id: str, name: str) -> Path:
        relative = layout.get(figure_id) or layout.get(name) or (name + ".svg")
        relative = str(relative)
        if not relative.lower().endswith(".svg"):
            relative = relative.rstrip("/") + "/" + name + ".svg"
        return output / relative

    for entry in brief.get("figures", []):
        figure_id = str(entry.get("figure_id"))
        name = safe_name(figure_id)
        source_svg = None
        for source in entry.get("sources", []):
            resolved = source.get("resolved")
            if resolved and resolved.lower().endswith(".svg"):
                source_svg = Path(resolved)
                break

        record = {"figure_id": figure_id, "source": None, "svg": None, "png": None, "path": None}

        if source_svg is not None:
            source_text = source_svg.read_text(encoding="utf-8-sig", errors="replace")
            restyled, report = pgstyle.restyle_svg(source_text, tokens)
            target = target_for(figure_id, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(restyled, encoding="utf-8")
            before = restyle_svg.content_signature(source_text)
            after = restyle_svg.content_signature(restyled)
            preserved = restyle_svg.audit(before, after)
            audits[figure_id] = preserved
            (work / "reports" / (name + ".restyle.json")).write_text(
                json.dumps(
                    {"preservation": preserved, "restyle": {k: v for k, v in report.items() if k != "colors_used"}},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            record.update(
                {
                    "source": str(source_svg),
                    "svg": str(target.relative_to(output)),
                    "path": str(target),
                    "mode": "restyle",
                    "content_preserved": preserved["content_preserved"],
                    "manual_review_required": preserved["manual_review_required"],
                    "preservation": preserved,
                }
            )
            if not preserved["content_preserved"]:
                unresolved.append("%s: restyle changed the content signature (see reports/%s.restyle.json)" % (figure_id, name))
            if preserved["manual_review_required"]:
                limitations.append(
                    "%s: source uses %s; those constructs were preserved untouched and need a visual check"
                    % (figure_id, ", ".join(preserved["effects_present"]) or "unrecognised structures")
                )
        else:
            spec_path = figure_spec_path(work, input_dir, figure_id)
            if spec_path is not None:
                spec = load_json(spec_path, {}) or {}
                spec.setdefault("figure_id", figure_id)
                svg_text, manifest = build_figure.build(spec, tokens, symbols_dir / "symbols.svg", registry)
                manifests[figure_id] = manifest
                target = target_for(figure_id, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(svg_text, encoding="utf-8")
                (work / "reports" / (name + ".build.json")).write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                record.update(
                    {
                        "source": str(spec_path),
                        "svg": str(target.relative_to(output)),
                        "path": str(target),
                        "mode": "build",
                        "node_count": manifest.get("node_count"),
                        "case_assets": manifest.get("assets", []),
                    }
                )
            else:
                unresolved.append("%s: no SVG source and no spec at work/specs/%s.json" % (figure_id, name))
                limitations.append("%s was not produced: the case names no SVG source for it and no spec was authored" % figure_id)
                figures.append(record)
                continue

        png_path = Path(record["path"]).with_suffix(".png")
        try:
            render = render_png.render(Path(record["path"]), png_path, scale=args.scale)
            record["render_backend"] = render.get("backend")
            if render.get("notes"):
                limitations.extend("%s: %s" % (name, note) for note in render["notes"])
        except Exception as error:
            record["render_backend"] = None
            unresolved.append("%s: PNG rendering failed (%s)" % (figure_id, error))
            limitations.append("%s: PNG preview could not be rendered" % figure_id)
            render = {"status": "failed", "error": str(error)}
        record["png"] = str(png_path.relative_to(output)) if png_path.is_file() else None
        (work / "reports" / (name + ".render.json")).write_text(
            json.dumps(render, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        figures.append(record)

    # bindings read back from the finished SVG -------------------------------
    role_by_hex = {value.upper(): role for role, value in pgstyle.roles(tokens).items()}
    registry_labels = {item["id"]: item.get("label", item["id"]) for item in library.get("symbols", [])}
    bindings: list[dict] = []
    for record in figures:
        if not record.get("path"):
            continue
        text = Path(record["path"]).read_text(encoding="utf-8-sig", errors="replace")
        node_labels = {}
        manifest = manifests.get(record["figure_id"], {})
        for node in manifest.get("nodes", []):
            node_labels[str(node.get("node_id"))] = node
        for binding in use_bindings(text, role_by_hex):
            entry = dict(binding)
            entry["figure_id"] = record["figure_id"]
            symbol = binding["symbol"]
            # a legend swatch is not an object of the figure: it repeats an
            # already-recorded binding and must not create a second row
            if "-legend-" in (binding.get("element_id") or ""):
                continue
            asset_record = next((item for item in registry.values() if item.get("symbol_id") == symbol), None)
            node_label = None
            element_id = binding.get("element_id") or ""
            prefix = "use-%s-" % symbol
            if element_id.startswith(prefix):
                node = node_labels.get(element_id[len(prefix):])
                if node:
                    node_label = node.get("label")
            if asset_record is not None:
                entry["object"] = asset_record.get("name") or registry_labels.get(symbol, symbol)
                entry["source"] = "case-provided"
                entry["source_path"] = asset_record.get("source_path")
                entry["sha256"] = asset_record.get("sha256")
                entry["render_mode"] = "embedded-svg" if asset_record.get("kind") == "svg" else "embedded-raster"
            else:
                entry["object"] = node_label or registry_labels.get(symbol, symbol)
                entry["source"] = "symbol-library"
                entry["source_path"] = "symbols/symbols.svg"
                entry["sha256"] = None
                entry["render_mode"] = "symbol-library"
            bindings.append(entry)

    # asset map: built from the bindings above, one row per (object, symbol, role)
    grouped: dict = {}
    for binding in bindings:
        key = (binding["object"], binding["symbol"], binding.get("role"))
        row = grouped.setdefault(
            key,
            {
                "object": binding["object"],
                "symbol": binding["symbol"],
                "role": binding.get("role"),
                "source": binding["source"],
                "source_path": binding.get("source_path"),
                "sha256": binding.get("sha256"),
                "render_mode": binding.get("render_mode"),
                "figures": [],
                "used_in": [],
            },
        )
        if binding["figure_id"] not in row["figures"]:
            row["figures"].append(binding["figure_id"])
        row["used_in"].append(
            {
                "figure_id": binding["figure_id"],
                "element_id": binding.get("element_id"),
                "reference": binding.get("reference"),
                "render_mode": binding.get("render_mode"),
            }
        )
    mappings = sorted(grouped.values(), key=lambda item: (str(item["object"]), str(item["symbol"])))

    case_assets = []
    for key, record in registry.items():
        used = [item for item in bindings if item["symbol"] == record.get("symbol_id")]
        status = record.get("status")
        if status == "ready":
            status = "verified" if used else "declared-unused"
        case_assets.append(
            {
                **assets.public_record(record),
                "status": status,
                "used_in": [
                    {
                        "figure_id": item["figure_id"],
                        "element_id": item.get("element_id"),
                        "reference": item.get("reference"),
                        "render_mode": item.get("render_mode"),
                    }
                    for item in used
                ],
            }
        )

    consistency: dict = {}
    for mapping in mappings:
        entry = consistency.setdefault(
            str(mapping["object"]),
            {"symbols": [], "roles": [], "figures": []},
        )
        if mapping["symbol"] not in entry["symbols"]:
            entry["symbols"].append(mapping["symbol"])
        if mapping.get("role") and mapping["role"] not in entry["roles"]:
            entry["roles"].append(mapping["role"])
        for figure_id in mapping["figures"]:
            if figure_id not in entry["figures"]:
                entry["figures"].append(figure_id)

    asset_map = {
        "schema_version": "pgstyle/asset-map@2",
        "case_id": case_id,
        "grid": library.get("grid", 24),
        "stroke_width": library.get("stroke_width", 1.6),
        "case_assets": case_assets,
        "mappings": mappings,
        "object_consistency": consistency,
        "rules": [
            "Every row in mappings was read back from a <use> reference in the finished SVG; nothing is inferred from a name.",
            "A case-provided asset keeps its own geometry and colours; the role is the colour of the box that carries it.",
            "One object keeps one symbol and one colour role across the series; a deliberate change must be listed in deliberate_variants.",
            "A declared case asset that does not appear in any figure is marked declared-unused, not silently mapped.",
        ],
    }
    (output / "asset-map.json").write_text(json.dumps(asset_map, ensure_ascii=False, indent=2), encoding="utf-8")

    style = {
        "schema_version": "pgstyle/style-config@2",
        "case_id": case_id,
        "tokens": {key: value for key, value in tokens.items() if not str(key).startswith("_")},
        "resolved": {
            "palette_roles": pgstyle.roles(tokens),
            "font_family": tokens["typography"]["family_stack"],
            "stroke_widths": tokens["stroke"]["widths"],
            "icon_grid": tokens["geometry"]["icon_grid"],
        },
        "override": provenance,
        "digest": pgstyle.tokens_digest(tokens),
        "reuse": "Copy style/tokens.json and symbols/ into the next case, then run the pipeline again; the fingerprints must match.",
    }
    (output / "style.json").write_text(json.dumps(style, ensure_ascii=False, indent=2), encoding="utf-8")

    figures_payload = []
    for record in figures:
        item = {
            "figure_id": record.get("figure_id"),
            "svg": record.get("svg"),
            "png": record.get("png"),
            "mode": record.get("mode"),
        }
        if record.get("content_preserved") is not None:
            item["content_preserved"] = record["content_preserved"]
        if record.get("manual_review_required") is not None:
            item["manual_review_required"] = record["manual_review_required"]
        if record.get("node_count") is not None:
            item["node_count"] = record["node_count"]
        if record.get("case_assets") is not None:
            item["case_assets"] = [
                {"asset_id": asset.get("asset_id"), "name": asset.get("name"), "kind": asset.get("kind"), "sha256": asset.get("sha256")}
                for asset in record["case_assets"]
            ]
        if record.get("render_backend") is not None:
            item["render_backend"] = record["render_backend"]
        figures_payload.append(item)

    contract_data = contract.find_contract(case)
    provisional = "partial" if figures_payload else "failed"
    result = emit_result.build_result(
        case_id, figures_payload, mappings, tokens, None, provisional, limitations, contract_data
    )
    result["case_assets"] = case_assets
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    checks_path = work / "checks.json"
    code = 0
    checks = {}
    if not args.skip_check:
        check_args = ["--output", str(output), "--tokens", args.tokens or "", "--report", str(checks_path)]
        if brief.get("case_path"):
            check_args += ["--case", str(brief["case_path"])]
        code = check_outputs.main(check_args)
        checks = load_json(checks_path, {}) or {}
        if checks_path.is_file():
            shutil.copyfile(checks_path, output / "checks.json")

    # the status is decided by the evidence, not by the absence of unresolved
    if not figures_payload:
        final_status = "failed"
    elif unresolved or code != 0 or any(not item.get("png") for item in figures_payload):
        final_status = "partial"
    else:
        final_status = "success"

    contract_report = (checks.get("checks", {}).get("contract", {}) or {}).get("contract_report")
    result = emit_result.build_result(
        case_id, figures_payload, mappings, tokens, checks, final_status, limitations, contract_data,
        contract_report=contract_report,
    )
    result["case_assets"] = case_assets
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "status": final_status,
        "case_id": case_id,
        "figures": len(figures_payload),
        "unresolved": unresolved,
        "checks": "pass" if code == 0 else "fail",
        "case_assets": {item["name"]: item["status"] for item in case_assets} if case_assets else {},
        "style_override": sorted(provenance),
        "output": str(output),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if final_status == "failed":
        return 2
    if any("restyle changed the content signature" in item for item in unresolved):
        return 3
    if final_status == "partial":
        return 4
    return 0 if code == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
