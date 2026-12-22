"""Quiet, keyboard-first new-tab dashboard for ONCA."""

from __future__ import annotations

import base64
import binascii
from html import escape as html_escape
import json
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from core.navigation import validate_search_url_template
from storage.bookmarks_manager import Bookmark


PRESET_THEMES: dict[str, dict[str, str]] = {
    "Quiet Graphite": {
        "gradient": "radial-gradient(ellipse at 82% -12%, #331317 0, transparent 34%), linear-gradient(145deg, #0c0c0e 0%, #171719 52%, #101012 100%)",
        "accent": "#a52b35",
        "cyan": "#bd3e47",
        "grid": "rgba(143,32,41,.16)",
        "light": "false",
        "base": "#0c0c0e",
    },
    "Midnight": {
        "gradient": "radial-gradient(circle at 75% 8%, #17345b 0, transparent 32%), linear-gradient(150deg, #0c111a 0%, #111a29 55%, #0b1018 100%)",
        "accent": "#7da8ff",
        "cyan": "#6bc7d9",
        "grid": "rgba(125,168,255,.05)",
        "light": "false",
        "base": "#0c111a",
    },
    "Warm Stone": {
        "gradient": "radial-gradient(circle at 18% 5%, #493b35 0, transparent 32%), linear-gradient(145deg, #171513 0%, #24201d 55%, #151311 100%)",
        "accent": "#dda57e",
        "cyan": "#a7b78b",
        "grid": "rgba(255,255,255,.04)",
        "light": "false",
        "base": "#171513",
    },
    "Soft Light": {
        "gradient": "radial-gradient(circle at 12% 2%, #dfe7ff 0, transparent 38%), linear-gradient(145deg, #f7f8fb 0%, #eef1f7 58%, #f8f9fb 100%)",
        "accent": "#496fc7",
        "cyan": "#287f77",
        "grid": "rgba(25,35,55,.055)",
        "light": "true",
        "base": "#f7f8fb",
    },
}

_DEFAULT_PRESET = "Quiet Graphite"
_MAX_QUICK_ACCESS = 10


def _img_to_file_uri(path: str) -> Optional[str]:
    try:
        image = Path(path)
        return image.as_uri() if image.exists() else None
    except (OSError, ValueError):
        return None


def _favicon_data_uri(value: str) -> str:
    if value:
        try:
            base64.b64decode(value, validate=True)
            return f"data:image/png;base64,{value}"
        except (binascii.Error, ValueError):
            pass
    return ""


def _safe_bookmark_href(url: str) -> str:
    try:
        if urlsplit(url).scheme.lower() not in {"http", "https", "ftp", "file"}:
            return "#"
    except (TypeError, ValueError):
        return "#"
    return html_escape(url, quote=True)


def _bookmark_cards(bookmarks: list[Bookmark]) -> str:
    cards: list[str] = []
    for bookmark in bookmarks[:_MAX_QUICK_ACCESS]:
        title = (bookmark.title or bookmark.url).strip() or "Untitled"
        safe_title = html_escape(title, quote=True)
        href = _safe_bookmark_href(bookmark.url)
        favicon = _favicon_data_uri(bookmark.favicon_b64)
        if favicon:
            mark = f'<img class="site-mark" src="{favicon}" alt="">'
        else:
            letter = html_escape(title[:1].upper(), quote=True)
            mark = f'<span class="site-mark site-letter">{letter}</span>'
        cards.append(
            f'<a class="site" href="{href}" data-url="{href}" title="{safe_title}">'
            f'{mark}<span class="site-name">{safe_title}</span>'
            '<span class="site-arrow" aria-hidden="true">&#8599;</span></a>'
        )
    return "".join(cards)


def newtab_base_color(preset: str = _DEFAULT_PRESET) -> str:
    """Return the first-paint colour used before WebEngine renders the page."""
    return PRESET_THEMES.get(preset, PRESET_THEMES[_DEFAULT_PRESET])["base"]


