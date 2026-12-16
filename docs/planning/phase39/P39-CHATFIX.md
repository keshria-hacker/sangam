# P39-CHATFIX — real-user defects 2026-12-16 evening (Phase 38 laptop)

Abhishek's photos/voice, 23:02–23:06 IST: "Fix the model box along
with ugly chat box and unable to use chat with models"; sidebar
"Could not load chat history"; composer huge/cluttered in his real
state; "Inspect last failed attempt" floating mid-chat; background
artwork must show **everywhere**, not only chat. Reproduced here with
stub providers + legacy-shape DB; no live keys. Counts stay 729/4/0.

## Root causes (exact)

1. **Auto chat dead.** D-P326-2 made auth / model-not-found failures
   never fall back — right for an explicit model choice, wrong when
   Auto chose the provider. Auto · Fast picked an online model whose
   key/model was dead and the turn ended even with a working local
   model connected. Two more terminal paths: the budget gate judged
   only Auto's first (paid) pick and refused the whole turn before
   the fallback loop (P38 made local itself unrefusable, but Auto
   never reached it); and the ranked fallback list is capped at 4,
   so a capability tier could rank the only local model out of it.
   The error banner then named the Auto selection, not the failing
   provider, with generic connection wording.
2. **Model box.** Unknown context rendered as a bare `0` badge (every
   Auto row); a capability-soup line on every row; "Connected"
   overclaimed a merely-linked key; selected state was only a tint.
3. **Chat box.** Every control visible at once in both composers
   (main + workspace clone: web-search/sources/tools checkboxes,
   Mode, Tune, Background, Temporary, Activity, ~0 tokens, Format,
   "Sends to Auto routing"), wrapping far beyond the compact law.
4. **Chat history.** Startup `_add_missing_columns` missed real
   columns (`chats.summary/key_topics/summarized_at/parent_chat_id/
   forked_from_message_id/compacted_through_message_id`,
   `messages.feedback/media_json`…), so an upgraded DB whose table
   predates them failed every ORM select on `chats` — history 500'd
   while models loaded. Legacy NULL/epoch timestamps and NULL
   title/model also raised in type processors / `ChatOut`.
5. **Background.** Artwork layer existed only on `.chat-view`.

## Fixes

- `quota_routing.is_fallback_eligible(error, virtual=…)`: Auto/combo/
  alias selections move on from provider-specific failures (auth,
  model-not-found, invalid request, context length, stream/unknown);
  explicit choices keep D-P326-2; content-filter is never shopped
  around. Both llm paths (events + completion).
- Budget gate walks a virtual selection's ranked candidates; first
  allowed (free/local) answers, switch announced in fallback
  metadata, refused picks never retried; all-refused keeps the
  original refusal/confirm flow.
- `_resolve_auto` guarantees the best local model a slot inside the
  4-fallback cap. All-failed Auto error says plainly what was tried,
  first failure, and the next step; draft kept (existing law,
  probe-verified). Fallback note names the answering model (local
  called out) and the plain reason.
- Model box: one plain line per row (Auto variants in plain words,
  "On this computer · free", "Provider · key linked"), capabilities +
  context one step deeper (title/aria), context badge only when
  known, visible selected check, honest group labels, search kept.
- Composer (both): primary row only — model, mode, tools, tune,
  **More**; secondary controls (sources, web search, tool selection,
  background, temporary, activity, format, provider notice, token
  counter) behind More, collapsed every load, dot when an option
  inside is on. P38 show-* customization still governs inside More.
  Mobile: mode/tools/tune icon-only, model + More keep words.
- History: generic missing-column backstop in `_add_missing_columns`
  (any model column absent from an existing table is added
  nullable); `list_chats` selects cast columns and parses legacy
  timestamps/NULLs defensively; sidebar retries once quietly, then
  plain words ("Your chats are safe on this computer").
- Failed-turn button: "Why did the last reply fail?" quiet in-place
  text button instead of a floating inspector pill.
- Background everywhere: new `backgroundScope` setting (Appearance,
  default **Everywhere**; "Only in chat" keeps the old layer),
  relabelled Background artwork / strength / blur. One fixed layer
  under the whole app with a calm paper/ink scrim; sidebar, tool
  views and inspector translucent; dialogs stay solid; transparent
  tab bar untouched. Works light/dark (probe), strength/blur/scope
  customizable.

## Verification

- `tests/test_p39_chatfix.py` **15 passed** (10 failing-first on
  base): stub online 401/404/500 → local answers with announced
  switch; explicit-model auth still terminal; budget-refused paid
  pick → free local answers, paid never called; all-fail plain
  message; local guaranteed in fallback cap; completion path;
  legacy-shape chats table + startup upgrade + NULL/epoch rows →
  history 200; model/composer/background static pins.
- Neighbours: p7_6 + p3_26 + p38_composer + p38_local + fallback +
  llm **130 passed**; models/schemas/settings/saved-themes/sidebar/
  pagination/budgets/tabbar/customize **144 passed**; artwork/
  ui32/welcome **25 passed**. One pre-existing unrelated failure:
  `test_chat_behaviour_cluster::test_other_accounts_memories…`
  (memory store "External connections are disabled in the test
  fixture", fails standalone, no memory code touched here).
- Chromium probe `tests/e2e/probe_p39_chatfix.py` **19/19**: history
  loads; composer 88px desktop / 130px mobile, primary-only, More
  opens + active dot; model rows plain, no 0/soup, search filters,
  Auto · Fast selects; Auto chat answers (mock local); aborted send
  keeps draft + plain banner; background layer fixed everywhere,
  sidebar translucent (0.84), **all 29 tabs** layer present + no
  sideways overflow; dark theme layer stays; no page errors.
  Screenshots internal only (`test-results/p39-chatfix-probe/`).

## Leftovers / honesty

- Real laptop retest pending his pull: which exact online failure
  he hit (dead key vs vanished model vs budget) is unproven — all
  three now fall back to local, but pairing/chat on his machine is
  his confirmation. HTTPS "Not secure" is the self-signed LAN cert,
  unchanged.
- Dialogs/modals keep solid surfaces for readability; artwork shows
  around them, not through them.
- Counts unchanged 729/4/0; no RESUME/CODEX/CHANGELOG/ARCHITECTURE
  edits (coordinator merges after milestone).
