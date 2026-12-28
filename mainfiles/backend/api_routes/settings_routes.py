"""
api_routes/settings_routes.py — typed user settings (Phase 2 studio shell).

Generic key-value settings backed by user_preferences.settings_json.
The frontend's settings_schema.js is the source of truth for keys/defaults.

Upgrade path (SG-0171, 2026-12-05): stored blobs are versioned by the
``settingsVersion`` key inside the blob (absent = version 0, written
before versioning existed). GET migrates a legacy blob on read via
``backend.schema_migration.migrate_settings`` and persists the migrated
form — a one-time upgrade write derived from the user's own values.
PUT validates every known key against the schema and rejects invalid
config with 422 (nothing stored); unknown keys are dropped as migration
and reported, so old clients sending retired keys are not bricked.
A blob whose version is newer than this build, or whose version marker
is not an integer, cannot be migrated: GET serves schema defaults and
leaves the stored blob untouched rather than guessing or destroying it.
"""
import hashlib
import json

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from backend.conditional_json import conditional_body, conditional_json, presented_etags
from ..database import get_db
from ..models import UserPreference
from ..schema_migration import (
    INTERNAL_SETTINGS_KEYS,
    migrate_settings,
    validate_settings,
)
from .common import router


class SettingsIn(BaseModel):
    settings: dict
    # SB-03 stale-window CAS: the revision the client based this
    # save on (from GET/PUT ``revision`` or the ETag). Optional for
    # older clients — omission keeps the legacy save, with the
    # omission-carry law below still protecting safety keys. When
    # presented and stale, the save conflicts (409) and nothing is
    # stored, instead of a stale window silently reverting newer
    # settings. ``If-Match`` carries the same value as a header.
    base_revision: str | None = None


def settings_revision(raw: str | None) -> str:
    """Revision of the stored blob: hash of its exact bytes."""
    return hashlib.sha256((raw or "").encode()).hexdigest()[:32]


def _presented_revision(request, payload) -> str | None:
    presented = getattr(payload, "base_revision", None)
    if not presented and request is not None:
        presented = (request.headers.get("if-match")
                     or request.headers.get("x-sangam-if-match"))
    if not isinstance(presented, str) or not presented.strip():
        return None
    return presented.strip().removeprefix("W/").strip('"')


@router.get("/user/settings")
async def get_user_settings(db: AsyncSession = Depends(get_db),  # noqa: PLR0911 — one return per blob state
                            user=Depends(get_current_user),
                            request: Request = None):
    """Return the user's settings blob, migrated to the current version.

    An empty dict when unset; a corrupt (non-JSON) blob also returns an
    empty dict, as before — it is unrecoverable, not migrated. The
    response carries the additive ``migrated`` flag and ``migration``
    report; the frontend reads only ``settings``.
    """
    # FIX22-SPEED: fingerprint the raw blob first. The 30 s sync
    # poll used to parse + migrate + canonical-serialise the whole
    # blob (up to the 100 KB cap, custom CSS included) just to earn
    # its 304; the payload is a pure function of the raw blob, so
    # its hash is a strong validator and an unchanged poll now
    # answers 304 before any of that work. A migration response
    # keeps the pre-migration blob's validator, so the next poll
    # (stored blob now migrated) still gets one full body with
    # migrated=False before settling into 304s.
    raw = await db.scalar(select(UserPreference.settings_json).where(
        UserPreference.user_id == user.id))
    revision = settings_revision(raw)
    etag = '"' + revision + '"'
    if request is not None and etag in presented_etags(request):
        return conditional_body(request, b"", etag=etag)
    if not raw:
        return conditional_json(request, {"settings": {}, "migrated": False,
                                     "migration": None,
                                     "revision": revision}, etag=etag)
    try:
        stored = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return conditional_json(request, {"settings": {}, "migrated": False,
                                     "migration": None,
                                     "revision": revision}, etag=etag)
    if not isinstance(stored, dict):
        return conditional_json(request, {"settings": {}, "migrated": False,
                                     "migration": None,
                                     "revision": revision}, etag=etag)
    try:
        migrated, report = migrate_settings(stored)
    except ValueError as exc:
        # Unmigratable (e.g. a future version): serve defaults and leave
        # the stored blob untouched — never guess, never destroy.
        return conditional_json(
            request, {"settings": {}, "migrated": False,
                      "migration": {"error": str(exc)},
                      "revision": revision}, etag=etag)
    if report["changed"]:
        # P32-PERF/STRESS: this GET is a writer (one-time migration),
        # so it takes the same per-user write lock as PUT and every
        # partial writer, and re-reads inside it. Without this, a
        # concurrent PUT landing between the read above and the
        # commit below was silently overwritten by the stale
        # migrated blob (lost update). The common path (blob already
        # current) stays lock-free.
        from backend.settings_blob import settings_write_lock

        async with settings_write_lock(user.id):
            pref = await db.get(UserPreference, user.id)
            if pref is None:
                return conditional_json(
                    request, {"settings": migrated,
                              "migrated": report["changed"],
                              "migration": report,
                              "revision": revision}, etag=etag)
            await db.refresh(pref)
            try:
                fresh = json.loads(pref.settings_json or "{}")
            except (ValueError, TypeError, RecursionError):
                fresh = None
            if isinstance(fresh, dict):
                try:
                    migrated, report = migrate_settings(fresh)
                except ValueError as exc:
                    return conditional_json(
                    request, {"settings": {}, "migrated": False,
                              "migration": {"error": str(exc)},
                              "revision": settings_revision(
                                  pref.settings_json)},
                    etag=etag)
                if report["changed"]:
                    pref.settings_json = json.dumps(migrated)
                    await db.commit()
                    revision = settings_revision(pref.settings_json)
    # P40-PERF: the 30 s settings sync poll revalidates by ETag —
    # an unchanged blob answers 304 instead of the whole settings
    # body on the phone's LAN link.
    return conditional_json(
        request, {"settings": migrated, "migrated": report["changed"],
                  "migration": report, "revision": revision},
        etag=etag)


