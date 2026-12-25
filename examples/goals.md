# Example goals

Start with `--mock` to see the whole pipeline without a model key, network, or
display. Then try `--dry-run` with your real backend before ever using `--live`.

## Offline mock (safe, no key, no screen capture)

These all run the deterministic 3-step simulation (move -> click -> scroll)
against a synthetic 960x540 frame:

```bash
sayclick run "Open the demo folder and verify the three files" --mock
sayclick run "Tidy the Downloads folder" --mock --max-steps 2   # hits the step budget
sayclick plan "Book a meeting room for Friday" --mock --json
```

## Good first dry-run goals with a real model

Dry-run still sends a downscaled screenshot to your configured backend (unless
you use mock), but it never moves your mouse or presses keys.

- "Summarize the page that is currently visible on screen."
- "Find the search box in the open browser and type 'weather tomorrow', then stop before submitting."
- "Open the Downloads folder and tell me the newest file."
- "Scroll the document and describe the section that is currently in view."
- "Click the Settings button, then stop and confirm the panel opened."

## Goals that need a sandbox or a human in the loop

Computer-use agents can misclick. Run live mode in a VM or on a throwaway
desktop for anything like this:

- Changing system settings or installing software.
- Sending messages, posting content, or filling in forms.
- Anything involving purchases, accounts, credentials, or deletion.
- Typing secrets: sayclick's prompts tell models never to plan credential entry,
  but prompts are not a security boundary. Do not put secrets in a goal.

## Voice input (optional, local transcription)

Install the voice extra first:

```bash
pip install -e ".[voice]"
sayclick voice --seconds 5 --mock          # speak, see the transcript, watch the mock dry-run
sayclick voice --seconds 7 --dry-run       # transcribe locally, then dry-run with your backend
```

Nothing is uploaded to a speech API: `faster-whisper` runs on your machine and
only the transcript becomes the goal. If no microphone is found, sayclick
explains the problem and exits cleanly; `sayclick doctor` reports audio status.

## Replaying a trace

Every run writes a JSONL trace (default: `traces/`). Replay is a deterministic
dry-run that re-validates every recorded action against its frame bounds:

```bash
sayclick replay examples/mock-trace.jsonl
sayclick replay examples/mock-trace.jsonl --json
```

Replay never calls a model, captures the screen, or touches input. Trace files
contain goals, action details (including typed text), coordinates, and timing,
but not screenshots or API keys.
