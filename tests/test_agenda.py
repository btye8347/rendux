"""R-3: agenda."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.filters import rx_agenda
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_props
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("agenda"))
NOW = "2026-12-08T09:00:00-06:00"


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _fx(name: str) -> dict:
    return next(d for _, n, d in FIXTURES if n == name)


def _render(data: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=True).render([{"widget": "agenda", **data}], {"rx_now": NOW})


def _days(html: str) -> list[tuple[str, list[tuple[str, str]]]]:
    out = []
    for label, body in re.findall(r'<time datetime="[^"]+">([^<]+)</time></h3>(.*?)</ul>', html, re.S):
        rows = re.findall(r'agenda-time">([^<]+)<.*?agenda-title">([^<]+)<', body, re.S)
        out.append((label, rows))
    return out


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate_and_render(kind, name, data):
    assert bool(validate_props("agenda", data)) == (kind == "invalid"), name
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            _render(data)
        return
    assert csp_problems(_render(data)) == []


def test_mixed_groups_12h():
    days = _days(_render(_fx("valid-mixed")))
    assert days == [
        ("Today", [("All day", "Holiday"), ("2:00 PM – 3:00 PM", "Review"), ("11:00 PM – 1:00 AM", "Night job")]),
        ("Tomorrow", [("All day", "Trip"), ("until 1:00 AM", "Night job"), ("8:30 AM", "Call")]),
        ("Thu 10 Dec", [("All day", "Trip"), ("6:00 PM – 7:00 PM", "Dinner")]),
    ]


def test_labels_and_location_render():
    html = _render(_fx("valid-mixed"))
    assert '<span class="agenda-tag">Work</span>' in html
    assert '<span class="agenda-location">Room 2</span>' in html
    assert "Yesterday" not in html and "Too late" not in html


def test_24h_sorted_one_day():
    assert _days(_render(_fx("valid-24h-one-day"))) == [("Today", [("07:05", "Morning"), ("14:00", "Afternoon")])]


def test_defaults_and_empty():
    assert _days(_render(_fx("edge-defaults"))) == [("Today", [("All day", "Only all-day")])]
    assert "Nothing planned" in _render(_fx("edge-empty-items"))


def test_midnight_end_does_not_spill_and_multi_day_timed():
    items = [
        {"start": "2026-12-08T22:00:00-06:00", "end": "2026-12-09T00:00:00-06:00", "all_day": False, "title": "Late"},
        {"start": "2026-12-08T20:00:00-06:00", "end": "2026-12-10T08:00:00-06:00", "all_day": False, "title": "Long"},
    ]
    days = rx_agenda(items, 3, "24h", NOW)
    assert [(d["label"], [(e["time"], e["title"]) for e in d["events"]]) for d in days] == [
        ("Today", [("20:00 – 08:00", "Long"), ("22:00 – 00:00", "Late")]),
        ("Tomorrow", [("All day", "Long")]),
        ("Thu 10 Dec", [("until 08:00", "Long")]),
    ]


def test_demo_page_has_agenda():
    r = TestClient(create_app()).get("/new")
    assert "widget-agenda" in r.text and "Today" in r.text
