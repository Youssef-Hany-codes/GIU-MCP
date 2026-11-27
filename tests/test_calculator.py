import unittest

from giu_mcp.grading import calculate, validate_rules


def row(cat, item, score, out_of):
    return {"category": cat, "item": item, "score": score, "out_of": out_of, "graded_by": ""}


def rules(*parts, final=45):
    return validate_rules(final, list(parts), "Lecture 1, page 2")


QUIZZES = {"name": "Quizzes", "weight": 20, "counted": 2, "total": 3, "match": ["Quiz"]}
ASSIGNMENTS = {"name": "Assignments", "weight": 10, "counted": 2, "total": 4, "match": ["Assignment"]}
MIDTERM = {"name": "Midterm", "weight": 25, "midterm": True}
EXAMPLE = rules(QUIZZES, ASSIGNMENTS, MIDTERM)
ITEMS = [
    row("Quiz 1", "Question1", 16, 20),
    row("Quiz 2", "Question1", None, 20),
    row("Assignment 1", "Question1", 10, 10),
    row("Assignment 2", "Question1", 8, 10),
    row("Assignment 3", "Question1", 10, 10),
]


def needed(result):
    return {n["target"]: n for n in result["final"]["needed"]}


def part(result, name):
    return next(p for p in result["parts"] if p["name"] == name)


def open_entry(result, name):
    return next(o for o in result["open"] if o["part"] == name)


class WorkedExample(unittest.TestCase):
    def setUp(self):
        self.r = calculate(EXAMPLE, ITEMS, 90.0)

    def test_so_far(self):
        self.assertEqual(self.r["so_far"], 40.5)
        self.assertEqual(self.r["so_far_out_of"], 55.0)
        self.assertEqual(part(self.r, "Quizzes")["points"], 8.0)
        self.assertEqual(part(self.r, "Quizzes")["open_slots"], 1)
        self.assertEqual(part(self.r, "Assignments")["points"], 10.0)
        counts = {i["percent"]: i["counts"] for i in part(self.r, "Assignments")["items"]}
        self.assertFalse(counts[80.0])

    def test_needed_on_final(self):
        n = needed(self.r)
        self.assertEqual(n["pass"]["percent"], 30.0)  # raw 21.1, the 30% minimum applies
        self.assertEqual(n["B+"]["percent"], 92.2)
        self.assertTrue(n["B+"]["possible"])
        self.assertEqual(n["A"]["percent"], 110.0)
        self.assertFalse(n["A"]["possible"])
        self.assertEqual([x["target"] for x in self.r["final"]["needed"]][:3], ["pass", "A+", "A"])

    def test_open_parts(self):
        q = open_entry(self.r, "Quizzes")
        self.assertEqual((q["slots"], q["worth"], q["each_10_percent_lowers_final_by"]), (1, 10.0, 2.2))
        a = open_entry(self.r, "Assignments")
        self.assertEqual((a["slots"], a["score_to_beat"], a["most_it_can_gain"]), (0, 100.0, 0.0))
        self.assertIn("Anything not graded yet counts as 0.", self.r["assumptions"])

    def test_what_if_next_quiz(self):
        r = calculate(EXAMPLE, ITEMS, 90.0, {"quizzes": 100})
        self.assertEqual(r["so_far"], 50.5)
        self.assertEqual(needed(r)["B+"]["percent"], 70.0)
        self.assertEqual(needed(r)["A"]["percent"], 87.8)


class OtherCases(unittest.TestCase):
    def test_full_best_of_slots_show_score_to_beat(self):
        items = [row("Quiz 1", "Question1", 8, 10), row("Quiz 2", "Question1", 6, 10)]
        q = open_entry(calculate(EXAMPLE, items, 90.0), "Quizzes")
        self.assertEqual((q["score_to_beat"], q["most_it_can_gain"], q["lowers_final_by_up_to"]), (60.0, 4.0, 8.9))

    def test_count_all_part(self):
        r = calculate(
            rules({"name": "Quizzes", "weight": 20, "counted": 4, "total": 4, "match": ["Quiz"]}, MIDTERM, final=55),
            [row("Quiz 1", "Q", 10, 10), row("Quiz 2", "Q", 10, 10)],
            80.0,
        )
        self.assertEqual(part(r, "Quizzes")["points"], 10.0)
        self.assertEqual(part(r, "Quizzes")["open_slots"], 2)

    def test_project_counts_zero_until_what_if(self):
        rr = rules({"name": "Project", "weight": 30}, {"name": "Midterm", "weight": 40, "midterm": True}, final=30)
        r = calculate(rr, [], 50.0)
        self.assertEqual(part(r, "Project")["points"], 0.0)
        p = open_entry(r, "Project")
        self.assertEqual((p["worth"], p["each_10_percent_lowers_final_by"]), (30.0, 10.0))
        self.assertEqual(part(calculate(rr, [], 50.0, {"Project": 80}), "Project")["points"], 24.0)

    def test_midterm_not_out_counts_zero_and_is_open(self):
        r = calculate(EXAMPLE, ITEMS, None)
        self.assertEqual(part(r, "Midterm")["points"], 0.0)
        self.assertEqual(open_entry(r, "Midterm")["worth"], 25.0)

    def test_unmatched_graded_rows_are_flagged(self):
        r = calculate(EXAMPLE, ITEMS + [row("Project", "Milestone 1", 8, 10)], 90.0)
        self.assertEqual(r["not_counted"], ["Project / Milestone 1"])
        self.assertTrue(any("Project / Milestone 1" in a for a in r["assumptions"]), r["assumptions"])

    def test_unknown_what_if_part(self):
        with self.assertRaisesRegex(ValueError, "Quizzes.*Assignments.*Midterm"):
            calculate(EXAMPLE, ITEMS, 90.0, {"Labs": 100})

    def test_what_if_list_for_part_without_items(self):
        rr = rules({"name": "Project", "weight": 30}, {"name": "Midterm", "weight": 40, "midterm": True}, final=30)
        with self.assertRaisesRegex(ValueError, "Project"):
            calculate(rr, [], 50.0, {"Project": [80, 90]})
