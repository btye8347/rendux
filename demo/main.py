from __future__ import annotations

import asyncio
import hashlib
import hmac
import itertools
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from rendux import __version__
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.integration import (
    chat_stream_response,
    sse_event,
    add_strict_csp,
    configure_app,
    create_templates,
    csrf,
    render_view,
)
from rendux.views.service import ViewConfigService

from demo.ops_context import build_ops_view_ctx

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent

templates = create_templates(PACKAGE_ROOT / "templates")

# Demo session + CSRF: a random session id cookie; the token is an HMAC of it.
# A real host keeps its own session store; RendUX only carries the token.
_SESSION_COOKIE = "rx_demo_sid"
_DEMO_SECRET = secrets.token_bytes(32)


def _session_id(request: Request) -> str:
    return getattr(request.state, "rx_sid", None) or request.cookies.get(_SESSION_COOKIE, "")


def demo_csrf_token(request: Request) -> str:
    sid = _session_id(request)
    if not sid:
        return ""
    return hmac.new(_DEMO_SECRET, sid.encode(), hashlib.sha256).hexdigest()


def create_app() -> FastAPI:
    app = FastAPI(title="RendUX Demo", version=__version__)

    configure_app(
        app,
        views_yaml=PROJECT_ROOT / "config" / "views.yaml",
        themes_yaml=PROJECT_ROOT / "config" / "themes.yaml",
        templates=templates,
        csrf_token=demo_csrf_token,
    )
    add_strict_csp(app)

    @app.middleware("http")
    async def _demo_session(request: Request, call_next):  # type: ignore[no-untyped-def]
        sid = request.cookies.get(_SESSION_COOKIE)
        new = not sid
        request.state.rx_sid = sid or secrets.token_urlsafe(16)
        response = await call_next(request)
        if new:
            response.set_cookie(_SESSION_COOKIE, request.state.rx_sid, httponly=True, samesite="strict")
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "rendux-demo", "version": __version__}

    @app.get("/api/themes", response_class=JSONResponse)
    def api_themes(request: Request) -> JSONResponse:
        svc = request.app.state.services.get("themes")
        return JSONResponse({"themes": svc.list_themes()})

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return render_view(request, "home", "Home", templates=templates)

    @app.get("/components", response_class=HTMLResponse)
    def components(request: Request) -> HTMLResponse:
        return render_view(request, "components", "Components", templates=templates)

    @app.get("/services", response_class=HTMLResponse)
    def services(request: Request) -> HTMLResponse:
        return render_view(request, "services", "Services", templates=templates)

    @app.get("/chat", response_class=HTMLResponse)
    def chat(request: Request) -> HTMLResponse:
        return render_view(request, "chat", "Chat", templates=templates)

    @app.get("/ops", response_class=HTMLResponse)
    def ops(request: Request) -> HTMLResponse:
        return render_view(
            request,
            "ops",
            "Operations",
            view_ctx=_ops_view_ctx(request),
            templates=templates,
        )

    @app.get("/assistant", response_class=HTMLResponse)
    def assistant(request: Request) -> HTMLResponse:
        return render_view(request, "assistant", "Assistant", templates=templates)

    @app.post("/demo/chat/stream", dependencies=[Depends(csrf.protect)])
    async def demo_chat_stream(request: Request):
        """Streams a canned answer slowly (R-8 demo host endpoint)."""
        body = await request.json()
        message = str(body.get("message") or "").strip()
        model = str(body.get("model") or "")
        turns = len(body.get("history") or [])
        if "offline" in message.lower():
            return JSONResponse({"detail": "unavailable"}, status_code=503)
        answer = demo_answer(message, model, turns)

        async def events():
            words = answer.split(" ")
            for i, word in enumerate(words):
                if "error" in message.lower() and i == 6:
                    yield sse_event("error", {"message": "The demo model gave up (error event)."})
                    return
                yield sse_event("delta", {"text": word + (" " if i < len(words) - 1 else "")})
                await asyncio.sleep(0.06)
            yield sse_event("done", {})

        return chat_stream_response(events())

    @app.get("/new", response_class=HTMLResponse)
    def new_widgets(request: Request) -> HTMLResponse:
        return render_view(request, "new", "New widgets", view_ctx=new_widgets_ctx(), templates=templates)

    @app.get("/tabs", response_class=HTMLResponse)
    def tabs(request: Request) -> HTMLResponse:
        return render_view(request, "tabs", "Tabs", templates=templates)

    _tab_counts: dict[str, int] = {"now": 0, "lab": 0}

    @app.get("/demo/tabs/{name}", response_class=HTMLResponse)
    def tab_panel(name: str) -> HTMLResponse:
        if name not in _tab_counts:
            return HTMLResponse("Not found", status_code=404)
        _tab_counts[name] += 1
        return HTMLResponse(
            f'<p class="rx-text-sm" data-count="{_tab_counts[name]}">'
            f"{name.title()} answer #{_tab_counts[name]}</p>"
        )

    @app.get("/sizes", response_class=HTMLResponse)
    def sizes(request: Request) -> HTMLResponse:
        return render_view(request, "sizes", "Grid sizes", templates=templates)

    @app.get("/panels", response_class=HTMLResponse)
    def panels(request: Request) -> HTMLResponse:
        return render_view(request, "panels", "Panels", templates=templates)

    _fast_count = itertools.count(1)

    @app.get("/demo/panels/fast", response_class=HTMLResponse)
    def panel_fast() -> HTMLResponse:
        # Plain HTML answer, as in 0.1.
        n = next(_fast_count)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return HTMLResponse(
            f'<p class="rx-text-sm">Answer #{n} at '
            f'<time datetime="{now}" data-rx-time="clock">{now}</time>.</p>'
        )

    @app.get("/demo/summary")
    def demo_summary() -> dict:
        # Any panel route can carry a summary; the header slot shows only that.
        return {
            "state": "ok",
            "widget": "status_grid",
            "props": {
                "items": [{"label": "Alpha", "status": "ok"}, {"label": "Beta", "status": "warn"}],
                "summary": {"headline": "1 of 2 checks slow", "status": "warn"},
            },
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    @app.get("/demo/panels/slow")
    async def panel_slow() -> dict:
        await asyncio.sleep(3)
        return {
            "state": "ok",
            "widget": "status_grid",
            "props": {
                "title": "Checks",
                "items": [
                    {"label": "Alpha", "status": "ok", "detail": "12 ms"},
                    {"label": "Beta", "status": "warn", "detail": "slow"},
                ],
            },
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    @app.get("/demo/panels/fail")
    def panel_fail() -> JSONResponse:
        return JSONResponse(
            {"state": "error", "source": "Demo feed", "message": "Timed out after 5 s."},
            status_code=502,
        )

    @app.get("/demo/panels/empty")
    def panel_empty() -> dict:
        return {"state": "empty", "message": "Nothing scheduled today."}

    @app.get("/demo/panels/stale")
    def panel_stale() -> dict:
        then = datetime.now(timezone.utc) - timedelta(minutes=42)
        return {
            "state": "stale",
            "widget": "item_list",
            "props": {"items": [{"title": "Last known entry", "meta": "cached"}]},
            "updated_at": then.isoformat(timespec="seconds"),
        }

    image_counter = itertools.count(1)

    @app.get("/demo/img/clock")
    def demo_image(fail_every: int = 0) -> Response:
        """A generated picture that changes on every load (demo for media_image).

        ``fail_every=n`` answers 503 on every n-th request so the stale mark shows.
        """
        n = next(image_counter)
        if fail_every and n % fail_every == 0:
            return Response(status_code=503)
        now = datetime.now().strftime("%H:%M:%S")
        hue = (n * 47) % 360
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300">'
            f'<rect width="400" height="300" fill="hsl({hue} 40% 30%)"/>'
            f'<text x="200" y="165" font-family="sans-serif" font-size="48" fill="#fff" text-anchor="middle">{now}</text>'
            f'<text x="200" y="215" font-family="sans-serif" font-size="18" fill="#fff" text-anchor="middle">frame {n}</text>'
            "</svg>"
        )
        return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.get("/demo/panels/once", response_class=HTMLResponse)
    def panel_once(request: Request) -> HTMLResponse:
        renderer: LayoutRenderer = request.app.state.services.get("layout_renderer")
        ctx = dict(templates.env.globals)
        return HTMLResponse(
            renderer.render_widget("stat_card", {"label": "Loaded once", "value": "1", "status": "ok"}, ctx)
            + renderer.render_widget("stat_card", {"label": "No polling", "value": "0"}, ctx)
        )

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request) -> HTMLResponse:
        return render_view(request, "about", "About", templates=templates)

    @app.get("/partials/ops/{fragment_id}", response_class=HTMLResponse)
    def ops_partial(request: Request, fragment_id: str) -> HTMLResponse:
        views: ViewConfigService = request.app.state.services.get("views")
        renderer: LayoutRenderer = request.app.state.services.get("layout_renderer")
        ws = views.resolve_workspace("ops")
        if ws["kind"] != "layout":
            return HTMLResponse("Not found", status_code=404)

        try:
            html = renderer.render_fragment(
                ws["value"],
                fragment_id,
                _ops_render_ctx(request),
            )
        except LayoutConfigError:
            return HTMLResponse("Not found", status_code=404)
        return HTMLResponse(html)

    @app.get("/partials/tab/{tab_id}", response_class=HTMLResponse)
    def tab_partial(request: Request, tab_id: str) -> HTMLResponse:
        template_map = {
            "overview": "partials/tab_overview.html",
            "config": "partials/tab_config.html",
            "code": "partials/tab_code.html",
        }
        tmpl = template_map.get(tab_id)
        if not tmpl:
            return HTMLResponse("<p>Tab not found.</p>", status_code=404)
        return templates.TemplateResponse(request, tmpl, {})

    @app.get("/partials/toast", response_class=HTMLResponse)
    def toast_partial(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "widgets/toast.html",
            {
                "message": request.query_params.get("message", "Action complete."),
                "variant": request.query_params.get("variant", "success"),
                "title": request.query_params.get("title", ""),
            },
        )

    @app.post(
        "/partials/chat/send",
        response_class=HTMLResponse,
        dependencies=[Depends(csrf.protect)],
    )
    async def chat_send(request: Request) -> HTMLResponse:
        """Demo host endpoint — append user + mock assistant bubbles."""
        form = await request.form()
        text = str(form.get("message") or "").strip()
        if not text:
            return HTMLResponse("", status_code=204)

        now = datetime.now().strftime("%H:%M")
        user_id = uuid.uuid4().hex[:8]
        asst_id = uuid.uuid4().hex[:8]
        user_html = templates.env.get_template("widgets/chat_message.html").render(
            id=user_id,
            role="user",
            content=text,
            time=now,
            status="complete",
        )
        asst_html = templates.env.get_template("widgets/chat_message.html").render(
            id=asst_id,
            role="assistant",
            content=f"Echo (demo): {text}",
            time=now,
            meta="assistant",
            status="complete",
        )
        return HTMLResponse(user_html + asst_html)

    return app


