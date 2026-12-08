"""
RendUX Declarative Layout (RDL) renderer.

Implements RDL grammar v0.1 — see docs/rdl-spec-v0.1.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from jinja2 import Environment, TemplateNotFound
from markupsafe import Markup, escape

from rendux.core.contracts import canonical_prop_names, load_widget_registry, normalize_widget_props

# ── constants ────────────────────────────────────────────────────────────────

MAX_DEPTH = 50

_CTX_RE  = re.compile(r"^\$ctx\.(.+)$")
_ITEM_RE = re.compile(r"^\$item\.(.+)$")
_ITEM_BARE = "$item"

_RESERVED = frozenset({"widget", "when", "each"})

_KNOWN_TYPES    = frozenset({"stack", "row", "grid", "section", "split"})
# R-6: named sizes for grid children (columns x rows; themes redefine spans).
GRID_SIZES      = ("small", "normal", "wide", "tall", "large")
_VALID_COLUMNS  = frozenset({1, 2, 3, 4, "auto"})
# Named spacing scale — maps to --rx-space-* / .rx-gap-* / .rx-space-*
_SPACE_SCALE    = frozenset({"none", "xs", "sm", "md", "lg", "xl"})
# Backward-compat aliases still accepted for gap:
_GAP_MODIFIERS  = _SPACE_SCALE

# Keys that widget params must never overwrite
_PROTECTED_CTX = frozenset({
    "url_for", "request", "view_shell", "layout_html",
    "theme_list", "custom_theme_css", "static_version",
})


# ── exceptions ───────────────────────────────────────────────────────────────

class LayoutConfigError(ValueError):
    """Raised for structural errors in a layout definition."""


def find_layout_node(nodes: list[Any] | None, node_id: str) -> dict[str, Any] | None:
    """Return the first layout node with matching ``id`` (depth-first)."""
    if not isinstance(nodes, list):
        return None
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if node.get("id") == node_id:
            return node
        for key in ("children", "primary", "secondary", "sections"):
            child_nodes = node.get(key)
            if isinstance(child_nodes, list):
                found = find_layout_node(child_nodes, node_id)
                if found is not None:
                    return found
    return None


@dataclass(frozen=True)
class WidgetInvocation:
    """Resolved widget dispatch — portable conformance assertion unit."""

    widget: str
    params: dict[str, Any]


# ── renderer ─────────────────────────────────────────────────────────────────

class LayoutRenderer:
    """Walks an RDL node tree and renders it to an HTML string."""

    def __init__(self, env: Environment, *, strict: bool = False) -> None:
        from rendux.core.filters import install_filters

        self._env = install_filters(env)
        self._strict = strict

    @property
    def env(self) -> Environment:
        return self._env

    @property
    def strict(self) -> bool:
        return self._strict

    # ── public ──────────────────────────────────────────────────────────────

    def render(
        self,
        nodes: list[Any] | None,
        ctx: dict[str, Any],
        _depth: int = 0,
    ) -> str:
        """Render a list of RDL nodes into an HTML string."""
        if _depth > MAX_DEPTH:
            raise LayoutConfigError(
                f"Layout nesting exceeds the maximum depth ({MAX_DEPTH}). "
                "Check for runaway recursion in your layout definition."
            )
        parts: list[str] = []
        for node in nodes or []:
            html = self._dispatch(node, ctx, item=None, depth=_depth)
            if html:
                parts.append(html)
        return "\n".join(parts)

    def render_fragment(
        self,
        layout: list[Any],
        fragment_id: str,
        ctx: dict[str, Any],
    ) -> str:
        """Render only the children of a container identified by ``id``."""
        node = find_layout_node(layout, fragment_id)
        if node is None:
            raise LayoutConfigError(f"Unknown layout fragment: {fragment_id!r}")
        children = node.get("children", [])
        if not isinstance(children, list):
            children = []
        if node.get("type") == "grid":
            return self._grid_children(children, ctx, 1)
        return self.render(children, ctx)

    def collect_invocations(
        self,
        nodes: list[Any] | None,
        ctx: dict[str, Any],
        _depth: int = 0,
    ) -> list[WidgetInvocation]:
        """Return resolved widget dispatches without rendering HTML."""
        if _depth > MAX_DEPTH:
            raise LayoutConfigError(
                f"Layout nesting exceeds the maximum depth ({MAX_DEPTH}). "
                "Check for runaway recursion in your layout definition."
            )
        out: list[WidgetInvocation] = []
        for node in nodes or []:
            self._collect_node(node, ctx, item=None, depth=_depth, out=out)
        return out

    # ── dispatch ─────────────────────────────────────────────────────────────

    def _dispatch(
        self,
        node: Any,
        ctx: dict[str, Any],
        item: Any,
        depth: int,
    ) -> str:
        if not isinstance(node, dict):
            return ""
        if not self._check_when(node, ctx, item):
            return ""

        if "widget" in node:
            return self._widget(node, ctx, item)
        if "page_tabs" in node:
            return self._page_tabs(node, ctx, depth)
        if "type" in node:
            return self._container(node, ctx, depth)
        if node.get("divider"):
            return self._render_template("divider", ctx, {})
        if "heading" in node:
            try:
                level = min(max(int(node.get("level", 2)), 1), 6)
            except (ValueError, TypeError):
                level = 2
            text = escape(str(node["heading"]))
            return f'<h{level} class="workspace-heading">{text}</h{level}>'
        return ""

    def _collect_node(
        self,
        node: Any,
        ctx: dict[str, Any],
        item: Any,
        depth: int,
        out: list[WidgetInvocation],
    ) -> None:
        if not isinstance(node, dict):
            return
        if not self._check_when(node, ctx, item):
            return

        if "widget" in node:
            self._collect_widget(node, ctx, item, out)
            return
        if "page_tabs" in node:
            for sec in node.get("sections") or []:
                if isinstance(sec, dict):
                    for child in sec.get("children") or []:
                        self._collect_node(child, ctx, None, depth + 1, out)
            return
        if "type" in node:
            self._collect_container(node, ctx, depth, out)
            return
        if node.get("divider"):
            out.append(WidgetInvocation("divider", {}))
            return
        if "heading" in node:
            out.append(WidgetInvocation("_heading", {
                "heading": node.get("heading"),
                "level": node.get("level", 2),
            }))
            return

    def _collect_widget(
        self,
        node: dict,
        ctx: dict[str, Any],
        item: Any,
        out: list[WidgetInvocation],
    ) -> None:
        name = node.get("widget")
        if not name or not isinstance(name, str):
            return

        params = {k: v for k, v in node.items() if k not in _RESERVED}
        each_ref = node.get("each")

        if each_ref is not None:
            collection = self._resolve(each_ref, ctx, item)
            if not isinstance(collection, (list, tuple)):
                collection = []
            for entry in collection:
                resolved = self._resolve_all(params, ctx, item=entry, widget=name)
                safe = normalize_widget_props(name, {
                    k: v for k, v in resolved.items() if k not in _PROTECTED_CTX
                })
                out.append(WidgetInvocation(name, safe))
            return

        resolved = self._resolve_all(params, ctx, item, widget=name)
        safe = normalize_widget_props(name, {
            k: v for k, v in resolved.items() if k not in _PROTECTED_CTX
        })
        out.append(WidgetInvocation(name, safe))

    def _collect_container(
        self,
        node: dict,
        ctx: dict[str, Any],
        depth: int,
        out: list[WidgetInvocation],
    ) -> None:
        t = node.get("type", "")
        if t == "split":
            primary = node.get("primary", [])
            secondary = node.get("secondary", [])
            for child in primary if isinstance(primary, list) else []:
                self._collect_node(child, ctx, None, depth + 1, out)
            for child in secondary if isinstance(secondary, list) else []:
                self._collect_node(child, ctx, None, depth + 1, out)
            # split dispatches split_pane widget at render time
            out.append(WidgetInvocation("split_pane", {
                "initial_primary": node.get("initial", "50%"),
                "min_primary": node.get("min", 120),
                "pane_id": str(node.get("id", "rdl-0")),
            }))
            return

        children = node.get("children", [])
        if isinstance(children, list):
            for child in children:
                if t == "grid":
                    child, _size = self.split_grid_size(child)
                self._collect_node(child, ctx, None, depth + 1, out)

    # ── widget ───────────────────────────────────────────────────────────────

    def _widget(self, node: dict, ctx: dict[str, Any], item: Any) -> str:
        return "\n".join(self._widget_parts(node, ctx, item))

    def _widget_parts(self, node: dict, ctx: dict[str, Any], item: Any) -> list[str]:
        name = node.get("widget")
        if not name or not isinstance(name, str):
            return []

        params   = {k: v for k, v in node.items() if k not in _RESERVED}
        each_ref = node.get("each")

        if each_ref is not None:
            collection = self._resolve(each_ref, ctx, item)
            if not isinstance(collection, (list, tuple)):
                collection = []
            parts: list[str] = []
            for entry in collection:
                resolved = self._resolve_all(params, ctx, item=entry, widget=name)
                parts.append(self._render_template(name, ctx, resolved))
            return parts

        resolved = self._resolve_all(params, ctx, item, widget=name)
        return [self._render_template(name, ctx, resolved)]

    def _render_template(
        self,
        widget: str,
        ctx: dict[str, Any],
        extra: dict[str, Any],
    ) -> str:
        # Strip protected keys so widget params cannot overwrite globals
        safe_extra = normalize_widget_props(widget, {
            k: v for k, v in extra.items() if k not in _PROTECTED_CTX
        })
        if self._strict:
            self._strict_check_widget_props(widget, safe_extra)
        try:
            tmpl = self._env.get_template(f"widgets/{widget}.html")
            return tmpl.render({**ctx, **safe_extra})
        except TemplateNotFound:
            if self._strict:
                raise LayoutConfigError(f"Unknown widget: {widget!r}") from None
            return (
                f'<div class="alert alert-error">'
                f'Unknown widget: {escape(str(widget))}'
                f'</div>'
            )

    def _strict_check_widget_props(self, widget: str, params: dict[str, Any]) -> None:
        contract = load_widget_registry().get(widget)
        if not contract or contract.get("status") != "verified":
            return
        if contract.get("strict_validate"):
            # 0.2 widgets: types, enums and item schemas are enforced too.
            from rendux.core.validate import validate_props

            errors = validate_props(widget, params)
            if errors:
                raise LayoutConfigError("; ".join(errors))
        alias_map = canonical_prop_names(contract)
        known = set(contract.get("props", {})) | set(alias_map.keys())
        for key in params:
            if key not in known:
                raise LayoutConfigError(f"Unknown prop {key!r} on widget {widget!r}")
        for prop, spec in contract.get("props", {}).items():
            if not spec.get("required"):
                continue
            if prop in params:
                continue
            if any(alias in params for alias in spec.get("aliases", [])):
                continue
            raise LayoutConfigError(f"Widget {widget!r} missing required prop {prop!r}")

    # ── containers ───────────────────────────────────────────────────────────

    # ── async panels (R-1) ───────────────────────────────────────────────────

    def panel_spec(self, node: dict[str, Any]) -> dict[str, Any] | None:
        """Resolved async-panel settings for a container, or ``None``.

        ``poll`` / ``poll_url`` are accepted as aliases of ``every`` / ``load``
        for one minor version. There is no built-in default path.
        """
        load = node.get("load", node.get("poll_url"))
        every = node.get("every", node.get("poll"))
        if isinstance(every, dict):  # legacy poll: {every: 15s}
            every = every.get("every")
        if load is None and every is None:
            return None
        problems: list[str] = []
        if not load or not isinstance(load, str):
            problems.append("needs 'load' (there is no built-in default path)")
        if not node.get("id"):
            problems.append("needs an 'id'")
        every_ms = None
        if every is not None:
            every_ms = parse_duration_ms(every)
            if every_ms is None:
                problems.append(f"invalid every {every!r}")
        pause_hidden = node.get("pause_hidden", True)
        if not isinstance(pause_hidden, bool):
            problems.append(f"pause_hidden must be true or false, not {pause_hidden!r}")
            pause_hidden = True
        stale_after = node.get("stale_after")
        if stale_after is not None and (
            isinstance(stale_after, bool) or not isinstance(stale_after, int) or stale_after < 1
        ):
            problems.append(f"stale_after must be an integer >= 1, not {stale_after!r}")
            stale_after = None
        if problems:
            if self._strict:
                raise LayoutConfigError(
                    f"Async panel {node.get('id')!r}: " + "; ".join(problems)
                )
            if not load or not node.get("id"):
                return None
        return {
            "id": str(node["id"]),
            "load": str(load),
            "every_ms": every_ms,
            "pause_hidden": pause_hidden,
            "stale_after": stale_after,
        }

    @staticmethod
    def _panel_attrs(spec: dict[str, Any] | None, *, busy: bool) -> str:
        if spec is None:
            return ""
        parts = [
            "data-rx-panel",
            f'data-rx-load="{escape(spec["load"])}"',
            f'data-rx-pause-hidden="{"true" if spec["pause_hidden"] else "false"}"',
        ]
        if spec["every_ms"] is not None:
            parts.append(f'data-rx-every="{int(spec["every_ms"])}"')
        if spec["stale_after"] is not None:
            parts.append(f'data-rx-stale-after="{int(spec["stale_after"])}"')
        if busy:
            parts.append('aria-busy="true"')
        return " " + " ".join(parts)

    @staticmethod
    def _panel_skeleton() -> str:
        return (
            '<div class="rx-panel-skeleton widget-skeleton" aria-hidden="true">'
            '<div class="skeleton-line"></div><div class="skeleton-line"></div>'
            '<div class="skeleton-line skeleton-line-short"></div></div>'
        )

    def _panel_body(self, node: dict[str, Any], spec: dict[str, Any] | None, inner: str) -> str:
        if spec is not None and not node.get("children"):
            return self._panel_skeleton()
        return inner

    @staticmethod
    def _id_attr(node: dict[str, Any]) -> str:
        node_id = node.get("id")
        return f' id="{escape(str(node_id))}"' if node_id else ""

    def render_widget(self, widget: str, props: dict[str, Any], ctx: dict[str, Any]) -> str:
        """Render one widget from already-resolved props (envelopes, slots)."""
        return self._render_template(widget, ctx, dict(props))

    def _spacing_classes(self, node: dict[str, Any], *, kind: str) -> str:
        """Build ``rx-gap-*`` / ``rx-space-*`` classes from container props."""
        classes: list[str] = []
        gap = node.get("gap")
        if gap is not None:
            if gap not in _SPACE_SCALE:
                if self._strict:
                    raise LayoutConfigError(f"Invalid {kind} gap: {gap!r}")
            else:
                classes.append(f"rx-gap-{gap}")
        space = node.get("space")
        if space is not None:
            if space not in _SPACE_SCALE:
                if self._strict:
                    raise LayoutConfigError(f"Invalid {kind} space: {space!r}")
            else:
                classes.append(f"rx-space-{space}")
        return (" " + " ".join(classes)) if classes else ""

    def _container(self, node: dict, ctx: dict[str, Any], depth: int) -> str:
        if self._strict and "display" in node and node.get("type") != "section":
            raise LayoutConfigError("display applies to sections only")
        t = node.get("type", "")

        if t not in _KNOWN_TYPES:
            if self._strict:
                raise LayoutConfigError(f"Unknown container type: {t!r}")
            return f'<!-- rdl: unknown container type "{escape(str(t))}" -->'

        if t == "section":
            return self._section(node, ctx, depth)
        if t == "split":
            return self._split(node, ctx, depth)

        spec = self.panel_spec(node)
        if t == "grid":
            inner = self._grid_children(node.get("children", []), ctx, depth + 1)
        else:
            inner = self.render(node.get("children", []), ctx, _depth=depth + 1)
        spacing = self._spacing_classes(node, kind=t)

        if t == "grid":
            raw_cols = node.get("columns", "auto")
            if self._strict and raw_cols not in _VALID_COLUMNS:
                raise LayoutConfigError(f"Invalid grid columns: {raw_cols!r}")
            cols = raw_cols if raw_cols in _VALID_COLUMNS else "auto"
            css = f"layout-grid-{cols}{spacing}"
        else:  # stack / row
            css = f"layout-{t}{spacing}"

        if spec is None:
            return f'<div class="{css}"{self._id_attr(node)}>{inner}</div>'

        body = self._panel_body(node, spec, inner)
        busy = not node.get("children")
        return (
            f'<div class="rx-panel"{self._id_attr(node)}{self._panel_attrs(spec, busy=busy)}>'
            '<div class="rx-panel-status" data-rx-panel-status></div>'
            f'<div class="{css} rx-panel-content" data-rx-panel-body>{body}</div>'
            "</div>"
        )

    # ── page tabs (R-7) ──────────────────────────────────────────────────────

    def _page_tabs(self, node: dict[str, Any], ctx: dict[str, Any], depth: int) -> str:
        from rendux.core.validate import validate_workspace

        tabs = node.get("page_tabs") or {}
        sections = node.get("sections") or []
        workspace = {"tabs": tabs, "sections": sections}
        errors = validate_workspace(workspace, lint_children=False)
        if errors:
            if self._strict:
                raise LayoutConfigError("Invalid page tabs: " + "; ".join(errors))
            sections = [
                s for s in sections
                if isinstance(s, dict) and isinstance(s.get("id"), str) and s.get("label")
            ]
            if not sections:
                return ""
        param = tabs.get("param") if isinstance(tabs.get("param"), str) else "tab"
        remember = tabs.get("remember") is True
        ids = [str(s["id"]) for s in sections]
        default = next((str(s["id"]) for s in sections if s.get("overview") is True), ids[0])
        query = ctx.get("rx_query") or {}
        requested = query.get(param) if isinstance(query, dict) else None
        active = requested if requested in ids else default

        out = [
            f'<div class="rx-page-tabs" data-rx-page-tabs data-rx-param="{escape(param)}"'
            f' data-rx-default="{escape(default)}" data-rx-remember="{"true" if remember else "false"}">',
            '<nav class="rx-tabbar" aria-label="Page sections"><div class="rx-tabbar-list" role="tablist">',
        ]
        for sec in sections:
            sid = escape(str(sec["id"]))
            on = str(sec["id"]) == active
            out.append(
                f'<a class="rx-tab{" active" if on else ""}" role="tab" id="rx-tab-{sid}"'
                f' href="?{escape(param)}={sid}" data-rx-tab="{sid}"'
                f' aria-controls="rx-tabpanel-{sid}" aria-selected="{"true" if on else "false"}"'
                f' tabindex="{"0" if on else "-1"}">{escape(str(sec["label"]))}</a>'
            )
        out.append("</div></nav>")
        for sec in sections:
            sid = escape(str(sec["id"]))
            on = str(sec["id"]) == active
            inner = self.render(sec.get("children") or [], ctx, _depth=depth + 1)
            out.append(
                f'<section class="rx-tabpanel" role="tabpanel" id="rx-tabpanel-{sid}"'
                f' data-rx-tabpanel="{sid}" aria-labelledby="rx-tab-{sid}" tabindex="-1"'
                f'{"" if on else " hidden"}>{inner}</section>'
            )
        out.append("</div>")
        return "\n".join(out)

    # ── grid sizes (R-6) ─────────────────────────────────────────────────────

    def split_grid_size(self, node: Any) -> tuple[Any, str | None]:
        """Return (node without layout ``size``, size) for a grid child."""
        if not isinstance(node, dict) or "size" not in node:
            return node, None
        size = node.get("size")
        if size in GRID_SIZES:
            return {k: v for k, v in node.items() if k != "size"}, size
        if "widget" in node and self._widget_has_prop(node.get("widget"), "size"):
            return node, None  # the widget's own size prop (e.g. button)
        if self._strict:
            raise LayoutConfigError(
                f"Invalid grid size {size!r} (use one of {', '.join(GRID_SIZES)})"
            )
        return {k: v for k, v in node.items() if k != "size"}, None

    @staticmethod
    def _widget_has_prop(widget: Any, prop: str) -> bool:
        contract = load_widget_registry().get(widget) if isinstance(widget, str) else None
        return bool(contract and prop in contract.get("props", {}))

    def _grid_children(self, children: Any, ctx: dict[str, Any], depth: int) -> str:
        if depth > MAX_DEPTH:
            raise LayoutConfigError(
                f"Layout nesting exceeds the maximum depth ({MAX_DEPTH}). "
                "Check for runaway recursion in your layout definition."
            )
        parts: list[str] = []
        for child in children if isinstance(children, list) else []:
            node, size = self.split_grid_size(child)
            if size is None:
                html = self._dispatch(node, ctx, item=None, depth=depth)
                if html:
                    parts.append(html)
                continue
            cell = f'<div class="rx-cell rx-size-{size}">'
            if isinstance(node, dict) and "widget" in node and node.get("each") is not None:
                if not self._check_when(node, ctx, None):
                    continue
                for piece in self._widget_parts(node, ctx, None):
                    parts.append(f"{cell}{piece}</div>")
                continue
            html = self._dispatch(node, ctx, item=None, depth=depth)
            if html:
                parts.append(f"{cell}{html}</div>")
        return "\n".join(parts)

    def _section(self, node: dict, ctx: dict[str, Any], depth: int) -> str:
        heading = escape(str(node.get("heading", "")))
        desc = escape(str(node.get("description", "")))
        spec = self.panel_spec(node)
        if self._strict and node.get("display") not in (None, "tiles"):
            raise LayoutConfigError(f"invalid display {node.get('display')!r} — expected 'tiles'")
        if node.get("display") == "tiles":
            inner = self._tiles(node, ctx, depth)
        else:
            inner = self.render(node.get("children", []), ctx, _depth=depth + 1)
        spacing = self._spacing_classes(node, kind="section")
        panel_cls = " rx-panel" if spec else ""
        busy = spec is not None and not node.get("children")
        parts = [
            f'<div class="component-section{panel_cls}{spacing}"{self._id_attr(node)}'
            f'{self._panel_attrs(spec, busy=busy)}>'
        ]
        if heading:
            parts.append(f'<h2 class="section-label">{heading}</h2>')
        if desc:
            parts.append(f'<p class="section-desc">{desc}</p>')
        if spec is None:
            parts.append(inner)
        else:
            parts.append('<div class="rx-panel-status" data-rx-panel-status></div>')
            parts.append(
                '<div class="rx-panel-body rx-panel-content" data-rx-panel-body>'
                f"{self._panel_body(node, spec, inner)}</div>"
            )
        parts.append("</div>")
        return "\n".join(parts)

    def _tiles(self, node: dict, ctx: dict[str, Any], depth: int) -> str:
        """R-5: children with a ``summary`` become tiles that open a drawer."""
        base = str(node.get("id") or f"rx-tiles-{depth}")
        tiles: list[str] = []
        rest: list[str] = []
        for i, child in enumerate(node.get("children") or []):
            summary = None
            name = child.get("widget") if isinstance(child, dict) else None
            if isinstance(name, str) and child.get("each") is None and "summary" in child:
                if not self._check_when(child, ctx, None):
                    continue
                params = {k: v for k, v in child.items() if k not in _RESERVED}
                resolved = self._resolve_all(params, ctx, None, widget=name)
                summary = resolved.get("summary")
            if not isinstance(summary, dict) or not summary.get("headline"):
                rest.append(self.render([child], ctx, _depth=depth + 1))
                continue
            body = self.render([child], ctx, _depth=depth + 1)
            label = resolved.get("title") or resolved.get("label") or name
            tiles.append(
                self._env.get_template("primitives/tile.html").render(
                    tile_id=f"{base}-tile-{i}", label=label, summary=summary, body=Markup(body)
                )
            )
        out = []
        if tiles:
            out.append('<ul class="rx-tiles" role="list">' + "".join(tiles) + "</ul>")
        out.extend(rest)
        return "\n".join(out)

    def _split(self, node: dict, ctx: dict[str, Any], depth: int) -> str:
        primary_html   = self.render(node.get("primary",   []), ctx, _depth=depth + 1)
        secondary_html = self.render(node.get("secondary", []), ctx, _depth=depth + 1)
        # Wrap in Markup so Jinja2 autoescape does not double-encode the HTML
        pane_node = {
            "widget":          "split_pane",
            "primary":         Markup(primary_html),
            "secondary":       Markup(secondary_html),
            "initial_primary": node.get("initial", "50%"),
            "min_primary":     node.get("min", 120),
            "pane_id":         str(node.get("id", "rdl-0")),
        }
        return self._widget(pane_node, ctx, None)

    # ── resolution ───────────────────────────────────────────────────────────

    def _check_when(self, node: dict, ctx: dict[str, Any], item: Any) -> bool:
        cond = node.get("when")
        if cond is None:
            return True
        if isinstance(cond, bool):
            return cond
        return bool(self._resolve(cond, ctx, item))

    def _resolve(
        self,
        value: Any,
        ctx: dict[str, Any],
        item: Any,
        *,
        param_key: str | None = None,
        widget: str | None = None,
    ) -> Any:
        if not isinstance(value, str):
            return value

        m = _CTX_RE.match(value)
        if m:
            keys = m.group(1).split(".")
            if self._strict and not self._is_optional_prop(widget, param_key):
                return _deep_get_required(ctx, keys, ref=value)
            if self._strict:
                found, result = _deep_get_optional(ctx, keys)
                if not found:
                    return None
                return result
            return _deep_get(ctx, keys)

        # $item.key — only meaningful inside each:
        if item is not None:
            if value == _ITEM_BARE:
                return item
            m = _ITEM_RE.match(value)
            if m:
                keys = m.group(1).split(".")
                src  = item if isinstance(item, dict) else (
                    vars(item) if hasattr(item, "__dict__") else {}
                )
                if self._strict and not self._is_optional_prop(widget, param_key):
                    return _deep_get_required(src, keys, ref=value)
                if self._strict:
                    found, result = _deep_get_optional(src, keys)
                    if not found:
                        return None
                    return result
                return _deep_get(src, keys)

        # $item.* outside each: → empty string (permissive) or error (strict)
        if value.startswith("$item"):
            if self._strict:
                raise LayoutConfigError(f"{value!r} used outside each: block")
            return ""

        return value

    def _is_optional_prop(self, widget: str | None, param_key: str | None) -> bool:
        if not widget or not param_key:
            return False
        contract = load_widget_registry().get(widget)
        if not contract:
            return False
        spec = contract.get("props", {}).get(param_key)
        return bool(spec and not spec.get("required"))

    def _resolve_all(
        self,
        params: dict[str, Any],
        ctx: dict[str, Any],
        item: Any = None,
        *,
        widget: str | None = None,
    ) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in params.items():
            if isinstance(v, str):
                out[k] = self._resolve(v, ctx, item, param_key=k, widget=widget)
            elif isinstance(v, list):
                out[k] = [
                    self._resolve_all(i, ctx, item, widget=widget) if isinstance(i, dict)
                    else self._resolve(i, ctx, item, widget=widget)
                    for i in v
                ]
            elif isinstance(v, dict):
                out[k] = self._resolve_all(v, ctx, item, widget=widget)
            else:
                out[k] = v
        return out


# ── helpers ───────────────────────────────────────────────────────────────────

_DURATION_RE = re.compile(r"^\s*(\d+)\s*(ms|s|m|h)?\s*$")
_DURATION_MS = {"ms": 1, "s": 1000, "m": 60_000, "h": 3_600_000, None: 1000}


def parse_duration_ms(value: Any) -> int | None:
    """``30s`` / ``500ms`` / ``2m`` / ``1h`` / bare seconds → milliseconds (> 0)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        ms = int(value * 1000)
        return ms if ms > 0 else None
    if not isinstance(value, str):
        return None
    m = _DURATION_RE.match(value)
    if not m:
        return None
    ms = int(m.group(1)) * _DURATION_MS[m.group(2)]
    return ms if ms > 0 else None


def _deep_get(obj: Any, keys: list[str]) -> Any:
    for k in keys:
        if obj is None:
            return None
        obj = obj.get(k) if isinstance(obj, dict) else getattr(obj, k, None)
    return obj


def _deep_get_required(obj: Any, keys: list[str], *, ref: str) -> Any:
    """Like _deep_get but raises when any path segment is missing."""
    current = obj
    for k in keys:
        if not isinstance(current, dict) or k not in current:
            raise LayoutConfigError(f"Unresolved reference {ref!r}")
        current = current[k]
    return current


def _deep_get_optional(obj: Any, keys: list[str]) -> tuple[bool, Any]:
    """Return (found, value). found is False when any segment is missing."""
    current = obj
    for k in keys:
        if not isinstance(current, dict) or k not in current:
            return False, None
        current = current[k]
    return True, current
