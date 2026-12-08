"""R-1: async panels with states."""

from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import LayoutConfigError, LayoutRenderer, parse_duration_ms
from rendux.core.panels import EnvelopeError, render_envelope
from rendux.core.validate import iter_fixtures, validate_envelope, validate_layout
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
ENVELOPES = list(iter_fixtures("panel-envelope"))
NODES = list(iter_fixtures("async-panel"))


def _renderer(strict: bool = True) -> LayoutRenderer:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=strict)


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def test_fixture_sets_cover_all_kinds():
    for fixtures in (ENVELOPES, NODES):
        assert {k for k, _, _ in fixtures} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", ENVELOPES, ids=_ids)
def test_envelope_fixtures_validate(kind, name, data):
    errors = validate_envelope(data)
    assert bool(errors) == (kind == "invalid"), (name, errors)


@pytest.mark.parametrize("kind,name,data", ENVELOPES, ids=_ids)
def test_envelope_fixtures_render_strictly(kind, name, data):
    renderer = _renderer(strict=True)
    if kind == "invalid":
        with pytest.raises(EnvelopeError):
            render_envelope(renderer, data)
        return
    out = render_envelope(renderer, data)
    assert out.state == data["state"]
    assert out.headers["X-RendUX-State"] == data["state"]
    if data.get("updated_at"):
        assert out.headers["X-RendUX-Updated-At"] == data["updated_at"]
    assert csp_problems(out.html) == []
    if data["state"] == "error":
        assert "Can&#39;t" in out.html
        if data.get("source"):
            assert f"Can&#39;t reach {data['source']}" in out.html
        else:
            assert "data-rx-source-fallback" in out.html
    if data["state"] == "empty":
        assert "empty-state-block" in out.html
    if data["state"] == "stale" and not data.get("widget"):
        assert out.html == ""


@pytest.mark.parametrize("kind,name,data", NODES, ids=_ids)
def test_async_node_fixtures_lint(kind, name, data):
    errors = validate_layout([data])
    assert bool(errors) == (kind == "invalid"), (name, errors)


@pytest.mark.parametrize("kind,name,data", NODES, ids=_ids)
def test_async_node_fixtures_strict_render(kind, name, data):
    renderer = _renderer(strict=True)
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            renderer.render([data], {})
        return
    html = renderer.render([data], {})
    load = data.get("load", data.get("poll_url"))
    assert f'data-rx-load="{load.replace("&", "&amp;")}"' in html
    assert f'id="{data["id"]}"' in html
    assert "data-rx-panel-body" in html and "data-rx-panel-status" in html
    if not data.get("children"):
        assert 'aria-busy="true"' in html and "rx-panel-skeleton" in html
    assert csp_problems(html) == []


def test_legacy_poll_warns_and_no_default_path():
    node = {"type": "grid", "id": "x", "poll": "15s", "poll_url": "/p/x", "children": []}
    from rendux.core.lint_rdl import RdlLinter

    issues = RdlLinter().lint_views_config({"views": {"v": {"workspace": {"layout": [node]}}}})
    warnings = [i.message for i in issues if i.level == "warning"]
    assert any("'poll' is deprecated" in w for w in warnings)
    assert any("'poll_url' is deprecated" in w for w in warnings)
    # Permissive render of poll without a route: no request path is invented.
    html = _renderer(strict=False).render([{"type": "grid", "id": "y", "poll": "15s", "children": []}], {})
    assert "data-rx-load" not in html and "/partials/ops" not in html


def test_duplicate_container_ids_are_errors():
    nodes = [
        {"type": "section", "id": "a", "load": "/a", "children": []},
        {"type": "stack", "children": [{"type": "grid", "id": "a", "load": "/b"}]},
    ]
    assert any("duplicate container id" in e for e in validate_layout(nodes))


@pytest.mark.parametrize(
    "value,ms",
    [("30s", 30000), ("500ms", 500), ("2m", 120000), ("1h", 3600000), (15, 15000), ("0s", None), ("soon", None), (True, None)],
)
def test_parse_duration(value, ms):
    assert parse_duration_ms(value) == ms


def test_middleware_renders_envelope_only_for_panel_requests():
    client = TestClient(create_app())
    plain = client.get("/demo/panels/empty")
    assert plain.headers["content-type"].startswith("application/json")
    panel = client.get("/demo/panels/empty", headers={"X-RendUX-Panel": "panel-empty"})
    assert panel.headers["content-type"].startswith("text/html")
    assert panel.headers["X-RendUX-State"] == "empty"
    assert "Nothing scheduled today." in panel.text


def test_failing_route_renders_error_alert():
    client = TestClient(create_app())
    r = client.get("/demo/panels/fail", headers={"X-RendUX-Panel": "panel-fail"})
    assert r.headers["X-RendUX-State"] == "error"
    assert "reach Demo feed" in r.text
    assert "Timed out after 5 s." in r.text


def test_stale_route_carries_updated_at():
    client = TestClient(create_app())
    r = client.get("/demo/panels/stale", headers={"X-RendUX-Panel": "panel-stale"})
    assert r.headers["X-RendUX-State"] == "stale"
    assert r.headers["X-RendUX-Updated-At"].endswith("+00:00")
    assert "Last known entry" in r.text


def test_html_answer_passes_through_untouched():
    client = TestClient(create_app())
    r = client.get("/demo/panels/fast", headers={"X-RendUX-Panel": "panel-fast"})
    assert r.status_code == 200
    assert "X-RendUX-State" not in r.headers
    assert "Answer #" in r.text


def test_invalid_envelope_from_host_becomes_error_state():
    from fastapi import FastAPI

    from rendux.integration import configure_app

    app = FastAPI()
    configure_app(app, views_yaml=ROOT / "examples" / "consumer" / "config" / "views.yaml")

    @app.get("/bad")
    def bad() -> dict:
        return {"state": "ok"}  # ok without widget

    r = TestClient(app).get("/bad", headers={"X-RendUX-Panel": "p"})
    assert r.headers["X-RendUX-State"] == "error"
    assert "not valid" in r.text


def test_non_envelope_json_passes_through():
    from fastapi import FastAPI

    from rendux.integration import configure_app

    app = FastAPI()
    configure_app(app, views_yaml=ROOT / "examples" / "consumer" / "config" / "views.yaml")

    @app.get("/data")
    def data() -> dict:
        return {"rows": [1, 2]}

    r = TestClient(app).get("/data", headers={"X-RendUX-Panel": "p"})
    assert r.json() == {"rows": [1, 2]}


def test_demo_panels_page_renders_six_panels():
    client = TestClient(create_app())
    r = client.get("/panels")
    assert r.status_code == 200
    assert r.text.count("data-rx-panel ") + r.text.count("data-rx-panel>") >= 6
    assert csp_problems(r.text) == []
