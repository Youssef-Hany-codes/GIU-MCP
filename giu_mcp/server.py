"""MCP server exposing the GIU student portal and CMS as read-only tools."""

from __future__ import annotations

import base64
import functools
from pathlib import Path
from typing import Any, Callable

import anyio
import requests
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import Icon, ToolAnnotations

from . import __version__, cms, grades, portal, prompts, updates
from .client import GiuError, get_client
from .config import ConfigError

INSTRUCTIONS = """\
Tools for the German International University (GIU) student portal (portal.giu-uni.de)
and course management system (cms.giu-uni.de), signed in as the student.

- portal_* tools: schedule, grades, transcript, attendance, exam seats. Grades use the
  German scale: 0.7 (A+) is the best, 4.0 is the lowest pass, 5.0 / F fails. "Fx" in a
  transcript means the course was not passed in that round; a later "Makeup" semester
  lists the retake. Midterm/coursework percentages are out of 100.
- cms_* tools: course materials. Call cms_course_content to see the weeks and items,
  then cms_read_file (text of a PDF/PPTX/DOCX) or cms_download (save to disk).
- Courses can be named by code ("INCS101"), name ("Databases") or CMS id.
- All tools only read from GIU; nothing is submitted, registered or paid on the user's behalf.
  A copy of the student's grades and the course rules they confirm are saved on their computer.
- If a result contains `update_notice`, pass it on to the user once, briefly.
- Grade calculations ("what do I need on the final?", "do I need quiz 3?"): call grading_rules.
  If nothing is saved, read its slide_candidates and match each portal row to a part, then ask
  the student in ONE message which parts count only their best N items and how many items each
  part will have. Then call save_grading_rules, then grade_calculator.
  Never do grade arithmetic yourself. Always say which file the weights came from and that
  ungraded work counts as 0. If a result lists graded rows in not_counted, tell the student
  and ask whether they belong to a part; fix the rules with save_grading_rules.
- Call portal_new_grades only when the student asks about new grades or asks for the weekly
  briefing; it marks what it returns as seen. For other grade questions use portal_grades.
"""

def _icons() -> list[Icon]:
    """The app icon, inlined as a data URI so apps that show server icons can display it."""
    try:
        data = Path(__file__).with_name("icon.png").read_bytes()
    except OSError:
        return []
    src = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    return [Icon(src=src, mime_type="image/png", sizes=["128x128"])]


mcp = MCPServer(
    name="giu",
    title="GIU MCP",
    version=__version__,
    instructions=INSTRUCTIONS,
    website_url="https://github.com/Youssef-Hany-codes/GIU-MCP",
    icons=_icons(),
)

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
WRITE_LOCAL = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True)


async def _run(fn: Callable[..., Any], *args, **kwargs) -> Any:
    """Run a blocking scraper in a worker thread so the server stays responsive.

    Expected failures become ToolError so their message (e.g. the list of valid course
    names) reaches the model; anything else is a crash and stays opaque.
    """
    try:
        result = await anyio.to_thread.run_sync(functools.partial(fn, get_client(), *args, **kwargs))
        if isinstance(result, dict) and (notice := updates.checker.take_notice()):
            result = {**result, "update_notice": notice}  # once per run, when a newer release exists
        return result
    except (ValueError, GiuError, ConfigError) as e:
        raise ToolError(str(e)) from e
    except requests.Timeout as e:
        raise ToolError("The GIU site took too long to answer; try again in a moment.") from e
    except requests.RequestException as e:
        raise ToolError(f"Could not reach the GIU site: {e}") from e


# ============================================================================ portal
@mcp.tool(annotations=READ)
async def giu_profile() -> dict:
    """The signed-in student's name, ID, username, faculty and major."""
    return await _run(portal.profile)


@mcp.tool(annotations=READ)
async def portal_schedule() -> dict:
    """The student's own weekly timetable: for each day, the periods (with times) and the
    course, room, group and session type (Lecture / Tut / Lab) in each."""
    return await _run(portal.my_schedule)


