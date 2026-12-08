"""Validate host data against RendUX contracts (0.2).

Hosts and RendUX check the same shapes: widget props against
``contracts/widgets/<name>.json``, async panel answers against the envelope in
``contracts/envelope.json`` (R-1), and the bundled fixtures in
``contracts/fixtures/<feature>/`` (``valid-*``, ``edge-*``, ``invalid-*``).

All functions return a list of error strings; an empty list means valid.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from rendux.core.contracts import canonical_prop_names, load_widget_registry
from rendux.paths import contracts_dir

# ISO 8601 date-time with an explicit offset (Z or ±hh:mm), per the 0.2 rules.
_ISO_OFFSET_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$"
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

FIXTURE_KINDS = ("valid", "edge", "invalid")


def is_iso_datetime(value: Any) -> bool:
    """True for an ISO 8601 date-time string that carries an offset."""
    if not isinstance(value, str) or not _ISO_OFFSET_RE.match(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def is_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_type(spec: dict[str, Any], value: Any, where: str) -> list[str]:
    t = spec.get("type")
    if value is None:
        return []
    if isinstance(value, str) and value.startswith(("$ctx.", "$item")):
        return []  # sigils resolve at render time
    if t == "string":
        ok = isinstance(value, (str, int, float)) and not isinstance(value, bool)
    elif t == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif t == "bool":
        ok = isinstance(value, bool)
    elif t == "list":
        ok = isinstance(value, list)
    elif t in ("object", "dict"):
        ok = isinstance(value, dict)
    elif t == "enum":
        allowed = spec.get("enum", [])
        if value not in allowed:
            return [f"{where}: {value!r} not one of {allowed}"]
        return []
    elif t == "datetime":
        if not is_iso_datetime(value):
            return [f"{where}: {value!r} is not an ISO 8601 date-time with offset"]
        return []
    elif t == "date_or_datetime":
        if not (is_iso_datetime(value) or is_iso_date(value)):
            return [f"{where}: {value!r} is not an ISO 8601 date or date-time with offset"]
        return []
    elif t == "int":
        ok = isinstance(value, int) and not isinstance(value, bool) and value >= spec.get("min", 1)
    elif t == "duration":
        ok = isinstance(value, (int, str)) and not isinstance(value, bool) and bool(
            re.match(r"^\d+(ms|s|m|h)?$", str(value))
        )
    else:
        ok = True
    if not ok:
        return [f"{where}: expected {t}, got {type(value).__name__}"]
    extra: list[str] = []
    if t == "object" and spec.get("fields"):
        extra += _check_fields(spec["fields"], value, where)
    if t == "list" and spec.get("of"):
        for i, entry in enumerate(value):
            extra += _check_type(spec["of"], entry, f"{where}[{i}]")
    if "max_items" in spec and isinstance(value, list) and len(value) > spec["max_items"]:
        extra.append(f"{where}: at most {spec['max_items']} items")
    return extra


def _check_fields(schema: dict[str, Any], obj: Any, where: str) -> list[str]:
    """Check an object against {"required": {...}, "optional": {...}}."""
    if not isinstance(obj, dict):
        return [f"{where}: expected an object"]
    errors: list[str] = []
    required = schema.get("required", {})
    optional = schema.get("optional", {})
    for key, spec in required.items():
        if key not in obj:
            errors.append(f"{where}: missing required field {key!r}")
        else:
            errors += _check_type(spec, obj[key], f"{where}.{key}")
    for key, value in obj.items():
        if key in required:
            continue
        if key not in optional:
            errors.append(f"{where}: unknown field {key!r}")
            continue
        errors += _check_type(optional[key], value, f"{where}.{key}")
    return errors


def collection_key(contract: dict[str, Any]) -> str | None:
    """Prop that holds the collection checked by ``item_schema``."""
    if contract.get("collection"):
        return contract["collection"]
    props = contract.get("props", {})
    for candidate in ("items", "events", "messages"):
        if candidate in props:
            return candidate
    return None


def validate_props(widget: str, props: dict[str, Any]) -> list[str]:
    """Validate resolved widget props against the widget's verified contract."""
    contract = load_widget_registry().get(widget)
    if contract is None:
        return [f"unknown widget {widget!r}"]
    if not isinstance(props, dict):
        return [f"{widget}: props must be an object"]
    errors: list[str] = []
    alias_map = canonical_prop_names(contract)
    spec_props = contract.get("props", {})
    canonical: dict[str, Any] = {}
    for key, value in props.items():
        name = alias_map.get(key)
        if name is None:
            if contract.get("status") == "verified":
                errors.append(f"{widget}: unknown prop {key!r}")
            continue
        canonical[name] = value
    for name, spec in spec_props.items():
        if spec.get("required") and name not in canonical:
            errors.append(f"{widget}: missing required prop {name!r}")
    for name, value in canonical.items():
        errors += _check_type(spec_props[name], value, f"{widget}.{name}")
    item_schema = contract.get("item_schema")
    key = collection_key(contract)
    if item_schema and key and isinstance(canonical.get(key), list):
        for i, item in enumerate(canonical[key]):
            errors += _check_fields(item_schema, item, f"{widget}.{key}[{i}]")
    summary = canonical.get("summary")
    if summary is not None:
        errors += validate_summary(summary, f"{widget}.summary")
    return errors


