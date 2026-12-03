"""Dynasty value: expected full-PPR points over the next five seasons.

Learned from every player-season since 2012: what players actually scored one, two, three and
four seasons later, given what they looked like at the time. One model covers all those
horizons, with the years ahead and his age in that season as inputs, so it's fitted on what
really happened that far out (not a one-year projection fed back into itself) and the path
stays smooth. That keeps the long-run shape the data shows: elite young receivers and
quarterbacks have held about 90-95% of their scoring for three years, while running backs
fall off much sooner.

Two things are predicted for each future season:
  - points per game when playing, from production (this season, last season and the best of
    the last three), usage (snap, target and carry shares), age and experience;
  - the share of games played, from age, injury history (games played over the last three
    seasons) and production. A season missed entirely counts as zero, so this also covers
    getting hurt, benched or released.
Production is measured with the quarterback's effect taken out (what he'd score with an average
QB, using QB_EFFECT), and the QB he's expected to have is put back in for each future season.
Later seasons count for less (DISCOUNT).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from .db import weeks_in
from .features import C, SKILL, _f
from .model import Ridge

YEARS = 5
HORIZONS = 4
DISCOUNT = 0.85
HINGES = (24, 26, 29, 32, 35)   # the age effect can bend at each of these, learned per position
FEATURES = ["ppg", "ppg_prev", "peak", "elite", "young_elite", "snap", "tgt_sh", "rush_sh", "pass_att",
            "exp", "avail", "avail3", "ahead", "ahead_ppg", "ahead_peak", "ahead_elite", "age"] + [f"over{h}" for h in HINGES]
# How much a player's scoring moves per 1.0 adjusted yard per attempt of QB quality, measured from history: the same
# player in the same season with two different starting QBs, and games right after a QB change (see README).
QB_EFFECT = {"WR": 0.075, "TE": 0.08, "RB": 0.04, "QB": 0.0}
QB_FADE = (1.0, 0.75, 0.5, 0.35, 0.25)   # next season's QB is likelier to still be there than in five years


def _ages(f):
    f["young_elite"] = f["elite"] * max(0.0, 26 - f["age"])
    return f


def _ahead(f, k):
    """Inputs for the season k years ahead: his age then, and how far out it is."""
    x = dict(f)
    x["age"] = f["age"] + k - 1
    for h in HINGES:
        x[f"over{h}"] = max(0.0, x["age"] - h)
    x["ahead"] = k
    x["ahead_ppg"] = k * f["ppg"]
    x["ahead_peak"] = k * f["peak"]
    x["ahead_elite"] = k * f["young_elite"]
    return x


def qb_factor(pos, qb):
    return 1 + QB_EFFECT.get(pos, 0.0) * qb


def season_lines(index) -> dict:
    """{pid: {season: line}} with per-game production, shares, availability and the QB quality he had."""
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
            qn = 0
            for r in rows:
                tt = index.team_tot.get((s, r[C["week"]], r[C["team"]]), {})
                snaps = _f(r, "tm_off_snp")
                agg["pts"] += r[C["pts"]]
                agg["snap"] += _f(r, "off_snp") / snaps if snaps else 0
                agg["tgt_sh"] += _f(r, "rec_tgt") / tt["rec_tgt"] if tt.get("rec_tgt") else 0
                agg["rush_sh"] += _f(r, "rush_att") / tt["rush_att"] if tt.get("rush_att") else 0
                agg["pass_att"] += _f(r, "pass_att")
                q = index.game_qb(s, r[C["week"]], r[C["team"]])
                if q is not None:
                    agg["qb"] += q
                    qn += 1
            qb = agg["qb"] / qn if qn else 0.0
            # Points per game as if with an average QB.
            out[pid][s] = {"gp": n, "ppg": agg["pts"] / n / qb_factor(pos, qb), "snap": agg["snap"] / n, "tgt_sh": agg["tgt_sh"] / n,
                           "rush_sh": agg["rush_sh"] / n, "pass_att": agg["pass_att"] / n,
                           "qb": qb, "team": rows[-1][C["team"]]}
    return out


def elite_lines(index, lines) -> dict:
    """{(pos, season): points per game of the position's 12th-best player (6th for TE)}, the bar for 'elite'."""
    out = {}
    by = defaultdict(list)
    for pid, L in lines.items():
        for s, l in L.items():
            if l["gp"] >= 6:
                by[(index.pos_of.get(pid), s)].append(l["ppg"])
    for k, v in by.items():
        v.sort(reverse=True)
        n = 6 if k[0] == "TE" else 12
        out[k] = v[min(n, len(v)) - 1] if v else 10.0
    return out


def state(index, lines, bars, pid, s, team_games: int, years_exp, on: date):
    """Feature dict at the end of (or partway through) season s."""
    L = lines[pid]
    pos = index.pos_of.get(pid)
    cur = L[s]
    prev = L.get(s - 1)
    first = min(L)
    avail = min(1.0, cur["gp"] / team_games)
    hist = [min(1.0, L[y]["gp"] / (weeks_in(y) - 1)) if y in L else 0.0 for y in range(max(first, s - 2), s)]
    avail3 = (sum(hist) + avail) / (len(hist) + 1)
    recent = [L[y]["ppg"] for y in range(s - 2, s + 1) if y in L and L[y]["gp"] >= 6] or [cur["ppg"]]
    age = index.age(pid, on)
    bar = bars.get((pos, s)) or bars.get((pos, s - 1)) or 15.0
    f = {"ppg": cur["ppg"], "ppg_prev": prev["ppg"] if prev and prev["gp"] >= 4 else cur["ppg"], "peak": max(recent),
         "elite": max(0.0, max(recent) / bar - 0.8),   # 0 below 80% of the elite bar, 0.2 at it, more above
         "snap": cur["snap"], "tgt_sh": cur["tgt_sh"], "rush_sh": cur["rush_sh"], "pass_att": cur["pass_att"],
         "age": age if age is not None else 26.5,
         "exp": years_exp if years_exp is not None else s - first, "avail": avail, "avail3": avail3, "qb": cur["qb"]}
    return _ages(f)


def vec(f):
    return [f[k] for k in FEATURES]


def train(index, lines, meta_exp: dict, last_season: int):
    """Per position: one model for points per game and one for share of games played, 1 to HORIZONS seasons later."""
    bars = elite_lines(index, lines)
    models = {"bars": bars}
    for pos in SKILL:
        xs, py, pw, gy = [], [], [], []
        for pid, L in lines.items():
            if index.pos_of.get(pid) != pos:
                continue
            for s, cur in L.items():
                if cur["gp"] < 4 or s >= last_season:
                    continue
                exp_now = meta_exp.get(pid)
                exp = exp_now - (last_season - s) if isinstance(exp_now, int) else None
                f = state(index, lines, bars, pid, s, weeks_in(s) - 1, exp, date(s + 1, 9, 1))
                for k in range(1, HORIZONS + 1):
                    if s + k > last_season:
                        break
                    nxt = L.get(s + k)
                    xs.append(vec(_ahead(f, k)))
                    gy.append(min(1.0, nxt["gp"] / (weeks_in(s + k) - 1)) if nxt else 0.0)
                    py.append(nxt["ppg"] if nxt and nxt["gp"] >= 6 else None)
                    pw.append(nxt["gp"] if nxt else 0)
        keep = [i for i, y in enumerate(py) if y is not None]
        models[pos] = {"ppg": Ridge(2.0).fit([xs[i] for i in keep], [py[i] for i in keep], [pw[i] for i in keep]),
                       "games": Ridge(2.0).fit(xs, gy), "n": len(xs)}
    return models


def project(models, pos, f: dict, qb_next: float | None = None) -> list:
    """[(season offset, ppg, games share)] for the next YEARS seasons. qb_next: the quality of the QB he's expected to
    have next season (None: an average QB); later seasons fade toward average, since QBs change."""
    m = models[pos]
    out = []
    for k in range(1, YEARS + 1):
        v = vec(_ahead(f, k))
        qb = QB_FADE[k - 1] * (qb_next or 0.0)
        out.append((k, max(0.0, m["ppg"].predict(v)) * qb_factor(pos, qb), min(1.0, max(0.0, m["games"].predict(v)))))
    return out


def value(path: list, games_per_season: int = 17) -> float:
    return sum(DISCOUNT ** (k - 1) * games_per_season * g * ppg for k, ppg, g in path)
