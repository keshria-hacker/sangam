# FIX42-B — length / code / analyze / features

Owner (round-40 laptop retest): replies stop at the length limit
(Python snake game incomplete), analyze + other features not
working, code not proper; chat + research work. Phases stopped,
no new features, no push/ZIP. Base `7df8c67c`, branch
`fix42-b-features`. Method: code audit of every mode/feature +
live probes (sandbox runs, budget detector, instant grammar) on
a small/no-model footing. Real-model answer quality is NOT
claimed here — owner laptop retest is the proof.

## Defects found and fixed (5 groups)

1. **Length budget missed plain phrasings.** FIX41 raised the
   tiny-model code cap to 2048, but the detector (duplicated,
   drifted: budget vs guidance) missed "snake game please",
   "I want a snake game", "game banao", "todo app please",
   "algorithm for binary search" — 512 cap, no guidance, cut
   mid-file again. Analyze/Research/long-form also died at 512.
   One shared `is_code_ask`/`is_long_form_ask`
   (providers/ollama.py) now drives both budget and guidance;
   Analyze-mode and web-search context are long-form by
   construction; a Continue leg keeps the original ask's budget
   (the continuation instruction no longer overwrites it).
   Plain chat keeps the fast 512 cap ("who won the game
   yesterday" stays chat). Code guidance now steers to a form
   the chat Run button can run (plain Python, example values,
   printed demo; no input()/open()/pygame unless asked).

2. **Continue join corrupted prose and disagreed with screen.**
   Backend always joined prose with a blank line — a reply cut
   mid-word was SAVED as "Hello wor\n\nld" — while the frontend
   glued raw, so a reopened code fence/repeated tail showed
   (and Run used) broken code until reload. `join_continuation`
   now glues where it stopped (paragraph break only after a
   clean sentence end), and the frontend mirrors the same join
   (`joinContinuation` in chat.js): display == saved text.

3. **Code Run refused ordinary Python.** A typical small-model
   program — `class Snake` with `__init__`, the
   `if __name__ == "__main__":` guard, `import time/heapq`,
   `iter/next`, `global`, generators, dataclasses, `super()` —
   was refused, so correct code read as "code not working".
   The sandbox now runs these (classes with whitelisted dunder
   methods, property/staticmethod/classmethod/dataclass
   decorators, pure-computation stdlib: heapq/bisect/string/
   textwrap/calendar/time/typing/dataclasses/enum/abc, common
   builtins). Escapes stay refused and plainly explained:
   os/sys/pygame/tkinter/pathlib/subprocess (window/files/
   network/system — no more misleading "install that library"
   for stdlib), open()/input()/async/with, dunder access
   (`x.__class__`, format-string traversal), eval/exec/getattr.
   Runtime errors and timeouts are plain with a next step
   ("divides by zero… Fix that line…"), detail kept.

4. **Numeric Analyze fell through.** "analyze sales 100 200
   300" / "analyze this data: jan 100 feb 150 mar 120" went to
   a tiny model (invented arithmetic) or, with no model,
   nowhere. It is now a deterministic instant command (no
   model, shown calculation, same What-we-know / Calculation /
   What-it-means / Missing-or-unsure sections Analyze mode
   promises), frontend candidate in step. Look-alikes
   ("analyze my life story", "analyze sales report essay",
   single number) still fall through to the model.

5. **Image no-engine honesty.** "Set IMAGE_OPENAI_API_KEY…"
   env-var jargon at 7 sites → plain "image making is not set
   up on this Sangam yet, so nothing was made" + what it needs
   + try again. No Settings path invented (none exists for
   this key in the UI).

## Feature matrix (honest)

| Feature/mode | Verdict | Evidence |
|---|---|---|
| Chat | works (owner-confirmed) | streaming; length groups 1–2 |
| Fast/Think/Heavy | effort presets; Think/Heavy disabled with plain reason when model has no adjustable reasoning | popovers modeUnavailableReason (FIX41-E streams) |
| Analyze | numeric = instant deterministic (group 4); general = structured guidance + long-form budget (group 1) | probe + tests |
| Research | works (owner-confirmed); web context now long-form budget | budget probe |
| Agent/Council | gated on tool-calling model, plain reason | modeUnavailableReason |
| Code mode / chat code | budget + guidance unified; Run-able form steered | group 1 |
| Code Run | typical Python runs; window/file/input refused plainly | 65-case sandbox probe, escapes probe |
| Write/Create/Image modes | open their workspaces; image no-engine plain (group 5) | MODES table, image tests |
| Documents/Sheet | create + export real bytes | test_document + test_data_analysis 146 passed |
| Automation | draft-first OFF, AI drafts never auto-activate, no-model AI-assist honest 409 (FIX41-E) | prior live evidence, unchanged |
| Media (image/audio) | honest failure without engine, not fake success | group 5; engines unexercised here |
| No-model | instant commands incl. numeric analyze; chat needs a model, stated plainly | instant probe, p48 wake tests |
| Suggestions/chips | plain/relevant-or-none (FIX41) | unchanged |

## Verification

- `tests/test_fix42_b_features.py` (9) + FIX41-B/F pins +
  programmatic escapes + p48 wake: **64 passed**.
- Neighbouring: FIX41-E pins, continue cluster, image_gen,
  programmatic suite: 73 passed, 1 wording pin updated
  (timeout message now plain, keeps "timed out").
- Documents/data: **146 passed**. JS `node --check` clean.
- Isolated scratch `/dev/shm/s42b`; `.venv-linux` never staged.

## Remaining honest gaps

- Real small-model quality (complete snake game? Analyze shape
  followed?) needs the owner laptop retest; a 1B model may
  still ignore guidance or write buggy code — Run now explains
  plainly and the reply is no longer cut at 512 for these asks.
- Window games (pygame/tkinter/turtle) still cannot run in
  chat by design; the message says run on your own computer.
- Media engines, live providers, LAN phone pairing unexercised
  here. No zero-defect claim.
