"""P12-UI5 round-5 pins: long lists, offline, weak laptop.

Seeded Chromium audit (300 chats, 150 saved outputs, 120 files) found:
100 history rows x 2 tab stops each (keyboard users Tab ~200 times to
cross the sidebar), 20px-tall chat rows, saved-output titles wrapping
with orphaned size text, file names squeezing the whole row, the
offline banner claiming the (local) server is unreachable when only
the internet is gone, and Knowledge chips presenting capped graph
counts (100 documents / 50 chats) as totals. Behaviour is proven by
the Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_history_is_one_tab_stop_with_arrow_keys():
    sidebar = _read("js/features/sidebar/sidebar.js")
    # roving tabindex: only one row is in the Tab order
    assert "function syncHistoryTabStops" in sidebar
    assert "item.tabIndex = index === activeIndex ? 0 : -1" in sidebar
    # menu buttons leave the Tab order; ArrowRight reaches them
    assert 'class="chat-item-menu-btn" tabindex="-1"' in sidebar
    for key in ("ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft", "Home", "End"):
        assert f"'{key}'" in sidebar, key


def test_long_list_rows_are_comfortable_and_cheap_to_render():
    css = _read("css/style.css")
    assert ".chat-item{min-height:36px" in css.replace(" ", "").replace("\n", "") \
        or "min-height:36px" in css.split(".chat-item{", 1)[1].split("}", 1)[0]
    # weak-laptop: off-screen rows/messages skip rendering work
    assert "content-visibility:auto" in css.replace(" ", "")
    assert ".msg{content-visibility:auto" in css.replace(" ", "").replace("\n", "") \
        or "content-visibility" in css.split(".msg{", 1)[1].split("}", 1)[0]


def test_saved_output_titles_do_not_wrap_into_orphans():
    runs = _read("js/features/runs/runs.js")
    assert 'class="artifact-title"' in runs
    css = _read("css/style.css")
    block = css.split(".artifact-title{", 1)[1].split("}", 1)[0]
    assert "text-overflow:ellipsis" in block.replace(" ", "")
    assert "white-space:nowrap" in block.replace(" ", "")


def test_file_rows_truncate_long_names():
    files = _read("js/features/knowledge/files.js")
    assert "file-row-name" in files
    assert "name.title = file.filename" in files
    css = _read("css/style.css")
    block = css.split(".file-row-name{", 1)[1].split("}", 1)[0]
    assert "text-overflow:ellipsis" in block.replace(" ", "")


def test_offline_banner_is_truthful_on_this_computer():
    offline = _read("js/shared/offline.js")
    assert "localhost" in offline and "127.0.0.1" in offline
    assert "still works" in offline
    # the translated catalogue copy stays for the phone/LAN case
    assert "offline_banner" in _read("index.html")


def test_knowledge_chips_do_not_present_caps_as_totals():
    knowledge = _read("js/features/knowledge/knowledge.js")
    assert "GRAPH_CAPS" in knowledge
    assert "in view" in knowledge
