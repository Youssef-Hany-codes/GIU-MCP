# Grade Calculator and New-Grade Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a student ask "any new grades?", "what do I need on the final?" and "do I need quiz 3?" and get exact answers computed in code from portal grades plus saved per-course grading rules.

**Architecture:** There are three new modules:
- `grading.py`: pure functions for rules validation, matching portal rows to parts, the calculator and the grade diff;
- `grade_store.py`: the two local JSON files, scoped to one username;
- `grades.py`: client-aware functions that `server.py` wraps as four tools.

Two new prompts go in `prompts.py`. `giu-mcp logout` also deletes the new files.

**Tech Stack:** Python 3.11+, the existing dependencies only, stdlib `unittest` for tests (no new dev dependency). MCP SDK 2.x `MCPServer`.

**Spec:** `docs/superpowers/specs/2026-11-27-grade-calculator-design.md`

## Global Constraints

- No new runtime or dev dependencies. Tests use `unittest` and run with `.venv/Scripts/python.exe -m unittest discover -s tests -v` from the repo root.
- Nothing is sent to GIU. The new files live in `credentials.config_dir()`: `grading-rules.json` and `grades-seen.json`.
- Write the files owner-only and atomically with `credentials._write_private(path, text)`.
- Errors the model should see are `ValueError`, which `server._run` turns into `ToolError`.
- The GIU scale is a constant: A+ 0.7 ≥94, A 1.0 ≥90, A- 1.3 ≥86, B+ 1.7 ≥82, B 2.0 ≥78, B- 2.3 ≥74, C+ 2.7 ≥70, C 3.0 ≥65, C- 3.3 ≥60, D+ 3.7 ≥55, D 4.0 ≥50, F 5.0 <50.
- Passing a course takes ≥30% on the final exam (`final_minimum`, default 30, can be overridden per course) and ≥50% overall.
- Anything not graded yet counts as 0, everywhere.
- Best N of M: each of N slots is worth weight/N. Graded items fill the slots best-first, and items count equally whatever their "out of".
- Numbers are rounded to 1 decimal place in tool output only, never inside the math.
- No automatic or background grade checks. `portal_new_grades` runs only when called.
- Tests never set `GIU_CONFIG_DIR`, because that hides the keyring login. They patch `grade_store.rules_path` and `grade_store.seen_path` instead.
- Commits have no `Co-Authored-By` or "Generated with" lines. Never put real student data in test fixtures.

## Review Focus

These are the five input classes most likely to bite a student that the spec doesn't spell out. Each one has a pinned test in the task named.

1. **A portal row with no "out of" (`out_of` None or 0).** It must go to `not_counted`, not crash on division by zero. Covered by Task 1, `test_row_without_out_of_is_not_counted`.
2. **Weights given as fractions** (0.3 instead of 30). Validation must reject them with a hint that weights are percentages. Covered by Task 1, `test_fraction_weights_get_percent_hint`.
3. **A what-if naming a part that doesn't exist, or a list for the project.** It must give a clear `ValueError` that lists the real part names. Covered by Task 2, `test_unknown_what_if_part` and `test_what_if_list_for_part_without_items`.
4. **Corrupt or hand-edited JSON files.** They must be treated as missing, and saving must still work. Covered by Task 4, `test_corrupt_files_are_treated_as_missing`.
5. **A course named by name ("Databases") or not on this semester's grades page.** The first must resolve to the code; the second must raise a `ValueError` that lists this semester's courses. Covered by Task 5, `test_course_by_name_and_unknown_course`.

---

### Task 1: Rules validation and row matching

**Files:**
- Create: `giu_mcp/grading.py`
- Create: `tests/__init__.py` (empty), `tests/test_grading_rules.py`

