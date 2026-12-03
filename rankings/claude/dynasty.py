"""Dynasty value: expected full-PPR points over the next five seasons.

Two models are learned from every player-season since 2012, one step at a time:
  - next season's points per game, from this season's and last season's production,
    usage (snap, target and carry shares), age and experience;
  - next season's share of games played, from age, recent availability (games played over
    the last three seasons: the injury history) and production. Seasons a player missed
    entirely count as zero, so this also covers players who get hurt, benched or released.
Applying them year after year (a year older each time) gives each future season's points;
later seasons count for less (DISCOUNT), since the future is less certain and less useful.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from .db import weeks_in
from .features import C, SKILL, _f
from .model import Ridge

YEARS = 5
DISCOUNT = 0.85
FEATURES = ["ppg", "ppg_prev", "snap", "tgt_sh", "rush_sh", "age", "over26", "over29", "over32", "over35", "exp",
            "avail", "avail3", "pass_att"]
HINGES = (26, 29, 32, 35)   # the age effect can bend at each of these, so decline and retirement are learned per position


def _ages(f):
    for h in HINGES:
        f[f"over{h}"] = max(0.0, f["age"] - h)
    return f


def season_lines(index) -> dict:
    """{pid: {season: line}} with per-game production, shares and availability."""
    out = defaultdict(dict)
    for pid, games in index.games.items():
        pos = index.pos_of.get(pid)
        if pos not in SKILL:
            continue
        by = defaultdict(list)
        for s, w, r in games:
            by[s].append(r)
        for s, rows in by.items():
            n = len(rows)
            agg = defaultdict(float)
            for r in rows:
                tt = index.team_tot.get((s, r[C["week"]], r[C["team"]]), {})
                snaps = _f(r, "tm_off_snp")
                agg["pts"] += r[C["pts"]]
                agg["snap"] += _f(r, "off_snp") / snaps if snaps else 0
                agg["tgt_sh"] += _f(r, "rec_tgt") / tt["rec_tgt"] if tt.get("rec_tgt") else 0
                agg["rush_sh"] += _f(r, "rush_att") / tt["rush_att"] if tt.get("rush_att") else 0
                agg["pass_att"] += _f(r, "pass_att")
            out[pid][s] = {"gp": n, "ppg": agg["pts"] / n, "snap": agg["snap"] / n, "tgt_sh": agg["tgt_sh"] / n,
                           "rush_sh": agg["rush_sh"] / n, "pass_att": agg["pass_att"] / n,
                           "last_week": max(r[C["week"]] for r in rows)}
    return out


def state(index, lines, pid, s, team_games: int, years_exp, on: date):
    """Feature dict at the end of (or partway through) season s."""
    L = lines[pid]
    cur = L[s]
    prev = L.get(s - 1)
    first = min(L)
    avail = min(1.0, cur["gp"] / team_games)
    hist = [min(1.0, L[y]["gp"] / (weeks_in(y) - 1)) if y in L else 0.0 for y in range(max(first, s - 2), s)]
    avail3 = (sum(hist) + avail) / (len(hist) + 1)
    age = index.age(pid, on)
    if age is None:
        age = 26.5
    exp = years_exp if years_exp is not None else s - first
    return _ages({"ppg": cur["ppg"], "ppg_prev": prev["ppg"] if prev and prev["gp"] >= 4 else cur["ppg"],
                  "snap": cur["snap"], "tgt_sh": cur["tgt_sh"], "rush_sh": cur["rush_sh"], "pass_att": cur["pass_att"],
                  "age": age, "exp": exp, "avail": avail, "avail3": avail3})


def vec(f):
    return [f[k] for k in FEATURES]


def train(index, lines, meta_exp: dict, last_season: int):
    """Fit the per-position next-season models on seasons before last_season."""
    models = {}
    for pos in SKILL:
        xs, ppg_y, ppg_w, games_y = [], [], [], []
        for pid, L in lines.items():
            if index.pos_of.get(pid) != pos:
                continue
            for s, cur in L.items():
                if s + 1 > last_season or cur["gp"] < 4:
                    continue
                exp_now = meta_exp.get(pid)
                exp = exp_now - (last_season - s) if isinstance(exp_now, int) else None
                f = state(index, lines, pid, s, weeks_in(s) - 1, exp, date(s + 1, 9, 1))
                nxt = L.get(s + 1)
                xs.append(vec(f))
                games_y.append(min(1.0, nxt["gp"] / (weeks_in(s + 1) - 1)) if nxt else 0.0)
                ppg_y.append(nxt["ppg"] if nxt and nxt["gp"] >= 4 else None)
                ppg_w.append(nxt["gp"] if nxt else 0)
        keep = [i for i, y in enumerate(ppg_y) if y is not None]
        models[pos] = {
            "ppg": Ridge(2.0).fit([xs[i] for i in keep], [ppg_y[i] for i in keep], [ppg_w[i] for i in keep]),
            "games": Ridge(2.0).fit(xs, games_y),
            "n": len(xs),
        }
    return models


def project(models, pos, f: dict) -> list:
    """[(season offset, ppg, games share)] for the next YEARS seasons."""
    m = models[pos]
    out = []
    f = dict(f)
    for k in range(1, YEARS + 1):
        x = vec(f)
        ppg = max(0.0, m["ppg"].predict(x))
        g = min(1.0, max(0.0, m["games"].predict(x)))
        out.append((k, ppg, g))
        f.update(ppg_prev=f["ppg"], ppg=ppg, age=f["age"] + 1, exp=f["exp"] + 1, avail=g,
                 avail3=(2 * f["avail3"] + g) / 3)
        _ages(f)
    return out


def value(path: list, games_per_season: int = 17) -> float:
    return sum(DISCOUNT ** (k - 1) * games_per_season * g * ppg for k, ppg, g in path)
