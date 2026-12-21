"""Where each player was ranked going into each week this season, for the graph in the player popup.

Football: FantasyPros keeps its expert rankings for past weeks, the same ones behind the site's weekly board.
Basketball: the site's weekly board, worked out again from what was known when each week started.
Finished weeks don't change, so each is fetched once and kept in data/.

Weeks are {week: {position: [player, ...] in rank order}}; the page gets player ids (None for someone it doesn't know,
which keeps everyone else's rank right).
"""
from __future__ import annotations

import json
import sys

from .aggregate import aggregate
from .nba import build as nb
from .players import player_key
from .sources import CACHE_DIR, LINEUP_POSITIONS, fantasypros

WEEKS_DIR = CACHE_DIR / "week_ranks"
EVERYONE = 9999   # past the boards' own cut-offs, so a deep bench player has a rank too


def _order(source_rows: dict, positions: list) -> dict:
    """{position: [name, ...]} by the boards' own averaging, without their length limits."""
    boards = aggregate(source_rows, limits={p: EVERYONE for p in positions}, positions=positions)
    return {pos: [r["name"] for r in rows] for pos, rows in boards.items()}


def _kept(name: str, make) -> dict:
    path = WEEKS_DIR / f"{name}.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except ValueError:
            pass
    week = make()
    if not week:
        raise ValueError("no rankings")
    WEEKS_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(week, ensure_ascii=False))
    return week


def football(season: int, week: int, this_week: dict, player_data: dict) -> dict:
    """this_week: the weekly board's source rows. A week that can't be fetched is left out and tried again next build."""
    weeks = {}
    for w in range(1, week):
        try:
            weeks[w] = _kept(f"nfl-{season}-{w}", lambda: _order({"FantasyPros": fantasypros("week", season, w)}, LINEUP_POSITIONS))
        except Exception as exc:
            print(f"  FAIL weekly   ranks week {w} {type(exc).__name__}: {exc}", file=sys.stderr)
            break   # the site is down or has changed; don't ask it another dozen times
    weeks[week] = _order(this_week, LINEUP_POSITIONS)
    keys = player_data.get("keys", {})
    return {str(w): {pos: [keys.get(player_key(n, pos)) for n in names] for pos, names in by.items()} for w, by in weeks.items() if by}


def _nba_week(pd: dict, season: int, w: int, fetch) -> dict:
    """The weekly board as it stood on the week's first day: that week's projections, and only games played before it."""
    from datetime import date

    start, end = pd["calendar"]["weeks"][str(w)]
    lines: dict = {}
    for e in fetch(season, w):
        if e.get("stats") and e.get("date") and start <= e["date"] <= end:
            lines.setdefault(str(e["player_id"]), []).append((e["date"], nb.line_of(e["stats"], projected=True)))
    then = dict(pd, week=w, remaining=lines,
                players={sid: dict(p, log=[g for g in p["log"] if g[0] < start]) for sid, p in pd["players"].items()})
    sources = nb.board_sources(then, date.fromisoformat(start))["week"]
    return _order({name: rows() for name, rows in sources.items()}, nb.BOARD_POSITIONS)


def basketball(pd: dict, season: int, fetch=nb.projections, keep: bool = True) -> dict:
    out = {}
    for w in sorted(int(x) for x in pd["calendar"]["weeks"]):
        if w > pd["week"]:
            break
        make = lambda: _nba_week(pd, season, w, fetch)
        try:
            by = _kept(f"nba-{season}-{w}", make) if keep and w < pd["week"] else make()
        except Exception as exc:
            print(f"  FAIL weekly   ranks week {w} {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        out[str(w)] = {pos: [pd["keys"].get(nb.player_key(n)) for n in names] for pos, names in by.items() if pos != "ALL"}
    return out
