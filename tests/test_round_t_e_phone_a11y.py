"""Round T lane E — phone Back / touch / motion / plain errors.

Reproduced in real Chromium (390px + 320px coarse touch and desktop
1280, isolated backend, mock provider) on base 6464caee6:

- Knowledge node detail open + phone Back switched tab underneath
  (Work/Automations) and left the detail open unseen; the panel
  replaces the graph on a phone, so Back must close it only.
- Calendar New/Edit event editor open (typed title) + Back left
  Calendar for Chat with the editor and draft hidden underneath.
- Knowledge graph node hit circle was 26px across, under the 44px
  phone touch minimum (visible node 18px).
- Three JS smooth-scroll sites ignored reduced motion (surface
  highlight, Devices certificate jump, profile jump links); CSS
  media rules do not cover scrollIntoView({behavior:'smooth'}).
- Design empty state said the preview "appears beside this form"
  on a phone, where it appears below.
- Toasts could show raw runtime wording handed over as err.message
  (email/render/undo paths), e.g. "Cannot read properties of ...".

Verified after the fix in Chromium: knowledge Back closes detail
only, focus back on the node, hit target measures 44x44px, manual
close then Back is not dead; calendar clean Back closes the editor
only with focus on New event, dirty Back asks discard (decline
keeps editor + typed title, discard closes and stays on Calendar),
manual Cancel then Back is not dead; design wording names the
phone position; welcome/login/chat/drawer/notifications/settings
categories/automations/create/design/knowledge/library/work
subsections audited at 390px (320px for chat/automations/settings/
create/overview/design/knowledge/calendar) with no horizontal
overflow, no unnamed visible controls and no sub-44px phone touch
targets outside the graph's drawn node (hit circle now 44px);
colour-vision deuteranopia on, dark/OLED themes, wrong-password
and drawer/notification/menu Back journeys kept drafts and focus.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_knowledge_detail_back_closes_panel_only():
    src = _read("js/features/knowledge/knowledge.js")
    assert "pushOverlayHistory(detailBackClose(bodyEl))" in src
    # Node detail, edge detail and both close buttons unregister.
    assert src.count("popOverlayHistory(detailBackClose(bodyEl))") >= 3
    # Back goes through the Close button, keeping its focus return.
    seg = src[src.index("function detailBackClose(bodyEl) {"):]
    seg = seg[:seg.index("function renderDetail(bodyEl) {")]
    assert "#knDetailClose" in seg and "close.click()" in seg
    # One stable closer per view: re-renders never stack entries.
    assert "state.detailBackClose ??=" in seg


def test_knowledge_node_hit_target_is_44px():
    src = _read("js/features/knowledge/knowledge.js")
    assert "hit.setAttribute('r', Math.min(34, 22 / scale));" in src  # 44px across
    assert "hit.setAttribute('r', 13);" not in src


def test_calendar_editor_back_is_cancel_with_discard_ask():
    src = _read("js/features/calendar/calendar.js")
    assert "pushOverlayHistory(closeEditorForBack)" in src
    assert "popOverlayHistory(closeEditorForBack)" in src
    seg = src[src.index("async function closeEditorForBack() {"):]
    seg = seg[:seg.index("function closeEditor(focusBack = false) {")]
    # Dirty editor asks exactly as Cancel does; declining (or a save
    # in flight) re-arms Back and keeps the editor and its draft.
    assert "confirmDiscardEditor()" in seg
    assert seg.count("pushOverlayHistory(closeEditorForBack)") >= 2
    assert "closeEditor(true)" in seg  # focus returns to the opener


def test_no_unguarded_smooth_scroll():
    offenders = []
    for path in (_FE / "js").rglob("*.js"):
        if "vendor" in path.parts:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if "behavior: 'smooth'" in line and "prefersReducedMotion" not in line \
                    and "effectiveSmooth" not in line \
                    and not stripped.startswith(("//", "*")):
                offenders.append(f"{path.name}: {line.strip()}")
    assert offenders == [], offenders


def test_design_empty_state_names_phone_position():
    src = _read("js/features/design/design-studio.js")
    assert "appears below on a phone, beside this form on a wide screen" in src
    assert "preview appears beside this form" not in src


def test_toast_never_shows_raw_runtime_wording():
    src = _read("js/shared/toast.js")
    seg = src[src.index("function plainToastText(value) {"):]
    seg = seg[:seg.index("export function showToast")]
    for shape in ("Cannot (?:read|set|access)", "is not (?:a function",
                  "Failed to (?:fetch|load|execute)", "Something went wrong in Sangam. Try again."):
        assert shape in seg


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total <= 455_000, total
