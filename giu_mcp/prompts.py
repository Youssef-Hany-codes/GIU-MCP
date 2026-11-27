"""Ready-made prompts. Apps that support MCP prompts show them as menu or slash commands
(e.g. Claude Desktop's "+" menu, `/mcp__giu__weekly_briefing` in Claude Code)."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

Course = Annotated[str, Field(description='Course code or name, e.g. "INCS101" or "Databases"')]


def register(mcp) -> None:
    @mcp.prompt(
        name="weekly_briefing",
        title="Weekly briefing",
        description="Classes, deadlines, new CMS content, grades, attendance warnings and exams, in one summary.",
    )
    def weekly_briefing() -> str:
        return """Give me my GIU weekly briefing. Use the GIU tools to gather it, then keep it short and easy to scan:

1. **Classes**: from portal_schedule, my classes for today and the coming days, with times and rooms. Point out anything unusual, like a free day.
2. **Deadlines and announcements**: read the course announcement and the newest week of every current course (cms_courses, then cms_course_content with latest_weeks=1). List every deadline, quiz or exam you find, soonest first, with the date and course.
3. **New on the CMS**: what's new or not opened yet (cms_whats_new).
4. **Grades**: what's been graded since I last checked (portal_new_grades), and anything worth my attention.
5. **Attendance**: any absence warnings (portal_attendance).
6. **Exams**: exams still ahead, with date, hall and seat (portal_exam_seats).

End with the three most important things for me to do this week."""

    @mcp.prompt(
        name="whats_due",
        title="What's due",
        description="Every upcoming deadline, quiz and exam across your courses, as a dated table.",
    )
    def whats_due() -> str:
        return """What do I need to do soon? Go through the course announcement and the two newest weeks of every current course (cms_courses, then cms_course_content with latest_weeks=2), plus recent CMS notifications (cms_notifications).

List every assignment, quiz, exam and submission deadline you find as a table: date, course, what it is, and where or how to submit. Sort by date, flag anything due in the next 48 hours, and say clearly when a date is unclear or only implied."""

    @mcp.prompt(
        name="quiz_me",
        title="Quiz me",
        description="Quizzes you one question at a time on a lecture or topic, using the real course material.",
    )
    def quiz_me(
        course: Course,
        topic: Annotated[str, Field(description="Lecture or topic to cover (default: the most recent lecture)")] = "",
    ) -> str:
        target = topic.strip() or "the most recent lecture"
        return f"""Quiz me on {target} from my {course} course.

First find the matching material with cms_course_content (lecture slides, notes or tutorial sheets) and read it with cms_read_file. Then quiz me:
- Ask one question at a time and wait for my answer before going on.
- Mix multiple choice, short answer and small problems, getting harder as I go.
- After each answer, tell me whether I'm right and explain briefly, citing the slide or page.
- Keep score. After 10 questions, or when I say stop, summarise what I should review.

Only ask about what's in the course material."""

    @mcp.prompt(
        name="summarize_lecture",
        title="Summarise a lecture",
        description="Main ideas, definitions, a worked example and self-check questions for one lecture.",
    )
    def summarize_lecture(
        course: Course,
        lecture: Annotated[str, Field(description="Lecture title or number (default: the most recent lecture)")] = "",
    ) -> str:
        target = lecture.strip() or "the most recent lecture"
        return f"""Summarise {target} from my {course} course.

Find it with cms_course_content and read the whole file with cms_read_file (keep calling it with next_start until you reach the end). Then give me:
- the main ideas, in plain words
- key definitions and formulas
- one worked example
- the points that look most likely to come up in an exam
- 5 quick self-check questions, with the answers at the very end"""

    @mcp.prompt(
        name="exam_prep",
        title="Exam prep plan",
        description="A day-by-day study plan for a course's exam, built from your exam seat, materials and grades.",
    )
    def exam_prep(
        course: Course,
        exam_date: Annotated[str, Field(description="Exam date, if it isn't on the portal yet")] = "",
    ) -> str:
        when = (
            f"The exam is on {exam_date.strip()}."
            if exam_date.strip()
            else "Look up the exam date, time, hall and seat with portal_exam_seats."
        )
        return f"""Help me prepare for my {course} exam. {when}

- List every lecture, tutorial and assignment topic so far from cms_course_content.
- Check my grades in this course with portal_grades to see where I'm weaker.
- Build a day-by-day study plan up to the exam that covers each topic at least once, puts more time on my weak spots, and leaves the last day for review. Name the exact CMS files to read each day.

Ask me how many hours a day I can study before you finalise the plan."""

    @mcp.prompt(
        name="what_do_i_need",
        title="What do I need on the final?",
        description="What you need on a course's final exam to pass or reach a grade, from your real grades and the course's grading rules.",
    )
    def what_do_i_need(
        course: Course,
        target: Annotated[str, Field(description='Grade you are aiming for, e.g. "B+" (default: show the realistic options)')] = "",
    ) -> str:
        aim = (
            f"for a {target.strip()}"
            if target.strip()
            else "for each grade from the best one still possible down to a pass"
        )
        return f"""What do I need on the final exam of my {course} course to pass, and {aim}?

1. Call grading_rules for {course}. If no rules are saved yet, read its slide_candidates, match each portal row to a part of the grade, and ask me in ONE message which parts count only their best N items (for example "best 2 of 3 quizzes") and how many items each part will have. Then save them with save_grading_rules.
2. Call grade_calculator for {course}. Never do the arithmetic yourself.
3. Show me, in this order:
   - which file and page the weights came from;
   - what I've earned so far, part by part;
   - the percentage I need on the final to pass, and {aim};
   - the parts not graded yet and how much each is still worth;
   - any graded rows listed in not_counted, asking me whether they belong to a part;
   - a reminder that anything not graded yet counts as 0.
4. Offer to work out what-ifs, like "what if I get 80% on the project?"."""

    @mcp.prompt(
        name="do_i_need",
        title="Do I need this quiz or assignment?",
        description="What one more quiz or assignment can still change in a course, so you can decide whether to take it.",
    )
    def do_i_need(
        course: Course,
        item: Annotated[str, Field(description='The quiz or assignment, e.g. "Quiz 3" or "Assignment 3"')],
    ) -> str:
        return f"""Do I need {item} in my {course} course?

1. Call grading_rules for {course} (set the rules up first if none are saved, asking me in ONE message about best-of rules and item counts), and find the part that {item} belongs to.
2. Call grade_calculator for {course} without a what-if, then with that part set to 0, 70 and 100 in what_if. Never do the arithmetic yourself.
3. Explain:
   - how many slots that part has, which are filled, and the score {item} would have to beat to count;
   - how much {item} can still add to my grade;
   - how it changes the percentage I need on the final to pass and for the next grades up.
4. If not_counted lists graded rows, tell me and ask whether they belong to a part.
5. Leave the decision to me. Mention that there may be rules you can't see, like attendance or a minimum number of submissions."""
