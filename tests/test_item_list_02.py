"""R-11: item_list source, time (age) and external links."""

from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_props
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("item_list"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _render(data: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=True).render([{"widget": "item_list", **data}], {})


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate_and_render(kind, name, data):
    assert bool(validate_props("item_list", data)) == (kind == "invalid"), name
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            _render(data)
        return
    html = _render(data)
    assert csp_problems(html) == []
    for item in data["items"]:
        assert item["title"] in html


def test_mixed_items():
    data = next(d for _, n, d in FIXTURES if n == "valid-mixed")
    html = _render(data)
    assert 'href="https://example.org/notes" target="_blank" rel="noopener noreferrer"' in html
    assert 'href="/panels">' in html
    assert '<span class="item-source">Feed A</span>' in html
    assert 'datetime="2026-12-08T17:30:00Z" data-rx-time="age"' in html
    assert html.count('class="item-provenance"') == 3
    assert '<span class="item-source">Feed B</span>' in html


def test_external_without_link_is_plain_text():
    data = next(d for _, n, d in FIXTURES if n == "edge-external-without-link")
    html = _render(data)
    assert "target=" not in html and '<span class="item-title">No link</span>' in html