@mcp.tool(annotations=READ)
async def portal_group_schedule(group: str | None = None) -> dict:
    """Timetable of any study group, e.g. "Informatics and Computer Science 3rd".

    Leave `group` empty to list every group that has a timetable.
    """
    if not group:
        return {"groups": await _run(portal.schedule_groups)}
    return await _run(portal.group_schedule, group)


@mcp.tool(annotations=READ)
async def portal_grades(course: str | None = None) -> dict:
    """Current-semester grades: midterm percentage per course, plus every graded quiz,
    assignment and other item (score / out of, and who graded it).

    `course` limits the detail to one course; leave empty for all courses.
    """
    return await _run(portal.current_grades, course)


@mcp.tool(annotations=READ)
async def portal_previous_grades(season: str | None = None, course: str | None = None) -> dict:
    """Coursework and midterm grades of a past season: `season` is a name like "Spring 2026"
    or an id from the list.

    Leave `season` empty to list the seasons available.
    """
    if not season:
        return {"seasons": await _run(portal.previous_seasons)}
    return await _run(portal.previous_grades, season, course)


@mcp.tool(annotations=READ)
async def portal_transcript(year: str | None = None) -> dict:
    """Official transcript: final grade, numeric grade and credit hours per course, grouped
    by semester, plus the cumulative GPA.

    `year` is a study year like "2025-2026"; leave empty for every year the student was
    enrolled (slower: one page per year).
    """
    return await _run(portal.transcript, year)


@mcp.tool(annotations=READ)
async def portal_attendance(course: str | None = None, include_sessions: bool | None = None) -> dict:
    """Attendance: absence warning levels, and attended/absent counts per course.

    With `course`, also lists every session (date, type, group, attended or absent).
    Set `include_sessions` to override that.
    """
    sessions = include_sessions if include_sessions is not None else bool(course)
    return await _run(portal.attendance, course, sessions)


@mcp.tool(annotations=READ)
async def portal_exam_seats() -> list[dict]:
    """Exam hall and seat assignments: course, date, time, hall, seat and exam type."""
    return await _run(portal.exam_seats)


# ============================================================================ grade tools
@mcp.tool(annotations=WRITE_LOCAL)
async def portal_new_grades() -> dict:
    """What has been graded since the student last checked: new scores, changed scores and
    new midterm percentages, compared with the copy of grades saved on this computer.

    Only call it when the student asks about new grades (or for the weekly briefing): it
    saves the new copy, so everything it returns counts as seen. The first call only starts
    keeping track. For other grade questions use portal_grades.
    """
    return await _run(grades.new_grades)


@mcp.tool(annotations=READ)
async def grading_rules(course: str) -> dict:
    """A course's saved grading rules (weights, best-of rules, which portal rows belong to
    which part), or, when none are saved yet, what is needed to set them up.

    When nothing is saved, it returns `slide_candidates` (grading-looking pages from the
    course's first lecture files, with file title, content_id and page) and the course's
    `portal_rows`. Read them, match each row to a part, ask the student in one message
    which parts count only their best N items and how many items each part will have,
    then call save_grading_rules. Rules last until the semester ends.
    """
    return await _run(grades.grading_rules, course)


@mcp.tool(annotations=WRITE_LOCAL)
async def save_grading_rules(
    course: str, final_weight: float, parts: list[dict], source: str, final_minimum: float = 30
) -> dict:
    """Save a course's grading rules on this computer, replacing any saved before (that's
    how the student's corrections are applied). Nothing is sent to GIU.

    - `final_weight`: the final exam's share in percent. Weights are percentages: the
      parts' weights plus final_weight must add up to 100 (30, not 0.3).
    - `parts`: one dict per part of the grade except the final exam, with
      `name`; `weight` (percent); `counted` (how many of its items count: 2 for "best 2
      of 3", or the number of items when all count; required with `match`); `total` (how
      many items there will be, if known); `match` (case-insensitive substrings of the
      portal row text "<category> / <row>", e.g. ["Quiz"] or ["Lab Assignment"]; the
      longest matching pattern wins); `exclude` (substrings of rows to leave out, e.g.
      ["bonus"]); `unit` ("category": a category's rows add up to one item, the default;
      "row": each row is its own item); `midterm` (true for the midterm part, which takes
      the portal's midterm percentage). A part with no match and no midterm flag, like a
      project, counts 0 unless a what-if sets it; if its marks appear on the portal later,
      give it a `match` (with counted 1).
    - `source`: where the weights came from, e.g. "L1a-Introduction, page 33", or
      "told by the student".
    - `final_minimum`: percent needed on the final exam itself to pass (default 30).
    """
    return await _run(grades.save_grading_rules, course, final_weight, parts, source, final_minimum)


