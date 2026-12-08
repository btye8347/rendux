"""R-2: media_image."""

from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_props
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = list(iter_fixtures("media_image"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _render(data: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=True).render([{"widget": "media_image", **data}], {})


def _fx(name: str) -> dict:
    return next(d for _, n, d in FIXTURES if n == name)


def test_fixture_kinds():
    assert {k for k, _, _ in FIXTURES} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", FIXTURES, ids=_ids)
def test_fixture_validate_and_render(kind, name, data):
    assert bool(validate_props("media_image", data)) == (kind == "invalid"), name
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            _render(data)
        return
    html = _render(data)
    assert csp_problems(html) == []
    assert f'alt="{data["alt"]}"' in html


def test_full():
    html = _render(_fx("valid-full"))
    assert 'data-rx-src="/img/front" data-rx-every="10000"' in html
    assert 'width="400" height="300"' in html
    assert 'href="https://example.org/" target="_blank" rel="noopener noreferrer"' in html
    assert 'datetime="2026-12-08T14:32:00-06:00" data-rx-time="ago"' in html
    assert "data-rx-media-stale hidden" in html
    assert '<span class="media-caption-main">person</span>' in html


def test_minimal_has_no_refresh_or_box():
    html = _render(_fx("valid-minimal"))
    assert "data-rx-every" not in html and "width=" not in html and "<figcaption" not in html


def test_plain_subcaption_and_wide_aspect():
    html = _render(_fx("edge-plain-subcaption"))
    assert '<span class="media-caption-sub">Camera 1</span>' in html
    assert 'width="1600" height="900"' in html


def test_every_as_bare_seconds():
    assert 'data-rx-every="30000"' in _render(_fx("edge-every-seconds-number"))


def test_demo_image_route_and_page():
    client = TestClient(create_app())
    r = client.get("/demo/img/clock")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    codes = [client.get("/demo/img/clock?fail_every=2").status_code for _ in range(4)]
    assert 503 in codes and 200 in codes
    page = client.get("/new")
    assert "data-rx-media" in page.text and csp_problems(page.text) == []
