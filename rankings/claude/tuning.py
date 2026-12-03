"""Weekly self-tuning: the model checks its own settings against history and changes one only when the
evidence is solid.

Every week, once a new week of games is in the database, each setting is re-tested by predicting the last
few seasons (each one with a model trained only on the seasons before it) and scoring the weekly rankings
against what actually happened. A change is adopted only if it is better on average by MIN_GAIN *and*
better in at least MIN_WINS of the test seasons, and at most one setting per position changes per week.
That is what keeps it from chasing noise: one odd game (a rain game, an injury exit) moves a season's score
by almost nothing, so it can never flip a setting on its own.

The models themselves already retrain on every run with every game played so far; this file is about the
choices around them. Settings and a log of every change are kept in data/claude/tuning.json.
"""
from __future__ import annotations

import copy
import json
import time
from collections import defaultdict
from datetime import date

from . import db as DB
from .features import DECAY, DEFAULT_POSITION, OPPONENT_OPTIONS, Index, vector
from .model import Ridge, spearman

PATH = DB.ROOT / "data" / "claude" / "tuning.json"
POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")
TOP_N = {"QB": 24, "RB": 36, "WR": 48, "TE": 24, "K": 20, "DEF": 20}   # the players a weekly ranking is judged on
MIN_GAIN = 0.005      # average rank-accuracy gain needed to change a setting
MIN_WINS = 3          # ...and the number of test seasons it must win (out of TEST_SEASONS)
TEST_SEASONS = 4      # the current season (once it has MIN_WEEKS) plus the seasons before it
MIN_WEEKS = 4
CHOICES = {
    "alpha": (5.0, 20.0, 80.0),
    "opponent": tuple(OPPONENT_OPTIONS),
    "home": (True, False),
    "exit": (1.0, 0.0),
}
DECAYS = (0.8, 0.88, 0.94)
WORDS = {   # how each setting reads in the change log
    "alpha": lambda v: f"pulls projections toward typical outcomes {'less' if v < 20 else 'more' if v > 20 else 'a normal amount'} (strength {v:g})",
    "opponent": lambda v: {"none": "ignores the opponent", "overall": "judges the opponent by its overall points allowed",
                           "position": "judges the opponent by points allowed to the position",
                           "both": "judges the opponent by overall and position points allowed"}[v],
    "home": lambda v: "uses home/away" if v else "ignores home/away",
    "exit": lambda v: "counts games a player left early like any other" if v == 1.0 else "ignores games a player left early (injury exits)",
}


def load() -> dict:
    """Current settings, with defaults for anything never tuned."""
    saved = json.loads(PATH.read_text()) if PATH.exists() else {}
    out = {"decay": saved.get("decay", DECAY), "positions": copy.deepcopy(DEFAULT_POSITION),
           "log": saved.get("log", []), "tuned_through": saved.get("tuned_through"), "scores": saved.get("scores", {})}
    for pos, cfg in (saved.get("positions") or {}).items():
        out["positions"].setdefault(pos, {}).update(cfg)
    return out


def save(settings: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(settings, indent=1))


def due(settings: dict, season: int, week: int) -> bool:
    """True once a week of games has been added since the last tuning."""
    return week > 1 and settings.get("tuned_through") != f"{season}-{week - 1}"


def _rows(data, birth, sched, decay, exit_weight, seasons):
    idx = Index(data, birth, sched, decay=decay, exit_weight=exit_weight)
    return idx.training_rows(POSITIONS, seasons)


def _season_scores(rows, pos, cfg, tests) -> list:
    """Mean weekly rank accuracy of the position's board in each test season (trained only on earlier seasons)."""
    mine = [r for r in rows if r[0] == pos]
    out = []
    for t in tests:
        tr = [r for r in mine if r[1] < t]
        te = [r for r in mine if r[1] == t]
        if not tr or not te:
            out.append(None)
            continue
        m = Ridge(cfg["alpha"]).fit([vector(r[4], pos, cfg) for r in tr], [r[5] for r in tr])
        by = defaultdict(list)
        for r in te:
            by[r[2]].append(r)
        cs = []
        for g in by.values():
            common = sorted(g, key=lambda r: -r[4]["pts"])[:TOP_N[pos]]
            c = spearman([m.predict(vector(r[4], pos, cfg)) for r in common], [r[5] for r in common])
            if c is not None:
                cs.append(c)
        out.append(sum(cs) / len(cs) if cs else None)
    return out


