![sayclick — Say it. It clicks.](../assets/banner.svg)

# sayclick in action

**Say it. It clicks.** sayclick is an open-source voice and screen agent for
your own computer. You say what you want done, sayclick looks at your screen,
asks a vision model of your choice for a short plan, and then carries it out one
small, validated click, scroll, or keystroke at a time. It works with
OpenAI-compatible APIs, Anthropic, a local Ollama server, or a fully offline
mock backend, and every run writes a JSONL trace you can replay.

This page shows what that feels like in practice: what the tool prints, five
concrete ways people use it, and transcripts of "say it, it clicks" from first
word to final `done`.

## What it does, in one terminal

Under the hood there are two model calls: a **planner** that turns your goal
into a few verifiable milestones, and a **fast path** that picks exactly one
micro-action per fresh screenshot. You do not have to configure either to try
the tool. This is the verbatim output of `sayclick run "Open the demo folder and
verify the results" --mock`, which runs offline with a deterministic three-step
simulation, no key, and no screen access:

```text
$ sayclick run "Open the demo folder and verify the results" --mock
[start] backend=mock | mode=mock | dry-run=yes | planner=mock-planner | fast=mock-fast
[frame] 960x540 via synthetic (13.5 KB, image/png)
[plan] 3 step(s) - Simulated 3-step desktop task (mock backend, dry-run only).
  1. Hover the demo folder icon  [hint: move (0.42, 0.36)]
  2. Click the demo folder icon  [hint: click left (0.42, 0.36)]
  3. Scroll the file list to verify the result  [hint: scroll down 3 (0.55, 0.62)]
[step 1/3] decide: move (0.42, 0.36) - Simulated fast-path: move advances step 1 (Hover the demo folder icon).
[DRY-RUN] would move pointer to (0.42, 0.36) -> pixel (403, 194)
[step 2/3] decide: click left (0.42, 0.36) - Simulated fast-path: click advances step 2 (Click the demo folder icon).
[DRY-RUN] would click left at (0.42, 0.36) -> pixel (403, 194)
[step 3/3] decide: scroll down 3 (0.55, 0.62) - Simulated fast-path: scroll advances step 3 (Scroll the file list to verify the result).
[DRY-RUN] would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)
[final check] fast-path -> done - All planned steps are complete; simulated goal satisfied.
[finish] completed - 3 action(s), 3 step(s), 0.39s | trace: traces\run-20261225-034254-8281eb.jsonl
```

Read it top to bottom and you can see the whole design: the mode is announced
before anything happens, the plan is printed in full, each decision states its
reason, each action prints the normalized coordinate and the pixel it resolves
to, and the run ends with an explicit final check and a trace path.

Run it live and two lines change: `mode=live` / `dry-run=no` in `[start]`, and
instead of `[DRY-RUN] would ...` you get a line like
`[action] click left at (0.412, 0.088) -> pixel (527, 64) (driver=pyautogui, 410 ms)`.

### About the transcripts on this page

- The mock run above and the `sayclick doctor` / `replay` output elsewhere in
  the docs were captured from sayclick 0.1.0 running on Windows 11.
- The five scenarios below use the **real terminal line formats** printed by
  `sayclick` (`[voice]`, `[start]`, `[frame]`, `[plan]`, `[step n/m]`,
  `[DRY-RUN]` / `[action]`, `[final check]`, `[finish]`). The plans, reasons,
  timings, and file names in them are representative examples of real runs;
  exact wording and step counts vary with the model, backend, and screen.
- Every scenario follows the same rule: **dry-run first, live second, Esc
  within reach.**

## Scenario 1 — The Desktop reset

**Who:** a freelancer whose Desktop has collected three weeks of loose files.
**The ask (spoken):** "Tidy the loose files on my Desktop into Documents,
Images, Archives, and To Review. Don't delete anything, and save a report when
you're done."

Loose files on a desktop are a perfect screen task: there is no CLI for "sort
what I can see into folders by type", the layout is visual, and every move is
easy to verify. It is also a task where a mistake is expensive, so the session
starts in dry-run.

