import io
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import pandas as pd

import pipeline
from recallguard import analysis, database, loader
from recallguard.cleaning import clean

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class TestCleaningAndDatabase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.report = os.path.join(self.folder, "REPORT.md")
        self.ann, self.lots, self.quarantine = clean(os.path.join(FIXTURES, "announcements.jsonl"),
                                                     os.path.join(FIXTURES, "list_index.jsonl"),
                                                     os.path.join(self.folder, "clean"), self.report)
        self.db = os.path.join(self.folder, "test.db")
        database.build(self.db, *loader.read_clean(os.path.join(self.folder, "clean")))

    def tearDown(self):
        shutil.rmtree(self.folder)

    def test_every_raw_row_is_accounted_for(self):
        self.assertEqual(len(self.ann), 10)
        self.assertEqual(len(self.quarantine), 1)
        with open(self.report, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("removed as replays:** 1", text)

    def test_report_explains_every_step(self):
        with open(self.report, encoding="utf-8") as f:
            text = f.read()
        self.assertGreaterEqual(text.count("## Step "), 10)
        self.assertGreaterEqual(text.count("### Fix "), 20)
        self.assertIn("What it caused", text)

    def test_parquet_keeps_every_raw_row_and_loader_reads_only_clean_ones(self):
        path = os.path.join(self.folder, "clean", "announcements.parquet")
        everything = pd.read_parquet(path)
        self.assertEqual(everything["status"].value_counts().to_dict(), {"clean": 10, "quarantined": 1, "replay": 1})
        announcements, lots = loader.read_clean(os.path.join(self.folder, "clean"))
        self.assertEqual(len(announcements), 10)
        self.assertEqual(list(announcements.columns), loader.ANNOUNCEMENT_COLUMNS)
        self.assertEqual(list(lots.columns), loader.LOT_COLUMNS)

    def test_strength_is_only_converted_for_mass_units(self):
        units = self.lots.dropna(subset=["strength_unit"])
        self.assertTrue(units.loc[units["strength_unit"].isin(["IU", "%"]), "strength_mg"].isna().all())
        grams = units[units["strength_unit"] == "g"]
        self.assertTrue((grams["strength_mg"] == grams["strength_value"] * 1000).all())

    def test_database_links(self):
        conn = sqlite3.connect(self.db)
        row = conn.execute("""SELECT c.name, a.action FROM lots l JOIN announcements a ON a.id = l.announcement_id
                              JOIN companies c ON c.id = a.company_id WHERE l.lot_no = 'F006'""").fetchone()
        self.assertEqual(row[1], "RECALL")
        self.assertTrue(row[0].startswith("Adeka"))
        conn.execute("PRAGMA foreign_keys = ON")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO lots (announcement_id, lot_no, lot_key) VALUES (999, 'X', 'X')")
        conn.close()

    def test_failed_load_keeps_old_database(self):
        broken = self.lots.copy()
        broken.loc[0, "url"] = "https://unknown"
        with self.assertRaises(pd.errors.DatabaseError):
            database.build(self.db, self.ann, broken)
        self.assertEqual(len(database.read(self.db, "SELECT * FROM lots")), len(self.lots))
        self.assertFalse(os.path.exists(self.db + ".tmp"))

    def test_metrics(self):
        stats, days = analysis.expiry_at_recall(self.db)
        self.assertEqual(stats["lots"], len(days))
        self.assertIn("median months", stats)
        self.assertEqual(stats["all recalled lots"], 7)
        counts, total = analysis.precaution_outcomes(self.db)
        self.assertEqual(int(counts.sum()), total)
        found = analysis.find_lot(self.db, "f006")
        self.assertEqual(found["lot_no"].tolist(), ["F006"])

    def test_sql_injection_in_search(self):
        found = analysis.find_lot(self.db, "x' OR '1'='1")
        self.assertTrue(found.empty)


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *words):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            try:
                code = pipeline.main(list(words))
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue()

    def test_bad_command(self):
        self.assertEqual(self.run_cli("nope")[0], 2)

    def test_missing_raw_data_is_a_clear_error(self):
        with mock.patch.object(pipeline, "RAW_PATH", "/nonexistent/raw.jsonl"):
            code, text = self.run_cli("clean")
        self.assertEqual(code, 1)
        self.assertIn("Run: python pipeline.py fetch", text)
        self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
