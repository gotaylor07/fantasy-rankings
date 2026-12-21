"""Synthetic data so the pipeline and site can be exercised without network access.

Names are deliberately fake ("Demo RB 07") so nobody mistakes this for real rankings.
"""
from __future__ import annotations

import random

from datetime import timedelta

from .aggregate import LIMITS, kickoff

POOL = {"QB": 44, "RB": 84, "WR": 110, "TE": 44}
# Kickers and defenses: ranked for the week and rest of season only, like the live boards.
KD_POOL = {"K": 16, "DEF": 12}

DEMO_SOURCES = {
    "week": ["FantasyPros"],
    "ros": ["FantasyPros", "FantasyCalc"],
    "dynasty": ["FantasyCalc", "FantasyPros"],
}

RANK_BASED = {"FantasyPros"}


def generate(seed: int = 7) -> dict:
    rng = random.Random(seed)
    out: dict = {}
    for kind, sources in DEMO_SOURCES.items():
        out[kind] = {}
        for source in sources:
            rows = []
            pool = POOL if kind == "dynasty" else dict(POOL, **KD_POOL)
            for pos, count in pool.items():
                scored = []
                for i in range(1, count + 1):
                    if rng.random() < 0.06:  # source doesn't list this player
                        continue
                    strength = 320 / (i + 4)
                    noisy = strength * rng.uniform(0.75, 1.25)
                    scored.append((i, noisy))
                scored.sort(key=lambda t: -t[1])
                for rank, (i, noisy) in enumerate(scored, 1):
                    if pos == "DEF":
                        row = {"name": f"Demo T{i:02d} D/ST", "pos": pos, "team": f"T{i:02d}"}
                    else:
                        row = {"name": f"Demo {pos} {i:02d}", "pos": pos, "team": f"T{(i % 12) + 1:02d}"}
                    if source in RANK_BASED:
                        row["rank"] = rank
                    else:
                        row["score"] = round(noisy, 2)
                    rows.append(row)
            out[kind][source] = rows
    return out


assert all(LIMITS[p] <= POOL[p] for p in POOL)


# --------------------------------------------------------------------------
# Player game logs / projections and a demo league for the "My league" tab
# --------------------------------------------------------------------------

DEMO_TEAMS = [f"T{i:02d}" for i in range(1, 13)]
LAST_WEEK = 18


