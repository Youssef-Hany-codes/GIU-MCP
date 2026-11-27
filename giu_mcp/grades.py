"""The grade tools: new grades since the last check, course grading rules, the calculator.

Grades come from the portal, grading weights from the course's slides on the CMS (read
by the AI), and best-of rules from the student. The maths is in grading.py; the saved
files are in grade_store.py. Nothing is sent to GIU.
"""

from __future__ import annotations

import re

from . import cms, grade_store, portal
from .client import GiuClient
from .grading import assign_rows, calculate, diff_grades, part_for, row_text, snapshot, validate_rules
from .util import match_one

PAGE_RE = re.compile(r"^--- (?:page|slide|part) (\d+) ---$", re.M)
GRADING_RE = re.compile(r"grad|weight", re.I)
TITLE_RE = re.compile(r"intro|outline|overview|plan|syllabus", re.I)
PAGE_CAP = 1500
MAX_FILES = 4
NEXT_STEP = (
    "No rules saved yet. Read slide_candidates (if any), match each portal row to a part, then ask "
    "the student in one message which parts count only their best N items and how many items each "
    "part will have. Then call save_grading_rules."
)
NO_SLIDE_STEP = (
    "No rules saved yet, and no grading slide was found in the first two weeks' lecture files. "
    "Ask the student for the weights (or look for the grading slide yourself with cms_course_content "
    "and cms_read_file), together with which parts count only their best N items and how many items "
    "each part will have. Never guess weights. Then call save_grading_rules, with source "
    '"told by the student" if the weights came from them.'
)


def grading_pages(text: str) -> list[tuple[int, str]]:
    """Pages of cms.read_file text that look like a grading scheme (mention grading and a %)."""
    marks = list(PAGE_RE.finditer(text))
    pages = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end() : end].strip()
        if GRADING_RE.search(body) and "%" in body:
            pages.append((int(m.group(1)), body[:PAGE_CAP]))
    return pages


def _username(client: GiuClient) -> str:
    return client.settings.username


def _course(client: GiuClient, course: str) -> tuple[dict, list[str]]:
    """The course on this semester's grades page that `course` names, plus every current code."""
    courses = portal.grade_courses(client)
    pick = match_one(course, courses, lambda c: [c["code"], c["course"]], "course")
    return pick, [c["code"] for c in courses]


def _course_grades(client: GiuClient, code: str) -> tuple[list[dict], float | None]:
    data = portal.current_grades(client, code)
    items = next((c["items"] for c in data["courses"] if c["code"] == code), [])
    midterm = next((m["midterm_percent"] for m in data["midterms"] if m["code"] == code), None)
    return items, midterm


def _slide_candidates(client: GiuClient, code: str) -> list[dict]:
    """Grading-looking pages from the lecture files of the course's first two weeks."""
    try:
        weeks = cms.course_content(client, code)["weeks"][-2:]  # newest first, so these are the oldest
    except ValueError:
        return []
    files = [
        it
        for week in reversed(weeks)
        for it in week["items"]
        if it["url"] and not it["is_video"] and ("lecture" in it["type"].lower() or TITLE_RE.search(it["title"]))
    ][:MAX_FILES]
    found = []
    for it in files:
        try:
            text = cms.read_file(client, code, it["content_id"], None, 1, 10**7)["text"]
        except Exception:  # one unreadable file shouldn't hide the others
            continue
        found += [{"title": it["title"], "content_id": it["content_id"], "page": n, "text": t} for n, t in grading_pages(text)]
    return found


def new_grades(client: GiuClient) -> dict:
    """What was graded since the student last checked; saves the new copy (marks it as seen)."""
    user = _username(client)
    old = grade_store.load_seen(user)
    current = portal.current_grades(client)
    result = diff_grades(old, current)
    grade_store.save_seen(user, snapshot(current))
    if result["first_check"]:
        result["message"] = "Started keeping track of grades. From now on this lists what's new since the last check."
    return {**result, "since": old.get("saved_at") if old else None}


def grading_rules(client: GiuClient, course: str) -> dict:
    """A course's saved grading rules, or the material needed to set them up."""
    pick, codes = _course(client, course)
    code = pick["code"]
    rules = grade_store.load_rules(_username(client), code, codes)
    items, _ = _course_grades(client, code)
    if rules:
        _, not_counted = assign_rows(items, rules["parts"])
        rows = [{"row": row_text(r), "part": part_for(row_text(r), rules["parts"])} for r in items]
        return {"course": code, "name": pick["course"], "saved": True, "rules": rules, "portal_rows": rows, "not_counted": not_counted}
    candidates = _slide_candidates(client, code)
    return {
        "course": code,
        "name": pick["course"],
        "saved": False,
        "slide_candidates": candidates,
        "portal_rows": [{"row": row_text(r), "part": None} for r in items],
        "next": NEXT_STEP if candidates else NO_SLIDE_STEP,
    }


def save_grading_rules(
    client: GiuClient, course: str, final_weight: float, parts: list[dict], source: str, final_minimum: float = 30
) -> dict:
    """Validate and save a course's rules for this semester (replacing any saved before)."""
    rules = validate_rules(final_weight, parts, source, final_minimum)
    pick, codes = _course(client, course)
    code = pick["code"]
    try:
        season = cms.resolve_course(client, code).get("season", "")
    except ValueError:
        season = ""
    entry = grade_store.save_rules(_username(client), code, rules, season, codes)
    items, _ = _course_grades(client, code)
    _, not_counted = assign_rows(items, rules["parts"])
    return {"course": code, "saved": True, "rules": entry, "not_counted": not_counted}


def grade_calculator(client: GiuClient, course: str, what_if: dict | None = None) -> dict:
    """The calculator for one course, from its saved rules and the current portal grades."""
    pick, codes = _course(client, course)
    code = pick["code"]
    rules = grade_store.load_rules(_username(client), code, codes)
    if rules is None:
        raise ValueError(f"No grading rules saved for {code} yet: call grading_rules first")
    items, midterm = _course_grades(client, code)
    return {"course": code, "name": pick["course"], **calculate(rules, items, midterm, what_if)}
