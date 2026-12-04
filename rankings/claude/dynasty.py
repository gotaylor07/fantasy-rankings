"""Dynasty value: expected full-PPR points over the next five seasons.

Learned from every player-season since 2012: what players actually scored one, two, three and
four seasons later, given what they looked like at the time, plus each position's age curve:
how scoring rises into and falls out of a player's prime, measured from the same history (QBs
plateau from about 24 to 33, TEs climb the most into a peak around 25-26, WRs peak about 23-27,
RBs about 23-24). One model covers all those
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

import math
from collections import defaultdict
from datetime import date

from .db import weeks_in
from .features import C, SKILL, _f
from .model import Ridge

YEARS = 5
HORIZONS = 4
DISCOUNT = 0.85
HINGES = (24, 26, 29, 32, 35)   # the age effect on games played can bend at each of these, learned per position
FEATURES = ["ppg", "ppg_prev", "peak", "elite", "young_elite", "snap", "tgt_sh", "rush_sh", "pass_att",
            "exp", "avail", "avail3", "ahead", "ahead_ppg", "ahead_peak", "ahead_elite", "age", "starts", "ahead_starts",
            "snap_late", "touch_late", "role_ppg"] + \
           [f"over{h}" for h in HINGES]
# starts: for QBs, the share of his team's games he started. Games played alone can't tell an injured starter from a
# benched backup; with this the games model learns that starters keep starting (2017-2021 test: QB 0.264 -> 0.267).
# Points per game: the position's age curve (age_curves) gives the change it expects between his age now and his age
# that season, alone and times his current level, and the model learns from history how much of that change players
# like him really followed (a young TE already producing grows less than the average young TE). Plain age terms stay
# in as well: tested on 2017-2021 starting points, curve + age terms ranked four-season points best at every position
# (0.433 overall, vs 0.425 with age terms alone and 0.405 with the curve alone).
PPG_FEATURES = ["ppg", "ppg_prev", "peak", "elite", "snap", "tgt_sh", "rush_sh", "pass_att", "exp", "avail", "avail3",
                "ahead", "ahead_ppg", "ahead_peak", "aging", "ppg_x_aging", "peak_x_aging", "elite_x_aging",
                "snap_late", "touch_late", "pts_late", "role_ppg",
                "young_elite", "ahead_elite", "age"] + [f"over{h}" for h in HINGES]
CURVE_AGES = (21, 37)        # ages the curve is measured over; outside them the nearest year's change carries on
CURVE_MIN_GAMES = 40         # an age needs this many player-games of evidence (weighted) before its own change is used
CURVE_LEVEL = {"QB": 12, "RB": 8, "WR": 8, "TE": 6}   # players count toward the curve if they scored this much in either year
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
    x["ahead_starts"] = k * f["starts"]
    return x


def qb_factor(pos, qb):
    return 1 + QB_EFFECT.get(pos, 0.0) * qb


def age_curves(index, lines, last_season: int) -> dict:
    """{pos: {age: log level}}: how each position's scoring rises and falls with age, from history.

    The "delta method": for every player with 8+ games in two straight seasons (through last_season), the change in
    points per game from one season to the next, by his age in the first, weighted by games. Changes are taken as
    logs so a rise and an equal fall cancel, smoothed with the neighbouring ages, and chained into a curve. Since
    2012 it puts the peak around 23-24 for RBs, 23-27 for WRs, 25-26 for TEs (who climb the most into it) and a
    long plateau from about 24 to 33 for QBs.
    """
    out = {}
    for pos in SKILL:
        d = defaultdict(lambda: [0.0, 0.0])
        for pid, L in lines.items():
            if index.pos_of.get(pid) != pos:
                continue
            for s, x in L.items():
                n = L.get(s + 1)
                if not n or s + 1 > last_season or x["gp"] < 8 or n["gp"] < 8 or max(x["ppg"], n["ppg"]) < CURVE_LEVEL[pos]:
                    continue
                a = index.age(pid, date(s, 9, 1))
                if a is None:
                    continue
                a = min(max(int(a), CURVE_AGES[0]), CURVE_AGES[1])
                w = 2 / (1 / x["gp"] + 1 / n["gp"])
                d[a][0] += w * math.log((n["ppg"] + 1) / (x["ppg"] + 1))
                d[a][1] += w
        ages = range(CURVE_AGES[0], CURVE_AGES[1] + 1)
        raw = {a: d[a][0] / d[a][1] for a in ages if d[a][1] >= CURVE_MIN_GAMES}
        if not raw:
            continue
        # Smooth: each age's change is the weighted average of it and its neighbours.
        smooth = {}
        for a in raw:
            num = sum(d[b][0] * (2 if b == a else 1) for b in (a - 1, a, a + 1) if b in raw)
            den = sum(d[b][1] * (2 if b == a else 1) for b in (a - 1, a, a + 1) if b in raw)
            smooth[a] = num / den
        lo, hi = min(smooth), max(smooth)
        level, curve = 0.0, {}
        for a in range(18, 46):
            curve[a] = level
            change = smooth.get(min(max(a, lo), hi))
            if a > hi and a >= 30:
                change = min(change, 0.0)   # past the evidence, an older player never starts improving again
            level += change
        out[pos] = curve
    return out


def curve_change(curves, pos, age_from: float, age_to: float) -> float:
    """Multiplier for scoring between two ages on the position's curve (1.0 if there's no curve)."""
    c = curves.get(pos)
    if not c:
        return 1.0
    def at(a):
        a = min(max(a, 18.0), 45.0)
        i = int(a)
        return c[i] + (c.get(i + 1, c[i]) - c[i]) * (a - i)
    return math.exp(at(age_to) - at(age_from))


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
            # His role at the end of the season (last four games): snap share and share of the team's carries + targets.
            late = rows[-4:]
            def share(r, mine, team_keys):
                tt = index.team_tot.get((s, r[C["week"]], r[C["team"]]), {})
                tot = sum(tt.get(k, 0) for k in team_keys)
                return sum(_f(r, k) for k in mine) / tot if tot else 0.0
            snap_late = sum(_f(r, "off_snp") / _f(r, "tm_off_snp") if _f(r, "tm_off_snp") else 0 for r in late) / len(late)
            touch_late = sum(share(r, ("rush_att", "rec_tgt"), ("rush_att", "rec_tgt")) for r in late) / len(late)
            pts_late = sum(r[C["pts"]] for r in late) / len(late)
            # Points per game as if with an average QB.
            out[pid][s] = {"gp": n, "ppg": agg["pts"] / n / qb_factor(pos, qb), "snap": agg["snap"] / n, "tgt_sh": agg["tgt_sh"] / n,
                           "rush_sh": agg["rush_sh"] / n, "pass_att": agg["pass_att"] / n,
                           "qb": qb, "team": rows[-1][C["team"]],
                           "snap_late": snap_late, "touch_late": touch_late, "pts_late": pts_late / qb_factor(pos, qb)}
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
    # Running backs' current role: snap share and share of team touches over his last four games, and what he'd score
    # in that role at his efficiency (points per full share of snaps). Committees shift and a backup who filled in for
    # a hurt starter loses the job when the starter is back. 2017-2021 test: RB 0.510 -> 0.522; it made the other
    # positions worse, so it's for RBs only.
    rb = pos == "RB"
    f["snap_late"] = cur["snap_late"] if rb else 0.0
    f["touch_late"] = cur["touch_late"] if rb else 0.0
    f["pts_late"] = cur["pts_late"] if rb else 0.0
    eff = cur["ppg"] / cur["snap"] if cur["snap"] > 0.05 else cur["ppg"]   # points per full share of snaps
    f["role_ppg"] = min(40.0, eff * cur["snap_late"]) if rb else 0.0        # what he'd score in his current role
    tg = [g for g in index.team_games.get(cur["team"], []) if g[0] == s]
    f["starts"] = (sum(1 for (a, w) in tg if index.starter.get((a, w, cur["team"])) == pid) / len(tg)) if tg and pos == "QB" else 0.0
    return _ages(f)


def _aging(x, curves, pos, f, k):
    """Add the age curve's expected change from this season (his age now) to k seasons on, as model inputs."""
    a = curve_change(curves, pos, f["age"] - 1, f["age"] + k - 1) - 1   # 0 = no change, +0.2 = 20% better
    x["aging"] = a
    x["ppg_x_aging"] = f["ppg"] * a
    x["peak_x_aging"] = f["peak"] * a
    x["elite_x_aging"] = f["elite"] * a
    return x