def generate_newtab_html(
    bookmarks: list[Bookmark],
    background_path: str = "",
    preset: str = _DEFAULT_PRESET,
    search_url: str = "https://www.google.com/search?q={}",
) -> str:
    """Return a self-contained, restrained new-tab dashboard.

    Search intentionally lives only in the omnibox.  The validated template is
    exposed for future dashboard commands and retained for compatibility.
    """

    theme = PRESET_THEMES.get(preset, PRESET_THEMES[_DEFAULT_PRESET])
    custom_background = _img_to_file_uri(background_path) if background_path else None
    background = (
        f"url('{custom_background}') center / cover no-repeat fixed"
        if custom_background
        else theme["gradient"]
    )
    is_light = theme.get("light") == "true"
    colors = {
        "text": "#172033" if is_light else "#f2f4f8",
        "muted": "rgba(23,32,51,.62)" if is_light else "rgba(235,239,247,.58)",
        "surface": "rgba(255,255,255,.64)" if is_light else "rgba(255,255,255,.055)",
        "surface_hover": "rgba(255,255,255,.88)" if is_light else "rgba(255,255,255,.095)",
        "border": "rgba(32,47,76,.12)" if is_light else "rgba(255,255,255,.09)",
        "shadow": "rgba(43,55,80,.14)" if is_light else "rgba(0,0,0,.28)",
        "scrim": "rgba(7,9,14,.54)" if custom_background else "transparent",
    }
    cards = _bookmark_cards(bookmarks)
    content = (
        f'<div class="sites" aria-label="Quick access">{cards}</div>'
        if cards
        else '<div class="empty">Save a page with <kbd>Ctrl</kbd><span>+</span><kbd>D</kbd> to see it here.</div>'
    )
    template = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>New Tab</title>
