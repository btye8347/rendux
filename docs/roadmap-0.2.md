# RendUX 0.2 roadmap: capability requirements

**Status:** agreed 2026-12-08 (contracts frozen for 0.2; changes by the rules below). **Target tag:** `v0.2.0b1`. **Base:** `v0.1.0b3`.

RendUX 0.2 makes RendUX carry a real start page: a page of independent live panels, a docked streaming chat, and a
link grid, all declared in RDL. The first consumer is a personal start page (a host app outside this repo); every
item below is written so any host can use it. **Nothing in RendUX names a host's services, products, addresses or
data sources.** Hosts own data, routes, connectors, auth and secrets; RendUX owns rendering, contracts and the
browser-side behaviour of its widgets.

Each item has an id (R-n), the capability, its contract (props and data shapes), and acceptance tests. Consumers
refer to items by id. A change to an item's contract after it is agreed is a breaking change for consumers: note it
in `CHANGELOG.md` and bump the minor version.

Rules that apply to every item:

- Verified contracts in `contracts/widgets/*.json` (or `rdl-grammar.json` for layout), linter rules, strict-render
  tests, a demo route in `demo/`, and catalog entries in `catalog.verified.json`.
- No CDN or third-party origin: all JS and CSS ship in `rendux/static`. No inline `<script>`; behaviour lives in
  vendored static files so a host can run a strict Content-Security-Policy (`script-src 'self'`).
- Keyboard reachable, visible focus, `prefers-reduced-motion` respected, works at 375 px wide.
- Times arrive as ISO 8601 strings with an offset; RendUX formats them in the browser's time zone unless the host
  passes `tz`.

## Working with consumers

- **Fixtures first.** Freezing an item's contract means committing its fixtures in
  `contracts/fixtures/<widget or feature>/` (valid, edge and invalid JSON), bundled in the wheel. RendUX tests render
  them; consumers validate their own data against the same contracts, so drift fails early on either side.
- **Pre-releases.** After each batch of items, tag `v0.2.0aN` with the items it holds in `CHANGELOG.md`. Consumers
  may try a pre-release; `v0.2.0b1` is the release they pin.
- **Item status.** Each item below carries one of: contract agreed, fixture published, built, released in `aN`.
- **Changes.** A change to a frozen shape updates this file, bumps the fixture, and is called out in the next
  pre-release notes; consumers are told before the tag.

## R-1: Async panels with states

Any container node with an `id` may load and refresh its content from the host.

```yaml
type: section
id: lab-status
heading: Lab status
load: /partials/lab-status        # required for async; no built-in default path
every: 30s                        # optional; omit for load-once
pause_hidden: true                # default true: no polling while the tab is hidden; refresh on return
stale_after: 3                    # optional: intervals without a good answer before "stale"
children: [ ... ]                 # optional initial content; replaced by the first answer
```

The host route returns either rendered HTML (as today) or the **envelope** below, which RendUX renders:

```json
{ "state": "ok | empty | error | stale",
  "widget": "<widget name>", "props": { ... },
  "message": "Sentence for empty or error", "source": "Name shown on error",
  "updated_at": "2026-12-08T14:32:00-06:00" }
```

| State | Rendering |
|---|---|
| loading | Skeleton sized to the node until the first answer |
| ok | The widget with its props |
| empty | `empty_state` with `message` |
| error | Compact `alert` "Can't reach {source}" plus `message`; last good content kept beneath it, dimmed |
| stale | Last good content with "Updated {age} ago" |

Replaces the hard-coded `/partials/ops/<id>` default in `core/layout.py` (`poll`/`poll_url` stay accepted as
aliases for one minor version, with a lint warning).

Acceptance: a demo page with three panels where one route is slow, one fails and one returns empty: the other panels
render on time; error and stale render as above; no requests while the tab is hidden; one request on return.

## R-2: Refreshing image (`media_image`)

```yaml
widget: media_image
src: /img/front              # host route; RendUX adds a cache-busting query
every: 10s                   # optional; refresh while visible only
alt: Front door
caption: person              # optional
subcaption: "2026-12-08T14:32:00-06:00"   # optional; ISO renders as relative time
href: https://example.org    # optional; opens in a new tab
aspect: "4:3"                # optional; reserves space, no layout shift
```