**Interfaces:**
- Produces:
  - `SCALE: tuple[tuple[str, float, float], ...]`: (letter, numeric, min_percent), from A+ down to D.
  - `PASS_TOTAL = 50.0` and `FINAL_MINIMUM = 30.0`.
  - `validate_rules(final_weight: float, parts: list[dict], source: str, final_minimum: float = FINAL_MINIMUM) -> dict`. It returns `{"source", "final_weight", "final_minimum", "parts": [...]}`, where every part is normalised to the keys `name, weight, counted, total, match, exclude, unit, midterm`. The defaults are `counted=None, total=None, match=[], exclude=[], unit="category", midterm=False`. For a match part with `counted` but no `total`, `total` stays None.
  - `@dataclass(frozen=True) class Unit: label: str; percent: float`
  - `row_text(row: dict) -> str` returns `f"{row['category']} / {row['item']}"`.
  - `part_for(text: str, parts: list[dict]) -> str | None`. It returns the part whose longest `match` substring (case-insensitive) is in `text`, or None if nothing matches or that part's `exclude` matches.
  - `assign_rows(items: list[dict], parts: list[dict]) -> tuple[dict[str, list[Unit]], list[str]]`. It returns graded units per match-part name (every match part is a key, possibly with an empty list), and the row texts that are not counted.

- [ ] **Step 1: Write the failing tests**

```python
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
            [row("Lab Assignment 1", "Question1", 4, 5), row("Lab Assignment 1", "Question2", 4.5, 5),
             row("SM Assignments", "bonus", 1, 1.5)],
            self.parts,
        )
        self.assertEqual(units["Labs"], [Unit("Lab Assignment 1 / Question1", 80.0), Unit("Lab Assignment 1 / Question2", 90.0)])
        self.assertEqual(not_counted, ["SM Assignments / bonus"])

    def test_row_without_out_of_is_not_counted(self):
        units, not_counted = assign_rows([row("Quiz 1", "Question1", 3, None), row("Quiz 2", "Question1", 2, 0)], self.parts)
        self.assertEqual(units["Quizzes"], [])
        self.assertEqual(not_counted, ["Quiz 1 / Question1", "Quiz 2 / Question1"])
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grading_rules -v`
Expected: ERROR, `ModuleNotFoundError: No module named 'giu_mcp.grading'`

- [ ] **Step 3: Implement the Task 1 interfaces in `giu_mcp/grading.py`**

Validation rules:
- the part weights plus `final_weight` add up to 100 ±0.5, and the error message includes the actual total;
- if every weight is ≤ 1, add the hint "weights are percentages, e.g. 30 not 0.3";
- names are unique (case-insensitive);
- `weight` > 0 and `final_weight` > 0;
- a part with `match` must have `counted`;
- `counted` ≥ 1, and `total` ≥ `counted` when given;
- at most one `midterm` part;
- `unit` is `"category"` or `"row"`.