<style>
:root {
  color-scheme: __COLOR_SCHEME__;
  --text: __TEXT__; --muted: __MUTED__; --surface: __SURFACE__;
  --surface-hover: __SURFACE_HOVER__; --border: __BORDER__;
  --accent: __ACCENT__; --accent-2: __ACCENT_2__; --shadow: __SHADOW__;
}
* { box-sizing: border-box; }
html, body { width: 100%; min-height: 100%; margin: 0; }
body {
  overflow: auto; color: var(--text); background: __BACKGROUND__;
  font-family: "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif;
  -webkit-font-smoothing: antialiased;
}
body::before {
  content: ""; position: fixed; inset: 0; pointer-events: none;
  background: linear-gradient(180deg, __SCRIM__, transparent 52%);
}
body::after {
  content: ""; position: fixed; inset: 0; pointer-events: none; opacity: .46;
  background-image:
    radial-gradient(ellipse 82% 58% at 104% 2%, transparent 73.8%, __GRID__ 74%, transparent 74.35%),
    radial-gradient(ellipse 70% 52% at -5% 92%, transparent 72.8%, __GRID__ 73%, transparent 73.35%),
    radial-gradient(ellipse 60% 44% at 76% 106%, transparent 70.8%, __GRID__ 71%, transparent 71.35%);
}
.shell {
  position: relative; z-index: 1; width: min(960px, calc(100% - 64px));
  min-height: 100vh; margin: 0 auto; display: flex; flex-direction: column;
  padding: clamp(56px, 10vh, 104px) 0 28px;
}
.eyebrow { display: flex; align-items: center; gap: 10px; color: var(--muted); font-size: 12px; font-weight: 650; letter-spacing: .13em; text-transform: uppercase; }
.eyebrow::before { content: ""; width: 20px; height: 2px; border-radius: 2px; background: var(--accent); }
h1 { margin: 18px 0 8px; max-width: 670px; font-size: clamp(40px, 6vw, 70px); line-height: 1.02; letter-spacing: -.05em; font-weight: 600; }
.intro { color: var(--muted); font-size: 15px; line-height: 1.6; }
.meta { display: flex; align-items: baseline; gap: 14px; margin-top: 26px; }
.clock { font-variant-numeric: tabular-nums; font-size: 22px; font-weight: 560; letter-spacing: -.03em; }
.date { color: var(--muted); font-size: 13px; }
.section-head { display: flex; align-items: center; justify-content: space-between; margin: clamp(58px, 10vh, 92px) 0 15px; }
.section-head h2 { margin: 0; font-size: 13px; font-weight: 650; letter-spacing: .02em; }
.section-head span { color: var(--muted); font-size: 12px; }
.sites { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; }
.site {
  min-width: 0; min-height: 116px; padding: 16px; display: grid;
  grid-template-columns: 34px 1fr auto; grid-template-rows: 1fr auto;
  align-items: start; gap: 12px 9px; color: var(--text); text-decoration: none;
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  box-shadow: 0 12px 34px transparent; backdrop-filter: blur(18px);
  transition: transform 150ms ease, background 150ms ease, border-color 150ms ease, box-shadow 150ms ease;
}
.site:hover { transform: translateY(-2px); background: var(--surface-hover); border-color: color-mix(in srgb, var(--accent) 48%, transparent); box-shadow: 0 14px 34px var(--shadow); }
.site:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.site-mark { width: 34px; height: 34px; object-fit: contain; border-radius: 9px; }
.site-letter { display: grid; place-items: center; color: var(--accent); background: color-mix(in srgb, var(--accent) 14%, transparent); border: 1px solid color-mix(in srgb, var(--accent) 32%, transparent); font-size: 14px; font-weight: 700; }
.site-name { grid-column: 1 / 3; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; align-self: end; font-size: 12px; }
.site-arrow { grid-column: 3; grid-row: 1; color: var(--muted); font-size: 12px; opacity: 0; transition: opacity 150ms ease; }
.site:hover .site-arrow { opacity: 1; }
.empty { padding: 28px; color: var(--muted); background: var(--surface); border: 1px dashed var(--border); border-radius: 14px; font-size: 13px; }
kbd { padding: 2px 6px; color: var(--text); background: var(--surface); border: 1px solid var(--border); border-radius: 5px; font: inherit; }
.empty span { padding: 0 4px; }
.footer { margin-top: auto; padding-top: 44px; display: flex; justify-content: space-between; color: var(--muted); font-size: 11px; }
.shortcuts { display: flex; gap: 18px; }
@media (max-width: 820px) { .sites { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 560px) { .shell { width: calc(100% - 32px); } .sites { grid-template-columns: repeat(2, minmax(0, 1fr)); } .shortcuts { display: none; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { scroll-behavior: auto !important; transition: none !important; } }
</style>
</head>
<body>
<main class="shell">
  <header>
    <div class="eyebrow">ONCA workspace</div>
    <h1 id="greeting">Good morning.</h1>
    <p class="intro">Where would you like to go next? Start typing in the address bar.</p>
    <div class="meta"><time class="clock" id="clock">00:00</time><time class="date" id="date"></time></div>
  </header>
  <section>
    <div class="section-head"><h2>Quick access</h2><span>your saved places</span></div>
    __CONTENT__
  </section>
  <footer class="footer"><span>ONCA</span><div class="shortcuts"><span>Ctrl + L &nbsp; Address</span><span>Ctrl + K &nbsp; Commands</span><span>Ctrl + T &nbsp; New tab</span></div></footer>
</main>
<script>
window.AXIOM_SEARCH_TEMPLATE = __SEARCH_TEMPLATE__;
(function () {
  const clock = document.getElementById("clock");
  const date = document.getElementById("date");
  const greeting = document.getElementById("greeting");
  function update() {
    const now = new Date();
    clock.textContent = new Intl.DateTimeFormat(undefined, {hour:"2-digit", minute:"2-digit"}).format(now);
    date.textContent = new Intl.DateTimeFormat(undefined, {weekday:"long", month:"long", day:"numeric"}).format(now);
    const hour = now.getHours();
    greeting.textContent = hour < 12 ? "Good morning." : hour < 18 ? "Good afternoon." : "Good evening.";
  }
  window.AXIOM_REFRESH_NEW_TAB = update;
  update(); setInterval(update, 30000);
})();
</script>
</body>
</html>'''
    replacements = {
        "__COLOR_SCHEME__": "light" if is_light else "dark",
        "__TEXT__": colors["text"],
        "__MUTED__": colors["muted"],
        "__SURFACE__": colors["surface"],
        "__SURFACE_HOVER__": colors["surface_hover"],
        "__BORDER__": colors["border"],
        "__ACCENT__": theme["accent"],
        "__ACCENT_2__": theme["cyan"],
        "__SHADOW__": colors["shadow"],
        "__BACKGROUND__": background,
        "__SCRIM__": colors["scrim"],
        "__GRID__": theme["grid"],
        "__CONTENT__": content,
        "__SEARCH_TEMPLATE__": json.dumps(validate_search_url_template(search_url)),
    }
    for marker, value in replacements.items():
        template = template.replace(marker, value)
    return template