Acceptance: image swaps without flicker (load then swap); a failed load keeps the last image and shows a small
"stale" mark; no request while hidden.

## R-3: Agenda (`agenda`)

```yaml
widget: agenda
items: $ctx.events           # [{start, end?, all_day, title, location?, label?}]
days: 3                      # today plus the next n-1 days
clock: 12h                   # or 24h
empty_message: Nothing planned
```

Dates: timed items (`all_day: false`) send `start`/`end` as ISO 8601 date-times with an offset
(`2026-12-08T14:00:00-05:00`). All-day items send plain ISO dates with no time or offset (`2026-12-09`), and
`end` is exclusive as in iCalendar: a one-day event has `end` = the next day, or no `end`. "Today" is taken in the
offset of the timed items.

Groups by day with labels "Today", "Tomorrow", then weekday and date; all-day items first in each day; `label` shows
as a small tag (for example which calendar). Acceptance: fixtures with all-day, multi-day and cross-midnight events
render in the right groups; 12h and 24h both correct.

## R-4: Status grid groups, links and panel summaries

`status_grid` item schema gains `group?`, `href?`, `time?` (ISO, shown as age). Props gain `group_by: group`,
`sort: down_first | label | none`.

Any widget props may carry `summary: {headline, status: ok|warn|error|info}`. RendUX uses it for tiles (R-5) and the
header status slot (R-10). Acceptance: grouped grid with down items first; summary renders in a tile and the slot.

## R-5: Tile display for a section (should, not required for 0.2.0b1)

`display: tiles` on a section renders each child as a compact tile from its `summary`; activating a tile opens the
full widget in a `drawer`. Children without a summary render normally.

## R-6: Named sizes on the grid

Children of a `grid` may set `size: small | normal | wide | tall | large`:

| Size | Columns | Rows |
|---|---|---|
| small | 1 | 1 (compact height) |
| normal | 1 | 1 |
| wide | 2 | 1 |
| tall | 1 | 2 |
| large | 2 | 2 |

Under 700 px every child is one column in source order. Themes may redefine the spans through CSS tokens. Acceptance:
a demo grid with each size at 1280 px and 375 px wide, no sideways scroll.

## R-7: Tabs as page sections

```yaml
tabs:
  param: tab                 # query parameter; default "tab"
  remember: true             # last tab kept in localStorage (try/catch; works without it)
sections:
  - { id: now, label: Now, overview: true, children: [ ... ] }
  - { id: lab, label: Lab, children: [ ... ] }
```

The tab bar is part of the shell; `?tab=lab` opens Lab; panels in hidden tabs do not poll (R-1). Acceptance: deep
link, reload and back button behave; hidden-tab panels make no requests.

## R-8: Streaming chat, docked

`chat` props gain:

| Prop | Meaning |
|---|---|
| `stream_url` | Host endpoint; the composer POSTs `{message, model, history}` (with the CSRF token, R-13) and reads server-sent events from the response |
| `models` | `[{id, label}]`; shows a menu under the composer when more than one |
| `model` | Default model id |
| `suggestions` | Up to four strings shown as chips when the thread is empty; a chip sends itself |
| `dock` | `right` or `left` when the chat sits in a `split`; `none` inline |
| `collapsible` | Collapses to a button; state remembered in the browser |
| `unavailable_message` | Shown instead of the composer when the host marks the chat unavailable |
| `history` | `browser` (default): the thread lives in the tab only; `none` |

Event stream from the host: `event: delta` `data: {"text": "..."}`, `event: done` `data: {}`, `event: error`
`data: {"message": "..."}`. RendUX renders text safely (escaped; a small Markdown subset: paragraphs, lists, code,
links), shows a stop button while streaming (it aborts the request), and marks the message `error` on an error event.

Acceptance: a demo endpoint that streams a canned answer slowly; stop works; error event renders; model menu value is
sent; chips send; collapsed state survives reload; works with JavaScript-generated content only from vendored files.

## R-9: Link grid (`link_grid`)

