"""R-6: named sizes on the grid."""

from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import GRID_SIZES, LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_layout
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("grid-sizes"))


def _renderer(strict: bool = True) -> LayoutRenderer:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=strict)


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_lint(kind, name, data):
    assert bool(validate_layout([data])) == (kind == "invalid"), name


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_strict_render(kind, name, data):
    r = _renderer()
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            r.render([data], {})
        return
    html = r.render([data], {})
    assert csp_problems(html) == []
    for child in data["children"]:
        size = child.get("size")
        if size in GRID_SIZES:
            assert f'class="rx-cell rx-size-{size}"' in html


def test_all_sizes_render_in_order():
    data = next(d for _, n, d in FIXTURES if n == "valid-all-sizes")
    html = _renderer().render([data], {})
    positions = [html.index(f"rx-size-{s}") for s in GRID_SIZES]
    assert positions == sorted(positions)


def test_each_with_size_wraps_every_item():
    data = next(d for _, n, d in FIXTURES if n == "edge-sized-each")
    html = _renderer().render([data], {})
    assert html.count('class="rx-cell rx-size-wide"') == 2


def test_button_keeps_its_own_size_prop():
    data = next(d for _, n, d in FIXTURES if n == "edge-button-own-size")
    html = _renderer().render([data], {})
    assert "btn-lg" in html
    assert html.count("rx-cell") == 1


def test_collect_invocations_strip_layout_size():
    data = next(d for _, n, d in FIXTURES if n == "valid-all-sizes")
    inv = _renderer().collect_invocations([data], {})
    assert all("size" not in i.params for i in inv)


def test_size_outside_grid_warns():
    from rendux.core.lint_rdl import RdlLinter

    nodes = [{"type": "stack", "children": [{"type": "section", "size": "wide", "children": []}]}]
    issues = RdlLinter().lint_views_config({"views": {"v": {"workspace": {"layout": nodes}}}})
    assert any(i.level == "warning" and "only applies" in i.message for i in issues)


def test_async_grid_fragment_keeps_cells():
    node = {
        "type": "grid", "id": "g", "load": "/g",
        "children": [{"widget": "stat_card", "size": "wide", "label": "A", "value": "1"}],
    }
    html = _renderer().render_fragment([node], "g", {})
    assert 'rx-size-wide' in html


def test_css_defines_tokens_and_breakpoint():
    css = (ROOT / "rendux" / "static" / "css" / "app.css").read_text()
    for token in ("--rx-size-wide-cols", "--rx-size-tall-rows", "--rx-size-large-cols", "--rx-size-large-rows"):
        assert token in css
    assert "@media (max-width: 699.98px)" in css


def test_demo_sizes_page():
    r = TestClient(create_app()).get("/sizes")
    assert r.status_code == 200
    for size in GRID_SIZES:
        assert f"rx-size-{size}" in r.text
    assert csp_problems(r.text) == []


def test_shell_never_wider_than_viewport():
    css = (ROOT / "rendux" / "static" / "css" / "app.css").read_text()
    shell = css[css.index(".app-shell {"): css.index("}", css.index(".app-shell {"))]
    assert "grid-template-columns: minmax(0, 1fr)" in shell
