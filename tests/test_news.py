import json
import tempfile
import unittest
from pathlib import Path

from rankings import news


class ClassifyTests(unittest.TestCase):
    def check(self, expected, text, name="Bucky Irving"):
        self.assertEqual(news.classify(text, name), expected, text)

    def test_reported_and_confirmed(self):
        self.check("Retiring", "Bucky Irving 'closing a chapter' in post; sources say RB not expected at facility")
        self.check("Retiring", "Bucky Irving appears to announce retirement with cryptic post")
        self.check("Retiring", "Sources: Buccaneers' Irving is retiring")
        self.check("Retired", "Buccaneers RB Bucky Irving announces retirement at 24")
        self.check("Retired", "The Buccaneers placed Bucky Irving on the reserve/retired list.")
        self.check("Retired", "Marvin Harrison Jr. retires from the NFL", "Marvin Harrison Jr.")

    def test_talk_and_other_people_do_not_count(self):
        for text in ("Kelce addresses retirement rumors", "Kelce could retire after the season", "Kelce says he isn't retiring yet before the Super Bowl",
                     "Kelce is retiring after this season", "Kelce passes retired legend Tony Gonzalez", "Chiefs sign TE after Smith announces retirement; Kelce to start",
                     "With Smith retired, Kelce takes over", "Kelce hints at retirement", "Kelce closing the chapter on a rough October"):
            self.assertNotIn(news.classify(text, "Travis Kelce"), ("Retired", "Retiring"), text)

    def test_coming_back(self):
        self.check("Back", "Bucky Irving returns to practice days after cryptic post")
        self.check("Back", "Irving says he is not retiring")


class AttachTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.over = Path(self.tmp.name) / "news.json", Path(self.tmp.name) / "status.json"
        self.addCleanup(self.tmp.cleanup)

    def run_(self, stories, log=(), week=15):
        pd = {"players": {"9": {"n": "Bucky Irving", "p": "RB", "t": "TB", "i": "Questionable", "proj": {"15": 18.0}, "log": [[w, "X", 10] for w in log]}},
              "espn_ids": {"77": "9"}, "keys": {"bucky irving|RB": "9"}}
        news.attach(pd, stories, 2026, week, self.store, self.over)
        return pd["players"]["9"]

    def story(self, text, day="2026-12-16"):
        return {"athletes": [("77", "Bucky Irving")], "head": text, "text": text, "source": "ESPN", "url": "https://x", "date": day}

    def test_kept_after_the_story_is_gone_until_he_plays(self):
        p = self.run_([self.story("Bucky Irving appears to announce retirement")], log=[14])
        self.assertEqual((p["i"], p["proj"], p["news"]["keep"]), ("Retiring", {}, news.RETIRING_KEEP))
        self.assertEqual(self.run_([], log=[14], week=16)["i"], "Retiring")
        self.assertEqual(self.run_([], log=[14, 15], week=16)["i"], "Questionable")   # he played in Week 15
        self.assertEqual(json.loads(self.store.read_text()), {})

    def test_matched_by_name_without_an_espn_id(self):
        story = dict(self.story("Bucky Irving announces retirement"), athletes=[("unknown", "Bucky Irving")])
        self.assertEqual(self.run_([story])["i"], "Retired")

    def test_upgrade_return_and_override(self):
        self.run_([self.story("Bucky Irving appears to announce retirement")])
        p = self.run_([self.story("Bucky Irving announces retirement", "2026-12-18")])
        self.assertEqual((p["i"], p["news"]["keep"]), ("Retired", 0))
        self.assertEqual(self.run_([self.story("Bucky Irving returns to the team", "2026-12-20")])["i"], "Questionable")
        self.over.write_text(json.dumps({"set": [{"name": "Bucky Irving", "status": "Retired"}]}))
        self.assertEqual(self.run_([])["i"], "Retired")
        self.over.write_text(json.dumps({"clear": ["Bucky Irving"]}))
        self.assertEqual(self.run_([self.story("Bucky Irving announces retirement")])["i"], "Questionable")


if __name__ == "__main__":
    unittest.main()
