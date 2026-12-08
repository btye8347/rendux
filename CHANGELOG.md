# Changelog

Items refer to `docs/roadmap-0.2.md` (R-n). Fixtures for each item live in
`contracts/fixtures/<feature>/` and ship in the wheel.

## 0.2.0b1 — 2026-12-08

First 0.2 beta: every required item **R-1** to **R-14**, plus the optional **R-5**.
Install (R-14):

```bash
pip install "rendux @ git+ssh://git@10.10.1.10:2222/bryan/rendux.git@v0.2.0b1"
```

### Contract changes since 0.1

- `contracts/rdl-grammar.json` 0.2.0: async panel keys `load`, `every`,
  `pause_hidden`, `stale_after` (`poll`/`poll_url` deprecated, removed in 0.3); grid
  child `size`; `shell.header`; `workspace.tabs` / `sections`; section `display: tiles`;
  universal `summary` prop.
- New: `contracts/envelope.json` (panel answers), `contracts/chat-events.json`
  (chat stream), `contracts/fixtures/` (valid, edge and invalid examples for every
  0.2 feature; shipped in the wheel).
- Widgets: new `link_grid`, `media_image`, `agenda`; `status_grid`, `item_list`
  and `chat` extended. Contracts may set `strict_validate`; new types `datetime`,
  `date_or_datetime`, `duration`, `int`, `ratio`.

### Changed

- Install docs point at the Forgejo repo and tag `v0.2.0b1`.

Item by item, see the alpha entries below.

## 0.2.0a4 — 2026-12-08

Holds **R-2**, **R-3**, **R-8**, **R-5** and **R-12** (plus everything in a1 to a3).

### Added

- **R-2 Refreshing image.** New `media_image` widget: `src`, `alt`, `every`, `caption`,
  `subcaption` (ISO renders as relative time), `href` (new tab), `aspect` ("4:3";
  reserves the box through width/height attributes). Loads the next frame off-screen
  and swaps it in once loaded; a failed load keeps the last frame with a "stale"
  mark; no requests while hidden. Fixtures: `media_image/`.
- **R-3 Agenda.** New `agenda` widget: events `{start, end?, all_day, title,
  location?, label?}`, `days`, `clock: 12h | 24h`. Days labelled Today, Tomorrow,
  then weekday and date; all-day first; events spanning midnight or several dates
  show on each day (all-day `end` is exclusive). Grouping runs on the server; pass
  `rx_now` to pin "now". Fixtures: `agenda/`.
- **R-8 Streaming chat, docked.** `chat` gains `stream_url`, `models`, `model`,
  `suggestions` (up to 4), `dock: right | left | none`, `collapsible`,
  `unavailable_message`, `history: browser | none`. The browser POSTs
  `{message, model, history}` with the CSRF header and reads `delta` / `done` /
  `error` server-sent events (`contracts/chat-events.json`); a Stop button aborts;
  503 shows the unavailable message. Text renders through a small DOM-only Markdown
  subset. Host helpers `sse_event`, `chat_stream_response`; validator
  `validate_chat_event`. The 0.1 `hx_post` chat is unchanged. Demo `/assistant`.
  Fixtures: `chat/`, `chat-events/`.
- **R-5 Tiles.** `display: tiles` on a section: children with a `summary` render as
  tiles that open the full widget in a drawer. Fixtures: `tiles/`.
- **R-12** Tests that the `system` theme follows `prefers-color-scheme` and that all
  0.2 CSS takes colours from theme tokens.
- New contract types `ratio`; demo page `/new` shows every 0.2 widget.

### Changed

- `chat` now validates strictly; message `status` also accepts `stopped`.

## 0.2.0a3 — 2026-12-08

Holds **R-4**, **R-11** and **R-9** (plus everything in a1 and a2).

### Added

- **R-4 Status grid groups, links and ages.** `status_grid` takes `group_by: group`
  and `sort: down_first | label | none` (default `none`); items gain `group`, `href`
  (external links open in a new tab with `rel="noopener noreferrer"`) and `time`
  (ISO 8601 with offset, shown as an age such as "3 h" and kept fresh by
  `RX.time`). The panel summary is the R-10 `summary` prop. Fixtures: `status_grid/`.
- **R-11 List items with source and age.** `item_list` items gain `source`, `time`
  (age) and `external` (new tab, `rel="noopener noreferrer"`, only with `link`).
  Fixtures: `item_list/`.
- **R-9 Link grid.** New `link_grid` widget: items `{label, href, group,
  description?, status?: ok|warn|error|unknown, icon?}`, groups in first-appearance
  order, `filter: true` adds a filter box (`/` focuses it unless typing, Enter opens
  the first match, Escape clears). Fixtures: `link_grid/`.
- Contracts may set `"strict_validate": true`; strict mode then checks prop and item
  types against the contract, not just names. `status_grid`, `item_list` and
  `link_grid` use it.
- Demo page `/new` shows the 0.2 widgets.

## 0.2.0a2 — 2026-12-08

Holds **R-6**, **R-10** and **R-7** (plus everything in a1).

### Added