```yaml
widget: link_grid
items: $ctx.links            # [{label, href, group, description?, status?: ok|warn|error|unknown, icon?}]
filter: true
```

Groups in the order given; a filter box at the top: `/` focuses it from anywhere on the page (unless typing in a
field), typing filters label, description and group, Enter opens the first match, Escape clears. Status shows as a
small dot. Acceptance: keyboard-only filter and open; 100 links render under 50 ms.

## R-10: Shell header slots

```yaml
shell:
  header:
    title: Home
    greeting: Hello           # optional
    clock: 12h                # optional: 12h | 24h; updates every minute in the browser
    date: true                # optional
    status: { load: /partials/summary, every: 30s }   # optional async slot (R-1 envelope with a summary)
```

Acceptance: header renders with each slot on and off; the clock ticks without a server request.

## R-11: List items with source and age

`item_list` item schema gains `source?`, `time?` (ISO, shown as age: "3 h", "2 d"), `external?` (opens in a new tab
with `rel="noopener noreferrer"`). Acceptance: fixture with mixed items.

## R-12: Theme follows the system (verify)

Already present; add a test that `system` follows `prefers-color-scheme` and that every new widget above uses theme
tokens only.

## R-13: Strict CSP and CSRF

- Remove or move every inline script and inline event handler to vendored static files; document the CSP a host can
  set (`default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'`).
- `rendux.integration.csrf` helper: the host provides a token per session; RendUX puts it in a meta tag and HTMX and
  chat POSTs send it in a header (`X-CSRF-Token`). The host checks it.

Acceptance: the demo app runs under that CSP with no console violations; a POST without the header is refused by the
demo host.

## R-14: Release and install

Tag `v0.2.0b1` on Forgejo with `CHANGELOG.md` notes and the contract changes; installable with
`pip install "rendux @ git+ssh://git@<forgejo>/bryan/rendux.git@v0.2.0b1"` using a read-only deploy key. Contracts
bundled in the wheel as today.

## Order and scope for 0.2.0b1

Required: R-1, R-2, R-3, R-4, R-6, R-7, R-8, R-9, R-10, R-11, R-13, R-14 (R-12 is a test). Should: R-5. Suggested
order, smallest dependency first: R-13, R-1, R-6, R-10, R-7, R-4, R-11, R-9, R-2, R-3, R-8, R-5, R-14.

## Item status

| Item | Status | Tag |
|---|---|---|
| R-1 | released in a1 (fixtures `panel-envelope/`, `async-panel/`) | v0.2.0a1 |
| R-2 | released in a4 (fixtures `media_image/`) | v0.2.0a4 |
| R-3 | released in a4 (fixtures `agenda/`) | v0.2.0a4 |
| R-4 | released in a3 (fixtures `status_grid/`); summary in a tile built with R-5 | v0.2.0a3 |
| R-5 | released in a4 (fixtures `tiles/`) | v0.2.0a4 |
| R-6 | released in a2 (fixtures `grid-sizes/`) | v0.2.0a2 |
| R-7 | released in a2 (fixtures `page-tabs/`) | v0.2.0a2 |
| R-8 | released in a4 (fixtures `chat/`, `chat-events/`) | v0.2.0a4 |
| R-9 | released in a3 (fixtures `link_grid/`) | v0.2.0a3 |
| R-10 | released in a2 (fixtures `shell-header/`, `summary/`) | v0.2.0a2 |
| R-11 | released in a3 (fixtures `item_list/`) | v0.2.0a3 |
| R-12 | verified in a4 (test `tests/test_theme_02.py`) | v0.2.0a4 |
| R-13 | released in a1 (fixtures `csrf/`) | v0.2.0a1 |
| R-14 | released 2026-12-08 (install from the tag verified in a clean venv) | v0.2.0b1 |

## Later (not 0.2)

Command palette with search across host sources, drag-and-resize layout saved per person, tags and filtered views,
dockable and floatable panes with embedded editors, wall-display mode, push updates (server-sent events) for panels,
tool approval cards inside chat answers, widgets rendered inside chat answers. These come from the consumer's
capability blueprint and get R ids when a slice needs them.
