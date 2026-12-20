# SWARM-G — security/safety depth

Branch `swarm-g-security` from `7e9753a6`, worktree
`~/workspace/sangam-swarm-g`. No push/ZIP, counts 729/4/0
unchanged. Owner retest pending — nothing claimed
fixed/perfect for Abhishek until he rebuilds and retests
on Windows. RESUME.md left for the seam (parallel swarms).

## Safety audit (probes first, five streams)

Approvals, email/message-never-sends, scrub, PAT and
credential twins re-checked. Every ask/block case below
was allow-tier at base; reads (models/list/status/dir
listing) were and stay allow. PAT route sweep (816
mutation routes): approval/budget/notification authority
doors already session-only, re-pinned; no new PAT door
found (saved-transform run, media rerun, runs/resume
payload, trigger/automation/workflow enable guards are
deliberate in-handler shapes, left as designed).
Deliberately left: invented/prefix-less secret shapes,
`~/.config/op/config` (account address, no token),
Cursor/LM Studio configs (no key by construction).

## Fixes

1. **New ask rule**
   `shell-guard/email-spend-publish-delete-swarm-g`
   (`run_guardrails.py`): MagicBell/DoubleTick message
   sends, metered spend (Moonshot/Kimi, BigModel/Zhipu,
   MiniMax, DashScope, SiliconFlow, Nebius, Baseten
   predict, fal, Pika, Suno, Speechmatics jobs, StepFun,
   Qianfan, Lambda, Sarvam speech/translate), automation
   activation (Trigger.dev/Inngest/Activepieces webhook
   fire, `mage run`, `luigi --module`).
2. **Credential twins** (`permission_policy.py`,
   block-tier): sbt/ghci/ocaml/utop/guile/sbcl/clj/amm/
   kotlin/dbshell/mongo histories, ipython
   `history.sqlite`, Bitwarden CLI/other-spelling
   `data.json`, Jupyter runtime kernel files + server
   config (live token), `.sgptrc`, `~/.llm/keys.json`.
3. **Scrub parity** (`memory/defense.py`,
   `code_workspace.py`): Inngest `signkey-prod/test-`,
   Zhipu `<32hex>.<16>` and bare JWT (MiniMax keys) were
   redacted from logs/errors but stored whole in memory
   defense and passed the code gate. All four lists now
   agree; ordinary words/dates survive.
4. **PAT doors re-pinned session-only**: email send,
   tool-permission choice, budgets, Gotify/channel
   notification config + test send, connector
   permissions, MCP servers, run-budget reset, night
   settings, workflow/automation/agent run. Reads,
   ordinary writes and notify stay ordinary.

## Verification

Isolated (`run_isolated_tests.py --cached-embeddings`,
scratch `/dev/shm/swarmg`): new
`test_swarm_g_security.py` (7 tests) plus neighbours
(`test_p51b23_e.py`, `test_p51b22_e.py`,
`test_security_redaction.py`,
`test_p3_3_run_guardrails.py`,
`test_permission_matrix.py`): **142 passed**, 0 failures
(one Pika direct-`/generate` pattern fix during the run,
re-run green). Ruff: new test file clean; 56 errors in
the four touched backend files are pre-existing at base
(same count stashed). No perfect/zero-defect claim;
SG-0095/0184/0189/0676 stay Partial, wake word not
shipped.