In `assign_rows`:
- Skip rows with no score.
- Rows with a score but `out_of` None or 0 go to `not_counted`.
- A category unit is graded when any of its matched rows has a score. Its percent is the sum of the graded scores divided by the sum of `out_of` over all its matched rows, times 100.
- Unmatched and excluded rows are listed in `not_counted` only if they have a score, in portal order.

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grading_rules -v`
Expected: PASS (all 10)

- [ ] **Step 5: Commit**

```bash
git add giu_mcp/grading.py tests/__init__.py tests/test_grading_rules.py
git commit -m "Add grading rules validation and portal row matching"
```

### Task 2: The calculator

**Files:**
- Modify: `giu_mcp/grading.py`
- Create: `tests/test_calculator.py`

**Interfaces:**
- Consumes: `validate_rules`, `assign_rows`, `Unit`, `SCALE`, `PASS_TOTAL` (Task 1).
- Produces: `calculate(rules: dict, items: list[dict], midterm_percent: float | None, what_if: dict[str, float | list[float]] | None = None) -> dict` with these keys:
  - `source`;
  - `parts`: a list of `{name, weight, counted, total, items: [{label, percent, counts}], open_slots, points, max_points}`. For a part without items, `items` is `[]` and `open_slots` is 0;
  - `so_far` and `so_far_out_of`;
  - `final`: `{weight, minimum, needed: [{target, needs_total, percent, possible}]}`, with targets `"pass"` and then every `SCALE` letter from A+ down to D;
  - `open`: a list, with entries in one of three shapes:
    - an open slot: `{part, slots, worth, each_10_percent_lowers_final_by}`;
    - a full best-of part: `{part, slots: 0, score_to_beat, most_it_can_gain, lowers_final_by_up_to}`;
    - an ungraded part without items, or a midterm not out yet: `{part, worth, each_10_percent_lowers_final_by}`;
  - `not_counted`, `assumptions` and `what_if`.

- [ ] **Step 1: Write the failing tests**

```python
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
ITEMS = [row("Quiz 1", "Question1", 16, 20), row("Quiz 2", "Question1", None, 20),
         row("Assignment 1", "Question1", 10, 10), row("Assignment 2", "Question1", 8, 10),
         row("Assignment 3", "Question1", 10, 10)]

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
        r = calculate(rules({"name": "Quizzes", "weight": 20, "counted": 4, "total": 4, "match": ["Quiz"]}, MIDTERM, final=55),
                      [row("Quiz 1", "Q", 10, 10), row("Quiz 2", "Q", 10, 10)], 80.0)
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

    def test_unknown_what_if_part(self):
        with self.assertRaisesRegex(ValueError, "Quizzes.*Assignments.*Midterm"):
            calculate(EXAMPLE, ITEMS, 90.0, {"Labs": 100})

    def test_what_if_list_for_part_without_items(self):
        rr = rules({"name": "Project", "weight": 30}, {"name": "Midterm", "weight": 40, "midterm": True}, final=30)
        with self.assertRaisesRegex(ValueError, "Project"):
            calculate(rr, [], 50.0, {"Project": [80, 90]})
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `.venv/Scripts/python.exe -m unittest tests.test_calculator -v`
Expected: ERROR, `ImportError: cannot import name 'calculate'`

- [ ] **Step 3: Implement `calculate` in `giu_mcp/grading.py`**

- For each part with items:
  - each `what_if` value adds `Unit("what-if", percent)`;
  - rank the units by percent, highest first, and the top `counted` count;
  - each slot is worth `weight / counted`;
  - `points = sum(top percents) / 100 × slot_weight`.
- For the midterm part, use `what_if` first, then `midterm_percent`, else 0.
- For any other part, use the `what_if` percentage, else 0.
- `what_if` keys match part names case-insensitively. A list is only allowed for parts with items.
- `needed.percent = max(minimum, (needs_total − so_far) / final_weight × 100)`, and `possible = percent <= 100`.
- When a best-of part's slots are all full, show the "full best-of part" entry in `open` only when `total` is None or more than the number of graded units.
- Round with `round(x, 1)` while building the output dict.

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/Scripts/python.exe -m unittest tests.test_calculator -v`
Expected: PASS (all 10)

- [ ] **Step 5: Commit**

```bash
git add giu_mcp/grading.py tests/test_calculator.py
git commit -m "Add the final-exam grade calculator"
```

### Task 3: Snapshot and new-grade diff

**Files:**
- Modify: `giu_mcp/grading.py`
- Create: `tests/test_grade_diff.py`

**Interfaces:**
- Consumes: the `portal.current_grades` output shape, `{"midterms": [{code, course, midterm_percent}], "courses": [{code, course, items}]}`.
- Produces:
  - `snapshot(grades: dict) -> dict` returns `{"midterms": {code: pct_or_None}, "items": {code: {"<category>|<item>": score_or_None}}}`.
  - `diff_grades(old: dict | None, grades: dict) -> dict`:
    - with `old` None, it returns `{"first_check": True, "graded_items": n}`;
    - otherwise `{"first_check": False, "new": [...], "changed": [...], "midterms": [...]}`.
    - Entries in `new` and `changed` are `{code, course, category, item, score, out_of, percent}`, and `changed` adds `old_score`. `midterms` entries are `{code, course, midterm_percent, old}`.

- [ ] **Step 1: Write the failing tests**

```python
import unittest
from giu_mcp.grading import diff_grades, snapshot

def row(cat, item, score, out_of):
    return {"category": cat, "item": item, "score": score, "out_of": out_of, "graded_by": ""}

def grades(items, midterm=None):
    return {"midterms": [{"code": "INCS103", "course": "Databases", "midterm_percent": midterm}],
            "courses": [{"code": "INCS103", "course": "Databases", "items": items}]}

