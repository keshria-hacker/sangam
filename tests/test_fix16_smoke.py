"""FIX16-SMOKE: smoke harness locators follow plain-language labels.

Rounds 12-15 renamed visible labels (FIX14-CONTENT plain labels,
image-studio wording) and updated the workspace-tabs harness, but
the app-smoke harness was not run in those rounds (approval
timeout), so it kept locating controls by their old accessible
names and died at the first renamed control. Each pair below is
(old smoke locator text, current label): the old text must not
appear as a locator in verify_app_smoke.py, and the current label
must appear both there and in the frontend source that renders it.

Also pins the expect-timeout hardening: parallel verification
workers share the VM, and Playwright's 5s expect default flaked on
exact-text checks under load (Files search past 5s at load ~5,
under 5s quiet). Assertions are unchanged; stuck surfaces still
fail after 15s.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE = (ROOT / "tests/e2e/verify_app_smoke.py").read_text(encoding="utf-8")

# (stale locator text, current accessible label, frontend file rendering it)
RENAMED = [
    ("Allow model tools in project Chat",
     "Let the model use tools in project chat",
     "mainfiles/frontend/js/features/knowledge/projects.js"),
    ("Export project snapshot",
     "Download a copy of this project",
     "mainfiles/frontend/js/features/knowledge/projects.js"),
    ("Import project snapshot",
     "Import a saved project copy",
     "mainfiles/frontend/js/features/knowledge/projects.js"),
    ("projects.get_by_role('combobox', name='Project'",
     "Open a project",
     "mainfiles/frontend/js/features/knowledge/projects.js"),
    ("name='Save key'",
     "Save the Gemini key",
     "mainfiles/frontend/js/features/settings/sections.js"),
    ("Image generation engine",
     "Where the image is made",
     "mainfiles/frontend/js/features/image/image.js"),
    ("name='Generate', exact=True",
     "Generate image",
     "mainfiles/frontend/js/features/image/image.js"),
    ("name='Retry save'",
     "Try saving again",
     "mainfiles/frontend/js/features/settings/settings_page.js"),
]


def test_smoke_locators_use_current_plain_labels():
    for stale, current, frontend in RENAMED:
        assert stale not in SMOKE, f"stale smoke locator: {stale!r}"
        assert current in SMOKE, f"smoke does not locate {current!r}"
        source = (ROOT / frontend).read_text(encoding="utf-8")
        # Per-provider key button composes its label; the template
        # fragment is the rendered truth for that one.
        needle = "Save the ${providerLabel(pid)} key" \
            if current == "Save the Gemini key" else current
        assert needle in source, f"{current!r} not rendered by {frontend}"


def test_smoke_hosted_image_label_is_deliberate():
    # P51B95-G: hosted OpenRouter mode deliberately relabels the
    # button (image.js updateGenerationControls); the smoke flow
    # selects that engine first, so this locator is current, not
    # stale. The plain "Generate image" label stays covered above.
    assert "name='Generate with OpenRouter'" in SMOKE
    source = (ROOT / "mainfiles/frontend/js/features/image/image.js") \
        .read_text(encoding="utf-8")
    assert "hosted ? 'Generate with OpenRouter' : 'Generate image'" \
        in source


def test_smoke_expect_timeout_tolerates_parallel_load():
    assert "expect.set_options(timeout=15000)" in SMOKE
