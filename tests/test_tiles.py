"""R-5: display: tiles on a section."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_layout
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("tiles"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _fx(name: str) -> dict:
    return next(d for _, n, d in FIXTURES if n == name)


def _render(node: dict, ctx: dict | None = None) -> str:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=True).render([node], ctx or {})


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate_and_render(kind, name, data):
    assert bool(validate_layout([data])) == (kind == "invalid"), name
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            _render(data)
        return
    assert csp_problems(_render(data)) == []


def test_mixed_tiles_and_plain_child():
    html = _render(_fx("valid-mixed"))
    assert re.findall(r'class="rx-tile-label">([^<]+)<', html) == ["Checks", "Recent"]
    assert 'data-rx-target="overview-tile-0"' in html and '<dialog id="overview-tile-0"' in html
    assert "rx-tile-error" in html and "1 down" in html
    # the full widget sits inside the drawer
    drawer = html.split('<dialog id="overview-tile-0"', 1)[1].split("</dialog>", 1)[0]
    assert "widget-status-grid" in drawer or "status-grid" in drawer
    # the child without a summary renders after the tiles, not as a tile
    assert html.index("No summary, renders normally") > html.index("</ul>")
    assert html.count("rx-tile-btn") == 2


def test_label_fallback_and_no_summaries():
    assert '<span class="rx-tile-label">Uptime</span>' in _render(_fx("edge-label-fallback"))
    html = _render(_fx("edge-no-summaries"))
    assert "rx-tiles" not in html and "Plain" in html


def test_when_false_makes_no_tile_and_ctx_summary_resolves():
    node = {"type": "section", "display": "tiles", "children": [
        {"widget": "alert", "message": "Gone child", "when": "$ctx.off", "summary": {"headline": "x", "status": "ok"}},
        {"widget": "alert", "title": "Live", "message": "m", "summary": "$ctx.s"},
    ]}
    html = _render(node, {"off": False, "s": {"headline": "All good", "status": "ok"}})
    assert "Gone child" not in html and "All good" in html and html.count("rx-tile-btn") == 1


def test_demo_new_page_has_tiles():
    r = TestClient(create_app()).get("/new")
    assert "rx-tile-btn" in r.text and csp_problems(r.text) == []
