#!/usr/bin/env python3
"""emit_result.py - write the result.json the platform reads.

The platform requires `case_id` plus every field the case's `output_contract`
declares. This module builds a complete default result, then fills each
required field from the artefact list instead of inventing a value. A field it
cannot fill is written as null and listed in `unresolved`, so the checker (and
a human) sees the gap. The same contract report is recorded in
`contract_report` so a reviewer can see exactly which paths were checked.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as contract_module  # noqa: E402
import pgstyle  # noqa: E402

GENERIC_FILLERS = {
    "figures": lambda ctx: ctx["figures"],
    "figure": lambda ctx: ctx["figures"],
    "outputs": lambda ctx: ctx["artifacts"],
    "artifacts": lambda ctx: ctx["artifacts"],
    "files": lambda ctx: ctx["artifacts"],
    "assets": lambda ctx: ctx["assets"],
    "case_assets": lambda ctx: ctx["case_assets"],
    "asset_map": lambda ctx: "asset-map.json",
    "asset_mapping": lambda ctx: ctx["assets"],
    "style": lambda ctx: "style.json",
    "style_config": lambda ctx: "style.json",
    "case_id": lambda ctx: ctx["case_id"],
    "status": lambda ctx: ctx["status"],
}


def build_result(
    case_id: str,
    figures: list[dict],
    assets: list[dict],
    tokens: dict,
    checks: dict | None,
    status: str,
    limitations: list[str],
    contract: dict | None = None,
    extra: dict | None = None,
    contract_report: dict | None = None,
    case_assets: list[dict] | None = None,
) -> dict:
    artifacts = []
    for figure in figures:
        for key in ("svg", "png"):
            if figure.get(key):
                artifacts.append(figure[key])
    artifacts += ["style.json", "asset-map.json", "result.json"]

    report = contract_report or {
        "contract_found": bool(contract),
        "required_paths": contract_module.required_paths(contract or {}),
        "missing": [],
        "type_errors": [],
        "unsafe_paths": [],
        "missing_artifacts": [],
    }

    result = {
        "schema_version": "pgstyle/result@2",
        "case_id": case_id,
        "status": status,
        "summary": "%d figure(s) emitted with one locked style; %d asset mapping(s) recorded."
        % (len(figures), len(assets)),
        "figures": figures,
        "assets": assets,
        "case_assets": case_assets or [],
        "asset_map": "asset-map.json",
        "style": "style.json",
        "style_config": "style.json",
        "style_digest": pgstyle.tokens_digest(tokens),
        "checks": "checks.json",
        "contract_report": report,
        "artifacts": sorted(set(artifacts)),
        "limitations": list(limitations),
        "unresolved": [],
    }

    context = {
        "figures": figures,
        "assets": assets,
        "case_assets": case_assets or [],
        "artifacts": sorted(set(artifacts)),
        "case_id": case_id,
        "status": status,
    }
    for field in contract_module.required_paths(contract or {}):
        if "." in field or "[" in field:
            # nested paths are validated by the checker; the structures above
            # already carry svg/png/figure_id on every figure entry
            continue
        if field in result:
            continue
        filler = GENERIC_FILLERS.get(field.lower())
        if filler is not None:
            result[field] = filler(context)
        else:
            result[field] = None
            result["unresolved"].append("contract field %r has no known filler" % field)

    if extra:
        for key, value in extra.items():
            result.setdefault(key, value)

    if checks is not None:
        result["checks_status"] = checks.get("status")
        result["violations"] = [item.get("code") for item in checks.get("violations", [])]
        if not result["violations"]:
            result.pop("violations", None)
        if checks.get("warnings"):
            result["warnings"] = checks["warnings"]
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Emit result.json")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--figures", required=True, help="JSON list of figure records")
    parser.add_argument("--output", required=True)
    parser.add_argument("--tokens", default=None)
    parser.add_argument("--checks", default=None)
    parser.add_argument("--contract", default=None, help="case.json (for the output contract)")
    parser.add_argument("--status", default="partial")
    args = parser.parse_args(argv)

    tokens = pgstyle.load_tokens(args.tokens)
    figures = json.loads(Path(args.figures).read_text(encoding="utf-8-sig"))
    checks = json.loads(Path(args.checks).read_text(encoding="utf-8-sig")) if args.checks and Path(args.checks).is_file() else None
    contract_data = {}
    if args.contract and Path(args.contract).is_file():
        case = json.loads(Path(args.contract).read_text(encoding="utf-8-sig"))
        contract_data = contract_module.find_contract(case)
    report = None
    if checks:
        report = (checks.get("checks", {}).get("contract", {}) or {}).get("contract_report")
    result = build_result(args.case_id, figures, [], tokens, checks, args.status, [], contract_data, contract_report=report)
    out = Path(args.output) / "result.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "result": str(out), "unresolved": result["unresolved"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
