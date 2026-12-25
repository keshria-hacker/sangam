# PRE-OWNER-GATE R6 close-out — candidate `d25def2c1`

Closed 2026-12-25 IST. **Verdict: NOT PASSED as a full gate.**
No push, no ZIP, owner not asked to test. This close-out
separates what this Linux computer can prove from what only
the owner's Windows laptop/phone can prove, so the gate does
not loop forever re-running local sections while Windows
legs stay owed. No check is weakened and no pass/perfect
claim is made: a section is LOCAL PASS only with rerun
evidence on the exact candidate; everything else stays owed
by name.

## LOCAL PASS on `d25def2c1` (rerun evidence, this computer)

- §1 identity stamp: 3,069 tracked files, 1,626 test files,
  first-load 454,502 / 455,000 B gz.
- §2 secret scan: 0 secret-shaped in 2,877 scanned files
  (pattern list only; rescan before any archive/push).
- §4–§6 frozen first-open/second-launch/browser-trap:
  PASS on Linux bundle logic, fresh ready 8.20 s, browser
  trap zero invocations. Record:
  `PREOWNER_GATE_R6_FROZEN.md` (`031282d7f`).
- §7 PowerShell 5.1 static audit: PASS static (ASCII, CRLF,
  no post-5.1 patterns). Execution is Windows-owed below.
- §8 full suite, reconciled shards (never one single green
  run): **14,383 collected / 14,270 passed / 0 failed /
  113 skipped** — A–G 3,918/0, H–O 587/0, P1 5,850/0,
  P2 2,532/0, Q–S 1,098/0, T–Z 285/0 (passed/failed).
  The TTFT timing flake passed in-chunk; tolerance
  unchanged. Skipped = untested (live-provider/network/
  placeholder legs), not passed.
- §10 backup/restore/rollback test sets: 20 + 14 passed
  on Linux. Full §10 rehearsal narrative still owed in
  the static record (`PREOWNER_GATE_R6.md`, `d5e20962e`).

## WINDOWS-PROOF-OWED (cannot pass on this computer)

- §3 delivery archive: partial — extraction rehearsal only;
  no delivery archive exists until the owner asks for a ZIP.
- §7 PowerShell 5.1 execution on Windows.
- §11 owner Windows proof: build/install, Windows Search,
  own window (not browser), no white screen, WebView2 GUI,
  installer/Start/Desktop/uninstall, taskbar icon, existing
  login/data, transparent chat, Settings one place, mic
  dictation editable, close/reopen, second launch.
- Real provider/model, real phone QR pairing, live
  service-worker update cycle, usability/cosmetic/customer
  end-to-end on the real device.

## Engineer decision (recorded 2026-12-25)

Local sections above are done for this candidate; re-running
them unchanged proves nothing new. The gate therefore does
**not** restart as another identical local round. Next gate
movement is the Windows-proof leg (§3 archive only on owner
word, §7 execution + §11 on his laptop, one step at a time)
once the owner says to proceed — or a fresh local gate on a
new candidate if code changes (any fix restarts local
evidence for the touched sections). Gate stays NOT PASSED
until the Windows legs pass on an exact candidate; owner
proof earns only a dated, build-specific claim, never
perfect/bug-free.

## Merge record

R6 lane records merged serially `--no-ff`, records only,
seam after each (secret rescan 0, first-load
454,502 / 455,000 B gz), `development` synced tree-equal
after every merge: lane 39 static `d5e20962e`, 40 §8 A–G
`fd030ad76`, 41 H–O `3849ea28e`, 42 P1 `1eb3b6a26`,
43 P2 `7a1c8c823`, 44 Q–S `f5a22c694`, 45 T–Z `0caef3b55`,
46 §4–§6 frozen `031282d7f`.

## Claim allowed

"Candidate `d25def2c1`, gate R6: local sections pass on
this computer (§8 reconciled 14,383/14,270/0/113, §4–§6
frozen PASS Linux, secret 0/2,877); Windows legs (§3
archive, §7 execution, §11 owner proof, real
provider/model/phone) still owed — gate not passed, not
perfect."
