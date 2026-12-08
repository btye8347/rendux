"""R-9: link_grid."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_props
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("link_grid"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _renderer() -> LayoutRenderer:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=True)


def _render(data: dict) -> str:
    return _renderer().render([{"widget": "link_grid", **data}], {})


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate_and_render(kind, name, data):
    assert bool(validate_props("link_grid", data)) == (kind == "invalid"), name
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            _render(data)
        return
    html = _render(data)
    assert csp_problems(html) == []
    for item in data["items"]:
        assert f'href="{item["href"]}"' in html


def test_groups_status_and_filter_markup():
    data = next(d for _, n, d in FIXTURES if n == "valid-grouped-with-filter")
    html = _render(data)
    assert re.findall(r'class="link-grid-heading">([^<]+)<', html) == ["Daily", "Reference", "Admin"]
    assert 'data-rx-link-filter' in html and 'aria-keyshortcuts="/"' in html
    assert 'data-rx-search="mail inbox daily"' in html
    assert '<span class="link-card-status status-error"><span class="status-dot"></span><span class="sr-only">Down</span>' in html
    assert 'data-rx-link-none hidden' in html
    assert "target=" not in html


def test_groups_follow_first_appearance():
    data = next(d for _, n, d in FIXTURES if n == "edge-interleaved-groups")
    html = _render(data)
    assert re.findall(r'class="link-grid-heading">([^<]+)<', html) == ["A", "B"]
    assert re.findall(r'class="link-card-label">([^<]+)<', html) == ["A1", "A2", "B1"]


def test_no_filter_box_without_filter():
    data = next(d for _, n, d in FIXTURES if n == "valid-no-filter")
    assert "data-rx-link-filter" not in _render(data)


def test_hundred_links_render_under_50ms():
    items = [
        {"label": f"Link {i}", "href": f"/l/{i}", "group": f"G{i % 8}", "description": "d", "status": "ok"}
        for i in range(100)
    ]
    r = _renderer()
    node = [{"widget": "link_grid", "filter": True, "items": items}]
    r.render(node, {})  # warm template cache
    start = time.perf_counter()
    html = r.render(node, {})
    elapsed = time.perf_counter() - start
    assert html.count("data-rx-link-item") == 100
    assert elapsed < 0.05, f"{elapsed * 1000:.1f} ms"
