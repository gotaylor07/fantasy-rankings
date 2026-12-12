"""The site's own player database: raw weekly box scores, no one else's rankings or projections.

One row per player per game, with the team he played for, snaps, the raw counting stats
and full-PPR points worked out from them. Finished seasons are fetched once and kept in
data/claude/db/<season>.json; the current season's finished weeks are refreshed by each run.

Source: Sleeper's public weekly stats feed (box-score numbers only: ranks and projections
in that feed are never stored), back to 2012, the first season with snap counts.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from ..sources import LINEUP_POSITIONS, sleeper_stats

ROOT = Path(__file__).resolve().parents[2]
DB_DIR = ROOT / "data" / "claude" / "db"
FIRST_SEASON = 2012

# Raw stats kept for each game. Anything ranking- or projection-like in the feed is dropped.
FIELDS = [
    "gp", "gs", "off_snp", "tm_off_snp",
    "pass_att", "pass_cmp", "pass_yd", "pass_td", "pass_int", "pass_air_yd", "pass_rz_att", "pass_sack", "pass_2pt",
    "rush_att", "rush_yd", "rush_td", "rush_rz_att", "rush_2pt",
    "rec_tgt", "rec", "rec_yd", "rec_td", "rec_air_yd", "rec_rz_tgt", "rec_2pt",
    "fum_lost",
    # kickers
    "fgm", "fga", "fgm_yds", "xpm", "xpa", "fgm_50p",
    # defenses
    "pts_allow", "yds_allow", "sack", "int", "fum_rec", "def_td", "safe", "blk_kick", "def_st_td",
]
COLS = ["pid", "pos", "team", "opp", "week", "date", "pts"] + FIELDS


def ppr_points(st: dict, pos: str) -> float:
    """Full-PPR points from the raw numbers (our own scoring, not the feed's)."""
    g = lambda k: float(st.get(k) or 0)
    if pos == "K":
        return round(3 * g("fgm") + 2 * g("fgm_50p") + g("xpm") - (g("fga") - g("fgm")) - (g("xpa") - g("xpm")), 2)
    if pos == "DEF":
        pa = g("pts_allow")
        tier = 10 if pa == 0 else 7 if pa <= 6 else 4 if pa <= 13 else 1 if pa <= 20 else 0 if pa <= 27 else -1 if pa <= 34 else -4
        return round(tier + g("sack") + 2 * (g("int") + g("fum_rec") + g("safe") + g("blk_kick")) + 6 * (g("def_td") + g("def_st_td")), 2)
    return round(
        0.04 * g("pass_yd") + 4 * g("pass_td") - 2 * g("pass_int") + 2 * (g("pass_2pt") + g("rush_2pt") + g("rec_2pt"))
        + 0.1 * (g("rush_yd") + g("rec_yd")) + 6 * (g("rush_td") + g("rec_td")) + g("rec") - 2 * g("fum_lost"), 2)


def _rows(entries: list, week: int) -> list:
    rows = []
    for e in entries:
        st = e.get("stats") or {}
        pos = (e.get("player") or {}).get("position")
        if pos not in LINEUP_POSITIONS or not st.get("gp"):
            continue
        if "off_snp" not in st and "snp" in st:
            st = dict(st, off_snp=st["snp"])
        rows.append([str(e.get("player_id")), pos, e.get("team") or "", e.get("opponent") or "", week, e.get("date") or "",
                     ppr_points(st, pos)] + [st.get(f) or 0 for f in FIELDS])
    return rows


def weeks_in(season: int) -> int:
    return 18 if season >= 2021 else 17


FINAL_AFTER = 8 * 86400   # a week's games run Thursday to Monday; two more days for stat corrections


def _final(entry: dict) -> bool:
    """Whether a cached week was fetched after all its games and stat corrections: 8+ days after its first game.
    A copy fetched mid-week (only Thursday's game in it) isn't final and is fetched again."""
    dates = [r[5] for r in entry.get("rows") or [] if r[5]]
    if not dates:
        return False
    first = time.mktime(time.strptime(min(dates)[:10], "%Y-%m-%d"))
    return entry.get("at", 0) >= first + FINAL_AFTER


def load_season(season: int, through_week: int | None = None, fetch=sleeper_stats) -> list:
    """Every player-game row of a season. A finished season is cached for good; the current one
    (through_week given) is cached per week, and a week is re-fetched until it's final (see _final)."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    path = DB_DIR / f"{season}.json"
    cached = json.loads(path.read_text()) if path.exists() else None
    if cached and cached.get("complete"):
        return cached["rows"]
    weeks = (cached or {}).get("weeks", {})
    last = weeks_in(season) if through_week is None else through_week
    for w in range(1, last + 1):
        if str(w) in weeks and (through_week is None or weeks[str(w)].get("final")):
            continue
        entry = {"at": time.time(), "rows": _rows(fetch(season, w), w)}
        entry["final"] = _final(entry)
        weeks[str(w)] = entry
    out = {"cols": COLS, "complete": through_week is None, "weeks": weeks}
    if through_week is None:
        out = {"cols": COLS, "complete": True, "rows": [r for w in sorted(weeks, key=int) for r in weeks[w]["rows"]]}
    path.write_text(json.dumps(out, separators=(",", ":")))
    return out["rows"] if through_week is None else [r for w in sorted(weeks, key=int) if int(w) <= through_week
                                                     for r in weeks[w]["rows"]]


def played_this_week(season: int, week: int, today: str, fetch=sleeper_stats) -> list:
    """Rows for games of the week in progress that were played before today (e.g. Thursday night's). Not cached and
    not part of the database: only used to see who is back from injury before the week is over."""
    try:
        return [r for r in _rows(fetch(season, week), week) if r[COLS.index("date")] and r[COLS.index("date")] < today]
    except Exception:
        return []


DRAFT_URL = "https://github.com/nflverse/nflverse-data/releases/download/draft_picks/draft_picks.csv"


def draft_picks(fetch=None) -> list:
    """Every QB/RB/WR/TE drafted since 2000: [season, round, overall pick, gsis id, name, position].

    From nflverse's open copy of the NFL draft. Only the facts of the pick are kept: the file also carries career
    outcomes (Pro Bowls, approximate value), which would leak the future into the model. Refreshed weekly.
    """
    import csv
    import io
    DB_DIR.mkdir(parents=True, exist_ok=True)
    path = DB_DIR / "draft_picks.json"
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        return json.loads(path.read_text())
    try:
        if fetch:
            text = fetch()
        else:
            from ..sources import _get
            text = _get(DRAFT_URL).text
    except Exception:
        if path.exists():
            return json.loads(path.read_text())   # keep last week's copy
        raise
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("position") in ("QB", "RB", "WR", "TE") and r.get("season", "0").isdigit() and int(r["season"]) >= 2000:
            rows.append([int(r["season"]), int(r["round"] or 0), int(r["pick"] or 0), (r.get("gsis_id") or "").strip(),
                         r.get("pfr_player_name") or "", r["position"]])
    path.write_text(json.dumps(rows))
    return rows


def schedule(season: int, fetch=None) -> dict:
    """{(week, team): True if home, False if away} for a regular season. Finished seasons are cached for good."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    path = DB_DIR / f"schedule-{season}.json"
    games = None
    if path.exists():
        cached = json.loads(path.read_text())
        if cached.get("complete") or time.time() - path.stat().st_mtime < 86400:
            games = cached["games"]
    if games is None:
        from ..sources import _get
        games = (fetch or (lambda s: _get(f"https://api.sleeper.com/schedule/nfl/regular/{s}").json()))(season)
        done = bool(games) and all(g.get("status") == "complete" for g in games)
        games = [[g["week"], g["home"], g["away"]] for g in games if g.get("home") and g.get("away")]
        path.write_text(json.dumps({"complete": done, "games": games}))
    out = {}
    for w, home, away in games:
        out[(w, home)] = True
        out[(w, away)] = False
    return out


def load(season: int, week: int) -> dict:
    """{season: rows} for every season from FIRST_SEASON through the current one's finished weeks."""
    out = {}
    for s in range(FIRST_SEASON, season):
        fresh = not (DB_DIR / f"{s}.json").exists()
        out[s] = load_season(s)
        if fresh:
            print(f"  ok   claude   database {s}: {len(out[s])} player-games", file=sys.stderr)
    out[season] = load_season(season, week - 1) if week > 1 else []
    return out