BEFORE = grades([row("Quiz 1", "Question1", 14.5, 15), row("Quiz 2", "Question1", None, 15)])
AFTER = grades([row("Quiz 1", "Question1", 15, 15), row("Quiz 2", "Question1", 12, 15),
                row("Lab Assignment 1", "Question1", 9, 10)], midterm=80.0)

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
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grade_diff -v`
Expected: ERROR, `ImportError: cannot import name 'diff_grades'`

- [ ] **Step 3: Implement `snapshot` and `diff_grades`**

- An item is new when its score is not None and the old copy has no score for it (missing or None).
- An item has changed when both scores are numbers and they differ.
- `percent` is rounded to one decimal place, or None without `out_of`.

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grade_diff -v`
Expected: PASS (all 3)

- [ ] **Step 5: Commit**

```bash
git add giu_mcp/grading.py tests/test_grade_diff.py
git commit -m "Add the new-grade diff"
```

### Task 4: Local files, and deleting them on logout

**Files:**
- Create: `giu_mcp/grade_store.py`, `tests/test_grade_store.py`
- Modify: `giu_mcp/cli.py:65-67` (`cmd_logout`)

**Interfaces:**
- Consumes: `credentials.config_dir()` and `credentials._write_private(path, text)`.
- Produces:
  - `RULES_MAX_AGE = timedelta(days=183)`.
  - `rules_path() -> Path` and `seen_path() -> Path`, in `config_dir()`.
  - `load_rules(username: str, code: str, current_codes: Iterable[str], now: datetime | None = None) -> dict | None`.
  - `save_rules(username: str, code: str, rules: dict, season: str, current_codes: Iterable[str], now: datetime | None = None) -> dict`. It returns the stored entry, which is the rules plus `saved_at` (ISO UTC, seconds) and `season`.
  - `load_seen(username: str) -> dict | None`. It returns the stored copy including `saved_at`.
  - `save_seen(username: str, snap: dict, now: datetime | None = None) -> None`.
  - `clear() -> list[str]`. It deletes both files and returns the names it deleted.
- Usernames are compared case-insensitively. Course codes are compared with `util.norm_code`.

- [ ] **Step 1: Write the failing tests**

```python
import json, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from giu_mcp import cli, grade_store

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
RULES = {"source": "x", "final_weight": 45.0, "final_minimum": 30.0, "parts": []}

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
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grade_store -v`
Expected: ERROR, `ImportError: cannot import name 'grade_store'`

- [ ] **Step 3: Implement `giu_mcp/grade_store.py`, and extend `cmd_logout`**

- `grading-rules.json` is shaped `{"username": ..., "courses": {CODE: entry}}`, and `grades-seen.json` is `{"username", "saved_at", "midterms", "items"}`.
- A file whose JSON is unreadable, isn't a dict, or belongs to another username counts as empty.
- `save_rules` keeps only entries that are still valid for `current_codes` and `now`, then adds the new one.
- `cmd_logout` calls `grade_store.clear()` after `credentials.clear()`. When it deleted anything, it appends the line `Saved grades and course rules deleted.`

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grade_store -v`
Expected: PASS (all 7)

- [ ] **Step 5: Commit**

```bash
git add giu_mcp/grade_store.py giu_mcp/cli.py tests/test_grade_store.py
git commit -m "Save grading rules and seen grades per account; delete them on logout"
```

### Task 5: Client-aware grade functions and the slide search

**Files:**
- Create: `giu_mcp/grades.py`, `tests/test_grades_tools.py`
- Modify: `giu_mcp/portal.py` (add `grade_courses` after `current_grades`, around line 255)

**Interfaces:**
- Consumes: Tasks 1–4, `portal.current_grades(client, course=None)`, `cms.course_content(client, course)`, `cms.read_file(client, course, content_id, None, 1, max_chars)`, `cms.resolve_course(client, query)`, and `util.match_one` / `split_course`.
- Produces:
  - `portal.grade_courses(client) -> list[dict]`: `[{"code", "course"}]`, read from the `CheckGrade_m.aspx` course dropdown with one GET, `ttl=300`.
  - In `giu_mcp/grades.py` (`client.settings.username` is the account):
    - `grading_pages(text: str) -> list[tuple[int, str]]`: the `--- page N ---` blocks that match `grad|weight` (case-insensitive) and contain `%`, with text stripped and capped at 1500 characters.
    - `new_grades(client) -> dict`: the `diff_grades` result plus `since` (the old copy's `saved_at`, or None). It saves the new copy.
    - `grading_rules(client, course: str) -> dict`:
      - saved: `{course, name, saved: True, rules, portal_rows: [{row, part}], not_counted}`;
      - not saved: `{course, name, saved: False, slide_candidates: [{title, content_id, page, text}], portal_rows: [{row, part: None}], next}`.
    - `save_grading_rules(client, course: str, final_weight: float, parts: list[dict], source: str, final_minimum: float = 30) -> dict`: `{course, saved: True, rules, not_counted}`.
    - `grade_calculator(client, course: str, what_if: dict | None = None) -> dict`: `{course, name, **calculate(...)}`.

- [ ] **Step 1: Write the failing tests**

```python
import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from giu_mcp import grade_store, grades