def vec(f, names=FEATURES):
    return [f[k] for k in names]


def train(index, lines, meta_exp: dict, last_season: int):
    """Per position: one model for points per game and one for share of games played, 1 to HORIZONS seasons later."""
    bars = elite_lines(index, lines)
    curves = age_curves(index, lines, last_season)
    models = {"bars": bars, "curves": curves}
    for pos in SKILL:
        xs, px, py, pw, gy = [], [], [], [], []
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
                    x = _ahead(f, k)
                    _aging(x, curves, pos, f, k)
                    xs.append(vec(x))
                    px.append(vec(x, PPG_FEATURES))
                    gy.append(min(1.0, nxt["gp"] / (weeks_in(s + k) - 1)) if nxt else 0.0)
                    py.append(nxt["ppg"] if nxt and nxt["gp"] >= 6 else None)
                    pw.append(nxt["gp"] if nxt else 0)
        keep = [i for i, y in enumerate(py) if y is not None]
        models[pos] = {"ppg": Ridge(2.0).fit([px[i] for i in keep], [py[i] for i in keep], [pw[i] for i in keep]),
                       "games": Ridge(2.0).fit(xs, gy), "n": len(xs)}
    return models


def project(models, pos, f: dict, qb_next: float | None = None) -> list:
    """[(season offset, ppg, games share)] for the next YEARS seasons. qb_next: the quality of the QB he's expected to
    have next season (None: an average QB); later seasons fade toward average, since QBs change."""
    m = models[pos]
    out = []
    for k in range(1, YEARS + 1):
        x = _aging(_ahead(f, k), models.get("curves", {}), pos, f, k)
        qb = QB_FADE[k - 1] * (qb_next or 0.0)
        ppg = max(0.0, m["ppg"].predict(vec(x, PPG_FEATURES))) * qb_factor(pos, qb)
        out.append((k, ppg, min(1.0, max(0.0, m["games"].predict(vec(x))))))
    return out


