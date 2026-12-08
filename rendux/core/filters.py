"""Jinja filters RendUX widgets use (0.2). Installed on every renderer env."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable

from jinja2 import Environment

# R-4: "down first" ordering for status values.
STATUS_SEVERITY = {"error": 0, "warn": 1, "unknown": 2, "info": 3, "default": 4, "ok": 5}


def parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt


def rx_age(value: Any, now: datetime | None = None) -> str:
    """Compact age of an ISO time: "now", "5 min", "3 h", "2 d" (server fallback;
    the browser re-renders it in place)."""
    dt = parse_iso(value)
    if dt is None:
        return ""
    now = now or datetime.now(timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "now"
    if secs < 3600:
        return f"{secs // 60} min"
    if secs < 86400:
        return f"{secs // 3600} h"
    return f"{secs // 86400} d"


def rx_ago(value: Any) -> str:
    age = rx_age(value)
    if not age:
        return ""
    return "just now" if age == "now" else f"{age} ago"


def rx_sort_status(items: Iterable[Any], sort: Any = "none") -> list[Any]:
    """Stable sort for status items: ``down_first`` | ``label`` | ``none``."""
    seq = list(items or [])
    if sort == "down_first":
        return sorted(
            seq,
            key=lambda i: STATUS_SEVERITY.get((i or {}).get("status", "unknown"), 2)
            if isinstance(i, dict) else 2,
        )
    if sort == "label":
        return sorted(seq, key=lambda i: str((i or {}).get("label", "")).casefold() if isinstance(i, dict) else "")
    return seq


def rx_group(items: Iterable[Any], field: str | None) -> list[tuple[str, list[Any]]]:
    """Group dict items by ``field`` in order of first appearance.

    Items without the field come first under an empty group name.
    """
    seq = list(items or [])
    if not field:
        return [("", seq)]
    order: list[str] = []
    groups: dict[str, list[Any]] = {}
    for item in seq:
        name = str(item.get(field) or "") if isinstance(item, dict) else ""
        if name not in groups:
            groups[name] = []
            order.append(name)
        groups[name].append(item)
    if "" in groups:
        order.remove("")
        order.insert(0, "")
    return [(name, groups[name]) for name in order]


def rx_is_external(href: Any) -> bool:
    return isinstance(href, str) and href.startswith(("http://", "https://", "//"))


def rx_duration_ms(value: Any) -> int:
    """``10s`` / ``500ms`` / bare seconds → milliseconds (0 when invalid)."""
    from rendux.core.layout import parse_duration_ms  # avoid an import cycle

    return parse_duration_ms(value) or 0


def rx_aspect(value: Any) -> tuple[int, int] | None:
    """``"4:3"`` → ``(400, 300)``: width/height attributes that reserve the box."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*$", str(value or ""))
    if not m:
        return None
    w, h = float(m.group(1)), float(m.group(2))
    if w <= 0 or h <= 0:
        return None
    return round(w * 100), round(h * 100)


def rx_is_iso_datetime(value: Any) -> bool:
    return parse_iso(value) is not None


def install_filters(env: Environment) -> Environment:
    env.filters.setdefault("rx_age", rx_age)
    env.filters.setdefault("rx_ago", rx_ago)
    env.filters.setdefault("rx_sort_status", rx_sort_status)
    env.filters.setdefault("rx_group", rx_group)
    env.filters.setdefault("rx_duration_ms", rx_duration_ms)
    env.filters.setdefault("rx_aspect", rx_aspect)
    env.tests.setdefault("rx_external", rx_is_external)
    env.tests.setdefault("rx_iso_datetime", rx_is_iso_datetime)
    return env
