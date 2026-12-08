"""Helpers for embedding RendUX in a host FastAPI application."""

from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import json
import logging

from rendux.core.layout import LayoutRenderer
from rendux.core.panels import (
    PANEL_HEADER,
    SLOT_HEADER,
    SLOTS,
    EnvelopeError,
    error_fragment,
    render_envelope,
)
from rendux.core.registries import register_core_services
from rendux.core.filters import install_filters
from rendux.core.shell import build_header
from rendux.core.themes import ThemeService
from rendux.paths import static_dir, templates_dir
from rendux.views.routes import router as views_router
from rendux.views.service import ViewConfigService


# ── strict CSP (R-13) ────────────────────────────────────────────────────────

#: The Content-Security-Policy RendUX pages run under: no inline script or
#: style, no third-party origin. Hosts may add their own sources.
STRICT_CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; "
    "script-src 'self'; frame-ancestors 'none'"
)

THEME_CSS_PATH = "/_rendux/themes.css"


def add_strict_csp(app: FastAPI, policy: str = STRICT_CSP) -> None:
    """Send ``Content-Security-Policy: <policy>`` on every response of ``app``."""

    @app.middleware("http")
    async def _rendux_csp(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", policy)
        return response


# ── CSRF (R-13) ──────────────────────────────────────────────────────────────

TokenProvider = Callable[[Request], "str | None"]


class Csrf:
    """CSRF helper: the host owns the token, RendUX carries it.

    The host passes ``csrf_token=<callable(request) -> str | None>`` to
    :func:`configure_app` (one token per session). RendUX renders it in
    ``<meta name="rx-csrf-token">``; ``rendux.js`` sends it in the
    ``X-CSRF-Token`` header on every non-GET HTMX request and on chat POSTs.
    The host checks it with :meth:`check` or the :meth:`protect` dependency.
    """

    header = "X-CSRF-Token"
    meta_name = "rx-csrf-token"
    safe_methods = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

    @staticmethod
    def new_token() -> str:
        """A fresh random token (URL-safe, 256 bits)."""
        return secrets.token_urlsafe(32)

    @staticmethod
    def token_for(request: Request) -> str:
        """The token for this request from the host's provider, or ``""``."""
        provider: TokenProvider | None = getattr(request.app.state, "rendux_csrf_provider", None)
        if provider is None:
            return ""
        return provider(request) or ""

    def matches(self, sent: str | None, expected: str | None) -> bool:
        """Constant-time comparison; empty values never match."""
        if not sent or not expected:
            return False
        return hmac.compare_digest(str(sent), str(expected))

    def check(self, request: Request) -> bool:
        """True when the request is safe (GET…) or carries the right header."""
        if request.method.upper() in self.safe_methods:
            return True
        return self.matches(request.headers.get(self.header), self.token_for(request))

    def protect(self, request: Request) -> None:
        """FastAPI dependency: ``Depends(csrf.protect)`` refuses with 403."""
        if not self.check(request):
            raise HTTPException(status_code=403, detail="CSRF token missing or invalid")


csrf = Csrf()


# ── async panels (R-1) ───────────────────────────────────────────────────────

_log = logging.getLogger("rendux.panels")


def panel_response(
    request: Request,
    envelope: dict[str, Any],
    *,
    ctx: dict[str, Any] | None = None,
) -> HTMLResponse:
    """Render a panel envelope (``contracts/envelope.json``) as the panel's HTML.

    When the request carries ``X-RendUX-Slot: summary`` (the shell header status
    slot, R-10) only ``props.summary`` is rendered.
    """
    renderer: LayoutRenderer = request.app.state.services.get("layout_renderer")
    base = dict(request.app.state.templates.env.globals)
    slot = request.headers.get(SLOT_HEADER)
    slot = slot if slot in SLOTS else None
    try:
        rendered = render_envelope(renderer, envelope, {**base, **(ctx or {})}, slot=slot)
    except EnvelopeError as exc:
        _log.warning("invalid panel envelope from %s: %s", request.url.path, exc)
        bad = {"state": "error", "message": "The panel answer was not valid."}
        rendered = (
            render_envelope(renderer, bad, slot=slot, validate=False)
            if slot
            else error_fragment(renderer, "", "The panel answer was not valid.")
        )
    return HTMLResponse(rendered.html, headers=rendered.headers)


class PanelEnvelopeMiddleware:
    """Turn JSON envelopes into rendered HTML for async panel requests.

    Only requests that carry ``X-RendUX-Panel`` (sent by ``rendux.js``) and
    get an ``application/json`` answer are touched; everything else streams
    through unchanged, so a host route can simply return the envelope dict.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not any(
            k.lower() == PANEL_HEADER.lower().encode() for k, _ in scope.get("headers", [])
        ):
            await self.app(scope, receive, send)
            return

        start: dict[str, Any] = {}
        chunks: list[bytes] = []
        passthrough = False

        async def capture(message: dict[str, Any]) -> None:
            nonlocal passthrough
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                ctype = headers.get(b"content-type", b"").decode("latin-1")
                if not ctype.startswith("application/json"):
                    passthrough = True
                    await send(message)
                    return
                start.update(message)
                return
            if passthrough:
                await send(message)
                return
            chunks.append(message.get("body", b""))
            if message.get("more_body"):
                return
            await send_rendered(b"".join(chunks))

        async def send_rendered(body: bytes) -> None:
            from starlette.requests import Request as _Request

            request = _Request(scope)
            try:
                envelope = json.loads(body or b"null")
            except ValueError:
                envelope = None
            if not isinstance(envelope, dict) or "state" not in envelope:
                # Not an envelope: pass the JSON through untouched.
                await send(start)
                await send({"type": "http.response.body", "body": body})
                return
            response = panel_response(request, envelope)
            await response(scope, receive, send)

        await self.app(scope, receive, capture)


def create_templates(
    *extra_dirs: Path | str,
) -> Jinja2Templates:
    """Jinja environment with RendUX templates first, then host overrides."""
    directories = [str(templates_dir()), *[str(p) for p in extra_dirs]]
    templates = Jinja2Templates(directory=directories)
    install_filters(templates.env)
    return templates


# ── chat streaming (R-8) ────────────────────────────────────────────────────


def sse_event(event: str, data: dict[str, Any] | None = None) -> str:
    """One server-sent event in wire form: ``event: <name>\ndata: <json>\n\n``."""
    payload = json.dumps(data or {}, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def chat_stream_response(events: Any, status_code: int = 200) -> Response:
    """Stream an (async) iterable of ``sse_event`` strings to a ``chat`` widget.

    Adds the headers that keep proxies from buffering the stream.
    """
    from fastapi.responses import StreamingResponse

    return StreamingResponse(
        events,
        status_code=status_code,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def configure_app(
    app: FastAPI,
    *,
    views_yaml: Path | str,
    themes_yaml: Path | str | None = None,
    templates: Jinja2Templates | None = None,
    extra_template_dirs: list[Path | str] | None = None,
    strict: bool | None = None,
    mount_static_at: str | None = "/static",
    include_views_api: bool = True,
    csrf_token: TokenProvider | None = None,
    panel_envelopes: bool = True,
) -> Jinja2Templates:
    """Wire RendUX services onto a FastAPI app.

    Parameters
    ----------
    views_yaml:
        Host app path to ``views.yaml`` (and its ``include:`` fragments).
    themes_yaml:
        Optional themes config. If omitted, theme list/CSS stay empty.
    templates:
        Existing Jinja2Templates; created if omitted.
    strict:
        LayoutRenderer strict mode. Defaults to ``RENDUX_STRICT`` env.
    mount_static_at:
        Mount point for RendUX static assets, or ``None`` to skip.
    include_views_api:
        Include the built-in ``/api/views…`` router.
    csrf_token:
        Optional ``callable(request) -> str`` returning the session's CSRF
        token. RendUX renders it in a meta tag and sends it on POSTs (R-13).
    panel_envelopes:
        Render JSON envelopes answered to async panel requests (R-1).
    """
    if templates is None:
        templates = create_templates(*(extra_template_dirs or []))

    if not hasattr(app.state, "services"):
        registries = register_core_services()
        app.state.services = registries.services
        app.state.capabilities = registries.capabilities
        app.state.adapters = registries.adapters

    app.state.templates = templates

    views_service = ViewConfigService.from_yaml(Path(views_yaml))
    views_service.compile_models()
    app.state.services.register("views", views_service)

    app.state.rendux_csrf_provider = csrf_token
    templates.env.globals["rx_csrf_token"] = csrf.token_for
    templates.env.globals["rx_theme_css_url"] = THEME_CSS_PATH

    if themes_yaml is not None:
        theme_service = ThemeService.from_yaml(Path(themes_yaml))
        app.state.services.register("themes", theme_service)
        templates.env.globals["theme_list"] = theme_service.list_themes()
        theme_css = theme_service.generate_css()
        templates.env.globals["custom_theme_css"] = theme_css

        # Served as a stylesheet, not an inline <style>, for style-src 'self'.
        @app.get(THEME_CSS_PATH, include_in_schema=False)
        def _rendux_theme_css() -> Response:
            return Response(theme_css, media_type="text/css")
    else:
        templates.env.globals.setdefault("theme_list", [])
        templates.env.globals.setdefault("custom_theme_css", "")

    if strict is None:
        strict = os.environ.get("RENDUX_STRICT", "").lower() in ("1", "true", "yes")
    app.state.services.register("layout_renderer", LayoutRenderer(templates.env, strict=strict))

    asset = static_dir() / "css" / "app.css"
    templates.env.globals["static_version"] = (
        str(asset.stat().st_mtime_ns) if asset.exists() else "1"
    )

    if mount_static_at:
        app.mount(mount_static_at, StaticFiles(directory=static_dir()), name="static")

    if panel_envelopes and not getattr(app.state, "rendux_panel_mw", False):
        app.add_middleware(PanelEnvelopeMiddleware)
        app.state.rendux_panel_mw = True

    if include_views_api:
        app.include_router(views_router)

    return templates


def render_view(
    request: Request,
    view_id: str,
    title: str,
    *,
    view_ctx: dict[str, Any] | None = None,
    templates: Jinja2Templates | None = None,
) -> HTMLResponse:
    """Render a configured view (layout or template workspace).

    ``view_ctx`` is merged after YAML ``data:`` (route-level wins).
    """
    tmpl = templates or request.app.state.templates
    svc: ViewConfigService = request.app.state.services.get("views")
    shell = svc.get_shell_view(view_id)
    ws = svc.resolve_workspace(view_id)
    layout_renderer: LayoutRenderer = request.app.state.services.get("layout_renderer")
    rx_header = build_header(shell.get("header"), strict=layout_renderer.strict)

    if ws["kind"] == "layout":
        renderer: LayoutRenderer = request.app.state.services.get("layout_renderer")
        render_ctx = {
            **dict(tmpl.env.globals),
            **svc.view_data(view_id),
            **(view_ctx or {}),
            "rx_query": dict(request.query_params),
        }
        layout_html = renderer.render(ws["value"], render_ctx)
        workspace_template = "workspaces/_declarative.html"
        ctx: dict[str, Any] = {
            "view_shell": shell,
            "title": title,
            "layout_html": layout_html,
            "rx_header": rx_header,
        }
    else:
        workspace_template = ws["value"]
        ctx = {"view_shell": shell, "title": title, "rx_header": rx_header}

    if request.headers.get("HX-Request"):
        return tmpl.TemplateResponse(request, workspace_template, ctx)

    return tmpl.TemplateResponse(
        request,
        "chrome/shells/default.html",
        {**ctx, "workspace_template": workspace_template},
    )


def view_route(
    view_id: str,
    title: str,
    *,
    view_ctx_factory: Callable[[Request], dict[str, Any] | None] | None = None,
) -> Callable[..., HTMLResponse]:
    """Build a FastAPI endpoint that renders ``view_id``."""

    def endpoint(request: Request) -> HTMLResponse:
        ctx = view_ctx_factory(request) if view_ctx_factory else None
        return render_view(request, view_id, title, view_ctx=ctx)

    endpoint.__name__ = f"rendux_view_{view_id}"
    endpoint.__doc__ = f"RendUX view: {view_id}"
    return endpoint
