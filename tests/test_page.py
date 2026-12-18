"""The form page's JavaScript must describe works the same way as the Python the import workflow uses."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from stemed_deposit import lookup, site

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js is needed to test the page's script")
class PageMatchesPython(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp()) / "site"
        site.build(cls.out)
        run = subprocess.run([NODE, str(HERE / "page_cards.js"), str(cls.out / "deposit-data.json"), str(FIX)],
                             capture_output=True, text=True, check=True)
        cls.js = json.loads(run.stdout)

    def test_cards_from_dois(self):
        for name, card in self.js["cards"].items():
            self.assertEqual(card, lookup.card_from_csl(json.loads((FIX / name).read_text())), name)

    def test_citation_labels(self):
        items = json.loads((FIX / "crossref_search.json").read_text())["message"]["items"]
        self.assertEqual(self.js["labels"], [lookup.label(i) for i in items])

    def test_rough_cards(self):
        for citation, card in self.js["rough"].items():
            want = lookup.rough_card(citation)
            want["source"] = "citation"
            self.assertEqual(card, want, citation)

    def test_checks(self):
        self.assertIn("Add a title.", self.js["problems"]["blank"])
        self.assertIn("Attach a file from your folder, or mark this work as a link only.", self.js["problems"]["blank"])
        self.assertEqual(len(self.js["problems"]["kc"]), 1)
        self.assertIn("already a KC Works record", self.js["problems"]["kc"][0])

    def test_licences_and_folders(self):
        self.assertEqual(self.js["licence"], ["cc-by-nc-4.0", "cc-by-4.0", ""])
        self.assertEqual(self.js["folder"], ["1AbCdEfGhIjKlMnOpQrStUvWxYz", "1AbCdEfGhIjKlMnOpQrStUvWxYz", ""])


class Build(unittest.TestCase):
    def test_site_has_the_page_its_script_and_its_lists(self):
        out = Path(tempfile.mkdtemp()) / "site"
        site.build(out)
        for name in ("index.html", "deposit.js", "config.js", "deposit-data.json", "stemedplus-theme.css"):
            self.assertTrue((out / name).exists(), name)
        data = json.loads((out / "deposit-data.json").read_text())
        self.assertIn({"label": "Instrument (survey, concept inventory, protocol, rubric)", "resource_type": "other",
                       "keyword": "instrument"}, data["kinds"])
        page = (out / "index.html").read_text()
        self.assertIn('"anyone with the link," which some members may not want even briefly', page)
        self.assertIn("Very large files, such as big data sets, still go one at a time", page)


class Settings(unittest.TestCase):
    def test_config_js_from_settings(self):
        from stemed_deposit import config_js
        t = config_js.text('k"ey', False)
        self.assertIn('window.STEMED_DEPOSIT = {"driveApiKey": "k\\"ey", "submitOpen": false};', t)


if __name__ == "__main__":
    unittest.main()