# Star premium: a valuation choice, not a prediction (it can't be backtested, and tests showed the data doesn't support
# boosting players' projections). Dynasty managers pay extra for players who have shown elite seasons and still have
# their prime ahead, because top-tier weeks win titles; this adds that on top of projected points.
STAR_PREMIUM = 0.20   # +20% for a star: a top-3 season at his position (points per game, QB effect removed) in the last three
STAR_TOP = 3
# How many more top-5 seasons stars have had, by age at their top-3 season (2012-2022): about 1.3-2.2 in the next five
# at 28 or younger, then far fewer (QBs 32+: 1.2, vs 2.2 for 25 and under). So the premium is full through 28 and
# fades to nothing by 32, at every position: dynasty value should lean to young stars.
PRIME_END = {"QB": 28, "RB": 28, "WR": 28, "TE": 28}
STAR_FADE = 4         # the premium shrinks to nothing over this many years past 28


def season_ranks(index, lines, seasons) -> dict:
    """{(pid, season): rank at his position by points per game}: 8+ games, or 6+ for the season in progress."""
    out = {}
    current = max(seasons)
    for s in seasons:
        by = defaultdict(list)
        for pid, L in lines.items():
            x = L.get(s)
            if x and x["gp"] >= (6 if s == current else 8):
                by[index.pos_of.get(pid)].append((x["ppg"], pid))
        for pos, v in by.items():
            for i, (_, pid) in enumerate(sorted(v, reverse=True), 1):
                out[(pid, s)] = i
    return out


# Rising stars: young first-round picks who have already played at a high level (a top-8 season, top 5 at TE, in the
# last three) but haven't had a top-3 season yet. Same premium as a star: dynasty managers pay for proven young talent
# at premium draft capital, and the user wants players like Caleb Williams and Jayden Daniels valued that way.
RISING_TOP = {"QB": 8, "RB": 8, "WR": 8, "TE": 5}
RISING_PICK = 32       # first round
RISING_MAX_AGE = 26.0  # his age at the start of this season
RISING_STEADY = 12     # ...and his last two ranked seasons must average this rank or better: proven, not one hot year


def rising_premium(pos: str, f: dict, best_rank, pick, recent_ranks=None) -> float:
    """Share added for a rising star (0 if he isn't one, or is already a star). recent_ranks: his ranks in his two most
    recent seasons with enough games to be ranked (an injury-shortened season is skipped, not held against him)."""
    if best_rank is None or best_rank <= STAR_TOP or best_rank > RISING_TOP[pos] or not pick or pick > RISING_PICK:
        return 0.0
    if recent_ranks and sum(recent_ranks) / len(recent_ranks) > RISING_STEADY:
        return 0.0
    if f["age"] - 1 > RISING_MAX_AGE:   # f["age"] is his age at the start of next season
        return 0.0
    return STAR_PREMIUM


