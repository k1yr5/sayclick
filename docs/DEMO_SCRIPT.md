# sayclick demo script — 45 seconds

A shot-by-shot plan for the primary launch video: one continuous desktop
capture with terminal overlays, real commands, real output, and a voiceover
that says exactly what happens on screen. Target length: **45.0 seconds**,
1920 x 1080 (or 2560 x 1440), 30 fps, H.264 MP4.

The demo uses the local Ollama backend so no API key or billing account appears
on screen, and it closes with the matching trace replay.

## Before you hit record

### Fixture setup

1. **Clean desktop.** Solid dark wallpaper, no personal files, no notifications.
   Turn on Do Not Disturb / Focus and close Slack, mail, and chat apps. Use a
   dedicated wallpaper with high contrast against the terminal window.
2. **Prepare the task folder.** On the Desktop create `Invoices` containing four
   PDFs with date-based scan names, for example
   `scan_2026-10-28_0007.pdf`, `scan_2026-11-02_0009.pdf`,
   `scan_2026-11-04_0012.pdf`, and `scan_2026-11-09_0015.pdf`. Create and modify
   them so `scan_2026-11-09_0015.pdf` is clearly the newest, and set the folder
   to sort by Date modified with the newest at the top. Use fake invoices only.
3. **Terminal setup.** Dark theme, 18 pt or larger monospace font, window sized
   to about 100 columns by 26 rows (the dry-run and live transcripts fit without
   wrapping at 1080p). Position the terminal so the Desktop folder icon and the
   Invoices window remain visible on the right side of the frame when needed, or
   cut to a full-screen file manager view.
4. **Model ready.** `ollama list` shows `qwen2.5vl:7b` and `qwen2.5vl:3b`, and
   `sayclick doctor` passes with backend `ollama`. Do not export keys on camera;
   configure everything before recording.
5. **Voice ready.** `pip install "sayclick[voice]"` is done. Record a rehearsal
   of the phrase so the transcript comes out as
   "open the invoices folder on my desktop and rename the newest pdf to 2026 11
   paid". Speak slowly and say "twenty twenty-six, eleven, paid" or "two
   thousand twenty-six, eleven, paid" — whichever transcribes cleanly in your
   rehearsal.
6. **Pre-run the exact commands once** (dry-run, live on a backup copy, replay),
   then restore the fixture to its starting state. A rehearsed run means no
   dead air and no surprises.
7. **Recording.** OBS Studio, Xbox Game Bar, or QuickTime at 30 fps, microphone
   checked, cursor highlight enabled, and a 3-second countdown so the first
   frame is clean.

### Commands used in the video

```bash
pip install "sayclick[all]"
sayclick doctor
sayclick run "Open the demo folder and verify the results" --mock
sayclick voice --seconds 8 --backend ollama --dry-run
sayclick voice --seconds 8 --backend ollama --live --max-steps 10
sayclick replay traces/run-<timestamp>.jsonl
```

## Shot list

