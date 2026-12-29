"""undo_journal.py — P48-UNDO: the real undo journal (REQ-C §7/§10).

Before this batch undo was per-tool: a delete descriptor for things
just created, a plain-language note for restores, and an honest
"can't undo" for every delete and file write. Now every wired
mutation records its inverse here, owner-scoped, in the same
transaction where the handler has one:

- settings / model switch: the previous value;
- note / document (artifact) / workflow create: delete it again
  (a workflow that was since turned on is refused, plainly);
- update: the previous snapshot, restored for real;
- delete: the full snapshot (soft-delete — the row goes, the
  journal keeps the way back, same id);
- automation / workflow on-off: the previous state;
- file write/edit: the pre-write text snapshot (size-capped;
  secret-shaped files like ``.env`` are never snapshotted).

Rules that never bend:

- **Secrets are never journaled.** Payloads are scrubbed recursively
  (any key naming a secret/token/password/key/authorization loses
  its value) before storage, snapshots exclude webhook/share
  secrets by construction, and only allowlisted settings can be
  restored.
- **Exactly once.** Undo claims the entry with a conditional
  pending -> undoing update; a second undo (double click, retry,
  another tab) is refused in plain words, never applied twice.
  A restore that fails returns the entry to pending with the
  reason, so the person can fix the cause and try again.
- **Owner-scoped.** Another account's entry does not exist as far
  as list/undo are concerned.
- **Bounded.** Payloads over the cap are not journaled at all (the
  caller says so honestly instead of offering a broken Undo), and
  only the newest ``MAX_ENTRIES_PER_USER`` entries are kept.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .undo_journal_models import UndoJournalEntry

#: One inverse payload may hold at most this many JSON characters
#: (a document snapshot with versions, a file snapshot). Bigger
#: actions are honestly not journaled.
MAX_PAYLOAD_CHARS = 2_000_000
#: File snapshots are text-only and capped tighter.
MAX_FILE_SNAPSHOT_CHARS = 1_000_000
#: Retention: newest entries per account; older ones (and their
#: soft-deleted snapshots) are dropped when a new entry lands.
MAX_ENTRIES_PER_USER = 500

INVERSE_KINDS = frozenset({
    "setting_restore", "note_delete", "note_restore",
    "artifact_delete", "artifact_restore", "workflow_delete",
    "workflow_restore", "automation_restore", "file_restore",
    # P49-UNDO: calendar, automation create/delete, life entries,
    # tasks/goals/projects — same journal, conflict-guarded.
    "calendar_delete", "calendar_restore",
    "automation_delete", "life_delete", "life_restore",
    "task_delete", "task_restore", "goal_delete", "goal_restore",
    "project_delete",
    # P50-JARVIS: telling preferences + cancelled night task.
    "telling_restore", "night_requeue",
    # FIX23-E2E: deleting a custom agent was the one delete with
    # no journal entry — undo then undid something older instead
    # and the agent stayed gone.
    "agent_restore",
    # FIX23-E2E: deleting a chat was likewise unjournaled — the
    # conversation (the heart of Sangam) was the one thing undo
    # could not bring back.
    "chat_restore",
    # FIX24-E2E: the REST deletes a customer clicks (document,
    # project, workflow, notebook, saved prompt) were unjournaled
    # even where the agent-tool delete already was — undo then
    # undid an older action and the thing stayed gone.
    "notebook_restore", "prompt_restore", "project_restore",
    # SAFE-0 Batch 2: memory delete/edit undo — the snapshot
    # carries status/origin/provenance, so undo restores the
    # record exactly (a pending memory comes back pending, never
    # silently approved).
    "memory_restore",
    # G2: deleting an uploaded file (Files workspace) was the one
    # customer delete with no journal entry — permanent, no Undo,
    # while chat/memory/notebook deletes all restore.
    "uploaded_file_restore",
    # H3: a single notebook note/source delete (the notebook
    # screen offered no way to remove either at all).
    "notebook_note_restore", "notebook_source_restore",
    # H4: trigger / result-connection / media-job deletes were
    # permanent with no Undo, unlike automation/workflow deletes.
    "run_trigger_restore", "automation_integration_restore",
    "media_job_restore",
    # RJ-F: habit delete was the remaining permanent delete — the
    # habit and its whole tick history went with no way back, while
    # the life entries beside it on the same screen restore.
    "habit_restore",
    # Round P-D: deleting an email draft was permanent with no
    # Undo, unlike calendar/life/habit deletes beside it.
    "email_draft_restore",
    # Round T-B: deleting a research job was permanent with no
    # Undo — report, sources and ledger went for good.
    "research_job_restore",
    # RZ-A: shared-folder grant create/change/revoke undo —
    # restores the previous permission/revoked state (a grant
    # that did not exist before is revoked again).
    "folder_grant_restore",
})

#: Plain-words retention, surfaced in the API/tool/UI so pruning is
#: never a silent surprise: only the newest entries per account are
#: kept, and a pruned entry's soft-deleted snapshot goes with it.
RETENTION_NOTE = (
    f"Undo keeps the newest {MAX_ENTRIES_PER_USER} actions per "
    "account. Older "
    "actions drop off the list and can no longer be undone.")

# FIX6-JARVIS: siblings the approval preview already knew
# (passphrase/pwd/pin/jwt/salt/cvv/card_number/connection_string/
# bare private/encryption/master/ssh) rode through journaling and
# get_workflow verbatim — the two scrubbers must not disagree on
# what a secret is called.
_SECRET_KEY_RE = re.compile(
    r"(secret|token|password|passwd|passphrase|(?<![a-z])pwd(?![a-z])|api[_-]?key|apikey|"
    r"access[_-]?key|authorization|credential|private|share[_-]?token|"
    r"webhook|cookie|session|bearer|master|encryption|signing|"
    r"accountkey|dsn|otp|totp|(?<![a-z])pin(?![a-z])|"
    r"(?<![a-z])(?:jwt|salt|cvv|cvc)(?![a-z])|card[_-]?number|"
    r"connection[_-]?string|seed[_-]?phrase|mnemonic|signature|"
    r"keystore|(?<![a-z])(?:ssh|pgp|gpg)(?![a-z])|"
    # FIX7-JARVIS: code/link/uri/financial siblings (approval
    # preview parity; client_id/public_key stay readable).
    r"recovery[_-]?code|backup[_-]?code|verification[_-]?code|"
    r"one[_-]?time[_-]?code|security[_-]?code|oauth[_-]?code|"
    r"signed[_-]?url|presigned[_-]?url|share[_-]?url|"
    r"magic[_-]?link|reset[_-]?link|mongodb[_-]?uri|"
    r"connection[_-]?uri|service[_-]?account[_-]?key|"
    r"access[_-]?key[_-]?id|(?<![a-z])(?:iban|ssn)(?![a-z])|"
    r"account[_-]?number|routing[_-]?number|"
    # FIX31-BACKEND: PKCE/OAuth credential names.
    r"code[_-]?verifier|client[_-]?assertion|"
    r"security[_-]?answer|maiden[_-]?name|"
    # FIX36-BACKEND: gift_card/gst_number/national_id and
    # mongo/ldap URLs rode through journaling (the tray list
    # learned them too; named here so the journal stands alone).
    r"gift[_-]?card|gst[_-]?number|national[_-]?id|"
    r"(?:mongo|ldap)[_-]?(?:url|uri)|"
    # FIX37-BACKEND: authenticator/grant/device/user codes,
    # hint/recovery answers, acct/passport-no/voter-card,
    # telegram/signal codes, conn_string/db_url and wrapping/
    # emergency/registration/vendor *_key rode through
    # journaling (the tray list learned them too; named here
    # so the journal stands alone).
    r"authenticator[_-]?code|authorization[_-]?code|"
    r"grant[_-]?code|device[_-]?code|user[_-]?code|"
    r"hint[_-]?answer|recovery[_-]?answer|acct[_-]?number|"
    r"passport[_-]?no|voter[_-]?card|telegram[_-]?code|"
    r"signal[_-]?code|conn[_-]?string|db[_-]?(?:url|uri)|"
    r"(?:wrapping|emergency|registration|cloudflare|heroku|"
    r"render)[_-]?key|key[_-]?material|paper[_-]?key|"
    # FIX38-BACKEND: passphrase_hint, drivers-licence/dl/vat/
    # ein/tax-id numbers, cvv_number/mpin, biometric/
    # fingerprint/face templates, voice_print, retina_scan and
    # kerberos_keytab rode through journaling (the tray list
    # learned them too; named here so the journal stands alone).
    r"passphrase[_-]?hint|drivers?[_-]?licen[cs]e|"
    r"dl[_-]?number|vat[_-]?number|ein[_-]?number|"
    r"tax[_-]?id[_-]?number|cvv[_-]?number|mpin|"
    r"(?:biometric|fingerprint|face)[_-]?template|"
    r"voice[_-]?print|retina[_-]?scan|kerberos[_-]?keytab|"
    r"social[_-]?security[_-]?number|"
    # FIX39-BACKEND: *_no numbers, cvv/cvc codes, biometric
    # identifiers, medical/insurance/policy/imei/sim numbers
    # and subscription_key rode through journaling (the tray
    # list learned them too; named here so the journal stands
    # alone). account_id/policy_id stay readable.
    r"aadha+r[_-]?no|pan[_-]?no|ssn[_-]?no|"
    r"social[_-]?security[_-]?no|bank[_-]?account[_-]?no|"
    r"account[_-]?no|routing[_-]?no|iban[_-]?no|"
    r"ration[_-]?card[_-]?no|driving[_-]?licen[cs]e[_-]?no|"
    r"medical[_-]?record[_-]?no|insurance[_-]?no|"
    r"policy[_-]?no|imei[_-]?no|sim[_-]?no|"
    r"cvv[_-]?code|cvc[_-]?code|"
    r"secret[_-]?question[_-]?answer|cookie[_-]?id|"
    r"fingerprint[_-]?id|face[_-]?id[_-]?data|"
    r"iris[_-]?scan|palm[_-]?print|biometric[_-]?data|"
    r"health[_-]?id|subscription[_-]?key|"
    # FIX40-BACKEND: *_number identity/financial compounds,
    # gift/redeem codes, backup/challenge answers, biometric
    # hash/embedding/data, health/insurance cards, workspace/
    # project/team/user/customer/seller/buyer/admin/tenant
    # keys, coin seeds and beneficiary/wallet addresses rode
    # through journaling (the tray list learned them too;
    # named here so the journal stands alone).
    r"ration[_-]?card[_-]?number|"
    r"driving[_-]?licen[cs]e[_-]?number|"
    r"medical[_-]?record[_-]?number|insurance[_-]?number|"
    r"policy[_-]?number|imei[_-]?number|sim[_-]?number|"
    r"(?:credit|debit)[_-]?card[_-]?number|"
    r"voter(?:[_-]?id)?[_-]?number|"
    r"(?:epf|uan|pf|esi|tan|cin|din|transit|aba|cheque|"
    r"check|loan|mortgage|pension|atm|pin|otp|mpin|cvc|gstin|totp)"
    r"[_-]?number|(?:beneficiary|sender|receiver)[_-]?account|"
    r"(?:wallet|bitcoin|ethereum)[_-]?address|"
    r"(?:gift|redeem|redemption)[_-]?code|"
    r"(?:backup|challenge)[_-]?answer|"
    r"fingerprint[_-]?hash|(?:face|voice)[_-]?embedding|"
    r"(?:iris|palm|gait|dna|genome)[_-]?data|"
    r"(?:health|insurance)[_-]?card|"
    r"(?:workspace|project|organization|organisation|team|"
    r"user|customer|seller|buyer|admin|tenant)[_-]?key|"
    r"(?:bitcoin|ethereum|solana)[_-]?seed|psk[_-]?value|"
    # FIX43-B: provisioning_uri, service_role/server *_key,
    # *_pat, scratch/activation codes, (client_)assertion,
    # saml_response, recovery_words and database_pass rode
    # through journaling (text lists learned them too).
    r"provisioning[_-]?uri|(?:service[_-]?role|server|consumer|"
    r"client|storage|merchant|decryption|vault)[_-]?key|"
    r"[a-z][a-z0-9]{0,20}[_-]pat|scratch[_-]?codes?|"
    r"activation[_-]?code|(?:client[_-]?)?assertion|"
    r"saml[_-]?response|recovery[_-]?words|"
    r"(?:database|db|user|admin|login|account|wifi)[_-]?pass|"
    r"entry[_-]?code|atm[_-]?code|(?<![A-Za-z])(?:tpin|epin)(?![A-Za-z])|code[_-]?verifier|serial[_-]?number|(?<![A-Za-z])iccid(?![A-Za-z])|claim[_-]?number|(?:patient|medical)[_-]?id|(?:face|touch|biometric)[_-]?id|screen[_-]?lock|"
    # FIX44-B: fingerprint/medical_record/face_template/
    # vehicle_number/credit_card/door codes/magic_link/
    # tax_id/vat_number/security_question/deploy/anon/
    # payment keys/bare pat/signing_certificate parity.
    r"fingerprint|medical[_-]?record|pem[_-]?file|"
    r"iccid[_-]?number|face[_-]?template|vehicle[_-]?number|"
    r"(?:credit|debit)[_-]?card|"
    r"(?:gate|safe|vault|alarm|garage|access|security|"
    r"confirmation|invite|coupon|voucher|one[_-]?time|"
    r"backup)[_-]?code|magic[_-]?link|tax[_-]?id|"
    r"vat[_-]?number|security[_-]?question|"
    r"gcp[_-]?service[_-]?account|amqp[_-]?url|"
    r"(?:deploy|anon|payment)[_-]?key|"
    r"(?<![A-Za-z])pat(?![A-Za-z])|signing[_-]?certificate|"
    r"saml[_-]?assertion|bluetooth[_-]?key|"
    r"driver[_-]?licen[cs]e|ration[_-]?card|cin[_-]?number|"
    r"bitcoin[_-]?address|presigned[_-]?url|signed[_-]?url|"
    r"login[_-]?code|2fa[_-]?code|two[_-]?factor[_-]?code|"
    # FIX46-B: bare aadhar/biometric/voiceprint/
    # social_security parity with text/replay.
    r"aadhar|biometric|voice[_-]?print|social[_-]?security|"
    r"(?<![a-z])pan(?![a-z])|licen[cs]e|upi(?:[_-]?id)?|retina|"
    # FIX48-B: iris/tan/uan/esic/pf/blood-group parity.
    r"iris|(?<![a-z])(?:tan|uan|esic)(?![a-z])|"
    r"pf[_-]?number|blood[_-]?group|"
    # FIX49-B: bare epf/pf/gst/din/voter and
    # registration_number/chassis/device_id/ip_address parity.
    r"(?<![a-z])(?:epf|pf|gst|din|voter)(?![a-z])|"
    r"registration[_-]?number|chassis|device[_-]?id|"
    r"ip[_-]?address|"
    # FIX50-B: vin/mac/pran/abha/tin/voice_id parity.
    r"(?<![a-z])(?:vin|mac|pran|abha|tin)(?![a-z])|"
    r"pran[_-]?number|abha[_-]?number|tin[_-]?number|"
    r"voice[_-]?id|"
    r"sessionid|idempotency[_-]?key|"
    r"(?<![a-z])(?:cin|dna)(?![a-z])|health[_-]?record|"
    r"diagnosis|prescription|"
    r"(?<![a-z])(?:passport|psk)(?![a-z]))", re.IGNORECASE)
# FIX3-CHAT: a bare "key"/"auth" field is secret only when its value
# is credential-shaped — setting_restore payloads legitimately carry
# {"key": "theme"} and must survive journaling.
_BARE_SECRET_KEY_RE = re.compile(r"^(key|auth)$", re.IGNORECASE)
_CREDENTIAL_SHAPE_RE = re.compile(
    r"^(sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+|gh[pousr]_[A-Za-z0-9]{16,}|"
    r"AKIA[0-9A-Z]{12,}|[A-Za-z0-9+/=_-]{32,})$")
# Content fields are the user's own words; key-based scrubbing still
# applies inside structured content (a workflow definition's http
# headers), but a note body that merely mentions a password is the
# user's text and is kept whole.
_CONTENT_KEYS = frozenset({"body", "content", "previous_content",
                           "title", "name", "label"})


def _known_setting_keys() -> frozenset:
    try:
        from .capability_manifest import READABLE_SETTINGS

        return READABLE_SETTINGS | {"defaultModel"}
    except Exception:  # noqa: BLE001 — scrub must never crash
        return frozenset({"defaultModel"})


_KNOWN_SETTING_KEYS = _known_setting_keys()


class UndoError(Exception):
    """Plain-words undo refusal (the API/tool shows it as-is)."""


def scrub_payload(value: Any, _key: str = "", _depth: int = 0,
                  _memo: dict | None = None) -> Any:
    """Drop secret values from an inverse payload, recursively.

    Any mapping key naming a secret loses its value entirely (the
    key stays, marked redacted, so a restore can see something was
    withheld rather than silently inventing a value). Strings that
    are themselves credential-shaped (``sk-...``, ``Bearer ...``)
    are redacted wherever they sit outside user-content fields.
    """
    # FIX35-BACKEND: a cyclic or very deep payload crashed the
    # journal with RecursionError (the approval preview already
    # depth-caps). Past the cap the value is withheld whole,
    # like a secret — a restore sees the marker, never a crash.
    if _depth > 64:
        return "[redacted — never journaled]"
    # FIX37-BACKEND: a shared sub-structure referenced 20x per
    # level was re-scrubbed exponentially (the approval
    # preview budget twin; journaling hung for a minute+ on a
    # small in-memory DAG). Memoise completed containers by
    # identity+key+depth — a cyclic container only completes
    # past the depth cap, at a depth no shallower visit reuses.
    if _memo is None:
        _memo = {}
    _memo_key = None
    if isinstance(value, (dict, list, tuple, set, frozenset)):
        _memo_key = (id(value), _key, _depth)
        if _memo_key in _memo:
            return _memo[_memo_key]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            # Segment check (approval-preview precedent) catches
            # pinCode/myPin without touching pinned/shipping.
            from .agent_runtime.approval import (
                _is_secret_key,
                _scrub_preview_text,
            )

            # FIX33-BACKEND: a secret used as a dict KEY was
            # journaled verbatim (the approval tray and workflow
            # history learned this in P23/P24; the journal had
            # not). Scrub the key text like any other string.
            clean_name = _scrub_preview_text(name)
            if clean_name != name:
                name = clean_name
            # FIX33-BACKEND: a numeric count that merely mentions
            # tokens (token_count, max_tokens) is bookkeeping,
            # not a credential (workflows precedent) — redacting
            # it made undo restore a marker over a plain number.
            # P51-C: after_fingerprint is Sangam's own undo state
            # hash (64 hex), not a biometric fingerprint. The bare
            # "fingerprint" secret rule redacted it at journal time,
            # so every fingerprint-guarded undo refused with
            # "changed since" even when nothing had changed.
            if name == "after_fingerprint" and isinstance(item, str) \
                    and re.fullmatch(r"[0-9a-f]{64}", item):
                out[name] = item
            elif isinstance(item, (int, float)) \
                    and not isinstance(item, bool) \
                    and re.search(
                        r"(?i)(?:^|[_-])(?:count|counts|limit|limits|"
                        r"usage|max|min|length|size|ttl|tokens|budget|"
                        r"total)$", name):
                out[name] = item
            elif ((_SECRET_KEY_RE.search(name) or _is_secret_key(name))
                    and name not in _CONTENT_KEYS):
                out[name] = "[redacted — never journaled]"
            elif _BARE_SECRET_KEY_RE.match(name) and (
                    name.lower() == "auth"
                    or (isinstance(item, str) and item.strip()
                        and item.strip() not in _KNOWN_SETTING_KEYS
                        and _CREDENTIAL_SHAPE_RE.match(item.strip()))):
                # FIX6-JARVIS: a short auth value ("auth":
                # "hunter2") is still a credential. A bare "key"
                # keeps only a known setting name (the
                # setting_restore payload shape) or a plainly
                # non-credential word.
                out[name] = "[redacted — never journaled]"
            else:
                out[name] = scrub_payload(item, name, _depth + 1, _memo)
        if _memo_key is not None:
            _memo[_memo_key] = out
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        # FIX9-JARVIS: a set fell through to json default=str at
        # journal time, repr and all secrets included.
        out_list = [scrub_payload(item, _key, _depth + 1, _memo)
                    for item in value]
        if _memo_key is not None:
            _memo[_memo_key] = out_list
        return out_list
    if isinstance(value, (bytes, bytearray)):
        return f"[{len(value)} bytes]"  # FIX9-JARVIS: repr leaked
    if isinstance(value, str) and _key not in _CONTENT_KEYS:
        if re.match(r"^(sk-[A-Za-z0-9_-]{16,}|Bearer\s+\S{16,}|"
                    r"gh[pousr]_[A-Za-z0-9]{20,})$", value.strip()):
            return "[redacted — never journaled]"
        # FIX3-REL: embedded labelled/quoted credentials inside a
        # longer string (a header blob, a JSON config) were journaled
        # verbatim; the canonical scrub knows those shapes now.
        # FIX9-JARVIS: journal strings used only the canonical
        # set, so password1=/password-is/Digest/card forms the
        # approval preview knew were journaled (and handed to the
        # model by get_workflow) verbatim. One scrubber.
        from .agent_runtime.approval import _scrub_preview_text

        scrubbed = _scrub_preview_text(value)
        # FIX6-JARVIS: JSON-quoted "Authorization": "Token …" —
        # the canonical header pattern needs the bare colon form,
        # so a workflow definition_json journaled it verbatim.
        scrubbed = re.sub(
            r'(?i)("authorization"\s*:\s*")'
            r'(?:token|apikey|api-key)\s+[^"]+(")',
            r"\1[redacted]\2", scrubbed)
        scrubbed = re.sub(
            r"(?i)('authorization'\s*:\s*')"
            r"(?:token|apikey|api-key)\s+[^']+(')",
            r"\1[redacted]\2", scrubbed)
        # FIX7-JARVIS: signed-URL query secrets (?key=/?sig=) —
        # the approval preview scrubbed them, the journal did not.
        scrubbed = re.sub(
            r"(?i)([?&](?:key|sig|signature))=[^&\s\"',}\]]+",
            r"\1=[redacted]", scrubbed)
        if scrubbed != value:
            return scrubbed
    return value


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def state_fingerprint(fields: dict[str, Any]) -> str:
    """Stable hash of a row's user-visible state (P49-UNDO).

    Journaled with create/update inverses so undo can tell "still
    exactly what that action left" from "changed since" and refuse
    plainly instead of deleting or overwriting newer work — the
    file conflict guard, for database rows.
    """
    encoded = json.dumps(fields, ensure_ascii=False, sort_keys=True,
                         default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    # FIX10-CHAT: an offset-aware stamp must convert to naive
    # UTC, not just drop its offset (a 5:30 shift on restore).
    return (parsed.astimezone(UTC).replace(tzinfo=None)
            if parsed.tzinfo else parsed)


# Snapshot builders (P49-UNDO). One place decides what is kept, so
# tool and route wiring cannot drift: secrets and runtime state
# (leases, check state, subscription links, external ids) are
# excluded by construction, and automation config is scrubbed as
# structured data, not as an opaque string.

def note_snapshot(note: Any) -> dict[str, Any]:
    return {"id": note.id, "title": note.title or "",
            "body": note.body or "", "pinned": bool(note.pinned)}


def artifact_snapshot(artifact: Any, content: str = "") -> dict[str, Any]:
    return {"id": artifact.id, "title": artifact.title or "",
            "type": artifact.type or "", "content": content}


def workflow_snapshot(wf: Any) -> dict[str, Any]:
    return {"id": wf.id, "name": wf.name or "",
            "definition_json": wf.definition_json or "{}",
            "trigger": wf.trigger or "", "enabled": bool(wf.enabled)}


def calendar_snapshot(ev: Any) -> dict[str, Any]:
    return {
        "id": ev.id, "title": ev.title,
        "description": ev.description or "",
        "location": ev.location or "",
        "starts_at": _iso(ev.starts_at), "ends_at": _iso(ev.ends_at),
        "timezone": ev.timezone or "UTC",
        "all_day": bool(ev.all_day), "color": ev.color or "",
        "recurrence_json": ev.recurrence_json,
        "reminder_minutes_json": ev.reminder_minutes_json or "[]",
        "source": ev.source or "manual",
    }


def automation_snapshot(auto: Any) -> dict[str, Any]:
    try:
        config = json.loads(auto.config_json or "{}")
    except (ValueError, RecursionError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    return {
        "id": auto.id, "name": auto.name, "trigger": auto.trigger,
        "action": auto.action,
        "config": scrub_payload(config),
        "enabled": bool(auto.enabled),
        "expires_at": _iso(auto.expires_at),
    }


def life_snapshot(entry: Any) -> dict[str, Any]:
    return {
        "id": entry.id, "kind": entry.kind, "title": entry.title,
        "note": entry.note or "", "category": entry.category or "",
        "amount": entry.amount, "currency": entry.currency or "",
        "due_at": _iso(entry.due_at), "done": bool(entry.done),
    }


def habit_snapshot(habit: Any, checkins: Any) -> dict[str, Any]:
    """RJ-F: the habit plus its tick history, compactly.

    Checkins ride as [id, day, created_at] triples — even a decade
    of daily ticks is ~150 KB of journal payload, far under the cap,
    so a habit delete is practically always undoable; the cap branch
    stays honest for the theoretical rest.
    """
    return {
        "id": habit.id, "title": habit.title,
        "created_at": _iso(habit.created_at),
        "checkins": [[c.id, c.day.isoformat() if c.day else None,
                      _iso(c.created_at)] for c in checkins],
    }


def email_draft_snapshot(draft: Any) -> dict[str, Any]:
    """Round P-D: the whole draft, attachments included, so a
    delete can be undone exactly. Attachment bytes ride under
    the content key (the user's own file, like a note body) —
    under their stored name the scrubber would redact the
    base64 as credential-shaped and undo would restore a
    marker instead of the file. Oversize drafts exceed the
    journal cap and are honestly not journaled."""
    try:
        attachments = json.loads(draft.attachments_json or "[]")
    except (ValueError, TypeError, RecursionError):
        attachments = []
    kept = []
    for att in attachments if isinstance(attachments, list) else []:
        if not isinstance(att, dict):
            continue
        kept.append({
            "filename": str(att.get("filename") or "attachment"),
            "content_type": str(att.get("content_type")
                                or "application/octet-stream"),
            "size": att.get("size"),
            "content": str(att.get("content_b64") or ""),
        })
    return {
        "id": draft.id, "account_id": draft.account_id,
        "reply_to_message_id": draft.reply_to_message_id,
        "to_json": draft.to_json or "[]",
        "cc_json": draft.cc_json or "[]",
        "subject": draft.subject or "", "body": draft.body or "",
        "attachments": kept,
        "in_reply_to": draft.in_reply_to or "",
        "references": draft.references or "",
        "source": draft.source or "manual",
        "status": draft.status or "draft",
        "sent_at": _iso(draft.sent_at),
        "send_error": draft.send_error,
        "created_at": _iso(draft.created_at),
    }


def task_snapshot(task: Any) -> dict[str, Any]:
    return {
        "id": task.id, "goal_id": task.goal_id,
        "project_id": task.project_id, "parent_id": task.parent_id,
        "title": task.title, "description": task.description or "",
        "status": task.status,
        "status_version": int(task.status_version or 0),
        "priority": task.priority,
        "assignee_team": task.assignee_team,
        "work_ref_type": task.work_ref_type,
        "work_ref_id": task.work_ref_id,
    }


def goal_snapshot(goal: Any) -> dict[str, Any]:
    return {
        "id": goal.id, "title": goal.title,
        "description": goal.description or "",
        "parent_id": goal.parent_id, "status": goal.status,
    }


def agent_snapshot(agent: Any) -> dict[str, Any]:
    """FIX23-E2E: config only. The share token is never journaled
    (restore comes back private, old link dead) and MCP exposure
    is not restored either — undo must not silently re-expose an
    agent, same rule as automation restore forcing OFF."""
    return {
        "id": agent.id, "name": agent.name or "",
        "description": agent.description,
        "system_prompt": agent.system_prompt,
        "model_id": agent.model_id,
        "tool_names": agent.tool_names,
        "max_steps": int(agent.max_steps or 8),
        "approval_policy": agent.approval_policy or "default",
        "cost_budget": float(agent.cost_budget or 0.0),
        "skill_names": agent.skill_names, "tags": agent.tags,
        "suggested_prompts": agent.suggested_prompts,
        "config_version": int(agent.config_version or 1),
        "avatar_initials": agent.avatar_initials,
        "avatar_color": agent.avatar_color,
        "background": agent.background,
        "voice_id": agent.voice_id,
    }


def chat_snapshot(chat: Any) -> dict[str, Any]:
    """FIX23-E2E: chat + messages, same ids on restore. Share
    rows/tokens are not journaled (old share links stay dead);
    generated-media blobs pruned at delete are not recreated —
    the words come back, a pruned picture may not."""
    fields = ("title", "model", "instructions", "use_saved_memory",
              "archive_retention_days", "locked", "group_name",
              "project_id", "owner_id", "import_source",
              "import_fingerprint", "summary", "key_topics",
              "parent_chat_id", "forked_from_message_id",
              "compacted_through_message_id")
    snap = {"id": chat.id,
            "archived_at": _iso(chat.archived_at),
            "summarized_at": _iso(chat.summarized_at),
            "created_at": _iso(chat.created_at)}
    for field in fields:
        snap[field] = getattr(chat, field, None)
    msg_fields = ("id", "role", "content", "model", "file_ids",
                  "response_time", "feedback", "feedback_note",
                  "media_json", "tool_calls_json", "citations_json",
                  "artifacts_json", "generation_json", "labels_json")
    snap["messages"] = [
        {**{f: getattr(m, f, None) for f in msg_fields},
         "created_at": _iso(m.created_at)}
        for m in (chat.messages or [])]
    return snap


def project_fields(project: Any) -> dict[str, Any]:
    return {"id": project.id, "name": project.name,
            "instructions": project.instructions or "",
            "archived": project.archived_at is not None}


def _row_snapshot(row: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    snap: dict[str, Any] = {}
    for field in fields:
        value = getattr(row, field, None)
        snap[field] = _iso(value) if isinstance(value, datetime) else value
    return snap


_NOTEBOOK_CHILD_FIELDS = {
    "notes": ("id", "title", "content", "source_chat_id",
              "source_message_id", "created_at"),
    "sources": ("id", "kind", "ref", "context_mode", "summary_text",
                "file_id", "ingest_status", "ingest_error", "created_at"),
    "transforms": ("id", "name", "prompt", "output", "source_ids",
                   "created_at"),
    "saved_transforms": ("id", "name", "prompt", "apply_default",
                         "created_at"),
    "insights": ("id", "source_id", "transform_name", "content",
                 "created_at"),
}


def notebook_snapshot(notebook: Any,
                      children: dict[str, Any] | None = None,
                      ) -> dict[str, Any]:
    """H3: the notebook AND everything cascade-deleted with it.

    FIX24-E2E journaled the shell only, so Undo brought back an
    empty notebook while its notes/sources/transforms stayed
    deleted — an Undo that did not undo. Callers that delete the
    children pass them (plus the project links that cascade with
    notes/webpages); a shell-only snapshot stays readable for
    older journal entries. Over the payload cap nothing is
    journaled and no Undo is offered (journal_add decides)."""
    snap: dict[str, Any] = {
        "id": notebook.id, "name": notebook.name or "",
        "description": notebook.description or "",
        "created_at": _iso(getattr(notebook, "created_at", None)),
        "updated_at": _iso(getattr(notebook, "updated_at", None))}
    if children is not None:
        for kind, fields in _NOTEBOOK_CHILD_FIELDS.items():
            snap[kind] = [_row_snapshot(row, fields)
                          for row in children.get(kind, [])]
        snap["project_note_links"] = list(
            children.get("project_note_links", []))
        snap["project_webpage_links"] = list(
            children.get("project_webpage_links", []))
    return snap


def notebook_note_snapshot(note: Any,
                           project_links: list[dict] | None = None,
                           ) -> dict[str, Any]:
    """H3: one note + the project links that cascade with it."""
    snap = _row_snapshot(note, _NOTEBOOK_CHILD_FIELDS["notes"])
    snap["notebook_id"] = note.notebook_id
    snap["project_links"] = list(project_links or [])
    return snap


def notebook_source_snapshot(source: Any,
                             project_links: list[dict] | None = None,
                             ) -> dict[str, Any]:
    """H3: one source + the project links that cascade with it.
    The ingested file itself is not deleted with a source, so
    only the row (and its file_id pointer) needs keeping."""
    snap = _row_snapshot(source, _NOTEBOOK_CHILD_FIELDS["sources"])
    snap["notebook_id"] = source.notebook_id
    snap["project_links"] = list(project_links or [])
    return snap


def prompt_snapshot(prompt: Any) -> dict[str, Any]:
    return {"id": prompt.id, "title": prompt.title or "",
            "body": prompt.body or "",
            "category": prompt.category or "general",
            "tags": prompt.tags,
            "use_count": int(prompt.use_count or 0)}


def project_snapshot(project: Any,
                     links: dict[str, Any] | None = None,
                     ) -> dict[str, Any]:
    """H3: the project row plus what delete removes or detaches.

    FIX24-E2E journaled the row only: Undo returned an empty
    project — chats/tasks stayed unscoped, source links and plan
    items stayed deleted, and untrusted instructions came back
    trusted (the field was never journaled). Callers that delete
    pass the link/plan snapshot; sharing members and published
    links are deliberately NOT journaled (Undo must not silently
    re-grant access or revive a revoked link)."""
    snap: dict[str, Any] = {
        "id": project.id, "name": project.name or "",
        "instructions": project.instructions,
        "instructions_trusted":
            bool(getattr(project, "instructions_trusted", True)),
        "archive_retention_days": project.archive_retention_days,
        "default_model": project.default_model,
        "allow_model_tools": bool(project.allow_model_tools),
        "memory": project.memory,
        "use_conversation_memory":
            bool(project.use_conversation_memory),
        "archived_at": _iso(project.archived_at)}
    if links is not None:
        snap["links"] = links
    return snap


def memory_snapshot(record: Any) -> dict[str, Any]:
    """SAFE-0 Batch 2: full memory record for delete/edit undo,
    including status, origin and provenance."""
    return {
        "id": record.id, "content": record.content,
        "kind": str(getattr(record.kind, "value", record.kind)),
        "chat_id": record.chat_id, "user_id": record.user_id,
        "importance": record.importance,
        "created_at": _iso(record.created_at),
        "last_accessed": _iso(record.last_accessed),
        "access_count": record.access_count,
        "room": record.room, "drawer": record.drawer,
        "linked_memory_ids": list(record.linked_memory_ids or []),
        "scope": record.scope, "project_id": record.project_id,
        "status": record.status,
        "source_quote": record.source_quote,
        "source_message_id": record.source_message_id,
        "origin": record.origin, "confidence": record.confidence,
        "valid_from": record.valid_from,
        "valid_until": record.valid_until,
    }


def uploaded_file_snapshot(record: Any,
                           original: bytes | None) -> dict[str, Any]:
    """G2: uploaded-file delete snapshot. Original bytes ride along
    base64 (the journal payload cap decides honestly — over-cap
    files are not journaled and stay permanent, and the caller must
    not offer Undo then). Project/notebook/chat links removed at
    delete are not journaled; restore says so plainly."""
    import base64

    return {
        "id": record.id, "filename": record.filename or "",
        "extension": record.extension or "",
        "size_bytes": int(record.size_bytes or 0),
        "extracted_text": record.extracted_text,
        "created_at": _iso(record.created_at),
        "stored_name": Path(record.stored_path).name
        if record.stored_path else "",
        "original_b64": base64.b64encode(original).decode("ascii")
        if original is not None else None,
    }


def run_trigger_snapshot(row: Any) -> dict[str, Any]:
    """H4: trigger config only. The webhook secret hash is never
    journaled — a restored webhook trigger comes back switched
    off with no secret, so the old address stays dead."""
    try:
        config = json.loads(row.config_json or "{}")
    except (ValueError, RecursionError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    return {
        "id": row.id, "name": row.name or "", "kind": row.kind or "cron",
        "target_kind": row.target_kind or "automation",
        "target_id": row.target_id,
        "config": scrub_payload(config),
        "cron_expr": row.cron_expr,
        "concurrency_policy": row.concurrency_policy or "skip",
        "catchup_policy": row.catchup_policy or "skip",
        "was_protected": bool(row.webhook_token_hash),
    }


def automation_integration_snapshot(row: Any) -> dict[str, Any]:
    """H4: connection shape only. The encrypted secret is never
    journaled — restore comes back switched off, secret cleared,
    for the owner to paste again. Post attempts are not kept."""
    return {
        "id": row.id, "type": row.type or "", "name": row.name or "",
        "target": row.target or "", "trigger_id": row.trigger_id,
        "was_protected": bool(row.secret_encrypted),
    }


def media_job_snapshot(job: Any) -> dict[str, Any]:
    """H4: a finished media job's record. Input/result are
    scrubbed structured data (a per-job provider key is never
    stored on the row, and scrubbing is the second lock). The
    result file itself is not deleted with the job, so undo
    brings the gallery card back pointing at the same file."""
    def _loads(raw):
        try:
            value = json.loads(raw or "{}")
        except (ValueError, RecursionError):
            return {}
        return value if isinstance(value, dict) else {}
    return {
        "id": job.id, "kind": job.kind or "", "status": job.status or "",
        "input": scrub_payload(_loads(job.input_json)),
        "result": scrub_payload(_loads(job.result_json)),
        "error": job.error,
        "created_at": _iso(job.created_at),
        "updated_at": _iso(job.updated_at),
    }


def research_job_snapshot(job: Any, ledger: Any = None) -> dict[str, Any]:
    """Round T-B: the whole research job plus its run ledger, so
    a delete can be undone exactly — question, reviewed plan,
    queries, sources, learnings, report, citations, evidence and
    the cost/sections ledger. No secret lives on either row (the
    search/provider keys are settings, never job fields); the
    journal scrubber still runs over the payload as the second
    lock. Over the payload cap nothing is journaled and no Undo
    is offered (journal_add decides)."""
    snap: dict[str, Any] = {
        "id": job.id, "notebook_id": job.notebook_id,
        "question": job.question or "",
        "breadth": int(job.breadth or 4), "depth": int(job.depth or 2),
        "word_budget": int(job.word_budget or 2000),
        "depth_mode": getattr(job, "depth_mode", None) or "balanced",
        "domains_json": getattr(job, "domains_json", None) or "[]",
        "status": job.status or "planned",
        "plan_json": job.plan_json or "[]",
        "queries_json": job.queries_json or "[]",
        "sources_json": job.sources_json or "[]",
        "learnings_json": job.learnings_json or "[]",
        "report_md": job.report_md,
        "citations_json": job.citations_json or "[]",
        "evidence_json": job.evidence_json or "[]",
        "error": job.error,
        "created_at": _iso(job.created_at),
        "updated_at": _iso(job.updated_at),
        "ledger": None,
    }
    if ledger is not None:
        snap["ledger"] = {
            "mode": ledger.mode or "standard",
            "planner": ledger.planner or "template",
            "sub_questions_json": ledger.sub_questions_json or "[]",
            "sections_json": ledger.sections_json or "[]",
            "cost_json": ledger.cost_json or "{}",
            "filter_json": ledger.filter_json or "{}",
            "claims_json": ledger.claims_json or "[]",
            "deep_tree_json": ledger.deep_tree_json or "[]",
            "resume_json": ledger.resume_json or "{}",
            "updated_at": _iso(ledger.updated_at),
        }
    return snap


async def journal_add(db: AsyncSession, user_id: str, *, action: str,
                      surface: str, label: str, inverse_kind: str,
                      payload: dict[str, Any],
                      actor: str = "agent") -> UndoJournalEntry | None:
    """Add one entry to ``db``'s transaction (caller commits).

    Returns None — journaling honestly skipped — when the kind is
    unknown or the scrubbed payload is over the cap. Never raises
    for those; a database failure still raises so a same-transaction
    caller fails closed rather than acting without its undo.
    """
    if not user_id or inverse_kind not in INVERSE_KINDS:
        return None
    try:
        clean = scrub_payload(payload)
        encoded = json.dumps(clean, ensure_ascii=False, default=str)
    except (RecursionError, TypeError, ValueError):
        # FIX4-JARVIS: a circular/deeply-nested payload raised out of
        # journal_add and broke the same-transaction action it was
        # meant to make undoable. Honestly not journaled instead.
        return None
    if len(encoded) > MAX_PAYLOAD_CHARS:
        return None
    # FIX6-JARVIS: the label is list output (bell panel / tool) —
    # a title carrying api_key=… rode there unscrubbed.
    from .agent_runtime.approval import _scrub_preview_text

    entry = UndoJournalEntry(
        user_id=user_id, action=action[:64], surface=surface[:32],
        # FIX7-JARVIS: label scrub parity with the preview
        # (signed-url/code labels, not only labelled secrets).
        label=_scrub_preview_text(label or action)[:200],
        inverse_kind=inverse_kind,
        payload_json=encoded, status="pending", actor=actor[:16],
        updated_at=_now())
    db.add(entry)
    await db.flush()
    # Retention, in the same transaction: keep the newest entries.
    # FIX9-SPEED: one bulk DELETE over a subquery (was a db.get —
    # full payload_json — plus a delete per stale row, so a journal
    # far past the cap cost hundreds of queries on every add).
    # FIX4-JARVIS: the entry just added is excluded (same-timestamp
    # ties order by random id, so it could otherwise prune itself
    # and the caller would offer an Undo id that no longer exists).
    # P49-UNDO: never prune an entry whose undo is in flight —
    # deleting it mid-restore would orphan the exactly-once claim.
    # The cap may be exceeded by in-flight entries only.
    stale = (select(UndoJournalEntry.id)
             .where(UndoJournalEntry.user_id == user_id)
             .order_by(desc(UndoJournalEntry.created_at),
                       desc(UndoJournalEntry.id))
             .offset(MAX_ENTRIES_PER_USER))
    await db.execute(
        delete(UndoJournalEntry).where(
            UndoJournalEntry.id.in_(stale),
            UndoJournalEntry.id != entry.id,
            UndoJournalEntry.status != "undoing"))
    return entry


async def journal_record(user_id: str, **kwargs: Any) -> str | None:
    """Record in its own transaction; best-effort for post-commit
    callers (settings/model/file paths). Returns the entry id or
    None — the caller must not offer Undo without an id."""
    from .database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as db:
            entry = await journal_add(db, user_id, **kwargs)
            if entry is None:
                await db.rollback()
                return None
            entry_id = entry.id
            await db.commit()
            return entry_id
    except Exception:  # noqa: BLE001 — action stands; undo not offered
        return None


def entry_out(entry: UndoJournalEntry) -> dict[str, Any]:
    """Public shape: no payload (snapshots are not list output)."""
    # FIX9-JARVIS: legacy label/error rows predate scrubbing; an
    # undo failure reason can carry the provider error verbatim.
    from .agent_runtime.approval import _scrub_preview_text

    return {
        "id": entry.id,
        "action": entry.action,
        "surface": entry.surface,
        "label": _scrub_preview_text(entry.label or ""),
        "inverse_kind": entry.inverse_kind,
        "status": entry.status,
        "actor": entry.actor,
        "error": _scrub_preview_text(entry.error or ""),
        "created_at": entry.created_at.isoformat()
        if entry.created_at else None,
        "undone_at": entry.undone_at.isoformat()
        if entry.undone_at else None,
    }


#: An "undoing" claim older than this with no completion belongs to
#: a dead process; the entry returns to pending (FIX3-CHAT).
STALE_UNDOING = timedelta(minutes=10)


async def _recover_stuck_undoing(db: AsyncSession, user_id: str) -> int:
    cutoff = _now() - STALE_UNDOING
    from sqlalchemy import or_

    result = await db.execute(
        update(UndoJournalEntry)
        .where(UndoJournalEntry.user_id == user_id,
               UndoJournalEntry.status == "undoing",
               # FIX4-JARVIS: legacy rows have NULL updated_at and
               # were stuck "undoing" forever.
               or_(UndoJournalEntry.updated_at.is_(None),
                   UndoJournalEntry.updated_at < cutoff))
        .values(status="pending", updated_at=_now(),
                error="The last undo attempt was interrupted; "
                      "you can try again."))
    if result.rowcount:
        await db.commit()
    return int(result.rowcount or 0)


async def list_entries(db: AsyncSession, user_id: str, *,
                       limit: int = 50, offset: int = 0,
                       pending_only: bool = True) -> list[dict[str, Any]]:
    await _recover_stuck_undoing(db, user_id)
    try:  # FIX6-JARVIS: int(inf)/int("x") crashed the undo list
        limit = max(1, min(int(limit or 50), 200))
    except (TypeError, ValueError, OverflowError):
        limit = 50
    # FIX29-B: entry_out shows no payload, but full entities hauled
    # every payload_json snapshot (a deleted chat's messages ride
    # there) for a 50-row list. Light columns only; output identical.
    entry = UndoJournalEntry
    stmt = select(entry.id, entry.action, entry.surface, entry.label,
                  entry.inverse_kind, entry.status, entry.actor,
                  entry.error, entry.created_at, entry.undone_at).where(
        entry.user_id == user_id)
    if pending_only:
        stmt = stmt.where(entry.status == "pending")
    # RAL-E: offset pages past the first page has_more promised.
    try:
        offset = max(0, min(int(offset or 0), 100_000_000))
    except (TypeError, ValueError, OverflowError):
        offset = 0
    rows = (await db.execute(stmt.order_by(
        desc(entry.created_at), desc(entry.id))
        .limit(limit).offset(offset))).all()
    return [entry_out(row) for row in rows]


# ---------------------------------------------------------------------------
# Restore implementations. Each runs inside the undo transaction and
# raises UndoError with plain words when it cannot restore; the
# caller then returns the entry to pending.
# ---------------------------------------------------------------------------

async def _restore_setting(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    key = str(payload.get("key") or "")
    from .capability_manifest import READABLE_SETTINGS

    # defaultModel is the model switch's setting; everything else
    # must be on the assistant-operable allowlist. A journal row can
    # never become a back door into prompts, engine URLs or secrets.
    if key != "defaultModel" and key not in READABLE_SETTINGS:
        raise UndoError(
            f"I cannot restore a setting called {key!r} from the "
            "undo journal. Nothing was changed.")
    from .models import UserPreference
    from .schema_migration import INTERNAL_SETTINGS_KEYS, migrate_settings
    from .settings_blob import SettingsBlobCorrupt, parse_settings_blob

    pref = await db.get(UserPreference, user_id)
    try:
        stored = parse_settings_blob(
            pref.settings_json if pref else None, for_write=True)
        blob, _report = migrate_settings(stored)
    except (SettingsBlobCorrupt, ValueError) as exc:
        raise UndoError(str(exc)) from exc
    if "after" in payload and blob.get(key) != payload.get("after"):
        raise UndoError(
            f"{key} was changed again since that action, so undo "
            "would fight the newer change. Nothing was changed.")
    blob[key] = payload.get("previous")
    for internal in INTERNAL_SETTINGS_KEYS:
        if internal in stored and internal not in blob:
            blob[internal] = stored[internal]
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.add(pref)
    pref.settings_json = json.dumps(blob)
    await db.flush()
    return f"{key} is back to its previous value."


async def _restore_note(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    from .quick_note_models import QuickNote

    snap = payload.get("note") or {}
    note_id = str(snap.get("id") or "")
    if not note_id:
        raise UndoError("That journal entry has no note to restore.")
    note = await db.get(QuickNote, note_id)
    if note is not None and note.user_id != user_id:
        raise UndoError("That note is not yours, so nothing changed.")
    if note is not None and payload.get("mode") == "recreate":
        raise UndoError(
            "A note with that identity exists again, so undo will "
            "not overwrite it. Nothing was changed.")
    if note is not None:
        # FIX4-JARVIS: undoing an edit applies only to the state the
        # edit left; a newer edit is never silently overwritten.
        expected = str(payload.get("after_fingerprint") or "")
        if expected and state_fingerprint(note_snapshot(note)) != expected:
            raise _changed_since("Note", note.title or "Untitled")
    if note is None:
        # Soft-delete restore: same id, unshared (the share secret
        # was never journaled, so the old link stays dead).
        note = QuickNote(id=note_id, user_id=user_id)
        db.add(note)
    note.title = str(snap.get("title") or "")[:200]
    note.body = str(snap.get("body") or "")
    note.pinned = bool(snap.get("pinned"))
    note.updated_at = _now()
    await db.flush()
    return f"Note '{note.title or 'Untitled'}' is back as it was."


async def _delete_note(db: AsyncSession, user_id: str,
                       payload: dict[str, Any]) -> str:
    from .quick_note_models import QuickNote

    note = await db.get(QuickNote, str(payload.get("note_id") or ""))
    if note is None or note.user_id != user_id:
        raise UndoError("That note is already gone, so there is "
                        "nothing to undo.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(note_snapshot(note)) != expected:
        raise _changed_since("Note", note.title or "Untitled")
    title = note.title
    await db.delete(note)
    await db.flush()
    return f"Removed the note '{title or 'Untitled'}' that was created."


async def _restore_artifact(db: AsyncSession, user_id: str,
                            payload: dict[str, Any]) -> str:
    from .models import Artifact, ArtifactKVEntry, ArtifactVersion

    snap = payload.get("artifact") or {}
    artifact_id = str(snap.get("id") or "")
    if not artifact_id:
        raise UndoError("That journal entry has no document to restore.")
    artifact = await db.get(Artifact, artifact_id)
    if artifact is not None and artifact.user_id != user_id:
        raise UndoError("That document is not yours, so nothing changed.")
    mode = payload.get("mode")
    if artifact is not None and mode == "recreate":
        raise UndoError(
            "A document with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    if artifact is None:
        if mode != "recreate":
            raise UndoError("That document is gone, so its previous "
                            "version cannot be put back.")
        artifact = Artifact(
            id=artifact_id, user_id=user_id,
            title=str(snap.get("title") or "Untitled")[:200],
            type=str(snap.get("type") or "doc")[:16],
            language=snap.get("language"),
            created_at=_now(), updated_at=_now())
        db.add(artifact)
        await db.flush()
        for version in payload.get("versions") or []:
            db.add(ArtifactVersion(
                id=str(version.get("id") or
                       f"ver-{uuid.uuid4().hex[:12]}"),
                artifact_id=artifact_id,
                version=int(version.get("version") or 1),
                content=str(version.get("content") or ""),
                created_at=_now()))
        # Round Y-B: restore saved mini-app data snapshotted at
        # delete; older journal entries simply have no kv key.
        for row in payload.get("kv") or []:
            if not isinstance(row, dict) or not row.get("key"):
                continue
            db.add(ArtifactKVEntry(
                id=str(row.get("id") or uuid.uuid4().hex[:12])[:12],
                artifact_id=artifact_id, user_id=user_id,
                key=str(row["key"])[:128],
                value_json=str(row.get("value_json") or "null"),
                value_bytes=int(row.get("value_bytes") or 0),
                created_at=_now(), updated_at=_now()))
        await db.flush()
        return f"Document '{artifact.title}' is back, with its history."
    # Update undo: previous title + previous content as a NEW
    # version — history is never rewritten.
    latest = (await db.execute(
        select(ArtifactVersion)
        .where(ArtifactVersion.artifact_id == artifact_id)
        .order_by(desc(ArtifactVersion.version)).limit(1))
    ).scalar_one_or_none()
    expected = str(payload.get("after_fingerprint") or "")
    if expected:
        current = artifact_snapshot(
            artifact, latest.content if latest else "")
        if state_fingerprint(current) != expected:
            raise _changed_since("Document", artifact.title)
    artifact.title = str(snap.get("title") or artifact.title)[:200]
    artifact.updated_at = _now()
    db.add(ArtifactVersion(
        id=f"ver-{uuid.uuid4().hex[:12]}", artifact_id=artifact_id,
        version=(latest.version if latest else 0) + 1,
        content=str(payload.get("previous_content") or ""),
        created_at=_now()))
    await db.flush()
    return f"Document '{artifact.title}' is back to its previous text."


async def _delete_artifact(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    from .models import Artifact

    artifact = await db.get(Artifact,
                            str(payload.get("artifact_id") or ""))
    if artifact is None or artifact.user_id != user_id:
        raise UndoError("That document is already gone, so there is "
                        "nothing to undo.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected:
        from .models import ArtifactVersion

        latest = (await db.execute(
            select(ArtifactVersion)
            .where(ArtifactVersion.artifact_id == artifact.id)
            .order_by(desc(ArtifactVersion.version)).limit(1))
        ).scalar_one_or_none()
        current = artifact_snapshot(
            artifact, latest.content if latest else "")
        if state_fingerprint(current) != expected:
            raise _changed_since("Document", artifact.title)
    title = artifact.title
    await db.delete(artifact)
    await db.flush()
    return f"Removed the document '{title}' that was created."


_REDACTED_MARKERS = ("[redacted — never journaled]", "[redacted]",
                     "***REDACTED***")


def _contains_redacted(value: Any) -> bool:
    text = value if isinstance(value, str) else json.dumps(
        value, default=str, ensure_ascii=False)
    return any(marker in text for marker in _REDACTED_MARKERS)


def _merge_redacted(snapshot: Any, current: Any) -> Any:
    """Snapshot with redacted leaves refilled from current state.

    FIX7-JARVIS: a workflow definition_json is journaled as a
    string, so secret scrubbing mangles it (even breaking the
    JSON); restoring it verbatim destroyed the secret. Where the
    current definition still holds the same step/config leaf, the
    real value merges back; anything unmergeable stays marked so
    the caller can refuse plainly instead.
    """
    if isinstance(snapshot, str) and _contains_redacted(snapshot):
        return current if current is not None else snapshot
    if isinstance(snapshot, dict):
        current_dict = current if isinstance(current, dict) else {}
        return {key: _merge_redacted(item, current_dict.get(key))
                for key, item in snapshot.items()}
    if isinstance(snapshot, list):
        current_list = current if isinstance(current, list) else []
        # Match list entries by id when both sides carry one
        # (workflow nodes), else by position.
        by_id = {item.get("id"): item for item in current_list
                 if isinstance(item, dict) and item.get("id")}
        out = []
        for index, item in enumerate(snapshot):
            match = None
            if isinstance(item, dict) and item.get("id") in by_id:
                match = by_id[item.get("id")]
            elif index < len(current_list):
                match = current_list[index]
            out.append(_merge_redacted(item, match))
        return out
    return snapshot


def _definition_send_effects(definition: Any) -> list:
    """Send effects with subgraphs expanded (lane C): a send step
    nested in a subgraph must quarantine a restore exactly like a
    top-level one; an unexpandable definition fails closed."""
    from .effect_kernel import workflow_send_effects
    from .workflows import WorkflowError, _expanded

    if not isinstance(definition, dict):
        return workflow_send_effects(definition)
    try:
        return workflow_send_effects(_expanded(definition))
    except WorkflowError:
        return [{"node": "<unreadable>", "kind": "send",
                 "detail": "workflow definition could not be read"}]


async def _restore_workflow(db: AsyncSession, user_id: str,
                            payload: dict[str, Any]) -> str:
    from .models import Workflow
    from .workflows import WorkflowError, workflow_next_run

    def _next_run_or_off(definition):
        # RK-A: an unknown stored timezone never silently becomes
        # UTC on restore — the workflow comes back off instead.
        if not wf.enabled:
            return None, ""
        try:
            return workflow_next_run(wf.trigger, definition), ""
        except WorkflowError as exc:
            wf.enabled = False
            wf.effect_ack_hash = None
            return None, (f" It is turned off: {exc} Fix the "
                          "timezone, save, then switch it on.")

    snap = payload.get("workflow") or {}
    workflow_id = str(snap.get("id") or "")
    if not workflow_id:
        raise UndoError("That journal entry has no workflow to restore.")
    wf = await db.get(Workflow, workflow_id)
    if wf is not None and wf.user_id != user_id:
        raise UndoError("That workflow is not yours, so nothing changed.")
    mode = payload.get("mode")
    if wf is not None and mode == "recreate":
        raise UndoError(
            "A workflow with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    if wf is None:
        if mode != "recreate":
            raise UndoError("That workflow is gone, so its previous "
                            "state cannot be put back.")
        if _contains_redacted(snap.get("definition_json") or ""):
            # FIX7-JARVIS: the snapshot's secret was scrubbed at
            # journal time and the workflow is gone, so there is
            # nothing to merge it back from — restoring would
            # write a broken placeholder as the live secret.
            raise UndoError(
                "That workflow's steps held a secret, which is "
                "never kept in the undo journal, so undo cannot "
                "bring it back safely. Nothing was changed; "
                "recreate it in Work > Workflows and re-enter "
                "the secret there.")
        # Recreated OFF, always: undoing a delete must not silently
        # reactivate a schedule. Webhook secrets were never
        # journaled; fresh ones are minted on the next save/rotate.
        wf = Workflow(
            id=workflow_id, user_id=user_id,
            name=str(snap.get("name") or "Untitled workflow")[:200],
            definition_json=str(snap.get("definition_json") or "{}"),
            version=int(snap.get("version") or 1),
            trigger=str(snap.get("trigger") or "manual")[:64],
            enabled=False, next_run=None,
            created_at=_now(), updated_at=_now())
        db.add(wf)
        await db.flush()
        return (f"Workflow '{wf.name}' is back, turned off. "
                "Review it, then turn it on when ready.")
    if mode == "enabled":
        if "after_enabled" in payload and \
                bool(wf.enabled) != bool(payload.get("after_enabled")):
            raise UndoError(
                f"Workflow '{wf.name}' was turned "
                f"{'on' if wf.enabled else 'off'} again since, so "
                "undo would fight that newer change. Nothing was "
                "changed.")
        # SAFE-0 restore quarantine: undo must not re-arm send
        # steps without the effect acknowledgement the enable
        # toggle requires (the definition may have changed while
        # it was off). It comes back off, plainly.
        try:
            _definition = json.loads(wf.definition_json or "{}")
        except (ValueError, RecursionError):
            _definition = {}
        if bool(snap.get("enabled")) and \
                _definition_send_effects(_definition):
            wf.enabled = False
            wf.next_run = None
            wf.updated_at = _now()
            await db.flush()
            return (f"Workflow '{wf.name}' is back, turned off: it "
                    "has send steps, so review it and turn it on "
                    "in Work > Workflows to approve them again.")
        wf.enabled = bool(snap.get("enabled"))
        # SB-02: undo must not revive send authority. Restoring
        # "on" for a workflow whose send steps have no current
        # owner ack comes back off instead.
        if wf.enabled:
            from .effect_kernel import workflow_send_authorized
            from .jsonutil import loads_or
            from .workflows import _expanded, WorkflowError

            _def = loads_or(wf.definition_json, None)
            try:
                _expanded_def = _expanded(_def) \
                    if isinstance(_def, dict) else _def
            except WorkflowError:
                _expanded_def = None
            if not workflow_send_authorized(
                    _expanded_def,
                    getattr(wf, "effect_ack_hash", None)):
                wf.enabled = False
                wf.effect_ack_hash = None
                wf.next_run = None
                wf.updated_at = _now()
                await db.flush()
                return (f"Workflow '{wf.name}' is back, turned "
                        "off: it can send things by itself, so "
                        "switch it on in Work > Workflows and "
                        "confirm the exact send steps first.")
        try:
            _definition = json.loads(wf.definition_json or "{}")
        except (ValueError, RecursionError):
            _definition = {}
        wf.next_run, _tz_note = _next_run_or_off(_definition)
        wf.updated_at = _now()
        await db.flush()
        state = "on" if wf.enabled else "off"
        return f"Workflow '{wf.name}' is {state} again.{_tz_note}"
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(workflow_snapshot(wf)) != expected:
        raise _changed_since("Workflow", wf.name)
    previous_definition = str(snap.get("definition_json")
                              or wf.definition_json)
    if _contains_redacted(previous_definition):
        # FIX7-JARVIS: refill scrubbed secret leaves from the
        # current definition (same step id); refuse if any
        # placeholder cannot be refilled.
        try:
            snapshot_def = json.loads(previous_definition)
        except (ValueError, RecursionError):
            snapshot_def = None
        try:
            current_def = json.loads(wf.definition_json or "{}")
        except (ValueError, RecursionError):
            current_def = {}
        merged = (_merge_redacted(snapshot_def, current_def)
                  if isinstance(snapshot_def, dict) else None)
        if merged is None or _contains_redacted(merged):
            raise UndoError(
                "That workflow's previous steps held a secret, "
                "which is never kept in the undo journal, and it "
                "cannot be put back safely from the current "
                "steps. Nothing was changed; edit it in "
                "Work > Workflows instead.")
        previous_definition = json.dumps(merged)
    wf.name = str(snap.get("name") or wf.name)[:200]
    wf.definition_json = previous_definition
    wf.trigger = str(snap.get("trigger") or wf.trigger)[:64]
    wf.version = int(wf.version or 1) + 1
    # SAFE-0 restore quarantine: a restored definition with send
    # steps never stays armed on the old acknowledgement.
    try:
        _restored_def = json.loads(previous_definition or "{}")
    except (ValueError, RecursionError):
        _restored_def = {}
    _quarantined = bool(wf.enabled
                        and _definition_send_effects(_restored_def))
    if _quarantined:
        wf.enabled = False
        wf.effect_ack_hash = None
    # FIX4-JARVIS: a manual/event trigger has no next run — keeping
    # the stale scheduled instant could fire it on the old schedule.
    wf.next_run, _tz_note = _next_run_or_off(_restored_def)
    wf.updated_at = _now()
    await db.flush()
    if _tz_note:
        return (f"Workflow '{wf.name}' is back to its previous "
                f"steps.{_tz_note}")
    if _quarantined:
        return (f"Workflow '{wf.name}' is back to its previous "
                "steps, turned off: it has send steps, so review "
                "it and turn it on to approve them again.")
    return f"Workflow '{wf.name}' is back to its previous steps."


async def _delete_workflow(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    from .models import Workflow

    wf = await db.get(Workflow, str(payload.get("workflow_id") or ""))
    if wf is None or wf.user_id != user_id:
        raise UndoError("That workflow is already gone, so there is "
                        "nothing to undo.")
    if wf.enabled:
        raise UndoError(
            f"Workflow '{wf.name}' has been turned on since it was "
            "created, so undo will not delete a live workflow. "
            "Turn it off first, then undo.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(workflow_snapshot(wf)) != expected:
        raise _changed_since("Workflow", wf.name)
    name = wf.name
    await db.delete(wf)
    await db.flush()
    return f"Removed the workflow draft '{name}' that was created."


def _drop_redacted(value: Any) -> Any:
    """Remove journal-redacted placeholders from a restored config."""
    if isinstance(value, dict):
        return {key: _drop_redacted(item) for key, item in value.items()
                if item != "[redacted — never journaled]"}
    if isinstance(value, list):
        return [_drop_redacted(item) for item in value
                if item != "[redacted — never journaled]"]
    return value


async def _restore_automation(db: AsyncSession, user_id: str,
                              payload: dict[str, Any]) -> str:
    from .automations import compute_next_run, config_timezone
    from .models import Automation

    auto = await db.get(Automation,
                        str(payload.get("automation_id") or ""))
    if payload.get("mode") == "recreate":
        # P49-UNDO: undoing a delete. Recreated OFF, always — undo
        # must not silently reactivate a schedule. Run history and
        # counters are not restored (never journaled).
        snap = payload.get("automation") or {}
        auto_id = str(snap.get("id") or "")
        if not auto_id:
            raise UndoError("That journal entry has no automation "
                            "to restore.")
        if auto is not None:
            raise UndoError(
                "An automation with that identity exists again, so "
                "undo will not overwrite it. Nothing was changed.")
        auto = Automation(
            id=auto_id, user_id=user_id,
            name=str(snap.get("name") or "Untitled automation")[:200],
            trigger=str(snap.get("trigger") or "daily")[:64],
            action=str(snap.get("action") or "chat")[:32],
            # FIX4-JARVIS: secret values were journaled as a redacted
            # placeholder; restoring the placeholder as a live
            # webhook/credential value is worse than omitting the
            # key (the automation comes back off for review anyway).
            config_json=json.dumps(_drop_redacted(snap.get("config") or {})),
            enabled=False, next_run=None,
            expires_at=_parse_dt(snap.get("expires_at")),
            created_at=_now())
        db.add(auto)
        await db.flush()
        return (f"Automation '{auto.name}' is back, turned off. "
                "Review it, then turn it on when ready.")
    if auto is None or auto.user_id != user_id:
        raise UndoError("That automation is gone, so its previous "
                        "state cannot be put back.")
    if payload.get("mode") == "edit":
        # P51-JARVIS: undoing an edit. Applies only to the exact
        # state the edit left (fingerprint over name/trigger/
        # action/config/expiry — on/off is not part of an edit,
        # so toggling since does not block it, and undo never
        # flips on/off either).
        snap = payload.get("previous") or {}
        current = automation_snapshot(auto)
        fingerprint = state_fingerprint({
            key: current.get(key)
            for key in ("name", "trigger", "action", "config",
                        "expires_at")})
        if fingerprint != payload.get("after_fingerprint"):
            raise UndoError(
                f"Automation '{auto.name}' has changed since "
                "that edit, so undo would overwrite newer work. "
                "Nothing was changed.")
        config = snap.get("config") \
            if isinstance(snap.get("config"), dict) else {}
        # FIX7-JARVIS: dropping redacted secret keys while the
        # automation stays ON broke its next run (or left a
        # webhook unauthenticated). Refill secret leaves from
        # the current config; drop only what cannot be refilled.
        try:
            current_config = json.loads(auto.config_json or "{}")
        except (ValueError, RecursionError):
            current_config = {}
        if isinstance(current_config, dict):
            config = _merge_redacted(config, current_config)
        auto.name = str(snap.get("name") or auto.name)[:200]
        auto.trigger = str(snap.get("trigger") or auto.trigger)[:64]
        auto.action = str(snap.get("action") or auto.action)[:32]
        auto.config_json = json.dumps(_drop_redacted(config))
        auto.expires_at = _parse_dt(snap.get("expires_at"))
        # SAFE-0 restore quarantine: a restored config never stays
        # live on the old approval; it comes back off for review.
        _was_on = bool(auto.enabled)
        if _was_on:
            auto.enabled = False
        auto.next_run = (compute_next_run(
            auto.trigger, auto.expires_at,
            tz_name=config_timezone(config)) if auto.enabled else None)
        await db.flush()
        if _was_on:
            return (f"Automation '{auto.name}' is back to how it "
                    "was before that edit, turned off for review. "
                    "Turn it on again when ready.")
        return (f"Automation '{auto.name}' is back to how it was "
                "before that edit, still off.")
    if "after_enabled" in payload and \
            bool(auto.enabled) != bool(payload.get("after_enabled")):
        raise UndoError(
            f"Automation '{auto.name}' was turned "
            f"{'on' if auto.enabled else 'off'} again since, so "
            "undo would fight that newer change. Nothing was "
            "changed.")
    # SAFE-0 restore quarantine: undo must not revive a spending/
    # sending automation (its config may have changed while off).
    # RAA-E: backup writes files to its configured destination —
    # the same authority class; it revived while the others
    # quarantined. dependency-brief stays dry-run by design.
    if bool(payload.get("previous_enabled")) and auto.action in (
            "agent", "chat", "briefing", "backup"):
        auto.enabled = False
        auto.next_run = None
        await db.flush()
        return (f"Automation '{auto.name}' is back, turned off "
                "for review. Turn it on again when ready.")
    auto.enabled = bool(payload.get("previous_enabled"))
    if auto.enabled:
        try:
            config = json.loads(auto.config_json or "{}")
        except (ValueError, RecursionError):
            config = {}
        auto.next_run = compute_next_run(
            auto.trigger, auto.expires_at,
            tz_name=config_timezone(config))
    else:
        auto.next_run = None
    await db.flush()
    state = "on" if auto.enabled else "off"
    return f"Automation '{auto.name}' is {state} again."


# ---------------------------------------------------------------------------
# P49-UNDO restorers: calendar / automation create / life / task /
# goal / project. Conflict rule (all of them): undo applies only to
# the state the journaled action left. Changed since, already gone,
# or recreated under the same id -> plain refusal, entry back to
# pending, nothing overwritten.
# ---------------------------------------------------------------------------

def _changed_since(what: str, name: str) -> UndoError:
    return UndoError(
        f"{what} '{name}' has changed since that action, so undo "
        "would overwrite newer work. Nothing was changed; undo "
        "the newer change first, or edit it back by hand.")


async def _delete_calendar(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    from .calendar_models import CalendarEvent

    ev = await db.get(CalendarEvent, str(payload.get("event_id") or ""))
    if ev is None or ev.user_id != user_id:
        raise UndoError("That event is already gone, so there is "
                        "nothing to undo.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(calendar_snapshot(ev)) != expected:
        raise _changed_since("Event", ev.title)
    title = ev.title
    await db.delete(ev)
    await db.flush()
    return f"Removed the event '{title}' that was created."


async def _restore_calendar(db: AsyncSession, user_id: str,
                            payload: dict[str, Any]) -> str:
    from .calendar_models import CalendarEvent

    snap = payload.get("event") or {}
    event_id = str(snap.get("id") or "")
    if not event_id:
        raise UndoError("That journal entry has no event to restore.")
    ev = await db.get(CalendarEvent, event_id)
    if ev is not None and ev.user_id != user_id:
        raise UndoError("That event is not yours, so nothing changed.")
    mode = payload.get("mode")
    if ev is None:
        if mode != "recreate":
            raise UndoError("That event is gone, so its previous "
                            "state cannot be put back.")
        # Restored as a manual event: the subscription link and
        # external id were never journaled, so a synced event
        # comes back as your own copy, not a resurrected sync row.
        ev = CalendarEvent(id=event_id, user_id=user_id, source="manual")
        db.add(ev)
    elif mode == "recreate":
        raise UndoError(
            "An event with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    else:
        expected = str(payload.get("after_fingerprint") or "")
        if expected and \
                state_fingerprint(calendar_snapshot(ev)) != expected:
            raise _changed_since("Event", ev.title)
    ev.title = str(snap.get("title") or "Untitled")[:200]
    ev.description = str(snap.get("description") or "")
    ev.location = str(snap.get("location") or "")[:200]
    ev.starts_at = _parse_dt(snap.get("starts_at")) or _now()
    ev.ends_at = _parse_dt(snap.get("ends_at")) or ev.starts_at
    ev.timezone = str(snap.get("timezone") or "UTC")[:64]
    ev.all_day = bool(snap.get("all_day"))
    ev.color = str(snap.get("color") or "")[:16]
    ev.recurrence_json = snap.get("recurrence_json")
    ev.reminder_minutes_json = str(
        snap.get("reminder_minutes_json") or "[]")
    ev.updated_at = _now()
    await db.flush()
    if mode == "recreate" and snap.get("source") not in (None, "manual"):
        return (f"Event '{ev.title}' is back as your own copy "
                "(it came from a synced calendar before).")
    return f"Event '{ev.title}' is back as it was."


async def _delete_automation(db: AsyncSession, user_id: str,
                             payload: dict[str, Any]) -> str:
    from .models import Automation

    auto = await db.get(Automation,
                        str(payload.get("automation_id") or ""))
    if auto is None or auto.user_id != user_id:
        raise UndoError("That automation is already gone, so there "
                        "is nothing to undo.")
    if auto.enabled or int(auto.total_runs or 0) > 0:
        raise UndoError(
            f"Automation '{auto.name}' has been turned on or has "
            "run since it was created, so undo will not delete a "
            "live automation. Turn it off and delete it yourself "
            "if you still want it gone.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and \
            state_fingerprint(automation_snapshot(auto)) != expected:
        raise _changed_since("Automation", auto.name)
    name = auto.name
    await db.delete(auto)
    await db.flush()
    return f"Removed the automation draft '{name}' that was created."


async def _delete_life(db: AsyncSession, user_id: str,
                       payload: dict[str, Any]) -> str:
    from .life_models import LifeEntry

    entry = await db.get(LifeEntry, str(payload.get("entry_id") or ""))
    if entry is None or entry.user_id != user_id:
        raise UndoError("That entry is already gone, so there is "
                        "nothing to undo.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(life_snapshot(entry)) != expected:
        raise _changed_since("Entry", entry.title)
    title = entry.title
    await db.delete(entry)
    await db.flush()
    return f"Removed the entry '{title}' that was created."


async def _restore_life(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    from .life_models import LifeEntry

    snap = payload.get("entry") or {}
    entry_id = str(snap.get("id") or "")
    if not entry_id:
        raise UndoError("That journal entry has no entry to restore.")
    existing = await db.get(LifeEntry, entry_id)
    if payload.get("mode") == "edit":
        # Round N-D: undoing an edit puts the previous fields
        # back, only over the exact state that edit left.
        if existing is None or existing.user_id != user_id:
            raise UndoError("That entry is gone, so its previous "
                            "state cannot be put back.")
        expected = str(payload.get("after_fingerprint") or "")
        if expected and \
                state_fingerprint(life_snapshot(existing)) != expected:
            raise _changed_since("Entry", existing.title)
        existing.title = str(snap.get("title") or "")[:200]
        existing.note = str(snap.get("note") or "")
        existing.category = str(snap.get("category") or "")[:60]
        existing.amount = snap.get("amount")
        existing.currency = str(snap.get("currency") or "")[:8]
        existing.due_at = _parse_dt(snap.get("due_at"))
        existing.done = bool(snap.get("done"))
        existing.updated_at = _now()
        await db.flush()
        return f"Entry '{existing.title}' is back as it was."
    if existing is not None:
        raise UndoError(
            "An entry with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    entry = LifeEntry(
        id=entry_id, user_id=user_id,
        kind=str(snap.get("kind") or "reminder")[:16],
        title=str(snap.get("title") or "")[:200],
        note=str(snap.get("note") or ""),
        category=str(snap.get("category") or "")[:60],
        amount=snap.get("amount"),
        currency=str(snap.get("currency") or "")[:8],
        due_at=_parse_dt(snap.get("due_at")),
        done=bool(snap.get("done")),
        created_at=_now(), updated_at=_now())
    db.add(entry)
    await db.flush()
    return f"Entry '{entry.title}' is back as it was."


async def _restore_habit(db: AsyncSession, user_id: str,
                         payload: dict[str, Any]) -> str:
    """RJ-F: habit + tick history back, same ids, conflict-guarded."""
    from datetime import date as _date

    from sqlalchemy import func as _func

    from .habit_models import Habit, HabitCheckin

    snap = payload.get("habit") or {}
    habit_id = str(snap.get("id") or "")
    if not habit_id:
        raise UndoError("That journal entry has no habit to restore.")
    if payload.get("mode") == "rename":
        # Round N-D: undoing a rename restores the old name only;
        # ticks and streak are untouched either way.
        habit = await db.get(Habit, habit_id)
        if habit is None or habit.user_id != user_id:
            raise UndoError("That habit is gone, so its previous "
                            "name cannot be put back.")
        if habit.title != str(payload.get("after_title") or ""):
            raise _changed_since("Habit", habit.title)
        habit.title = str(snap.get("title") or "")[:120]
        await db.flush()
        return f"Habit is '{habit.title}' again."
    if await db.get(Habit, habit_id) is not None:
        raise UndoError(
            "A habit with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    # The create cap is an invariant too: restoring into a full
    # list refuses plainly (the entry stays pending for a retry
    # after deleting one) instead of silently making 101.
    owned = (await db.execute(
        select(_func.count()).select_from(Habit)
        .where(Habit.user_id == user_id))).scalar_one()
    if owned >= 100:
        raise UndoError(
            "That is 100 habits already — delete one first, "
            "then undo again. Nothing was changed.")
    checkins = []
    seen_days: set = set()
    for row in snap.get("checkins") or []:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            continue
        checkin_id, day_text, created_text = row
        try:
            day = _date.fromisoformat(str(day_text))
        except ValueError:
            continue
        if day in seen_days or not checkin_id:
            continue
        seen_days.add(day)
        checkins.append((str(checkin_id)[:12], day,
                         _parse_dt(created_text) or _now()))
    if checkins:
        clash = (await db.execute(
            select(HabitCheckin.id).where(
                HabitCheckin.id.in_([c[0] for c in checkins]))
            .limit(1))).scalar_one_or_none()
        if clash:
            raise UndoError(
                "Some of that habit's ticks exist again, so undo "
                "will not overwrite them. Nothing was changed.")
    habit = Habit(
        id=habit_id, user_id=user_id,
        title=str(snap.get("title") or "")[:120],
        created_at=_parse_dt(snap.get("created_at")) or _now())
    db.add(habit)
    await db.flush()
    db.add_all(HabitCheckin(
        id=checkin_id, habit_id=habit_id, user_id=user_id,
        day=day, created_at=created)
        for checkin_id, day, created in checkins)
    await db.flush()
    return (f"Habit '{habit.title}' is back with its "
            f"{len(checkins)} tick{'s' if len(checkins) != 1 else ''}.")


async def _delete_task(db: AsyncSession, user_id: str,
                       payload: dict[str, Any]) -> str:
    from .goal_models import Task

    task = await db.get(Task, str(payload.get("task_id") or ""))
    if task is None or task.user_id != user_id:
        raise UndoError("That task is already gone, so there is "
                        "nothing to undo.")
    children = (await db.execute(
        select(Task.id).where(Task.user_id == user_id,
                              Task.parent_id == task.id).limit(1))
    ).scalar_one_or_none()
    if children:
        raise UndoError(
            f"Task '{task.title}' has subtasks added since it was "
            "created, so undo will not delete it. Remove the "
            "subtasks first if you still want it gone.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(task_snapshot(task)) != expected:
        raise _changed_since("Task", task.title)
    title = task.title
    await db.delete(task)
    await db.flush()
    return f"Removed the task '{title}' that was created."


async def _restore_task(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    from .goal_models import TASK_STATUSES, Goal, Task, set_task_status
    from .models import Project

    if payload.get("mode") == "status":
        task = await db.get(Task, str(payload.get("task_id") or ""))
        if task is None or task.user_id != user_id:
            raise UndoError("That task is gone, so its previous "
                            "status cannot be put back.")
        if task.status != payload.get("after_status"):
            raise UndoError(
                f"Task '{task.title}' has moved again since "
                f"(it is '{task.status}' now), so undo would "
                "fight that newer move. Nothing was changed.")
        previous = str(payload.get("previous_status") or "")
        if previous not in TASK_STATUSES:
            raise UndoError("That journal entry has no valid "
                            "previous status.")
        set_task_status(task, previous)
        await db.flush()
        return f"Task '{task.title}' is '{previous}' again."
    if payload.get("mode") == "edit":
        # RAO-E: undoing a task edit puts the previous fields
        # back, only over the exact state that edit left; the
        # goal/project/parent links are never moved by an edit.
        snap = payload.get("task") or {}
        task = await db.get(Task, str(snap.get("id") or ""))
        if task is None or task.user_id != user_id:
            raise UndoError("That task is gone, so its previous "
                            "state cannot be put back.")
        expected = str(payload.get("after_fingerprint") or "")
        if expected and \
                state_fingerprint(task_snapshot(task)) != expected:
            raise _changed_since("Task", task.title)
        task.title = str(snap.get("title") or "Untitled")[:200]
        task.description = str(snap.get("description") or "")
        task.priority = str(snap.get("priority") or "medium")[:16]
        task.assignee_team = snap.get("assignee_team")
        task.work_ref_type = snap.get("work_ref_type")
        task.work_ref_id = snap.get("work_ref_id")
        if snap.get("status") in TASK_STATUSES:
            set_task_status(task, str(snap["status"]))
        task.updated_at = _now()
        await db.flush()
        return f"Task '{task.title}' is back as it was."
    snap = payload.get("task") or {}
    task_id = str(snap.get("id") or "")
    if not task_id:
        raise UndoError("That journal entry has no task to restore.")
    if await db.get(Task, task_id) is not None:
        raise UndoError(
            "A task with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    # Links back only where the target still exists and is yours;
    # a dead link is dropped, never resurrected or borrowed.
    dropped = []
    links: dict[str, str | None] = {}
    for key, model in (("goal_id", Goal), ("project_id", Project),
                       ("parent_id", Task)):
        target_id = snap.get(key)
        target = await db.get(model, target_id) if target_id else None
        if target_id and (target is None
                          or getattr(target, "user_id", user_id) != user_id):
            dropped.append(key.removesuffix("_id"))
            links[key] = None
        else:
            links[key] = target_id
    task = Task(
        id=task_id, user_id=user_id, **links,
        title=str(snap.get("title") or "Untitled")[:200],
        description=str(snap.get("description") or ""),
        status=str(snap.get("status") or "backlog")
        if snap.get("status") in TASK_STATUSES else "backlog",
        status_version=int(snap.get("status_version") or 0),
        priority=str(snap.get("priority") or "medium")[:16],
        assignee_team=snap.get("assignee_team"),
        work_ref_type=snap.get("work_ref_type"),
        work_ref_id=snap.get("work_ref_id"),
        created_at=_now(), updated_at=_now())
    db.add(task)
    await db.flush()
    # FIX16: relink subtasks the delete detached (still unlinked,
    # still yours) — the goal-restore relink precedent.
    relink_ids = list(dict.fromkeys(
        str(t) for t in payload.get("relink_subtask_ids") or []))
    relinked = 0
    for start in range(0, len(relink_ids), 500):
        result = await db.execute(
            update(Task)
            .where(Task.id.in_(relink_ids[start:start + 500]),
                   Task.user_id == user_id,
                   Task.parent_id.is_(None))
            .values(parent_id=task_id)
            .execution_options(synchronize_session=False))
        relinked += result.rowcount or 0
    await db.flush()
    note = (f" Its link to the deleted {', '.join(dropped)} "
            "could not be restored." if dropped else "")
    if relinked:
        note += f" {relinked} subtask(s) linked back to it."
    return f"Task '{task.title}' is back as it was.{note}"


async def _delete_goal(db: AsyncSession, user_id: str,
                       payload: dict[str, Any]) -> str:
    from .goal_models import Goal, Task

    goal = await db.get(Goal, str(payload.get("goal_id") or ""))
    if goal is None or goal.user_id != user_id:
        raise UndoError("That goal is already gone, so there is "
                        "nothing to undo.")
    attached = (await db.execute(
        select(Task.id).where(Task.user_id == user_id,
                              Task.goal_id == goal.id).limit(1))
    ).scalar_one_or_none()
    subgoal = (await db.execute(
        select(Goal.id).where(Goal.user_id == user_id,
                              Goal.parent_id == goal.id).limit(1))
    ).scalar_one_or_none()
    if attached or subgoal:
        raise UndoError(
            f"Goal '{goal.title}' has tasks or subgoals added "
            "since it was created, so undo will not delete it. "
            "Move them first if you still want it gone.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and state_fingerprint(goal_snapshot(goal)) != expected:
        raise _changed_since("Goal", goal.title)
    title = goal.title
    await db.delete(goal)
    await db.flush()
    return f"Removed the goal '{title}' that was created."


async def _restore_goal(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    from .goal_models import GOAL_STATUSES, Goal, Task

    snap = payload.get("goal") or {}
    goal_id = str(snap.get("id") or "")
    if not goal_id:
        raise UndoError("That journal entry has no goal to restore.")
    if payload.get("mode") == "edit":
        # RAO-E: undoing a goal edit puts the previous fields
        # back, only over the exact state that edit left; the
        # parent link is never moved by an edit.
        from .goal_models import set_goal_status

        goal = await db.get(Goal, goal_id)
        if goal is None or goal.user_id != user_id:
            raise UndoError("That goal is gone, so its previous "
                            "state cannot be put back.")
        expected = str(payload.get("after_fingerprint") or "")
        if expected and \
                state_fingerprint(goal_snapshot(goal)) != expected:
            raise _changed_since("Goal", goal.title)
        goal.title = str(snap.get("title") or "Untitled")[:200]
        goal.description = str(snap.get("description") or "")
        if snap.get("status") in GOAL_STATUSES:
            set_goal_status(goal, str(snap["status"]))
        goal.updated_at = _now()
        await db.flush()
        return f"Goal '{goal.title}' is back as it was."
    if await db.get(Goal, goal_id) is not None:
        raise UndoError(
            "A goal with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    parent_id = snap.get("parent_id")
    parent = await db.get(Goal, parent_id) if parent_id else None
    if parent_id and (parent is None or parent.user_id != user_id):
        parent_id = None
    goal = Goal(
        id=goal_id, user_id=user_id, parent_id=parent_id,
        title=str(snap.get("title") or "Untitled")[:200],
        description=str(snap.get("description") or ""),
        status=str(snap.get("status") or "planned")
        if snap.get("status") in GOAL_STATUSES else "planned",
        created_at=_now(), updated_at=_now())
    db.add(goal)
    await db.flush()
    # Deleting a goal unlinks its tasks; undo relinks exactly the
    # ones that delete unlinked and that are still unlinked yours.
    # FIX14-SPEED: one conditional UPDATE per 500-id chunk instead of
    # a db.get per task (200 tasks was 402 queries). The WHERE clause
    # is the old per-row check verbatim (yours + still unlinked), so
    # another owner's / already-linked / missing ids simply do not
    # match, and deduped ids count once as they did before.
    relink_ids = list(dict.fromkeys(
        str(t) for t in payload.get("relink_task_ids") or []))
    relinked = 0
    for start in range(0, len(relink_ids), 500):
        result = await db.execute(
            update(Task)
            .where(Task.id.in_(relink_ids[start:start + 500]),
                   Task.user_id == user_id,
                   Task.goal_id.is_(None))
            .values(goal_id=goal_id)
            .execution_options(synchronize_session=False))
        relinked += result.rowcount or 0
    # FIX16: same for subgoals the delete detached.
    subgoal_ids = list(dict.fromkeys(
        str(s) for s in payload.get("relink_subgoal_ids") or []))
    subgoals_relinked = 0
    for start in range(0, len(subgoal_ids), 500):
        result = await db.execute(
            update(Goal)
            .where(Goal.id.in_(subgoal_ids[start:start + 500]),
                   Goal.user_id == user_id,
                   Goal.parent_id.is_(None))
            .values(parent_id=goal_id)
            .execution_options(synchronize_session=False))
        subgoals_relinked += result.rowcount or 0
    await db.flush()
    note = (f" {relinked} task(s) linked back to it."
            if relinked else "")
    if subgoals_relinked:
        note += f" {subgoals_relinked} subgoal(s) linked back to it."
    return f"Goal '{goal.title}' is back as it was.{note}"


async def _delete_project(db: AsyncSession, user_id: str,
                          payload: dict[str, Any]) -> str:
    from .goal_models import Task
    from .models import Project

    project = await db.get(Project, str(payload.get("project_id") or ""))
    if project is None or project.user_id != user_id:
        raise UndoError("That project is already gone, so there "
                        "is nothing to undo.")
    attached = (await db.execute(
        select(Task.id).where(Task.user_id == user_id,
                              Task.project_id == project.id).limit(1))
    ).scalar_one_or_none()
    if attached:
        raise UndoError(
            f"Project '{project.name}' has tasks added since it "
            "was created, so undo will not delete it. Move them "
            "first if you still want it gone.")
    expected = str(payload.get("after_fingerprint") or "")
    if expected and \
            state_fingerprint(project_fields(project)) != expected:
        raise _changed_since("Project", project.name)
    name = project.name
    await db.delete(project)
    await db.flush()
    return f"Removed the project '{name}' that was created."


_SECRET_FILE_RE = re.compile(
    r"(^\.env($|\.)|\.(key|pem|p12|pfx)$|credential|secret|"
    r"id_rsa|id_ed25519|\.netrc$)", re.IGNORECASE)


def _is_secret_file(target: Path) -> bool:
    # P51B3-C: shared predicate — the local regex snapshotted
    # .npmrc/.envrc/id_ecdsa previous content into the journal.
    from .permission_policy import is_secret_file_path  # noqa: PLC0415

    return bool(_SECRET_FILE_RE.search(target.name)) or \
        is_secret_file_path(str(target))


def file_snapshot_payload(target: Path, root: Path, *,
                          existed: bool,
                          previous_content: str | None,
                          after_content: str) -> dict[str, Any] | None:
    """Inverse payload for a file write/edit, or None when the file
    must not be snapshotted (secret-shaped name, oversize)."""
    if _is_secret_file(target):
        return None
    if previous_content is not None and \
            len(previous_content) > MAX_FILE_SNAPSHOT_CHARS:
        return None
    # RAB-A: hash the newline-normalised text, exactly what
    # _restore_file_sync hashes — a CRLF after-content hashed
    # raw never matched, so undo of every Windows-line-ending
    # write refused claiming the file had changed.
    normalised = after_content.replace("\r\n", "\n").replace(
        "\r", "\n")
    return {
        "path": str(target),
        "root": str(root),
        "existed": existed,
        "previous_content": previous_content or "",
        "after_sha256": hashlib.sha256(
            normalised.encode("utf-8")).hexdigest(),
    }


def _restore_file_sync(payload: dict[str, Any]) -> str:
    """Sync body of _restore_file (FIX11-PERF: runs in a thread).

    The conflict guard hashes the current file by streaming it in
    chunks — before, the whole file was read into memory on the
    event loop however large it had grown since the journaled
    write, then re-encoded to hash. A non-UTF-8 current file still
    refuses exactly as before (the decode is validated while
    streaming, the text itself is never kept)."""
    import codecs

    target = Path(str(payload.get("path") or ""))
    root = Path(str(payload.get("root") or ""))
    # FIX4-JARVIS: the snapshot-time secret exclusion is re-checked
    # at restore (a corrupt/tampered journal row must not write a
    # .env/key file), symlinks are never written through, and a
    # filesystem-root "workspace" is not a workspace.
    if _is_secret_file(target):
        raise UndoError("That file looks like a secret file, so undo "
                        "will not write it. Nothing was changed.")
    if target.is_symlink():
        raise UndoError(f"{target.name} is a link now, so undo will "
                        "not write through it. Nothing was changed.")
    try:
        resolved_root = root.resolve()
        if resolved_root == Path(resolved_root.anchor):
            raise ValueError("root")
        resolved_target = target.resolve()
        resolved_target.relative_to(resolved_root)
    except (ValueError, OSError):
        raise UndoError("That file is outside the workspace it was "
                        "written in, so nothing was changed.") from None
    # RAE-G: the recorded root was fully resolved at write time;
    # if its path now resolves elsewhere (folder replaced by a
    # link), undo must not follow it outside. Reads/writes below
    # are pinned under the root, hard links refused.
    from types import SimpleNamespace

    from .folder_grants import (
        FolderGrantError,
        grant_root_changed,
        open_confined,
        unlink_confined,
        write_confined_bytes,
    )

    if grant_root_changed(SimpleNamespace(path=str(root))):
        raise UndoError(
            "That folder has been replaced or moved since the "
            "write, so undo will not write there. Nothing was "
            "changed.")
    # Conflict guard: if the file changed again after the journaled
    # write, restoring would silently destroy newer work.
    after_sha = str(payload.get("after_sha256") or "")
    if target.is_file():
        digest = hashlib.sha256()
        decoder = codecs.getincrementaldecoder("utf-8")()
        # Hash the newline-normalised text, exactly what the old
        # read_text + encode hashed (a CRLF-converted file still
        # matches its journaled write), without keeping the text.
        pending_cr = False

        def _feed(text: str) -> None:
            nonlocal pending_cr
            if pending_cr:
                text = "\r" + text
                pending_cr = False
            if text.endswith("\r"):
                pending_cr = True
                text = text[:-1]
            digest.update(text.replace("\r\n", "\n")
                          .replace("\r", "\n").encode("utf-8"))

        try:
            with open_confined(resolved_root, resolved_target) as fh:
                while chunk := fh.read(1024 * 1024):
                    _feed(decoder.decode(chunk))
            _feed(decoder.decode(b"", final=True))
            if pending_cr:
                digest.update(b"\n")
        except FolderGrantError as exc:
            raise UndoError(str(exc)) from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise UndoError(
                f"I could not read {target.name} to undo safely: "
                f"{exc}") from exc
        if after_sha and digest.hexdigest() != after_sha:
            raise UndoError(
                f"{target.name} has changed since that write, so "
                "undo would overwrite newer work. Nothing was "
                "changed; edit it back by hand if you still want "
                "the old text.")
    elif payload.get("existed"):
        raise UndoError(f"{target.name} is already gone, so there "
                        "is nothing to put back.")
    if not payload.get("existed"):
        try:
            unlink_confined(resolved_root, resolved_target)
        except FolderGrantError as exc:
            raise UndoError(str(exc)) from exc
        except FileNotFoundError:
            # RAE judge: already gone is the undo's end state —
            # the pinned unlink raised where missing_ok used to
            # succeed, so this entry errored on every retry.
            return (f"{target.name} is already gone, so there "
                    "was nothing to remove.")
        except OSError as exc:
            raise UndoError(f"Could not remove {target.name}: "
                            f"{exc}") from exc
        return f"Removed {target.name}, which that write created."
    try:
        write_confined_bytes(
            resolved_root, resolved_target,
            str(payload.get("previous_content") or "").encode("utf-8"))
    except FolderGrantError as exc:
        raise UndoError(str(exc)) from exc
    except OSError as exc:
        raise UndoError(f"Could not restore {target.name}: "
                        f"{exc}") from exc
    return f"{target.name} is back to its previous text."


async def _restore_file(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    # RZ-E (judge defer, fixed): undo must not write back into a
    # shared folder the owner has since revoked (or made
    # read-only) — removing a folder cuts access at once, undo
    # included. Only a covering grant row triggers this; plain
    # workspace/worktree writes have no grant row and proceed.
    from .folder_grant_models import FolderGrant

    target = Path(str(payload.get("path") or ""))
    try:
        resolved_target = target.resolve()
    except (OSError, RuntimeError):
        resolved_target = target
    grants = (await db.execute(select(FolderGrant).where(
        FolderGrant.user_id == user_id))).scalars().all()
    # RZ-F (re-judge 3): the longest matching grant governs —
    # a revoked/read-only inner folder inside a writable outer
    # one refuses undo, even though the outer grant would allow.
    from .folder_grants import governing_grant, grant_root_changed

    governing = governing_grant(grants, resolved_target)
    if governing is not None and grant_root_changed(governing):
        name = governing.label or Path(governing.path).name
        raise UndoError(
            f"{name} has been replaced or moved since it was "
            "shared, so undo will not write there. Share the "
            "folder again in Settings if you still want this "
            "undone. Nothing was changed.")
    if governing is not None and not (
            governing.revoked_at is None
            and governing.permission == "write"):
        name = governing.label or Path(governing.path).name
        raise UndoError(
            f"{name} is no longer shared with Sangam for writing, "
            "so undo will not write there. Share it again as "
            "read-and-write in Settings if you still want this "
            "undone. Nothing was changed.")
    return await asyncio.to_thread(_restore_file_sync, payload)


async def _restore_folder_grant(db: AsyncSession, user_id: str,
                                payload: dict[str, Any]) -> str:
    """RZ-A: put a shared-folder grant back as it was.

    ``previous`` is the snapshot before the journaled change, or
    None when the grant was newly created (undo then revokes
    it). Owner-scoped; a grant row that is gone, or a previous
    permission this build does not know, refuses plainly.
    Restore quarantine expires these entries, so undo cannot
    revive a grant a restore just revoked.
    """
    from .folder_grant_models import FolderGrant

    grant = await db.get(FolderGrant,
                         str(payload.get("grant_id") or ""))
    if grant is None or grant.user_id != user_id:
        raise UndoError("That shared folder was not found, so "
                        "nothing was changed.")
    previous = payload.get("previous")
    name = grant.label or Path(grant.path).name
    if previous is None:
        grant.revoked_at = _now()
        grant.updated_at = grant.revoked_at
        await db.flush()
        return f"{name} is no longer shared with Sangam."
    if not isinstance(previous, dict) or \
            previous.get("permission") not in ("read", "write"):
        raise UndoError("That undo record is damaged, so "
                        "nothing was changed.")
    grant.permission = previous["permission"]
    if isinstance(previous.get("label"), str):
        grant.label = previous["label"][:120]
    grant.revoked_at = _now() if previous.get("revoked") else None
    grant.updated_at = _now()
    await db.flush()
    if grant.revoked_at is not None:
        return f"{name} is no longer shared with Sangam."
    words = ("read and write" if grant.permission == "write"
             else "read")
    return f"{name} is shared with Sangam again ({words})."


async def _restore_telling(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    """P50-JARVIS: put the previous telling preferences back.

    The payload is re-validated through telling.validate_prefs, so a
    journal row can never store telling rules the settings route
    would refuse."""
    from .telling import validate_prefs

    try:
        prefs = validate_prefs(payload.get("previous") or {})
    except ValueError as exc:
        raise UndoError(str(exc)) from exc
    from .models import UserPreference
    from .schema_migration import INTERNAL_SETTINGS_KEYS, migrate_settings
    from .settings_blob import SettingsBlobCorrupt, parse_settings_blob

    pref = await db.get(UserPreference, user_id)
    try:
        stored = parse_settings_blob(
            pref.settings_json if pref else None, for_write=True)
        blob, _report = migrate_settings(stored)
    except (SettingsBlobCorrupt, ValueError) as exc:
        raise UndoError(str(exc)) from exc
    if "after" in payload:
        # FIX4-JARVIS: telling rules changed again since — undo must
        # not clobber the newer rules (setting_restore precedent).
        from .telling import _prefs_from_blob

        if _prefs_from_blob(stored) != validate_prefs(
                payload.get("after") or {}):
            raise UndoError(
                "Your telling preferences were changed again since "
                "that action, so undo would fight the newer change. "
                "Nothing was changed.")
    blob["telling"] = prefs
    for internal in INTERNAL_SETTINGS_KEYS:
        if internal in stored and internal not in blob:
            blob[internal] = stored[internal]
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.add(pref)
    pref.settings_json = json.dumps(blob)
    await db.flush()
    return "Your telling preferences are back to how they were."


async def _requeue_night(db: AsyncSession, user_id: str,
                         payload: dict[str, Any]) -> str:
    """P50-JARVIS: undo a night-task cancel by re-queueing it.

    Only while it is still cancelled and its start time is still
    ahead — re-queueing into the past would run it at the next tick
    without the user expecting overnight work now."""
    from .night_models import NightItem

    item = await db.get(NightItem, str(payload.get("item_id") or ""))
    if item is None or item.user_id != user_id:
        raise UndoError("That night task was not found, so it "
                        "cannot be re-queued.")
    if item.status != "cancelled":
        raise UndoError(f"{item.title!r} is {item.status}, not "
                        "cancelled, so there is nothing to undo.")
    if item.run_after is not None and item.run_after <= _now():
        raise UndoError(
            f"The start time for {item.title!r} has already "
            "passed, so undo would run it straight away. Queue it "
            "again for tonight instead; nothing was changed.")
    from .night import load_prefs as _load_night_prefs

    night_prefs, _blob = await _load_night_prefs(db, user_id)
    if not night_prefs["enabled"]:
        raise UndoError(
            "Night work is switched off, so that task was not "
            "re-queued. Turn it back on in night settings first.")
    from sqlalchemy import func as _func

    # FIX42-C: claim cancelled -> queued conditionally, then
    # count the cap. The read-check-write let two concurrent
    # requeues of the same item both pass, and two requeues
    # of different items both pass a cap with one slot left.
    # The cap refusal raises UndoError, whose caller
    # (undo_entry) rolls the claim back with the transaction.
    item_id, title, night_date = item.id, item.title, item.night_date
    claimed = await db.execute(
        update(NightItem)
        .where(NightItem.id == item_id,
               NightItem.user_id == user_id,
               NightItem.status == "cancelled")
        .values(status="queued", detail="", finished_at=None,
                updated_at=_now())
        .execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        raise UndoError(
            f"{title!r} is no longer cancelled, so there is "
            "nothing to undo. Nothing was changed.")
    queued_count = (await db.execute(select(_func.count()).where(
        NightItem.user_id == user_id,
        NightItem.night_date == night_date,
        NightItem.status != "cancelled",
        NightItem.id != item_id))).scalar() or 0
    if queued_count >= night_prefs["max_items_per_night"]:
        raise UndoError(
            "That night is already at your task cap, so the "
            "cancelled task was not re-queued.")
    await db.flush()
    return f"{title!r} is queued for the night again."


async def _restore_agent(db: AsyncSession, user_id: str,
                         payload: dict[str, Any]) -> str:
    """FIX23-E2E: undoing an agent delete. Same id, config back,
    private and MCP-off whatever it was before (see snapshot)."""
    from .models import CustomAgent

    snap = payload.get("agent") or {}
    agent_id = str(snap.get("id") or "")
    if not agent_id:
        raise UndoError("That journal entry has no agent to restore.")
    existing = await db.get(CustomAgent, agent_id)
    if existing is not None:
        raise UndoError(
            "An agent with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    agent = CustomAgent(
        id=agent_id, user_id=user_id,
        name=str(snap.get("name") or "Untitled agent")[:100],
        description=snap.get("description"),
        system_prompt=snap.get("system_prompt"),
        model_id=snap.get("model_id"),
        tool_names=snap.get("tool_names"),
        max_steps=max(1, min(25, int(snap.get("max_steps") or 8))),
        # SAFE-0/RAE-C: restored agent never revives automatic
        # approval in any spelling the gate reads as automatic
        # (auto/never/" Automatic "/never-ask forms — only exact
        # "automatic" reset before). Known safe policies keep
        # their meaning; anything else comes back default.
        approval_policy=(
            "always_ask" if str(
                snap.get("approval_policy") or "").strip().lower()
            in ("always_ask", "ask_all", "always")
            else "read_only" if str(
                snap.get("approval_policy") or "").strip().lower()
            in ("read_only", "readonly", "read only")
            else "default"),
        cost_budget=float(snap.get("cost_budget") or 0.0),
        mcp_enabled=False,
        skill_names=snap.get("skill_names"),
        tags=snap.get("tags"),
        suggested_prompts=snap.get("suggested_prompts"),
        config_version=int(snap.get("config_version") or 1),
        avatar_initials=snap.get("avatar_initials"),
        avatar_color=snap.get("avatar_color"),
        background=snap.get("background"),
        voice_id=snap.get("voice_id"),
        share_visibility="private", share_token=None)
    db.add(agent)
    await db.flush()
    return (f"Agent '{agent.name}' is back, private with MCP off. "
            "Review it, then share or expose it again if wanted.")


async def _restore_chat(db: AsyncSession, user_id: str,
                        payload: dict[str, Any]) -> str:
    """FIX23-E2E: undoing a chat delete (see chat_snapshot)."""
    from .models import Chat, Message, Project

    snap = payload.get("chat") or {}
    chat_id = str(snap.get("id") or "")
    if not chat_id:
        raise UndoError("That journal entry has no chat to restore.")
    if await db.get(Chat, chat_id) is not None:
        raise UndoError(
            "A chat with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    project_id = snap.get("project_id")
    owner_id = snap.get("owner_id")
    if project_id and await db.get(Project, project_id) is None:
        # The project went away meanwhile: the chat comes back
        # as the deleter's own, not dangling.
        project_id, owner_id = None, owner_id or user_id
    parent_id = snap.get("parent_chat_id")
    if parent_id and await db.get(Chat, parent_id) is None:
        parent_id = None
    chat = Chat(
        id=chat_id, title=str(snap.get("title") or "New chat")[:255],
        model=str(snap.get("model") or "")[:64],
        instructions=snap.get("instructions"),
        use_saved_memory=bool(snap.get("use_saved_memory", True)),
        archive_retention_days=snap.get("archive_retention_days"),
        archived_at=_parse_dt(snap.get("archived_at")),
        locked=bool(snap.get("locked")),
        group_name=snap.get("group_name"),
        project_id=project_id, owner_id=owner_id,
        import_source=snap.get("import_source"),
        import_fingerprint=snap.get("import_fingerprint"),
        summary=snap.get("summary"),
        key_topics=snap.get("key_topics"),
        summarized_at=_parse_dt(snap.get("summarized_at")),
        parent_chat_id=parent_id,
        forked_from_message_id=snap.get("forked_from_message_id"),
        compacted_through_message_id=snap.get(
            "compacted_through_message_id"),
        created_at=_parse_dt(snap.get("created_at")) or _now(),
        updated_at=_now())
    db.add(chat)
    await db.flush()
    # FIX27-B: a db.get per message plus a per-row ORM insert made
    # restoring a 2,000-message chat 3,992 queries. One id-only IN
    # lookup per 500 and a bulk insert per 500 (the chat-import
    # precedent); existing/duplicate ids are still skipped, and a
    # missing timestamp keeps snapshot order via a microsecond
    # offset from one base instant.
    messages = [msg for msg in snap.get("messages") or []
                if isinstance(msg, dict) and msg.get("id")]
    wanted = list(dict.fromkeys(str(msg["id"]) for msg in messages))
    existing: set[str] = set()
    for start in range(0, len(wanted), 500):
        existing.update(await db.scalars(select(Message.id).where(
            Message.id.in_(wanted[start:start + 500]))))
    base_now = _now()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, msg in enumerate(messages):
        message_id = str(msg["id"])
        if message_id in existing or message_id in seen:
            continue
        seen.add(message_id)
        rows.append({
            "id": message_id, "chat_id": chat_id,
            "role": str(msg.get("role") or "user")[:16],
            "content": str(msg.get("content") or ""),
            "model": msg.get("model"), "file_ids": msg.get("file_ids"),
            "response_time": msg.get("response_time"),
            "feedback": msg.get("feedback"),
            "feedback_note": msg.get("feedback_note"),
            "media_json": msg.get("media_json"),
            "tool_calls_json": msg.get("tool_calls_json"),
            "citations_json": msg.get("citations_json"),
            "artifacts_json": msg.get("artifacts_json"),
            "generation_json": msg.get("generation_json"),
            "labels_json": msg.get("labels_json"),
            "created_at": _parse_dt(msg.get("created_at"))
            or base_now + timedelta(microseconds=index)})
    for start in range(0, len(rows), 500):
        await db.execute(
            Message.__table__.insert(), rows[start:start + 500])
    await db.flush()
    return f"Chat '{chat.title}' is back with its messages."


def _child_row(model: Any, snap: dict, notebook_id: str,
               user_id: str) -> Any:
    values: dict[str, Any] = {"notebook_id": notebook_id,
                              "user_id": user_id}
    for field in _NOTEBOOK_CHILD_FIELDS[
            {"NotebookNote": "notes", "NotebookSource": "sources",
             "NotebookTransform": "transforms",
             "NotebookSavedTransform": "saved_transforms",
             "NotebookInsight": "insights"}[model.__name__]]:
        value = snap.get(field)
        values[field] = (_parse_dt(value) if field == "created_at"
                         else value)
    if values.get("created_at") is None:
        values.pop("created_at", None)
    return model(**values)


async def _restore_project_links(db: AsyncSession, user_id: str,
                                 links: list, model: Any,
                                 target_field: str) -> int:
    """Recreate project->note/webpage links whose project is
    still the user's own. Returns how many came back."""
    from .models import Project

    restored = 0
    for link in links or []:
        if not isinstance(link, dict):
            continue
        project_id = str(link.get("project_id") or "")
        target_id = str(link.get(target_field) or "")
        if not project_id or not target_id:
            continue
        project = await db.get(Project, project_id)
        if project is None or project.user_id != user_id:
            continue
        if await db.get(model, (project_id, target_id)) is not None:
            continue
        db.add(model(
            project_id=project_id, **{target_field: target_id},
            source_priority=str(link.get("source_priority")
                                or "normal")[:9],
            source_trusted=bool(link.get("source_trusted"))))
        restored += 1
    if restored:
        await db.flush()
    return restored


async def _rebuild_note_index_in_txn(db: AsyncSession,
                                     notebook_id: str) -> None:
    """Rebuild the note link index inside the undo transaction.

    The routes' rebuild commits/rolls back the whole session,
    which would break undo's exactly-once claim — so this twin
    runs under a savepoint and never commits. Best-effort: the
    index is derived data and the next note write rebuilds it."""
    try:
        from sqlalchemy import or_ as sa_or

        from .models import NotebookNote
        from .note_graph import (NoteLinkIndex, index_note_rows,
                                 lower_title_index)

        async with db.begin_nested():
            title_rows = (await db.execute(
                select(NotebookNote.id, NotebookNote.title).where(
                    NotebookNote.notebook_id == notebook_id))).all()
            notes_by_title = {title: nid for nid, title in title_rows}
            content_rows = (await db.execute(
                select(NotebookNote.id, NotebookNote.content).where(
                    NotebookNote.notebook_id == notebook_id,
                    sa_or(NotebookNote.content.contains(
                              "[[", autoescape=True),
                          NotebookNote.content.contains(
                              "](", autoescape=True))))).all()
            lower_index = lower_title_index(notes_by_title)
            link_rows: list[dict] = []
            for nid, content in content_rows:
                link_rows.extend(index_note_rows(
                    {"id": nid, "notebook_id": notebook_id,
                     "content": content or ""},
                    notes_by_title, lower_index))
            await db.execute(
                NoteLinkIndex.__table__.delete().where(
                    NoteLinkIndex.notebook_id == notebook_id))
            for start in range(0, len(link_rows), 500):
                await db.execute(
                    NoteLinkIndex.__table__.insert(),
                    link_rows[start:start + 500])
    except Exception:  # noqa: BLE001 — derived data, never fatal
        pass


async def _restore_notebook(db: AsyncSession, user_id: str,
                            payload: dict[str, Any]) -> str:
    from .models import (Notebook, NotebookInsight, NotebookNote,
                         NotebookSavedTransform, NotebookSource,
                         NotebookTransform, ProjectNote,
                         ProjectWebpage)

    snap = payload.get("notebook") or {}
    nb_id = str(snap.get("id") or "")
    if not nb_id:
        raise UndoError("That journal entry has no notebook to restore.")
    if await db.get(Notebook, nb_id) is not None:
        raise UndoError(
            "A notebook with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    row = Notebook(id=nb_id, user_id=user_id,
                   name=str(snap.get("name") or "Untitled notebook")[:200],
                   description=str(snap.get("description") or ""))
    for field in ("created_at", "updated_at"):
        parsed = _parse_dt(snap.get(field))
        if parsed is not None:
            setattr(row, field, parsed)
    db.add(row)
    await db.flush()
    if "notes" not in snap:
        # Older shell-only journal entry: say so plainly.
        return (f"Notebook '{row.name}' is back. Its sources and notes "
                "were deleted with it and are not restored.")
    models = {"notes": NotebookNote, "sources": NotebookSource,
              "transforms": NotebookTransform,
              "saved_transforms": NotebookSavedTransform,
              "insights": NotebookInsight}
    counts: dict[str, int] = {}
    skipped = 0
    for kind, model in models.items():
        counts[kind] = 0
        for child in snap.get(kind) or []:
            if not isinstance(child, dict) or not child.get("id"):
                skipped += 1
                continue
            if await db.get(model, str(child["id"])) is not None:
                skipped += 1
                continue
            db.add(_child_row(model, child, nb_id, user_id))
            counts[kind] += 1
        await db.flush()
    await _restore_project_links(
        db, user_id, snap.get("project_note_links"),
        ProjectNote, "note_id")
    await _restore_project_links(
        db, user_id, snap.get("project_webpage_links"),
        ProjectWebpage, "source_id")
    # Notes are linked again, not just present.
    if counts["notes"]:
        await _rebuild_note_index_in_txn(db, nb_id)
    parts = [f"{counts[kind]} {label}" for kind, label in (
        ("notes", "notes"), ("sources", "sources"),
        ("transforms", "transforms")) if counts[kind]]
    message = f"Notebook '{row.name}' is back"
    message += f" with {', '.join(parts)}." if parts else "."
    if skipped:
        message += (f" {skipped} item{'s' if skipped != 1 else ''} "
                    "already existed again and was not overwritten.")
    return message


async def _restore_notebook_note(db: AsyncSession, user_id: str,
                                 payload: dict[str, Any]) -> str:
    from .models import Notebook, NotebookNote, ProjectNote

    snap = payload.get("note") or {}
    note_id = str(snap.get("id") or "")
    nb_id = str(snap.get("notebook_id") or "")
    notebook = await db.get(Notebook, nb_id) if nb_id else None
    if not note_id or notebook is None or notebook.user_id != user_id:
        raise UndoError(
            "That note's notebook is gone, so the note cannot be "
            "brought back. Nothing was changed.")
    if await db.get(NotebookNote, note_id) is not None:
        raise UndoError(
            "A note with that identity exists again, so undo will "
            "not overwrite it. Nothing was changed.")
    db.add(_child_row(NotebookNote, snap, nb_id, user_id))
    await db.flush()
    await _restore_project_links(
        db, user_id, snap.get("project_links"), ProjectNote, "note_id")
    await _rebuild_note_index_in_txn(db, nb_id)
    return f"Note '{snap.get('title') or 'Untitled'}' is back."


async def _restore_notebook_source(db: AsyncSession, user_id: str,
                                   payload: dict[str, Any]) -> str:
    from .models import Notebook, NotebookSource, ProjectWebpage

    snap = payload.get("source") or {}
    source_id = str(snap.get("id") or "")
    nb_id = str(snap.get("notebook_id") or "")
    notebook = await db.get(Notebook, nb_id) if nb_id else None
    if not source_id or notebook is None \
            or notebook.user_id != user_id:
        raise UndoError(
            "That source's notebook is gone, so the source cannot "
            "be brought back. Nothing was changed.")
    if await db.get(NotebookSource, source_id) is not None:
        raise UndoError(
            "A source with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    db.add(_child_row(NotebookSource, snap, nb_id, user_id))
    await db.flush()
    await _restore_project_links(
        db, user_id, snap.get("project_links"),
        ProjectWebpage, "source_id")
    return "That source is back in the notebook."


async def _restore_prompt(db: AsyncSession, user_id: str,
                          payload: dict[str, Any]) -> str:
    from .models import SavedPrompt

    snap = payload.get("prompt") or {}
    prompt_id = str(snap.get("id") or "")
    if not prompt_id:
        raise UndoError("That journal entry has no saved prompt.")
    if await db.get(SavedPrompt, prompt_id) is not None:
        raise UndoError(
            "A saved prompt with that identity exists again, so "
            "undo will not overwrite it. Nothing was changed.")
    row = SavedPrompt(
        id=prompt_id, user_id=user_id,
        title=str(snap.get("title") or "Untitled prompt")[:200],
        body=str(snap.get("body") or ""),
        category=str(snap.get("category") or "general")[:64],
        tags=snap.get("tags"),
        use_count=int(snap.get("use_count") or 0))
    db.add(row)
    await db.flush()
    return f"Saved prompt '{row.title}' is back."


async def _restore_project(db: AsyncSession, user_id: str,
                           payload: dict[str, Any]) -> str:
    from .goal_models import Task
    from .models import (Artifact, Chat, Message, NotebookNote,
                         NotebookSource, Project, ProjectDocument,
                         ProjectFile, ProjectNote, ProjectPlanItem,
                         ProjectSavedReply, ProjectWebpage,
                         UploadedFile)

    snap = payload.get("project") or {}
    project_id = str(snap.get("id") or "")
    if not project_id:
        raise UndoError("That journal entry has no project to restore.")
    if await db.get(Project, project_id) is not None:
        raise UndoError(
            "A project with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    row = Project(
        id=project_id, user_id=user_id,
        name=str(snap.get("name") or "Untitled project")[:80],
        instructions=snap.get("instructions"),
        instructions_trusted=bool(snap.get("instructions_trusted", True)),
        archive_retention_days=snap.get("archive_retention_days"),
        default_model=snap.get("default_model"),
        allow_model_tools=bool(snap.get("allow_model_tools", True)),
        memory=snap.get("memory"),
        use_conversation_memory=bool(
            snap.get("use_conversation_memory")),
        archived_at=_parse_dt(snap.get("archived_at")))
    db.add(row)
    await db.flush()
    links = snap.get("links")
    if not isinstance(links, dict):
        # Older row-only journal entry: say so plainly.
        return (f"Project '{row.name}' is back. Its chats and tasks "
                "were kept unscoped at delete and are not re-linked.")
    relinked = 0
    for chat_id in links.get("chats") or []:
        chat = await db.get(Chat, str(chat_id))
        # Only a still-unscoped chat of the owner's rejoins; a
        # chat moved into another project since is never stolen.
        if chat is not None and chat.project_id is None \
                and chat.owner_id == user_id:
            chat.project_id = project_id
            relinked += 1
    for task_id in links.get("tasks") or []:
        task = await db.get(Task, str(task_id))
        if task is not None and task.project_id is None \
                and task.user_id == user_id:
            task.project_id = project_id
            relinked += 1
    await db.flush()
    link_models = (
        ("files", ProjectFile, "file_id", UploadedFile,
         lambda target: target.owner_id in (None, user_id)
         and not target.deletion_pending),
        ("documents", ProjectDocument, "artifact_id", Artifact,
         lambda target: target.user_id == user_id),
        ("notes", ProjectNote, "note_id", NotebookNote,
         lambda target: target.user_id == user_id),
        ("webpages", ProjectWebpage, "source_id", NotebookSource,
         lambda target: target.user_id == user_id),
    )
    for kind, model, field, target_model, owned in link_models:
        for link in links.get(kind) or []:
            if not isinstance(link, dict):
                continue
            target_id = str(link.get(field) or "")
            target = await db.get(target_model, target_id) \
                if target_id else None
            if target is None or not owned(target):
                continue
            if await db.get(model, (project_id, target_id)) is not None:
                continue
            db.add(model(
                project_id=project_id, **{field: target_id},
                source_priority=str(link.get("source_priority")
                                    or "normal")[:9],
                source_trusted=bool(link.get("source_trusted"))))
            relinked += 1
        await db.flush()
    plan_items = [item for item in links.get("plan_items") or []
                  if isinstance(item, dict) and item.get("id")]
    restored_plan: set[str] = set()
    for item in plan_items:
        if await db.get(ProjectPlanItem, str(item["id"])) is not None:
            continue
        db.add(ProjectPlanItem(
            id=str(item["id"]), project_id=project_id,
            milestone_id=None,
            kind=str(item.get("kind") or "task")[:12],
            title=str(item.get("title") or "")[:120],
            state=str(item.get("state") or "todo")[:12],
            checkpoint=str(item.get("checkpoint") or ""),
            revision=int(item.get("revision") or 1),
            created_at=_parse_dt(item.get("created_at")) or _now(),
            completed_at=_parse_dt(item.get("completed_at"))))
        restored_plan.add(str(item["id"]))
    await db.flush()
    for item in plan_items:
        milestone = str(item.get("milestone_id") or "")
        if milestone and str(item["id"]) in restored_plan \
                and milestone in restored_plan:
            plan_row = await db.get(ProjectPlanItem, str(item["id"]))
            if plan_row is not None:
                plan_row.milestone_id = milestone
    for reply in links.get("saved_replies") or []:
        if not isinstance(reply, dict):
            continue
        message_id = str(reply.get("message_id") or "")
        artifact_id = str(reply.get("artifact_id") or "")
        if not message_id or not artifact_id:
            continue
        if await db.get(Message, message_id) is None \
                or await db.get(Artifact, artifact_id) is None:
            continue
        if await db.get(ProjectSavedReply,
                        (project_id, message_id)) is not None:
            continue
        db.add(ProjectSavedReply(project_id=project_id,
                                 message_id=message_id,
                                 artifact_id=artifact_id))
    await db.flush()
    message = f"Project '{row.name}' is back"
    bits = []
    if relinked:
        bits.append(f"{relinked} linked item"
                    f"{'s' if relinked != 1 else ''} rejoined it")
    if restored_plan:
        bits.append(f"{len(restored_plan)} plan item"
                    f"{'s' if len(restored_plan) != 1 else ''} restored")
    message += f" — {', '.join(bits)}." if bits else "."
    message += (" Sharing and published links were not restored; "
                "share it again if you still want that.")
    return message


async def _restore_memory(db: AsyncSession, user_id: str,
                          payload: dict[str, Any]) -> str:
    """Undo a memory delete (record absent) or edit (record
    present with the edited content). Conflict-guarded: a record
    changed again since is never overwritten. Status/origin/
    provenance restore exactly — undo cannot approve a pending
    memory or launder its origin."""
    from .memory.store import get_memory, save_memory, update_memory

    snap = payload.get("memory") or {}
    memory_id = str(snap.get("id") or "")
    if not memory_id:
        raise UndoError("That journal entry has no memory to restore.")
    if str(snap.get("user_id") or "") not in ("", user_id):
        raise UndoError("That memory belongs to another account.")
    current = await get_memory(memory_id)
    expected = payload.get("expected_content")
    if expected is None:
        # Delete undo: the record must still be gone.
        if current is not None:
            raise UndoError(
                "A memory with that identity exists again, so undo "
                "will not overwrite it. Nothing was changed.")
        restored = await save_memory(
            str(snap.get("content") or ""),
            kind=str(snap.get("kind") or "semantic"),
            chat_id=str(snap.get("chat_id") or ""),
            user_id=str(snap.get("user_id") or ""),
            importance=snap.get("importance"),
            room=str(snap.get("room") or "default"),
            drawer=str(snap.get("drawer") or "general"),
            linked_memory_ids=list(snap.get("linked_memory_ids") or []),
            created_at=_parse_dt(snap.get("created_at")),
            last_accessed=_parse_dt(snap.get("last_accessed")),
            access_count=snap.get("access_count"),
            scope=str(snap.get("scope") or "personal"),
            project_id=str(snap.get("project_id") or ""),
            status=str(snap.get("status") or "active"),
            source_quote=str(snap.get("source_quote") or ""),
            source_message_id=str(snap.get("source_message_id") or ""),
            origin=str(snap.get("origin") or "legacy"),
            confidence=float(snap.get("confidence") or 0.0),
            valid_from=str(snap.get("valid_from") or ""),
            valid_until=str(snap.get("valid_until") or ""),
            record_id=memory_id)
        if restored is None:
            raise UndoError("That memory could not be restored.")
        return "The memory is back, exactly as it was."
    # Edit undo: only over the exact edited state.
    if current is None:
        raise UndoError(
            "That memory no longer exists, so the edit cannot be "
            "undone. Nothing was changed.")
    if current.content != expected:
        raise UndoError(
            "That memory changed again after the edit, so undo "
            "will not overwrite the newer text. Nothing was changed.")
    restored = await update_memory(
        memory_id, content=str(snap.get("content") or ""),
        importance=snap.get("importance"),
        room=str(snap.get("room") or "default"),
        drawer=str(snap.get("drawer") or "general"),
        scope=str(snap.get("scope") or "personal"),
        project_id=str(snap.get("project_id") or ""),
        kind=str(snap.get("kind") or "semantic"),
        chat_id=str(snap.get("chat_id") or ""),
        status=str(snap.get("status") or "active"),
        valid_from=str(snap.get("valid_from") or ""),
        valid_until=str(snap.get("valid_until") or ""),
        origin=str(snap.get("origin") or "legacy"),
        source_quote=str(snap.get("source_quote") or ""),
        source_message_id=str(snap.get("source_message_id") or ""),
        confidence=float(snap.get("confidence") or 0.0))
    if restored is None:
        raise UndoError("That memory could not be restored.")
    return "The memory is back to how it was before the edit."


async def _restore_uploaded_file(db: AsyncSession, user_id: str,
                                 payload: dict[str, Any]) -> str:
    """G2: bring a deleted upload back — same id, original bytes,
    extracted text re-indexed for search. Links (project/notebook/
    chat attachments) removed at delete are not recreated."""
    import base64

    from .config import settings
    from .models import UploadedFile

    snap = payload.get("file") or {}
    file_id = str(snap.get("id") or "")
    if not file_id:
        raise UndoError("That undo entry is damaged, so Sangam "
                        "cannot undo it. Nothing changed.")
    if await db.get(UploadedFile, file_id) is not None:
        raise UndoError(
            "A file with that identity exists again, so undo will "
            "not overwrite it. Nothing was changed.")
    stored_name = Path(str(snap.get("stored_name") or "")).name
    encoded = snap.get("original_b64")
    stored_path = ""
    if encoded:
        try:
            original = base64.b64decode(str(encoded), validate=True)
        except (ValueError, TypeError):
            raise UndoError(
                "That undo entry is damaged, so Sangam cannot "
                "undo it. Nothing changed.") from None
        if not stored_name:
            stored_name = f"{file_id}_{snap.get('filename') or 'file'}"
        target = settings.UPLOAD_DIR / stored_name
        try:
            await asyncio.to_thread(
                settings.UPLOAD_DIR.mkdir, parents=True, exist_ok=True)
            await asyncio.to_thread(target.write_bytes, original)
        except OSError:
            raise UndoError(
                "The file could not be written back to storage. "
                "Nothing was changed; you can try again.") from None
        stored_path = str(target)
    record = UploadedFile(
        id=file_id, owner_id=user_id,
        filename=str(snap.get("filename") or "(unnamed file)")[:255],
        stored_path=stored_path,
        extension=str(snap.get("extension") or "")[:16],
        size_bytes=int(snap.get("size_bytes") or 0),
        extracted_text=snap.get("extracted_text"),
        deletion_pending=False)
    created = _parse_dt(snap.get("created_at"))
    if created is not None:
        record.created_at = created
    db.add(record)
    await db.flush()
    note = ""
    if record.extracted_text:
        from .rag import index_document

        chunks = await asyncio.to_thread(
            index_document, file_id, record.extracted_text,
            record.filename)
        if chunks == -1:
            note = (" Search preparation did not finish, so search "
                    "may not find its text yet; refresh it from "
                    "Files → How files are prepared for search.")
    return (f"“{record.filename}” is back in Files. Project and "
            f"notebook links were not restored.{note}")


async def _restore_run_trigger(db: AsyncSession, user_id: str,
                               payload: dict[str, Any]) -> str:
    from .run_guardrail_models import RunTrigger

    snap = payload.get("trigger") or {}
    row_id = str(snap.get("id") or "")
    if not row_id:
        raise UndoError("That journal entry has no trigger to restore.")
    existing = await db.get(RunTrigger, row_id)
    if existing is not None:
        raise UndoError(
            "A trigger with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    row = RunTrigger(
        id=row_id, user_id=user_id,
        name=str(snap.get("name") or "Untitled trigger")[:200],
        kind=str(snap.get("kind") or "cron")[:32],
        target_kind=str(snap.get("target_kind") or "automation")[:32],
        target_id=snap.get("target_id"),
        config_json=json.dumps(_drop_redacted(snap.get("config") or {})),
        cron_expr=snap.get("cron_expr"),
        # Quarantine: restored OFF, no webhook secret, no schedule.
        enabled=False, webhook_token_hash=None,
        concurrency_policy=str(snap.get("concurrency_policy") or "skip")[:32],
        catchup_policy=str(snap.get("catchup_policy") or "skip")[:32],
        last_fired_at=None, next_fire_at=None)
    db.add(row)
    await db.flush()
    note = (" Its old secret web address stays dead — edit it to "
            "make a new secret before switching it on."
            if snap.get("was_protected") else "")
    return (f"Trigger '{row.name}' is back, switched off. "
            f"Review it, then turn it on when ready.{note}")


async def _restore_automation_integration(db: AsyncSession, user_id: str,
                                          payload: dict[str, Any]) -> str:
    from .automation_integration_models import AutomationIntegration

    snap = payload.get("integration") or {}
    row_id = str(snap.get("id") or "")
    if not row_id:
        raise UndoError("That journal entry has no connection to restore.")
    existing = await db.get(AutomationIntegration, row_id)
    if existing is not None:
        raise UndoError(
            "A connection with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    row = AutomationIntegration(
        id=row_id, user_id=user_id,
        type=str(snap.get("type") or "")[:32],
        name=str(snap.get("name") or "Untitled connection")[:200],
        target=str(snap.get("target") or "")[:500],
        # Quarantine: restored OFF with no secret — undo must
        # never revive a sender on the old credential.
        secret_encrypted=None, trigger_id=snap.get("trigger_id"),
        enabled=False)
    db.add(row)
    await db.flush()
    note = (" Paste its secret again before switching it on."
            if snap.get("was_protected") else "")
    return (f"Connection '{row.name}' is back, switched off. "
            f"Its past send attempts were not restored.{note}")


async def _restore_media_job(db: AsyncSession, user_id: str,
                             payload: dict[str, Any]) -> str:
    from .models import MediaJob

    snap = payload.get("job") or {}
    job_id = str(snap.get("id") or "")
    if not job_id:
        raise UndoError("That journal entry has no media job to restore.")
    existing = await db.get(MediaJob, job_id)
    if existing is not None:
        raise UndoError(
            "A media job with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    status = str(snap.get("status") or "failed")
    if status not in ("succeeded", "failed", "cancelled"):
        status = "failed"
    job = MediaJob(
        id=job_id, user_id=user_id,
        kind=str(snap.get("kind") or "")[:32], status=status,
        input_json=json.dumps(_drop_redacted(snap.get("input") or {})),
        result_json=json.dumps(_drop_redacted(snap.get("result") or {})),
        error=snap.get("error"))
    created = _parse_dt(snap.get("created_at"))
    if created is not None:
        job.created_at = created
    updated = _parse_dt(snap.get("updated_at"))
    if updated is not None:
        job.updated_at = updated
    db.add(job)
    await db.flush()
    return "That media job is back in your gallery."



async def _restore_email_draft(db: AsyncSession, user_id: str,
                               payload: dict[str, Any]) -> str:
    """Round P-D: a deleted draft back, same id, conflict-guarded.
    Restoring never sends anything: a sent draft comes back as
    the sent record it was, an unsent one as a draft. A sending
    account or replied-to message deleted since is dropped to
    none rather than resurrecting a dangling link."""
    from .email_models import (  # noqa: PLC0415 — lazy, startup weight
        EmailAccount, EmailDraft, EmailMessageRow)

    snap = payload.get("draft") or {}
    draft_id = str(snap.get("id") or "")
    if not draft_id:
        raise UndoError("That journal entry has no draft to restore.")
    account_id = snap.get("account_id")
    if account_id:
        account = await db.get(EmailAccount, str(account_id))
        if account is None or account.user_id != user_id:
            account_id = None
    reply_id = snap.get("reply_to_message_id")
    if reply_id:
        message = await db.get(EmailMessageRow, str(reply_id))
        if message is None or message.user_id != user_id:
            reply_id = None
    attachments = []
    for att in snap.get("attachments") or []:
        if not isinstance(att, dict):
            continue
        attachments.append({
            "filename": str(att.get("filename") or "attachment"),
            "content_type": str(att.get("content_type")
                                or "application/octet-stream"),
            "size": att.get("size"),
            "content_b64": str(att.get("content") or ""),
        })
    status = str(snap.get("status") or "draft")
    if status not in ("draft", "sent", "failed"):
        status = "draft"
    if payload.get("mode") == "edit":
        # Round Q-C: undoing an edit save puts the previous draft
        # back exactly (attachments included), only over the exact
        # state that save left. A draft since sent/sending is newer
        # work — its fingerprint differs, so undo refuses and
        # nothing is unsent or re-sent.
        existing = await db.get(EmailDraft, draft_id)
        if existing is None or existing.user_id != user_id:
            raise UndoError("That draft is gone, so its previous "
                            "state cannot be put back.")
        expected = str(payload.get("after_fingerprint") or "")
        if expected and state_fingerprint(
                email_draft_snapshot(existing)) != expected:
            raise _changed_since("Draft",
                                 existing.subject or "(no subject)")
        existing.account_id = account_id
        existing.reply_to_message_id = reply_id
        existing.to_json = str(snap.get("to_json") or "[]")
        existing.cc_json = str(snap.get("cc_json") or "[]")
        existing.subject = str(snap.get("subject") or "")[:500]
        existing.body = str(snap.get("body") or "")
        existing.attachments_json = json.dumps(attachments)
        existing.in_reply_to = str(snap.get("in_reply_to") or "")[:500]
        existing.references = str(snap.get("references") or "")
        existing.source = str(snap.get("source") or "manual")[:16]
        # An edit only ever ran on a draft/failed row; never let
        # undo turn it into a sent record.
        existing.status = status if status in ("draft", "failed") \
            else "draft"
        existing.sent_at = None
        existing.send_error = snap.get("send_error") \
            if existing.status == "failed" else None
        await db.flush()
        subject = existing.subject or "(no subject)"
        return (f"Draft '{subject}' is back as it was. "
                "Nothing was sent.")
    if await db.get(EmailDraft, draft_id) is not None:
        raise UndoError(
            "A draft with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    draft = EmailDraft(
        id=draft_id, user_id=user_id, account_id=account_id,
        reply_to_message_id=reply_id,
        to_json=str(snap.get("to_json") or "[]"),
        cc_json=str(snap.get("cc_json") or "[]"),
        subject=str(snap.get("subject") or "")[:500],
        body=str(snap.get("body") or ""),
        attachments_json=json.dumps(attachments),
        in_reply_to=str(snap.get("in_reply_to") or "")[:500],
        references=str(snap.get("references") or ""),
        source=str(snap.get("source") or "manual")[:16],
        status=status,
        sent_at=_parse_dt(snap.get("sent_at")) if status == "sent" else None,
        send_error=snap.get("send_error") if status == "failed" else None)
    created = _parse_dt(snap.get("created_at"))
    if created is not None:
        draft.created_at = created
    db.add(draft)
    await db.flush()
    subject = draft.subject or "(no subject)"
    return (f"Draft '{subject}' is back as it was. "
            "Nothing was sent.")

async def _restore_research_job(db: AsyncSession, user_id: str,
                                payload: dict[str, Any]) -> str:
    """Round T-B: a deleted research job back, same id, whole.

    Restoring never runs anything: a finished job returns
    finished, a planned job returns planned with its reviewed
    plan, and a job deleted mid-run returns stopped (failed, in
    plain words) — never "running" with nothing running and
    never auto-resumed or auto-spending. A notebook deleted
    since drops the link instead of dangling."""
    from .models import Notebook
    from .research.deep_research_models import (
        ResearchJob, ResearchRunLedger)

    snap = payload.get("job") or {}
    job_id = str(snap.get("id") or "")
    if not job_id:
        raise UndoError("That journal entry has no research to restore.")
    if await db.get(ResearchJob, job_id) is not None:
        raise UndoError(
            "Research with that identity exists again, so undo "
            "will not overwrite it. Nothing was changed.")
    notes: list[str] = []
    notebook_id = snap.get("notebook_id")
    if notebook_id:
        notebook = await db.get(Notebook, str(notebook_id))
        if notebook is None or notebook.user_id != user_id:
            notebook_id = None
            notes.append(
                "Its notebook is gone, so it came back on its own, "
                "not inside a notebook.")
    status = str(snap.get("status") or "planned")
    error = snap.get("error")
    if status not in ("planned", "done", "failed", "cancelled"):
        # Deleted while it was running (or an unknown legacy
        # state): nothing is running now, so say so honestly.
        status = "failed"
        error = ("This research was stopped when it was deleted, "
                 "so it did not finish. Run it again when you "
                 "are ready.")
        notes.append(
            "It was stopped when it was deleted, so it came back "
            "as not finished — run it again when you are ready.")

    def _int(value: Any, fallback: int, low: int, high: int) -> int:
        try:
            return min(max(low, int(value)), high)
        except (TypeError, ValueError):
            return fallback

    job = ResearchJob(
        id=job_id, user_id=user_id, notebook_id=notebook_id,
        question=str(snap.get("question") or "")[:2000],
        breadth=_int(snap.get("breadth"), 4, 1, 8),
        depth=_int(snap.get("depth"), 2, 1, 4),
        word_budget=_int(snap.get("word_budget"), 2000, 100, 20000),
        depth_mode=str(snap.get("depth_mode") or "balanced")[:16],
        domains_json=str(snap.get("domains_json") or "[]"),
        status=status,
        plan_json=str(snap.get("plan_json") or "[]"),
        queries_json=str(snap.get("queries_json") or "[]"),
        sources_json=str(snap.get("sources_json") or "[]"),
        learnings_json=str(snap.get("learnings_json") or "[]"),
        report_md=snap.get("report_md"),
        citations_json=str(snap.get("citations_json") or "[]"),
        evidence_json=str(snap.get("evidence_json") or "[]"),
        error=error)
    created = _parse_dt(snap.get("created_at"))
    if created is not None:
        job.created_at = created
    updated = _parse_dt(snap.get("updated_at"))
    if updated is not None:
        job.updated_at = updated
    db.add(job)
    ledger_snap = snap.get("ledger")
    if isinstance(ledger_snap, dict):
        existing = await db.get(ResearchRunLedger, job_id)
        if existing is not None and existing.user_id != user_id:
            raise UndoError(
                "That research record clashes with another "
                "account's, so undo will not overwrite it. "
                "Nothing was changed.")
        if existing is not None:
            await db.delete(existing)
            await db.flush()
        ledger = ResearchRunLedger(
            job_id=job_id, user_id=user_id,
            mode=str(ledger_snap.get("mode") or "standard")[:16],
            planner=str(ledger_snap.get("planner") or "template")[:16],
            sub_questions_json=str(
                ledger_snap.get("sub_questions_json") or "[]"),
            sections_json=str(ledger_snap.get("sections_json") or "[]"),
            cost_json=str(ledger_snap.get("cost_json") or "{}"),
            filter_json=str(ledger_snap.get("filter_json") or "{}"),
            claims_json=str(ledger_snap.get("claims_json") or "[]"),
            deep_tree_json=str(ledger_snap.get("deep_tree_json") or "[]"),
            resume_json=str(ledger_snap.get("resume_json") or "{}"))
        ledger_updated = _parse_dt(ledger_snap.get("updated_at"))
        if ledger_updated is not None:
            ledger.updated_at = ledger_updated
        db.add(ledger)
    await db.flush()
    question = job.question.strip()
    if len(question) > 80:
        question = question[:79].rstrip() + "…"
    message = (f"Research '{question}' is back as it was. "
               "It will not run again on its own — nothing was "
               "searched or spent.")
    if notes:
        message += " " + " ".join(notes)
    return message


_RESTORERS = {
    "setting_restore": _restore_setting,
    "note_delete": _delete_note,
    "note_restore": _restore_note,
    "artifact_delete": _delete_artifact,
    "artifact_restore": _restore_artifact,
    "workflow_delete": _delete_workflow,
    "workflow_restore": _restore_workflow,
    "automation_restore": _restore_automation,
    "file_restore": _restore_file,
    "calendar_delete": _delete_calendar,
    "calendar_restore": _restore_calendar,
    "automation_delete": _delete_automation,
    "life_delete": _delete_life,
    "life_restore": _restore_life,
    "task_delete": _delete_task,
    "task_restore": _restore_task,
    "goal_delete": _delete_goal,
    "goal_restore": _restore_goal,
    "project_delete": _delete_project,
    "telling_restore": _restore_telling,  # P50-JARVIS
    "night_requeue": _requeue_night,  # P50-JARVIS
    "agent_restore": _restore_agent,  # FIX23-E2E
    "chat_restore": _restore_chat,  # FIX23-E2E
    "notebook_restore": _restore_notebook,  # FIX24-E2E
    "prompt_restore": _restore_prompt,  # FIX24-E2E
    "project_restore": _restore_project,  # FIX24-E2E
    "memory_restore": _restore_memory,  # SAFE-0 Batch 2
    "uploaded_file_restore": _restore_uploaded_file,  # G2
    "notebook_note_restore": _restore_notebook_note,  # H3
    "notebook_source_restore": _restore_notebook_source,  # H3
    "run_trigger_restore": _restore_run_trigger,  # H4
    "automation_integration_restore": _restore_automation_integration,
    "media_job_restore": _restore_media_job,  # H4
    "habit_restore": _restore_habit,  # RJ-F
    "email_draft_restore": _restore_email_draft,  # Round P-D
    "research_job_restore": _restore_research_job,  # Round T-B
    "folder_grant_restore": _restore_folder_grant,  # RZ-A
}


async def undo_entry(db: AsyncSession, user_id: str,
                     entry_id: str | None = None, *,
                     via: str = "api") -> dict[str, Any]:
    """Undo one entry (or the newest pending one). Exactly once.

    Raises UndoError with plain words for: nothing to undo, not
    yours / not found, already undone, or a restore that cannot
    run (entry returns to pending for a later retry).
    """
    await _recover_stuck_undoing(db, user_id)
    if entry_id:
        entry = await db.get(UndoJournalEntry, entry_id)
        if entry is None or entry.user_id != user_id:
            raise UndoError("That undo entry was not found. It may "
                            "be too old, or it belongs to another "
                            "account.")
    else:
        entry = (await db.execute(
            select(UndoJournalEntry)
            .where(UndoJournalEntry.user_id == user_id,
                   UndoJournalEntry.status == "pending")
            .order_by(desc(UndoJournalEntry.created_at),
                      desc(UndoJournalEntry.id)).limit(1))
        ).scalar_one_or_none()
        if entry is None:
            raise UndoError("There is nothing to undo.")
    # Capture plain values before any commit expires the row.
    entry_id = entry.id
    label = entry.label
    action = entry.action
    inverse_kind = entry.inverse_kind
    payload_json = entry.payload_json
    if entry.status == "undone":
        raise UndoError(f"'{label}' was already undone. "
                        "Undo works once, so nothing changed.")
    # The exactly-once claim: only the caller that flips
    # pending -> undoing may restore.
    claimed = await db.execute(
        update(UndoJournalEntry)
        .where(UndoJournalEntry.id == entry_id,
               UndoJournalEntry.user_id == user_id,
               UndoJournalEntry.status == "pending")
        .values(status="undoing", updated_at=_now()))
    if claimed.rowcount != 1:
        await db.rollback()
        raise UndoError(f"'{label}' is already being undone, "
                        "so nothing changed.")
    await db.commit()
    try:
        try:
            payload = json.loads(payload_json or "{}")
        except (ValueError, RecursionError):
            # FIX20-BACKEND: a damaged journal row surfaced the
            # raw JSON parser message to the person.
            raise UndoError(
                "That undo entry is damaged, so Sangam cannot "
                "undo it. Nothing changed.") from None
        if not isinstance(payload, dict):
            payload = {}
        restorer = _RESTORERS.get(inverse_kind)
        if restorer is None:
            raise UndoError("That kind of action cannot be undone "
                            "from the journal.")
        message = await restorer(db, user_id, payload)
        fresh = await db.get(UndoJournalEntry, entry_id)
        if fresh is not None:
            fresh.status = "undone"
            fresh.updated_at = _now()
            fresh.undone_at = _now()
            fresh.undone_via = via[:16]
            fresh.error = ""
        await db.commit()
    except UndoError as exc:
        await db.rollback()
        fresh = await db.get(UndoJournalEntry, entry_id)
        if fresh is not None and fresh.status == "undoing":
            fresh.status = "pending"
            fresh.updated_at = _now()
            from .agent_runtime.approval import _scrub_preview_text

            fresh.error = _scrub_preview_text(str(exc))[:500]
            await db.commit()
        raise
    except Exception as exc:  # noqa: BLE001 — plain words, retryable
        await db.rollback()
        fresh = await db.get(UndoJournalEntry, entry_id)
        if fresh is not None and fresh.status == "undoing":
            fresh.status = "pending"
            fresh.updated_at = _now()
            from .agent_runtime.approval import _scrub_preview_text

            # FIX20-BACKEND: raw exception text (paths, SQL,
            # provider detail) reached the person and the stored
            # error. Keep the scrubbed detail out of both; the
            # entry stays pending for a retry either way.
            fresh.error = _scrub_preview_text(
                "Undo failed inside Sangam.")[:500]
            await db.commit()
        raise UndoError(
            "Undo failed inside Sangam. Nothing was marked "
            "undone; you can try again.") from exc
    result = {"ok": True, "id": entry_id, "label": label,
              "action": action, "message": message}
    if inverse_kind == "setting_restore":
        # Callers apply the same live side effects as saving in
        # Settings, and tell the frontend to repaint / re-select.
        result["setting_key"] = str(payload.get("key") or "")
        result["setting_value"] = payload.get("previous")
    return result


async def apply_restored_setting_effects(user_id: str,
                                         key: str) -> None:
    """Live side effects after a setting undo (LAN gate, indexes).

    Best-effort, exactly like set_setting: the stored value stands
    even if a side effect fails.
    """
    if not key:
        return
    try:
        from .database import AsyncSessionLocal
        from .models import UserPreference
        from .settings_blob import apply_settings_side_effects, parse_settings_blob

        async with AsyncSessionLocal() as db:
            pref = await db.get(UserPreference, user_id)
            blob = parse_settings_blob(
                pref.settings_json if pref else None)
        await apply_settings_side_effects(blob, {key})
    except Exception:  # noqa: BLE001 — stored value stands
        pass
