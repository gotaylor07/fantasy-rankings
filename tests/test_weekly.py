import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rankings import sources, weekly
from rankings.nba import build as nb


def row(name, rank, pos="RB"):
    return {"name": name, "pos": pos, "team": "CAR", "rank": rank}


class FootballTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(weekly, "WEEKS_DIR", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.pd = {"keys": {"chuba hubbard|RB": "7594", "bijan robinson|RB": "9509"}}
        self.now = {"FantasyPros": [row("Chuba Hubbard", 1), row("Bijan Robinson", 2)]}

    def build(self, week, fetch):
        with mock.patch.object(weekly, "fantasypros", side_effect=fetch) as m:
            return weekly.football(2026, week, self.now, self.pd), m

    def test_rank_going_into_each_week(self):
        past = {1: [row("Bijan Robinson", 1), row("Someone Unknown", 2), row("Chuba Hubbard", 3)], 2: [row("Bijan Robinson", 1)]}
        out, _ = self.build(3, lambda kind, season, w: past[w])
        self.assertEqual(out["1"]["RB"], ["9509", None, "7594"])   # an unknown player still takes up a rank
        self.assertEqual(out["2"]["RB"], ["9509"])                 # not ranked that week: not in it
        self.assertEqual(out["3"]["RB"], ["7594", "9509"])         # this week comes from the board's own sources

    def test_finished_weeks_are_fetched_once(self):
        fetch = lambda kind, season, w: [row("Chuba Hubbard", 1)]
        _, first = self.build(3, fetch)
        out, again = self.build(3, fetch)
        self.assertEqual((first.call_count, again.call_count), (2, 0))
        self.assertEqual(sorted(out), ["1", "2", "3"])

    def test_a_failed_week_is_left_out_and_retried(self):
        out, m = self.build(4, OSError("down"))
        self.assertEqual((sorted(out), m.call_count), (["4"], 1))
        out, _ = self.build(4, lambda kind, season, w: [row("Chuba Hubbard", 1)])
        self.assertEqual(sorted(out), ["1", "2", "3", "4"])

    def test_before_week_one_ends_only_this_week(self):
        out, m = self.build(1, OSError("not asked"))
        self.assertEqual((sorted(out), m.call_count), (["1"], 0))

    def test_another_weeks_page_is_refused(self):
        page = mock.Mock(text='var ecrData = {"year": "2026", "week": "15", "players": []};')
        with mock.patch.object(sources, "_get", return_value=page), self.assertRaises(ValueError):
            sources.fantasypros("week", 2026, 3)


class BasketballTests(unittest.TestCase):
    def test_uses_only_what_was_known_when_the_week_began(self):
        line = lambda pts: nb.line_of({"pts": pts})
        def player(name, log):
            return {"n": name, "p": "PG", "el": ["PG"], "t": "LAC", "log": log}
        pd = {"week": 2, "calendar": {"weeks": {"1": ["2026-10-19", "2026-10-25"], "2": ["2026-10-26", "2026-11-01"]},
                                      "games": {"LAC": [["2026-10-27", "IND", 1]]}},
              "players": {"a": player("A One", [["2026-10-20", "IND"] + line(10), ["2026-10-27", "IND"] + line(60)]),
                          "b": player("B Two", [["2026-10-20", "IND"] + line(20)])},
              "keys": {nb.player_key("A One"): "a", nb.player_key("B Two"): "b"}, "remaining": {}}
        out = weekly.basketball(pd, 2026, fetch=lambda s, w: [], keep=False)
        self.assertEqual(out["1"], {})                     # nothing played or projected yet
        self.assertEqual(out["2"]["PG"], ["b", "a"])       # A's 60 came during week 2, so it doesn't count
        self.assertNotIn("ALL", out["2"])


if __name__ == "__main__":
    unittest.main()