| # | Time | Length | Picture (what the viewer sees) | Voiceover (read over the shot) | On-screen caption / overlay |
| --- | --- | --- | --- | --- | --- |
| 1 | 0:00 – 0:04 | 4 s | Hard cut to the clean desktop: the `Invoices` folder icon sits on the right, a dark terminal window on the left with a blinking cursor. Title card animates in over the desktop. | "Say it. It clicks." | **sayclick** — *Say it. It clicks.* (use `assets/banner.svg` as the lower-third) |
| 2 | 0:04 – 0:09 | 5 s | Terminal (sped-up install): `pip install "sayclick[all]"` finishes, then `sayclick doctor` prints its check table: python PASS, config PASS, model config PASS, screen PASS, audio PASS, input driver PASS, voice extras PASS, ending `OK`. Highlight the `model config` line. | "sayclick is an open-source voice and screen agent that lives in your terminal and works with any model." | Lower third: `pip install sayclick[all]` · *Windows 11 · macOS · Linux* |
| 3 | 0:09 – 0:14 | 5 s | Terminal: `sayclick run "Open the demo folder and verify the results" --mock`. The three-step plan, three `[DRY-RUN] would ...` lines, `[final check] fast-path -> done`, and `[finish] completed - 3 action(s), 3 step(s) ...` scroll by. A small tag "no key · no network" appears beside the window. | "No key, no network: a deterministic mock run shows the whole plan and every dry-run action offline." | Pill: **Offline mock · 3 simulated actions · 0.4 s** |
| 4 | 0:14 – 0:20 | 6 s | Terminal: `sayclick voice --seconds 8 --backend ollama --dry-run`. A small microphone waveform pulses bottom-left for the recording window; then `[voice] Heard: "open the invoices folder on my desktop and rename the newest pdf to 2026 11 paid"` appears, followed by `[start] backend=ollama | mode=dry_run | dry-run=yes ...` and a 4-step `[plan]` (Open Invoices, find newest PDF, rename to 2026-11-paid, confirm). | "Now for real. I say what I want — open the Invoices folder and rename the newest PDF to 2026-11-paid." | Pill: **Speech → text on-device with faster-whisper** |
| 5 | 0:20 – 0:26 | 6 s | Slow-push on the terminal output (or full-screen terminal, 125% zoom): the `[DRY-RUN] would click left at (0.412, 0.088) -> pixel (527, 64)`, `would type "2026-11-paid"`, and `would press enter` lines are highlighted one by one with soft boxes. The desktop stays completely untouched on the right. | "Dry-run is the default. Every planned click, pixel target, and reason is printed before anything moves." | Lower third: **Dry-run first. Nothing moves until you pass `--live`.** |
| 6 | 0:26 – 0:36 | 10 s | Split or picture-in-picture: terminal on the left, desktop on the right. Terminal shows `[start] backend=ollama | mode=live | dry-run=no ...`, `[plan] 4 step(s)`, then `[step 1/4]`, `[step 2/4]`, `[step 3/4]`, `[step 4/4]`, `[final check] fast-path -> done`, `[finish] completed`. On the desktop the cursor moves to the Invoices folder and double-clicks, the folder opens, the newest PDF is selected, F2 opens rename, `2026-11-paid` is typed, Enter commits, and the renamed file is visible in the list. Speed-ramp the local-model waits (2–4x) so the action stays readable; keep the clock overlay honest. | "Then I add live. It grabs a fresh screenshot before each step, clicks, renames the file, and checks its own work." | Pill: **Live · local Ollama · fresh screenshot before every action** and a small timestamped progress marker: `step 1/4 → 4/4` |
| 7 | 0:36 – 0:40 | 4 s | Terminal: `sayclick replay traces/run-<timestamp>.jsonl` prints `Replay (dry-run)`, each `[step n] DRY-RUN: would ...` line, and `Replay OK - 7 action(s) validated as dry-run, 0 skipped. Nothing was executed.` Hold on the last line. | "Done. The entire run becomes a JSONL trace I can replay offline." | Lower third: **Every run is a JSONL trace · `sayclick replay`** |
| 8 | 0:40 – 0:45 | 5 s | End card on the dark brand background: the sayclick logo mark, wordmark, and tagline "Say it. It clicks." Four backend chips appear in sequence (OpenAI-compatible · Anthropic · Ollama local · Mock), then a final line: `pip install sayclick` and `github.com/sayclick/sayclick`. Small print: MIT license. | "OpenAI, Anthropic, local Ollama, or mock. Open source, MIT licensed. Say it. It clicks." | `sayclick` — **Say it. It clicks.** · *Any model. Local or cloud. Dry-run first.* · **MIT** |

Total: 45 seconds. Captions are always on, in a clean sans-serif at 28 px or
larger, positioned in the lower third so they never cover the `[DRY-RUN]` and
`[action]` lines.

## Voiceover read-through

