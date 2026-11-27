import unittest

from giu_mcp.grading import Unit, assign_rows, part_for, validate_rules


def row(cat, item, score, out_of):
    return {"category": cat, "item": item, "score": score, "out_of": out_of, "graded_by": ""}


PARTS = [
    {"name": "Quizzes", "weight": 20, "counted": 2, "total": 3, "match": ["Quiz"]},
    {"name": "Assignments", "weight": 10, "counted": 2, "total": 4, "match": ["Assignment"], "exclude": ["bonus"]},
    {"name": "Labs", "weight": 5, "counted": 3, "match": ["Lab Assignment"], "unit": "row"},
    {"name": "Midterm", "weight": 25, "midterm": True},
]


class ValidateRules(unittest.TestCase):
    def test_valid_rules_are_normalised(self):
        r = validate_rules(40, PARTS, "Lecture 1, page 2")
        self.assertEqual(r["final_minimum"], 30.0)
        self.assertEqual(r["parts"][0]["unit"], "category")
        self.assertEqual(r["parts"][0]["exclude"], [])
        self.assertTrue(r["parts"][3]["midterm"])
        self.assertIsNone(r["parts"][2]["total"])

    def test_weights_must_add_up_to_100(self):
        with self.assertRaisesRegex(ValueError, r"add up to 100.*95"):
            validate_rules(35, PARTS, "x")

    def test_fraction_weights_get_percent_hint(self):
        parts = [{"name": "Midterm", "weight": 0.25, "midterm": True}]
        with self.assertRaisesRegex(ValueError, "percentages"):
            validate_rules(0.75, parts, "x")

    def test_each_rule_error(self):
        cases = [
            ([{**PARTS[0], "weight": 30}, {**PARTS[0], "weight": 30}], "duplicate part name"),
            ([{"name": "Q", "weight": 60, "match": ["Quiz"]}], "needs counted"),
            ([{"name": "Q", "weight": 60, "counted": 0, "match": ["Quiz"]}], "counted must be at least 1"),
            ([{"name": "Q", "weight": 60, "counted": 3, "total": 2, "match": ["Quiz"]}], "total must be at least counted"),
            ([{"name": "M1", "weight": 30, "midterm": True}, {"name": "M2", "weight": 30, "midterm": True}], "only one midterm part"),
            ([{"name": "Q", "weight": 60, "counted": 2, "match": ["Quiz"], "unit": "page"}], "unit"),
        ]
        for parts, message in cases:
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                validate_rules(40, parts, "x")

    def test_final_weight_must_be_positive(self):
        with self.assertRaisesRegex(ValueError, "final"):
            validate_rules(0, [{"name": "Midterm", "weight": 100, "midterm": True}], "x")


class Matching(unittest.TestCase):
    def setUp(self):
        self.parts = validate_rules(40, PARTS, "x")["parts"]

    def test_longest_match_wins(self):
        self.assertEqual(part_for("Lab Assignment 1 / Question1", self.parts), "Labs")
        self.assertEqual(part_for("Assignment 2 / Question1", self.parts), "Assignments")
        self.assertEqual(part_for("quiz 1 / question1", self.parts), "Quizzes")

    def test_exclude_and_unmatched(self):
        self.assertIsNone(part_for("SM Assignments / bonus", self.parts))
        self.assertIsNone(part_for("Attendance / week 1", self.parts))

    def test_category_unit_sums_rows_and_counts_ungraded_rows_as_zero(self):
        units, not_counted = assign_rows(
            [row("Quiz 1", "Question1", 8, 10), row("Quiz 1", "Question2", None, 10), row("Quiz 2", "Question1", None, 10)],
            self.parts,
        )
        self.assertEqual(units["Quizzes"], [Unit("Quiz 1", 40.0)])
        self.assertEqual(not_counted, [])

    def test_row_unit_and_excluded_bonus(self):
        units, not_counted = assign_rows(
            [
                row("Lab Assignment 1", "Question1", 4, 5),
                row("Lab Assignment 1", "Question2", 4.5, 5),
                row("SM Assignments", "bonus", 1, 1.5),
            ],
            self.parts,
        )
        self.assertEqual(
            units["Labs"], [Unit("Lab Assignment 1 / Question1", 80.0), Unit("Lab Assignment 1 / Question2", 90.0)]
        )
        self.assertEqual(not_counted, ["SM Assignments / bonus"])

    def test_row_without_out_of_is_not_counted(self):
        units, not_counted = assign_rows([row("Quiz 1", "Question1", 3, None), row("Quiz 2", "Question1", 2, 0)], self.parts)
        self.assertEqual(units["Quizzes"], [])
        self.assertEqual(not_counted, ["Quiz 1 / Question1", "Quiz 2 / Question1"])
