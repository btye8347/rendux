"""Jinja filters RendUX widgets use (0.2). Installed on every renderer env."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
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


# ── R-3: agenda ────────────────────────────────────────────────────────────


def _parse_day_or_time(value: Any) -> date | datetime | None:
    if not isinstance(value, str) or not value:
        return None
    dt = parse_iso(value)
    if dt is not None:
        return dt
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _fmt_time(dt: datetime, clock: str) -> str:
    if clock == "12h":
        hour = dt.hour % 12 or 12
        return f"{hour}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"
    return f"{dt.hour:02d}:{dt.minute:02d}"


def _day_label(day: date, today: date) -> str:
    if day == today:
        return "Today"
    if day == today + timedelta(days=1):
        return "Tomorrow"
    return f"{day:%a} {day.day} {day:%b}"


def rx_agenda(items: Iterable[Any], days: Any = 3, clock: Any = "24h", now: Any = None) -> list[dict[str, Any]]:
    """Group events into day buckets: today plus ``days - 1`` days.

    All-day events first in each day, then timed events by start. Events that
    span midnight (or several all-day dates) appear on every day they cover.
    Days without events are left out.
    """
    events = [i for i in (items or []) if isinstance(i, dict)]
    n_days = days if isinstance(days, int) and not isinstance(days, bool) and days >= 1 else 3
    clock = clock if clock in ("12h", "24h") else "24h"

    tz: Any = timezone.utc
    for ev in events:
        start = _parse_day_or_time(ev.get("start"))
        if isinstance(start, datetime):
            tz = start.tzinfo
            break
    now_dt = parse_iso(now) if isinstance(now, str) else now if isinstance(now, datetime) else None
    now_dt = (now_dt or datetime.now(timezone.utc)).astimezone(tz)
    today = now_dt.date()
    last = today + timedelta(days=n_days - 1)

    buckets: dict[date, list[tuple[tuple, dict[str, Any]]]] = {}

    def add(day: date, key: tuple, entry: dict[str, Any]) -> None:
        if today <= day <= last:
            buckets.setdefault(day, []).append((key, entry))

    for order, ev in enumerate(events):
        start = _parse_day_or_time(ev.get("start"))
        if start is None:
            continue
        end = _parse_day_or_time(ev.get("end"))
        base = {k: ev.get(k) for k in ("title", "location", "label")}
        if ev.get("all_day") or not isinstance(start, datetime):
            first = start.astimezone(tz).date() if isinstance(start, datetime) else start
            if isinstance(end, datetime):
                stop = end.astimezone(tz).date()
            elif isinstance(end, date):
                stop = end
            else:
                stop = first + timedelta(days=1)
            stop = max(stop, first + timedelta(days=1))
            day = first
            while day < stop and day <= last:
                add(day, (0, 0, order), {**base, "all_day": True, "time": "All day"})
                day += timedelta(days=1)
            continue
        s_dt = start.astimezone(tz)
        e_dt = end.astimezone(tz) if isinstance(end, datetime) else None
        first = s_dt.date()
        final = first
        if e_dt is not None and e_dt > s_dt:
            final = (e_dt - timedelta(microseconds=1)).date()
        day = first
        while day <= final and day <= last:
            if day == first:
                text = _fmt_time(s_dt, clock)
                if e_dt is not None and e_dt > s_dt:
                    text += " – " + _fmt_time(e_dt, clock)
                key = (1, s_dt.timestamp(), order)
                continued = False
            elif day == final:
                text = "until " + _fmt_time(e_dt, clock)  # type: ignore[arg-type]
                key = (1, datetime.combine(day, time(0), tz).timestamp(), order)
                continued = True
            else:
                text = "All day"
                key = (0, 0, order)
                continued = True
            add(day, key, {**base, "all_day": False, "time": text, "continued": continued,
                           "start": s_dt.isoformat()})
            day += timedelta(days=1)

    out = []
    for day in sorted(buckets):
        entries = [e for _, e in sorted(buckets[day], key=lambda pair: pair[0])]
        out.append({"date": day.isoformat(), "label": _day_label(day, today), "events": entries})
    return out


def install_filters(env: Environment) -> Environment:
    env.filters.setdefault("rx_age", rx_age)
    env.filters.setdefault("rx_ago", rx_ago)
    env.filters.setdefault("rx_sort_status", rx_sort_status)
    env.filters.setdefault("rx_group", rx_group)
    env.filters.setdefault("rx_duration_ms", rx_duration_ms)
    env.filters.setdefault("rx_aspect", rx_aspect)
    env.filters.setdefault("rx_agenda", rx_agenda)
    env.tests.setdefault("rx_external", rx_is_external)
    env.tests.setdefault("rx_iso_datetime", rx_is_iso_datetime)
    return env
