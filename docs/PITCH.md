# sayclick — pitch kit

Copy-paste lines for READMEs, launch posts, social bios, and community threads.
Everything here is written to be true for sayclick 0.1.0: no invented benchmarks,
no fake user counts, no "AGI in your terminal" claims.

The tagline is **"Say it. It clicks."** — use it verbatim wherever there is room
for one line.

## Ten one-line taglines

Pick by channel. Lines 1–3 are safest for headlines; lines 4–10 work better as
post titles, bios, or section openers.

1. **Say it. It clicks.**
2. Your voice is the input device; your screen is the context.
3. Bring your own model. Keep your hands off the mouse.
4. A computer-use agent that runs on the model you already trust.
5. Voice in, clicks out, dry-run first.
6. Tell your desktop what to do, not how to do it.
7. Local models, cloud models, or no model at all — sayclick speaks them all.
8. Your screen, your keys, your choice of model.
9. Open-source computer use that shows its work before it touches anything.
10. Stop alt-tabbing through busywork. Say it. It clicks.

## Three launch blurbs (each 280 characters or fewer)

### 1. Show HN / Hacker News

Use for the Show HN body or the first comment. Lead with what it does, then the
two things readers will ask about: models and safety.

```text
sayclick is an open-source voice + screen computer-use agent: say what you want, and it reads your screen, plans, clicks, types and scrolls until it's done. Works with OpenAI-compatible APIs, Anthropic, local Ollama, or an offline mock. Dry-run by default, JSONL traces, MIT.
```

### 2. X / Twitter / Mastodon

Use for the launch post or a quote-post of the demo video. Short sentences,
one idea per line, ends on the repo.

```text
Say it. It clicks. sayclick turns a spoken goal into real desktop actions: it sees your screen, plans, and clicks, types, and scrolls step by step with any vision model — cloud or local Ollama. Dry-run first, Esc kill switch, every step traced. Open source, Python, MIT.
```

### 3. Local-first communities (r/LocalLLaMA, Ollama Discords, self-hosting forums)

Use where readers care most about data leaving the machine. Lead with the
choice of local inference, then the no-key demo.

```text
Most computer-use agents send your screen to the cloud. sayclick lets you choose: cloud vision models, any OpenAI-compatible endpoint, or fully local Ollama. Speak or type a goal; validated clicks and keystrokes come out. Offline mock demo, dry-run traces, one pip install, MIT.
```

## Channel notes

| Channel | Recommended line | Why |
| --- | --- | --- |
| GitHub repo description | Say it. It clicks. Voice + screen computer-use agent that works with any model — cloud, local Ollama, or mock. | Fits the 350-character description field and names the differentiator. |
| GitHub topics | `ai-agents`, `computer-use`, `voice-control`, `ollama`, `local-first`, `python`, `openai`, `anthropic`, `pyautogui`, `accessibility` | Mix of category, backend, and stack topics. |
| Show HN title | Show HN: sayclick – Voice + screen computer-use agent that runs on any model | Plain, specific, no superlatives. |
| Product bio (one line) | Say it. It clicks. Open-source voice + screen computer-use agent for any model. | Tagline first so it survives truncation. |

## Boilerplate for press or directory listings

sayclick is an open-source Python voice and screen computer-use agent. A user
states a goal by voice or text; sayclick captures the screen, asks a vision
model for a short plan, then executes validated mouse and keyboard actions one
step at a time under a bounded budget and a kill switch. It supports
OpenAI-compatible endpoints, Anthropic, local Ollama servers, and a
deterministic mock backend, and it defaults to dry-run mode so every plan can be
reviewed before any real input is sent. sayclick is MIT-licensed.