def _demo_line(rng: random.Random, pos: str, pts: float) -> dict:
    """Plausible-looking box score for a given point total."""
    z = {f: 0 for f in ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int",
                        "rush_att", "rush_yd", "rush_td", "rec_tgt", "rec", "rec_yd", "rec_td")}
    if pos == "QB":
        z.update(pass_att=rng.randint(26, 42), pass_td=int(pts // 7), pass_int=rng.randint(0, 2),
                 rush_att=rng.randint(1, 8), rush_yd=rng.randint(0, 45))
        z.update(pass_cmp=int(z["pass_att"] * rng.uniform(0.58, 0.72)), pass_yd=int(pts * 12))
    elif pos == "RB":
        z.update(rush_att=rng.randint(8, 24), rush_yd=int(pts * 4), rush_td=int(pts // 14),
                 rec_tgt=rng.randint(1, 7))
        z.update(rec=max(0, z["rec_tgt"] - rng.randint(0, 2)), rec_yd=rng.randint(0, 40))
    elif pos in ("WR", "TE"):
        z.update(rec_tgt=max(1, int(pts / 2.2) + rng.randint(-1, 2)), rec_td=int(pts // 13))
        z.update(rec=max(0, z["rec_tgt"] - rng.randint(0, 3)), rec_yd=int(pts * 5))
    return z


def players(week: int, seed: int = 11) -> dict:
    """Same shape as rankings.players.build(), for the demo players."""
    from .players import LOG_FIELDS, player_key

    rng = random.Random(seed)
    byes = {t: 5 + i for i, t in enumerate(DEMO_TEAMS)}
    pool = dict(POOL, **KD_POOL)
    base = {"QB": 24, "RB": 20, "WR": 19, "TE": 14, "K": 9, "DEF": 8}
    out: dict = {}
    for pos, count in pool.items():
        for i in range(1, count + 1):
            team = DEMO_TEAMS[i - 1] if pos == "DEF" else f"T{(i % 12) + 1:02d}"
            sid = team if pos == "DEF" else f"demo-{pos}-{i:02d}"
            name = f"Demo {team} D/ST" if pos == "DEF" else f"Demo {pos} {i:02d}"
            mean = base[pos] * (1.15 - 0.85 * (i - 1) / count)
            log = []
            for w in range(1, week):
                if byes[team] == w or rng.random() < 0.05:
                    continue
                pts = round(max(0.0, rng.gauss(mean, mean * 0.4)), 1)
                snap = None if pos in ("K", "DEF") else int(min(100, max(20, rng.gauss(85 - i, 10))))
                line = _demo_line(rng, pos, pts)
                log.append([w, rng.choice([t for t in DEMO_TEAMS if t != team]), pts, snap]
                           + [line[f] for f in LOG_FIELDS])
            proj = {str(w): round(mean * rng.uniform(0.85, 1.15), 1)
                    for w in range(week, LAST_WEEK + 1) if byes[team] != w}
            injury = rng.choice(["Questionable", "Out", "IR"]) if rng.random() < 0.06 else None
            out[sid] = {"n": name, "p": pos, "t": team, "i": injury, "proj": proj, "log": log}
            if injury:
                back = {"Questionable": 0, "Out": 7, "IR": 35}[injury]
                out[sid]["inj"] = {"s": injury, "ret": f"2026-11-{min(28, 1 + back):02d}" if back < 30 else "2026-12-06",
                                   "type": rng.choice(["Hamstring", "Ankle", "Knee"]), "upd": "2026-10-28",
                                   "note": "Demo note: limited participant at practice Wednesday." if injury == "Questionable" else "",
                                   "play": rng.choice([55, 70, 85]) if injury == "Questionable" else 0}
            if pos != "DEF":
                out[sid]["b"] = {"bd": f"{rng.randint(1990, 2003)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                                 "ht": str(rng.randint(68, 78)), "wt": str(rng.randint(180, 250)),
                                 "col": "Demo State", "exp": rng.randint(0, 9), "num": rng.randint(1, 99)}
            owned = round(max(0.0, min(100.0, 105 - 2.2 * i + rng.uniform(-8, 8))), 1)
            out[sid]["own"] = [owned, round(owned * rng.uniform(0.3, 0.95), 1)]
    games: dict = {}
    for w in range(week, LAST_WEEK + 1):
        teams = [t for t in DEMO_TEAMS if byes[t] != w]
        rng.shuffle(teams)
        for a, b in zip(teams[::2], teams[1::2]):
            games.setdefault(a, {})[str(w)] = [b, None]
            games.setdefault(b, {})[str(w)] = [a, None]
    return {
        "games": games,
        "fields": LOG_FIELDS,
        "players": out,
        "keys": {player_key(p["n"], p["p"]): sid for sid, p in out.items()},
        "espn_ids": {},
        "byes": byes,
        "failed": [],
    }


def week_ranks(player_data: dict, week: int, seed: int = 17) -> dict:
    """Made-up rankings going into each week, drifting towards how good each player is (weekly.football's shape)."""
    rng = random.Random(seed)
    P, byes = player_data["players"], player_data["byes"]
    form = {sid: rng.uniform(0.5, 1.5) for sid in P}
    out: dict = {}
    for w in range(1, week + 1):
        by: dict = {}
        for sid, p in P.items():
            form[sid] += (1 - form[sid]) * 0.15 + rng.uniform(-0.1, 0.1)
            if byes.get(p["t"]) != w:
                pts = [g[2] for g in p["log"]] or [0]
                by.setdefault(p["p"], []).append((-form[sid] * sum(pts) / len(pts), sid))
        out[str(w)] = {pos: [sid for _, sid in sorted(rows)] for pos, rows in by.items()}
    return out


def league(player_data: dict, week: int, season: int, seed: int = 5) -> dict:
    """A 10-team demo league in the shape of Sleeper's API responses."""
    rng = random.Random(seed)
    P = player_data["players"]
    n_teams, reg_weeks = 10, 14
    slots = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"] + ["BN"] * 6

    def avg_proj(sid):
        proj = P[sid]["proj"].values()
        return sum(proj) / max(1, len(proj))

    by_pos = {pos: sorted([s for s, p in P.items() if p["p"] == pos], key=lambda s: -avg_proj(s))
              for pos in ("QB", "RB", "WR", "TE", "K", "DEF")}
    need = {"QB": 2, "RB": 5, "WR": 5, "TE": 1, "K": 1, "DEF": 1}
    rosters = [[] for _ in range(n_teams)]
    for pos, k in need.items():
        for r in range(k):
            order = range(n_teams) if r % 2 == 0 else reversed(range(n_teams))
            for t in order:
                if by_pos[pos]:
                    rosters[t].append(by_pos[pos].pop(rng.randrange(min(3, len(by_pos[pos])))))

    def starters_for(roster):
        """A plausible but not always optimal lineup, so the suggestions have something to fix."""
        picks, left = [], list(roster)
        for slot in slots:
            if slot == "BN":
                continue
            ok = [s for s in left if P[s]["p"] in ({"RB", "WR", "TE"} if slot == "FLEX" else {slot})]
            ok.sort(key=lambda s: -(avg_proj(s) * rng.uniform(0.8, 1.2)))
            if ok:
                picks.append(ok[0])
                left.remove(ok[0])
        return picks

    names = ["Gridiron Gurus", "Waiver Wire Warriors", "Fourth and Long", "End Zone Elite",
             "Blitz Brigade", "Hail Mary Heroes", "Red Zone Rebels", "Pocket Passers",
             "Turf Toes", "Two Point Conversion"]
    users = [{"user_id": f"u{i}", "display_name": "you" if i == 0 else f"manager{i}",
              "metadata": {"team_name": names[i]}} for i in range(n_teams)]
    roster_objs = [{"roster_id": i + 1, "owner_id": f"u{i}", "players": r, "starters": starters_for(r),
                    "settings": {}} for i, r in enumerate(rosters)]

    # Round-robin schedule; completed weeks scored from the demo game logs, with Sleeper's per-player detail.
    teams = list(range(1, n_teams + 1))
    matchups = {}
    game_pts = lambda sid, w: next((g[2] for g in P[sid]["log"] if g[0] == w), 0)
    for w in range(1, reg_weeks + 1):
        rot = teams[:1] + teams[1:][(w - 1) % (n_teams - 1):] + teams[1:][: (w - 1) % (n_teams - 1)]
        pairs = [(rot[i], rot[-1 - i]) for i in range(n_teams // 2)]
        week_rows = []
        for mid, (a, b) in enumerate(pairs, 1):
            for rid in (a, b):
                row = {"roster_id": rid, "matchup_id": mid, "points": 0.0}
                if w < week:
                    ro = roster_objs[rid - 1]
                    starters = starters_for(ro["players"])
                    row["starters"] = starters
                    row["players"] = list(ro["players"])
                    row["players_points"] = {sid: game_pts(sid, w) for sid in ro["players"]}
                    row["points"] = round(sum(row["players_points"][s] for s in starters), 2)
                week_rows.append(row)
        matchups[str(w)] = week_rows

    # From Week 15: a four-team bracket in Sleeper's shape (winners_bracket), and a consolation game for everyone else.
    bracket = None
    if week > reg_weeks:
        table = {rid: [0, 0.0] for rid in teams}
        for w in range(1, reg_weeks + 1):
            for mid in range(1, n_teams // 2 + 1):
                a, b = [r for r in matchups[str(w)] if r["matchup_id"] == mid]
                for x, y in ((a, b), (b, a)):
                    table[x["roster_id"]][0] += x["points"] > y["points"]
                    table[x["roster_id"]][1] += x["points"]
        order = sorted(teams, key=lambda t: table[t], reverse=True)
        bracket = [
            {"r": 1, "m": 1, "t1": order[0], "t2": order[3], "w": None, "l": None},
            {"r": 1, "m": 2, "t1": order[1], "t2": order[2], "w": None, "l": None},
            {"r": 2, "m": 3, "t1": None, "t2": None, "t1_from": {"w": 1}, "t2_from": {"w": 2}, "w": None, "l": None, "p": 1},
            {"r": 2, "m": 4, "t1": None, "t2": None, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "w": None, "l": None, "p": 3},
        ]
        pairs = [(order[0], order[3]), (order[1], order[2])]
        for w in range(reg_weeks + 1, min(week, reg_weeks + 2) + 1):
            rows = []
            for mid, pair in enumerate(pairs + [(order[i], order[i + 1]) for i in range(4, n_teams - 1, 2)], 1):
                for rid in pair:
                    ro = roster_objs[rid - 1]
                    pts = {sid: game_pts(sid, w) for sid in ro["players"]} if w < week else {}
                    rows.append({"roster_id": rid, "matchup_id": mid, "starters": ro["starters"], "players": list(ro["players"]),
                                 "players_points": pts, "points": round(sum(pts.get(s, 0) for s in ro["starters"]), 2)})
            matchups[str(w)] = rows
            if w < week:
                score = {r["roster_id"]: r["points"] for r in rows}
                for g, (a, b) in zip(bracket if w == reg_weeks + 1 else bracket[2:], pairs):
                    g["w"], g["l"] = (a, b) if score[a] >= score[b] else (b, a)
                pairs = [(bracket[0]["w"], bracket[1]["w"]), (bracket[0]["l"], bracket[1]["l"])]
                for g, (a, b) in zip(bracket[2:], pairs):
                    g["t1"], g["t2"] = a, b

    # A snake draft that produced these rosters: each team's players in order of projection, one per round.
    draft = []
    for r in range(max(len(x) for x in rosters)):
        order = range(n_teams) if r % 2 == 0 else reversed(range(n_teams))
        for k, t in enumerate(order):
            ranked = sorted(rosters[t], key=lambda s: -avg_proj(s))
            if r < len(ranked):
                sid = ranked[r]
                draft.append({"round": r + 1, "pick_no": r * n_teams + k + 1, "draft_slot": t + 1, "roster_id": t + 1,
                              "player_id": sid, "metadata": {"position": P[sid]["p"]}})
    # Two trades in Sleeper's transaction shape (adds: who received each player; drops: who gave him up).
    def nth(t, pos, i):
        got = [s for s in sorted(rosters[t], key=lambda s: -avg_proj(s)) if P[s]["p"] == pos]
        return got[min(i, len(got) - 1)]
    start = kickoff(season)
    stamp = lambda w, days: int(1000 * (start.toordinal() - 719163 + 7 * (w - 1) + days) * 86400)
    trades = []
    for leg, a, b, pa, pb, pick in ((4, 0, 2, ("WR", 2), ("RB", 1), None), (8, 3, 6, ("RB", 0), ("WR", 1), {"season": str(season + 1), "round": 2, "roster_id": 7, "previous_owner_id": 7, "owner_id": 4})):
        x, y = nth(a, *pa), nth(b, *pb)
        trades.append({"type": "trade", "status": "complete", "leg": leg, "created": stamp(leg, -2), "roster_ids": [a + 1, b + 1],
                       "adds": {x: b + 1, y: a + 1}, "drops": {x: a + 1, y: b + 1}, "draft_picks": [pick] if pick else []})
    # A waiver pickup and a free-agent add (players already on those rosters, so the demo's lineups count them).
    for leg, t, pos, i in ((3, 0, "WR", 3), (6, 4, "RB", 3)):
        x = nth(t, pos, i)
        trades.append({"type": "waiver" if leg == 3 else "free_agent", "status": "complete", "leg": leg, "created": stamp(leg, -1),
                       "roster_ids": [t + 1], "adds": {x: t + 1}, "drops": None, "draft_picks": []})
    # Kickoff times for the demo teams: Thursday night, the Sunday windows and Monday night.
    nfl = sorted({p["t"] for p in P.values() if p.get("t")})
    slots_et = [(0, "20:15"), (3, "13:00"), (3, "13:00"), (3, "13:00"), (3, "16:25"), (3, "16:25"), (3, "20:20"), (4, "20:15")]
    kickoffs = {}
    for w in range(1, reg_weeks + 1):
        day0 = start + timedelta(days=7 * (w - 1))
        kickoffs[str(w)] = {}
        for i, t in enumerate(nfl):
            dd, hm = slots_et[(i + w) % len(slots_et)]
            kickoffs[str(w)][t] = f"{(day0 + timedelta(days=dd)).isoformat()}T{hm}:00-05:00"

    return {
        "league": {"league_id": "demo", "name": "Demo League", "season": "demo", "total_rosters": n_teams,
                   "roster_positions": slots,
                   "settings": {"playoff_week_start": reg_weeks + 1, "playoff_teams": 4, "start_week": 1, "type": 2, "draft_rounds": 4}},
        "users": users,
        "rosters": roster_objs,
        "matchups": matchups,
        "bracket": bracket,
        # Sleeper's traded_picks shape: roster_id is the original team, owner_id who has the pick now.
        "traded": [{"season": str(season + 1), "round": 1, "roster_id": 4, "owner_id": 1},
                   {"season": str(season + 2), "round": 2, "roster_id": 1, "owner_id": 3}],
        "me": "u0",
        "draft": draft,
        "transactions": trades,
        "kickoffs": kickoffs,
    }


def history(player_data: dict, season: int, seed: int = 13) -> dict:
    """Past seasons for the demo players, same shape as rankings.history.build()."""
    from .players import LOG_FIELDS

    rng = random.Random(seed)
    seasons: dict = {}
    for sid, p in player_data["players"].items():
        years = (p.get("b") or {}).get("exp", rng.randint(0, 6))
        for y in range(season - years, season):
            games = []
            for w in range(1, 18):
                if rng.random() < 0.12:
                    continue
                pts = round(max(0.0, rng.gauss(12, 6)), 1)
                line = _demo_line(rng, p["p"], pts)
                snap = None if p["p"] in ("K", "DEF") else rng.randint(40, 95)
                games.append([w, rng.choice(DEMO_TEAMS), pts, snap] + [line[f] for f in LOG_FIELDS])
            seasons.setdefault(sid, {})[str(y)] = {"log": games, "rank": f"{p['p']}{rng.randint(1, 60)}"}
    return {"fields": LOG_FIELDS, "seasons": seasons, "failed": []}