def row(cat, item, score, out_of):
    return {"category": cat, "item": item, "score": score, "out_of": out_of, "graded_by": ""}

def portal_grades(items, midterm=None):
    return {"midterms": [{"code": "INCS103", "course": "Databases", "midterm_percent": midterm}],
            "courses": [{"code": "INCS103", "course": "Databases", "items": items}]}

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

    def test_save_then_calculate(self):
        parts = [{"name": "Quizzes", "weight": 20, "counted": 2, "match": ["Quiz"]}, {"name": "Midterm", "weight": 35, "midterm": True}]
        with mock.patch.object(grades.portal, "current_grades", return_value=portal_grades([row("Quiz 1", "Q", 8, 10), row("Bonus", "x", 1, 1)], 80.0)):
            saved = grades.save_grading_rules(CLIENT, "INCS103", 45, parts, "Lecture 1, page 2")
            self.assertEqual(saved["not_counted"], ["Bonus / x"])
            r = grades.grade_calculator(CLIENT, "INCS103")
        self.assertEqual(r["so_far"], 36.0)  # quizzes 8.0 + midterm 28.0
        self.assertEqual(r["source"], "Lecture 1, page 2")
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grades_tools -v`
Expected: ERROR, `ImportError: cannot import name 'grades'`

- [ ] **Step 3: Implement `portal.grade_courses` and `giu_mcp/grades.py`**

- Resolve `course` with `match_one(course, portal.grade_courses(client), lambda c: [c["code"], c["course"]], "course")`. Its `ValueError` already lists the choices.
- `current_codes` is every code from `grade_courses`.
- `grade_calculator` loads the saved rules before fetching any grades, so a missing-rules error never touches the portal. `grading_rules` and `save_grading_rules` fetch `portal.current_grades(client, code)` to list the course's rows and the ones not counted.
- The season for `save_rules` is `cms.resolve_course(client, code)["season"]`, or `""` if that raises `ValueError`.
- The slide candidates come from `cms.course_content(client, code)["weeks"][-2:]`. Take at most 4 items that have a `url`, are not videos, and either have a type containing "lecture" or a title matching `intro|outline|overview|plan|syllabus` (case-insensitive). Read each with `max_chars=10**7`, and keep the ones whose `grading_pages` result isn't empty. A failure reading one file skips that file.
- The `next` text: `"No rules saved yet. Read slide_candidates (if any), match each portal row to a part, then ask the student in one message which parts count only their best N items and how many items each part will have. Then call save_grading_rules."`

- [ ] **Step 4: Run the tests and check they pass**

Run: `.venv/Scripts/python.exe -m unittest tests.test_grades_tools -v`
Expected: PASS (all 4)

- [ ] **Step 5: Commit**

```bash
git add giu_mcp/grades.py giu_mcp/portal.py tests/test_grades_tools.py
git commit -m "Add the grade tools' logic and the grading-slide search"
```

### Task 6: Tools, server instructions and prompts

**Files:**
- Modify: `giu_mcp/server.py` (import `grades`; add four tools after `portal_exam_seats`; extend `INSTRUCTIONS`)
- Modify: `giu_mcp/prompts.py` (add two prompts; change `weekly_briefing` step 4)
- Create: `tests/test_server.py`

**Interfaces:**
- Consumes: the `grades.*` functions (Task 5), `_run`, `READ` and `WRITE_LOCAL`.
- Produces:
  - Tools `portal_new_grades() -> dict` (WRITE_LOCAL), `grading_rules(course: str) -> dict` (READ), `save_grading_rules(course: str, final_weight: float, parts: list[dict], source: str, final_minimum: float = 30) -> dict` (WRITE_LOCAL) and `grade_calculator(course: str, what_if: dict[str, float | list[float]] | None = None) -> dict` (READ). Each one is `return await _run(grades.<fn>, ...)`.
  - Prompts `what_do_i_need(course, target="")` and `do_i_need(course, item)`.

- [ ] **Step 1: Write the failing tests**

```python
import asyncio, unittest
from giu_mcp.server import INSTRUCTIONS, mcp

