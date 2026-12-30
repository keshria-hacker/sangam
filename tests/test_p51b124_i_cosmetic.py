"""P51B124-I cosmetic final sweep pins (main journeys).

Probe: tests/e2e/probe_p51b124_i_cosmetic.py (1280+390, light+dark;
welcome/login/chat/settings/design/artifacts + scrolled/open states
+ long-word/code/table reply stress). Measured clean 42/42:
overflow/clipped/emoji/tiny 0 everywhere, worst text 6.18, worst
button/icon 5.02, current logo on transparent ground, reply
transparent. No CSS defect found, so no CSS change; these pins hold
the invariants the probe measured.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_current_logo_only_no_box():
    # Every logo img is the current detailed logo; its rule carries no
    # background/border box (transparent ground measured in probe).
    srcs = re.findall(r'<img[^>]+class="app-logo"[^>]*>', HTML)
    assert srcs and all('src="assets/logo.png"' in s for s in srcs)
    rule = re.search(r"\.app-logo\{([^}]*)\}", CSS).group(1)
    assert "background" not in rule and "border" not in rule
    assert "object-fit:contain" in rule


def test_reply_transparent_and_long_content_wraps():
    rule = re.search(r"\.assistant-response \{([^}]*)\}", CSS).group(1)
    assert "background" not in rule  # reply sits on the ground, no box
    assert "overflow-wrap: break-word" in rule
    assert ".assistant-response .table-scroll" in CSS
    assert "max-width:100%; overflow-x:auto" in CSS


def test_no_emoji_icons_in_shell():
    assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", HTML)
