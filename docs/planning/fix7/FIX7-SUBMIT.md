# FIX7-SUBMIT — college submission: run it, demo it, honest limits

Sangam is an all-in-one, local-first AI workspace (chat, documents,
automations, image/voice, agents with tools and undo) that runs on
one computer. This page is the short evaluator path: how to start
it, a demo script that works with no API key, and what is honestly
not finished. No marketing claims — everything below was run and
checked on 2026-12-18 (`tests/e2e/probe_fix7_submit.py`,
`tests/test_fix7_submit.py`).

## Run it (5 minutes, first time)

You need Python 3.11–3.14 from python.org (Windows: tick
"Add python.exe to PATH"), a modern browser, and internet for the
first start only (packages install once into a local `venv`).

1. Open the Sangam folder.
2. Windows: double-click `start.bat`. Linux/macOS: `./start.sh`.
   Anywhere: `python start.py`.
3. Keep that window open. The browser opens by itself when Sangam
   is ready (first start takes longer; later starts are quicker).
   If it does not open, go to `http://127.0.0.1:5500`.
4. Tap **Begin** on the welcome screen, then create your local
   account (username + password 10+ characters with upper, lower
   and a digit). The account and all data stay on this computer.
5. Stop Sangam with Ctrl+C in the start window (or close it).
   Starting again keeps your account and work.

If a port is already used by another app, Sangam says so in plain
words and stops instead of closing the other app. If Python is the
wrong version, it says which version is needed.

## Demo script (no API key needed)

1. **Welcome → account → chat.** Show the welcome screen, create
   the account, land in chat. Send a message with no model
   connected: Sangam answers in plain words that a model is needed
   — nothing crashes, and your message is not lost.
2. **Documents (no AI).** Open the **+** tab picker → Documents.
   Create a document, type, and export/download it (Markdown, PDF,
   Word and more). Spreadsheet, slides, poster and diagrams also
   work with no model.
3. **Automations (no AI).** **+** → Automations → New automation.
   It starts paused; run it once by hand and show the run result.
   AI-drafted automations never switch themselves on.
4. **Image and Voice tabs.** Open both from the **+** picker; with
   no engine/key they show plain states instead of errors.
5. **Chat with a model (optional, free local).** Install
   [Ollama](https://ollama.com), run `ollama pull qwen2.5:0.5b`,
   restart Sangam, pick the local model and chat: the reply
   streams in, and the **Thinking / Done** chip expands to show
   the real steps. A tiny 0.5B model is slow and simple — say so;
   a cloud key in Settings → Provider API Keys gives a stronger
   model. Ask it to create a note/document: the tool activity is
   visible in chat, and the action can be undone.
6. **Phone (optional).** Settings → Devices → turn on phone
   linking, restart once, scan the QR with a phone on the same
   Wi-Fi.

## What was verified for submission (2026-12-18)

- Fresh database, desktop + mobile widths: welcome → create
  account → chat, no page/console errors, no sideways overflow.
- No-model chat: plain refusal, no raw errors.
- Documents create/edit/export; automation create + run-now;
  image and voice tabs open with plain states.
- Restart on the same database: account and document intact.
- Mock-provider leg (test double, labelled as such in the UI):
  streaming reply, Thinking chip expands, agent tool visible,
  undo journal lists and undoes the action.
- Warm local mini model (`qwen2.5:0.5b` via Ollama) answering
  through Sangam's own chat stream (probe: 30/30 checks passed;
  first local reply ~38 s on this shared VM, second warm ~11 s —
  a tiny model on weak hardware is slow, see limits).
- Startup: one "Sangam is running" banner line, calm console
  (warnings/errors only; full detail in `logs/app.log`,
  `SANGAM_LOG_LEVEL=INFO` for verbose), plain port-conflict and
  Python-version messages.

## Honest limits (say these if asked)

- Not zero-bug and not finished: 729 of 733 tracked requirements
  are Implemented, 4 are Partial (SG-0095 by owner re-decision;
  SG-0184/SG-0189 need live-provider runs; SG-0676 real-time
  two-way voice needs a live voice engine). Wake word is not
  shipped. Voice cloning / FaceSwap are deliberately not built.
- Windows `start.bat` was checked statically (paths, CRLF,
  Python detection, keep-window-open) — there is no Windows
  machine in the build environment, so a real Windows first-open
  is the owner's laptop retest, not a claim here.
- A small local model on a weak laptop is slow, especially the
  first (cold) reply; warm replies are much faster. Cloud models
  need the user's own key and internet.
- Single-user, local-first by design: not a multi-tenant or
  public-internet product. Email never auto-sends; delete /
  publish / spend actions ask first.
