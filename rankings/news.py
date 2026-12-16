"""Players leaving football: retirements, confirmed or only reported so far.

ESPN's injury report doesn't cover these (a player who announces his retirement can stay "Questionable" for days), so
they're read from the text of ESPN's NFL headlines and the injury report's notes. Two levels:

    Retired   he, his team or the league has said so: out of every board
    Retiring  reports say he appears to be retiring: no points this week or the rest of the season, and only
              RETIRING_KEEP of his dynasty value (a small allowance for a change of heart)

Reading headlines by pattern can go wrong, and a mistake here erases a player, so it is deliberately strict: the
sentence must name the player before (or right after) the retirement wording, and "could", "considering", "after the
season" and denials don't count. A finding is kept in data/player_news.json after the story leaves the headlines,
until newer news says he's back or he plays again. player_status.json in the project folder overrides all of it.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .aggregate import norm_name
from .sources import ESPN_TEAMS, _get

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "player_news.json"
OVERRIDES = ROOT / "player_status.json"
RETIRING_KEEP = 0.1   # a judgement call, not a measured rate
NEWS_URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/news?limit=50"   # about a day of headlines

# Bare "retirement" or "retired" isn't enough: rumors, questions and retired legends fill the headlines too.
RETIRE = re.compile(r"\bretires\b|\b(?:is|are|he's|i'm|i am|was|be) retiring\b|\b(?:has|have|had|officially|abruptly|suddenly) retired\b|\breserve/retired\b"
                    r"|\b(?:announc|confirm|appear|apparent|declar)\w*\b.{0,40}\bretir(?:ement|ing|ed)\b|\b(?:decided|appears|opted|chosen) to retire\b", re.I)
LEAVING = re.compile(r"\b(?:walk|step|walks|steps|walking|stepping|walked|stepped) away from (?:football|the game|the nfl)\b|\bleav(?:es|ing) (?:football|the nfl)\b", re.I)
# Only counts next to signs it's about his career: "closing a chapter" alone can mean a trade.
CHAPTER = re.compile(r"\bclos(?:es|ed|ing) (?:a|the|this|that) chapter\b", re.I)
CAREER = re.compile(r"\bpost(?:s|ed)?\b|social media|instagram|\bfuture\b|\bretir|not expected at", re.I)
# Talk, plans for later, denials, and other things that retire.
NOT_NOW = re.compile(r"\b(?:could|may|might|would|consider\w*|contemplat\w*|mull\w*|weigh\w*|ponder\w*|decision|rumou?rs?|speculat\w*|talks?|questions?|asked|plans?|address\w*|reflect\w*|discuss\w*|hint\w*|if|whether|until|before|nearly|almost)\b"
                     r"|after (?:the|this|next) (?:\d{4} )?season|end of (?:the|this) season|season's end|next (?:year|season|offseason)"
                     r"|\b(?:not|n't|never|no plans?|denie[sd]|deny|former|ex-|un-?retir\w*|out of retirement|jersey|number)\b|n[’']t\b", re.I)
HEDGE = re.compile(r"\b(?:appear\w*|apparent\w*|seem\w*|cryptic|suggest\w*|reportedly|sources?|likely|indicat\w*)\b", re.I)
BACK = re.compile(r"\bun-?retir\w*|out of retirement|\b(?:not|n[’']t) (?:be )?(?:retir\w*|leaving football)|\bdenie[sd]\b.*\bretir|\b(?:rejoin\w*|reinstated|returns? to (?:practice|the team|the field|football)|returned to (?:practice|the team|the field|football))\b", re.I)


def classify(text: str, name: str) -> str | None:
    """"Retired", "Retiring", "Back" or None for one player in one story's text."""
    last = re.sub(r"\s+(?:jr|sr|ii|iii|iv|v)\.?$", "", name.strip(), flags=re.I).split()[-1]
    who = re.compile(rf"\b{re.escape(last)}\b", re.I)
    found = None
    text = re.sub(r"\b(Jr|Sr)\.", r"\1", text)   # not the end of a sentence
    for s in re.split(r"(?<=[.!?;])\s+|\s\|\|\s", text):
        at = who.search(s)
        if not at:
            continue
        if BACK.search(s):
            return "Back"
        hit = RETIRE.search(s) or LEAVING.search(s) or (CHAPTER.search(s) if CAREER.search(s) else None)
        if not hit or NOT_NOW.search(s):
            continue
        # "Irving announces retirement" or "retirement of Bucky Irving", not "with Brown retired, Irving takes over".
        if not (at.start() < hit.start() or re.match(r"\s+(?:of|for|from)\s", s[hit.end():hit.end() + 6])):
            continue
        if CHAPTER.search(s) and not RETIRE.search(s) or HEDGE.search(s):
            found = found or "Retiring"
        else:
            found = "Retired"
    return found