@mcp.tool(annotations=READ)
async def grade_calculator(course: str, what_if: dict[str, float | list[float]] | None = None) -> dict:
    """What the student has earned so far in a course, what they need on the final exam to
    pass and for each letter grade, and what each part not graded yet is still worth.

    Uses the rules saved with save_grading_rules (call grading_rules first) and the
    current portal grades. Anything not graded yet counts as 0. `what_if` maps part names
    to percentages, e.g. {"Project": 80} or {"Quizzes": 100}: for a part made of items
    (quizzes, assignments) each value is one more item, such as the next quiz, and a list
    adds several; for other parts it is that part's percentage.
    """
    return await _run(grades.grade_calculator, course, what_if)


# ============================================================================ CMS
@mcp.tool(annotations=READ)
async def cms_courses(all_seasons: bool = False) -> list[dict]:
    """Courses on the CMS (code, name, CMS course_id and season_id).

    By default only the current season; `all_seasons=True` includes past ones.
    """
    return await _run(cms.all_courses if all_seasons else cms.current_courses)


@mcp.tool(annotations=READ)
async def cms_course_content(
    course: str,
    season_id: str | None = None,
    latest_weeks: int | None = None,
    content_type: str | None = None,
    unseen_only: bool = False,
) -> dict:
    """A course's CMS page: the course announcement and, week by week (newest first), the
    week's announcement, description and items (lecture slides, assignments, videos …),
    each with a content_id for cms_read_file / cms_download and whether it was opened.

    Filters: `latest_weeks` (only the N newest weeks), `content_type` (e.g. "Lecture",
    "Assignment", "VoD"), `unseen_only`. `season_id` picks a past season (see cms_courses).
    """
    return await _run(cms.course_content, course, season_id, latest_weeks, content_type, unseen_only)


@mcp.tool(annotations=READ)
async def cms_whats_new() -> dict:
    """Unopened CMS content: count per course and the most recently posted items."""
    return await _run(cms.whats_new)


@mcp.tool(annotations=READ)
async def cms_notifications(limit: int = 30) -> list[dict]:
    """Recent CMS notifications (new weeks, new content, announcements), newest first."""
    return await _run(cms.notifications, limit)


@mcp.tool(annotations=READ)
async def cms_read_file(
    course: str, content_id: int, season_id: str | None = None, start: int = 1, max_chars: int = 40000
) -> dict:
    """Extract the text of a course file (PDF, PPTX, DOCX or plain text) so it can be read,
    summarised or quizzed on. Get `content_id` from cms_course_content.

    Long files come back in parts: pass the returned `next_start` as `start` to continue.
    """
    return await _run(cms.read_file, course, content_id, season_id, start, max_chars)


@mcp.tool(annotations=WRITE_LOCAL)
async def cms_download(
    course: str,
    content_ids: list[int] | None = None,
    week: str | None = None,
    content_type: str | None = None,
    include_videos: bool = False,
    season_id: str | None = None,
    overwrite: bool = False,
) -> dict:
    """Save course files to the local download folder (default ~/Downloads/GIU), organised
    as <course>/<week>/<number - title>. Files already there are skipped unless `overwrite`.

    Pick files with `content_ids`, or filter by `week` (e.g. "2026-11-21"), `content_type`
    (e.g. "Lecture slides"); with no filter, every file of the course is downloaded.
    Videos are skipped unless `include_videos=True`.
    """
    return await _run(cms.download, course, season_id, content_ids, week, content_type, include_videos, overwrite)


prompts.register(mcp)


def main() -> None:
    updates.checker.start()  # background, at most one PyPI request a day
    mcp.run()


if __name__ == "__main__":
    main()
