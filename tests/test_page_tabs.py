"""R-7: tabs as page sections."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_workspace
from rendux.views.service import ViewConfigError, ViewConfigService
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("page-tabs"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _renderer(strict: bool = True) -> LayoutRenderer:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=strict)


def _node(ws: dict) -> dict:
    return {"page_tabs": ws.get("tabs") or {}, "sections": ws.get("sections") or []}


def _active(html: str) -> list[str]:
    return re.findall(r'data-rx-tabpanel="([^"]+)"[^>]*tabindex="-1">', html)


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate(kind, name, data):
    assert bool(validate_workspace(data)) == (kind == "invalid"), name


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_strict_render(kind, name, data):
    if "layout" in data:
        svc = ViewConfigService({"version": "0.2.0", "shell": {}, "views": {"v": {"workspace": data}}})
        with pytest.raises(ViewConfigError):
            svc.resolve_workspace("v")
        return
    r = _renderer()
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            r.render([_node(data)], {})
        return
    html = r.render([_node(data)], {})
    assert csp_problems(html) == []
    sections = data["sections"]
    assert html.count('role="tabpanel"') == len(sections)
    assert html.count(" hidden>") == len(sections) - 1
    default = next((s["id"] for s in sections if s.get("overview")), sections[0]["id"])
    assert f'data-rx-default="{default}"' in html
    assert f'id="rx-tab-{default}" href' in html
    assert re.search(rf'id="rx-tab-{default}"[^>]*aria-selected="true"', html)


def test_deep_link_selects_tab():
    data = next(d for _, n, d in FIXTURES if n == "valid-two-tabs")
    html = _renderer().render([_node(data)], {"rx_query": {"tab": "lab"}})
    assert re.search(r'data-rx-tabpanel="now"[^>]*hidden', html)
    assert not re.search(r'data-rx-tabpanel="lab"[^>]*hidden', html)
    # Unknown id falls back to the overview.
    html = _renderer().render([_node(data)], {"rx_query": {"tab": "nope"}})
    assert re.search(r'data-rx-tabpanel="lab"[^>]*hidden', html)


def test_custom_param_and_links():
    data = next(d for _, n, d in FIXTURES if n == "edge-single-section")
    html = _renderer().render([_node(data)], {"rx_query": {"view": "only"}})
    assert 'href="?view=only"' in html and 'data-rx-param="view"' in html


def test_panels_inside_tabs_are_found_for_fragments():
    data = next(d for _, n, d in FIXTURES if n == "valid-two-tabs")
    from rendux.core.layout import find_layout_node

    assert find_layout_node([_node(data)], "lab-panel")["load"] == "/partials/lab"


def test_collect_invocations_cover_all_sections():
    data = next(d for _, n, d in FIXTURES if n == "valid-defaults")
    inv = _renderer().collect_invocations([_node(data)], {})
    assert [i.widget for i in inv] == ["stat_card"]


def test_lint_checks_sections_and_children():
    from rendux.core.lint_rdl import RdlLinter

    cfg = {"views": {"v": {"workspace": {"sections": [
        {"id": "a", "label": "A", "children": [{"widget": "stat_card", "label": "x"}]},
        {"id": "a", "label": "B"},
    ]}}}}
    errors = [i.message for i in RdlLinter().lint_views_config(cfg) if i.level == "error"]
    assert any("missing required prop 'value'" in e for e in errors)
    assert any("duplicate section id" in e for e in errors)


def test_demo_tabs_page_deep_link():
    client = TestClient(create_app())
    plain = client.get("/tabs").text
    assert re.search(r'data-rx-tabpanel="lab"[^>]*hidden', plain)
    linked = client.get("/tabs?tab=lab").text
    assert not re.search(r'data-rx-tabpanel="lab"[^>]*hidden', linked)
    assert re.search(r'data-rx-tabpanel="now"[^>]*hidden', linked)
    assert csp_problems(linked) == []
