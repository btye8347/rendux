"""Shell header (R-10): normalise ``shell.header`` for the shell template."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from rendux.core.layout import LayoutConfigError, parse_duration_ms
from rendux.core.validate import validate_shell_header

_log = logging.getLogger("rendux.shell")


def build_header(header: Any, *, strict: bool = False) -> dict[str, Any] | None:
    """Return template-ready header settings, or ``None`` when there is no header.

    Strict mode raises :class:`LayoutConfigError` on an invalid block; otherwise
    invalid keys are dropped with a log warning.
    """
    if header is None or header == {}:
        return None
    errors = validate_shell_header(header)
    if errors:
        if strict:
            raise LayoutConfigError("Invalid shell.header: " + "; ".join(errors))
        _log.warning("invalid shell.header ignored in part: %s", "; ".join(errors))
    if not isinstance(header, dict):
        return None

    out: dict[str, Any] = {
        "title": header.get("title") if isinstance(header.get("title"), str) else None,
        "greeting": header.get("greeting") if isinstance(header.get("greeting"), str) else None,
        "clock": header.get("clock") if header.get("clock") in ("12h", "24h") else None,
        "date": header.get("date") is True,
        "tz": header.get("tz") if isinstance(header.get("tz"), str) else None,
        "status": None,
        "now": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    status = header.get("status")
    if isinstance(status, dict) and isinstance(status.get("load"), str) and status["load"]:
        every = parse_duration_ms(status["every"]) if "every" in status else None
        stale = status.get("stale_after")
        out["status"] = {
            "load": status["load"],
            "every_ms": every,
            "pause_hidden": status.get("pause_hidden", True) is not False,
            "stale_after": stale if isinstance(stale, int) and not isinstance(stale, bool) and stale >= 1 else None,
        }
    return out