def espn_stories() -> list[dict]:
    """[{athletes: [(espn id, name)], text, head, url, date}] from ESPN's NFL headlines and each team's (which go back further)."""
    articles, ok = {}, 0
    for url in [NEWS_URL] + [f"{NEWS_URL}&team={t}" for t in sorted(ESPN_TEAMS) if t]:
        try:
            for a in _get(url).json().get("articles", []):
                articles[a.get("id")] = a
            ok += 1
        except Exception:   # one team's feed missing isn't worth losing the rest
            continue
    if not ok:
        raise RuntimeError("no ESPN news feed could be read")
    out = []
    for a in articles.values():
        athletes = list(dict.fromkeys((str(c["athleteId"]), c.get("description") or "") for c in a.get("categories") or []
                                      if c.get("type") == "athlete" and c.get("athleteId")))
        head = a.get("headline") or ""
        out.append({"athletes": athletes, "head": head, "text": f"{head} || {a.get('description') or ''}", "source": "ESPN",
                    "url": ((a.get("links") or {}).get("web") or {}).get("href"), "date": a.get("published") or ""})
    return out


def injury_stories(rows: list[dict]) -> list[dict]:
    """The injury report's notes in the same shape."""
    return [{"athletes": [(str(r["espn_id"]), r["name"])], "head": r["note"], "text": f"{r['note']} || {r['detail']}", "source": "ESPN", "url": None,
             "date": r["updated"]} for r in rows if r.get("espn_id")]


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _by_name(keys: dict) -> dict:
    """{normalized name: sid}, leaving out names shared by two players."""
    out = {}
    for key, sid in keys.items():
        out.setdefault(key.split("|")[0], set()).add(sid)
    return {name: next(iter(sids)) for name, sids in out.items() if len(sids) == 1}


def find(stories: list[dict], player_data: dict, stored: dict) -> dict:
    """Update {sid: {status, head, url, source, date}} with these stories, oldest first so the latest word wins."""
    out = dict(stored)
    espn_ids, P = player_data.get("espn_ids", {}), player_data.get("players", {})
    by_name = _by_name(player_data.get("keys", {}))
    for s in sorted(stories, key=lambda s: s["date"]):
        for eid, name in s["athletes"]:
            sid = espn_ids.get(eid) or by_name.get(norm_name(name))   # Sleeper lacks some players' ESPN ids
            if sid not in P:
                continue
            status, old = classify(s["text"], P[sid]["n"]), out.get(sid)
            if not status or (old and s["date"][:10] < old["date"][:10]):
                continue
            if status == "Back":
                out.pop(sid, None)
            elif not (old and (old["status"] == status or old["status"] == "Retired")):   # keep the first story; never downgrade
                out[sid] = {"status": status, "head": s["head"], "url": s["url"], "source": s["source"], "date": s["date"][:10]}
    return out


def _first_game_after(day: str, week: int) -> int:
    """The first week whose game would prove the news wrong. The site's week turns over on Tuesday, so news from Thursday to
    Monday may come after that week's game."""
    return week if date.fromisoformat(day).weekday() in (1, 2) else week + 1


def _played_since(p: dict, n: dict, season: int) -> bool:
    return any(n.get("season") != season or g[0] >= n.get("from", 99) for g in p.get("log") or [])


def attach(player_data: dict, stories: list[dict], season: int, week: int, store: Path = STORE, overrides: Path = OVERRIDES) -> list[str]:
    """Mark players leaving football: status, news for the player card, and no projections. Returns "name: status" lines."""
    P, keys = player_data.get("players", {}), player_data.get("keys", {})
    found = find(stories, player_data, _read(store))
    for n in found.values():
        n.setdefault("season", season)
        n.setdefault("from", _first_game_after(n["date"], week))
    found = {sid: n for sid, n in found.items() if not (sid in P and _played_since(P[sid], n, season))}
    by_name = _by_name(keys)
    manual = _read(overrides)
    for name in manual.get("clear") or []:
        found.pop(by_name.get(norm_name(name)), None)
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    for m in manual.get("set") or []:
        sid = by_name.get(norm_name(m.get("name") or ""))
        if sid and m.get("status") in ("Retired", "Retiring"):
            found[sid] = {"status": m["status"], "head": m.get("note") or "", "url": m.get("url"), "source": m.get("source") or "",
                          "date": m.get("date") or date.today().isoformat()}
    lines = []
    for sid, n in found.items():
        p = P.get(sid)
        if not p:
            continue
        p["i"] = n["status"]
        p["inj"] = {"s": n["status"], "ret": None, "type": None, "note": n["head"], "upd": n["date"], "play": 0}
        p["news"] = {"url": n["url"], "src": n["source"], "keep": RETIRING_KEEP if n["status"] == "Retiring" else 0}
        p["proj"] = {}   # the league tools stop starting him or valuing him for the rest of the season
        lines.append(f"{p['n']}: {n['status']}")
    return lines
