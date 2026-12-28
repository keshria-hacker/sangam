"""security_engagement.py — Round AA lane G (given #124, defensive
adaptation only; credit A139 in docs/planning/ADAPTED_CODE_REGISTER.md).

Engagement discipline for Sangam's own security self-test (the hunt
campaign): before any active probe stage runs, the owner confirms
the rules of engagement in plain words and approves the exact plan.

What transferred from the reference is mechanism only — operator
approval of target + rules of engagement, plan mode (show the plan,
approve it, then run), and a blue-team investigation / fix-verify
record. Nothing else: no exploit, command-and-control, lateral
movement, privilege-escalation or credential-theft tooling exists
here or anywhere in Sangam, and no upstream code, installer, script
or branding was taken. Probes remain Sangam's existing defensive
checks over code the owner pastes in (static scan, fixed-template
PoC validation); they never touch a network target.

Rules enforced here (pure logic; routes own auth + persistence):
* a plan is born unapproved — creating it authorises nothing;
* the three RoE confirmations must each be exactly True (a truthy
  string or 1 does not confirm anything);
* checks are an allowlist of Sangam's defensive checks only;
* approval binds to the plan hash, so editing scope or plan after
  approval silently revokes nothing — it simply no longer matches,
  and the probe gate refuses until the owner re-approves;
* fix verification is an honest before/after record, never a claim:
  with no validated baseline it says so instead of "fixed".
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
from datetime import UTC, datetime

# The only checks a plan may name. Each maps to an existing Sangam
# defensive surface; there is deliberately no network/active check.
ALLOWED_CHECKS = (
    "static-scan",       # surface/hunt stages: P3-7 scanner over pasted code
    "poc-validate",      # validate stage: P3-14 fixed-template PoCs
    "taxonomy-review",   # OWASP checklist review (read-only)
    "scope-check",       # allow/deny scope file check (read-only)
)

# Probe stages and the plan check each one needs. Non-probe stages
# (sync, analyze, chain, report, ...) need no engagement approval:
# they run no check over code.
PROBE_STAGE_CHECKS = {
    "surface": "static-scan",
    "hunt": "static-scan",
    "validate": "poc-validate",
}

MAX_STOP_CONDITIONS_CHARS = 500
MAX_NOTES_CHARS = 1000
MAX_HISTORY = 50
MAX_FIX_VERIFICATIONS = 50

ROE_CONFIRMATIONS = (
    ("confirm_own_or_authorized",
     "Confirm this is your own Sangam, your own code or a system "
     "you are allowed to test."),
    ("confirm_no_third_party",
     "Confirm no other person's system, account or data is in scope."),
    ("confirm_defensive_only",
     "Confirm this check is only to find and fix problems in your "
     "own setup — not to harm anyone else."),
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def validate_plan(payload: dict | None) -> dict:
    """Normalise an engagement plan or raise ValueError (plain words).

    Returns the stored plan body (without status/hash/history)."""
    if not isinstance(payload, dict) or not payload:
        raise ValueError(
            "Show the plan first: confirm the rules and choose "
            "which checks may run.")
    for key, message in ROE_CONFIRMATIONS:
        if payload.get(key) is not True:
            raise ValueError(message)
    checks = payload.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("Choose at least one check for the plan.")
    normalised: list[str] = []
    for check in checks:
        if not isinstance(check, str) or check not in ALLOWED_CHECKS:
            raise ValueError(
                "That check is not one Sangam can run. Sangam only "
                "checks your own code for problems to fix.")
        if check not in normalised:
            normalised.append(check)
    if not isinstance(payload.get("stop_conditions"), str):
        raise ValueError(  # noqa: TRY004 — route maps ValueError to plain 422
            "Say when Sangam must stop — for example: stop at the "
            "first confirmed problem and report it.")
    stop = payload["stop_conditions"].strip()
    if not stop:
        raise ValueError(
            "Say when Sangam must stop — for example: stop at the "
            "first confirmed problem and report it.")
    if len(stop) > MAX_STOP_CONDITIONS_CHARS:
        raise ValueError("Keep the stop rule short and plain.")
    if payload.get("notes") is not None and \
            not isinstance(payload.get("notes"), str):
        raise ValueError("Keep the plan notes short.")
    notes = (payload.get("notes") or "").strip()
    if len(notes) > MAX_NOTES_CHARS:
        raise ValueError("Keep the plan notes short.")
    return {
        "confirmations": {key: True for key, _ in ROE_CONFIRMATIONS},
        "checks": normalised,
        "stop_conditions": stop,
        "notes": notes,
    }


def _str_list(value: object) -> list[str]:
    """Only a real list of strings counts; anything else is empty
    (fail closed — a checks string must never substring-match)."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def plan_hash(scope: dict, plan: dict) -> str:
    """Bind approval to the exact scope + plan the owner saw."""
    if not isinstance(scope, dict):
        scope = {}
    if not isinstance(plan, dict):
        plan = {}
    confirmations = plan.get("confirmations")
    canonical = {
        "kind": scope.get("kind") if isinstance(
            scope.get("kind"), str) else "",
        "target": scope.get("target") if isinstance(
            scope.get("target"), str) else "",
        "allowlist": sorted(_str_list(scope.get("allowlist"))),
        "checks": sorted(_str_list(plan.get("checks"))),
        "stop_conditions": plan.get("stop_conditions") if isinstance(
            plan.get("stop_conditions"), str) else "",
        "notes": plan.get("notes") if isinstance(
            plan.get("notes"), str) else "",
        "confirmations": confirmations if isinstance(
            confirmations, dict) else {},
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def stored_plan_refusal(engagement: object) -> str | None:
    """Plain refusal if a stored plan record is not exactly the
    shape validate_plan produces. RAB-C judge: a crafted or
    restored record with confirmations dropped, checks spelled
    as one string, or a non-allowlisted check added — hash
    recomputed to match — still ran probes, because only the
    hash and status were judged. Shape is judged first now."""
    if not isinstance(engagement, dict) or not engagement:
        return ("There is no plan to approve yet — show the plan "
                "first.")
    confirmations = engagement.get("confirmations")
    if not isinstance(confirmations, dict) or any(
            confirmations.get(key) is not True
            for key, _ in ROE_CONFIRMATIONS):
        return ("The rules were not all confirmed for this plan. "
                "Show the plan again and confirm every rule.")
    checks = engagement.get("checks")
    if not isinstance(checks, list) or not checks or any(
            not isinstance(check, str)
            or check not in ALLOWED_CHECKS for check in checks):
        return ("That plan names a check Sangam cannot run. Show "
                "a new plan with only Sangam's own checks.")
    stop = engagement.get("stop_conditions")
    if not isinstance(stop, str) or not stop.strip() or \
            len(stop) > MAX_STOP_CONDITIONS_CHARS:
        return ("That plan has no clear stop rule. Show the plan "
                "again and say when Sangam must stop.")
    notes = engagement.get("notes", "")
    if not isinstance(notes, str) or len(notes) > MAX_NOTES_CHARS:
        return "That plan is not readable. Show the plan again."
    return None


def new_engagement(scope: dict, payload: dict | None,
                   previous: object = None) -> dict:
    """A fresh plan record, born unapproved (off). Creating or
    replacing a plan never carries an old approval over — but
    the audit history and fix-verify records do carry over, so
    showing a new plan cannot erase the blue-team record."""
    plan = validate_plan(payload)
    history: list[dict] = []
    fix_verifications: list[dict] = []
    if isinstance(previous, dict):
        history = [h for h in (previous.get("history") or [])
                   if isinstance(h, dict)]
        fix_verifications = [
            r for r in (previous.get("fix_verifications") or [])
            if isinstance(r, dict)]
    history.append({"event": "plan-shown", "at": _now_iso()})
    return {
        **plan,
        "status": "planned",
        "plan_hash": plan_hash(scope, plan),
        "created_at": _now_iso(),
        "approved_at": "",
        "history": history[-MAX_HISTORY:],
        "fix_verifications": fix_verifications[-MAX_FIX_VERIFICATIONS:],
    }


def approve_engagement(scope: dict, engagement: dict | None,
                       confirm: object, supplied_hash: object) -> dict:
    """Approve the exact shown plan. Raises ValueError plainly."""
    shape_refusal = stored_plan_refusal(engagement)
    if shape_refusal:
        raise ValueError(shape_refusal)
    if confirm is not True:
        raise ValueError(
            "Tick confirm to approve this exact plan. Nothing runs "
            "until you do.")
    current = plan_hash(scope, engagement)
    if supplied_hash != current or engagement.get("plan_hash") != current:
        raise ValueError(
            "The plan changed since it was shown, so the old "
            "approval does not cover it. Look at the new plan and "
            "approve that one.")
    approved = dict(engagement)
    approved["status"] = "approved"
    approved["approved_at"] = _now_iso()
    approved["history"] = _append_history(
        engagement, "plan-approved")
    return approved


def _append_history(engagement: dict, event: str,
                    detail: str = "") -> list[dict]:
    history = [h for h in (engagement.get("history") or [])
               if isinstance(h, dict)]
    entry = {"event": event, "at": _now_iso()}
    if detail:
        entry["detail"] = detail[:500]
    history.append(entry)
    return history[-MAX_HISTORY:]


def probe_refusal(scope: dict, stage: str) -> str | None:  # noqa: PLR0911 — one refusal per fail-closed shape
    """Plain refusal if a probe stage may not run, else None.

    Fail closed: no plan, unapproved plan, a plan whose hash no
    longer matches the scope, or a plan that does not name this
    stage's check all refuse."""
    check = PROBE_STAGE_CHECKS.get(stage)
    if check is None:
        return None
    if not isinstance(scope, dict):
        scope = {}
    engagement = scope.get("engagement")
    if not isinstance(engagement, dict) or not engagement:
        return ("Before Sangam checks code, show the plan and "
                "confirm the rules: your own code or system only, "
                "nobody else's, and only to fix problems. Then "
                "approve the plan.")
    shape_refusal = stored_plan_refusal(engagement)
    if shape_refusal:
        return shape_refusal
    if engagement.get("status") != "approved":
        return ("The plan is shown but not approved yet. Approve "
                "the exact plan first — nothing runs before that.")
    if engagement.get("plan_hash") != plan_hash(scope, engagement):
        return ("The plan or its scope changed after approval, so "
                "that approval no longer covers it. Show the plan "
                "again and approve the new one.")
    if check not in (engagement.get("checks") or []):
        return ("The approved plan does not include this check. "
                "Show a new plan that names it and approve that.")
    return None


def fix_verification_record(*, before_validated: int,
                            after_validated: int,
                            after_unvalidated: int,
                            note: str = "",
                            baseline_files: object = None,
                            checked_file: object = None) -> dict:
    """Blue-team fix-verify verdict from counts only. The pasted
    code itself is never stored.

    RAC-C: counts alone let unrelated clean code "verify" a fix —
    paste any tidy snippet under a different filename and the
    record claimed verified-fixed. When the owner names the file
    checked and it is none of the files the confirmed problems
    were found in, the verdict says so instead of claiming a fix.
    No filename named (the paste-in UI) keeps the counts verdict:
    there is no file evidence either way."""
    before_validated = max(0, int(before_validated))
    after_validated = max(0, int(after_validated))
    after_unvalidated = max(0, int(after_unvalidated))
    def _norm(path: str) -> str:
        # RAC judge: ./src/app.py and src\app.py are the same
        # file as src/app.py (Windows spelling), not a different
        # one; a same-named file in another folder still is.
        # RAD-C: dot segments resolve too (src/../app.py is
        # app.py), via normpath rather than prefix stripping.
        # RAI-C: a quoted/backticked paste ("src/app.py") and a
        # decomposed-unicode name are the same file too.
        import unicodedata

        text = path.strip().strip("\"'`").strip()
        # RAX-C: a bullet/numbered checked list and a
        # ", and" list name the same files; the marker
        # is list furniture, not part of the name.
        text = re.sub(r"^(?:[-*\u2022]|\d+[.)])\s+", "", text)
        # RAX judge: a checkbox/check-mark checked list
        # names the same file ("[x] …", "- [x] …", "✓ …",
        # "… ✓"); "(test)" alone stays a different file.
        # RAY-C: a checked-box mark and a variation-
        # selector check mark name the same file; an
        # unchecked box stays a different file.
        text = re.sub(
            r"^(?:[-*\u2022]\s*)?\[[xX]\]\s+"
            r"|^[✓✔✅\u2611]\ufe0f?\s*",
            "", text)
        text = re.sub(r"\s*[✓✔✅\u2611]\ufe0f?$", "", text)
        text = re.sub(r"^and\s+", "", text, flags=re.IGNORECASE)
        # RAY judge: "fixed/DONE/FIXED <file>" and a
        # "[fixed]/(fixed) <file>" prefix are state, not
        # which file ("(todo)/(pending)/(wip)/(draft)/
        # (test)/(v2)/(copy)/(old)/(backup)" stay).
        text = re.sub(
            # RBA-C: a remedied/mitigated/handled prefix
            # (bare, bracketed or //) is state too.
            r"^(?:fixed|done|healed|solved|closed|remedied"
            r"|mitigated|handled|corrected|repaired"
            r"|patched|addressed|cleared)\s+(?=[\w./\\-])", "",
            text, flags=re.IGNORECASE)
        text = re.sub(
            r"^[\(\[]\s*(?:fixed|done|healed|solved|closed"
            r"|remedied|mitigated|handled|corrected"
            r"|repaired|patched|addressed|cleared)"
            r"\s*[\)\]]\s+",
            "", text, flags=re.IGNORECASE)
        # RAZ judge: "// solved <file>" is state too.
        text = re.sub(
            r"^//\s*(?:fixed|done|healed|solved|closed"
            r"|remedied|mitigated|handled|corrected"
            r"|repaired|patched|addressed|cleared)\s+",
            "", text, flags=re.IGNORECASE)
        # RAL-C: angle-bracketed, parenthesised and
        # markdown-linked pastes name the same file.
        # RAQ-C: image markdown and markdown with a title
        # name the same file too.
        markdown = re.fullmatch(
            r"!?\[[^\]]*\]\(<?([^<>\s]+)>?"
            r"(?:\s+(?:[\"'][^\"']*[\"']|\([^)]*\)))?\)", text)
        if markdown:
            text = markdown.group(1).strip()
        if len(text) > 2 and text[0] in "<(" \
                and text[-1] in ">)":
            text = text[1:-1].strip()
        # RAQ-C: «…»/“…”/‘…’ quote wraps and ||…||/==…==
        # wraps name the same file too.
        for left, right in (("«", "»"), ("“", "”"),
                            ("‘", "’"), ("||", "||"),
                            ("==", "=="), ("【", "】"),
                            ("〈", "〉"), ("‹", "›"),
                            # RAT-C: 《》/〚〛/〘〙/『』 wraps.
                            ("《", "》"), ("〚", "〛"),
                            ("〘", "〙"), ("『", "』")):
            if len(text) > len(left) + len(right) \
                    and text.startswith(left) \
                    and text.endswith(right):
                text = text[len(left):-len(right)].strip()
                break
        # RAN-C: [ ]/{ } and ** wraps name the same file too.
        # RAO-C: single */_/~ and ~~ emphasis wraps, and an
        # unmatched opening bracket from a paste, likewise.
        for wrap in ("**", "__", "~~", "*", "_", "~"):
            if len(text) > 2 * len(wrap) and text.startswith(wrap) \
                    and text.endswith(wrap):
                text = text[len(wrap):-len(wrap)].strip()
                break
        if len(text) > 2 and text[0] in "[{" \
                and text[-1] in "]}":
            text = text[1:-1].strip()
        elif len(text) > 1 and text[0] in "([{":
            text = text[1:].strip()
        # RAI judge: file:///src/app.py and the editor spelling
        # src/app.py:42[:7] are the same file, not a different
        # one — the line suffix is where, not which.
        if text.lower().startswith("file://"):
            text = text[len("file://"):]
            if text.lower().startswith("localhost/"):
                text = text[len("localhost"):]
            # file:///src/app.py names src/app.py here.
            text = text.lstrip("/")
        elif text.lower().startswith("file:"):
            # RAS-C: file:src/app.py is the same spelling.
            # RAU judge: "file: src/app.py" label too.
            text = text[len("file:"):].strip().lstrip("/")
        elif re.match(r"(?i)(?:vscode|cursor)://file/", text):
            # RAT-C: an editor link names the same file.
            text = re.sub(r"(?i)^(?:vscode|cursor)://file/",
                          "", text).lstrip("/")
        # RAK-C: an editor-link fragment (src/app.py#L42) is
        # where, not which — like the :42 suffix.
        # RAL-C: a ?plain=1 query and percent-encoding
        # (src%2Fapp.py) are spellings, not a different file.
        from urllib.parse import unquote

        # RAX judge: "src/app.py # fixed" is an annotation,
        # not an editor fragment — shed it before the split.
        text = re.sub(
            r"\s*#\s*(?:modified|fixed|updated|changed|"
            r"edited|checked|verified|done|patched|"
            r"resolved|reviewed|rechecked|merged|deployed|"
            r"live|prod|production|dev|staging|tested)$",
            "", text, flags=re.IGNORECASE)
        text = unquote(text.split("#", 1)[0].split("?", 1)[0])
        # RAQ-C: line words first, so a combined spelling
        # ("src/app.py:10-20 (line 10)") sheds both suffixes;
        # "lines 10 to 20", "line: 10" and "[line 10]" are
        # where, not which, like "(line 10)".
        text = re.sub(
            # RAS-C: "src/app.py at line 10" likewise.
            r"\s*(?:[-–—]\s*)?[\(\[]?\s*,?\s*(?:at\s+)?"
            r"lines?\s*:?\s*\d+"
            r"(?:\s*(?:-|–|—|,|to)\s*\d+)?[\)\]]?$",
            "", text, flags=re.IGNORECASE)
        # RAQ judge: "lines 10-20 in src/app.py" and the
        # @L10 editor suffix are where, not which.
        text = re.sub(
            r"^lines?\s*:?\s*\d+"
            r"(?:\s*(?:-|–|—|,|to)\s*\d+)?\s+in\s+",
            "", text, flags=re.IGNORECASE)
        # RAU judge: "line 10 of src/app.py" and a
        # "file: src/app.py" / "path: src/app.py" label are
        # where/which spellings, not a different file.
        text = re.sub(
            r"^lines?\s*:?\s*\d+"
            r"(?:\s*(?:-|–|—|,|to)\s*\d+)?\s+of\s+",
            "", text, flags=re.IGNORECASE)
        # RAX judge: a fixed:/after:/checked:/verified:
        # prefix is state, not which file.
        # RAY-C: a DONE:/FIXED: prefix is state likewise;
        # TODO: stays a different file.
        # RAZ-C: a PATCHED:/RESOLVED: prefix is state too.
        text = re.sub(
            r"^(?:fixed|after|checked|verified|done|patched"
            r"|resolved|addressed|corrected|healed|solved"
            # RBA-C: a REMEDIED:/MITIGATED:/HANDLED:
            # prefix is state too.
            r"|closed|remedied|mitigated|handled|repaired"
            r"|cleared)"
            r"\s*:\s+", "",
            text, flags=re.IGNORECASE)
        text = re.sub(r"^(?:file|path|filename)\s*:\s+",
                      "", text, flags=re.IGNORECASE)
        text = re.sub(r"@L\d+(?:-L?\d+)?$", "", text,
                      flags=re.IGNORECASE)
        # RAU-C: a bracketed line/range suffix
        # ("src/app.py [10]", "src/app.py [10-20]") is
        # where, not which.
        text = re.sub(
            r"\s*\[\d+(?:\s*(?:-|–|—|,|to)\s*\d+)?\]$",
            "", text, flags=re.IGNORECASE)
        # RAO-C: a :10-20 line range is where, not which,
        # like the :42[:7] suffix. RAP-C: the comma spelling
        # :10,20 likewise. RAQ-C: :L10, :10,20,30,
        # :10-20,30-40, an en-dash range, :10..20 and a
        # trailing colon after the range likewise.
        text = re.sub(
            r":L?\d+(?::\d+)?"
            r"(?:\s*(?:[-–—,]|\.\.)\s*L?\d+(?::\d+)?)*"
            r"\s*-?\s*:?$", "", text, flags=re.IGNORECASE)
        # RAV-C: an edit annotation ("src/app.py (modified)",
        # "[fixed]", "- updated") is state, not which file;
        # "(copy)"/"(1)" stay a different file.
        # RAW-C: patched/resolved/reviewed/rechecked, a
        # colon annotation, and final/latest/current/HEAD/
        # working-tree state likewise; "(v2)" stays a
        # different version.
        text = re.sub(
            # RAY-C: a brace annotation, repaired/working/
            # shipped state, a branch/date annotation and
            # a trailing FIXED/DONE are state, not which
            # file; "(test)"/"(v2)"/"(copy)"/"(old)" stay.
            r"\s*(?:[\(\[\{]\s*(?:modified|fixed|updated|new|"
            r"changed|edited|checked|verified|done|patched|"
            r"resolved|reviewed|rechecked|final|latest|"
            r"current|head|working\s+tree|after|post-fix|"
            # RAX-C: ok/pass/passed/clean/green/approved/
            # complete state, a branch name, and a
            # commit/branch annotation are state, not
            # which file; "(v2)"/"@v2" stay a version.
            r"after\s+fix|ok|pass|passing|passed|clean|"
            r"green|approved|accepted|confirmed|complete|"
            r"completed|finished|ready|main|master|"
            r"develop|development|"
            # RAX judge: merged/deployed/live/prod/dev/
            # staging/tested state likewise.
            r"merged|deployed|live|prod|production|dev|"
            r"staging|tested|repaired|working|works|shipped|"
            # RAZ-C: addressed/corrected/improved/finalized/
            # stable/passes and fix-applied/verified state,
            # and a <fixed> annotation, likewise; "(draft)"/
            # "(wip)"/"(test)"/"(v2)" stay a different file.
            r"addressed|corrected|amended|improved|enhanced|"
            r"optimized|refactored|cleaned|tidied|polished|"
            r"finalized|stable|passes|"
            r"fix\s+(?:applied|verified)|"
            r"released|hotfix|bugfix|fix|okay|fine|good|"
            r"healed|solved|closed|"  # RAZ judge
            # RBA-C: remedied/mitigated/handled and
            # verified-fixed/fix-complete/all-good/
            # no-issues state likewise; "(todo)"/
            # "(pending)"/"(draft)"/"(wip)" stay.
            r"remedied|mitigated|handled|cleared|"
            r"verified\s+fixed|fix\s+complete|"
            r"all\s+good|no\s+issues|"
            r"main\s+branch|branch\s+main|on\s+main|"
            r"in\s+main|today|yesterday|"
            r"\d{4}-\d{2}-\d{2})\s*[\)\]\}]"
            r"|[\(\[\{]\s*(?:commit\s+[0-9a-f]{7,40}"
            r"|branch\s*:\s*[^\]\)\}]+)\s*[\)\]\}]"
            r"|(?:[-–—:|#;,]|//)\s*(?:modified|fixed|updated|changed|"
            r"edited|checked|verified|done|patched|"
            r"resolved|reviewed|rechecked|merged|deployed|"
            r"live|prod|production|dev|staging|tested|"
            r"repaired|working|works|shipped|released|"
            r"healed|solved|closed|remedied|mitigated"
            r"|handled)"
            r"|\s+(?:fixed|done|patched|resolved|healed"
            r"|solved|closed|remedied|mitigated|handled"
            r"|corrected|repaired|addressed|cleared)"
            r"|\s*<\s*(?:fixed|done|patched|resolved|healed"
            r"|solved|closed|remedied|mitigated|handled)"
            r"\s*>"
            r"|@\s*(?:head|main|master|develop"
            r"|[0-9a-f]{7,40}|\d{4}-\d{2}-\d{2}))$",
            "", text, flags=re.IGNORECASE)
        # RAL judge: trailing colon / unmatched paren too.
        text = text.rstrip(".,;:!)]}")
        cleaned = posixpath.normpath(unicodedata.normalize(
            "NFC", text).replace("\\", "/"))
        # RAK-C: /src/app.py names the same file the file://
        # spelling above already maps to src/app.py.
        cleaned = cleaned.lstrip("/")
        # RAH-C: the owner's Windows spelling src/App.py is the
        # same file as src/app.py — case alone read as a
        # different file and refused an honest re-check.
        return "" if cleaned == "." else cleaned.casefold()

    # RAV-C: a checked list naming several files
    # ("src/app.py, src/other.py" / "… and …") re-checks
    # each of them; one of several stays not-fully-checked.
    # RAW-C: a newline- or pipe-split checked list
    # re-checks each file it names, like the comma list.
    _split = [part for part in re.split(
        # RAX-C: a slash-joined checked list likewise.
        r"\s*[,;|]\s*|\s+and\s+|\s*[+&]\s*|\s*\n\s*"
        r"|\s+/\s+",
        checked_file)
        if part.strip()] if isinstance(checked_file, str) else []
    # A comma line list ("src/app.py:10,20,30") is one file:
    # only split when every part names a file-like path.
    if len(_split) > 1 and not all(
            re.search(r"[./\\]", part) for part in _split):
        _split = [checked_file]
    checked_parts = [_norm(part) for part in _split]
    checked_set = {part for part in checked_parts if part}
    checked = ", ".join(sorted(checked_set))
    # RAR-C: a placeholder filename ("unknown"/"paste"/"-")
    # names no file — unnamed honesty, not a different file.
    placeholders = (
        "unknown", "paste", "-", "n/a", "none", "untitled",
        # RAS-C: the same placeholder in words.
        "unknown file", "not named", "null", "undefined",
        "tbd", "--", "the file", "same file", "checked file",
        # RAS judge: the same placeholder in other words.
        "na", "not applicable", "not specified",
        "unspecified", "missing", "blank", "empty",
        "placeholder",
        # RAT-C: the same placeholder in still other words.
        "nil", "not provided", "not available",
        "the checked file", "that file", "this file", "same",
        "above file", "previous file", "todo", "fixme",
        "pending", "xxx",
        # RAU-C: the same placeholder in still other words.
        "above", "previous", "file", "filename", "path",
        "the above file", "the previous file", "your file",
        "my file", "a file", "any file")
    if checked_set and checked_set <= set(placeholders):
        checked_set = set()
        checked = ""
    known_files = {_norm(f) for f in baseline_files
                   if isinstance(f, str) and f.strip()} \
        if isinstance(baseline_files, (list, tuple, set)) else set()
    known_files.discard("")
    # RAT-C: a placeholder baseline file names no file —
    # unknown-baseline honesty, not a known different file.
    # RAU-C: a placeholder beside a known file is still a
    # baseline problem whose file was never re-checked.
    placeholder_baseline = bool(known_files & set(placeholders))
    known_files.difference_update(placeholders)
    # RAD-C: re-checking one of several baseline files clean
    # claimed "verified-fixed" for all of them — the other
    # files' confirmed problems were never re-checked.
    unchecked = sorted(known_files - checked_set) if checked else []
    if before_validated > 0 and checked and not known_files:
        # RAH-C: baseline findings with no file on record (the
        # file field is optional when a finding is planted) plus
        # a named checked file claimed "verified-fixed" for any
        # tidy snippet — the different-file guard only fired
        # when a baseline file was known. Unknown is not proof.
        verdict = "unknown-baseline-file"
        summary = (
            "The confirmed problem(s) on record name no file, so "
            f"checking {checked} cannot prove they are fixed. "
            "Paste the fixed code without a filename, or record "
            "which file each problem was found in and check that "
            "file again.")
    elif before_validated > 0 and checked and known_files \
            and not checked_set <= known_files:
        verdict = "different-file"
        summary = (
            f"The confirmed problem(s) were found in "
            f"{', '.join(sorted(known_files))}, but this check ran "
            f"on {checked}. That cannot prove the fix — paste the "
            "fixed code from the same file and check again.")
    elif before_validated <= 0:
        verdict = "no-baseline"
        summary = ("No confirmed problem was on record before, so "
                   "this run cannot prove a fix. It only shows "
                   f"{after_validated} confirmed problem(s) now.")
    elif after_validated == 0 and unchecked:
        verdict = "not-fully-checked"
        summary = (f"Before: {before_validated} confirmed "
                   f"problem(s). {checked} now checks clean, but "
                   f"{', '.join(unchecked)} was not re-checked, "
                   "so this cannot prove every fix yet — paste "
                   "the fixed code from each file and check again.")
        if placeholder_baseline:
            summary += (" Another confirmed problem names no "
                        "file, so it was not re-checked either.")
    elif after_validated == 0 and placeholder_baseline \
            and checked:
        verdict = "not-fully-checked"
        summary = (f"Before: {before_validated} confirmed "
                   f"problem(s). {checked} now checks clean, but "
                   "another confirmed problem names no file, so "
                   "it was not re-checked — this cannot prove "
                   "every fix yet. Record which file each "
                   "problem was found in and check that file "
                   "again.")
    elif after_validated == 0:
        verdict = "verified-fixed"
        summary = (f"Before: {before_validated} confirmed "
                   "problem(s). After your fix: none confirmed. "
                   "The fix holds for the checks that ran.")
    elif after_validated < before_validated:
        verdict = "partly-fixed"
        summary = (f"Before: {before_validated} confirmed "
                   f"problem(s). After: {after_validated} still "
                   "confirmed. Some are fixed; some remain.")
    else:
        verdict = "still-present"
        summary = (f"Before: {before_validated} confirmed "
                   f"problem(s). After: {after_validated} still "
                   "confirmed. The fix did not remove them.")
    if unchecked and verdict in ("partly-fixed", "still-present"):
        summary += (f" {', '.join(unchecked)} was not "
                    "re-checked either.")
    if not checked and known_files and verdict in (
            "verified-fixed", "partly-fixed", "still-present"):
        # RAQ-C: no filename named keeps the counts verdict,
        # but the summary must not imply every baseline file
        # was re-checked — it cannot say which of them this
        # paste came from.
        summary += (
            " No filename was named for this check, so it "
            "does not say which of "
            f"{', '.join(sorted(known_files))} it checked.")
    if after_unvalidated:
        # RAH-C: unconfirmed candidates still showing were
        # silently dropped from the summary — "none confirmed"
        # read as "all clear". RAI-C: every verdict names
        # them, not only the fixed/partly ones.
        summary += (f" {after_unvalidated} unconfirmed "
                    "candidate(s) still show: not proven "
                    "problems, but not cleared either.")
    return {
        "at": _now_iso(),
        "before_validated": before_validated,
        "after_validated": after_validated,
        "after_unvalidated": after_unvalidated,
        "verdict": verdict,
        "summary": summary,
        "note": str(note or "").strip()[:500],
    }


def record_fix_verification(engagement: dict, record: dict) -> dict:
    updated = dict(engagement)
    rows = [r for r in (engagement.get("fix_verifications") or [])
            if isinstance(r, dict)]
    rows.append(record)
    updated["fix_verifications"] = rows[-MAX_FIX_VERIFICATIONS:]
    updated["history"] = _append_history(
        engagement, "fix-verified", record.get("verdict", ""))
    return updated
