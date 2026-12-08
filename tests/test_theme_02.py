"""R-12: theme follows the system; 0.2 CSS uses theme tokens only."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "rendux" / "static" / "js"
CSS = (ROOT / "rendux" / "static" / "css" / "app.css").read_text(encoding="utf-8")

NODE = shutil.which("node")

# Runs theme-init.js then theme.js in a stub browser; prints the observed themes.
HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [initSrc, themeSrc, stored, dark] = process.argv.slice(1);
const listeners = [];
const mq = { matches: dark === 'dark', addEventListener: (t, f) => listeners.push(f) };
const store = stored === '-' ? {} : { 'rx-theme': stored };
const root = { dataset: {} };
const ctx = {
  window: { matchMedia: () => mq },
  localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; } },
  document: { documentElement: root, addEventListener() {}, querySelectorAll: () => [] },
};
ctx.window.localStorage = ctx.localStorage;
vm.createContext(ctx);
vm.runInContext(initSrc, ctx);
const initial = root.dataset.theme;
vm.runInContext(themeSrc, ctx);
mq.matches = !mq.matches;           // the system flips
listeners.forEach(f => f());
console.log(JSON.stringify({ initial, afterFlip: root.dataset.theme, pref: root.dataset.themePreference }));
"""


def _run(stored: str, dark: str) -> dict:
    out = subprocess.run(
        [NODE, "-e", HARNESS, "--", (JS / "theme-init.js").read_text(), (JS / "theme.js").read_text(), stored, dark],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize("dark,expected,flipped", [("dark", "dark", "light"), ("light", "light", "dark")])
def test_system_follows_prefers_color_scheme(dark, expected, flipped):
    for stored in ("-", "system"):
        r = _run(stored, dark)
        assert r == {"initial": expected, "afterFlip": flipped, "pref": "system"}


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_explicit_choice_ignores_system():
    assert _run("light", "dark") == {"initial": "light", "afterFlip": "light", "pref": "light"}


def _css_02() -> str:
    start = CSS.index("CSP-safe utilities (0.2")
    return CSS[start:]


def test_02_css_has_no_literal_colors():
    css = re.sub(r"/\*.*?\*/", "", _css_02(), flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", css)
    assert not re.findall(r"\b(?:rgba?|hsla?|oklch|lab|lch)\(", css)
    named = re.findall(r"(?:color|background|border[\w-]*|fill|stroke)\s*:[^;]*\b(white|black|red|green|blue|gray|grey)\b", css)
    assert not named


def test_02_colors_come_from_rx_tokens():
    css = re.sub(r"/\*.*?\*/", "", _css_02(), flags=re.S)
    for prop, value in re.findall(r"(?<![\w-])(color|background(?:-color)?)\s*:\s*([^;}]+)", css):
        value = value.strip()
        if value in ("inherit", "transparent", "none", "currentColor"):
            continue
        assert "var(--rx-" in value, f"{prop}: {value}"