def prompt_text(name, args):
    return asyncio.run(mcp.get_prompt(name, args)).messages[0].content.text

class Registration(unittest.TestCase):
    def test_tools(self):
        names = {t.name for t in asyncio.run(mcp.list_tools())}
        self.assertLessEqual({"portal_new_grades", "grading_rules", "save_grading_rules", "grade_calculator"}, names)
        self.assertEqual(len(names), 18)

    def test_prompts(self):
        prompts = {p.name: p for p in asyncio.run(mcp.list_prompts())}
        self.assertEqual(prompts["what_do_i_need"].title, "What do I need on the final?")
        self.assertEqual(prompts["do_i_need"].title, "Do I need this quiz or assignment?")
        text = prompt_text("do_i_need", {"course": "DSA", "item": "Quiz 3"})
        self.assertIn("Quiz 3", text)
        self.assertIn("grade_calculator", text)
        self.assertIn("grading_rules", prompt_text("what_do_i_need", {"course": "Databases", "target": "B+"}))
        self.assertIn("portal_new_grades", prompt_text("weekly_briefing", {}))

    def test_instructions(self):
        for phrase in ("Never do grade arithmetic yourself", "portal_new_grades only when", "save_grading_rules"):
            self.assertIn(phrase, INSTRUCTIONS)
```

- [ ] **Step 2: Run the tests and check they fail**

Run: `.venv/Scripts/python.exe -m unittest tests.test_server -v`
Expected: FAIL. `grade_calculator` is missing from the tool names, and `KeyError: 'what_do_i_need'`.

- [ ] **Step 3: Add the tools, instructions and prompts**

Tool docstrings are what the model reads. Each opens with one plain sentence: the manifest uses the first paragraph. Beyond that:
- `save_grading_rules` documents every part field (`name, weight, counted, total, match, exclude, unit, midterm`) and says that weights are percentages adding up to 100 with `final_weight`;
- `grade_calculator` documents `what_if`;
- `portal_new_grades` says it marks what it returns as seen.

Replace the last two lines of `INSTRUCTIONS` (the "All tools only read data" line and the `update_notice` line) with this exact text:

```
- All tools only read from GIU; nothing is submitted, registered or paid on the user's behalf.
  A copy of the student's grades and the course rules they confirm are saved on their computer.
- If a result contains `update_notice`, pass it on to the user once, briefly.
- Grade calculations ("what do I need on the final?", "do I need quiz 3?"): call grading_rules.
  If nothing is saved, read its slide_candidates and match each portal row to a part, then ask
  the student in ONE message which parts count only their best N items and how many items each
  part will have. Then call save_grading_rules, then grade_calculator. Never do grade arithmetic
  yourself. Always say which file the weights came from and that ungraded work counts as 0.
- Call portal_new_grades only when the student asks about new grades or asks for the weekly
  briefing; it marks what it returns as seen. For other grade questions use portal_grades.