def _iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat(timespec="seconds")


def _local(day: int, hour: int, minute: int = 0) -> str:
    base = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return (base + timedelta(days=day, hours=hour, minutes=minute)).isoformat(timespec="seconds")


def _local_date(day: int) -> str:
    return (datetime.now().astimezone() + timedelta(days=day)).date().isoformat()


def demo_answer(message: str, model: str, turns: int) -> str:
    text = message.lower()
    if "list" in text:
        body = "Here is a list:\n\n- first item\n- second item with `code`\n- third item\n\nAnd a numbered one:\n\n1. one\n2. two"
    elif "code" in text:
        body = "Some code:\n\n```\ndef hello():\n    return \"<b>escaped</b>\"\n```\n\nInline `x = 1` too."
    else:
        body = (
            "This answer streams word by word from the demo endpoint. It is plain text rendered "
            "safely, with a [relative link](/panels) and an [outside link](https://example.org/). "
            "Press Stop to cut it short."
        )
    return f"Model `{model or 'default'}`, {turns} earlier messages.\n\n{body}"


def new_widgets_ctx() -> dict:
    """Data for the /new demo (generic sample values, relative to now)."""
    return {
        "checks": [
            {"label": "Alpha", "status": "ok", "group": "Core", "time": _iso(timedelta(minutes=-2))},
            {"label": "Beta", "status": "error", "group": "Core", "detail": "refused", "href": "/panels", "time": _iso(timedelta(minutes=-14))},
            {"label": "Gamma", "status": "warn", "group": "Edge", "detail": "slow", "time": _iso(timedelta(hours=-3))},
            {"label": "Delta", "status": "ok", "group": "Edge", "href": "https://example.org/", "time": _iso(timedelta(days=-2))},
            {"label": "Epsilon", "status": "unknown", "group": "Edge"},
        ],
        "checks_summary": {"headline": "1 down, 1 slow", "status": "error"},
        "links": [
            {"label": "Panels", "href": "/panels", "group": "Demos", "description": "Async panels", "status": "ok", "icon": "P"},
            {"label": "Sizes", "href": "/sizes", "group": "Demos", "description": "Grid sizes", "icon": "S"},
            {"label": "Tabs", "href": "/tabs", "group": "Demos", "description": "Page tabs", "status": "warn", "icon": "T"},
            {"label": "Components", "href": "/components", "group": "Reference", "description": "All widgets", "icon": "C"},
            {"label": "Example", "href": "https://example.org/", "group": "Outside", "description": "External site", "status": "unknown"},
        ],
        "image_time": _iso(timedelta(minutes=-3)),
        "events": [
            {"start": _local(0, 14), "end": _local(0, 15), "all_day": False, "title": "Review", "location": "Room 2", "label": "Work"},
            {"start": _local_date(0), "all_day": True, "title": "Day off", "label": "Home"},
            {"start": _local(0, 23), "end": _local(1, 1), "all_day": False, "title": "Night job"},
            {"start": _local_date(1), "end": _local_date(4), "all_day": True, "title": "Trip"},
            {"start": _local(1, 8, 30), "all_day": False, "title": "Call"},
            {"start": _local(2, 18), "end": _local(2, 19), "all_day": False, "title": "Dinner", "label": "Home"},
        ],
        "recent": [
            {"title": "Outside article", "source": "Feed A", "time": _iso(timedelta(hours=-3)), "link": "https://example.org/", "external": True},
            {"title": "Panels demo", "source": "This site", "time": _iso(timedelta(days=-2)), "link": "/panels"},
            {"title": "Note without a link", "description": "Plain text", "time": _iso(timedelta(minutes=-5))},
        ],
    }


def _ops_view_ctx(request: Request) -> dict:
    views: ViewConfigService = request.app.state.services.get("views")
    return build_ops_view_ctx(views.view_data("ops"))


def _ops_render_ctx(request: Request) -> dict:
    views: ViewConfigService = request.app.state.services.get("views")
    return {
        **dict(templates.env.globals),
        **views.view_data("ops"),
        **_ops_view_ctx(request),
    }


app = create_app()
