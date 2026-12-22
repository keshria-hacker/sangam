"""P51B104-C: settings search order, duplicates, browse order.

Measured at base 44af66385 (1280x900 + 390x844, all 12 categories +
sub-groups, 180 search queries): category labels and camelCase keys
in the schema haystack flooded broad searches (chat 52, model 37,
composer 29, provider 27, general 20, token 19, routing 12);
prefix-of-a-different-word outranked exact words ('lan' led with
Language/Landing, 'research' with the researcher preset, 'web'
with webhook/website, 'import' with important); every provider key
matched provider/model/chat/token and the gateway key appeared
twice; export/import/background read as generic duplicate sections;
'show attach', 'message actions', 'sidebar starts open', 'home',
'recent chats', 'engine url', 'encryption', 'secure' and exact key
names (fontSize) were dead ends; connected-service results appended
unranked (exact 'Slack' last); Save budgets ranked before the
budget limits. Browse: memory switches below Search tuning, Usage
screen opens on below the Budgets ledger, About below 38 shortcut
rows, web search provider last, system/title rows before Default
image model.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
SCHEMA = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")


def _node(script):
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         cwd=ROOT, capture_output=True, text=True,
                         timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_schema_search_no_category_or_key_flood():
    out = _node(
        "import {searchSettings}"
        " from './mainfiles/frontend/js/shared/settings_schema.js';"
        "for (const q of ['composer','memory','provider','general',"
        "'encryption','secure','webSearchProvider','fontSize','notif'])"
        " console.log(q, searchSettings(q).length,"
        " searchSettings(q).map((s) => s.key).join(','));")
    lines = {line.split(" ")[0]: line for line in out.splitlines()}
    # Was: every Chat & Composer row via the category label and
    # every composerShow* key via the camelCase key token.
    assert int(lines["composer"].split(" ")[1]) <= 3, out
    # Was: every Knowledge & Memory row; now only rows that say it.
    assert "defaultUploadMode" not in lines["memory"], out
    assert "memoryAutoExtract" in lines["memory"], out
    # Category word alone no longer returns the whole category.
    assert int(lines["general"].split(" ")[1]) <= 3, out
    # Plain-word dead ends now reach the encrypted-LAN row.
    assert "LAN_REQUIRE_TLS" in lines["encryption"], out
    assert "LAN_REQUIRE_TLS" in lines["secure"], out
    # Exact key name still finds its row (developer depth).
    assert "webSearchProvider" in lines["webSearchProvider"], out
    assert "fontSize" in lines["fontSize"], out
    # Partial typing still works.
    assert "notificationSound" in lines["notif"], out
    assert "labels.get(s.category)" not in SCHEMA
    assert "s.label, s.description, s.key" not in SCHEMA


def test_exact_word_outranks_prefix_of_other_word():
    body = PAGE.split("const hit = (text, exact)")[1][:900]
    assert "x === w || x === stem(w) || stem(x) === w" in body
    # P51B125-C: exact terms word also outranks a label prefix
    # ('mic' led with Microsoft 365 ahead of Voice).
    assert "hit(label, true) ? 7 : hit(terms, true) ? 6" in PAGE
    assert "hit(label) ? 5 : hit(desc, true) ? 4" in PAGE
    assert "hit(terms) ? 3 : hit(desc) ? 1 : 0" in PAGE
    # Connected services insert by the same score, not appended.
    assert "el.dataset.searchScore = s;" in PAGE
    assert "rowsEl.insertBefore(el, before);" in PAGE


def test_one_place_per_thing_in_search():
    # Gateway key: one search home (the Gateway section).
    assert ".filter(([id]) => id !== 'gateway')" in PAGE
    # Provider-key descriptions no longer flood provider/model/chat,
    # and 'token' no longer matches every API key.
    assert "Link this provider so its models can appear in Chat." not in PAGE
    assert "'credential token'" not in PAGE
    # Generic duplicate sections became named controls.
    for label in ("Export your data", "Import your data", "Export theme",
                  "Import theme", "Export package", "Import package",
                  "Background strength", "Background shows",
                  "Attach button", "Message actions",
                  "Sidebar starts open", "Recent chats on Home",
                  "Local speech engine URL", "Wake word",
                  "Interface size", "Tab bar look", "Message box",
                  "Welcome greeting & artwork", "Your variables",
                  "Your + menu", "My location"):
        assert label in PAGE, label
    # About no longer duplicates Changelog/Documentation results;
    # presets are not a profile, features are not a gateway.
    assert "'version credits support help notices', true" in PAGE
    assert "terms: 'profile bundle defaults'" not in PAGE
    assert "feature flags analytics voice gateway safety" not in PAGE
    # Budget limits rank before Save budgets and answer 'cost'.
    assert "'Daily budget limit'" in PAGE
    assert "'Monthly budget limit'" in PAGE
    assert PAGE.index("Daily budget limit") < PAGE.index("Save budgets")


def test_browse_order_deliberate():
    # About before the 38 shortcut rows; image model before the
    # developer system/title rows; memory/usage rows before the
    # developer-depth sections that buried them.
    assert "sections: ['about', 'shortcuts']" in PAGE
    assert ("schemaKeys: ['defaultImageModel', 'systemModel', "
            "'titleTagsPrompt']") in PAGE
    assert "['appearance', 'voice_output'].includes(activeCategory)" in PAGE
    # Web search provider sits with Web search, not last.
    assert (SCHEMA.index("key: 'webSearchProvider'")
            < SCHEMA.index("key: 'webSearchMaxResults'")
            < SCHEMA.index("key: 'pixelRagEnabled'"))
