"""R-8: streaming chat, docked."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from starlette.testclient import TestClient

from demo.main import create_app
from rendux.core.layout import LayoutConfigError, LayoutRenderer
from rendux.core.validate import iter_fixtures, validate_chat_event, validate_props
from rendux.integration import sse_event
from tests.csp_scan import csp_problems

ROOT = Path(__file__).resolve().parent.parent
PROPS = list(iter_fixtures("chat"))
EVENTS = list(iter_fixtures("chat-events"))


def _ids(v):  # type: ignore[no-untyped-def]
    return v if isinstance(v, str) else ""


def _fx(name: str) -> dict:
    return next(d for _, n, d in PROPS if n == name)


def _render(data: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(ROOT / "rendux" / "templates")), autoescape=True)
    return LayoutRenderer(env, strict=True).render([{"widget": "chat", **data}], {})


def test_fixture_kinds():
    assert {k for k, _, _ in PROPS} == {"valid", "edge", "invalid"}
    assert {k for k, _, _ in EVENTS} == {"valid", "edge", "invalid"}


@pytest.mark.parametrize("kind,name,data", PROPS, ids=_ids)
def test_props_validate_and_render(kind, name, data):
    assert bool(validate_props("chat", data)) == (kind == "invalid"), name
    if kind == "invalid":
        with pytest.raises(LayoutConfigError):
            _render(data)
        return
    assert csp_problems(_render(data)) == []


@pytest.mark.parametrize("kind,name,data", EVENTS, ids=_ids)
def test_events_validate(kind, name, data):
    assert bool(validate_chat_event(data)) == (kind == "invalid"), name


def test_sse_event_wire_form():
    assert sse_event("delta", {"text": "héllo"}) == 'event: delta\ndata: {"text":"héllo"}\n\n'
    assert sse_event("done") == "event: done\ndata: {}\n\n"


def test_streaming_markup():
    html = _render(_fx("valid-streaming"))
    assert 'data-rx-chat-stream="/chat/stream" data-rx-history="browser"' in html
    assert "chat-dock chat-dock-right" in html and "data-rx-collapsible" in html
    assert "hx-post" not in html
    assert re.search(r'<select id="assistant-model"[^>]*data-rx-chat-model>', html)
    assert '<option value="fast" selected>Fast</option>' in html
    assert html.count("data-rx-chat-suggest") == 4
    assert "data-rx-chat-stop hidden" in html
    assert 'data-rx-chat-unavailable hidden' in html
    assert 'aria-controls="assistant-body"' in html


def test_one_model_is_a_hidden_input():
    html = _render(_fx("edge-one-model"))
    assert '<input type="hidden" name="model" value="only" data-rx-chat-model>' in html
    assert "<select" not in html and 'data-rx-history="none"' in html and "chat-dock" not in html


def test_disabled_shows_unavailable_instead_of_composer():
    html = _render(_fx("edge-disabled-unavailable"))
    assert "Offline for maintenance." in html and "<form" not in html
    assert "data-rx-chat-unavailable>" in html


def test_0_1_hx_post_path_unchanged():
    html = _render(_fx("valid-0-1-hx-post"))
    assert 'hx-post="/chat/send"' in html and "data-rx-chat-stream" not in html


def _token(client: TestClient) -> str:
    page = client.get("/assistant")
    assert page.status_code == 200 and csp_problems(page.text) == []
    return re.search(r'name="rx-csrf-token" content="([^"]+)"', page.text).group(1)


def _events(text: str) -> list[dict]:
    out = []
    for block in text.strip().split("\n\n"):
        name = re.search(r"^event: (.+)$", block, re.M).group(1)
        data = json.loads(re.search(r"^data: (.+)$", block, re.M).group(1))
        out.append({"event": name, "data": data})
    return out


def test_demo_stream_requires_csrf():
    client = TestClient(create_app())
    client.get("/assistant")
    r = client.post("/demo/chat/stream", json={"message": "hi", "history": []})
    assert r.status_code == 403


def test_demo_stream_answers_with_valid_events():
    client = TestClient(create_app())
    token = _token(client)
    r = client.post(
        "/demo/chat/stream",
        json={"message": "hi", "model": "deep", "history": [{"role": "user", "content": "x"}]},
        headers={"X-CSRF-Token": token, "Accept": "text/event-stream"},
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = _events(r.text)
    assert all(validate_chat_event(e) == [] for e in events)
    assert events[-1]["event"] == "done"
    text = "".join(e["data"].get("text", "") for e in events)
    assert "`deep`" in text and "1 earlier messages" in text


def test_demo_stream_error_and_unavailable():
    client = TestClient(create_app())
    token = _token(client)
    headers = {"X-CSRF-Token": token}
    events = _events(client.post("/demo/chat/stream", json={"message": "error", "history": []}, headers=headers).text)
    assert events[-1]["event"] == "error" and validate_chat_event(events[-1]) == []
    r = client.post("/demo/chat/stream", json={"message": "offline", "history": []}, headers=headers)
    assert r.status_code == 503
