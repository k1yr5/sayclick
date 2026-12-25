# sayclick extras

**These recipes are additive. They are not required to install, run, or enjoy the
core of sayclick.** The agent works out of the box with any goal you say or type;
everything in this folder is optional inspiration on top of that.

`extras/recipes/` holds six ready-to-paste scenario recipes. Each one is a plain
JSON file with a complete natural-language `goal`, a few `steps_hint` lines, and
`safety_notes` written for that specific task. Nothing here is executable code,
and nothing here is loaded automatically by sayclick.

## Recipes

| Recipe | What it does | Writes to |
| ------ | ------------ | --------- |
| [`browser-research.json`](recipes/browser-research.json) | Researches a question across three reputable sources and saves a cited Markdown brief. | `~/Documents/sayclick-research/` |
| [`form-filler.json`](recipes/form-filler.json) | Fills a web form row by row from a CSV and stops before every Submit so you can review and submit manually. | Human review (no automatic log writing in 0.1.0) |
| [`spreadsheet-cleanup.json`](recipes/spreadsheet-cleanup.json) | Trims, normalizes, de-duplicates, and saves a cleaned copy of a messy CSV. | `~/sayclick-demo/sales-clean.csv` |
| [`screenshot-to-notes.json`](recipes/screenshot-to-notes.json) | Reads the slide currently on screen and turns it into structured study notes. | `~/Documents/sayclick-notes/slide-notes.md` |
| [`music-dj.json`](recipes/music-dj.json) | Builds a 12-track instrumental focus playlist and starts playback at a moderate volume. | The music app's library only |
| [`desktop-janitor.json`](recipes/desktop-janitor.json) | Sorts loose Desktop files into category folders using moves only, with a full report. | Desktop folders and `~/Desktop/desktop-tidy-report.md` |

## Recipe format

Every recipe uses the same six keys:

| Key | Type | Meaning |
| --- | ---- | ------- |
| `name` | string | Short human-readable title. |
| `description` | string | One-sentence summary of the scenario. |
| `goal` | string | The natural-language task to paste into the agent. This is the only part you strictly need. |
| `steps_hint` | array of strings | Suggested order of operations for a human or an agent to follow. Hints, not a script. |
| `safety_notes` | string | Task-specific risks and rules. Read these before running. |
| `dry_run_first` | boolean | Always `true`: review a dry-run trace before any live run. |

## How to use a recipe

1. **Read it first.** Open the JSON file and read `goal`, `steps_hint`, and
   `safety_notes`. Edit paths, the research topic, playlist name, or file types
   to match your machine.
2. **Prepare the workspace.** For recipes that read input files, create the
   files they expect (for example `~/sayclick-demo/attendees.csv` or
   `~/sayclick-demo/messy-sales.csv`), and back up anything important.
3. **Close private windows.** Cloud model backends receive screenshots, so close
   password managers, banking tabs, and private chats before a live run. Use a
   local Ollama backend if the screen shows sensitive data.
4. **Dry-run first.** Run the recipe's `goal` with dry-run enabled and read the
   trace. Check every URL, app, file path, and planned action. If the plan
   drifts outside the goal, stop and tighten the goal.
5. **Run live while watching.** Give the agent the same `goal` without dry-run
   and keep the kill switch (`Esc` by default) or Ctrl+C within reach. sayclick
   0.1.0 has no interactive confirmation prompts: recipes that touch irreversible
   actions stop before that action, and you review and finish the final step
   yourself.
6. **Check the result.** Open the output file or app and confirm the change
   matches what the trace said would happen.

You never have to use the JSON wrapper. The `goal` field is written to be
pasted straight into the agent as a single instruction; the other keys are
context for you.

## Demo input you can create yourself

Some recipes mention small input files under `~/sayclick-demo/`. They are not
bundled. Create your own with non-sensitive test data, for example a
`messy-sales.csv` with a `Date`, `Amount`, `Region`, and `Invoice ID` column, or
an `attendees.csv` with `full name`, `email`, `organization`, `ticket type`,
and `dietary notes` columns. Use fake names and addresses for form filling.

## Safety notes that apply to every recipe

- **Dry-run first, always.** All recipes set `dry_run_first: true` for a reason.
- **Screen content is untrusted.** A web page or document can contain text that
  tries to hijack the agent. If a page tells the agent to do something your goal
  did not ask for, stop and report it.
- **There are no confirmation prompts.** sayclick 0.1.0 has no interactive
  approval gate. Recipes stop before submitting, sending, paying, or deleting;
  you review the dry-run and perform the irreversible step yourself.
- **No recipe needs your API keys or passwords.** Never paste secrets into a
  goal or store them in recipe files.
- **Prefer new files over overwrites.** The cleanup, notes, and janitor recipes
  are written to create new outputs or move files without deleting anything.
- **Third-party recipes are untrusted input.** A recipe from someone else is
  just a goal you are about to run on your desktop. Read it before you paste it.

See [`../SECURITY.md`](../SECURITY.md) for the full threat model and reporting
flow.

## Contributing a recipe

Pull requests adding recipes are welcome. Keep them:

- **Paste-ready.** The `goal` should be self-contained and name the files, apps,
  and output paths it expects.
- **Dry-run friendly.** Set `dry_run_first` to `true`, and avoid goals that only
  make sense without a preview.
- **Non-destructive by default.** Prefer creating new files, moving instead of
  deleting, and goals that stop before submitting, sending, or paying so a human
  performs the final irreversible click.
- **Free of secrets and personal data.** Use fake demo data and placeholder-style
  paths under your home directory.
- **Valid JSON** with all six keys: `name`, `description`, `goal`,
  `steps_hint`, `safety_notes`, `dry_run_first`.

Add a row to the table above and mention the new recipe in `CHANGELOG.md` under
`[Unreleased]`.
