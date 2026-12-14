# P15-STRESS — DNS-rebinding TOCTOU closed by address pinning (Phase 15)

Branch `p15-stress`, base `d799a663`. Counts unchanged: 729/4/0
(verified from FEATURE_TRACEABILITY.json, 733 rows).
No push/packaging/white-box/black-box, language held, flagged
decisions untouched.

## Method

Inventoried every outbound fetch path in `mainfiles/backend`
(httpx/urllib call sites) and classified each: (a) user-supplied
arbitrary URL, public-only guard; (b) user-configured server
(provider base URL, MCP http server, Gotify, local engines,
devqa probes, graph/voice servers — local/LAN legitimate by
design, explicit configuration); (c) fixed host (GitHub API/raw,
Hugging Face, web-search engines, connector OAuth token URLs from
the registry); (d) allowlisted security-recon/download targets;
(e) provider-returned download URLs (untrusted output).
Failing-first: `tests/test_p15_stress.py` — 10 of 15 failed pre-fix
(unpinned URL handed to httpx, artifact import following redirects,
no use-time revalidation, unbounded skill reads), then 3 more for
provider-returned downloads (2 failed pre-fix; the media one passed
pre-fix only by attempting a real connection and failing).

## Findings fixed

### P1 — DNS-rebinding TOCTOU (carried from P13/P14) + redirect bypass

- **Pinning core** (`ingest_url.resolve_url` → `PinnedTarget`,
  `pinned_stream`/`pinned_request`/`pinned_get_sync`): the host is
  resolved exactly once, every address checked (public-only by
  default; `allow_private` opt-in still refuses
  link-local/reserved/multicast/unspecified), and the connection
  goes to a validated IP directly. The original name rides in the
  `Host` header (a caller-supplied Host is preserved — it cannot
  move the connection) and TLS SNI + certificate hostname
  verification use the original name via httpcore's
  `sni_hostname` extension — no second resolution, no TLS bypass.
  Connect failure tries the next validated address (request not
  yet sent, safe for any method). Env proxies are bypassed for
  pinned fetches: a proxy would re-resolve the name, defeating
  the pin, and would verify TLS against the IP. Redirects still
  never followed. IPv6 brackets, non-default ports, IDNA hosts,
  and IPv4-mapped addresses handled.
- **Pinned call sites**: `get_capped` (knowledge/notebook/research
  ingest, feed sync, URL seeder, automation `http_fetch`),
  workflow `crawl`/`http_request`/ntfy-webhook `notify`,
  `crawl_job` robots+page (the explicit `allow_local` fixture path
  unchanged), calendar subscription ICS fetch, OpenAPI tool spec
  fetch + operation calls (`allow_private_host` opt-in preserved,
  same plain-language messages).
- **Artifact external import** (`_fetch_external`) was worse than
  TOCTOU: urllib resolved a second time AND followed redirects to
  unvalidated hosts, so a public URL could bounce the fetch onto a
  LAN address. Now `pinned_get_sync`; redirects refused honestly
  ("use the final address"), shared public check (CGNAT included),
  credentials/control-char rules, 5 MB cap mid-stream.
- **CalDAV sync + telemetry export** validated only at save time;
  DNS could move afterwards and credentials would follow. Both now
  re-validate + pin at use time (`resolve_configured_url`: https
  public-only; plain http only for a localhost name that still
  resolves to loopback). The injected-transport test seam is
  unchanged.
- **Provider-returned download URLs**: image engines fetched
  `item["url"]` with no guard and no cap (LAN/metadata SSRF +
  unbounded memory from provider output). Same-origin as the
  configured server (local image server) is fetched capped at
  32 MiB; off-origin must be public-only pinned. Media
  (video/music) off-origin downloads were name-checked only
  (`is_local_url` does not resolve); now pinned public-only too.

### P2 — unbounded upstream reads / path escape

- **Skill importer** (`skills/importer.github_fetcher`): listing,
  per-file, total, and file-count reads were unbounded; the `ref`
  was interpolated unvalidated (a `../` ref could walk the raw URL
  out of the named repo). Now capped (1 MiB listing / 5 MiB file /
  16 MiB total / 200 files, honest refusal), ref validated
  (branch/tag/sha shape, no `..`), path segments quoted. Fixed
  GitHub hosts + https remain the trust anchor there.
- **Pack feed** (`pack_updates.fetch_feed`): operator-configured
  URL, read now capped at 2 MiB.

Verified already-good (not changed): provider/model endpoints and
MCP/Gotify/local-engine/devqa/graph/voice servers are explicit
user configuration where local/LAN is the feature — pinning them
public-only would break the product, and https certificate checks
or explicit localhost rules bound rebinding there; fixed-host
fetches (GitHub/HF/search/OAuth) rely on TLS to the named host;
security download redirects already re-validate per hop;
`validate_url` messages/behaviour unchanged for save-time callers.

## Decisions (delegated, recorded here + CODEX + CHANGELOG)

- Pinned fetches bypass env proxies (`trust_env=False`): a proxy
  re-resolves and defeats pinning. A proxy-only network will see
  ingest/tool/webhook fetches fail honestly rather than silently
  unpinned; provider/local paths keep proxy behaviour.
- Artifact import no longer follows redirects (consistent with
  every other Sangam fetch); the error says to use the final
  address.
- Caps: provider image download 32 MiB; skill import 5 MiB/file,
  16 MiB total, 200 files; pack feed 2 MiB.

## Evidence

- `tests/test_p15_stress.py`: **18 passed**, including real-socket
  proofs: HTTP connection to the pinned IP carrying the original
  Host header, and HTTPS to 127.0.0.1 with a certificate issued for
  the hostname verifying successfully (SNI/hostname check use the
  name, never an IP bypass).
- Neighbours isolated, all passing in smaller groups (shared
  `/tmp` tmpfs filled repeatedly under parallel batches — several
  combined runs failed with `database or disk is full` /
  `No space left on device` and were re-run green): phase2
  remainder + calendar 15+1, p13+p14 stress + openapi tools 39,
  workflow task controls 28 (one genuine break found and fixed:
  `pinned_stream` now enters the client context like the old code
  instead of calling `aclose`, which repo test doubles lack),
  opt6 + telemetry 46, p8-conn2 + kb-sync, deep-infra + artifact
  capability 55, deep-skills + kb-sync 36, phase3 workflows +
  p9 stress + 2 singles 36, image-gen + foundation-media 38.
- Ruff: no new findings in any touched file (counts at or below
  base per file); new test file clean. Counts 729/4/0 verified.

## Honest leftovers

- Browser-render lane (`pixel_rag`): Chromium resolves the name
  itself; the single-host scope pattern bounds where it may go,
  but rebinding inside the browser is not pinned
  (`--host-resolver-rules` pinning is a possible follow-up).
- User-configured endpoints (providers, MCP, Gotify, local
  engines) remain unpinned by design (see above); a hostile DNS
  answer for a configured https name is bounded by certificate
  verification, for a configured http LAN name it is the user's
  own network trust.
- Fixed-host urllib fetches (skill importer, pack feed) still
  follow redirects on their fixed/operator hosts; bodies are now
  capped.
- No browser probe (subagent has no live browser); milestone
  sweep should ingest a real page, import an external image, and
  run an http_request automation once.
