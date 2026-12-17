# P46-CHAT — chat experience fix (Phase 46, priority #1)

Base `4d7f0444` (Phase 45), branch `p46-chat`, local only.
Counts unchanged: **729 / 4 / 0**.

## Why

Abhishek's Phase 44 laptop retest (2026-12-17): chat answered in
29.9 s but "Thinking is not expandable and double animation and
not streaming message it come once and overall chat interface and
experience is less as expected and too much space is taken and
chat box is fucking shit". Photos: "Thinking…" plus animated dots,
reply all at once, `gateway 0/1000 nvidia 0/1000 ollama 2/1000`
counters top-right, toolbar buttons, huge empty margins, two-row
pill composer, broken avatar by "You", floating "Why did the last
reply fail?".

His clarification (11:05 IST): Thinking must work like
Claude/ChatGPT — click "Thinking", it expands showing what it is
actually doing — same in Sangam, more perfectly, combining
ChatGPT + Claude + Muse features. "I need perfect software not
just a software, only perfect, don't be biased."

**Vision (11:13 IST): Jarvis** — he tells it everything, it does
everything, everything in Sangam. Chat is the Jarvis mouth/ears:
the thinking panel shows it working, streaming feels alive.
**Two-way (11:15 IST):** Sangam talks back — spoken replies,
proactive telling (task done / reminders / needs him), continuity
— a Jarvis conversation, not one-way. Honest status today:
dictation in and read-aloud (Speak on a reply, `speak_text` tool)
exist; there is **no realtime spoken conversation** (SG-0676
stays Partial, needs a live voice engine) and proactive telling
is notifications/activity, not Sangam starting a spoken
conversation. That gap is real and stays on the record.

## Root cause of "not streaming" (proven, not guessed)

`iter_bounded_lines` in `backend/providers/base.py` read provider
streams with `response.aiter_bytes(chunk_size=65536)`. httpx's
`ByteChunker` buffers decoded bytes until `chunk_size`
accumulates — so every reply through Ollama, NVIDIA, Anthropic,
Gemini and Mistral (all `iter_json_sse` / `iter_bounded_lines`
users) was held until 64 KiB or EOF, then dumped at once.
Reproduced live before the fix with qwen2.5:0.5b: 65–77 text
deltas, **all arriving in the same instant** at 7.61 s / 20.45 s,
while raw Ollama streamed with TTFT 0.22–0.78 s. The Phase 40
record shows the same signature (TTFT 16.0 s, 2 deltas) — this
bug predates Phase 44; his retest caught it.

Second buffering path: models without native tool calling
(structured fallback) had their whole reply withheld until the
round ended so a `sangam-tool` directive could be parsed.

## Fixes

1. **Real streaming, every provider path.** `aiter_bytes()` with
   no `chunk_size` (each network chunk yielded as it arrives; the
   line cap still bounds memory). Structured-fallback prose now
   streams live via `streamable_prefix` — only a possible
   directive tail (open fence/tag or partial opener) is held
   back, and the cleaned-text remainder is reconciled at round
   end. `/chat/stream` (and clarification/repair) send
   `Cache-Control: no-cache, no-transform` +
   `X-Accel-Buffering: no`. Frontend paints at most once per
   animation frame (tokens still appear as they arrive; a fast
   local model no longer forces a full markdown re-render per
   token). A plain `status` SSE event ("Asking <model>…") plus
   frontend steps cover providers that cannot stream / long
   waits — honest status, never fake tokens.
2. **One expandable Thinking/activity panel.** The typing dots
   are gone; the single animation is one pulsing dot while
   connecting/thinking, still while writing (reduced-motion
   respected). Clicking "Thinking…" expands live steps —
   preparing, asking the named model, Auto's routing choice,
   provider fallback switch, web search, tool use — plus the
   provider's reasoning when it gives one. No reasoning is ever
   invented; when a provider gives none, the steps are the
   truth. Expand/collapse is remembered
   (`sangam-thinking-open`); on completion it settles to
   "Done — Xs" / "Thought for Xs" and collapses unless the user
   opened it or chose expanded. The `showThinking` preference
   still hides reasoning text. An honest waiting line appears
   after 8 s with no first token. The panel survives reply
   finalisation (existing transplant).
3. **Space.** Column 760→820 px (narrow 640, wide 1024), column
   padding 28/24→12/16 px, message gap 24→18 px, welcome
   9vh→6vh, tighter meta/bubble rhythm. Provider counters left
   the header: they now live in the composer's More menu as
   "Usage this hour" (the approval strip shows approvals only).
   Toolbar (Find / Instructions / Branches / Compare) is ghost
   text, muted until hover/focus, 44 px on coarse pointers. The
   failure link clears on any successful reply and only ever
   shows after a real failure.
4. **Composer.** One clean box: textarea on top, one quiet row
   below — attach · sources · mic · quiet model picker (name
   only) · More · clear round send. Mode / Tools / Tune moved
   behind the one More (with Background, Temporary, Activity,
   format, usage, token counter). Measured height **88 px**
   desktop and mobile (Phase 23 compact law kept; no duplicate
   title bar; 43 px transparent tab strip untouched).
   Customizability kept: composer size/density/show-* prefs
   still govern, including inside More.
5. **Avatar.** The photo URL was a literal `${...}` inside a
   single-quoted string — the image could never load. Fixed,
   with initials fallback (display name) and `onerror` fallback
   to initials/icon, never a broken-image glyph.

