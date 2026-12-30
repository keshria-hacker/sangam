"""P24-UI17 round-17 pins: unseen validation + duplicate wiring.

Round 16 left toast-only validation on non-dialog forms (media,
image, notebooks, learn): the toast spoke, but the field was never
marked or focused, and ``aria-invalid`` had no visual style at all,
so a sighted user saw nothing on the field itself. The audit also
found the media studio's video/music panel spliced three times --
twice inside the pipeline Retry/Approve callbacks -- so after a
retry or approve, one Generate click fired two (then three)
provider jobs. Behaviour is proven by the Chromium probe in the
batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_studio_generate_wired_exactly_once():
    studio = _read("js/features/media/studio.js")
    # One panel, one Generate handler: a second registration means
    # one click sends (and pays for) duplicate provider jobs.
    assert studio.count("select('#genCreate').addEventListener") == 1
    assert studio.count("// P8-MEDIA-1: video/music generation panel.") == 1
    # Retry/Approve refresh the gallery instead of re-wiring panels.
    assert studio.count("await loadJobs();") >= 3


def test_aria_invalid_is_visible_and_forced_colours_safe():
    css = _read("css/style.css")
    # aria-invalid was announced but never drawn: the blamed field
    # looked exactly like a good one.
    assert '[aria-invalid="true"]{border-color:var(--danger)!important;}' in css
    # Forced colours strip the danger border colour; the invalid
    # field joins the Highlight-outline state rule.
    forced = css.split("@media (forced-colors: active)")[1].split("}")[0:3]
    assert any('[aria-invalid="true"]' in chunk for chunk in forced)


def test_media_and_studio_validation_marks_the_field():
    media = _read("js/features/media/media.js")
    assert "markInvalid(textInput)" in media
    assert "markInvalid(panel.querySelector('[data-le-ids]'))" in media
    studio = _read("js/features/media/studio.js")
    assert "markInvalid(select('#genPrompt'))" in studio
    assert "markInvalid(script)" in studio


def test_image_validation_marks_the_field():
    image = _read("js/features/image/image.js")
    assert "markInvalid(promptEl)" in image
    assert "markInvalid(sourceInput)" in image
    assert "markInvalid(opsPrompt)" in image


def test_learn_validation_marks_the_field_and_never_silent():
    learn = _read("js/features/learn/learn.js")
    # Start lesson with an empty topic used to return silently.
    assert "Enter a topic first" in learn
    assert "markInvalid(root.querySelector('#learnTopic'))" in learn
    assert "markInvalid(row.querySelector('[data-submission]'))" in learn
    # A bad outline section focuses the first offending field.
    assert "markInvalid(badField)" in learn


def test_notebook_validation_marks_the_field():
    notebooks = _read("js/features/knowledge/notebooks.js")
    # RM-C: the source field is the web-address box or the
    # by-name picker, marked conditionally.
    assert "markInvalid(kind === 'url' ? el(panel, 'nbSourceRef')" in notebooks
    for field in ("nameInput", "'nbNoteTitle'",
                  "'nbFromChatId'", "'nbRetrieveQ'", "'nbRenameTitle'"):
        assert f"markInvalid({field}" in notebooks or \
            f"markInvalid(el(panel, {field}))" in notebooks or \
            f"markInvalid(el(box, {field}))" in notebooks, field
