"""P38-COMPOSER: message-box fix + refine + customizable.

Pins: defaults reproduce the Phase 23 compact composer; every new
setting is in the schema + backend mirror (drift test also covers);
customization rides body[data-pref-composer-*] CSS; queued words are
never discarded; one send at a time while starting; focus survives
the Send/Stop swap; Send is honestly quiet while empty; the
send-key hint matches the real setting.
"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
def read(p): return (ROOT / p).read_text(encoding="utf-8")
SCHEMA = read("mainfiles/frontend/js/shared/settings_schema.js")
BACKEND = read("mainfiles/backend/schema_migration.py")
CSS = read("mainfiles/frontend/css/style.css")
CHAT = read("mainfiles/frontend/js/features/chat/chat.js")
HTML = read("mainfiles/frontend/index.html")

KEYS = {
 "composerSize": "compact", "composerPlaceholder": "",
 "composerTransparency": "soft", "composerTint": "none",
 "composerDensity": "comfortable", "composerRadius": "soft",
 "composerShowAttach": True, "composerShowSources": True,
 "composerShowMode": True, "composerShowTools": True,
 "composerShowTune": True, "composerShowBackground": True,
 "composerShowTemporary": True, "composerShowActivity": True,
 "composerShowTokenCounter": True,
}

def test_every_composer_setting_in_schema_and_backend_mirror():
    for key in KEYS:
        assert f"key: '{key}'" in SCHEMA, key
        assert f'"{key}"' in BACKEND, key

def test_defaults_keep_compact_composer():
    assert "default: 'compact', category: 'chat'" in SCHEMA
    assert "default: 'soft', category: 'chat'" in SCHEMA
    # opt-in CSS only: no default-value rule resizes the box
    assert 'data-pref-composer-size="compact"] .composer-textarea' not in CSS
    assert 'data-pref-composer-size="comfortable"] .composer-textarea{min-height:54px' in CSS
    assert 'data-pref-composer-size="roomy"] .composer-textarea{min-height:82px' in CSS

def test_buttons_hideable_but_send_never_offered():
    for attr in ["show-attach", "show-sources", "show-mode", "show-tools",
                 "show-tune", "show-background", "show-temporary",
                 "show-activity", "show-token-counter"]:
        assert f'data-pref-composer-{attr}="false"]' in CSS, attr
    # Send/stop are never offered as hideable: no composer-pref hide
    # rule may target them (later P39 mobile sizing rules may).
    hide_rules = [line for line in CSS.splitlines()
                  if "data-pref-composer-" in line and '"false"]' in line]
    assert hide_rules and all(
        "sendBtn" not in line and "stopBtn" not in line
        for line in hide_rules)

def test_touch_floor_survives_compact_density():
    assert "@media(pointer:coarse){body[data-pref-composer-density]" in CSS
    assert "min-height:44px" in CSS[CSS.index("body[data-pref-composer-density] .composer-controls :is"):]

def test_queued_words_never_discarded():
    assert "Put back" in CHAT and "restoreQueuedText" in CHAT
    assert "clearQueue({ restore: true })" in CHAT
    queue_block = CHAT[CHAT.index("function renderQueue"):CHAT.index("function armQueueDrain")]
    assert "'Cancel'" not in queue_block

def test_one_send_while_starting_and_focus_survives_swap():
    assert "if (sendStarting) return;" in CHAT
    assert "sendStarting = false;\n      // P38-COMPOSER" in CHAT  # releases at generation
    assert CHAT.count("document.activeElement === sendBtn") == 1
    assert CHAT.count("document.activeElement === stopBtn") == 1

def test_send_honest_empty_state_stays_clickable():
    assert "btn.dataset.empty = String(empty);" in CHAT
    assert "type something first" in CHAT
    assert '.send-btn[data-empty="true"]' in CSS
    assert "Send message — type something first" in CHAT

def test_placeholder_and_send_key_hint_are_live():
    assert "syncComposerPrefs" in CHAT
    assert "composerPlaceholder" in CHAT and "slice(0, 80)" in CHAT
    assert "enterkeyhint" in CHAT and 'enterkeyhint="send"' in HTML
    assert 'title="Ctrl+Enter or Command+Enter to send"' not in HTML
    assert 'data-i18n-placeholder="message_sangam"' not in HTML

def test_composer_buttons_typed_and_counter_never_empty_pill():
    for bid in ["attachBtn", "sourcesBtn", "sendBtn", "stopBtn", "toolsBtn", "tuneBtn"]:
        assert 'type="button"' in HTML and f'id="{bid}"' in HTML
    assert HTML.count(">~0 tokens</button>") == 2
