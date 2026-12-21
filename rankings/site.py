"""Render the rankings JSON into one self-contained HTML page (open it straight from disk)."""
from __future__ import annotations

import json
from pathlib import Path

from .aggregate import ALIASES, SUFFIXES

TEMPLATE_FILE = Path(__file__).resolve().parent / "template.html"
SCORING_FILE = Path(__file__).resolve().parent / "scoring.js"   # league scoring and ranks, put into every page
STATIC_DIR = Path(__file__).resolve().parent / "static"
# Copied next to every page: the service worker and home-screen icons (see static/make_icons.py).
STATIC_FILES = ("sw.js", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png")
APP_NAMES = {False: ("Fantasy Football Rankings", "Fantasy FB"), True: ("Fantasy Basketball Rankings", "Fantasy BB")}
APP_BACKGROUND = "#161513"   # the dark theme's background, shown while the app opens


def write_web_app(out_path: Path, basketball: bool) -> str:
    """Write <page>.webmanifest and the shared web-app files next to the page; returns the manifest's name.

    Each page has its own manifest, so football and basketball install as separate apps.
    """
    name, short = APP_NAMES[basketball]
    manifest = {
        "id": out_path.name,
        "name": name,
        "short_name": short,
        "start_url": "./" if out_path.name == "index.html" else out_path.name,   # the front page is served as ./
        "scope": "./",
        "display": "standalone",
        "background_color": APP_BACKGROUND,
        "theme_color": APP_BACKGROUND,
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    manifest_path = out_path.with_name(out_path.stem + ".webmanifest")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for f in STATIC_FILES:
        (out_path.parent / f).write_bytes((STATIC_DIR / f).read_bytes())
    return manifest_path.name


def render(data: dict, out_path: Path, history: dict | None = None, weeks: dict | None = None) -> Path:
    """Write the page, plus <name>.history.js with past seasons' game logs and <name>.weeks.js with where
    every player was ranked going into each week this season (see weekly.py).

    Both are big, so the page only loads them when a player popup first opens. Returns the history file's path.
    """
    history_path = out_path.with_name(out_path.stem + ".history.js")
    # The page re-implements norm_name to match ESPN roster names, so it needs the same tables.
    page_data = dict(data, names={"aliases": ALIASES, "suffixes": sorted(SUFFIXES)}, history_file=history_path.name)
    if weeks is not None:
        weeks_path = out_path.with_name(out_path.stem + ".weeks.js")
        page_data["weeks_file"] = weeks_path.name
    payload = json.dumps(page_data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    template = TEMPLATE_FILE.read_text(encoding="utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = write_web_app(out_path, data.get("sport") == "basketball")
    template = template.replace("/*__SCORING__*/", SCORING_FILE.read_text(encoding="utf-8"))
    page = template.replace("__MANIFEST__", manifest).replace("__APP_TITLE__", APP_NAMES[data.get("sport") == "basketball"][1])
    out_path.write_text(page.replace("__DATA__", payload), encoding="utf-8")
    if history is not None:
        js = json.dumps(history, ensure_ascii=False, separators=(",", ":"))
        history_path.write_text(f"window.PLAYER_HISTORY = {js};\n", encoding="utf-8")
    if weeks is not None:
        js = json.dumps(weeks, ensure_ascii=False, separators=(",", ":"))
        weeks_path.write_text(f"window.WEEK_RANKS = {js};\n", encoding="utf-8")
    return history_path


def render_seasons(out_path: Path, seasons: dict) -> dict:
    """One <name>.<season>.js file per past season (basketball logs are too big for one file).

    Each file adds its season to window.SEASON_HISTORY; the page loads a file when its tab opens.
    Returns {season: file name}.
    """
    files = {}
    for season, players in seasons.items():
        path = out_path.with_name(f"{out_path.stem}.{season}.js")
        js = json.dumps(players, ensure_ascii=False, separators=(",", ":"))
        path.write_text(f"(window.SEASON_HISTORY = window.SEASON_HISTORY || {{}})[{json.dumps(season)}] = {js};\n",
                        encoding="utf-8")
        files[season] = path.name
    return files
