import unittest

from giu_mcp.grading import diff_grades, snapshot


def row(cat, item, score, out_of):
    return {"category": cat, "item": item, "score": score, "out_of": out_of, "graded_by": ""}


def grades(items, midterm=None):
    return {
        "midterms": [{"code": "INCS103", "course": "Databases", "midterm_percent": midterm}],
        "courses": [{"code": "INCS103", "course": "Databases", "items": items}],
    }


BEFORE = grades([row("Quiz 1", "Question1", 14.5, 15), row("Quiz 2", "Question1", None, 15)])
AFTER = grades(
    [row("Quiz 1", "Question1", 15, 15), row("Quiz 2", "Question1", 12, 15), row("Lab Assignment 1", "Question1", 9, 10)],
    midterm=80.0,
)


class Diff(unittest.TestCase):
    def test_first_check(self):
        self.assertEqual(diff_grades(None, BEFORE), {"first_check": True, "graded_items": 1})

    def test_new_changed_and_midterm(self):
        d = diff_grades(snapshot(BEFORE), AFTER)
        self.assertFalse(d["first_check"])
        self.assertEqual({(n["category"], n["percent"]) for n in d["new"]}, {("Quiz 2", 80.0), ("Lab Assignment 1", 90.0)})
        self.assertEqual([(c["category"], c["old_score"], c["score"]) for c in d["changed"]], [("Quiz 1", 14.5, 15)])
        self.assertEqual(d["midterms"], [{"code": "INCS103", "course": "Databases", "midterm_percent": 80.0, "old": None}])

    def test_nothing_new(self):
        d = diff_grades(snapshot(AFTER), AFTER)
        self.assertEqual((d["new"], d["changed"], d["midterms"]), ([], [], []))
