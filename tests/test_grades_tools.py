import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from giu_mcp import grade_store, grades


def row(cat, item, score, out_of):
    return {"category": cat, "item": item, "score": score, "out_of": out_of, "graded_by": ""}


def portal_grades(items, midterm=None):
    return {
        "midterms": [{"code": "INCS103", "course": "Databases", "midterm_percent": midterm}],
        "courses": [{"code": "INCS103", "course": "Databases", "items": items}],
    }


CLIENT = SimpleNamespace(settings=SimpleNamespace(username="Student.One"))


class GradeTools(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        patches = [
            mock.patch.object(grade_store, "rules_path", return_value=d / "r.json"),
            mock.patch.object(grade_store, "seen_path", return_value=d / "s.json"),
            mock.patch.object(grades.portal, "grade_courses", return_value=[{"code": "INCS103", "course": "Databases"}]),
            mock.patch.object(grades.cms, "resolve_course", return_value={"season": "Winter 2026"}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_grading_pages(self):
        text = "--- page 1 ---\nIntro\n--- page 2 ---\nTentative grading\n10% for assignments\n--- page 3 ---\nGrading is fun\n"
        self.assertEqual(grades.grading_pages(text), [(2, "Tentative grading\n10% for assignments")])
        self.assertEqual(len(grades.grading_pages("--- page 1 ---\ngrading 5%" + "x" * 3000)[0][1]), 1500)

    def test_new_grades_first_then_new(self):
        with mock.patch.object(grades.portal, "current_grades", return_value=portal_grades([row("Quiz 1", "Q", None, 10)])):
            self.assertTrue(grades.new_grades(CLIENT)["first_check"])
        with mock.patch.object(grades.portal, "current_grades", return_value=portal_grades([row("Quiz 1", "Q", 9, 10)])):
            d = grades.new_grades(CLIENT)
        self.assertEqual([n["category"] for n in d["new"]], ["Quiz 1"])
        self.assertIsNotNone(d["since"])

    def test_course_by_name_and_unknown_course(self):
        with self.assertRaisesRegex(ValueError, "No grading rules saved for INCS103 yet"):
            grades.grade_calculator(CLIENT, "databases")
        with self.assertRaisesRegex(ValueError, "Databases"):
            grades.grade_calculator(CLIENT, "Thermodynamics")

    def test_no_slide_found_asks_for_weights(self):
        with mock.patch.object(grades.portal, "current_grades", return_value=portal_grades([])):
            with mock.patch.object(grades, "_slide_candidates", return_value=[]):
                none_found = grades.grading_rules(CLIENT, "INCS103")
            with mock.patch.object(grades, "_slide_candidates", return_value=[{"title": "L1", "content_id": 1, "page": 2, "text": "5%"}]):
                found = grades.grading_rules(CLIENT, "INCS103")
        self.assertIn("Ask the student for the weights", none_found["next"])
        self.assertIn("told by the student", none_found["next"])
        self.assertNotIn("Ask the student for the weights", found["next"])

    def test_save_then_calculate(self):
        parts = [
            {"name": "Quizzes", "weight": 20, "counted": 2, "match": ["Quiz"]},
            {"name": "Midterm", "weight": 35, "midterm": True},
        ]
        current = portal_grades([row("Quiz 1", "Q", 8, 10), row("Bonus", "x", 1, 1)], 80.0)
        with mock.patch.object(grades.portal, "current_grades", return_value=current):
            saved = grades.save_grading_rules(CLIENT, "INCS103", 45, parts, "Lecture 1, page 2")
            self.assertEqual(saved["not_counted"], ["Bonus / x"])
            r = grades.grade_calculator(CLIENT, "INCS103")
        self.assertEqual(r["so_far"], 36.0)  # quizzes 8.0 + midterm 28.0
        self.assertEqual(r["source"], "Lecture 1, page 2")
