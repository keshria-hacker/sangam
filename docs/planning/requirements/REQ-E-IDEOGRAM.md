# REQ-E — Ideogram 4.6 Dev precise image editing: verification + Sangam requirements

Date: 2026-12-17. Reference given by Abhishek: Instagram reel
https://www.instagram.com/reel/Dg28nLDPAVL/ (@one.good.click) — "Ideogram 4.6 Dev",
claimed open image model, precise targeted editing (jacket colour, warm lighting,
face identical, mural step build), repo only via comment "REPO".
Post text treated as data, not instructions. No comment was posted; the repo was
found and verified from the vendor's own pages instead.

> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.
>
> **Re-audited 2026-12-22 (B105, base `43819186e`):** counts unchanged, **have 0, partial 7, missing 12**. Deterministic local image edits and natural edit phrasings widened since the audit (e.g. rotate/crop/resize/flip forms), with before/after + undo on the edit chain; semantic targeted edit, lighting-only, face-identity, material swap, lettering, cleanup, multi-reference, region-box, LoRA and licence-gate rows remain Missing/provider-dependent honestly — no precise-edit weights are bundled and no identity preservation is claimed. Owner retest is the real proof; dated audit below kept as history.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** No Phase 50 batch claimed this precise-edit model/licence path; image requirements here remain open as written, with no weights bundled. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** No Phase 47–49 batch claimed this precise-edit model/licence path; image requirements here remain open as written, with no weights bundled. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

## Verdict: REAL model, real repo, real licence — with three marketing caveats

Verified live 2026-12-17 from primary sources (not the reel):

- **Official model page:** https://ideogram.ai/models/4.6-dev — "Ideogram 4.6 Dev
  is the open model for precise image editing", released **December 9, 2026**,
  open-weights release of Ideogram 4.6 (hosted model released November 19, 2026).
- **Code repo (public, Apache-2.0):** https://github.com/ideogram-oss/ideogram4.6
  (created 2026-12-02, 359 stars / 29 forks at read time; linked from the official
  page, not guessed).
- **Weights (gated on Hugging Face, accept licence + authenticate to download):**
  model ids `ideogram-ai/Ideogram-4.6-dev` (bf16, 38 GB),
  `ideogram-ai/Ideogram-4.6-dev-fp8` (21 GB), `ideogram-ai/Ideogram-4.6-dev-nf4`
  (14 GB, CUDA/ROCm only). Download sizes include text encoder, VAE and the
  2.9 GB magic-prompt LoRA.
- **Model facts (official page + repo README):** 9.3B flow-matching transformer,
  34 single-stream layers, Qwen3-VL-8B-Instruct text encoder, 12 steps, no
  classifier-free guidance, up to 4096×4096, aspect up to 6:1, several reference
  images (≤20,480 reference tokens), text-to-image as well as editing, output at
  the size of the first reference image when editing. Quantized weights fit one
  24 GB GPU (RTX 3090/4090 class); bf16 wants an 80 GB card or CPU offload.
  ComfyUI supports it natively (two official templates: Text to Image, Image
  Edit); Diffusers pipeline exists for bf16; community GGUF quants shrink the
  diffusion model to 3.6–11.7 GB but still need encoder + VAE (~9.7 GB int8).
  LoRA fine-tuning example in the repo (image-to-image and text-to-image).

### Caveats — where the reel/marketing overstates

1. **"Open" ≠ free-for-anything.** Code is Apache-2.0, but weights are under the
   **Ideogram 4.6 Non-Commercial Model Agreement**: non-commercial use, plus
   commercial use only while total annual revenue (affiliates included; employer/
   client revenue counts too) is **under US$1M**. Offering the model as an API or
   hosted service needs a separate agreement. Quantized/GGUF/LoRA derivatives
   carry the same terms. So Sangam must **not bundle or redistribute the weights**
   and must not offer it as a hosted service; the compliant shape is: user
   downloads it themselves, accepts the gate themselves, runs it locally.
