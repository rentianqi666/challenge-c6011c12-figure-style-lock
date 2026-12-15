#!/usr/bin/env python3
"""contract.py - read a case's output contract and check result.json against it.

Test cases describe `output_contract` in several dialects: a flat list of
required fields, a JSON-Schema-shaped object with `required` / `properties` /
`items`, or a list of deliverable paths. This module understands the common
ones, resolves dotted paths (and `[]` array traversal), validates the declared
types, and keeps every deliverable path inside the output directory.
"""

from __future__ import annotations

import re
from pathlib import Path

CONTRACT_KEYS = ("output_contract", "outputContract", "contract", "outputs_contract")
PATH_KEYS = ("artifacts", "files", "outputs", "paths", "deliverables", "required_files")
FILE_SUFFIXES = (".svg", ".png", ".json", ".md", ".csv", ".txt", ".yaml", ".yml")


def find_contract(case) -> dict:
    if not isinstance(case, dict):
        return {}
    for key in CONTRACT_KEYS:
        if isinstance(case.get(key), dict):
            return case[key]
    return {}


def _schema_paths(schema, prefix: str = "") -> list[str]:
    out: list[str] = []
    if not isinstance(schema, dict):
        return out
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = schema.get("required")
    if isinstance(required, list):
        for name in required:
            name = str(name)
            path = "%s.%s" % (prefix, name) if prefix else name
            out.append(path)
            if isinstance(properties.get(name), dict):
                out.extend(_schema_paths(properties[name], path))
    for name, child in properties.items():
        path = "%s.%s" % (prefix, name) if prefix else str(name)
        if isinstance(child, dict):
            out.extend(_schema_paths(child, path))
    items = schema.get("items")
    if isinstance(items, dict) and prefix:
        out.extend(_schema_paths(items, prefix + "[]"))
    return out


def required_paths(contract: dict) -> list[str]:
    """Every field path the contract asks for, in a stable order."""
    if not isinstance(contract, dict):
        return []
    paths: list[str] = []
    for key in ("required_fields", "fields", "must_have"):
        value = contract.get(key)
        if isinstance(value, list):
            paths.extend(str(item) for item in value)
        elif isinstance(value, dict):
            paths.extend(str(key) for key in value)
    if isinstance(contract.get("required"), list):
        if isinstance(contract.get("properties"), dict):
            paths.extend(_schema_paths(contract))
        else:
            paths.extend(str(item) for item in contract["required"])
    elif isinstance(contract.get("properties"), dict) and not paths:
        paths.extend(str(key) for key in contract["properties"])
    seen = set()
    out = []
    for path in paths:
        path = str(path).strip()
        if path and path not in seen:
            seen.add(path)
            out.append(path)
    return out


def resolve_path(value, path: str) -> list:
    """Values found at a dotted path; `[]` walks every element of an array."""
    current = [value]
    for part in str(path).split("."):
        nxt = []
        array = part.endswith("[]")
        key = part[:-2] if array else part
        index = None
        match = re.match(r"^([^\[\]]+)\[(\d+)\]$", key)
        if match:
            key, index = match.group(1), int(match.group(2))
        for item in current:
            if isinstance(item, list) and key == "":
                nxt.extend(item)
                continue
            if isinstance(item, dict) and key in item:
                child = item[key]
                if array and isinstance(child, list):
                    nxt.extend(child)
                elif index is not None and isinstance(child, list):
                    if index < len(child):
                        nxt.append(child[index])
                else:
                    nxt.append(child)
        current = nxt
        if not current:
            break
    return current


def present(result, path: str) -> tuple[bool, list]:
    values = resolve_path(result, path)
    return any(value is not None for value in values), values


def required_artifacts(contract: dict) -> list[str]:
    if not isinstance(contract, dict):
        return []
    found: list[str] = []
    for key in PATH_KEYS:
        value = contract.get(key)
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    found.append(item)
                elif isinstance(item, dict) and isinstance(item.get("path"), str):
                    found.append(item["path"])
    return [item for item in found if str(item).lower().endswith(FILE_SUFFIXES)]


def _type_ok(value, declared: str) -> bool:
    table = {
        "object": dict,
        "array": list,
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
    }
    expected = table.get(str(declared))
    if expected is None:
        return True
    if declared == "boolean":
        return isinstance(value, bool)
    if declared in ("number", "integer") and isinstance(value, bool):
        return False
    return isinstance(value, expected)


def schema_errors(value, schema, path: str = "") -> list[dict]:
    """Validate the JSON-Schema subset the cases use (type/required/properties/items)."""
    errors: list[dict] = []
    if not isinstance(schema, dict):
        return errors
    declared = schema.get("type")
    if isinstance(declared, str) and not _type_ok(value, declared):
        errors.append({"path": path or "$", "error": "type", "expected": declared})
    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for name in required:
                if name not in value or value[name] is None:
                    errors.append({"path": ("%s.%s" % (path, name)) if path else str(name), "error": "required"})
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for name, child in properties.items():
                if name in value and value[name] is not None:
                    errors.extend(schema_errors(value[name], child, ("%s.%s" % (path, name)) if path else str(name)))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            errors.extend(schema_errors(item, schema["items"], "%s[%d]" % (path, index)))
    return errors


def safe_relative(relative: str) -> bool:
    """Reject absolute paths and any path that climbs out of the output root."""
    text = str(relative).replace("\\", "/")
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        return False
    return ".." not in Path(text).parts


def contract_report(result: dict, contract: dict, output: Path) -> dict:
    report = {
        "contract_found": bool(contract),
        "required_paths": required_paths(contract),
        "missing": [],
        "type_errors": [],
        "unsafe_paths": [],
        "missing_artifacts": [],
    }
    for path in report["required_paths"]:
        ok, _ = present(result, path)
        if not ok:
            report["missing"].append(path)

    if isinstance(contract.get("properties"), dict):
        report["type_errors"] = schema_errors(result, {"properties": contract["properties"]})
    elif isinstance(contract.get("items"), dict) or contract.get("type"):
        report["type_errors"] = schema_errors(result, contract)

    for relative in set(required_artifacts(contract)):
        if not safe_relative(relative):
            report["unsafe_paths"].append(relative)
        elif not (output / relative).is_file():
            report["missing_artifacts"].append(relative)
    return report
