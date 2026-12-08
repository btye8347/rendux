"""Shared helpers: find CSP violations in rendered HTML (R-13)."""

from __future__ import annotations

from html.parser import HTMLParser


class _Scanner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []
        self._in_script_inline = False

    def handle_starttag(self, tag, attrs):  # type: ignore[no-untyped-def]
        names = {k for k, _ in attrs}
        if tag == "script" and "src" not in names:
            self.problems.append("inline <script>")
        if tag == "style":
            self.problems.append("inline <style>")
        if tag == "link":
            href = dict(attrs).get("href") or ""
            if href.startswith(("http:", "https:", "//")):
                self.problems.append(f"third-party stylesheet {href}")
        if tag == "script":
            src = dict(attrs).get("src") or ""
            if src.startswith(("http:", "https:", "//")):
                self.problems.append(f"third-party script {src}")
        for name, value in attrs:
            if name == "style":
                self.problems.append(f"style attribute on <{tag}>")
            if name.startswith("on"):
                self.problems.append(f"{name} handler on <{tag}>")
            if name.startswith("hx-on"):
                self.problems.append(f"{name} on <{tag}>")
            if name in ("href", "src", "action") and (value or "").strip().lower().startswith("javascript:"):
                self.problems.append(f"javascript: URL on <{tag}>")


def csp_problems(html: str) -> list[str]:
    scanner = _Scanner()
    scanner.feed(html)
    return scanner.problems
