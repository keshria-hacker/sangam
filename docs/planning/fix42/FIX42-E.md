# FIX42-E — speed/performance/memory + customer E2E (worker E)

Phases stopped, no new features, no push/ZIP. Base `7df8c67c`.
Branch `fix42-e-speed-e2e`, worktree `~/workspace/sangam-fix42-e`.

Hunt: N+1 (await-in-loop audit — remaining loops are chunked
500-id batches, retries, or fixed tuples), event-loop blocking
(settings/telling/runs polls already ETag'd or hidden-tab
gated), payloads/bounds (167 list endpoints audited for heavy
fields shipped whole), first load (index already lazy:
marked+purify+app only, surfaces.css print-media deferred,
gzip+ETag static). Five genuine heavy-list groups remained;
bench = seeded rows, list payload bytes before -> after.

## Defects fixed (5 groups)

1. **Prompt library list shipped every body whole.**
   Body cap 100 KB, unbounded count, variables parsed per row,
   for cards showing `body[:160]` (100 prompts x ~55 KB:
   5.52 MB -> 36 KB). List now SQL-substr 161-char preview +
   `body_truncated`, variables omitted (detail returns both
   whole). Use/Copy/Edit load the whole prompt from detail
   first — editing or copying a preview would silently cut
   the prompt, and variables past char 160 would be missed.
   Prompt search also refetched the whole list on every
   keystroke; debounced 250 ms. Honest trade: the card meta
   line no longer lists variable names (that needed parsing
   every body); the fill-in dialog still asks for them from
   the whole prompt.
2. **Email draft list shipped body+cc+attachments whole**
   for rows showing subject/to/status/source (50 drafts:
   1.02 MB -> 13 KB). Omitted, not emptied; search still
   matches body/cc in SQL. New owner-scoped
   `GET /email/drafts/{id}` (another account = 404); Edit
   loads the whole draft — opening a light row would show an
   empty body and saving would wipe it. Send/duplicate/delete
   unchanged, never auto-sends.
3. **Transcript list shipped uncapped verbatim text whole**
   for a screen slicing `text[:300]` (50 rows: 1.01 MB ->
   21 KB). SQL 301-char preview + `text_truncated`; new
   owner-scoped `GET /memory/transcripts/{id}` whole.
   Storage stays deliberately uncapped.
4. **Observation list hauled/parsed/shipped evidence +
   refinement_history whole** for kind/claim/proof/strength
   rows (50 rows: 1.04 MB -> 14 KB). Omitted with
   `evidence_count` counted in SQL (corrupt/non-array JSON
   counts 0, the old degrade); detail returns both whole.
   Ordering/limit/expired-filter semantics unchanged;
   internal consolidation/recall readers unchanged.
5. **Workflow run history shipped every step input/output
   whole** (100 runs x 2 steps: 4.08 MB -> 243 KB at limit
   100) for a view showing 20 runs slicing each to 400
   chars, re-polled live; `latestRunId` also hauled 100 runs
   for one id. Light steps carry 401-char JSON previews
   (`input_preview`/`output_preview`, input/output omitted);
   history asks `limit=20`, latest asks `limit=1`; detail/
   run responses keep input/output whole.

PAT note: the two new detail GETs expose nothing a read PAT
could not already read from the old whole-body lists.

## Customer E2E journeys

Probe: `tests/e2e/probe_fix42_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). J01–J21
(J15 log check): welcome -> create account -> draft survives
reload -> instant spoken floor -> office exports -> automation
draft-first OFF -> email draft never sends -> agent
create/delete/undo -> telling -> settings persist -> **J21
heavy lists light, detail/use whole** (20 prompts/10 drafts/
10 transcripts/observation/heavy workflow run seeded through
the real API: list bytes 7,643 / 3,274 / 4,387 / 303 / 2,581,
all previews light, detail+use whole) -> mobile 390 ->
restart/old data -> real mini model streaming + Thinking +
follow-up + history -> every chat mode (chat/fast/think/
heavy/analyze/research) -> code run valid+broken ->
suggestion chip click -> length-limit truncated -> no-model
analyze honest.

First two probe runs **20/21**: J18 found no chip. Root
cause was the probe, not a regression: FIX41-A (in the seam)
hides chips after short replies (<80 chars — generic chips
confused the owner), and J18 waited after a "Not known"
reply. J18 now asks for a five-sentence answer first, then
waits up to 90 s for the chip (chip generation is a model
call, with Retry on a dropped turn); check unchanged. Run 3
then hit "No reply — could not reach a model" on that ask
(draft correctly kept; shared 0.5b under parallel workers),
run 4 was cut by a runtime restart during J18, and by run 5
ollama was down entirely (no process on 11499 after the
restart), so the real-model leg could not re-run: run 5
**14/15** with J01–J13 + J21 all PASS and J14 honestly
"ollama not up". Across runs 1–3 the real-model leg passed
J14/J16/J17/J19/J20/J15 every time; **J18 chip click remains
unproven in this round** — not claimed. Seam/coordinator
re-run with ollama up should close it.

## Tests

Regression pins `tests/test_fix42_speed.py` (2: seeded bench
payload bounds + detail whole + other-account 404 + frontend
consumer pins); `test_batch4_memory.py` transcript expectation
updated to preview-list/whole-detail. Isolated scratch
`/dev/shm/s42e`: fix42+fix41-e2e+fix40-speed **14 passed**;
related prompts/email/memory set 49 passed + 6 failed, of
which 1 was the transcript expectation (fixed) and 5 were
memory-save failures from the isolated fixture blocking the
embedding download (`External connections are disabled`) —
re-run with `--cached-embeddings`: **17 passed** (fix42 +
batch4 + the two memory-edit tests), so not a regression.

Honest limits: prompt list count is still unbounded (rows are
now ~360 B; no paging UI exists to page into); workflow light
steps still parse stored node_results server-side for
summary/previews (payload, not parse, was the bench cost);
analyze/modes verified at stream level on the 0.5b model
(answer quality not claimed); research web search ran in
this sandbox, live sources on the owner's network
unexercised; image/TTS/STT engines, LAN QR pairing with a
real phone and live providers remain unexercised here;
owner's laptop/phone retest is the real proof. No
zero-defect claim.
