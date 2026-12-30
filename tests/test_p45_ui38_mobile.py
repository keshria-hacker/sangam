"""P45-UI38: UI round 38 (Library/Files/Code unseen states) +
files default-sort customization + mobile floors.
Static pins in rounds 17-37 style; behaviour probe-verified."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


LIB = _read("js/features/library/library.js")
FILES = _read("js/features/knowledge/files.js")
CODE = _read("js/features/code-agent/code-agent.js")
CSS = _read("css/style.css")
SCHEMA = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")


def test_library_prompts_refresh_failure_keeps_shown_cards_labelled():
    assert "data-prompt-stale" in LIB
    assert "may be out of date" in LIB
    assert "normalizePrompts" in LIB


def test_library_prompt_cancel_asks_about_unsaved_words():
    assert "confirmDiscardPromptForm" in LIB


def test_library_reference_and_tool_catalog_keep_shown_on_failure():
    assert "data-ref-stale" in LIB
    assert "data-catalog-stale" in LIB
    assert "normalizeCatalogueEntries" in LIB
    assert "normalizeToolCatalog" in LIB


def test_files_failed_browse_keeps_shown_files_labelled():
    # browse() wiped the list before loading: a failed search/sort
    # read as "no files" and the shown files were gone.
    assert "list.replaceChildren();\n    return showFiles();" not in FILES
    assert "showing the files below" in FILES


def test_files_malformed_rows_do_not_crash_or_read_undefined():
    assert "Array.isArray(data.files)" in FILES
    assert "Array.isArray(projects)" in FILES
    assert "(unnamed file)" in FILES
    assert "Number(file.size_bytes) || 0" in FILES


def test_code_files_and_workspace_keep_shown_on_failure():
    assert "fileTree.replaceChildren();\n    try {" not in CODE
    assert "wsTree.replaceChildren();\n    try {" not in CODE
    assert "may be out of date" in CODE
    assert "Array.isArray(data.entries)" in CODE


def test_code_debt_ledger_honest_counts_and_resolve_keeps_typed_task():
    assert "debtList.replaceChildren();\n    try {" not in CODE
    assert "Number(data.count)" in CODE
    assert "Discard the task you typed?" in CODE


def test_code_model_help_and_git_buttons_cannot_double_spend():
    assert "setLspBusy" in CODE
    assert "commitBtn.disabled = true" in CODE
    assert "prBtn.disabled = true" in CODE


def test_code_human_editor_siblings_cannot_race():
    assert "setHumanBusy" in CODE


def test_files_default_sort_customization():
    assert "key: 'filesDefaultSort'" in SCHEMA
    assert '"filesDefaultSort"' in BACKEND
    assert "filesDefaultSort" in CORE
    assert "getSetting('filesDefaultSort')" in FILES


def test_mobile_library_files_code_targets_44px():
    assert ".btn-primary.btn-sm,.btn-secondary.btn-sm,.btn-danger.btn-sm,.btn{min-height:44px" in CSS  # P51B89-C: .btn joined
    assert ".files-workspace :is(select,input:not([type=\"checkbox\"])){min-height:44px" in CSS
    assert ".code-agent .ca-tdd,.code-agent .ca-lifecycle{min-height:44px" in CSS
    assert ".files-workspace summary{min-height:44px" in CSS


def test_files_stale_rows_frozen_while_new_view_loads():
    # P45-SEAM regression: browse() keeps the shown files until
    # the new view loads (above), but the stale rows stayed
    # interactive — expanding one during a scope/search reload
    # acted on the old row and the swap silently discarded it
    # (smoke: summary press closed the stale row, the fresh
    # collapsed row then hid "Remove from project" for 30 s).
    # The list is inert for exactly the in-flight load and
    # released in the same finally that clears aria-busy, so a
    # failed load leaves the labelled stale list usable.
    assert "list.inert = true;" in FILES
    assert "list.inert = false;" in FILES
    busy = FILES.index("list.setAttribute('aria-busy', 'true');")
    assert busy < FILES.index("list.inert = true;") < FILES.index(
        "await (await apiFetch(`/files?${params}`")
    assert FILES.index("list.removeAttribute('aria-busy');") < \
        FILES.index("list.inert = false;")
    # Stale rows are also dimmed while loading (aria-busy rule),
    # so the old view is never mistaken for the one just asked for.
    assert '.files-workspace ul[aria-busy="true"]{opacity:.85;}' in SURFACES


def test_files_load_restores_stranded_keyboard_focus():
    # P45-SEAM2 regression: the inert freeze above dropped
    # keyboard focus to <body> with no restore, and the pager
    # hand-off focused the first row while the list was still
    # inert (focus() there is a no-op) — tabs verify_files_recovery
    # died on the unfocused keyset-third.txt summary. Focus
    # stranded by a load is recorded before inert/disabling and
    # restored after inert is released in the finally, only when
    # the user has not moved focus elsewhere during the load.
    assert "item.dataset.fileId = String(file.id);" in FILES
    assert "strandedRowFocusId" in FILES
    assert "strandedPagerFocus" in FILES
    # Capture happens before the list goes inert.
    assert FILES.index("list.contains(activeAtStart)") < \
        FILES.index("list.inert = true;")
    # The restore is applied after inert is released, never
    # inside the still-inert list.
    assert FILES.index("list.inert = false;") < \
        FILES.index("focusAfterLoad.focus();")
    # Same-file row is re-found by identity in the fresh list;
    # failure restores to the labelled stale row / Retry.
    assert 'li[data-file-id="${CSS.escape(strandedRowFocusId)}"] summary' in FILES
    assert "focusAfterLoad = fileRetry;" in FILES
    # No focus steal when the user moved focus during the load:
    # restores are judged from the settle-time active element.
    assert "active === document.body" in FILES