```text
$ sayclick voice --seconds 12 --backend openai --dry-run
[voice] Heard: "tidy the loose files on my desktop into documents images archives and to review don't delete anything and save a report when you're done"
[start] backend=openai | mode=dry_run | dry-run=yes | planner=gpt-4.1-mini | fast=gpt-4.1-nano
[frame] 1280x720 via pillow (131.7 KB, image/jpeg)
[plan] 5 step(s) - Create four category folders on the Desktop, move loose files by type without deleting anything, then write a report.
  1. Create the Documents, Images, Archives, and To Review folders on the Desktop  [hint: click right (0.08, 0.20)]
  2. Move document files into Documents  [hint: click left (0.29, 0.44)]
  3. Move image files into Images  [hint: click left (0.47, 0.44)]
  4. Move archives into Archives and remaining loose files into To Review  [hint: click left (0.31, 0.62)]
  5. Write desktop-tidy-report.md listing every moved and skipped file  [hint: wait 0.5s]
[step 1/5] decide: click right (0.08, 0.20) - The Desktop background is empty here; right-clicking opens the context menu to create the first folder.
[DRY-RUN] would click right at (0.08, 0.20) -> pixel (102, 144)
[step 1/5] decide: type "Documents" - The New Folder item is highlighted; typing the name now creates the first destination folder.
[DRY-RUN] would type "Documents"
[step 2/5] decide: click left (0.29, 0.44) - This is the first loose PDF; selecting it is the first step before cutting it with Ctrl+X for Documents.
[DRY-RUN] would click left at (0.29, 0.44) -> pixel (371, 316)
...
[finish] budget_exhausted - 12 action(s), 2 step(s), 24.31s | trace: traces/run-20261225-091502-7c1e2a.jsonl | max-step budget of 12 action(s) reached before completion
```

The dry-run did its job: it showed that a five-step plan needs more than the
default 12 actions because every folder rename and file move takes several
clicks. Two adjustments come straight out of reading the trace: give the live
run more room with `--max-steps 30`, and raise the per-milestone allowance with
`SAYCLICK_MICRO_STEPS_PER_PLAN_STEP=8` so a milestone may move a batch of files
instead of stalling after three clicks. The live goal also names every
destination folder explicitly, which makes the planner's steps more concrete:

```bash
SAYCLICK_MICRO_STEPS_PER_PLAN_STEP=8 sayclick run "Tidy the loose files on my Desktop into Documents, Images, Archives, and To Review without deleting anything, and save desktop-tidy-report.md on the Desktop" --backend openai --live --max-steps 30
```

```text
[start] backend=openai | mode=live | dry-run=no | planner=gpt-4.1-mini | fast=gpt-4.1-nano
[plan] 5 step(s) - Create four category folders on the Desktop, move loose files by type without deleting anything, then write a report.
  1. Create the Documents, Images, Archives, and To Review folders on the Desktop  [hint: click right (0.08, 0.20)]
  2. Move document files into Documents  [hint: click left (0.29, 0.44)]
  ...
[step 1/5] decide: click right (0.08, 0.20) - Empty Desktop area; opening the context menu to create the first folder.
[action] click right at (0.08, 0.20) -> pixel (102, 144) (driver=pyautogui, 307 ms)
[step 1/5] decide: click left (0.14, 0.31) - The "New" submenu is open; Folder is the third item.
[action] click left at (0.14, 0.31) -> pixel (179, 223) (driver=pyautogui, 289 ms)
[step 1/5] decide: type "Documents" - The new folder name is selected; typing replaces it.
[action] type "Documents" (driver=pyautogui, 846 ms)
[step 1/5] decide: key enter - Confirming the folder name.
[action] press enter (driver=pyautogui, 274 ms)
[step 2/5] decide: click left (0.29, 0.44) - Selecting the first loose PDF before moving it.
[action] click left at (0.29, 0.44) -> pixel (371, 316) (driver=pyautogui, 294 ms)
...
[final check] fast-path -> done - Four category folders exist on the Desktop, the loose files have moved into them, and desktop-tidy-report.md is open with one line per moved or skipped file.
[finish] completed - 27 action(s), 5 step(s), 74.02s | trace: traces/run-20261225-092118-4d91be.jsonl
```

