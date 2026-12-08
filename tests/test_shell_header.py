"""R-10: shell header slots (and the R-4 summary shown in the status slot)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import LayoutConfigError
from rendux.core.shell import build_header
from rendux.core.validate import iter_fixtures, validate_props, validate_shell_header, validate_summary
from rendux.integration import configure_app, render_view
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
HEADERS = list(iter_fixtures("shell-header"))
SUMMARIES = list(iter_fixtures("summary"))
BASE_VIEWS = yaml.safe_load((ROOT / "examples" / "consumer" / "config" / "views.yaml").read_text())


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _app(tmp_path: Path, header: dict | None, *, strict: bool = False) -> TestClient:
    cfg = copy.deepcopy(BASE_VIEWS)
    if header is not None:
        cfg["shell"]["header"] = header
    path = tmp_path / "views.yaml"
    path.write_text(yaml.safe_dump(cfg))
    for extra in (ROOT / "examples" / "consumer" / "config").glob("*.yaml"):
        if extra.name != "views.yaml":
            (tmp_path / extra.name).write_text(extra.read_text())
    app = FastAPI()
    configure_app(app, views_yaml=path, strict=strict)
    view_id = next(iter(cfg["views"]))

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return render_view(request, view_id, "Home")

    @app.get("/s")
    def status() -> dict:
        return {
            "state": "ok",
            "widget": "stat_card",
            "props": {"label": "A", "value": "1", "summary": {"headline": "All good", "status": "ok"}},
        }

    return TestClient(app, raise_server_exceptions=True)


def test_fixture_kinds():
    for f in (HEADERS, SUMMARIES):
        assert {k for k, _, _ in f} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", HEADERS, ids=_ids)
def test_header_fixtures_validate(kind, name, data):
    assert bool(validate_shell_header(data)) == (kind == "invalid"), name


@pytest.mark.parametrize("kind,name,data", SUMMARIES, ids=_ids)
def test_summary_fixtures_validate(kind, name, data):
    assert bool(validate_summary(data)) == (kind == "invalid"), name


@pytest.mark.parametrize("kind,name,data", SUMMARIES, ids=_ids)
def test_summary_is_a_prop_of_every_widget(kind, name, data):
    errors = validate_props("stat_card", {"label": "A", "value": "1", "summary": data})
    assert bool(errors) == (kind == "invalid"), name


@pytest.mark.parametrize("kind,name,data", HEADERS, ids=_ids)
def test_header_fixtures_strict(kind, name, data):
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            build_header(data, strict=True)
    else:
        build_header(data, strict=True)


@pytest.mark.parametrize("kind,name,data", [h for h in HEADERS if h[0] != "invalid"], ids=_ids)
def test_header_renders_each_slot_on_and_off(tmp_path, kind, name, data):
    html = _app(tmp_path, data, strict=True).get("/").text
    assert csp_problems(html) == []
    if data == {}:
        assert "shell-header" not in html
        return
    assert ('class="shell-header-title"' in html) == bool(data.get("title"))
    assert ('class="shell-header-greeting"' in html) == bool(data.get("greeting"))
    assert ('data-rx-live="clock"' in html) == bool(data.get("clock"))
    assert ('data-rx-live="date"' in html) == bool(data.get("date"))
    assert ('data-rx-slot="summary"' in html) == bool(data.get("status"))
    if data.get("clock"):
        assert f'data-rx-clock="{data["clock"]}"' in html
    if data.get("tz"):
        assert f'data-rx-tz="{data["tz"]}"' in html


def test_no_header_block_renders_no_header(tmp_path):
    html = _app(tmp_path, None).get("/").text
    assert "shell-header" not in html and "data-has-header" not in html


def test_status_slot_renders_summary_only(tmp_path):
    client = _app(tmp_path, {"status": {"load": "/s"}})
    r = client.get("/s", headers={"X-RendUX-Panel": "rx-shell-status", "X-RendUX-Slot": "summary"})
    assert "rx-summary-ok" in r.text and "All good" in r.text
    assert "widget-stat-card" not in r.text
    # The same route still renders the full widget for a normal panel.
    full = client.get("/s", headers={"X-RendUX-Panel": "p"})
    assert "rx-summary" not in full.text


@pytest.mark.parametrize(
    "envelope,cls,text",
    [
        ({"state": "error", "source": "Feed"}, "rx-summary-error", "reach Feed"),
        ({"state": "empty", "message": "Quiet"}, "rx-summary-info", "Quiet"),
        ({"state": "ok", "widget": "alert", "props": {"message": "x"}}, "rx-summary-info", "No summary"),
        ({"state": "stale", "widget": "alert", "props": {"message": "x", "summary": {"headline": "Old", "status": "warn"}}}, "rx-summary-warn", "Old"),
    ],
)
def test_slot_states(envelope, cls, text):
    from jinja2 import Environment, FileSystemLoader

    from rendux.core.layout import LayoutRenderer
    from rendux.core.panels import render_envelope

    r = LayoutRenderer(Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True))
    out = render_envelope(r, envelope, slot="summary")
    assert cls in out.html and text in out.html


def test_lint_reports_invalid_header():
    from rendux.core.lint_rdl import RdlLinter

    issues = RdlLinter().lint_views_config({"shell": {"header": {"clock": "noon"}}, "views": {}})
    assert any(i.level == "error" and i.path == "shell.header" for i in issues)


def test_demo_header_and_summary_route():
    client = TestClient(create_app())
    html = client.get("/").text
    assert "data-has-header" in html and 'data-rx-load="/demo/summary"' in html
    r = client.get("/demo/summary", headers={"X-RendUX-Panel": "rx-shell-status", "X-RendUX-Slot": "summary"})
    assert "1 of 2 checks slow" in r.text