Read at a relaxed launch-video pace (about 2.6 words per second). Pause where
the cuts are; do not rush shot 6.

```text
[0:00] Say it. It clicks.
[0:04] sayclick is an open-source voice and screen agent that lives in your terminal and works with any model.
[0:09] No key, no network: a deterministic mock run shows the whole plan and every dry-run action offline.
[0:14] Now for real. I say what I want — open the Invoices folder and rename the newest PDF to 2026-11-paid.
[0:20] Dry-run is the default. Every planned click, pixel target, and reason is printed before anything moves.
[0:26] Then I add live. It grabs a fresh screenshot before each step, clicks, renames the file, and checks its own work.
[0:36] Done. The entire run becomes a JSONL trace I can replay offline.
[0:40] OpenAI, Anthropic, local Ollama, or mock. Open source, MIT licensed. Say it. It clicks.
```

## Editing notes

- **Pacing.** Shots 1 and 8 are the brand beats; shots 2–7 are one continuous
  terminal story. Use straight cuts inside the terminal, and a soft
  120-millisecond cross-dissolve only between shot 7 and the end card.
- **Speed ramps.** Local Ollama calls can take 2 to 5 seconds per micro-action
  depending on GPU. Cut or speed-ramp the waiting, but never fake the result:
  display a small "sped up 4x" tag in the corner during any ramp and keep the
  real `[finish]` line visible for at least 1.5 seconds.
- **Highlighting.** Draw thin cyan boxes (`#3EE6FF`, the brand accent) around
  `[DRY-RUN]`, `[action]`, and `[final check]` lines as they appear. Do not
  highlight whole paragraphs; one idea per box.
- **Audio.** Light electronic bed at −24 LUFS under the voice, ducked a further
  4 dB when the voiceover speaks. Add a subtle click/pop sound at the end of
  shot 6 and a soft riser into shot 8. Normalize the voice to −16 LUFS; total
  mix at −14 LUFS for social platforms.
- **No secrets on screen.** Before export, verify no API keys, email addresses,
  real invoice contents, or personal paths appear in any frame or in the trace
  path. The fixture is fake by design; keep it that way.
- **Accessibility.** Burned-in English captions for every voiceover line, 4.5:1
  contrast minimum, no flashing transitions, and an alternate version with no
  background music.

## Deliverable variants

| Version | Length | How to cut it |
| --- | --- | --- |
| Primary (this script) | 45 s | As listed above; upload to GitHub Releases, the README, and the site hero |
| GIF / silent loop for the README | 8–10 s | Shots 4 + 6 only: the voice line, the plan, and the rename completing on screen, with burned-in captions |
| Vertical 9:16 cutdown | 20–25 s | Shot 1 (2 s) → shot 4 (6 s) → shot 6 (10 s) → shot 8 (4 s); re-frame so the terminal and the renamed file stack vertically |
| Short text post clip | 15 s | Shot 6 with a caption overlay: "I said: rename the newest invoice PDF. It looked at my screen and did it." then the end card |

## Shot checklist

- [ ] Fixture folder restored: four scan PDFs, newest is `scan_2026-11-09_0015.pdf`
- [ ] `ollama list` shows both Qwen2.5-VL models; `sayclick doctor` reports no failures
- [ ] Do Not Disturb on; notifications, browsers with personal tabs, and chat apps closed
- [ ] Terminal font ≥ 18 pt; window fits 100 columns; dark theme; brand accent cyan `#3EE6FF`
- [ ] Dry-run transcript captured cleanly, including `[DRY-RUN]` lines and `[finish] completed`
- [ ] Live run captured cleanly, including `[action]` lines and the renamed file visible after Enter
- [ ] Trace replay output captured, ending in `Replay OK - ... Nothing was executed.`
- [ ] End card includes logo, tagline, four backend chips, `pip install sayclick`, repo URL, MIT
- [ ] Captions burned in; export checked at 1080p and on a phone screen
