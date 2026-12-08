# Consuming RendUX 0.1 (beta) in your application

This guide is for **host apps** that depend on the private `rendux` package.
You do not need to clone this repo to run production — only to develop RendUX itself.

---

## 1. Add the dependency

Pin a release tag. The repo lives on Forgejo (GitHub is only a mirror); a read-only
deploy key is enough for `git+ssh`:

```toml
# pyproject.toml
dependencies = [
  "rendux @ git+ssh://git@10.10.1.10:2222/bryan/rendux.git@v0.2.0b1",
]
```

```bash
uv sync
# or
pip install -e .   # in your app, after adding the dep
```

Confirm import:

```bash
python -c "import rendux; print(rendux.__version__, rendux.contracts_dir())"
```

---

## 2. Responsibilities

| You (host) own | RendUX owns |
|---|---|
| `views.yaml` (+ includes) | Widget templates + contracts |
| Themes YAML (optional) | Shell chrome + static assets |
| Routes / auth / business logic | RDL renderer + linter |
| Request-time `view_ctx` data | Verified widget vocabulary |

RendUX does **not** include your domain models or APIs. It renders UI from config + context.

---

## 3. Minimal FastAPI wiring

```python
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from rendux.integration import configure_app, render_view

ROOT = Path(__file__).parent
app = FastAPI(title="My Ops App")

configure_app(
    app,
    views_yaml=ROOT / "config" / "views.yaml",
    themes_yaml=ROOT / "config" / "themes.yaml",  # optional
    # strict=True,  # or set RENDUX_STRICT=1
)

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return render_view(request, "home", "Home")

@app.get("/inventory", response_class=HTMLResponse)
def inventory(request: Request):
    # Dynamic data overrides YAML data: block
    live = {"summary": [{"label": "Items", "value": "12", "status": "ok"}]}
    return render_view(request, "inventory", "Inventory", view_ctx=live)
```

`configure_app` will:

1. Register `ViewConfigService`, `LayoutRenderer`, optional `ThemeService`
2. Mount RendUX static files at `/static`
3. Include the views JSON API router (disable with `include_views_api=False`)

---

## 3a. Shell header (0.2, R-10)

```yaml
shell:
  header:
    title: Home
    greeting: Hello           # optional
    clock: 12h                # optional: 12h | 24h; ticks in the browser every minute
    date: true                # optional
    tz: Europe/Berlin         # optional; default is the browser's time zone
    status: { load: /partials/summary, every: 30s }   # optional async slot
```

A view may override `header`. The status route answers an R-1 envelope; the slot
request carries `X-RendUX-Slot: summary` and RendUX renders only `props.summary`
(`{headline, status: ok|warn|error|info}`, allowed on every widget), so one route
can feed both a panel and the header.

## 4. Host config layout

```
your-app/
  config/
    views.yaml          # required
    themes.yaml         # optional
    inventory.yaml      # optional include fragment
  app/
    main.py
```

### views.yaml skeleton

```yaml
version: 0.1.0

shell:
  id: default
  template: chrome/shells/default.html

views:
  home:
    label: Home
    route: /
    workspace:
      template: workspaces/home.html   # only if you ship a custom template

  inventory:
    label: Inventory
    route: /inventory
    include: inventory.yaml            # data: + workspace.layout:
```

Use **`include:`** for RDL pages (recommended). Copy patterns from:

- This repo’s `config/services_admin.yaml`
- `examples/agent/service_admin.yaml`

---

## 5. RDL fragment shape

```yaml
data:
  summary:
    - {label: Items, value: "12", status: ok}
workspace:
  layout:
    - type: grid
      columns: 4
      children:
        - widget: stat_card
          each: "$ctx.summary"
          label: "$item.label"
          value: "$item.value"
          status: "$item.status"
```

**Rules for 0.1:**

- Prefer widgets in `contracts/catalog.verified.json` (21 verified)
- Unknown props on verified widgets fail under strict lint/render
- Containers: `stack | row | grid | section | split`

Validate in CI:

```bash
# From an editable checkout of rendux, or copy the script:
python -c "
from pathlib import Path
from rendux.core.lint_rdl import lint_views_file
errs = [i for i in lint_views_file(Path('config/views.yaml'), strict=True) if i.level=='error']
assert not errs, errs
"
```