- **R-6 Named grid sizes.** Grid children (widgets or containers) set
  `size: small | normal | wide | tall | large`; spans come from `--rx-size-*` tokens;
  under 700 px every grid is one column in source order. Demo `/sizes`. Fixtures:
  `grid-sizes/`.
- **R-10 Shell header slots.** `shell.header` with `title`, `greeting`, `clock`
  (12h | 24h, ticks in the browser), `date`, `tz`, `status` (an R-1 slot: the request
  carries `X-RendUX-Slot: summary` and only `props.summary` is rendered). `summary`
  `{headline, status}` is a universal prop on every widget (R-4 shape,
  `validate_summary`). Fixtures: `shell-header/`, `summary/`.
- **R-7 Tabs as page sections.** `workspace: {tabs: {param, remember}, sections: [...]}`;
  server picks the tab from `?tab=`, else the `overview` section; history, Back,
  arrow keys and remember in `rendux.js`; panels in hidden tabs make no requests.
  `validate_workspace`. Demo `/tabs`. Fixtures: `page-tabs/`.

### Changed

- The shell grid can no longer grow wider than the viewport; the nav scrolls on its
  own and pages have no sideways scroll at 375 px.
- The default shell renders a header when `shell.header` is set
  (`data-has-header` on `.app-shell`).

## 0.2.0a1 — 2026-12-08

Pre-release for consumers to try. Holds **R-13** and **R-1**.

### Added

- **R-13 Strict CSP and CSRF.** No inline `<script>`, `on*=`/`hx-on` handlers or
  `style=""` anywhere in RendUX templates; behaviour lives in vendored
  `static/js/theme-init.js`, `theme.js` and the new `rendux.js` (`data-rx-*` hooks).
  `rendux.integration.STRICT_CSP`, `add_strict_csp(app)`, and `csrf` (`csrf_token=`
  provider on `configure_app`, `<meta name="rx-csrf-token">`, `X-CSRF-Token` on non-GET
  HTMX requests, `Depends(csrf.protect)` → 403). Custom theme CSS served from
  `/_rendux/themes.css`. Linter warns on CSP-unsafe literal HTML. Fixtures: `csrf/`.
- **R-1 Async panels.** `load`, `every`, `pause_hidden`, `stale_after` on any
  `stack|row|grid|section` with an `id`. Host answers HTML or the envelope in
  `contracts/envelope.json`; `PanelEnvelopeMiddleware` (on by default) and
  `panel_response()` render envelopes. Loading skeleton, empty, error (last good
  content dimmed), stale ("Updated {age} ago"); no requests while the tab is hidden,
  one on return. Demo `/panels`. Fixtures: `panel-envelope/`, `async-panel/`.
- `rendux.core.validate`: `validate_props`, `validate_envelope`, `validate_layout`,
  `iter_fixtures`, `fixtures_dir` — consumers check their data against the same
  contracts and fixtures RendUX tests.
- Verified catalog gains `layout` (container props) and `panel_envelope` sections.

### Changed (breaking for 0.1 hosts)

- The hard-coded `/partials/ops/<id>` poll path is gone: async containers need
  `load:`. `poll` / `poll_url` still work as aliases of `every` / `load` with a lint
  warning, until 0.3.
- Containers render their `id` as an HTML id whenever one is set.
- `lint_views_file` follows `include:` fragments, so included pages are linted too.
- Templates with inline handlers (`theme_switcher`, `drawer`, `modal`, `toast`,
  `code_block`, `command_palette`, `context_menu`, `data_table`, `multi_select`,
  `file_drop`, `split_pane`, `tabs`, `chat`) now need `rendux.js`, which the base
  template loads.

## Unreleased (before 0.2)

### Added

- **Layout spacing scale** — CSS tokens `--rx-space-*` with RDL `gap` / `space` on
  containers (`none|xs|sm|md|lg|xl`). Inward gap + outward block rhythm; section
  defaults via `--rx-section-gap` / `--rx-section-space`.
- **`chat` / `chat_message` widgets** — verified chat panel (thread + composer) with
  HTMX append hooks; demo at `/chat` with mock `/partials/chat/send`.

## 0.1.0b1 — 2026-07-18

First **beta** release for private consumption as a git dependency.

### Packaging

- Installable via hatchling wheel; `contracts/` bundled into `rendux/contracts`
- Path helpers: `templates_dir()`, `static_dir()`, `contracts_dir()`, `catalog_verified_path()`
- Public version: `rendux.__version__`
- Host integration: `rendux.integration.configure_app` / `render_view`

### RDL / product (included baseline)

- Grammar + linter + strict render
- 19 verified widget contracts (ops + admin set)
- Demo views: `/ops` (live poll), `/services` (admin use case), `/components`
- LLM agent pack: `docs/agent/*`, `agent_compile`, adversarial eval scorecard 18/18

### Docs

- `README.md` — install + quick start
- `docs/CONSUMING.md` — host-app integration guide
- `LICENSE` — proprietary

### Known limitations

- 19 of 38 widgets verified; rest are stubs (lint skips prop checks)
- Private git only (not on PyPI)
- API may shift before 0.1.0 final