# ── panel envelope (R-1) and summary (R-4) ───────────────────────────────────


def load_envelope_contract() -> dict[str, Any]:
    return json.loads((contracts_dir() / "envelope.json").read_text(encoding="utf-8"))


def validate_summary(summary: Any, where: str = "summary") -> list[str]:
    schema = load_envelope_contract()["summary"]
    return _check_fields(schema, summary, where)


def validate_envelope(envelope: Any) -> list[str]:
    """Validate an async panel answer (R-1 envelope)."""
    contract = load_envelope_contract()
    errors = _check_fields(contract["fields"], envelope, "envelope")
    if errors:
        return errors
    state = envelope["state"]
    for key in contract["required_by_state"].get(state, []):
        if not envelope.get(key):
            errors.append(f"envelope: state {state!r} requires {key!r}")
    widget = envelope.get("widget")
    if widget:
        props = envelope.get("props") or {}
        errors += validate_props(widget, props)
    elif envelope.get("props"):
        errors.append("envelope: 'props' given without 'widget'")
    return errors


# ── shell header (R-10) ──────────────────────────────────────────────────────


def validate_shell_header(header: Any) -> list[str]:
    """Validate a ``shell.header`` block."""
    from rendux.core.contracts import load_grammar

    schema = load_grammar()["shell"]["header"]["fields"]
    return _check_fields(schema, header, "shell.header")


# ── layout nodes ─────────────────────────────────────────────────────────────


def validate_layout(nodes: list[Any], *, data: dict[str, Any] | None = None) -> list[str]:
    """Lint RDL layout nodes strictly; return error messages only."""
    from rendux.core.lint_rdl import RdlLinter

    view: dict[str, Any] = {"workspace": {"layout": nodes}}
    if data:
        view["data"] = data
    issues = RdlLinter(strict=True).lint_views_config({"views": {"fixture": view}})
    return [f"{i.path}: {i.message}" for i in issues if i.level == "error"]


# ── fixtures ─────────────────────────────────────────────────────────────────


def fixtures_dir() -> Path:
    return contracts_dir() / "fixtures"


def iter_fixtures(feature: str) -> Iterator[tuple[str, str, Any]]:
    """Yield ``(kind, name, data)`` for each fixture of a feature.

    ``kind`` is ``valid``, ``edge`` (valid but unusual) or ``invalid``.
    """
    root = fixtures_dir() / feature
    for path in sorted(root.glob("*.json")):
        kind = path.stem.split("-", 1)[0]
        if kind not in FIXTURE_KINDS:
            continue
        yield kind, path.stem, json.loads(path.read_text(encoding="utf-8"))


def list_fixture_features() -> list[str]:
    root = fixtures_dir()
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir())
