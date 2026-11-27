import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from giu_mcp import cli, grade_store

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
RULES = {"source": "x", "final_weight": 45.0, "final_minimum": 30.0, "parts": [{"name": "Midterm", "weight": 55, "midterm": True}]}


class Store(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.rules_file, self.seen_file = d / "grading-rules.json", d / "grades-seen.json"
        for name, target in (("rules_path", self.rules_file), ("seen_path", self.seen_file)):
            p = mock.patch.object(grade_store, name, return_value=target)
            p.start()
            self.addCleanup(p.stop)

    def test_save_and_load(self):
        grade_store.save_rules("Student.One", "INCS103", RULES, "Winter 2026", ["INCS103"], now=T0)
        got = grade_store.load_rules("student.one", "incs 103", ["INCS103"], now=T0 + timedelta(days=30))
        self.assertEqual((got["season"], got["final_weight"]), ("Winter 2026", 45.0))

    def test_other_username_never_sees_or_keeps_rules(self):
        grade_store.save_rules("a", "INCS103", RULES, "W", ["INCS103"], now=T0)
        self.assertIsNone(grade_store.load_rules("b", "INCS103", ["INCS103"], now=T0))
        grade_store.save_rules("b", "INCS104", RULES, "W", ["INCS103", "INCS104"], now=T0)
        self.assertIsNone(grade_store.load_rules("a", "INCS103", ["INCS103"], now=T0))
        self.assertNotIn("INCS103", json.loads(self.rules_file.read_text())["courses"])

    def test_expiry(self):
        grade_store.save_rules("a", "INCS103", RULES, "W", ["INCS103"], now=T0)
        self.assertIsNone(grade_store.load_rules("a", "INCS103", ["INCS104"], now=T0))  # semester moved on
        self.assertIsNone(grade_store.load_rules("a", "INCS103", ["INCS103"], now=T0 + timedelta(days=184)))

    def test_save_drops_stale_courses(self):
        grade_store.save_rules("a", "INCS103", RULES, "W", ["INCS103"], now=T0)
        grade_store.save_rules("a", "INCS201", RULES, "S", ["INCS201"], now=T0)
        self.assertEqual(list(json.loads(self.rules_file.read_text())["courses"]), ["INCS201"])

    def test_corrupt_files_are_treated_as_missing(self):
        self.rules_file.write_text("{not json")
        self.seen_file.write_text("[]")
        self.assertIsNone(grade_store.load_rules("a", "INCS103", ["INCS103"]))
        self.assertIsNone(grade_store.load_seen("a"))
        grade_store.save_rules("a", "INCS103", RULES, "W", ["INCS103"])
        self.assertIsNotNone(grade_store.load_rules("a", "INCS103", ["INCS103"]))

    def test_wrong_shape_files_are_treated_as_missing(self):
        for seen in ({"items": [], "midterms": {}}, {"items": {"INCS103": []}, "midterms": {}}, {"items": {}, "midterms": []}):
            self.seen_file.write_text(json.dumps({"username": "a", "saved_at": "x", **seen}))
            self.assertIsNone(grade_store.load_seen("a"), seen)
        now = T0.isoformat()
        bad_entries = [
            {"saved_at": now},  # no parts or weights
            {**RULES, "saved_at": now, "parts": [{"name": "Q", "weight": 55, "match": ["Quiz"]}]},  # no counted
            {**RULES, "saved_at": now, "final_weight": 0},
        ]
        for entry in bad_entries:
            self.rules_file.write_text(json.dumps({"username": "a", "courses": {"INCS103": entry}}))
            self.assertIsNone(grade_store.load_rules("a", "INCS103", ["INCS103"], now=T0), entry)

    def test_loaded_rules_are_normalised(self):
        entry = {**RULES, "saved_at": T0.isoformat(), "parts": [{"name": "Q", "weight": 55, "counted": 2, "match": ["Quiz"]}]}
        self.rules_file.write_text(json.dumps({"username": "a", "courses": {"INCS103": entry}}))
        got = grade_store.load_rules("a", "INCS103", ["INCS103"], now=T0)
        self.assertIsNone(got["parts"][0]["total"])
        self.assertEqual(got["parts"][0]["unit"], "category")

    def test_parallel_saves_keep_every_course(self):
        real_read = grade_store._read

        def slow_read(*args):
            data = real_read(*args)
            time.sleep(0.05)  # widen the read-modify-write window
            return data

        codes = ["INCS101", "INCS102", "INCS103", "INCS104"]
        with mock.patch.object(grade_store, "_read", side_effect=slow_read):
            threads = [threading.Thread(target=grade_store.save_rules, args=("a", c, RULES, "W", codes)) for c in codes]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(sorted(json.loads(self.rules_file.read_text())["courses"]), codes)

    def test_seen_copy_is_per_user(self):
        grade_store.save_seen("a", {"midterms": {}, "items": {"INCS103": {"Quiz 1|Question1": 3.0}}}, now=T0)
        self.assertEqual(grade_store.load_seen("A")["items"]["INCS103"]["Quiz 1|Question1"], 3.0)
        self.assertIn("saved_at", grade_store.load_seen("a"))
        self.assertIsNone(grade_store.load_seen("b"))

    def test_clear_and_logout(self):
        grade_store.save_rules("a", "INCS103", RULES, "W", ["INCS103"])
        grade_store.save_seen("a", {"midterms": {}, "items": {}})
        with mock.patch.object(cli.credentials, "clear", return_value=True), mock.patch("builtins.print") as out:
            cli.main(["logout"])
        self.assertFalse(self.rules_file.exists() or self.seen_file.exists())
        self.assertIn("Saved grades and course rules deleted.", " ".join(str(c.args[0]) for c in out.call_args_list))