Or compile a fragment:

```python
from rendux.core.agent_compile import compile_fragment
import yaml
report = compile_fragment(yaml.safe_load(Path("config/inventory.yaml").read_text()))
assert report["ok"], report["errors"]
```

---

## 6. Templates override

Host templates can override RendUX by adding directories **after** the package templates:

```python
from rendux.integration import create_templates, configure_app

templates = create_templates(Path("app/templates"))  # host second
configure_app(app, views_yaml=..., templates=templates)
```

Jinja searches RendUX templates first, then yours — put overrides in your dir with the same relative path (e.g. `chrome/shells/default.html`).

---

## 7. LLM / agent usage in your app

Give the model:

1. `docs/agent/SYSTEM.md` (from this repo, or vendor a copy)
2. Contents of `rendux.catalog_verified_path()` (JSON)
3. Your **context schema** (what `data:` / `view_ctx` keys you provide)

Then run `compile_fragment` on the model’s YAML before writing it into `config/`.

See `docs/agent/ADVERSARIAL_TEST_PLAN.md` for cold-start validation methodology.

---

## 7a. Strict CSP and CSRF (0.2, R-13)

RendUX pages carry no inline `<script>`, no `on*=`/`hx-on` handlers and no `style=""`
attributes; all behaviour lives in vendored files under `/static/js/` (`theme-init.js`,
`theme.js`, `rendux.js`) and widgets declare `data-rx-*` hooks instead. A host can
therefore send:

```
Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'
```

```python
from fastapi import Depends
from rendux.integration import STRICT_CSP, add_strict_csp, configure_app, csrf

configure_app(app, views_yaml=..., csrf_token=lambda request: my_session_token(request))
add_strict_csp(app)            # or set STRICT_CSP from your proxy

@app.post("/things", dependencies=[Depends(csrf.protect)])
def create_thing(): ...
```

`csrf_token` returns the token for the request's session (the host owns sessions;
`csrf.new_token()` makes one). RendUX renders it in `<meta name="rx-csrf-token">` and
`rendux.js` sends it as `X-CSRF-Token` on every non-GET HTMX request and on chat
POSTs. `csrf.protect` refuses a missing or wrong header with 403; `csrf.check(request)`
returns a bool. Custom theme CSS is served from `/_rendux/themes.css` rather than an
inline `<style>`. In your own templates and RDL strings use classes, not `style=`; the
linter warns on literal HTML that a strict CSP would block. Request cases live in
`contracts/fixtures/csrf/`.

## 7b. Streaming chat endpoint (0.2, R-8)

Give a `chat` widget `stream_url`; the browser POSTs JSON `{message, model, history}`
with the CSRF header and reads server-sent events. Contract: `contracts/chat-events.json`;
fixtures: `contracts/fixtures/chat-events/`.

```python
from fastapi import Depends, Request
from rendux.integration import chat_stream_response, csrf, sse_event

@app.post("/chat/stream", dependencies=[Depends(csrf.protect)])
async def chat_stream(request: Request):
    body = await request.json()

    async def events():
        async for piece in my_model(body["message"], body.get("model"), body.get("history", [])):
            yield sse_event("delta", {"text": piece})
        yield sse_event("done")
        # on failure: yield sse_event("error", {"message": "..."})

    return chat_stream_response(events())
```

Answer `503` to show the widget's `unavailable_message`.

## 8. Environment

| Variable | Effect |
|---|---|
| `RENDUX_STRICT=1` | Fail render on unknown widgets/props / missing `$ctx` paths |

Recommended **on** in CI and staging; optional in production until layouts stabilize.

---

## 9. Example consumer tree

See `examples/consumer/` in this repository for a tiny host app layout you can copy.

---

## 10. Support boundaries (0.2 beta)

**Supported**

- FastAPI host apps on Python 3.12+
- RDL views with verified widgets
- Private git install + pinned tag

**Not yet**

- PyPI publish
- Stable public semver guarantees across minors
- Alternate renderers (React, etc.)
- Full widget verified surface (21 verified in 0.1+)

Report issues in the private GitHub repo.