**What made it work:** the goal names the exact folders, the exact file types,
and the negative constraint ("without deleting anything"). The recipe version
of this task lives in [`extras/recipes/desktop-janitor.json`](../extras/recipes/desktop-janitor.json),
and the top rule from its safety notes is the one that mattered: back up
anything important first, and review the dry-run plan before letting the agent
move files.

## Scenario 2 — The invoice that needs a name

**Who:** anyone who has ever stared at a PDF called `scan_2026-11-04_0012.pdf`.
**The ask (spoken):** "Open the Invoices folder on my Desktop and rename the
newest PDF to 2026-11-paid."

This is the classic thirty-second voice task: too small to automate, too fiddly
to enjoy. With a local Ollama backend, the screenshot never leaves the laptop.

```text
$ sayclick voice --seconds 6 --backend ollama --live --max-steps 10
[voice] Heard: "open the invoices folder on my desktop and rename the newest pdf to 2026 11 paid"
[start] backend=ollama | mode=live | dry-run=no | planner=qwen2.5vl:7b | fast=qwen2.5vl:3b
[frame] 1280x720 via pillow (128.4 KB, image/jpeg)
[plan] 4 step(s) - Open the Invoices folder, locate the newest PDF, rename it to 2026-11-paid, and confirm the new name is visible.
  1. Open the Invoices folder on the Desktop  [hint: click left (0.412, 0.088)]
  2. Find the newest PDF in the file list  [hint: scroll down 3 (0.55, 0.62)]
  3. Rename the newest PDF to 2026-11-paid  [hint: click left (0.52, 0.41)]
  4. Confirm the renamed file is visible  [hint: wait 0.5s]
[step 1/4] decide: click left (0.412, 0.088) - The Invoices folder icon is at the top of the Desktop; opening it is the first step.
[action] click left at (0.412, 0.088) -> pixel (527, 64) (driver=pynput, 349 ms)
[step 1/4] decide: click left (0.412, 0.088) - The folder icon now appears selected; opening with a double-click.
[action] click left at (0.412, 0.088) -> pixel (527, 64) (driver=pynput, 398 ms)
[step 2/4] decide: click left (0.733, 0.142) - The file list is sorted by date with the newest invoice at the top; selecting the first PDF row.
[action] click left at (0.733, 0.142) -> pixel (938, 102) (driver=pynput, 372 ms)
[step 3/4] decide: key f2 - The newest PDF is selected; F2 opens the rename field.
[action] press f2 (driver=pynput, 291 ms)
[step 3/4] decide: type "2026-11-paid" - The filename stem is highlighted; typing the new name replaces it.
[action] type "2026-11-paid" (driver=pynput, 1218 ms)
[step 3/4] decide: key enter - Committing the new filename.
[action] press enter (driver=pynput, 302 ms)
[step 4/4] decide: wait 0.5s - The file list is repainting after the rename; waiting briefly before verifying.
[action] wait 0.5s (driver=pynput, 512 ms)
[step 4/4] decide: done - The first PDF in Invoices now reads 2026-11-paid.pdf; the goal is visibly satisfied.
[finish] completed - 7 action(s), 4 step(s), 31.47s | trace: traces/run-20261225-094045-9a30c1.jsonl
```

