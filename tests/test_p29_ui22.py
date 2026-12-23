"""P29-UI22 round-22 pins: unseen states tell the truth.

Surfaces rounds 16-21 had not carried: first-run setup, profile /
retrieval tuning, personalization, eval suites, and the quality
loop. Classes: fake-empty loads whose Save wipes real data, fake
success after an unchecked fetch, duplicate submits that spend or
create twice, silent whitespace returns, validation that never
marks/focuses, typed words overwritten, and focus dropped on
re-render. Behaviour is proven by the Chromium probe in the batch
record; these pins stop regression. All touched modules are lazy,
so the first-load budget is untouched.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_setup_key_and_ollama_fire_once_and_never_lose_typed_words():
    s = _read("js/features/setup/setup.js")
    # Double-clicking Test key & save tested + saved twice; Check
    # Ollama likewise. Both buttons (and Back) disable in flight.
    assert "saveBtn.disabled = true" in s
    assert "ollamaBtn.disabled = true" in s
    # Empty / rejected key was status words only, field unmarked.
    assert "markInvalid(keyInput)" in s
    assert "Paste a key first." in s
    # The first-prompt button overwrote a typed composer draft.
    assert "Your typed message is still there" in s
    # The 80-char name cap was silent (slice on save).
    assert 'id="setupName"' in s and 'maxlength="80"' in s
    # Step changes dropped keyboard focus to <body>.
    assert "focusStepStart" in s


def test_profile_load_failure_cannot_wipe_and_tuning_is_honest():
    s = _read("js/features/settings/preferences_section.js")
    # A failed profile load rendered blank fields; Save then wrote
    # the blanks over the real profile.
    assert "data-profile-retry" in s
    assert "nothing was changed" in s
    # Avatar upload/remove re-rendered the section, losing unsaved
    # name/bio edits and focus; the file input never reset, so
    # re-picking the same file after a failure did nothing.
    assert "preserveProfileEdits" in s
    assert "e.target.value = ''" in s
    # Tuning saved NaN / out-of-range numbers and toasted success
    # even when setSetting refused the value.
    assert "markInvalid(input)" in s
    assert "if (!setSetting(key, value))" in s
    assert "markInvalid(queryInput)" in s


def test_personalization_load_failure_cannot_wipe_and_import_asks():
    s = _read("js/features/settings/personalization_section.js")
    # Same fake-empty wipe as profile, for every personalization
    # field; a failed search-provider load also reset the choice
    # to Automatic on the next Save.
    assert "data-p-retry" in s
    assert "Web search choices live in Settings" in s  # P51B89-C: search moved to Research & Web (dedup), no fake-empty reset here
    # Import overwrote settings with no confirmation and the file
    # input never reset.
    assert "Replace my settings" in s and "overwrite yours" in s
    assert "e.target.value = ''" in s
    # Malformed variable/folder lines vanished silently on save.
    assert "could not be read" in s
    assert "markInvalid(q('[data-p-vars]'))" in s
    # Preview rendered saved variables, not the typed ones.
    assert "Preview of what you typed" in s
    assert "saveBtn.disabled = true" in s


def test_eval_suites_spend_once_and_mark_fields():
    s = _read("js/features/runs/evalsuites.js")
    # Run suite double-submit ran every model twice at user cost;
    # create/case/draft/evaluate duplicated likewise.
    assert "guardForm(event)" in s
    assert s.count("guardForm(event)") >= 5
    assert "once(btn" in s
    # Whitespace passed `required`; >4 models and a judge without
    # the egress tick were server errors with no marked field.
    assert "markInvalid(form.elements.name)" in s
    assert "markInvalid(form.elements.models)" in s
    assert "markInvalid(form.elements.confirm_judge_egress)" in s
    assert "up to 4" in s
    # Evaluating a proposal with no model typed sent an empty model.
    assert "Type the model to evaluate with first" in s
    # Load failures were dead ends.
    assert "data-eval-retry" in s


def test_quality_loop_never_toasts_fake_success():
    s = _read("js/features/runs/quality.js")
    # Criteria/measurement/collect toasted success after unchecked
    # fetches (a refused save still said "saved", v1).
    assert "jsonOrThrow" in s
    assert s.count("jsonOrThrow(await apiPost") >= 4
    # Whitespace dataset name returned without a word; capability
    # and label errors never marked the field.
    assert "markInvalid(collectForm.elements.name)" in s
    assert "markInvalid(criteriaForm.elements.capability)" in s
    assert "markInvalid(measurementForm.elements.label)" in s
    assert "err.field" in s
    # Removing the last criterion silently did nothing; removing
    # any row dropped focus.
    assert "Keep at least one criterion" in s
    # A slow earlier dataset view could overwrite a newer pick.
    assert "datasetViewSeq" in s
