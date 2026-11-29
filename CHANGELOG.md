# Changelog

What's new in each GIU MCP release, newest first. Each section here becomes the "What's
new" part of that version's [GitHub release](https://github.com/Youssef-Hany-codes/GIU-MCP/releases).

## 0.4.0 (2026-11-29)

- **"What do I need on the final?"** GIU MCP works out what you've earned so far in a
  course, and the score you need on the final exam to pass and for each grade. It takes
  the weights from the course's grading slide on the CMS, asks you once about rules the
  slides leave out (like "best 2 of 3 quizzes"), and remembers them until the semester
  ends. Anything not graded yet counts as 0, and every answer names the file the weights
  came from. You can also ask what-ifs, like "what if I get 80% on the project?".
- **"Do I need quiz 3?"** Shows what one more quiz or assignment can still add, the score
  it has to beat to count, and how it changes what you need on the final.
- **"Any new grades?"** Lists everything graded since you last asked.
- Two new prompts in the menu: *What do I need on the final?* and *Do I need this quiz or
  assignment?*. The weekly briefing now includes new grades.
- `giu-mcp logout` also deletes the saved grades and course rules.
- The update notice now mentions that updating the extension keeps your saved login.

## 0.3.0 (2026-11-27)

- GIU MCP tells you in the chat when a newer version is out, with the steps to update.
  It checks pypi.org once a day; set `GIU_NO_UPDATE_CHECK=1` to turn that off.
- Setups made with `uvx giu-mcp config` now use `uvx giu-mcp@latest`, so they update
  themselves whenever your AI app starts.
- `giu-mcp status` also checks for a newer version.

## 0.2.0 (2026-11-27)

The first public release.

- A one-click Claude Desktop extension (`giu-mcp.mcpb`) with a sign-in form, no terminal
  needed.
- On PyPI, so other AI apps can use `uvx giu-mcp`.
- 14 read-only tools: your profile, schedule, group timetables, grades, past grades,
  transcript, attendance and exam seats from the portal, and your courses, course
  content, what's new, notifications and course files from the CMS.
- Five ready-made prompts: weekly briefing, what's due, quiz me, summarise a lecture and
  exam prep.
