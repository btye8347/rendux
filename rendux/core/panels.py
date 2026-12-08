"""Server side of async panels (R-1): render a panel envelope to HTML.

A host panel route answers with HTML (as in 0.1) or with an envelope
(``contracts/envelope.json``). RendUX turns the envelope into an HTML
fragment plus two response headers the browser runtime (``rendux.js``)
reads: ``X-RendUX-State`` and ``X-RendUX-Updated-At``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from markupsafe import escape

from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import validate_envelope

STATE_HEADER = "X-RendUX-State"
UPDATED_HEADER = "X-RendUX-Updated-At"
PANEL_HEADER = "X-RendUX-Panel"
SLOT_HEADER = "X-RendUX-Slot"
SLOTS = frozenset({"summary"})


class EnvelopeError(ValueError):
    """The envelope does not match ``contracts/envelope.json``."""


@dataclass(frozen=True)
class RenderedPanel:
    html: str
    state: str
    updated_at: str | None

    @property
    def headers(self) -> dict[str, str]:
        out = {STATE_HEADER: self.state}
        if self.updated_at:
            out[UPDATED_HEADER] = self.updated_at
        return out


def render_summary(renderer: LayoutRenderer, headline: str, status: str) -> str:
    tmpl = renderer.env.get_template("primitives/summary.html")
    return tmpl.render(headline=headline, status=status)


def _render_summary_slot(renderer: LayoutRenderer, envelope: dict[str, Any]) -> RenderedPanel:
    """R-10: the header status slot shows ``props.summary`` (R-4) only."""
    state = envelope["state"]
    summary = (envelope.get("props") or {}).get("summary")
    if state == "error":
        source = envelope.get("source")
        headline = f"Can't reach {source}" if source else (envelope.get("message") or "Status unavailable")
        status = "error"
    elif state == "empty":
        headline, status = envelope.get("message") or "Nothing to report", "info"
    elif isinstance(summary, dict):
        headline, status = str(summary.get("headline", "")), str(summary.get("status", "info"))
    else:
        headline, status = envelope.get("message") or "No summary", "info"
    return RenderedPanel(
        html=render_summary(renderer, headline, status),
        state=state,
        updated_at=envelope.get("updated_at"),
    )


def render_envelope(
    renderer: LayoutRenderer,
    envelope: dict[str, Any],
    ctx: dict[str, Any] | None = None,
    *,
    validate: bool = True,
    slot: str | None = None,
) -> RenderedPanel:
    """Render an envelope. Raises :class:`EnvelopeError` when it is invalid.

    ``slot="summary"`` renders only the summary pill (header status slot, R-10).
    """
    if validate:
        errors = validate_envelope(envelope)
        if errors:
            raise EnvelopeError("; ".join(errors))
    if slot == "summary":
        return _render_summary_slot(renderer, envelope)
    ctx = ctx or {}
    state = envelope["state"]
    updated_at = envelope.get("updated_at")
    widget = envelope.get("widget")
    props = envelope.get("props") or {}
    message = envelope.get("message") or ""

    try:
        if state == "empty":
            html = renderer.render_widget(
                "empty_state",
                {"title": message or "Nothing to show", "message": ""},
                ctx,
            )
            html = f'<div class="rx-panel-empty">{html}</div>'
        elif state == "error":
            source = envelope.get("source") or ""
            title = f"Can't reach {source}" if source else "Can't load this panel"
            html = renderer.render_widget(
                "alert",
                {"variant": "error", "title": title, "message": message or "Try again later."},
                ctx,
            )
            fill = "" if source else " data-rx-source-fallback"
            html = f'<div class="rx-panel-error-alert"{fill}>{html}</div>'
        elif widget:  # ok, or stale with content
            html = renderer.render_widget(widget, props, ctx)
        else:  # stale without content: keep what the browser shows
            html = ""
    except LayoutConfigError as exc:
        raise EnvelopeError(str(exc)) from exc

    return RenderedPanel(html=html, state=state, updated_at=updated_at)


def error_fragment(renderer: LayoutRenderer, source: str, message: str) -> RenderedPanel:
    """Error state for a route that failed without sending an envelope."""
    return render_envelope(
        renderer,
        {"state": "error", "source": source, "message": message},
        validate=False,
    )


def escape_text(value: Any) -> str:
    return str(escape(str(value)))
