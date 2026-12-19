# FIX41-F — deep feature-working audit (owner feedback 2026-12-19 18:36 IST)

Owner: chat + research working; replies stop at length limit (Python
snake game incomplete); suggestions/thinking confusing; analyze and
other features not working; code not proper; too many defects.
Method: code audit of every mode + live backend API audit (fresh
account) + sandbox runs. Real qwen2.5:0.5b leg attempted here but
the shared VM CPU was saturated by parallel round-41 agents (direct
Ollama generate timed out at 110s) — model-quality legs are NOT
claimed from this batch; owner laptop retest is the proof.

## Feature matrix (honest)
| Feature/mode | Verdict | Evidence |
|---|---|---|
| Chat | works (owner-confirmed) | streaming route; length cap defect below |
| Fast | works as effort preset; no visible change on a model without reasoning efforts | popovers applyModePreset |
| Think/Heavy | disabled with plain reason when model has no adjustable reasoning | modeUnavailableReason |
| Analyze | WAS effectively Chat (one vague system sentence) → FIXED: plain 4-section shape, shown calculation, missing/unsure | chat_stream_routes |
| Research | works (owner-confirmed); web-search toggle + citations | mode wiring |
| Agent/Council | gated on tool-calling model with plain reason | modeUnavailableReason |
| Code mode/workspace + chat code | WAS cut at 512 tokens on tiny local models + no completeness guidance → FIXED cap 2048 + complete-runnable guidance | ollama.py, chat_stream_routes |
| Code Run button | python/py worked; python3 rejected, input()/pygame jargon → FIXED aliases + plain errors | live API before/after |
| Documents | works: create + docx/pdf/md export real bytes | live API |
| Sheet | create works | live API |
| Automation/workflows | list works; empty workflow refused plainly; AI drafts never auto-activate (standing rule, prior rounds) | live API |
| Media (image) | honest failure when no engine (job failed with reason, not fake success); message still names env vars — remaining polish | live API |
| Suggestions/chips | WAS confusing (copied assistant questions, jargon generics, unfiltered model text, chips after "hi") → FIXED plain/relevant-or-none, max 3, truncated reply gets only "Continue this reply", old cached chips re-cleaned | chat_depth + route, live heuristic before/after |
| Length limit | WAS silent 512 cap on tiny models; truncated flag + Continue existed but cap hit constantly → cap 2048; still-truncated replies flagged with Continue + single clear chip. No auto-continue (spend/time surprise on weak laptop) | ollama.py |
| No-model | instant commands/documents/automation surfaces work without a model (prior rounds); chat needs a model, stated plainly | code + prior evidence |

## Remaining honest gaps
- Real-model quality (Analyze shape followed? snake game complete?)
  needs owner laptop retest; small models may still ignore guidance.
- Media no-engine message names env vars instead of a Settings path.
- Fast mode is invisible on non-reasoning local models.
- Thinking confusion is batch A/UI scope, not duplicated here.
