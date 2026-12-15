import os
import shutil
import tempfile
import unittest

import web
from recallguard import database
from recallguard.cleaning import clean

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class TestDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        ann, lots, _ = clean(os.path.join(FIXTURES, "announcements.jsonl"), os.path.join(FIXTURES, "list_index.jsonl"),
                             os.path.join(cls.folder, "clean"), os.path.join(cls.folder, "R.md"))
        cls.db = os.path.join(cls.folder, "t.db")
        database.build(cls.db, ann, lots)
        web.DB_PATH = cls.db
        web.CLEAN_DIR = os.path.join(cls.folder, "clean")
        web.SUMMARY_PATH = os.path.join(cls.folder, "clean", "summary.json")
        web.STEPS_PATH = os.path.join(cls.folder, "clean", "steps.json")
        web.RAW_PATH = os.path.join(FIXTURES, "announcements.jsonl")
        cls.client = web.app.test_client()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def test_dashboard_and_charts(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        for name in web.charts.CHARTS:
            response = self.client.get(f"/chart/{name}.png?type=DRUG")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data[:4], b"\x89PNG")

    def test_bad_filters_are_ignored_with_a_message(self):
        page = self.client.get("/?type=<script>&from=19").get_data(as_text=True)
        self.assertIn("Unknown product type ignored", page)
        self.assertIn("ignored: use 4 digits", page)
        self.assertNotIn("<script>", page)

    def test_lot_search_alert(self):
        page = self.client.get("/lots?q=F006").get_data(as_text=True)
        self.assertIn("ALERT:", page)
        self.assertIn("take these lots off the shelf", page)
        self.assertIn("Type 3 to 60", self.client.get("/lots?q=ab").get_data(as_text=True))

    def test_pipeline_page_shows_every_stage(self):
        page = self.client.get("/pipeline").get_data(as_text=True)
        for text in ("Raw data", "Fix 1.", "Parquet", "SQLite", "announcements.parquet", "CREATE TABLE lots"):
            self.assertIn(text, page)

    def test_unknown_chart(self):
        self.assertEqual(self.client.get("/chart/nope.png").status_code, 404)


if __name__ == "__main__":
    unittest.main()