#: FIX13-SEC: settings a PAT may not change. LAN flags expose the
#: app to the local network (and revive paired devices), custom
#: CSS runs in the owner's browser, engine base URLs repoint
#: speech/graph traffic, and the account system prompt is
#: persistent instruction injection into every chat. A PAT
#: sending the owner's current values back unchanged (a full-blob
#: save) still passes; only a change is refused.
_PAT_SENSITIVE_SETTINGS = frozenset({
    "LAN_ENABLED", "LAN_ALLOW_HTTP", "LAN_REQUIRE_TLS",
    "customCss", "customCssEnabled",
    "voiceEngineBaseUrl", "graphServerBaseUrl",
    "accountSystemPrompt",
    # FIX18-BACKEND: approval-gate strength is session-only — a PAT
    # could empty requireApproval (write_file/run_bash no longer
    # ask) or lower the typed-decision auto-approve threshold,
    # weakening the human gate its own agent runs then pass.
    "requireApproval", "decisionConfidenceThreshold",
    # FIX24-SEC: the settings blob was a side door around
    # session-only surfaces — gatewayAliases repoints the model
    # aliases /gateway/aliases refuses a PAT, routingRules +
    # routingCostCapUsd rewrite spend routing the budgets routes
    # refuse, modelAliases/modelCombos repoint model choice, and
    # the prompt-shaped keys (ragTemplate, followUpPrompt,
    # autocompletePrompt, titleTagsPrompt) are persistent
    # instruction injection like accountSystemPrompt. The
    # capability manifest's sensitive list (privacy/approval/
    # spend/indexing) is mirrored for the same reason: a PAT
    # must not silently turn on geolocation/analytics/memory
    # extraction, weaken memory review, enable web search or
    # mail/file indexing, or raise agentMaxSteps/defaultMaxTokens.
    "gatewayAliases", "modelAliases", "modelCombos",
    "routingRules", "routingCostCapUsd",
    "ragTemplate", "followUpPrompt", "autocompletePrompt",
    "titleTagsPrompt",
    "geolocationEnabled", "analyticsOptIn", "homeLocation",
    "memoryAutoExtract", "memoryReviewBeforeUse",
    "newChatUsesSavedMemory", "webSearchEnabled",
    "webSearchProvider", "browserVoiceInput",
    "agentMaxSteps", "defaultMaxTokens",
    "filesFastSearch", "emailFastSearch",
    # FIX27-SEC: the backend-owned internal keys ride this same
    # blob and migrate_settings carries them verbatim, so a PAT
    # PUT could rewrite telling prefs (silence Jarvis — the
    # FIX26 session-only route), night caps (raise its own
    # overnight spend — the /night/settings precedent), and the
    # declarative inletFilters/messageActions (/ext is
    # session-only for exactly this), plus the wordlist and
    # teaching profile. Internal keys are never the client's to
    # write here; a change is refused and an omission carries
    # the stored value, like every key above. Model choice is
    # spend routing (modelAliases precedent) and userVariables/
    # folderDefaults are substituted into the owner's prompts
    # (prompt-shaped precedent).
    "telling", "night", "scheduled_runs", "inletFilters", "messageActions",
    "userWordlist", "teaching_profile",
    "defaultModel", "systemModel", "defaultImageModel",
    "userVariables", "folderDefaults",
    # FIX28-SEC: pixelRagEnabled turns on document-image
    # indexing (the webSearchEnabled privacy twin), and
    # voiceAutoSpeak/voiceAutoSend/browserVoiceOutput make
    # Jarvis speak aloud / auto-send voice transcripts — the
    # telling spoken-rules and send precedents. A PAT could
    # flip all four in the blob.
    "pixelRagEnabled", "voiceAutoSpeak", "voiceAutoSend",
    "browserVoiceOutput",
    # FIX29-SEC: customQuickActions are prompt templates the
    # owner clicks into the composer (the prompt-shaped
    # precedent), announcementBanner(+Type) plants plain text at
    # the top of Sangam (a phishing surface), labelOverrides
    # renames Send/Settings in the owner's UI, and
    # customShortcuts rebinds regenerate/export/web-search keys
    # onto keys the owner presses for something else. A PAT
    # could plant all five in the blob.
    "customQuickActions", "announcementBanner",
    "announcementBannerType", "labelOverrides",
    "customShortcuts",
    # RAS-A: auto web search sends shortened queries out
    # by itself (the webSearchEnabled twin), full-upload
    # mode sends whole files to the model, and context
    # compression / response cache change what is sent
    # and reused — the restore-quarantine consent twins
    # a PAT could flip in the blob.
    "autoWebSearchEnabled", "defaultUploadMode",
    "contextCompression", "responseCache",
    # RAW-A: prompt autocomplete (spends the system model on
    # typed drafts), auto-copy (clipboard overwrite), render-
    # user-markdown (link/image rendering) and insert-
    # follow-up (plants generated text in the composer)
    # are the restore-quarantined consent switches a
    # paired phone/PAT could still flip in the blob.
    "promptAutocomplete", "autoCopyResponse",
    "renderUserMarkdown", "insertFollowUpToInput",
    # RAX-A: composerSendKey rebinds Send (the
    # customShortcuts twin — Enter vs modifier decides
    # accidental sends), composerPlaceholder plants plain
    # text in the composer (the announcementBanner twin),
    # and chatBackgroundImage plants an external image
    # address the owner's browser fetches. A paired phone
    # or PAT could flip all three in the blob.
    "composerSendKey", "composerPlaceholder",
    "chatBackgroundImage",
    # RAY-A: webSearchMaxResults/responseCacheTtlMinutes
    # are restore-quarantined spend/retention caps a paired
    # phone/PAT could still raise in the blob,
    # customThemeTokens/savedThemes/surfaceTweaks plant
    # CSS-variable values in the owner's browser (the
    # customCss twin), and retrievalTopK/
    # retrievalRerankerTopK send more passages to the
    # model. A paired phone or PAT could flip all seven.
    "webSearchMaxResults", "responseCacheTtlMinutes",
    "customThemeTokens", "savedThemes", "surfaceTweaks",
    "retrievalTopK", "retrievalRerankerTopK",
    # RAZ-A: chunkSize/chunkOverlap/chunkSeparator raise
    # how much retrieved text is sent to the model,
    # retrievalFullTextThreshold sends whole documents
    # instead of passages (the retrievalTopK twin), and
    # imageMaxWidth is restore-quarantined detail/spend
    # authority a paired phone/PAT could still raise in
    # the blob. Retrieval weight/hybrid/threshold tuning
    # stays ordinary.
    "chunkSize", "chunkOverlap", "chunkSeparator",
    "retrievalFullTextThreshold", "imageMaxWidth",
    # RBA-A: profileBio is substituted into the account
    # system prompt every turn (the accountSystemPrompt
    # twin), defaultMode picks the spend mode for every
    # new chat, chunkMode separator activates the
    # chunkSeparator text, and a lowered
    # pasteLargeTextThreshold turns ordinary pastes into
    # file attachments sent to the model. A paired phone
    # or PAT could flip all four in the blob.
    # pasteLargeTextAsFile/displayName stay ordinary.
    "profileBio", "defaultMode", "chunkMode",
    "pasteLargeTextThreshold",
})


