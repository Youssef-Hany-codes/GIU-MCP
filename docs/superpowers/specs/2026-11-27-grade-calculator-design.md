# Grade calculator and new-grade check: design

Status: approved approach, design for review (2026-11-27)

## Why

GIU students keep opening the portal to see whether a new grade is out, and they work
out by hand what they need on the final exam. GIU MCP already reads the portal grades.
The other half, each course's grading weights, is on a "Tentative grading" slide in the
course's first lecture on the CMS. Rules the slides leave out, such as "best 2 of 3
quizzes", only the student knows.

Success means a student can ask "any new grades?" or "what do I need on the Databases
final for a B+?" or "do I need quiz 3?" and get a correct answer that says where its
numbers came from. The arithmetic is done in code, not by the model.

## Goals

1. **New grades in chat.** List everything graded since the student last checked, and
   mention new grades without being asked the next time the student uses GIU MCP.
2. **Course grading rules, saved per semester.** Weights, best-of rules, item counts and
   which portal names belong to which part, saved on the student's computer until the
   semester ends (the course leaves the portal's current-grades list).
3. **Final-exam calculator.** What has been earned so far, what the student needs on
   the final to pass and to reach each letter grade, what each open part is still
   worth, and what-ifs.
4. **"Do I need quiz 3 / assignment 3?"** What one more quiz or assignment can still
   change.
5. **Two new prompts**, "What do I need on the final?" and "Do I need this quiz or
   assignment?", next to the existing five.

## Non-goals

- Desktop or phone notifications. The student chose "in chat for now". They may come
  later as an opt-in background check.
- Past semesters. The calculator covers the current semester only.
- Predicting the official final grade or GPA. Transcript and GPA stay as they are.
- Reading the grading slides in code. The model reads them.

## Anti-goals (failure even if it "works")

- Numbers that look exact but rest on an assumption the student can't see. Every
  answer names the file the weights came from and lists what isn't graded yet.
- Assuming best-of rules for everyone. Other faculties may differ, and a wrong default
  quietly gives wrong numbers.
- Counting anything not graded yet as anything other than zero.
- The model doing the arithmetic itself.
- Sending anything to GIU. All tools stay read-only toward GIU.

## Constraints

- An MCP server only runs while the AI app is open, and it only answers tool calls. It
  can't message the student on its own.
- The new local files go in `credentials.config_dir()`, the same folder as the saved
  login and `update-check.json`. They hold grades, so write them owner-only, the way
  `credentials.py` writes its file fallback, and atomically (temp file + replace).
  Never write them into the project folder.
- It has to work in every MCP client. The model asks the student in chat; there is no
  MCP elicitation (server-side forms), because only some clients support it.
- Python 3.11+, existing dependencies only.
- Errors the model should see are raised as `ValueError`. `server._run` turns them into
  `ToolError`, as for every other tool.
- `scripts/build_extension.py` generates the extension manifest's tool and prompt lists
  from the server, so new tools need no manifest edits. The README tables do need
  updating.
- Known gotcha: setting `GIU_CONFIG_DIR` in tests hides the keyring login, because the
  username lives in `account.json` in that folder. Tests patch the new file paths
  instead.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| **A. Saved rules + calculator in code.** The model reads the slide, matches portal names to the slide's parts and asks the student about best-of rules. The server saves the rules and does all the math. | Four new tools and one new module. The numbers are exact, and the rules survive between chats. | **Chosen** |
| B. Stateless calculator. The model passes weights, rules and scores on every call. | Nothing saved: rules are forgotten in every new chat, and the model ends up doing parts of the math. | Rejected |
| C. The server parses the slides itself, with regexes for "NN% for X". | Every course words it differently, and best-of rules aren't on the slides anyway, so the model has to be involved regardless. The server only *locates* the likely slide (see `grading_rules`). | Rejected |
| D. The server asks the student through an MCP elicitation form. | Not supported in every client. Asking in chat works everywhere. | Rejected |

## Rules the student set

**GIU scale** (from the faculty's grading slide; a constant in code):

| Letter | Numeric | From |
|---|---|---|
| A+ | 0.7 | 94% |
| A | 1.0 | 90% |
| A- | 1.3 | 86% |
| B+ | 1.7 | 82% |
| B | 2.0 | 78% |
| B- | 2.3 | 74% |
| C+ | 2.7 | 70% |
| C | 3.0 | 65% |
| C- | 3.3 | 60% |
| D+ | 3.7 | 55% |
| D | 4.0 | 50% |
| F | 5.0 | below 50% |

**Passing a course** takes at least **30% on the final exam** and at least **50%
overall**. Both are defaults in code. A course's rules may override the final-exam
minimum (`final_minimum`, default 30); this override is the builder's addition, in
case a course differs.

**Anything not graded yet counts as zero, everywhere.** This covers the "so far"
total, the final-exam numbers, the project, empty best-of slots, and a midterm that
isn't out yet. Answers include what each open part is still worth, so early-semester
numbers aren't misleading.

**Best N of M.** A part of weight W that counts its best N items has N slots, each
worth W/N. Graded items are ranked by percentage and fill the slots best-first. Empty
slots count as zero. Items count equally whatever their "out of" is (builder's call;
it matches how "best 2 of 3" works in practice). For a part where every item counts,
N is the number of items there will be. The model asks the student if it isn't known.

## Where the data comes from

**Portal grades:** `portal.current_grades(client)` returns

```python
{"midterms": [{"code": "INCS103", "course": "Databases", "midterm_percent": 72.5}],
 "courses": [{"code": "INCS104", "course": "...", "items": [
     {"category": "Quiz 1", "item": "Question1", "score": 14.0, "out_of": 20.0, "graded_by": "..."},
     {"category": "Quiz 2", "item": "Question1", "score": None, "out_of": 20.0, "graded_by": ""}]}]}
```

- `score: None` means listed but not graded. Future items are often missing entirely.
- **What counts as one quiz or assignment varies.** Usually it's one portal
  *category* ("Quiz 1") holding one or more question rows, summed as
  sum(score) / sum(out_of). Some courses list several assignments as *rows* of one
  category, for example `"SM Assignments"` with rows "problem solving", "oral
  discuss 1", and so on. So each part of the rules says whether one item is a
  category or a row.
- The midterm percentage comes from the separate `midterms` list.
- Stray rows can sit inside a category that otherwise belongs to a part. In Winter
  2026, `"SM Assignments"` holds a `"bonus"` row out of 1.5 next to the real
  assignments. So matching works on rows, not just categories (see the rules format),
  and rows like that are reported as not counted. They are never silently added.

**Grading slides:** examples from Winter 2026.

- Databases, "L1a-Introduction", last page: "Tentative Grading … 5% for assignments,
  10% for quizzes, 30% for project, 25% for mid-term exam, 30% for Final exam".
- Data Structures, "Lecture 1", page 2: "Tentative grading … 10% for assignments
  (theoretical), 20% for quizzes, 25% for mid-term exam, 45% for final exam". This file
  was first uploaded in 2022.

Both are week-1 lecture slides. `cms.course_content` lists weeks newest first.
`cms.read_file` returns text split into `--- page N ---` blocks.

**Semester:** the portal's current-grades page lists only this semester's courses, and
it is where the calculator's grades come from. So "the semester ended" means the
course is no longer on that list (see Local files). The CMS season (for example `"70"`
/ `"Winter 2026"`) is stored for information only. Nothing establishes whether the CMS
moves to the next season before finals are over, so the reset doesn't depend on it.

## Design

### New module `giu_mcp/grading.py`

It holds the pure functions, so they can be tested without a network: rule
validation, matching portal items to parts, the calculator and the snapshot diff.
Storage helpers live here too, or in a small module next to it (builder's call).

### Local files (in `config_dir()`)

- `grades-seen.json`: the last copy of grades the student has seen:
  `{"username": "...", "saved_at": iso, "midterms": {code: pct}, "items": {code: {"<category>|<item>": score}}}`
- `grading-rules.json`: `{"username": "...", "courses": {"INCS103": {...rules...}}}`.
  Each course's rules carry `saved_at` and the CMS `season` they were saved in.
- **When saved rules are used.** They count only while that course is on the portal's
  current-grades list *and* were saved less than 6 months ago. Otherwise they're
  dropped and the flow starts again: slide, then the student. This is what "saved until
  the semester ends" means. The 6 months covers a course that comes back with the same
  code in a later semester (a retake) before GIU MCP has seen it disappear.
- **Whose files they are.** Both files store the username of the account that wrote
  them. If the signed-in username is different, they're ignored and replaced, so a
  second student on the same computer never sees the first student's grades or rules.
- **Logout.** `giu-mcp logout` deletes both files along with the saved login
  (`cli.py`). The README's privacy section names the two files and their folder.
  Extension users can also delete that folder, because removing the extension doesn't.

### Rules format (one course)

```json
{
  "source": "L1a-Introduction (content 110819), page 33",
  "final_weight": 30,
  "final_minimum": 30,
  "parts": [
    {"name": "Assignments", "weight": 5,  "counted": 2, "total": 3, "match": ["Lab Assignment"], "exclude": ["bonus"], "unit": "category"},
    {"name": "Quizzes",     "weight": 10, "counted": 2, "total": 3, "match": ["Quiz"],           "unit": "category"},
    {"name": "Project",     "weight": 30},
    {"name": "Midterm",     "weight": 25, "midterm": true}
  ],
  "saved_at": "2026-11-27T19:00:00"
}
```

- `source`: free text naming the file and page, or `"told by the student"`.
- `match`: case-insensitive substrings tested against each portal row's text
  `"<category> / <row>"`, for example `"SM Assignments / oral discuss 1"`. A row goes to
  the part with the longest matching pattern, so "Lab Assignment" beats "Assignment".
- `exclude` (optional): substrings tested against the same text. Matching rows are left
  out of that part and listed under `not_counted`, for example a `"bonus"` row inside an
  assignments category.
- `unit`: `"category"` (default) sums a category's remaining rows into one item.
  `"row"` makes each row its own item.
- `counted` (N) is required when `match` is set. `total` (M) is optional. When known,
  it gives "items left" (M minus graded).
- A part with no `match` and no `midterm` flag has no portal marks: 0 until a what-if
  sets it.
- Validation on save, each failure a clear `ValueError`:
  - the part weights plus `final_weight` add up to 100 (±0.5);
  - names are unique;
  - `counted` ≥ 1, and `total` ≥ `counted` when given;
  - there is at most one midterm part;
  - a part with `match` has `counted`.

### Tools (registered in `server.py`)

1. **`portal_new_grades()`** (`WRITE_LOCAL`: it updates the local copy)
   - It compares `current_grades` with `grades-seen.json`. It reports items whose
     score went from missing or `None` to a number, scores that changed (old → new),
     and new or changed midterm percentages, each with course, category, item,
     score/out_of and percent, plus `since` (the last check).
   - It then saves the new copy.
   - The first run has no copy yet. It saves one and returns
     `{"started_tracking": true, "graded_items": n}` with a short message, without
     listing everything as new.

2. **`grading_rules(course)`** (`READ`)
   - **Saved:** it returns the rules, the course's portal categories with the part
     each maps to, and the ones that map to nothing.
   - **Not saved:** it returns `{"saved": false, "slide_candidates": [...],
     "portal_categories": [...]}` plus a one-line "what to do next". The candidates
     come from the two oldest weeks: at most 4 files of type "Lecture…", or with a title
     like intro/outline/overview/plan/syllabus. Each is read fully with `cms.read_file`.
     A page is returned when it matches `grad|weight` and contains `%`, as
     `{title, content_id, page, text}`, with text capped at about 1500 characters per
     page.
   - If no candidate is found, it says so, and the model asks the student for the
     weights.

3. **`save_grading_rules(course, final_weight, parts, source, final_minimum=30)`**
   (`WRITE_LOCAL`)
   - It validates the rules and saves them with `saved_at`, the course's CMS season and
     the username.
   - It returns the saved rules plus any portal categories that still map to nothing.
   - Calling it again for the same course replaces the rules. That's how the student's
     corrections ("DSA quizzes are best 3 of 4") are applied.

4. **`grade_calculator(course, what_if=None)`** (`READ`)
   - **No rules saved:** it raises `ValueError("No grading rules saved for X yet: call
     grading_rules first")`.
   - **`what_if`:** `{part name: percent or [percents]}`, with part names
     case-insensitive. For a part with items, each value is one more item (the next
     quiz). It fills an empty slot or competes with the graded ones. For a part
     without items (project) or the midterm, the value is that part's percentage.
   - **Returned (shape is the builder's call, content is not):**
     - `source`;
     - per part: weight, counted/total, each item's percent and whether it counts,
       open slots, points earned, maximum points;
     - `so_far` (points earned) and `so_far_out_of` (100 minus the final weight);
     - `final`: weight, minimum, and for "pass" and each letter the percent needed
       on the final. The needed value is `max(minimum, (target − so_far) / final_weight × 100)`,
       with `possible: false` above 100;
     - `open`: each part or slot not graded yet, its weight, and how many points each
       10% on it lowers the final-exam requirement (`slot_weight × 10 / final_weight`).
       For a best-of part whose slots are all full, the lowest counted percent (the
       score to beat) and the most it can still gain;
     - `not_counted`: portal categories or rows that match no part;
     - `assumptions`: always includes "anything not graded yet counts as 0";
     - the `what_if` that was applied.
   - Values are rounded to one decimal place in the output only.

### New-grade mention without being asked

- `_run` already attaches `update_notice` once per run. Grades work the same way, with
  a time limit: on a tool call, if no grade check has run in this server run or the last
  one was over 3 hours ago, start a background check (builder's call on the 3 hours).
- In Claude Desktop the server stays up across chats, so "once per run" alone would
  mean once per app launch.
- Skip it when the tool itself is `portal_grades` or `portal_new_grades`.
- The check diffs against `grades-seen.json`. If anything is new, the next dict result
  carries `grades_notice` (short text: "2 new grades: DSA Quiz 2 16/20, …"), and the
  copy is updated. Mentioned counts as seen.
- With no saved copy yet, it creates one silently.
- `GIU_NO_GRADE_CHECK=1` turns it off (builder's call, mirrors `GIU_NO_UPDATE_CHECK`).
- The check shares the `GiuClient`, whose RLock serialises it with the student's own
  call. That's acceptable.

### Server instructions (`INSTRUCTIONS`) additions

- For "what do I need" questions:
  1. Call `grading_rules`.
  2. If nothing is saved, read the slide candidates and match the portal categories to
     the slide's parts.
  3. Ask the student in **one** message whether any part counts only its best N items
     and how many items each part will have.
  4. Then call `save_grading_rules`, then `grade_calculator`.
- Never do grade arithmetic yourself; use `grade_calculator`.
- Always say which file the weights came from and that ungraded work counts as 0.
- If a result contains `grades_notice`, tell the student once, briefly.
- Update the read-only line: nothing is ever sent to GIU. A copy of the grades and the
  course rules the student confirms are saved on their computer.

### Prompts (`prompts.py`)

- **`what_do_i_need(course, target="")`**, "What do I need on the final?"
  - It follows the flow above, then shows: the source file, the "so far" breakdown,
    what's needed for pass and for `target` (or the nearest few letters if none is
    given), the open parts with what each is worth, and the zero assumption.
- **`do_i_need(course, item)`**, "Do I need this quiz or assignment?"
  - It runs `grade_calculator` with and without what-ifs for the part that item belongs
    to (0, a middle score, 100).
  - It explains the state of that part's slots, the score to beat, and the effect on
    what's needed in the final.
  - Then it leaves the decision to the student, and mentions rules it can't see, such
    as attendance or minimum-submission rules.
- **`weekly_briefing`**: step 4 uses `portal_new_grades` instead of `portal_grades`.

### Worked example (made-up numbers, for tests)

**Rules:**
- quizzes 20%, best 2 of 3;
- assignments 10%, best 2 of 4;
- midterm 25%;
- final 45%.

**Grades:**
- Quiz 1 is 80%; the other quizzes aren't out;
- assignments are 100%, 80% and 100%;
- the midterm is 90%.

**Points so far:**
- quizzes (80 + 0) / 2 × 20% = 8.0;
- assignments (100 + 100) / 2 × 10% = 10.0;
- midterm 22.5.

That's 40.5 out of 55.

**Needed on the final:**
- pass: (50 − 40.5) / 0.45 = 21.1, so the 30% minimum applies;
- B+: (82 − 40.5) / 0.45 = 92.2%;
- A: 110.0%, which is not possible.

**Open:** one quiz slot worth 10%. Each 10% on it lowers the final requirement by
2.2 points. The assignment slots are full, the lowest counted is 100%, and one
assignment is left that cannot help.

**What-if `{"Quizzes": 100}`:** so far 50.5. B+ needs 70.0% and A needs 87.8%.

**Best-of with full slots:** quizzes graded 80% and 60%. Quiz 3 replaces the 60% if it
scores higher. The most it can gain is (100 − 60) × 10% = 4 points, which lowers the
final requirement by 8.9 points.

### Tests and docs

- **Offline tests** for `grading.py`:
  - the worked example;
  - count-all parts;
  - a project at 0 and with a what-if;
  - the 30% minimum binding;
  - "not possible" above 100%;
  - longest-match mapping, and `unit: "row"`;
  - validation errors;
  - expiry when the course leaves the portal list or the rules pass 6 months;
  - files written by another username being ignored;
  - `exclude` rows;
  - the snapshot diff: first run, new, changed, midterm.
  - The test framework is the builder's call (a uv dev dependency is fine).
- **`scripts/smoke_test.py`:** live, read-only calls of `portal_new_grades` and
  `grading_rules`, on top of the existing checks.
- **README:**
  - the tools table (4 new) and prompts table (2 new);
  - the privacy section: the two new local files and what's in them;
  - the settings table: `GIU_NO_GRADE_CHECK`.

## Left to the builder

- Module layout.
- Exact field names in tool outputs.
- Docstrings.
- Thread and locking details.
- The 3-hour re-check interval.
- The test framework.
- How the slide search ranks candidates.

The rules in "Rules the student set" and the behaviour described for each tool are
fixed. The version bump (0.4.0) and the release are separate steps the student starts.