def _compare(base: list, cand: list):
    pairs = [(a, b) for a, b in zip(base, cand) if a is not None and b is not None]
    if not pairs:
        return 0.0, 0, 0
    gain = sum(b - a for a, b in pairs) / len(pairs)
    wins = sum(1 for a, b in pairs if b > a)
    return gain, wins, len(pairs)


def tune(data: dict, birth: dict, sched: dict, season: int, week: int, settings: dict) -> dict:
    """Re-test every setting and adopt the ones history clearly supports. Returns the updated settings."""
    started = time.time()
    tests = [s for s in range(season - TEST_SEASONS + 1, season + 1)]
    if week - 1 < MIN_WEEKS:
        tests = [s - 1 for s in tests]   # too little of this season yet: use the four before it
    train_seasons = set(range(DB.FIRST_SEASON + 1, max(tests) + 1))
    pos_cfg = settings["positions"]
    decay = settings["decay"]
    # Feature rows with games-left-early counted (1.0) and ignored (0.0), at the current recency weighting.
    rows = {w: _rows(data, birth, sched, decay, {p: w for p in POSITIONS}, train_seasons) for w in CHOICES["exit"]}
    changes, scores = [], {}
    for pos in POSITIONS:
        cur = pos_cfg[pos]
        base = _season_scores(rows[cur["exit"]], pos, cur, tests)
        best = None
        for key, options in CHOICES.items():
            for v in options:
                if v == cur[key]:
                    continue
                cand = dict(cur, **{key: v})
                sc = _season_scores(rows[cand["exit"]], pos, cand, tests)
                gain, wins, n = _compare(base, sc)
                if gain >= MIN_GAIN and wins >= min(MIN_WINS, n) and (best is None or gain > best[2]):
                    best = (key, v, gain, wins, n, sc)
        if best:
            key, v, gain, wins, n, sc = best
            changes.append({"pos": pos, "setting": key, "from": cur[key], "to": v, "gain": round(gain, 4),
                            "wins": f"{wins}/{n}", "what": f"{pos}: now {WORDS[key](v)}"})
            pos_cfg[pos] = dict(cur, **{key: v})
            base = sc
        scores[pos] = {str(t): (round(x, 4) if x is not None else None) for t, x in zip(tests, base)}
    # Recency weighting is shared by every position: test the neighbouring values with everyone's settings.
    i = DECAYS.index(decay) if decay in DECAYS else len(DECAYS) - 1
    exit_now = {p: pos_cfg[p]["exit"] for p in POSITIONS}
    base_rows = _rows(data, birth, sched, decay, exit_now, train_seasons)
    base_all = _mean_over_positions(base_rows, pos_cfg, tests)
    for j in (i - 1, i + 1):
        if 0 <= j < len(DECAYS):
            cand_rows = _rows(data, birth, sched, DECAYS[j], exit_now, train_seasons)
            cand_all = _mean_over_positions(cand_rows, pos_cfg, tests)
            gain, wins, n = _compare(base_all, cand_all)
            if gain >= MIN_GAIN and wins >= min(MIN_WINS, n):
                more = DECAYS[j] > decay
                changes.append({"pos": "all", "setting": "decay", "from": decay, "to": DECAYS[j], "gain": round(gain, 4),
                                "wins": f"{wins}/{n}",
                                "what": f"All positions: now weigh {'the whole season more' if more else 'recent games more'} (recency {DECAYS[j]})"})
                settings["decay"] = DECAYS[j]
                break
    stamp = f"{season}-{week - 1}"
    entry = {"date": date.today().isoformat(), "through": stamp, "tested": tests, "changes": changes,
             "seconds": round(time.time() - started)}
    settings["log"] = (settings.get("log") or [])[-60:] + [entry]
    settings["tuned_through"] = stamp
    settings["scores"] = scores
    return settings


def _mean_over_positions(rows, pos_cfg, tests) -> list:
    per = [_season_scores(rows, pos, pos_cfg[pos], tests) for pos in POSITIONS]
    out = []
    for k in range(len(tests)):
        vals = [p[k] for p in per if p[k] is not None]
        out.append(sum(vals) / len(vals) if vals else None)
    return out