# Injuries. A single injury-shortened season (under 75% of his team's games) in the last three isn't held against a
# player: his projected games come from his healthy seasons. A player who missed that much in two or more of the last
# three is injury-prone, and his history stands. A valuation choice the user asked for: in the 2017-2021 backtest,
# players returning from one big injury did play fewer games than projected, but one injury doesn't make a player
# injury-prone (e.g. Malik Nabers), and guessing he'll get hurt again shouldn't cut his value.
INJURY_SHARE = 0.75


def injury_history(shares: dict) -> tuple:
    """(kind, healthy share) from {season: share of team games played} for his last three seasons:
    kind is "one-off" (one short season), "prone" (two or more), or None."""
    short = [y for y, v in shares.items() if v < INJURY_SHARE]
    others = [v for y, v in shares.items() if v >= INJURY_SHARE]
    if len(short) == 1 and others:   # needs a healthy season to measure against (not a rookie's partial year)
        return "one-off", sum(others) / len(others)
    if len(short) >= 2:
        return "prone", None
    return None, None


# Win-now value: proven producers who are top 8 (top 5 at TE) in their latest ranked season and in at least two of their
# last three, and are 30 or younger. Fantasy managers pay for players who win them games now and next year, even past
# the age where the curve says decline starts (e.g. James Cook at 27, Christian McCaffrey at 30), and one down year
# between top seasons (CeeDee Lamb's 2025) doesn't undo that. A player who changed teams and is top 3 with his new team
# qualifies on that alone: his seasons in a worse situation elsewhere aren't held against him (Kenneth Walker in KC).
# A valuation choice, not a prediction: in history, RBs with a top-6 season at 26-28 kept 60-82% of their scoring over
# the next three years. It doesn't stack with the star premium (the larger one applies); it fades over age 30-33.
WIN_NOW_TOP = {"QB": 8, "RB": 8, "WR": 8, "TE": 5}
WIN_NOW_PREMIUM = 0.35
WIN_NOW_AGE = 30.0     # full through this age at the start of the season
WIN_NOW_FADE = 3
WIN_NOW_NEW_TEAM = 3   # rank needed with a new team when his earlier ranked seasons were all elsewhere


def win_now_premium(pos: str, f: dict, recent_ranks, new_team: bool = False) -> float:
    """Share added for a proven producer (0 otherwise). recent_ranks: his last three ranked seasons, latest first.
    new_team: his latest ranked season is his first with his current team."""
    top = WIN_NOW_TOP[pos]
    if not recent_ranks or recent_ranks[0] > top:
        return 0.0
    proven = sum(1 for r in recent_ranks[:3] if r <= top) >= 2
    moved = new_team and len(recent_ranks) >= 2 and recent_ranks[0] <= WIN_NOW_NEW_TEAM
    if not (proven or moved):
        return 0.0
    age_now = f["age"] - 1
    fade = 1.0 - min(1.0, max(0.0, age_now - WIN_NOW_AGE) / WIN_NOW_FADE)
    return round(WIN_NOW_PREMIUM * fade, 3)


# Displaced running backs: a back whose snap share over his last four games has fallen well below his share earlier in
# the season while a healthy teammate gets more touches (carries + targets) than him over those games (a fill-in starter
# whose starter is back; snaps can be close in a committee, touches show who leads) is valued as the backup he
# now is: his value shrinks in proportion to the drop, by at most BACKUP_FLOOR. When that teammate missed games and is
# back, build.py compares his role in their last four games together with the games the teammate missed instead, so a
# fill-in drops as soon as the starter returns (Emmett Johnson behind Kenneth Walker). A rule the user asked for.
BACKUP_DROP = 0.8      # late share at most 80% of earlier...
BACKUP_LATE = 0.6      # ...and under 60% of snaps
BACKUP_EARLIER = 0.5   # he had a real role earlier (50%+ of snaps)
BACKUP_FLOOR = 0.6


def backup_factor(earlier: float, late: float, touches: float, teammate_touches: float) -> float:
    """Multiplier on a running back's value (1.0 unless he's been displaced). earlier/late: snap shares;
    touches: his carries + targets per game over the last four games, and the top healthy teammate's."""
    if earlier < BACKUP_EARLIER or late > BACKUP_LATE or late > BACKUP_DROP * earlier or teammate_touches <= touches:
        return 1.0
    return max(BACKUP_FLOOR, late / earlier)


def star_premium(pos: str, f: dict, best_rank) -> float:
    """Share added to a player's dynasty value for being a star with prime years ahead (0 if he isn't one)."""
    if best_rank is None or best_rank > STAR_TOP:
        return 0.0
    age_now = f["age"] - 1            # f["age"] is his age next season
    youth = 1.0 - min(1.0, max(0.0, age_now - PRIME_END[pos]) / STAR_FADE)
    return round(STAR_PREMIUM * youth, 3)