```

Prompts:
- `what_do_i_need`:
  - It names the flow above and asks for, in order: the source file; the "so far" breakdown per part; what's needed on the final for pass and for `target` (or, if `target` is empty, the letters from the nearest possible one down to pass); the open parts with what each is worth; and the line that ungraded work counts as 0.
  - It tells the model to offer what-ifs.
- `do_i_need(course, item)`:
  - It calls `grade_calculator` for `course` twice more, with the item's part set to 0 and to 100 in `what_if` (plus one middle score, such as 70).
  - Then it explains the part's slots, the score to beat and the effect on the final, and leaves the decision to the student.
  - It mentions rules it can't see (attendance, minimum submissions).
- `weekly_briefing` step 4 becomes: `**Grades**: what's been graded since I last checked (portal_new_grades), and anything worth my attention.`

- [ ] **Step 4: Run all the tests and check they pass**

Run: `.venv/Scripts/python.exe -m unittest discover -s tests -v`
Expected: PASS (all 37)

- [ ] **Step 5: Commit**

```bash
git add giu_mcp/server.py giu_mcp/prompts.py tests/test_server.py
git commit -m "Add the grade tools and the two grade prompts to the server"
```

### Task 7: Live smoke test, README and full check

**Files:**
- Modify: `scripts/smoke_test.py` (patch `grade_store.seen_path` before importing the server; add the calls after `portal_grades`)
- Modify: `README.md`, in these places:
  - the "Your account and your data stay with you" section (about line 33);
  - the tools table (about line 128);
  - the prompts table (about line 150);
  - the logout mention in Troubleshooting.

**Interfaces:**
- Consumes: the four tools from Task 6.

- [ ] **Step 1: Point the smoke test at temporary copies of both files, and add the calls**

- Right after the `GIU_DOWNLOAD_DIR` line, patch both file paths:

  ```python
  from giu_mcp import grade_store  # noqa: E402
  _tmp = Path(tempfile.mkdtemp(prefix="giu-smoke-"))
  grade_store.seen_path = lambda: _tmp / "grades-seen.json"  # never mark real grades as seen
  grade_store.rules_path = lambda: _tmp / "grading-rules.json"  # start with no saved rules
  ```

- After the `portal_grades` block, add these calls:
  - `portal_new_grades` twice: the first result has `first_check` True, the second False;
  - `grading_rules` for the first course: print `saved` and the number of `slide_candidates`;
  - `grade_calculator` for a course with no saved rules (`expect_error=True`).
- Don't call `save_grading_rules` live.

- [ ] **Step 2: Run the live smoke test**

Run: `.venv/Scripts/python.exe scripts/smoke_test.py`
Expected: the last line is `ALL PASSED`, the second `portal_new_grades` shows `first_check` False, and the student's real `%APPDATA%\giu-mcp\grades-seen.json` is untouched (check its modified time before and after).

- [ ] **Step 3: Update the README**

- **Privacy section:** a paragraph that names `grades-seen.json` (the last copy of grades you checked) and `grading-rules.json` (course weights and best-of rules you confirmed). Say that both live in the same folder as the login, belong to one account, are deleted by `giu-mcp logout`, and that removing the extension leaves them in that folder.
- **Tools table:** add rows for `portal_new_grades`, `grading_rules`, `save_grading_rules` and `grade_calculator`.
- **Prompts table:** add rows for `what_do_i_need` ("What do I need on the final?") and `do_i_need` ("Do I need this quiz or assignment?").

- [ ] **Step 4: Run every check**

Run, in order:
- `.venv/Scripts/python.exe -m unittest discover -s tests -v`. Expected: all 37 pass.
- `.venv/Scripts/python.exe -m pyflakes giu_mcp tests scripts`. Expected: no output.
- `.venv/Scripts/python.exe scripts/build_extension.py`. It uses the venv's `uv.exe` and Node's `npx`. Expected: the `mcpb validate` and `pack` succeed, and `dist/extension/manifest.json` lists 18 tools and 7 prompts.

- [ ] **Step 5: Commit**

```bash
git add scripts/smoke_test.py README.md
git commit -m "Smoke-test and document the grade tools"
```
