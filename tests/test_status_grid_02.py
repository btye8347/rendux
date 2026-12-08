"""R-4: status_grid groups, links, ages; summary prop."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.filters import rx_age, rx_group, rx_sort_status
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_props
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("status_grid"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _renderer(strict: bool = True) -> LayoutRenderer:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=strict)


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate(kind, name, data):
    assert bool(validate_props("status_grid", data)) == (kind == "invalid"), name


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_strict_render(kind, name, data):
    r = _renderer()
    node = {"widget": "status_grid", **data}
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            r.render([node], {})
        return
    html = r.render([node], {})
    assert csp_problems(html) == []
    for item in data["items"]:
        assert item["label"] in html


def _labels(html: str) -> list[str]:
    return re.findall(r'class="status-item-label[^"]*"[^>]*>([^<]+)<', html)


def test_down_first_and_groups():
    data = next(d for _, n, d in FIXTURES if n == "valid-grouped-down-first")
    html = _renderer().render([{"widget": "status_grid", **data}], {})
    assert re.findall(r'class="status-grid-group">([^<]+)<', html) == ["Core", "Edge"]
    assert _labels(html) == ["Beta", "Alpha", "Gamma", "Delta"]
    assert 'href="/checks/beta"' in html and 'href="/checks/beta" target' not in html
    assert 'href="https://example.org/delta" target="_blank" rel="noopener noreferrer"' in html
    assert 'datetime="2026-12-08T14:30:00-06:00" data-rx-time="age"' in html


def test_sort_label_is_case_insensitive():
    data = next(d for _, n, d in FIXTURES if n == "valid-sort-label")
    assert _labels(_renderer().render([{"widget": "status_grid", **data}], {})) == ["A", "b", "c"]


def test_ungrouped_items_come_first_without_heading():
    data = next(d for _, n, d in FIXTURES if n == "edge-group-by-with-ungrouped")
    html = _renderer().render([{"widget": "status_grid", **data}], {})
    assert _labels(html) == ["Loose", "Grouped"]
    assert html.count('class="status-grid-group"') == 1


def test_filters():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 8, 20, 30, tzinfo=timezone.utc)
    assert rx_age("2026-12-08T20:29:30Z", now) == "now"
    assert rx_age("2026-12-08T20:00:00+00:00", now) == "30 min"
    assert rx_age("2026-12-08T14:30:00-06:00", now) == "now"
    assert rx_age("2026-12-08T17:30:00Z", now) == "3 h"
    assert rx_age("2026-12-06T20:30:00Z", now) == "2 d"
    assert rx_age("2026-12-08T20:30:00", now) == ""  # no offset: not formatted
    items = [{"status": "ok"}, {"status": "warn"}, {"status": "error"}, {"status": "ok", "n": 2}]
    assert [i["status"] for i in rx_sort_status(items, "down_first")] == ["error", "warn", "ok", "ok"]
    assert rx_sort_status(items, "down_first")[-1] == {"status": "ok", "n": 2}
    assert [g for g, _ in rx_group([{"group": "b"}, {"group": "a"}, {}], "group")] == ["", "b", "a"]


def test_demo_new_page():
    r = TestClient(create_app()).get("/new")
    assert r.status_code == 200
    assert _labels(r.text)[:2] == ["Beta", "Alpha"]
    assert csp_problems(r.text) == []