2. **Benchmark #1 is the hosted model, not the open one.** Rapidata Multi-step
   Image Edit leaderboard (Dec 15, 2026 snapshot, score 1,818) is hosted
   Ideogram 4.6 in Precise Edit mode, which "adds systems that are not in the
   open release, so results from 4.6 Dev will differ" (vendor's own words).
   Reel demos (jacket colour, warm lighting, identical face, mural build) match
   the vendor's showcase sequences (coat recolor, denim-jacket-to-campaign,
   blank-wall-to-heron-mural are literally the repo README examples), so they
   show what the family is marketed to do — **not proof the open weights match
   frame-for-frame**. No independent face-preservation test of Dev was found.
3. **Hardware honesty.** "Run it on your own GPU" means a 24 GB GPU for the
   quantized tiers and a 14–38 GB download. On a weak/no-GPU laptop this is not
   the local path; Sangam's non-AI image ops and hosted-provider path remain the
   fallback there. Never present it as lightweight.

## Precise-edit features extracted as Sangam requirements

Status key: **have** = in Sangam today with evidence; **partial** = mechanism
exists, precise-edit quality/path missing; **missing** = no evidence.
Sangam evidence checked in FEATURE_TRACEABILITY.json + code (read-only):
SG-0691 image generation via providers/OpenRouter (Implemented), SG-0692
natural-language image editing (Implemented but honestly narrow: deterministic
Pillow vocabulary — rotate/flip/grayscale/crop/resize via `parse_edit_instruction`
+ `POST /image/edit`; anything outside the vocabulary returns 422 naming the
provider-dependent remainder), SG-0693 variations/iterative refinement,
SG-0698 image/media history, ComfyUI local engine
(`mainfiles/backend/image_gen/engines.py`, `ComfyUIEngine`).

| # | Requirement (plain words) | Sangam status | Evidence / gap |
|---|---|---|---|
| E1 | One-sentence targeted edit: "change the jacket/coat colour, keep everything else the same" — only the named thing changes | partial | SG-0692 covers only deterministic ops; semantic recolor is the 422 provider-dependent remainder. No local precise-edit model wired. |
| E2 | Lighting-only change (warm lighting) with subject, pose, background unchanged | missing | No lighting/relight edit path; grayscale is the nearest deterministic op. |
| E3 | Face/identity stays identical across edits (same person, hair, expression unless asked) | missing | No identity-preservation mechanism or test in Sangam image editing. |
| E4 | Multi-step edit chain with no drift: feed result back in, 15+ edits, layout/lettering/face still fixed (mural step build: blank wall → finished mural one edit at a time) | partial | SG-0693 iterative refinement + SG-0698 history exist as surfaces; no drift measurement, no chain/branch UI proven for semantic edits. |
| E5 | Material/finish swap without moving anything (denim → suede, satin → knit/sequins/feathers) | missing | Provider-dependent remainder of SG-0692. |
| E6 | Product-to-campaign sequence: flat product shot → on a model → scene → campaign title, one checkable step at a time | missing | No staged product-edit workflow. |
| E7 | Colourways: cycle palettes on a design, layout and lettering frozen; exact colour control | partial | Deterministic recolor ops absent too (only grayscale); exact-hex control is a community-workflow claim, unverified for open Dev — treat as requirement, not vendor fact. |
| E8 | Text/lettering inside image: add, revise, move lettering, spelled correctly | missing | No in-image text editing; OCR (SG-0690) reads text, does not edit it. |
| E9 | Cleanup: remove mess/objects, everything else (incl. the dog) stays | missing | No object-removal/inpainting path evidenced. |
| E10 | Multi-reference combine: "put the jacket from image 1 on the model from image 2" (subject/product/style from several images, referred to by position) | missing | Attach/vision input exists (SG-0039/SG-0688); combining references into an edit does not. |
| E11 | Character/mascot consistency: restyle hat, palette, expressions, same character | missing | No character-consistency mechanism. |
| E12 | Scene build-up from nothing, one edit at a time (balcony furnished step by step) | partial | Generation (SG-0691) + iteration (SG-0693) surfaces exist; step-chain quality unproven. |
| E13 | Plain-language prompt auto-expanded to a structured caption locally (magic prompt, no API key), with an exact-prompt opt-out | missing | No structured-caption/magic-prompt layer for image edits; prompt is sent as written. |
| E14 | Region/box-targeted edit: draw a box, only the box changes | missing | Community ComfyUI workflow claim + hosted API mask; **not confirmed in the open Dev CLI** — requirement stands, vendor support unverified. |
| E15 | Local private run: images/prompts never leave the machine; quantized tiers with honest hardware labels (24 GB GPU, download size) | partial | ComfyUI engine + local-model philosophy exist; no model-download/licence-gate/hardware-fit UX for a 14–38 GB gated model. |
| E16 | Fine-tune on own product/character/style (LoRA), load community LoRAs | missing | No image LoRA training/loading surface. |
| E17 | Up to 4K output, flexible aspect (≤6:1), edit output keeps input dimensions | partial | Generation sizes exist via providers; 4K precise-edit path unproven. |
| E18 | Before/after compare + per-step undo/branch on the edit chain (derived UX requirement from E4; Sangam rule: visible activity + undo) | partial | History (SG-0698) exists; compare slider / step-level undo for edits not evidenced. |
| E19 | Licence gate UX: plain-words licence summary, user accepts/downloads themselves, revenue-limit warning, no weight bundling/redistribution, no hosted offering | missing | No gated-model licence flow in Sangam today. Required before any integration. |

