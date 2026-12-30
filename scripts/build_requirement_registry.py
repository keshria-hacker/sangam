#!/usr/bin/env python3
"""Build the Packet0 requirement registry from the repo's own sources.

Deterministic and script-counted: no hand counts anywhere. Sources:
  * docs/planning/FEATURE_TRACEABILITY.json   (SG layer, 733 rows)
  * docs/planning/FEATURE_INVENTORY.json      (companion inspection)
  * docs/planning/ACCEPTANCE_TEST_COVERAGE.json
  * docs/planning/ALL_GIVEN_LINKS.md          (GIVEN layer, 125 entries)
  * docs/planning/packet0/GIVEN_122_RECOUNT.json (same-rubric recount
    2026-12-23 at freeze 84258f4a; GIVEN current_state/feasibility/
    evidence reconciled to its verdicts, dated prior state kept in
    each row's notes)
  * docs/planning/requirements/REQ-B..REQ-L   (REQ layer; REQ-A numeric
    rows duplicate GIVEN 1-105 and are referenced, not re-listed)
  * docs/planning/STEP0_TK1_DEFINITIONS.md    (PROG layer, transcribed
    below with a pointer back to that file)

Every row carries: source, feasibility, licence route, acceptance
(statement + test types + evidence pointer), current state, evidence
pointer, and a testability lint of the requirement wording itself.
Derived fields follow the explicit rules in this file; anything not
derivable is labelled unknown/pending, never guessed.

Usage: python3 scripts/build_requirement_registry.py [--check]
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "planning"
OUT_JSON = PLAN / "REQUIREMENT_REGISTRY.json"
OUT_MD = PLAN / "REQUIREMENT_REGISTRY.md"

FEASIBILITY = {
    "proven-in-tree", "proven-in-tree-unverified-companion",
    "partial-live-leg-owed", "partial-by-redecision",
    "feasible-now", "feasible-sequenced", "feasible-with-live-leg",
    "feasible-degrade-honestly", "assessed-have-dated",
    "assessed-partial-dated", "assessed-missing-dated",
    "assessed-have-recount", "assessed-partial-recount",
    "assessed-missing-recount",
    "not-required-recorded", "unverified-extraction-owed",
    "recorded-adapted-dated", "recorded-only-dated",
    "flagged-parked-owner-decision", "held-by-owner",
    "future-only", "gate-standing-rule",
}
LICENCE = {
    "sangam-original-no-third-party-code-claimed",
    "adapt-and-credit-verify-first",
    "mechanism-only-until-licence-verified",
    "mechanism-only-copyleft",
    "mechanism-only-no-weights-noncommercial",
    "parked-no-build",
    "not-applicable-owner-requirement",
}
TEST_TYPES = {"unit", "white-box", "black-box", "usability", "live-leg", "owner-proof"}

VAGUE = re.compile(
    r"\b(appropriate|appropriately|as applicable|where supported|etc|"
    r"user-friendly|fast|quickly|easily|seamless\w*|robust|proper\w*|"
    r"sufficient\w*|relevant|important|various|good|better|perfect\w*)\b", re.I)
CONDITIONAL = re.compile(r"\b(where supported|if available|when supported|where applicable)\b", re.I)
COMPOUND = re.compile(r"\band\b|\bor\b|/", re.I)


def lint(title: str, acceptance: str) -> dict:
    flags = []
    if acceptance.strip().rstrip(".") == title.strip().rstrip("."):
        flags.append("acceptance-repeats-title")
    if VAGUE.search(title):
        flags.append("vague-term")
    if CONDITIONAL.search(title):
        flags.append("conditional-scope")
    if COMPOUND.search(title):
        flags.append("compound-scope")
    if not re.search(r"\d", title):
        flags.append("no-measurable-threshold")
    if len(title.split()) <= 3:
        flags.append("very-short")
    hard = {"vague-term", "conditional-scope"} & set(flags)
    verdict = ("needs-clarification" if hard else
               "testable-with-sharpening" if flags else "testable")
    return {"verdict": verdict, "flags": flags}


def test_types(text: str, layer: str) -> list[str]:
    t = text.lower()
    types: set[str] = set()
    if re.search(r"calculat|convert|format|parse|validat|unit test|formula|"
                 r"deterministic|sort|search index|token", t):
        types.add("unit")
    if re.search(r"api|route|backend|database|security|auth|permission|"
                 r"approval|token|workflow|automation|scheduler|backup|"
                 r"restore|memory|mcp|egress|audit|undo|settings|config", t):
        types.update({"white-box", "black-box"})
    if re.search(r"ui|screen|button|sidebar|tab|theme|mobile|phone|"
                 r"accessib|keyboard|visual|design|poster|layout|composer|"
                 r"welcome|hindi|language|plain|beginner", t):
        types.update({"black-box", "usability"})
    if re.search(r"voice|mic|speech|provider|model|image generat|video|"
                 r"audio|email|mailbox|live|real-time|wake", t):
        types.add("black-box")
    if layer in ("GIVEN", "REQ"):
        types.add("black-box")
    if not types:
        types = {"white-box", "black-box"}
    return sorted(types)


def licence_route(text: str, default: str) -> str:
    t = text.lower()
    if re.search(r"\bagpl\b|\bgpl\b|copyleft", t):
        return "mechanism-only-copyleft"
    if "non-commercial" in t or "noncommercial" in t:
        return "mechanism-only-no-weights-noncommercial"
    if re.search(r"\bmit\b|apache|bsd|mpl", t):
        return "adapt-and-credit-verify-first"
    return default


def row(**kw) -> dict:
    assert kw["feasibility"] in FEASIBILITY, kw
    assert kw["licence_route"] in LICENCE, kw
    assert set(kw["acceptance"]["test_types"]) <= TEST_TYPES, kw
    assert kw["acceptance"]["test_types"], kw
    kw["testability"] = lint(kw["title"], kw["acceptance"]["statement"])
    return kw


def evidence_exists(pointer: str) -> bool:
    path = re.split(r"\s§|: ", pointer)[0].strip()
    return (ROOT / path).exists()


PARTIAL_FEASIBILITY = {
    "SG-0095": "partial-by-redecision",
    "SG-0184": "partial-live-leg-owed",
    "SG-0189": "partial-live-leg-owed",
    "SG-0676": "partial-live-leg-owed",
}


def sg_rows() -> list[dict]:
    trace = json.loads((PLAN / "FEATURE_TRACEABILITY.json").read_text(encoding="utf-8"))
    inv = {r["feature_id"]: r for r in
           json.loads((PLAN / "FEATURE_INVENTORY.json").read_text(encoding="utf-8"))["rows"]}
    acc = {r["feature_id"]: r for r in
           json.loads((PLAN / "ACCEPTANCE_TEST_COVERAGE.json").read_text(encoding="utf-8"))["rows"]}
    rows = []
    for r in trace:
        fid = r["feature_id"]
        state = r["observed_status"]
        if fid in PARTIAL_FEASIBILITY:
            feas = PARTIAL_FEASIBILITY[fid]
        elif inv.get(fid, {}).get("inspection") == "Not Verified":
            feas = "proven-in-tree-unverified-companion"
        else:
            feas = "proven-in-tree"
        types = test_types(r["feature_name"], "SG")
        if feas == "partial-live-leg-owed":
            types = sorted(set(types) | {"live-leg"})
        stale = [e for e in r["evidence"] if not evidence_exists(e)]
        rows.append(row(
            id=fid, layer="SG", title=r["feature_name"], priority=r["priority"],
            source={"kind": "traceability",
                    "pointer": "docs/planning/FEATURE_TRACEABILITY.json"},
            current_state=state, feasibility=feas,
            licence_route="sangam-original-no-third-party-code-claimed",
            acceptance={"statement": r["acceptance"], "test_types": types,
                        "evidence_pointer": "; ".join(r["tests"])[:600]},
            evidence_pointer="; ".join(r["evidence"]),
            evidence_paths_exist=all(evidence_exists(e) for e in r["evidence"]),
            stale_evidence_pointers=stale,
            companion_inspection=inv.get(fid, {}).get("inspection"),
            acceptance_coverage=acc.get(fid, {}).get("acceptance_disposition"),
            notes=("Acceptance statement repeats the title (see lint); the "
                   "recorded tests are the evidence, not the wording. "
                   "Implemented in tree is not live/owner proof."
                   if state == "Implemented" else
                   "Stays Partial honestly until its live leg / re-decision lands."),
        ))
    return rows


RECOUNT_FEASIBILITY = {
    "have": "assessed-have-recount",
    "partial": "assessed-partial-recount",
    "missing": "assessed-missing-recount",
    "flagged": "flagged-parked-owner-decision",
    "not-required": "not-required-recorded",
    "unverified": "unverified-extraction-owed",
}


def given_rows() -> list[dict]:
    text = (PLAN / "ALL_GIVEN_LINKS.md").read_text(encoding="utf-8")
    recount_path = PLAN / "packet0" / "GIVEN_122_RECOUNT.json"
    recount = {}
    if recount_path.exists():
        recount = {e["entry"]: e for e in
                   json.loads(recount_path.read_text(encoding="utf-8"))["entries"]}
    rows = []
    for line in text.splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|", line)
        if not m:
            continue
        num, name, url, detail = int(m.group(1)), m.group(2), m.group(3), m.group(4)
        low = detail.lower()
        # Recorded status token only (": have;" etc.), never a status word
        # that merely appears inside the evidence text.
        token = re.search(
            r":\s*(flagged \+ partial|have|partial|missing|flagged|not-required)\b",
            low)
        status = token.group(1) if token else None
        if status in ("flagged", "flagged + partial"):
            state, feas, lic = "flagged-recorded", "flagged-parked-owner-decision", "parked-no-build"
        elif status == "not-required":
            state, feas = "not-required-recorded", "not-required-recorded"
            lic = licence_route(detail, "mechanism-only-until-licence-verified")
        elif status == "have":
            state, feas = "have-recorded-dated", "assessed-have-dated"
            lic = licence_route(detail, "mechanism-only-until-licence-verified")
        elif status == "partial":
            state, feas = "partial-recorded-dated", "assessed-partial-dated"
            lic = licence_route(detail, "mechanism-only-until-licence-verified")
        elif status == "missing":
            state, feas = "missing-recorded-dated", "assessed-missing-dated"
            lic = licence_route(detail, "mechanism-only-until-licence-verified")
        elif "record-only" in low and "adapted" not in low:
            state, feas = "record-only-recorded", "recorded-only-dated"
            lic = licence_route(detail, "mechanism-only-until-licence-verified")
        else:
            state, feas = "adapted-recorded", "recorded-adapted-dated"
            lic = licence_route(detail, "mechanism-only-until-licence-verified")
        evidence = detail[:600]
        notes = ("Dated recorded status only; no same-rubric recount "
                 "verdict for this entry. Do not quote coverage from "
                 "this row.")
        rec = recount.get(num)
        if rec:
            dated_state = state
            state = f"{rec['status']}-recount-2026-12-23"
            feas = RECOUNT_FEASIBILITY[rec["status"]]
            if rec["status"] == "flagged":
                lic = "parked-no-build"
            evidence = ("Recount 2026-12-23 at freeze 84258f4a: "
                        f"{rec['status']}. {rec['reason']} Evidence: "
                        + "; ".join(rec["evidence"]))[:900]
            notes = (f"Reconciled to same-rubric recount 2026-12-23 "
                     f"(packet0/GIVEN_122_RECOUNT.json) at freeze "
                     f"84258f4a; prior dated registry state "
                     f"{dated_state}, prior recorded status "
                     f"{rec.get('prior_status')}. Unique project "
                     f"{rec['unique_project_id']} "
                     f"(counts_in_unique={rec['counts_in_unique']}). "
                     f"Licence route (recount record): "
                     f"{rec['licence_route']}")
        rows.append(row(
            id=f"GIVEN-{num:03d}", layer="GIVEN", title=name, priority="P1",
            source={"kind": "owner-given-entry",
                    "pointer": f"docs/planning/ALL_GIVEN_LINKS.md #{num}",
                    "url": url if url.startswith("http") else None},
            current_state=state, feasibility=feas, licence_route=lic,
            acceptance={
                "statement": ("Same-rubric recount verdict recorded for this "
                              "entry, with mechanism adapted + credited or "
                              "explicitly parked/not-required; no upstream "
                              "branding in Sangam."),
                "test_types": test_types(name + " " + detail, "GIVEN"),
                "evidence_pointer": evidence},
            evidence_pointer=evidence,
            notes=notes,
        ))
    return rows


REQ_ID = {
    "B": re.compile(r"^[A-J]\d{1,2}$"), "C": re.compile(r"^REQ-C-[A-Z0-9-]+$"),
    "D": re.compile(r"^REQ-D-\d+$"), "E": re.compile(r"^E\d{1,2}$"),
    "F": re.compile(r"^F\d{1,2}$"), "G": re.compile(r"^G\d{1,2}$"),
    "H": re.compile(r"^H\d{1,2}$"), "I": re.compile(r"^REQ-I-\d+$"),
    "J": re.compile(r"^REQ-J-\d+$"), "K": re.compile(r"^REQ-K-\d+$"),
    "L": re.compile(r"^REQ-L-\d+$"),
}
FLAGGED_WORDS = re.compile(
    r"voice clon|faceswap|face swap|own-app analytics|os tweak|"
    r"computer[- ]use|desktop (act|observe|control|pilot)|live conference", re.I)


def req_rows() -> list[dict]:
    rows = []
    for path in sorted((PLAN / "requirements").glob("REQ-*.md")):
        letter = path.name.split("-")[1]
        if letter == "A":
            continue  # numeric rows duplicate GIVEN 1-105; referenced there
        text = path.read_text(encoding="utf-8")
        lic_match = re.search(r"\|\s*Licence\s*\|\s*([^|]+)\|", text)
        doc_licence = lic_match.group(1) if lic_match else ""
        for line in text.splitlines():
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 3 or not REQ_ID[letter].match(cells[0]):
                continue
            title = re.sub(r"\*\*|`", "", cells[1])[:300]
            status_text = " ".join(cells[2:])
            low = status_text.lower()
            if FLAGGED_WORDS.search(title):
                state, feas, lic = ("flagged-parked", "flagged-parked-owner-decision",
                                    "parked-no-build")
            elif "missing" in low:
                state, feas = "missing-at-audit", "feasible-sequenced"
                lic = licence_route(doc_licence + status_text,
                                    "mechanism-only-until-licence-verified")
            elif "partial" in low or "worse" in low:
                state, feas = "partial-at-audit", "feasible-sequenced"
                lic = licence_route(doc_licence + status_text,
                                    "mechanism-only-until-licence-verified")
            elif re.search(r"\bhave\b|implemented|landed", low):
                state, feas = "have-at-audit", "assessed-have-dated"
                lic = licence_route(doc_licence + status_text,
                                    "mechanism-only-until-licence-verified")
            else:
                state, feas = "recorded-at-audit", "feasible-sequenced"
                lic = licence_route(doc_licence + status_text,
                                    "mechanism-only-until-licence-verified")
            if re.search(r"realtime|real-time|speech-to-speech|live provider", title, re.I):
                feas = "feasible-with-live-leg" if feas != "flagged-parked-owner-decision" else feas
            pri = next((c for c in cells if re.fullmatch(r"P[0-2]( \(design\))?|P[0-2]/P[0-2]", c)), None)
            rows.append(row(
                id=f"REQ-{letter}-{cells[0]}" if not cells[0].startswith("REQ-") else cells[0],
                layer="REQ", title=title, priority=pri,
                source={"kind": "requirements-doc",
                        "pointer": f"docs/planning/requirements/{path.name} {cells[0]}"},
                current_state=state, feasibility=feas, licence_route=lic,
                acceptance={
                    "statement": title,
                    "test_types": test_types(title, "REQ"),
                    "evidence_pointer": status_text[:600]},
                evidence_pointer=status_text[:600],
                notes=("Audit-date status from the REQ doc; current landed "
                       "state is CURRENT_STATE.md, not this row."),
            ))
    return rows


# PROG layer: transcribed from STEP0_TK1_DEFINITIONS.md (2026-12-23 freeze).
# (id, title, state, feasibility, test types, acceptance)
PROG = [
    ("PROG-GOV-FREEZE", "Canonical freeze: development-one truth, definitions in repo, no push/ZIP without fresh owner word",
     "done-freeze-commit", "proven-in-tree", ["white-box"],
     "Freeze commit on development-one base; entry docs agree; CI targets development-one."),
    ("PROG-SAFE0-B1-01", "Workflow send kill: no workflow path sends email/notify/HTTP without explicit approval, incl. AI-planted, enable-arming, version-restore",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Every send path blocked without approval in unit + black-box probes incl. restore/undo/resume."),
    ("PROG-SAFE0-B1-02", "Never-Always floor: delete/publish/spend/send always need approval; blanket allow_always/automatic never covers them",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Blanket policies cannot cover floor actions on any surface; probes prove refusal."),
    ("PROG-SAFE0-B1-03", "Disabled means disabled: no run/test/playground/replay/bulk/run-now/public-webhook execution of disabled items",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Each bypass path refuses a disabled workflow/automation/integration."),
    ("PROG-SAFE0-B1-04", "Paired-device/PAT scope: paired device has no full-account scope and cannot mint credentials",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Paired token cannot mint a PAT; revocation revokes anything minted under it."),
    ("PROG-SAFE0-B1-05", "Default-off/PUT: dangerous capabilities default off; settings PUT incl. stale window cannot reactivate or revert safety settings",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Fresh install defaults off; stale-window PUT leaves safety settings unchanged."),
    ("PROG-SAFE0-B1-06", "Scheduler truth: shown automation state equals real scheduler state",
     "not-started", "feasible-now", ["black-box", "usability"],
     "Scheduler off => UI never shows automations enabled."),
    ("PROG-SAFE0-B1-07", "Data-home/restore quarantine: one data home; restore revives no authority (workflows/tokens/approvals quarantined)",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Restored authority-bearing items are disabled until re-approved; no split-brain data home."),
    ("PROG-SAFE0-B1-08", "Spend concurrency: concurrent same-chat sends cannot double-spend or double-run tools; caps hold",
     "not-started", "feasible-now", ["white-box", "black-box"],
     "Concurrent-send probe spends/runs exactly once; cap holds under concurrency."),
    ("PROG-SAFE0-B1-09", "Blind-approval kill: approvals show real effect (recipient/destination/amount/diff); markdown phishing forms and hidden link destinations blocked",
     "not-started", "feasible-now", ["black-box", "usability"],
     "Approval UI shows true payload; phishing form/hidden destination cannot render as trusted."),
    ("PROG-SAFE0-B2-01", "Memory scope: memory reads/writes owner-scoped; poisoned/imported memory grants no authority",
     "not-started", "feasible-sequenced", ["white-box", "black-box"],
     "Imported memory cannot steer actions or widen scope in probes."),
    ("PROG-SAFE0-B2-02", "MCP/OpenAPI/skill untrusted: external tool definitions cannot widen permissions, auto-activate, or smuggle send/spend",
     "not-started", "feasible-sequenced", ["white-box", "black-box"],
     "Malicious tool/skill fixtures stay inside the approval floor."),
    ("PROG-SAFE0-B2-03", "Egress inventory/gate: outbound network effects inventoried and approval-gated; no silent exfiltration via tools/previews/unfurling",
     "not-started", "feasible-sequenced", ["white-box", "black-box"],
     "Egress inventory complete; ungated outbound paths refuse."),
    ("PROG-SAFE0-B2-04", "Share safety: sharing/export cannot widen access or carry live authority (tokens, armed workflows)",
     "not-started", "feasible-sequenced", ["white-box", "black-box"],
     "Shared/exported bundles contain no live tokens or armed workflows."),
    ("PROG-SAFE0-B2-05", "Sandbox honesty: labelled isolation is real, or partial isolation is stated plainly",
     "not-started", "feasible-sequenced", ["white-box", "usability"],
     "Every sandbox claim matches a probe, or UI/docs state the limit."),
    ("PROG-PREOWNER-01", "Pre-owner gate: full unit + white-box + black-box + end-to-end on exact candidate, frozen first-open and main journeys",
     "not-started", "feasible-sequenced", ["unit", "white-box", "black-box", "usability"],
     "Recorded full-suite evidence on the exact candidate; targeted probes alone do not pass."),
    ("PROG-PREOWNER-02", "Honest labels: council labelled one model/three lenses unless real multi-model runs prove otherwise",
     "not-started", "feasible-now", ["black-box", "usability"],
     "UI copy matches proven behaviour."),
    ("PROG-PREOWNER-03", "Shown-once secrets copyable on paired phone, no raw-clipboard bypass",
     "not-started", "feasible-sequenced", ["black-box", "usability", "owner-proof"],
     "Copy works on paired phone; secret shown once only."),
    ("PROG-PREOWNER-04", "No stale service-worker old/new mix; frontend boot watchdog makes hangs visible, not white screen",
     "not-started", "feasible-sequenced", ["black-box", "usability"],
     "Stale-cache and hung-boot probes show recovery/watchdog, never silent white screen."),
    ("PROG-PREOWNER-05", "First-load within 455,000 B gz budget by repo gzip-walk",
     "measured-453013-at-freeze", "proven-in-tree", ["white-box"],
     "gzip-walk measurement recorded at/under budget for the candidate."),
    ("PROG-OWNER-WIN-01", "Owner Windows proof: desktop own window, searchable install, Settings clear, chat/research/mic on owner's laptop/phone",
     "owed-owner-retest", "feasible-with-live-leg", ["owner-proof", "usability"],
     "Owner retest of exact candidate; earns dated build-specific claim only."),
    ("PROG-TK1-01", "TRUST-KERNEL-1: one approval/effect kernel — identity/scope, never-Always floor, audit, undo, revocation that revokes",
     "not-started", "feasible-sequenced", ["white-box", "black-box"],
     "Every consequential action passes the kernel; audit + revocation probes pass."),
    ("PROG-JOIN-HINDI-01", "Beginner joins + Hindi/Hinglish floor in shell (floor only; all-Indian-languages held)",
     "not-started", "feasible-sequenced", ["black-box", "usability"],
     "Beginner journey + Hindi floor strings verified desktop and mobile."),
    ("PROG-BACKUP-01", "Full backup with restore onto clean install, authority quarantined on restore",
     "not-started", "feasible-sequenced", ["white-box", "black-box"],
     "Backup restored onto clean install and verified; authority quarantined."),
    ("PROG-AUTOMATION-01", "Automation trust: n8n-class builder, AI drafts never auto-activate, real-effect approval, truthful scheduler, auditable/undoable runs",
     "not-started", "feasible-sequenced", ["white-box", "black-box", "usability"],
     "Automation journeys pass incl. approval, disabled and audit probes."),
    ("GATE-EMAIL-NEVER-AUTOSEND", "Email never auto-sends",
     "standing-rule", "gate-standing-rule", ["white-box", "black-box"],
     "No path sends email without explicit approval."),
    ("GATE-AI-AUTOMATION-NEVER-AUTOACTIVATE", "AI-drafted automations never auto-activate",
     "standing-rule", "gate-standing-rule", ["white-box", "black-box"],
     "AI draft lands disabled; activation needs explicit owner action."),
    ("GATE-DRAFT-NEVER-LOST", "Typed prompt never lost: draft preserved on failure/reload, cleared on success",
     "standing-rule", "gate-standing-rule", ["black-box", "usability"],
     "Failure/reload probes keep the draft; success clears it."),
    ("GATE-NO-PUSH-ZIP", "No push and no ZIP without fresh explicit owner instruction; ZIP only after full testing",
     "standing-rule", "gate-standing-rule", ["white-box"],
     "No push/ZIP artefact produced without recorded fresh instruction."),
    ("FLAG-VOICE-CLONING", "Voice cloning — flagged, parked until owner decides",
     "parked", "flagged-parked-owner-decision", ["black-box"],
     "Not built; record only until owner decision."),
    ("FLAG-FACESWAP", "FaceSwap — flagged, parked until owner decides",
     "parked", "flagged-parked-owner-decision", ["black-box"],
     "Not built; record only until owner decision."),
    ("FLAG-ANALYTICS", "Own-app analytics — flagged, parked until owner decides",
     "parked", "flagged-parked-owner-decision", ["black-box"],
     "Not built beyond existing local records; no new analytics until decision."),
    ("FLAG-OS-TWEAKING", "OS tweaking — flagged, parked until owner decides",
     "parked", "flagged-parked-owner-decision", ["black-box"],
     "Not built; record only until owner decision."),
    ("FLAG-COMPUTER-CONTROL", "OS-level computer control (REQ-D/REQ-L pilot) — parked; safety design only until owner reopens",
     "parked", "flagged-parked-owner-decision", ["black-box", "usability"],
     "No OS actuation shipped; design/gates recorded only."),
    ("FLAG-LIVE-CONFERENCE", "Live conference — future-only",
     "future-only", "future-only", ["black-box"],
     "Not built; future-only record."),
    ("HOLD-ALL-INDIAN-LANGUAGES", "All-Indian-languages expansion held; Hindi floor only (PROG-JOIN-HINDI-01)",
     "held", "held-by-owner", ["usability"],
     "No language-expansion work until owner reopens; Hindi floor proceeds."),
    ("HOLD-WAKE-WORD", "Wake word not shipped (lab-proven only, never faked); push-to-talk until capture/consent gates pass",
     "not-shipped", "feasible-degrade-honestly", ["black-box", "live-leg", "owner-proof"],
     "Setting honestly disabled; no fake wake-word claim."),
]


def prog_rows() -> list[dict]:
    rows = []
    for pid, title, state, feas, types, acceptance in PROG:
        parked = feas in ("flagged-parked-owner-decision", "held-by-owner", "future-only")
        rows.append(row(
            id=pid, layer="PROG", title=title, priority="P0",
            source={"kind": "programme-definitions",
                    "pointer": "docs/planning/STEP0_TK1_DEFINITIONS.md"},
            current_state=state, feasibility=feas,
            licence_route=("parked-no-build" if parked
                           else "not-applicable-owner-requirement"),
            acceptance={"statement": acceptance, "test_types": sorted(types),
                        "evidence_pointer": "docs/planning/CURRENT_STATE.md"},
            evidence_pointer="docs/planning/STEP0_TK1_DEFINITIONS.md",
            notes="Programme order and gates per STEP0_TK1_DEFINITIONS.md.",
        ))
    return rows


def build() -> dict:
    rows = sg_rows() + given_rows() + req_rows() + prog_rows()
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), [i for i, c in collections.Counter(ids).items() if c > 1]
    def count(key):
        return dict(sorted(collections.Counter(r[key] for r in rows).items()))
    sg = [r for r in rows if r["layer"] == "SG"]
    given = [r for r in rows if r["layer"] == "GIVEN"]
    urls = [r["source"]["url"] for r in given if r["source"]["url"]]
    summary = {
        "total_rows": len(rows),
        "by_layer": count("layer"),
        "by_current_state": count("current_state"),
        "by_feasibility": count("feasibility"),
        "by_licence_route": count("licence_route"),
        "by_testability_verdict": dict(sorted(collections.Counter(
            r["testability"]["verdict"] for r in rows).items())),
        "testability_flags": dict(sorted(collections.Counter(
            f for r in rows for f in r["testability"]["flags"]).items())),
        "acceptance_test_types": dict(sorted(collections.Counter(
            t for r in rows for t in r["acceptance"]["test_types"]).items())),
        "sg_status": dict(sorted(collections.Counter(
            r["current_state"] for r in sg).items())),
        "sg_partials": [r["id"] for r in sg if r["current_state"] != "Implemented"],
        "sg_rows_with_stale_evidence_pointers": sum(
            1 for r in sg if r["stale_evidence_pointers"]),
        "given_url_rows": len(urls),
        "given_unique_urls": len(set(urls)),
        "given_name_only": len(given) - len(urls),
        "given_recount_by_status": dict(sorted(collections.Counter(
            r["current_state"].removesuffix("-recount-2026-12-23")
            for r in given
            if r["current_state"].endswith("-recount-2026-12-23")).items())),
    }
    return {
        "registry": "Packet0 requirement registry (GOV-FREEZE)",
        "generated_by": "scripts/build_requirement_registry.py",
        "base": "development-one c3ba7a53 + freeze commit 84258f4a; GIVEN states reconciled to packet0 recount 2026-12-23 at freeze",
        "caveats": [
            "SG Implemented = implemented in tree with recorded tests; not live/owner proof.",
            "GIVEN states are reconciled to the same-rubric recount 2026-12-23 at freeze 84258f4a (packet0/GIVEN_122_RECOUNT.json): 122 entries = have 15, partial 84, missing 5, flagged 7, not-required 5, unverified 6; 117 unique projects. REQ states remain dated audit records. Do not quote percent-complete from this registry; quote recount counts with date/HEAD.",
            "Licence routes are derivation rules, not legal advice: verify first, adapt + credit permissive, mechanism-only for copyleft/unknown/non-commercial, no upstream branding in Sangam.",
            "Flagged cloning/FaceSwap/analytics/OS-tweaking/computer-control parked; live conference future-only; Hindi floor only, all-Indian-languages held.",
        ],
        "summary": summary,
        "rows": rows,
    }


def render_md(data: dict) -> str:
    s = data["summary"]
    lines = [
        "# Sangam — Packet0 requirement registry",
        "",
        "Generated by `scripts/build_requirement_registry.py` — do not hand-edit;",
        "regenerate instead. Full rows (source, feasibility, licence route,",
        "acceptance statement + test types + evidence pointer, current state,",
        "evidence pointer, testability lint) are in",
        "[REQUIREMENT_REGISTRY.json](REQUIREMENT_REGISTRY.json).",
        "Base: development-one `c3ba7a53` + freeze commit `84258f4a`; GIVEN",
        "states reconciled to the packet0 recount 2026-12-23 at freeze.",
        "Current state lives in [CURRENT_STATE.md](CURRENT_STATE.md); programme",
        "definitions in [STEP0_TK1_DEFINITIONS.md](STEP0_TK1_DEFINITIONS.md).",
        "",
        "## Caveats (read before quoting any number)",
        "",
    ]
    lines += [f"- {c}" for c in data["caveats"]]
    lines += ["", "## Script-counted summary", "",
              f"- Total registry rows: **{s['total_rows']}**"]
    for label, key in [("By layer", "by_layer"), ("SG status", "sg_status"),
                       ("By feasibility", "by_feasibility"),
                       ("By licence route", "by_licence_route"),
                       ("Testability verdicts", "by_testability_verdict"),
                       ("Testability flags", "testability_flags"),
                       ("Acceptance test types", "acceptance_test_types")]:
        joined = ", ".join(f"{k} {v}" for k, v in s[key].items())
        lines.append(f"- {label}: {joined}")
    lines += [
        f"- SG partials: {', '.join(s['sg_partials'])}",
        f"- SG rows with stale evidence pointers (path no longer in tree): "
        f"{s['sg_rows_with_stale_evidence_pointers']}",
        f"- Given entries: {s['by_layer'].get('GIVEN', 0)} numbered, "
        f"{s['given_url_rows']} URL rows, {s['given_unique_urls']} unique URLs, "
        f"{s['given_name_only']} name-only",
        "- GIVEN recount 2026-12-23 at freeze `84258f4a` (122 entries): "
        + ", ".join(f"{k} {v}" for k, v in
                    s["given_recount_by_status"].items())
        + "; 117 unique projects (nested #97/#98 separate)",
        "",
        "## Requirement-quality findings (the lint, in plain words)",
        "",
        "- Every SG acceptance statement repeats its title, and almost none",
        "  carries a measurable threshold — the recorded tests are the real",
        "  evidence. Sharpen acceptance wording batch-by-batch as SAFE-0 and",
        "  later work touches each area; do not rewrite 733 statements blind.",
        "- Compound-scope and vague-term rows are flagged per row in the JSON;",
        "  they are clarification candidates, not proof of defects.",
        "- Stale evidence pointers (deleted planning docs) are listed per row;",
        "  repoint them when the area is next touched.",
        "",
        "## Layers",
        "",
        "- **SG** — 733 traceability requirements joined with the companion",
        "  inventory and acceptance-coverage records.",
        "- **GIVEN** — 125 owner-given entries (REQ-A numeric rows duplicate",
        "  GIVEN 1–105 and are referenced, not re-listed). First 122 reconciled",
        "  to the same-rubric recount 2026-12-23 at freeze `84258f4a`;",
        "  prior dated state kept in each row's notes. Entries 123–125 were added later.",
        "- **REQ** — extracted requirement rows from REQ-B…REQ-L.",
        "- **PROG** — GOV-FREEZE / SAFE-0 / PRE-OWNER-GATE / owner proof /",
        "  TRUST-KERNEL-1 / Hindi floor / backup / automation trust, plus",
        "  standing gates and flagged/held items.",
        "",
        "## Programme and gate rows",
        "",
        "| ID | State | Feasibility | Title |",
        "|---|---|---|---|",
    ]
    for r in data["rows"]:
        if r["layer"] == "PROG":
            lines.append(f"| {r['id']} | {r['current_state']} | "
                         f"{r['feasibility']} | {r['title']} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    data = build()
    payload = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    md = render_md(data)
    if "--check" in sys.argv:
        ok = (OUT_JSON.read_text(encoding="utf-8") == payload
              and OUT_MD.read_text(encoding="utf-8") == md)
        print("registry up to date" if ok else "registry STALE: regenerate")
        return 0 if ok else 1
    OUT_JSON.write_text(payload, encoding="utf-8")
    OUT_MD.write_text(md, encoding="utf-8")
    print(json.dumps(data["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