**What made it work:** a sharp, visible success condition ("the newest PDF is
named 2026-11-paid") lets the fast path verify the result and stop. If the
folder had been sorted by name instead of date, the fast path would have seen
that in the next screenshot and scrolled or switched the sort column; if it
could not, the run would have stalled after three attempts and asked you to
rephrase. Note that local 3B/7B models are slower than cloud models: 31 seconds
for seven actions is normal on a laptop GPU, and `SAYCLICK_REQUEST_TIMEOUT_S=120`
keeps slow first tokens from timing out.

## Scenario 3 — The slide that becomes study notes

**Who:** a student with a lecture slide full of diagrams projected in a PDF
viewer.
**The ask (typed this time):** "Read the slide on my screen and turn it into
structured study notes, then save them to ~/Documents/sayclick-notes/slide-notes.md."

Not every task needs thirty clicks. Sometimes the hard part is reading what is
on screen and writing it down faithfully. sayclick sends each frame to a vision
model anyway, so "look at this and write it up" is a natural fit.

```text
$ sayclick run "Read the slide on my screen and turn it into structured study notes, then save them to ~/Documents/sayclick-notes/slide-notes.md" --backend anthropic --dry-run
[start] backend=anthropic | mode=dry_run | dry-run=yes | planner=claude-sonnet-4-5 | fast=claude-haiku-4-5
[frame] 1280x720 via pillow (156.9 KB, image/jpeg)
[plan] 5 step(s) - Read the slide, open a text editor, write structured notes, save them as slide-notes.md in ~/Documents/sayclick-notes, and verify the save.
  1. Open a text editor  [hint: key win]
  2. Write the structured notes from the slide  [hint: type "# Cell Respiration: Three Stages"]
  3. Open the Save dialog  [hint: key ctrl+s]
  4. Save the note as slide-notes.md in ~/Documents/sayclick-notes  [hint: type "C:\\Users\\student\\Documents\\sayclick-notes\\slide-notes.md"]
  5. Wait for the save and verify the window title reads slide-notes.md  [hint: wait 0.5s]
[step 1/5] decide: key win - The slide is titled "Cell Respiration: Three Stages" with a three-column diagram for glycolysis, the Krebs cycle, and the electron transport chain; opening the Start menu to launch a text editor.
[DRY-RUN] would press win
[step 1/5] decide: type "notepad" - Searching for Notepad in the Start menu.
[DRY-RUN] would type "notepad"
[step 1/5] decide: key enter - Launching the highlighted Notepad result.
[DRY-RUN] would press enter
[step 2/5] decide: type "# Cell Respiration: Three Stages\n\n##..." - Notepad is open and focused; typing Markdown notes that match the slide's three stages, locations, and yields.
[DRY-RUN] would type "# Cell Respiration: Three Stages\n\n## 1. Glycolysis\n- ..."
[step 3/5] decide: key ctrl+s - Opening the Save dialog for the new note.
[DRY-RUN] would press ctrl+s
[step 4/5] decide: type "C:\\Users\\student\\Documents\\sayclic..." - Entering the full path in the Save dialog's file name field.
[DRY-RUN] would type "C:\\Users\\student\\Documents\\sayclick-notes\\slide-not..."
[step 4/5] decide: key enter - Saving the note to the requested path.
[DRY-RUN] would press enter
[step 5/5] decide: wait 0.5s - Letting the save finish before checking the title bar.
[DRY-RUN] would wait 0.5s
[final check] fast-path -> done - The Notepad title bar reads slide-notes.md and the note contains the three stages, locations, and yields from the slide.
[finish] completed - 8 action(s), 5 step(s), 21.04s | trace: traces/run-20261225-095530-1f7b0c.jsonl
```

**What made it work:** the goal said what "done" looks like (a Markdown file at
an exact path), every milestone fit inside the default three-action micro
budget, and the dry-run let the student read the notes the model intended to
type *before* a single character was entered into an editor. The recipe version,
with hints for copying text out of the slide and formatting it as headings, is
[`extras/recipes/screenshot-to-notes.json`](../extras/recipes/screenshot-to-notes.json).
Because `type` text is stored in traces, treat this trace like the notes
themselves.

## Scenario 4 — The form nobody wants to fill

**Who:** a meetup organizer with 40 attendees in `~/sayclick-demo/attendees.csv`
and a local registration page at `http://localhost:8000/register`.
**The ask:** "Fill the registration form from attendees.csv, one attendee at a
time, and stop before clicking Submit so I can check the values."

Repetition plus irreversibility is exactly where a screen agent earns trust
slowly and loses it fast. The session starts with `sayclick plan` to check the
model's discipline before touching anything, then a dry-run.

```text
$ sayclick plan "Fill the event registration form at http://localhost:8000/register from ~/sayclick-demo/attendees.csv, fill the first attendee's fields, and STOP before clicking Submit for human review" --backend openai
Plan (openai, planner=gpt-4.1-mini, 7 step(s), text-only)
Goal: Fill the event registration form at http://localhost:8000/register from ~/sayclick-demo/attendees.csv, fill the first attendee's fields, and STOP before clicking Submit for human review
Summary: Focus the browser address bar, open the form, fill the first attendee's five fields, and stop before Submit for review.
Success criteria:
  - Each form field matches the first attendee row in attendees.csv exactly.
  - No Submit button is clicked by the agent; the human reviews and submits manually.
Steps:
  1. Focus the browser address bar  [hint: key ctrl+l]
  2. Open the registration form at http://localhost:8000/register  [hint: type "http://localhost:8000/register"]
  3. Enter the attendee's full name  [hint: click left (0.312, 0.284)]
  4. Enter the attendee's email address  [hint: click left (0.312, 0.372)]
  5. Enter the attendee's organization  [hint: key tab]
  6. Select the ticket type  [hint: key tab]
  7. Enter the dietary notes and stop before Submit  [hint: type "Vegetarian"]
```

```text
$ sayclick run "Open http://localhost:8000/register, fill the first attendee from ~/sayclick-demo/attendees.csv, and STOP before clicking Submit" --backend openai --live --max-steps 20
[start] backend=openai | mode=live | dry-run=no | planner=gpt-4.1-mini | fast=gpt-4.1-nano
[plan] 7 step(s) - Open the registration form, enter the first attendee's five fields, then stop before Submit for human review.
[step 1/7] decide: key ctrl+l - Focusing the browser address bar to open the local registration page.
[action] press ctrl+l (driver=pyautogui, 281 ms)
[step 2/7] decide: type "http://localhost:8000/register" - Entering the form URL.
[action] type "http://localhost:8000/register" (driver=pyautogui, 1104 ms)
[step 2/7] decide: key enter - Loading the page.
[action] press enter (driver=pyautogui, 296 ms)
[step 3/7] decide: click left (0.312, 0.284) - The Full name field is the first input on the form.
[action] click left at (0.312, 0.284) -> pixel (399, 204) (driver=pyautogui, 301 ms)
[step 3/7] decide: type "Maya Chen" - First attendee's full name from row 2 of the CSV.
[action] type "Maya Chen" (driver=pyautogui, 733 ms)
[step 4/7] decide: click left (0.312, 0.372) - The Email field is directly below Full name.
[action] click left at (0.312, 0.372) -> pixel (399, 267) (driver=pyautogui, 288 ms)
[step 4/7] decide: type "maya.chen@example.com" - First attendee's email address from the CSV.
[action] type "maya.chen@example.com" (driver=pyautogui, 1289 ms)
[step 5/7] decide: key tab - Email is filled; tabbing moves focus to the Organization field.
[action] press tab (driver=pyautogui, 263 ms)
[step 5/7] decide: type "Northwind Robotics" - Organization for Maya Chen from the CSV.
[action] type "Northwind Robotics" (driver=pyautogui, 1067 ms)
[step 6/7] decide: key tab - Moving to the Ticket type field.
[action] press tab (driver=pyautogui, 259 ms)
[step 6/7] decide: type "Standard" - Ticket type for Maya Chen from the CSV.
[action] type "Standard" (driver=pyautogui, 688 ms)
[step 7/7] decide: key tab - Moving to the Dietary notes field.
[action] press tab (driver=pyautogui, 257 ms)
[step 7/7] decide: type "Vegetarian" - Dietary notes from the CSV.
[action] type "Vegetarian" (driver=pyautogui, 702 ms)
[final check] fast-path -> done - All five visible fields match the first CSV row and the Submit button has not been clicked; stopping as instructed.
[finish] completed - 13 action(s), 7 step(s), 19.84s | trace: traces/run-20261225-101212-6be2f0.jsonl
```

**What made it work:** the goal contained an explicit stop instruction ("STOP
before clicking Submit"), and the dry-run plus `plan` output confirmed the model
understood it before any live input. **What to know:** sayclick 0.1.0 has no
built-in interactive confirmation dialog. The organizer is the gate: they read
the filled fields, then submit manually or ask for one more single-purpose run.
That honesty matters more than a flashy "fully autonomous" demo. The full
recipe, including the stop-before-Submit workflow and human-review notes, is
[`extras/recipes/form-filler.json`](../extras/recipes/form-filler.json).

## Scenario 5 — The Friday sales sheet

**Who:** a small-shop owner who keeps a messy export in LibreOffice Calc and
wants a clean copy, not a lecture on spreadsheets.
**The ask:** "Clean up messy-sales.csv: trim spaces, make dates YYYY-MM-DD,
remove duplicate invoice IDs, and save it as sales-clean.csv. Don't touch the
original."

Spreadsheet work is mostly repetitive micro-actions: select a column, open a
menu, apply a format, scroll, repeat. That is exactly the shape of task the
fast path was built for, and exactly the shape where a wrong click costs time.

```text
$ sayclick run "Clean up the open messy-sales.csv in Calc: trim spaces, normalize dates to YYYY-MM-DD, remove duplicate Invoice IDs, and save a copy as sales-clean.csv without touching the original" --backend openai --dry-run
[start] backend=openai | mode=dry_run | dry-run=yes | planner=gpt-4.1-mini | fast=gpt-4.1-nano
[frame] 1280x720 via pillow (119.2 KB, image/jpeg)
[plan] 6 step(s) - Save a working copy first, then trim, normalize dates, de-duplicate by Invoice ID, and verify the new file name.
  1. Open Save As to create a working copy  [hint: key ctrl+shift+s]
  2. Name the copy sales-clean.csv and save it  [hint: type "sales-clean.csv"]
  3. Select the Date column  [hint: click left (0.14, 0.16)]
  4. Trim leading spaces from the selected cells  [hint: key ctrl+h]
  5. Normalize the dates to YYYY-MM-DD  [hint: click left (0.14, 0.16)]
  6. Remove duplicate Invoice IDs and confirm the title bar shows sales-clean.csv  [hint: click left (0.46, 0.16)]
[step 1/6] decide: key ctrl+shift+s - Opening Save As so the original messy-sales.csv stays untouched.
[DRY-RUN] would press ctrl+shift+s
[step 2/6] decide: type "sales-clean.csv" - The current filename is selected in the Save dialog; typing the new name replaces it.
[DRY-RUN] would type "sales-clean.csv"
[step 2/6] decide: key enter - Saving the working copy.
[DRY-RUN] would press enter
[step 3/6] decide: click left (0.14, 0.16) - The Date column header is visible in the first spreadsheet column.
[DRY-RUN] would click left at (0.14, 0.16) -> pixel (179, 115)
[step 4/6] decide: key ctrl+h - Opening Find and Replace to strip leading spaces from the Date column.
[DRY-RUN] would press ctrl+h
[step 4/6] decide: type "^\\s+" - Entering a regex that matches leading whitespace in the Search field.
[DRY-RUN] would type "^\\s+"
[step 4/6] decide: click left (0.77, 0.61) - The "Regular expressions" checkbox needs to be enabled before replacing.
[DRY-RUN] would click left at (0.77, 0.61) -> pixel (985, 439)
[finish] stalled - 7 action(s), 3 step(s), 12.40s | trace: traces/run-20261225-104401-3c7a55.jsonl | fast-path did not complete planned step 4 within 3 micro-action(s)
```

That stalled run is not a failure of the tool; it is the safety net working.
The fast path spent its three actions on the fourth milestone without marking
it complete (Find and Replace needed more clicks than the milestone allowed), so
sayclick stopped before the next tick instead of clicking around a dialog it
had not finished understanding. The owner reads the trace, splits the goal into
a tighter run, and raises the per-milestone allowance:

```bash
SAYCLICK_MICRO_STEPS_PER_PLAN_STEP=8 sayclick run "In the open sales-clean.csv, select the Date column, trim spaces and normalize the dates to YYYY-MM-DD with Find and Replace, then save with Ctrl+S" --backend openai --live --max-steps 24
```

```text
[start] backend=openai | mode=live | dry-run=no | planner=gpt-4.1-mini | fast=gpt-4.1-nano
[plan] 4 step(s) - Select the Date column, trim leading spaces with Find and Replace, normalize the dates to YYYY-MM-DD, and save the clean copy.
[step 1/4] decide: click left (0.14, 0.16) - Selecting the Date column header in the open sales-clean.csv window.
[action] click left at (0.14, 0.16) -> pixel (179, 115) (driver=pyautogui, 298 ms)
[step 2/4] decide: key ctrl+h - Opening Find and Replace to remove leading spaces from the Date column.
[action] press ctrl+h (driver=pyautogui, 412 ms)
[step 2/4] decide: type "^\\s+" - Entering a regex that matches leading whitespace in the Search field.
[action] type "^\\s+" (driver=pyautogui, 477 ms)
[step 2/4] decide: key tab - Moving to the Replace field, which should stay empty.
[action] press tab (driver=pyautogui, 251 ms)
[step 2/4] decide: click left (0.77, 0.61) - The "Regular expressions" checkbox needs to be ticked before Replace All.
[action] click left at (0.77, 0.61) -> pixel (985, 439) (driver=pyautogui, 322 ms)
[step 2/4] decide: click left (0.86, 0.82) - Clicking the highlighted Replace All button.
[action] click left at (0.86, 0.82) -> pixel (1100, 590) (driver=pyautogui, 305 ms)
[step 2/4] decide: click left (0.64, 0.44) - Dismissing the "X results replaced" confirmation dialog with OK.
[action] click left at (0.64, 0.44) -> pixel (819, 317) (driver=pyautogui, 287 ms)
...
[final check] fast-path -> done - The Date column is now trimmed and shows YYYY-MM-DD values, the title bar reads sales-clean.csv, and only duplicate invoice IDs were removed.
[finish] completed - 15 action(s), 4 step(s), 52.60s | trace: traces/run-20261225-105120-aa71d3.jsonl
```

**What made it work:** saving a copy as the first milestone, splitting the
spreadsheet job into two goals after reading a stalled trace, and the
`SAYCLICK_MICRO_STEPS_PER_PLAN_STEP` knob when a dialog legitimately needs more
than three clicks. The full recipe with the de-duplication and verification
hints is [`extras/recipes/spreadsheet-cleanup.json`](../extras/recipes/spreadsheet-cleanup.json).

## What the five scenarios have in common

| Practice | Why it matters |
| --- | --- |
| Say the goal the way you would explain it to a temp | The planner turns it into milestones; concrete nouns, file names, and stop conditions plan better than "clean up my computer" |
| `--dry-run` first, always | You see every intended action with its pixel target before any real input |
| Watch the live run, `Esc` ready | The kill switch stops the run at the next check; `Ctrl+C` always works |
| Give success a visible shape | "The filename reads `2026-11-paid.pdf`" lets the fast path verify and return `done` |
| Read the trace when a run stalls or runs out of budget | The trace tells you which milestone failed and why; then tighten the goal or raise the budget |
| Prefer local Ollama for sensitive screens | Frames and goals stay on your machine |

Ready to run your own? Start with `sayclick doctor`, then
`sayclick run "Open the demo folder and verify the results" --mock`, then read
[BACKENDS.md](BACKENDS.md) to connect a real model. For the engineering details
behind what you just read, see [ARCHITECTURE.md](ARCHITECTURE.md).