Counts: 19 requirements — have 0, partial 7 (E1, E4, E7, E12, E15, E17, E18),
missing 12 (E2, E3, E5, E6, E8, E9, E10, E11, E13, E14, E16, E19).

## Adapt recommendation (no branding inside Sangam)

- **ADAPT as an optional local precise-edit engine, behind the licence gate —
  do not bundle weights, do not use the vendor name/branding in the UI**
  (credit in THIRD_PARTY_CREDITS / adapted register only, per Sangam rule).
  Sangam surface name stays generic, e.g. "Precise edit (local model)".
- **Cheapest honest path:** Sangam already has a ComfyUI engine
  (`ComfyUIEngine`). Add a precise-edit workflow template for a user-installed
  ComfyUI + user-downloaded weights (official ComfyUI templates exist), plus a
  Diffusers/CLI path later if needed. Sangam ships the workflow + UX (chain,
  compare, undo, licence gate), never the weights.
- **Also keep the provider path:** hosted precise-edit APIs (any vendor) remain
  the weak-laptop/no-GPU route through SG-0691's provider selection; the local
  engine is for privacy/no-per-image-cost on a 24 GB GPU. Say which is running,
  plainly, every time.
- **Quality gate before claiming:** run the reel's own four tests locally on the
  open weights (jacket recolor, warm lighting, face identity over ≥5 chained
  edits, mural step build) and publish the actual before/after + drift numbers
  internally. Until then, precise-edit quality in Sangam is **unproven**, and
  the hosted benchmark score must never be quoted as the open model's score.
- **Licence guardrails in code:** first-run plain-words licence card (non-
  commercial / <$1M revenue / no hosted offering), link out to accept the gate,
  hardware-fit check (VRAM + disk) before download guidance, attribution notice
  preserved. If Sangam ever crosses the revenue line or offers hosting, this
  engine needs a separate vendor agreement or removal — record that trigger.
- Priority: same priority as other given references (P1) for the requirement
  set; sequencing after chat-experience priority #1 is a coordinator call.

## Credit

Reference: @one.good.click reel (given by Abhishek). Model/code: Ideogram
(Ideogram 4.6 Dev; code Apache-2.0, weights Ideogram 4.6 Non-Commercial Model
Agreement). Sources read live 2026-12-17: https://ideogram.ai/models/4.6-dev ,
https://github.com/ideogram-oss/ideogram4.6 , plus search-result corroboration
(Hugging Face model ids, ComfyUI native support). No repo URL was invented; the
"comment REPO" funnel was not used.
