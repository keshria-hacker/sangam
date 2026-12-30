"""P42-UI35-MOBILE: UI round 35 (Learn/Image/Budgets honesty) +
code-wrap customization + mobile. Static pins in rounds 17-34 style;
behaviour probe-verified in Chromium."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


LEARN = _read("js/features/learn/learn.js")
IMAGE = _read("js/features/image/image.js")
BUDGETS = _read("js/features/settings/budgets.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")


def test_learn_progress_failure_named_not_fake_empty():
    assert "Could not load your learning progress" in LEARN
    assert "data-progress-retry" in LEARN
    # A failed refresh keeps shown progress, labelled.
    assert "may be out of date" in LEARN
    assert "catch { line.textContent = ''; }" not in LEARN


def test_learn_scope_failure_not_cached_as_empty():
    # Failed @-scope load must not cache [] forever (fake-empty).
    assert "state.scopes = [];\n  }\n  return state.scopes;" not in LEARN
    assert "Could not load folders and files" in LEARN
    # A stale mention answer never renders over newer typing.
    assert "mentionQuery(input) !== query" in LEARN


def test_learn_pbl_typed_submissions_survive_rerender():
    assert "pblDrafts" in LEARN
    assert "Your newer milestone words are kept" in LEARN
    # Regenerating a project asks before discarding typed submissions.
    assert "Discard your typed milestone words?" in LEARN


def test_learn_stale_feedback_and_quiz_labelled():
    assert "This feedback is for your earlier answer" in LEARN
    assert "This score is for your earlier answers" in LEARN
    # Empty check is named + focused, never a silent return.
    assert "Write your answer first" in LEARN


def test_learn_sibling_actions_disable_together():
    # PBL submit/review + scenario choices join the study-action set
    # so a second tap cannot spend while one is running.
    assert 'data-submit data-study-action' in LEARN
    assert 'data-review data-study-action' in LEARN
    assert 'data-choice="${escapeHtml(choice.label)}" data-study-action' in LEARN


def test_image_rerun_vary_fire_once():
    assert "detailBusy" in IMAGE
    assert "setDetailBusy(detail, true)" in IMAGE
    assert "setDetailBusy(detail, false)" in IMAGE


def test_image_vary_words_kept_per_image():
    assert "varyDrafts" in IMAGE
    # Validation marks + focuses the blamed field.
    assert "markInvalid(detail.querySelector('#varyPrompt'))" in IMAGE
    assert "markInvalid(detail.querySelector('#varySeed'))" in IMAGE


def test_image_attach_and_gallery_failures_named():
    assert "Could not attach the image" in IMAGE
    assert "gallery list could not be saved" in IMAGE
    assert "Saved gallery could not be read" in IMAGE


def test_budgets_zero_cap_is_a_cap_not_no_cap():
    # 0 means spend nothing; it must never silently become no cap.
    assert "value > 0 ? value : null" not in BUDGETS
    assert "must be 0 or more" in BUDGETS
    assert "warning limit cannot be more than the stopping limit" in BUDGETS


def test_budgets_partial_load_and_retry():
    assert "Promise.allSettled" in BUDGETS
    assert "data-budget-retry" in BUDGETS
    assert "Usage totals could not load" in BUDGETS


def test_budgets_saved_but_refresh_failed_is_honest():
    assert "Budgets saved, but this screen could not refresh" in BUDGETS
    assert "Your newer edits are kept unsaved" in BUDGETS
    # CSV download fires once.
    assert "csvBtn.disabled = true" in BUDGETS


def test_code_lines_wrap_customization():
    assert "key: 'codeLinesWrap'" in SCHEMA
    assert '"codeLinesWrap"' in BACKEND
    # Default (off) writes no rule: exact previous scrolling code.
    assert 'body[data-pref-code-lines-wrap="true"] .code-block pre code{white-space:pre-wrap;overflow-wrap:anywhere;}' in CSS
    assert 'data-pref-code-lines-wrap="false"' not in CSS


def test_mobile_learn_image_budget_targets_44px():
    assert ".learn-mention-item,.learn-quiz-opts label{min-height:44px;}" in CSS
    assert ".image-ops label{min-height:44px;" in CSS
    assert ".model-option{min-height:44px;}" in CSS
