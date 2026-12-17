# P47-SURFACE-SETTINGS — assistant opens/operates surfaces, settings, model

**Base:** `db5f70f8` (Phase 46 complete, 729/4/0) · **Branch:**
`p47-surface-settings` · **REQ-C:** §2.2, §2.3, §5 (Settings/Models),
§7 (one capability manifest, deterministic pre-routing, visible by
default), §8 (`open_surface`, `list_surface_actions`,
`get_setting`/`set_setting`, `switch_model`), §10 P0.
Gates held: no push, no packaging, flagged items not built, language
expansion held, no API keys touched.

## What landed

**One capability manifest** (`mainfiles/backend/capability_manifest.py`).
36 surfaces (29 feature sections + 6 destinations + Chat) with plain
aliases; every one of the now-**70 registered tools** maps to exactly
one surface (or `core`); `MODE_EXCLUSIONS` records per mode (agent /
code / voice) which registered tools that mode does not offer, with
the reason class. `tests/test_p47_surface_settings.py` drift-pins
manifest ↔ live registry ↔ `CHAT_AGENT_TOOLS`/`CODE_AGENT_TOOLS`/voice
allowlist ↔ frontend feature registry ↔ frontend alias mirror, so
mode-dependent tool loss (REQ-C §2.2) can no longer change silently.
The manifest is a start, honestly: normal chat still capability-filters
per prompt, code mode is still a coding subset, and voice-ask still
offers only web search + calculator — now recorded and pinned instead
of invisible.

**Five tools** (`mainfiles/backend/tools/surface_tools.py`, registered
in chat and agent mode; ask/allow tiers, result schemas, audit
verdicts, undo specs all in sync):

- `open_surface(surface_id, item_id?, focus?)` — allow-tier, no server
  state change; returns a `visible_action` directive the live chat
  frontend executes: opens the tab/section, highlights the target
  (item, focus control, or section heading — calm marigold outline,
  reduced-motion safe), activity line + result card with Open.
  A document `item_id` opens that document (side panel by default).
  History replay never re-executes directives.
- `list_surface_actions(surface_id?)` — manifest discovery for weak
  models.
- `get_setting` / `set_setting` — explicit allowlist only: 94 safe
  appearance/composer/chat keys run live; 16 sensitive keys
  (LAN/phone-pairing, privacy, spend caps, approval rules, mail/file
  indexing) are ask-tier in the agent loop and wait for Allow in chat
  (`providers._chat_approval`, alias-resolved so "phone pairing"
  cannot slip past). Plain aliases ("text size", "dark mode") and
  weak-model coercion ("16", "on", "Dark") are exact or refused.
  Secrets, prompts, custom CSS, routing rules, engine URLs, identity
  text and language are refused in plain words — there is still no
  key tool. Undo = previous value, one click on the result card;
  the frontend applies the change at once so the screen matches the
  stored blob. LAN/fast-search live side effects are shared with
  `PUT /user/settings` (`settings_blob.apply_settings_side_effects`).
- `switch_model(model)` — plain words (model name/id, "the local
  model", "auto") resolved against the user's real model list;
  local picks prefer a tool-capable local model and say so; ambiguous
  or missing models are honest errors, nothing changed. Sets the
  default model and selects it for this chat from the next message;
  undo restores the previous default. No download, no key, no spend.

**Deterministic pre-routing** (frontend `surface_actions.js`, grammar
mirrored and drift-tested against the backend parser): a pure
"open image tab" is consumed before any model call — it works with a
weak model or **no model at all**. A compound "open image tab and
create a cat" opens visibly first, then the model does the rest;
capability routing offers `open_surface` **plus that surface's
operate tools** from the manifest, so the create is never filtered
away. A create finishing while its surface is open highlights the new
work there. Result cards: Open (item-aware) + Undo where applicable;
the REQ-C §2.3 wrong target is fixed (automation cards open
Automations, not Agents).

Proven surfaces end-to-end (open visibly + operate tool + card):
image, voice/audio, design, poster, documents, code, automations
(+ workflows/settings/models open + manifest actions). Every other
surface opens visibly too; its operate tools are whatever the
manifest already lists.

## Verification (actual numbers)

- `tests/test_p47_surface_settings.py`: **9 passed** (manifest/mode/
  frontend drift, tiers+undo, open grammar, compound routing,
  handlers, allowlist/coercion/refusals, sensitive chat gate,
  plain-words model switch, frontend wiring).
- With `test_settings_api.py` + `test_capability_orchestration.py`:
  **55 passed**. Permission matrix + result schemas + P17 capability
  pins rolled 65→70 tools (keep 62→67) and passing in the same runs.
- One unrelated failure seen in a split run:
  `test_p16_leftovers.py::test_memory_list_paging_with_exact_total`
  (embedding archive absent in this worktree snapshot; external
  connections disabled by the isolated fixture) — not P47 code;
  coordinator full run in the main tree is the evidence.
- **Chromium probe (desktop 1400×900 + mobile 390×844, isolated
  server/DB):** "open image tab" → Create tab, Image section,
  "Opened Image" toast, highlight lands; mobile via Send button,
  no horizontal scroll, zero page errors. Compound "open poster tab
  and create a sale poster" with no model → Poster opens visibly,
  honest "Connect a model first" toast, draft kept. Setting
  directive executed in-page: theme light→dark→undo→light.

## Honest leftovers vs REQ-C

- Voice is still not Jarvis (V1): voice-ask offers 2 read-only tools;
  `open_surface`/settings are not voice-reachable yet. Recorded in
  `MODE_EXCLUSIONS["voice"]`, pinned.
- Code mode still excludes every non-coding surface (recorded whole).
  Agent mode still lacks `generate_image`/charts/calculator/file
  writes/git (12 tools, recorded with reasons).
- No undo journal yet (§8): setting/model undo is real one-click;
  the older "restore is a note" tools are unchanged.
- `open_surface` focus/item highlight is best-effort DOM matching;
  surfaces without a matching control highlight their heading/section.
- Settings allowlist is deliberately partial (110 of 176 keys);
  the rest stay user-only in Settings until a later batch argues
  them in. Language keys stay held by owner instruction.
- Docs shape counts (tools 65→70, test files, JS files, first-load)
  are **not** rolled here — coordinator docs consolidation at merge,
  since every P47 batch moves them.
- Owner laptop/phone retest still the real proof; not claimed.