# Draft pedigree. A young player's value blends what players drafted where he was have actually scored in each of their
# first five seasons (draft_curve, learned from every class since 2012) with his own stats-based projection. The draft
# weight shrinks as he plays: PEDIGREE_GAMES / (PEDIGREE_GAMES + his NFL games), so a top pick is valued like one until
# his play says otherwise, as teams use him. Only for drafted players in their first PEDIGREE_YEARS seasons, and only ever
# a lift: a late pick who has outplayed his draft slot keeps the value his play has earned.
# This is partly a valuation choice: backtests found draft position adds little once a player has NFL production.
PEDIGREE_GAMES = 17
PEDIGREE_YEARS = 4


def match_draft(meta: dict, rows: list) -> dict:
    """{sleeper id: (draft season, overall pick)}, matched by NFL id, else by unique name and position."""
    from ..aggregate import norm_name
    by_gsis = {(v.get("gsis_id") or "").strip(): k for k, v in meta.items() if v.get("gsis_id")}
    by_name = defaultdict(list)
    for k, v in meta.items():
        if v.get("position") in SKILL:
            by_name[(norm_name(v.get("full_name") or ""), v["position"])].append(k)
    out = {}
    for season, rnd, pick, gsis, name, pos in rows:
        sid = by_gsis.get(gsis) if gsis else None
        if not sid:
            c = by_name.get((norm_name(name), pos), [])
            sid = c[0] if len(c) == 1 else None
        if sid and pick:
            out[sid] = (season, pick)
    return out


def draft_curve(picks: dict, pos_of: dict, season_points: dict, last_season: int) -> dict:
    """{(pos, year in league): (a, b)} with expected season points = a + b * ln(pick), fitted on every drafted player
    whose year was visible (seasons through last_season; 0 points for a season he didn't play)."""
    out = {}
    for pos in SKILL:
        for k in range(1, 6):
            xs, ys = [], []
            for sid, (season, pick) in picks.items():
                if pos_of.get(sid) != pos or season < 2012 or season + k - 1 > last_season:
                    continue
                xs.append(math.log(pick))
                ys.append(season_points.get((sid, season + k - 1), 0.0))
            if len(xs) < 20:
                continue
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sum((x - mx) ** 2 for x in xs) or 1)
            out[(pos, k)] = (my - b * mx, b)
    return out


def pedigree_path(curve: dict, pos: str, pick: int, year_next: int) -> list:
    """Expected points in each of the next YEARS seasons for a pick, starting at his year_next-th season in the league."""
    out = []
    for j in range(YEARS):
        k = min(year_next + j, 5)
        a, b = curve.get((pos, k), (0.0, 0.0))
        out.append(max(0.0, a + b * math.log(pick)))
    return out


def pedigree_weight(nfl_games: int, years_in: int) -> float:
    """How much the draft-slot expectation counts (0 once he's past his first PEDIGREE_YEARS seasons)."""
    if years_in > PEDIGREE_YEARS:
        return 0.0
    return PEDIGREE_GAMES / (PEDIGREE_GAMES + nfl_games)


# Dynasty value looks past the five projected seasons: seasons 6-8 carry season 5 on along his position's age curve and
# his games-played trend (later seasons counting less, as before). A five-year window cut off most of what makes a
# 25-year-old valuable, his late-20s and early-30s seasons, while costing a 32-year-old little: the user wants young
# good players valued above older ones who score about the same.
TAIL_YEARS = 3


def tail_points(models: dict, pos: str, f: dict, path: list) -> list:
    """Points in each season after the projected ones: season 5 aged along the curve, games following their trend."""
    if not path or len(path) < 2:
        return []
    k5, ppg5, g5 = path[-1]
    g4 = path[-2][2]
    trend = min(1.0, g5 / g4) if g4 > 0 else 0.0
    age5 = f["age"] + k5 - 1                     # his age in the last projected season
    out = []
    for j in range(1, TAIL_YEARS + 1):
        ppg = ppg5 * curve_change(models.get("curves", {}), pos, age5, age5 + j)
        out.append(17 * ppg * g5 * trend ** j)
    return out


def value(path: list, games_per_season: int = 17) -> float:
    return sum(DISCOUNT ** (k - 1) * games_per_season * g * ppg for k, ppg, g in path)
