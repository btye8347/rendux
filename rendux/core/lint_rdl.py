"""RDL layout linter — validates views.yaml layout trees against widget contracts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from rendux.core.layout import GRID_SIZES, parse_duration_ms
from rendux.core.contracts import (
    CONTRACTS_ROOT,
    load_grammar,
    load_profiles,
    load_widget_registry,
    canonical_prop_names,
)

_CTX_RE = re.compile(r"^\$ctx\.(.+)$")
# R-13: raw HTML in a prop that a strict CSP (script-src/style-src 'self') blocks.
_CSP_UNSAFE_RE = re.compile(
    r"<script|<style|\son[a-z]+\s*=|hx-on|(?<![\w-])style\s*=|javascript:", re.IGNORECASE
)
_ITEM_RE = re.compile(r"^\$item\.(.+)$")

LintLevel = Literal["error", "warning", "note"]


@dataclass(frozen=True)
class LintIssue:
    level: LintLevel
    path: str
    message: str


class RdlLinter:
  def __init__(self, *, strict: bool = True) -> None:
      self.strict = strict
      self.grammar = load_grammar()
      self.registry = load_widget_registry()
      self.profiles = load_profiles()
      self.issues: list[LintIssue] = []

  def lint_views_config(self, config: dict[str, Any]) -> list[LintIssue]:
      self.issues = []
      self._lint_shell(config.get("shell"), "shell")
      views = config.get("views", {})
      if not isinstance(views, dict):
          self._add("error", "views", "views must be a mapping")
          return self.issues

      for view_id, view in views.items():
          if not isinstance(view, dict):
              continue
          if isinstance(view.get("header"), dict):
              self._lint_shell(view, f"views.{view_id}")
          workspace = view.get("workspace", {})
          if not isinstance(workspace, dict):
              continue
          static_data = view.get("data", {})
          if not isinstance(static_data, dict):
              static_data = {}
          if "sections" in workspace or "tabs" in workspace:
              self._lint_page_tabs(workspace, f"views.{view_id}.workspace", static_data)
              continue
          layout = workspace.get("layout")
          if layout is None:
              continue
          self._lint_nodes(
              layout if isinstance(layout, list) else [layout],
              path=f"views.{view_id}.workspace.layout",
              static_data=static_data,
          )
          self._lint_unique_ids(
              layout if isinstance(layout, list) else [layout],
              f"views.{view_id}.workspace.layout",
          )
      return self.issues

  def _lint_unique_ids(self, nodes: list[Any], path: str) -> None:
      seen: dict[str, str] = {}

      def walk(items: Any, where: str) -> None:
          if not isinstance(items, list):
              return
          for i, node in enumerate(items):
              if not isinstance(node, dict):
                  continue
              here = f"{where}[{i}]"
              if "type" in node and node.get("id") is not None:
                  nid = str(node["id"])
                  if nid in seen:
                      self._add("error", f"{here}.id", f"duplicate container id {nid!r} (also at {seen[nid]})")
                  else:
                      seen[nid] = here
              for key in ("children", "primary", "secondary", "sections"):
                  walk(node.get(key), f"{here}.{key}")

      walk(nodes, path)

  def lint_views_file(self, path: Path) -> list[LintIssue]:
      data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
      if not isinstance(data, dict):
          self.issues = [LintIssue("error", str(path), "root must be a mapping")]
          return self.issues
      # Follow include: fragments so every RDL page is linted (0.2).
      from rendux.views.service import ViewConfigError, _resolve_view_includes

      try:
          _resolve_view_includes(data, path.parent)
      except ViewConfigError as exc:
          self.issues = [LintIssue("error", str(path), str(exc))]
          return self.issues
      return self.lint_views_config(data)

  def has_errors(self) -> bool:
      return any(i.level == "error" for i in self.issues)

  # ── internal ─────────────────────────────────────────────────────────────

  def _add(self, level: LintLevel, path: str, message: str) -> None:
      self.issues.append(LintIssue(level, path, message))

  def _lint_nodes(
      self,
      nodes: list[Any],
      *,
      path: str,
      static_data: dict[str, Any],
      in_each: bool = False,
  ) -> None:
      if not isinstance(nodes, list):
          self._add("error", path, "layout must be a list of nodes")
          return
      for idx, node in enumerate(nodes):
          self._lint_node(node, path=f"{path}[{idx}]", static_data=static_data, in_each=in_each)

  def _lint_node(
      self,
      node: Any,
      *,
      path: str,
      static_data: dict[str, Any],
      in_each: bool,
  ) -> None:
      if not isinstance(node, dict):
          self._add("error", path, "node must be a mapping")
          return

      if "when" in node:
          self._lint_when(node["when"], path=f"{path}.when", static_data=static_data, in_each=in_each)

      if node.get("divider") is True:
          return
      if "heading" in node:
          return
      if "widget" in node:
          self._lint_widget(node, path=path, static_data=static_data, in_each=in_each)
          return
      if "type" in node:
          self._lint_container(node, path=path, static_data=static_data, in_each=in_each)
          return

      self._add("error", path, "node must be widget, container, divider, or heading")

  def _lint_when(
      self,
      value: Any,
      *,
      path: str,
      static_data: dict[str, Any],
      in_each: bool,
  ) -> None:
      if isinstance(value, str) and value.startswith("$ctx."):
          self._lint_ctx_ref(value, path=path, static_data=static_data, in_each=in_each)

  def _lint_widget(
      self,
      node: dict[str, Any],
      *,
      path: str,
      static_data: dict[str, Any],
      in_each: bool,
  ) -> None:
      name = node.get("widget")
      if not isinstance(name, str) or not name:
          self._add("error", f"{path}.widget", "widget name must be a non-empty string")
          return

      contract = self.registry.get(name)
      if contract is None:
          self._add("error", f"{path}.widget", f"unknown widget: {name!r}")
          return

      if contract.get("status") != "verified":
          self._add(
              "note",
              path,
              f"widget {name!r} contract is unverified — prop checks skipped",
          )
          self._lint_children_after_each(node, path, static_data)
          return

      reserved = set(self.grammar.get("reserved_widget_keys", []))
      alias_map = canonical_prop_names(contract)
      known_props = set(contract.get("props", {}))
      known_aliases = set(alias_map.keys())

      props_on_node = {k: v for k, v in node.items() if k not in reserved}

      # Required props
      for prop_name, spec in contract.get("props", {}).items():
          if not spec.get("required"):
              continue
          if prop_name in props_on_node:
              continue
          has_alias = any(
              alias in props_on_node and alias_map.get(alias) == prop_name
              for alias in spec.get("aliases", [])
          )
          if not has_alias:
              self._add("error", path, f"widget {name!r} missing required prop {prop_name!r}")

      # Unknown props
      for key in props_on_node:
          if key in known_props or key in known_aliases:
              if key in known_aliases and alias_map[key] != key:
                  self._add(
                      "warning",
                      f"{path}.{key}",
                      f"deprecated alias {key!r} — use {alias_map[key]!r}",
                  )
              continue
          level: LintLevel = "error" if self.strict else "warning"
          self._add(level, f"{path}.{key}", f"unknown prop {key!r} on widget {name!r}")

      # Enum validation on literals
      for key, value in props_on_node.items():
          canonical = alias_map.get(key, key)
          spec = contract.get("props", {}).get(canonical)
          if not spec or spec.get("type") != "enum":
              continue
          if isinstance(value, str) and not value.startswith("$"):
              allowed = spec.get("enum", [])
              if value not in allowed:
                  self._add(
                      "error",
                      f"{path}.{key}",
                      f"invalid {canonical}={value!r} — expected one of {allowed}",
                  )

      has_each = "each" in node

      # Static $ctx resolution
      for key, value in props_on_node.items():
          if isinstance(value, str) and value.startswith("$ctx."):
              self._lint_ctx_ref(value, path=f"{path}.{key}", static_data=static_data, in_each=in_each or has_each)
          elif isinstance(value, str) and value.startswith("$item."):
              if not in_each and not has_each:
                  self._add(
                      "warning",
                      f"{path}.{key}",
                      f"{value!r} outside each: block (runtime resolves to empty string)",
                  )

      # R-13: literal HTML that breaks a strict CSP
      for key, value in props_on_node.items():
          for text in _iter_strings(value):
              if _CSP_UNSAFE_RE.search(text):
                  self._add(
                      "warning",
                      f"{path}.{key}",
                      "inline script, handler or style attribute breaks a strict CSP "
                      "(use classes and RendUX data-rx-* hooks)",
                  )
                  break

      # Item schema when static list is available
      self._lint_static_collection(node, contract, path, static_data)

      # Interaction profile
      self._lint_interaction(name, contract, props_on_node, path)

      self._lint_children_after_each(node, path, static_data)

  def _lint_children_after_each(
      self,
      node: dict[str, Any],
      path: str,
      static_data: dict[str, Any],
  ) -> None:
      if "each" in node:
          each_val = node["each"]
          if isinstance(each_val, str) and each_val.startswith("$ctx."):
              self._lint_ctx_ref(
                  each_val,
                  path=f"{path}.each",
                  static_data=static_data,
                  in_each=False,
                  expect_list=True,
              )

  def _lint_interaction(
      self,
      name: str,
      contract: dict[str, Any],
      props: dict[str, Any],
      path: str,
  ) -> None:
      profile_name = contract.get("interaction", {}).get("profile", "static")
      profile = self.profiles.get(profile_name)
      if profile is None:
          self._add("error", path, f"widget {name!r} references unknown profile {profile_name!r}")
          return
      for req in profile.get("requires", []):
          if req not in props:
              self._add(
                  "error",
                  path,
                  f"widget {name!r} (profile {profile_name}) missing required prop {req!r}",
              )

  def _lint_static_collection(
      self,
      node: dict[str, Any],
      contract: dict[str, Any],
      path: str,
      static_data: dict[str, Any],
  ) -> None:
      item_schema = contract.get("item_schema")
      if not item_schema:
          return

      collection_key = None
      for candidate in ("items", "events"):
          if candidate in node:
              collection_key = candidate
              break
      if collection_key is None:
          return

      value = node[collection_key]
      if isinstance(value, str) and value.startswith("$ctx."):
          m = _CTX_RE.match(value)
          if not m:
              return
          resolved = _resolve_path(static_data, m.group(1))
          if resolved is None:
              return  # already reported or dynamic
          if not isinstance(resolved, list):
              return
          items = resolved
      elif isinstance(value, list):
          items = value
      else:
          return

      for i, item in enumerate(items):
          self._lint_item_schema(item, item_schema, f"{path}.{collection_key}[{i}]")

  def _lint_item_schema(self, item: Any, schema: dict[str, Any], path: str) -> None:
      if not isinstance(item, dict):
          self._add("warning", path, "collection item must be a mapping")
          return
      for req, spec in schema.get("required", {}).items():
          if req not in item:
              self._add("error", path, f"item missing required field {req!r}")
          elif spec.get("type") == "enum" and item[req] not in spec.get("enum", []):
              self._add("error", path, f"item field {req}={item[req]!r} not in enum")
      for key in item:
          if key in schema.get("required", {}) or key in schema.get("optional", {}):
              continue
          level: LintLevel = "warning" if self.strict else "note"
          self._add(level, f"{path}.{key}", f"unknown item field {key!r}")

  def _lint_container(
      self,
      node: dict[str, Any],
      *,
      path: str,
      static_data: dict[str, Any],
      in_each: bool,
  ) -> None:
      ctype = node.get("type")
      known = set(self.grammar.get("container_types", []))
      if ctype not in known:
          self._add("error", f"{path}.type", f"unknown container type {ctype!r}")

      if ctype == "grid":
          cols = node.get("columns", "auto")
          allowed = self.grammar.get("grid_columns", [])
          if cols not in allowed:
              self._add("error", f"{path}.columns", f"invalid columns {cols!r}")

      gap = node.get("gap")
      if gap is not None and gap not in self.grammar.get("gap_values", []):
          self._add("error", f"{path}.gap", f"invalid gap {gap!r}")

      space = node.get("space")
      if space is not None and space not in self.grammar.get("space_values", self.grammar.get("gap_values", [])):
          self._add("error", f"{path}.space", f"invalid space {space!r}")

      self._lint_async(node, path)

      display = node.get("display")
      if display is not None:
          if ctype != "section":
              self._add("error", f"{path}.display", "display applies to sections only")
          elif display != "tiles":
              self._add("error", f"{path}.display", f"invalid display {display!r} — expected 'tiles'")

      if ctype == "split":
          for slot in ("primary", "secondary"):
              children = node.get(slot, [])
              self._lint_nodes(
                  children if isinstance(children, list) else [],
                  path=f"{path}.{slot}",
                  static_data=static_data,
                  in_each=in_each,
              )
      else:
          children = node.get("children", [])
          children = children if isinstance(children, list) else []
          if ctype == "grid":
              children = [
                  self._lint_grid_size(child, f"{path}.children[{i}]")
                  for i, child in enumerate(children)
              ]
          else:
              for i, child in enumerate(children):
                  if isinstance(child, dict) and "type" in child and "size" in child:
                      self._add(
                          "warning",
                          f"{path}.children[{i}].size",
                          "size only applies to children of a grid",
                      )
          self._lint_nodes(
              children,
              path=f"{path}.children",
              static_data=static_data,
              in_each=in_each,
          )

  def _lint_page_tabs(self, workspace: dict[str, Any], path: str, static_data: dict[str, Any]) -> None:
      """R-7: workspace tabs + sections."""
      from rendux.core.validate import validate_workspace

      for err in validate_workspace(workspace, lint_children=False):
          self._add("error", path, err)
      sections = workspace.get("sections")
      if not isinstance(sections, list):
          return
      all_children: list[Any] = []
      for i, sec in enumerate(sections):
          if not isinstance(sec, dict) or not isinstance(sec.get("children"), list):
              continue
          self._lint_nodes(sec["children"], path=f"{path}.sections[{i}].children", static_data=static_data)
          all_children.extend(sec["children"])
      self._lint_unique_ids(all_children, f"{path}.sections")

  def _lint_shell(self, shell: Any, path: str) -> None:
      """R-10: shell.header block (views may override it)."""
      if not isinstance(shell, dict) or "header" not in shell:
          return
      from rendux.core.validate import validate_shell_header

      for err in validate_shell_header(shell["header"]):
          self._add("error", f"{path}.header", err)

  def _lint_grid_size(self, child: Any, path: str) -> Any:
      """R-6: strip a valid layout size from a grid child before linting it."""
      if not isinstance(child, dict) or "size" not in child:
          return child
      sizes = self.grammar.get("grid_child_sizes", {}).get("values", list(GRID_SIZES))
      size = child["size"]
      if size in sizes:
          return {k: v for k, v in child.items() if k != "size"}
      widget = child.get("widget")
      contract = self.registry.get(widget) if isinstance(widget, str) else None
      if contract and "size" in contract.get("props", {}):
          return child  # the widget's own size prop
      self._add("error", f"{path}.size", f"invalid grid size {size!r} — expected one of {sizes}")
      return {k: v for k, v in child.items() if k != "size"}

  def _lint_async(self, node: dict[str, Any], path: str) -> None:
      """R-1: async panel keys on containers."""
      for old, new in self.grammar.get("deprecated_container_keys", {}).items():
          if old in node:
              self._add(
                  "warning",
                  f"{path}.{old}",
                  f"{old!r} is deprecated (removed in 0.3) — use {new!r}",
              )
      load = node.get("load", node.get("poll_url"))
      every = node.get("every", node.get("poll"))
      if isinstance(every, dict):
          every = every.get("every")
      async_keys = ("load", "every", "pause_hidden", "stale_after", "poll", "poll_url")
      if not any(k in node for k in async_keys):
          return
      if node.get("type") == "split":
          self._add("error", path, "split panes cannot load asynchronously")
          return
      if not load:
          self._add(
              "error",
              path,
              "async panel needs 'load' (there is no built-in default path)",
          )
      elif not isinstance(load, str):
          self._add("error", f"{path}.load", "load must be a route string")
      if not node.get("id"):
          self._add("error", path, "async panel needs an 'id'")
      if every is not None and parse_duration_ms(every) is None:
          self._add("error", f"{path}.every", f"invalid every {every!r} (use 500ms, 30s, 2m, 1h)")
      pause = node.get("pause_hidden")
      if pause is not None and not isinstance(pause, bool):
          self._add("error", f"{path}.pause_hidden", "pause_hidden must be true or false")
      stale = node.get("stale_after")
      if stale is not None and (isinstance(stale, bool) or not isinstance(stale, int) or stale < 1):
          self._add("error", f"{path}.stale_after", "stale_after must be an integer >= 1")
      if stale is not None and every is None:
          self._add("warning", f"{path}.stale_after", "stale_after has no effect without every")

  def _lint_ctx_ref(
      self,
      ref: str,
      *,
      path: str,
      static_data: dict[str, Any],
      in_each: bool,
      expect_list: bool = False,
  ) -> None:
      m = _CTX_RE.match(ref)
      if not m:
          return
      if not static_data:
          self._add(
              "note",
              path,
              f"{ref!r} — no static data: block; cannot verify path statically",
          )
          return
      resolved = _resolve_path(static_data, m.group(1))
      if resolved is None:
          self._add("error", path, f"{ref!r} does not resolve in view data:")
          return
      if expect_list and not isinstance(resolved, list):
          self._add("error", path, f"{ref!r} must resolve to a list for each:")


def _iter_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for v in value:
            yield from _iter_strings(v)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _iter_strings(v)


def _resolve_path(data: dict[str, Any], dotted: str) -> Any:
    current: Any = data
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def lint_views_file(path: Path, *, strict: bool = True) -> list[LintIssue]:
    return RdlLinter(strict=strict).lint_views_file(path)


def contracts_root() -> Path:
    return CONTRACTS_ROOT
