# P29-REF — five new references audited; design-guide import/lint/export

Base `9c9ea391` (Phase 29 in progress), counts 729/4/0 unchanged.
No push/packaging/white-box/black-box; flagged decisions untouched;
language held; the 4 Partials stay Partial. Source: Abhishek
2026-12-15, an @python4dev Instagram post listing five repos.
Coordinator verified all five live on GitHub 2026-12-15 ~21:25 IST
(exist, not archived, not forks; star counts are the post/coordinator
figures, not re-measured here and not used as evidence of quality).

## Audit — what Sangam already had

- **Parallel agents:** crew mode (`backend/crew.py`, credit A47) —
  coordinator decomposes, workers run in isolated git worktrees with
  a budget gate, per-worker diff, line-anchored review notes fed back
  in, cancel, merge synthesis. Workers spawn sequentially on purpose:
  the budget gate must see earlier spend before the next worker
  starts. Code Agent runs, teams and run boards also exist.
- **Local models:** `backend/model_fit.py` (hardware detection with
  honest unknown VRAM, quant/KV-cache memory maths, fit scoring,
  offload plans, simulated hardware, multi-machine cluster fit,
  benchmarks) + `backend/local_engines.py` (fingerprint-verified
  detection of engines the user already runs, fit marks, cross-engine
  model linking, fit-checked GGUF download, storage plan, llama.cpp
  lifecycle for an already-installed binary). Sangam bundles and
  installs no inference engine.
- **Design:** root `DESIGN.md` (Phase 15, credits A123–A125 — the
  same ecosystem as reference 3, via getdesign.md), design-system
  contracts with measured critique and bolder/quieter/distill
  transforms (`media_pipeline/design.py`), theme tokens, Design tab
  prototype generation with sandboxed preview. **Gap found:** the
  contract API had no frontend at all, and no way for a user to
  bring their own design guide in, check it, or export tokens.
- **Generative UI:** artifacts (doc/diagram/chart/code/html/design/
  react/spec/figure/sheet/slides/poster) with versions, diff,
  render-check and reproduce; chat charts; sandboxed design preview.

## Verdict per reference (variant rule applied)

1. **stablyai/orca** (TypeScript, MIT) — **already ADAPTED (A47),
   record-only this batch.** Crew mode is that mechanism rebuilt
   Sangam's way. A second fleet board would duplicate run boards;
   true parallel fan-out stays deferred for the recorded budget-gate
   reason, not silently claimed. Drive-by: `crew.py`'s docstring
   cited A46; the register row is A47 — corrected.
2. **Niko1221/Strata** (C++, MIT) — **TOOLKIT / record-only.** A
   big-model inference engine is not vendored: native engine,
   heavyweight hardware class (coordinator note: docs reportedly
   ~32 GB RAM / ~80 GB disk — not re-verified, not cited in product),
   and Sangam's law is weak-laptop/no-money first. The useful half —
   "will this model fit my machine, at what quant, with what
   offload?" — already exists in model_fit/local_engines. A user who
   runs such an engine themselves can point Sangam's existing
   OpenAI-compatible local-engine detection at it; nothing new was
   needed and no big-model claim is made.
3. **VoltAgent/awesome-design-md** (MIT repo; brand identities not
   licensed) — **ADAPT mechanism (new credit A130), reject content.**
   No brand DESIGN.md file is copied, named or imitated in the
   product — same ruling as Phase 15. Taken: the idea that one
   Markdown design guide should be machine-checkable. Built for the
   user's *own* guide (below).
4. **thesysdev/openui** (TypeScript, MIT) — **record-only / defer.**
   A second generative-UI component language would fragment
   artifacts + sandboxed HTML/React + chart specs that already
   render, version and render-check. The safe, structured-spec half
   of the idea is served by validated design tokens (below) rather
   than a new DSL an agent could fill with arbitrary components.
   Revisit only if a concrete chat-widget need appears that
   artifacts cannot serve.
5. **magnitudedev/magnitude** (Rust, Apache-2.0) — **TOOLKIT /
   record-only.** MoE spreading across GPU/RAM/SSD is an inference
   engine; not vendored for the same reasons as (2). Sangam's
   offload plan, cluster fit and storage plan already estimate the
   GPU/RAM/disk split honestly and label estimates as estimates.
   External-engine endpoint guidance already exists; no claim that
   Sangam itself runs spread-MoE models.

## Built — design-guide import, lint and token export (A130)

One coherent slice closing the audit gap, no AI, no network:

- `mainfiles/backend/media_pipeline/design_markdown.py` (new,
  Sangam-original): parses a user's design guide — frontmatter token
  groups (small YAML-subset parser, no arbitrary object
  construction), token tables, ``name: value`` bullets and CSS
  custom properties — into the existing design-system contract
  shape, every token carrying line evidence. Lint names, in plain
  words: missing recommended sections, duplicate/conflicting tokens
  (first definition kept, clash reported), measured text/background
  contrast below 4.5:1, tiny body type, unsupported colours
  (rgb()/hsl()/named colours normalised to hex), external web
  references (offline honesty), and unsafe content (script/iframe/
  handlers/`javascript:`/`expression(`) as errors that are never
  stored or rendered. Token/finding caps bound pathological input.
- API: `POST /api/design-systems/import-markdown` (preview stores
  nothing; `save: true` refuses error-severity guides in plain
  words, warnings save with findings returned) and
  `GET /api/design-systems/{id}/export?format=css|json|markdown`
  (CSS custom properties, `$value`/`$type` token JSON, or a design
  guide that round-trips through the importer; values that could
  break out of a stylesheet are dropped, never emitted).
  Route pin 1327 → 1329 with ARCHITECTURE §13.2 rows; coordinator
  reconciles across Phase 29 branches.
- Design tab: a "Design guide — bring your own style rules" panel —
  paste or pick a `.md` file (256 KB cap, read locally), Check
  (findings in plain words, nothing saved), Save as design system,
  then download CSS / token JSON / guide. Typed guide text counts
  toward the unsaved-draft guard; findings render as escaped text.
  No reference name or branding anywhere in the product.

## Tests (isolated runner, scratch `/dev/shm/s29ref`)

Failing-first: `tests/test_p29_ref.py` failed on the missing module
before implementation. After: **8 passed** (frontmatter/table/
bullet/CSS-var extraction with evidence, lint gaps/conflicts/
contrast, unsafe refusal, CSS/JSON/Markdown round-trip, dangerous
export values dropped, preview→save→export endpoints, unsafe save
refused with nothing stored, Design-tab wiring + no brand names).
Neighbours in the same isolated run: `test_batch11_media_design.py`,
`test_design_tokens.py`, `test_p15_design_refs.py` — **39 passed**
total. `test_docs_routes_drift.py -k route` — **2 passed** at the
1329 pin. Browser probe (Playwright, scratch DB/uploads under
`/dev/shm/s29ref/probe`, fresh account): Create → Design → open
guide panel → paste guide → Check ("Found 3 tokens (3 colours) in
2 sections. Nothing is saved yet." + missing-section findings) →
Save ("Saved "Bakery Paper" with 3 tokens…") → export row visible,
0 page errors.

## Honest leftovers

- Import keeps tokens + sections, not the guide's prose; exported
  guides regenerate standard section text around the tokens.
- Contrast lint checks the named text/background role pairs it can
  identify, not every colour pair in the guide.
- Parallel crew fan-out, a generative-UI DSL, and any bundled
  big-model engine remain deliberately unbuilt (verdicts above).
- Counts unchanged 729/4/0; no requirement status moved.