@router.put("/user/settings")
async def put_user_settings(payload: SettingsIn, request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    from backend.settings_blob import settings_write_lock

    async with settings_write_lock(user.id):
        """Replace the user's settings blob (validated server-side).

        Known keys with invalid values (wrong type, out-of-range number,
        unknown select option, bad multiselect) are rejected with 422 and
        nothing is stored. Unknown keys are dropped as migration and
        reported; the stored blob is always stamped with the current
        settings version.
        """
        if not isinstance(payload.settings, dict):
            raise HTTPException(status_code=422, detail="settings must be an object")
        # Cap size to avoid abuse
        blob = json.dumps(payload.settings)
        if len(blob) > 100_000:
            raise HTTPException(status_code=422, detail="settings too large")
        errors = validate_settings(payload.settings)
        if errors:
            raise HTTPException(
                status_code=422,
                detail=(f"Invalid settings for: {', '.join(errors)} — "
                        "those values are not allowed, so nothing was saved. "
                        "Pick a value from the list in Settings and try again."),
            )
        pref = await db.get(UserPreference, user.id)
        # SB-03 CAS: an explicitly presented stale revision means
        # this save was based on settings that have since changed.
        # Refuse plainly and store nothing; the client reloads and
        # re-applies. No presented revision = legacy save (below).
        presented = _presented_revision(request, payload)
        current_revision = settings_revision(
            pref.settings_json if pref is not None else None)
        if presented is not None and presented != current_revision:
            raise HTTPException(
                status_code=409,
                detail="Your settings changed in another window, "
                       "so this save was not applied. Reload "
                       "Settings to see the newest values, then "
                       "make your change again.")
        # P9-STRESS: the frontend sends schema keys only; backend-owned
        # internal keys already stored must survive a settings save.
        merged = dict(payload.settings)
        stored = {}
        if pref is not None and pref.settings_json:
            try:
                stored = json.loads(pref.settings_json)
            except (ValueError, TypeError, RecursionError):
                stored = {}
            if not isinstance(stored, dict):
                stored = {}
            if isinstance(stored, dict):
                for key in INTERNAL_SETTINGS_KEYS:
                    if key in stored and key not in merged:
                        merged[key] = stored[key]
                # SB-01 stale-window law: omitting a safety key in
                # a full-blob save must not silently reset/reactivate
                # it, whoever the caller is. An explicit value is
                # still the owner's choice; absence carries stored.
                for key in _PAT_SENSITIVE_SETTINGS:
                    if key in stored and key not in merged:
                        merged[key] = stored[key]
        from ..account_security import request_is_pat

        # SB-03: a paired phone may change ordinary settings
        # (theme, language) but not settings authority — the same
        # sensitive keys a PAT may not change, judged by which
        # values actually change. The owner session is unaffected.
        is_paired = getattr(getattr(request, "state", None),
                            "auth_kind", None) == "paired_device"
        if is_paired or request_is_pat(request):
            from ..schema_migration import SETTINGS_TABLE

            def _current(key):
                if key in stored:
                    return stored[key]
                return SETTINGS_TABLE.get(key, {}).get("default")

            changed = sorted(
                key for key in _PAT_SENSITIVE_SETTINGS
                if key in merged and merged[key] != _current(key))
            if changed:
                who = "A paired phone" if is_paired else "An API token"
                raise HTTPException(
                    status_code=403,
                    detail=f"{who} cannot change these "
                           f"settings: {', '.join(changed)}. The "
                           "owner must change them in a signed-in "
                           "session.")
            # Omitting a sensitive key in a full-blob save must not
            # silently reset it either — carry the stored value.
            for key in _PAT_SENSITIVE_SETTINGS:
                if key in stored and key not in merged:
                    merged[key] = stored[key]
        migrated, report = migrate_settings(merged)
        if pref is None:
            pref = UserPreference(user_id=user.id)
            db.add(pref)
        pref.settings_json = json.dumps(migrated)
        await db.commit()
        # P47: LAN/fast-search live side effects are shared with the
        # agent set_setting tool (settings_blob.apply_settings_side_effects)
        # so both paths apply exactly the same thing.
        from backend.settings_blob import apply_settings_side_effects

        fast_search = await apply_settings_side_effects(
            migrated, set(payload.settings))
        return {"ok": True, "migrated": report["changed"],
                "migration": report, "fast_search": fast_search,
                "revision": settings_revision(pref.settings_json)}
