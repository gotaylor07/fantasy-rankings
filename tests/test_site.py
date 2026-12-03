import json
import tempfile
import unittest
from pathlib import Path

from rankings import site


class WebAppTests(unittest.TestCase):
    def test_each_page_gets_its_own_manifest_and_the_shared_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            site.render({"sport": "football"}, out / "index.html")
            site.render({"sport": "basketball"}, out / "basketball.html")
            football = json.loads((out / "index.webmanifest").read_text())
            basketball = json.loads((out / "basketball.webmanifest").read_text())
            self.assertEqual(football["start_url"], "./")
            self.assertEqual(basketball["start_url"], "basketball.html")
            self.assertNotEqual(football["id"], basketball["id"])
            for f in site.STATIC_FILES:
                self.assertTrue((out / f).exists(), f)
            for icon in football["icons"]:
                self.assertTrue((out / icon["src"]).exists(), icon["src"])
            page = (out / "basketball.html").read_text()
            self.assertIn('<link rel="manifest" href="basketball.webmanifest">', page)
            self.assertNotIn("__MANIFEST__", page)
            self.assertNotIn("__APP_TITLE__", page)


if __name__ == "__main__":
    unittest.main()