## Measured (real qwen2.5:0.5b via Ollama, this VM)

Before: all 65 deltas at 7.61 s (no-tools), all 77 at 20.45 s
(tools default) — one instant each.
After (API probe): status event at 0.31 s; first token 5.32 s
(tools) / 6.92 s (no-tools) on a contended 1.5-CPU VM, then 63–91
deltas spread over ~4–6 s of generation; Auto path TTFT 0.65 s,
18 deltas over 1.1 s. Raw Ollama TTFT 0.78 s — the remaining
Sangam overhead is context/memory/tool-decision plus prompt
eval on the mini model, and it is now visible as honest steps
instead of a frozen "Thinking…".
Chromium (desktop 1440×900 + mobile 390×844): first visible
text 0.95 s after send, DOM text grew in 11 distinct samples
over ~3 s (15→123 chars), Thinking panel present at 0.34 s with
steps ["Preparing your message for qwen2.5:0.5b…", "Asking
qwen2.5:0.5b…"], zero typing-dot elements, expands on click,
choice remembered, counters absent from header and present in
More ("ollama 10/1000"), Mode/Tools/Tune hidden until More,
failure link hidden, composer 88 px, column 820 px, **0 page
errors** (one pre-login 401 resource log, expected).

## Honest benchmark vs ChatGPT / Claude / Muse

Judged feature by feature, no sugarcoating. "Before" = Phase 44
as Abhishek experienced it.

| Area | ChatGPT / Claude / Muse | Sangam before | Sangam after P46-CHAT | Verdict |
|---|---|---|---|---|
| Streaming | Tokens as generated | Whole reply at once (buffering bug) | Tokens as generated, all provider paths incl. local + Auto fallback | Parity now; his laptop retest is the proof |
| Thinking/activity | Expandable, live steps / summarized reasoning | "Thinking…" + dots, not expandable | Expandable steps + provider reasoning when given, remembered, one animation | Parity in shape; reasoning depth depends on provider — never faked |
| Composer | One calm box, quiet model, extras in +/menu | Two pill rows | One box, quiet model, extras behind More, 88 px | Parity |
| Message actions | Copy, edit, regenerate, branch (Claude), read aloud | Copy/edit/regenerate/branch/quote/labels/share/export/speak | Same | Sangam broader; hover polish still theirs |
| Edit / regenerate / branching | Edit branches the conversation | Edit, regenerate, branch-from-here, branches view, compare | Same | Parity/broader |
| Artifacts | Side panel (Claude/Muse) | Right-side panel | Same | Parity in shape |
| Attachments | Files, images, drag-drop | Many types, drag-drop, sources/notebooks | Same | Sangam broader |
| Voice | Realtime spoken conversation (ChatGPT/Muse) | Dictation + read-aloud only | Same | **Sangam worse** — SG-0676 Partial, needs live voice engine; two-way Jarvis talking-back not done |
| Search | In-chat find, history search, web search | All three + knowledge sources | Same | Parity/broader |
| Models | One vendor's models | Many providers + local + Auto routing with fallback | Same, now streaming on every path | Sangam broader; a dead provider still costs a fallback wait (now shown as a step) |
| Memory/instructions | Memory + custom instructions | Saved memory + chat instructions | Same | Parity |
| Mobile | Native apps, fast | QR-paired web on LAN | Same, tighter layout | **Sangam worse** — no native app yet (desktop-app end state recorded), latency his to retest |
| Proactive telling | Limited (tasks/reminders) | Notifications, activity, automations | Same | Neither is Jarvis yet; requirement recorded above |

## Tests

Failing-first `tests/test_p46_chat_experience.py` (8 tests:
provider lines stream before EOF against an httpx-faithful fake,
SSE no-buffering headers, directive holdback, one expandable
panel/no dots, avatar URL+initials, counters out of header,
extras behind More, tighter space) — the streaming test timed
out on the old code. Updated pins: `test_p9_ui_round2`
(one thinking indicator now means no dots), `test_p39_chatfix`
(Mode/Tools/Tune are secondary now).
Runs (isolated, scratch `/dev/shm/p46chat`): focused set
69 passed + 1 pin updated then green in the next run; broader
set (providers, adapters, fallback chain, agent-live ×2, chat
behaviour, chat perfection, p46, p39) 174 passed / 38 skipped /
1 memory-embedding fixture failure that passes alone with
`--cached-embeddings` (split artifact, unrelated).
Frontend modules 157/157 parse+link; design-slop 0 FAIL /
1 deliberate WARN.

## Honest leftovers

- His laptop + phone retest after the next push/pull is the real
  proof; not claimed fixed for him until then.
- TTFT on a weak laptop with a local model is still seconds
  (model load + prompt eval). It is now honest and visible, not
  fast. Cold first byte also waits for context preparation
  before the stream opens.
- Reasoning summaries exist only when the provider sends
  reasoning; most local/online models send none, so the panel
  shows activity steps instead — by design, never invented.
- Bare/json-fence directive shapes (repair paths) can still
  appear briefly before final render cleans them; the taught
  `sangam-tool` fence never leaks.
- Voice conversation and proactive spoken telling (Jarvis
  two-way) remain open — see benchmark.
- Workspace (secondary) composer keeps its own controls; the
  calm redesign is the main composer.
