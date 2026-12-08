"""R-13: strict CSP and CSRF."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI, Request
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.integration import STRICT_CSP, configure_app, csrf
from rendux.core.validate import iter_fixtures
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIRS = [ROOT / "rendux" / "templates", ROOT / "demo" / "templates"]
_INLINE = re.compile(r"<script(?![^>]*\bsrc=)|<style|\son[a-z]+=|hx-on|(?<!data-rx-)\bstyle=")


def test_strict_csp_constant_matches_roadmap():
    assert STRICT_CSP == (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; "
        "script-src 'self'; frame-ancestors 'none'"
    )


@pytest.mark.parametrize(
    "path",
    [p for d in TEMPLATE_DIRS for p in sorted(d.rglob("*.html"))],
    ids=lambda p: str(p.relative_to(ROOT)),
)
def test_templates_have_no_inline_script_handlers_or_styles(path: Path):
    hits = _INLINE.findall(path.read_text(encoding="utf-8"))
    assert hits == [], f"{path}: {hits}"


def _demo_pages(app) -> list[str]:  # type: ignore[no-untyped-def]
    svc = app.state.services.get("views")
    return sorted({v["route"] for v in svc.list_views()} | {"/"})


def test_every_demo_page_has_csp_header_and_no_violations():
    app = create_app()
    client = TestClient(app)
    pages = _demo_pages(app)
    assert len(pages) >= 5
    for route in pages:
        r = client.get(route)
        assert r.status_code == 200, route
        assert r.headers["content-security-policy"] == STRICT_CSP
        assert csp_problems(r.text) == [], (route, csp_problems(r.text))


def test_partials_have_no_violations():
    client = TestClient(create_app())
    for route in ("/partials/tab/overview", "/partials/toast?message=hi", "/partials/ops/ops-kpis"):
        r = client.get(route)
        assert r.status_code == 200, route
        assert csp_problems(r.text) == [], (route, csp_problems(r.text))


def test_theme_css_served_as_stylesheet():
    client = TestClient(create_app())
    page = client.get("/components")
    assert 'href="/_rendux/themes.css"' in page.text
    css = client.get("/_rendux/themes.css")
    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")


def test_page_carries_csrf_meta_and_behaviour_scripts():
    client = TestClient(create_app())
    page = client.get("/chat").text
    assert re.search(r'<meta name="rx-csrf-token" content="[0-9a-f]{64}">', page)
    assert '<script src="/static/js/rendux.js"></script>' in page
    assert '<script src="/static/js/theme-init.js"></script>' in page


def test_demo_refuses_post_without_header():
    client = TestClient(create_app())
    client.get("/chat")
    r = client.post("/partials/chat/send", data={"message": "hi"})
    assert r.status_code == 403
    r = client.post("/partials/chat/send", data={"message": "hi"}, headers={"X-CSRF-Token": "nope"})
    assert r.status_code == 403


def test_demo_accepts_post_with_session_token():
    client = TestClient(create_app())
    page = client.get("/chat").text
    token = re.search(r'name="rx-csrf-token" content="([^"]+)"', page).group(1)
    r = client.post("/partials/chat/send", data={"message": "hi"}, headers={"X-CSRF-Token": token})
    assert r.status_code == 200


def _fixture_app(session_token: str) -> TestClient:
    app = FastAPI()
    configure_app(
        app,
        views_yaml=ROOT / "examples" / "consumer" / "config" / "views.yaml",
        csrf_token=lambda request: session_token,
        include_views_api=False,
    )

    @app.api_route("/act", methods=["GET", "POST", "DELETE"], dependencies=[Depends(csrf.protect)])
    def act(request: Request) -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


@pytest.mark.parametrize("kind,name,case", list(iter_fixtures("csrf")), ids=lambda v: v if isinstance(v, str) else "")
def test_csrf_fixtures(kind: str, name: str, case: dict):
    client = _fixture_app(case["session_token"])
    headers = {} if case["header"] is None else {"X-CSRF-Token": case["header"]}
    r = client.request(case["method"], "/act", headers=headers)
    if kind == "invalid":
        assert r.status_code == 403, name
    else:
        assert r.status_code == 200, name


def test_csrf_fixture_set_is_complete():
    kinds = {k for k, _, _ in iter_fixtures("csrf")}
    assert kinds == {"valid", "edge", "invalid"}


def test_static_js_has_no_eval():
    js = (ROOT / "rendux" / "static" / "js").glob("*.js")
    for path in js:
        text = path.read_text(encoding="utf-8")
        assert "eval(" not in text and "new Function" not in text, path


def test_lint_warns_on_csp_unsafe_literal_html():
    from rendux.core.lint_rdl import RdlLinter

    config = {
        "views": {
            "v": {
                "workspace": {
                    "layout": [
                        {"widget": "alert", "message": "<b onclick=\"x()\">hi</b>"},
                        {"widget": "alert", "message": "<p class='rx-text-sm'>fine</p>"},
                    ]
                }
            }
        }
    }
    issues = RdlLinter(strict=True).lint_views_config(config)
    csp = [i for i in issues if "strict CSP" in i.message]
    assert len(csp) == 1 and csp[0].level == "warning"
    assert csp[0].path.endswith("[0].message")
