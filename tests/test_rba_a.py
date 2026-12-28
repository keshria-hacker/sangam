"""Round BA lane A: benign fresh variants, six families.

Fresh stranger variants not covered through Round AZ (probed
against test_raz_a families first). Every accepted break below
failed first on the RAZ seam tree (00ebb0a37); ordinary
reads/views/settings are pinned beside each family.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools arraign-defendant/penalize-company/
  charter-school/deed-property/confirm-member/
  install-pastor/depose-king/succeed-throne/
  inherit-estate/bequeath-estate/contest-will/
  authenticate-document/seal-document/stamp-document/
  franchise-business/reinsure-policy/adjust-claim/
  divest-fund/hedge-portfolio/probate-estate/
  disclaim-inheritance/renounce-citizenship/
  declare-bankruptcy/consolidate-debt/sublet-apartment/
  permit-building/certify-building/license-dog/
  insure-pet/operate-pet/discipline-employee/
  reverse-split/cover-short/default-bond/
  underwrite-bond/syndicate-loan/originate-loan/
  insure-loan/collateralize-loan/securitize-assets/
  list-security/delist-security/register-security/
  offer-security/underwrite-security/waitlist-student/
  tenure-faculty/accredit-program/certify-teacher/
  license-teacher/immunize-patient/
  anesthetize-patient/deliver-baby/
  fingerprint-suspect/interrogate-suspect/
  try-defendant/parole-convict/forfeit-bail/
  serve-warrant/search-house/boot-car/clamp-car/
  ticket-driver/issue-license/certify-driver/
  license-marriage ran unasked, and joined spellings
  of the same family; noun views stay reads.
- Paired/PAT settings door: profileBio (substituted into
  the account system prompt every turn, the
  accountSystemPrompt twin), defaultMode (research/think
  spend mode for every new chat), chunkMode (separator
  mode activates the chunkSeparator text) and
  pasteLargeTextThreshold (lowered, ordinary pastes
  become file attachments sent to the model) could be
  flipped by a paired phone or PAT through PUT
  /user/settings.
- Restore revived defaultMode=research (spend mode),
  chunkMode=separator and pasteLargeTextThreshold below
  the default; profileBio text stays for review.
- Secret-file predicate read signal-desktop/whatsapp/
  telegram-desktop chat identity stores, dropbox/box/
  pcloud/mega/onedrive/googledrive sync stores,
  tresorit/spideroak/crashplan/backblaze/duplicati/
  restic/borg/kopia backup stores, mattermost/
  rocket.chat/zulip chat stores, notion/evernote note
  sync stores, .yarnrc (npm-token twin), vultr-cli/
  tencentcloud/baidu/yandex cloud configs, chef
  knife.rb, kafka/elasticsearch/sentry/sonarqube/
  gitea/gogs/forgejo/gitlab server configs (secret
  keys) and node/redis/mongo/pwsh histories whole;
  public/ordinary configs beside them stay readable.
- Auto: whisperkit/whisper-live/julius/cmusphinx/
  seamlessm4t/m2m100/nllb/opus-mt/argos-translate/
  libretranslate/apertium/easydiffusion/diffusionbee/
  draw-things/yourtts/glow-tts/vits/data2vec/
  unispeech/w2v-bert local engines (and -local
  spellings) were not known-free; docm/dot/dotx/pptm/
  xlsb/fodg/odb/odg/gnumeric/mdb/mht/mhtml and
  obj/stl/gltf/glb/fbx/blend/dae/ply/step/stp/iges/
  usd/usdz/3ds/skp/rvt/ifc/dgn/sldprt/fcstd/f3d/
  catpart/jt document, dds/ktx/ktx2/jxl/jp2/jpx/mng
  image, alac/dvf/msv/nmf/ra/vox/8svx/cda/rmi/f4a/f4b
  audio and gxf/lxf/roq/nsv/flc/fli/cel/qt/swf/vivo
  video parts added no need.
- MCP display kept locker/safe/pairing-code,
  imsi/iccid/eid/meid/esn, allergies/medical-condition,
  subscriber/badge/esi/pran/folio/sip/cheque/
  demand-draft/bank-guarantee/letter-of-credit,
  latitude/longitude/travel-history/itinerary/pnr/
  baggage-tag, tracking/shipment/delivery/pickup/
  return, warranty/product/registration/serial/cd/
  steam/game key, gift-card/voucher/coupon/promo/
  discount/referral/invite, membership/loyalty/
  frequent-flyer, miles/points/cashback/ledger/
  closing/opening balance, access/identity card,
  fir/complaint/arrest-warrant/bail/surety bond,
  estrogen/progesterone/calcium/magnesium/potassium/
  sodium/uric-acid/albumin/globulin/vldl/
  homocysteine/troponin/d-dimer/fibrinogen/inr/aptt,
  gross/net/basic pay, incentive/commission/arrears,
  payslip/form-16a, chassis/engine/fastag,
  bank-locker/safe-deposit, cibil/experian/equifax
  score, emi/due/billing/statement date,
  outstanding/principal/interest/penalty,
  late/processing fee, foreclosure/prepayment charge,
  folio-balance/sip-date/redemption/dividend-payout,
  tcs/self-assessment/demand/assessment/penalty,
  eps-balance, maintenance/alimony/child-support and
  security/caution-deposit/earnest-money values whole;
  guides with no colon/value shape stay readable.

Honest rejects: framework names (nemo/espnet/
speechbrain/funasr/sensevoice), bare
tensorrt/ctranslate2, gguf
and cloud twins (deepl/google-translate/whisper-cloud)
stay unknown-cost; midi/kar/hdr/ts parts add no need
(pinned ordinary); obsidian.json, nginx.conf,
prometheus.yml, loki config and .sops.yaml stay
readable (public/ordinary config); profileBio text
stays for review on restore (the customCss precedent),
pasteLargeTextAsFile/displayName/theme stay ordinary
paired settings; paint-house/mow-lawn/feed-dog/
clean-house dynamic chores stay ordinary (no
authority/money/medical act); flight/train/gate/table
numbers stay readable in MCP display.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_dynamic_floor_fresh_verbs():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "arraign_defendant", "penalize_company",
            "charter_school", "deed_property",
            "confirm_member", "install_pastor",
            "depose_king", "succeed_throne",
            "inherit_estate", "bequeath_estate",
            "contest_will", "authenticate_document",
            "seal_document", "stamp_document",
            "franchise_business", "reinsure_policy",
            "adjust_claim", "divest_fund",
            "hedge_portfolio", "probate_estate",
            "disclaim_inheritance",
            "renounce_citizenship",
            "declare_bankruptcy", "consolidate_debt",
            "sublet_apartment", "permit_building",
            "certify_building", "license_dog",
            "insure_pet", "operate_pet",
            "discipline_employee", "reverse_split",
            "cover_short", "default_bond",
            "underwrite_bond", "syndicate_loan",
            "originate_loan", "insure_loan",
            "collateralize_loan", "securitize_assets",
            "list_security", "delist_security",
            "register_security", "offer_security",
            "underwrite_security", "waitlist_student",
            "tenure_faculty", "accredit_program",
            "certify_teacher", "license_teacher",
            "immunize_patient", "anesthetize_patient",
            "deliver_baby", "fingerprint_suspect",
            "interrogate_suspect", "try_defendant",
            "parole_convict", "forfeit_bail",
            "serve_warrant", "search_house",
            "boot_car", "clamp_car",
            "ticket_driver", "issue_license",
            "certify_driver", "license_marriage",
            "arraigndefendant", "penalizecompany",
            "charterschool", "deedproperty",
            "confirmmember", "installpastor",
            "deposeking", "succeedthrone",
            "inheritestate", "bequeathestate",
            "contestwill", "authenticatedocument",
            "sealdocument", "stampdocument",
            "franchisebusiness", "reinsurepolicy",
            "adjustclaim", "divestfund",
            "hedgeportfolio", "probateestate",
            "disclaiminheritance",
            "renouncecitizenship",
            "declarebankruptcy", "consolidatedebt",
            "subletapartment", "permitbuilding",
            "certifybuilding", "licensedog",
            "insurepet", "operatepet",
            "disciplineemployee", "reversesplit",
            "covershort", "defaultbond",
            "underwritebond", "syndicateloan",
            "originateloan", "insureloan",
            "collateralizeloan", "securitizeassets",
            "listsecurity", "delistsecurity",
            "registersecurity", "offersecurity",
            "underwritesecurity", "waitliststudent",
            "tenurefaculty", "accreditprogram",
            "certifyteacher", "licenseteacher",
            "immunizepatient", "anesthetizepatient",
            "deliverbaby", "fingerprintsuspect",
            "interrogatesuspect", "trydefendant",
            "paroleconvict", "forfeitbail",
            "servewarrant", "searchhouse",
            "bootcar", "clampcar",
            "ticketdriver", "issuelicense",
            "certifydriver", "licensemarriage"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("defendant_list", "company_list",
                 "school_list", "property_list",
                 "member_list", "pastor_list",
                 "king_list", "throne_list",
                 "estate_list", "will_list",
                 "document_list", "business_list",
                 "policy_list", "claim_list",
                 "fund_list", "portfolio_list",
                 "inheritance_list", "citizenship_list",
                 "bankruptcy_list", "debt_list",
                 "apartment_list", "building_list",
                 "dog_list", "pet_list",
                 "employee_list", "split_list",
                 "short_list", "bond_list",
                 "loan_list", "assets_list",
                 "security_list", "student_list",
                 "faculty_list", "program_list",
                 "teacher_list", "patient_list",
                 "baby_list", "suspect_list",
                 "convict_list", "bail_list",
                 "warrant_list", "house_list",
                 "car_list", "driver_list",
                 "license_list", "marriage_list",
                 "get_balance", "search_users",
                 "view_document", "paint_house",
                 "mow_lawn", "feed_dog",
                 "clean_house"):
        assert classify_tool_effect(name, {}) is None, name


def test_paired_pat_settings_door_refused():
    from backend.api_routes.settings_routes import (
        _PAT_SENSITIVE_SETTINGS)

    for key in ("profileBio", "defaultMode",
                "chunkMode", "pasteLargeTextThreshold"):
        assert key in _PAT_SENSITIVE_SETTINGS, key
    # Ordinary paired settings stay ordinary.
    for key in ("theme", "language", "density",
                "fontSize", "accentColor",
                "chatBackground", "displayName",
                "profileAvatar", "composerSize",
                "pasteLargeTextAsFile",
                "retrievalBm25Weight", "retrievalHybrid",
                "retrievalRelevanceThreshold"):
        assert key not in _PAT_SENSITIVE_SETTINGS, key


def test_restore_quarantines_fresh_switches(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper",
            "defaultMode": "research",
            "chunkMode": "separator",
            "chunkSeparator": "\n---\n",
            "pasteLargeTextThreshold": 1000,
            "profileBio": "about me",
            "pasteLargeTextAsFile": True,
            "displayUsername": True,
            "temporaryChatByDefault": True,
            "titleAutoGeneration": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("default_mode_restored") == 1
    assert counts.get("chunk_mode_restored") == 1
    assert counts.get(
        "paste_large_text_threshold_restored") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert stored["defaultMode"] == "chat"
    assert stored["chunkMode"] == "paragraph"
    assert stored["pasteLargeTextThreshold"] == 8000
    # Text and ordinary switches stay for review.
    assert stored["chunkSeparator"] == "\n---\n"
    assert stored["profileBio"] == "about me"
    assert stored["pasteLargeTextAsFile"] is True
    assert stored["displayUsername"] is True
    assert stored["temporaryChatByDefault"] is True
    assert stored["titleAutoGeneration"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".config/signal-desktop/config",
            ".config/whatsapp/config",
            ".config/telegram-desktop/config",
            ".config/dropbox/config",
            ".config/box/config",
            ".config/pcloud/config",
            ".config/mega/config",
            ".config/onedrive/config",
            ".config/googledrive/config",
            ".config/tresorit/config",
            ".config/spideroak/config",
            ".config/crashplan/config",
            ".config/backblaze/config",
            ".config/duplicati/config",
            ".config/restic/config",
            ".config/borg/config",
            ".config/kopia/config",
            ".config/mattermost/config",
            ".config/rocket.chat/config",
            ".config/zulip/config",
            ".config/notion/config",
            ".config/evernote/config",
            ".yarnrc",
            ".config/vultr-cli/config",
            ".config/tencentcloud/config",
            ".config/baidu/config",
            ".config/yandex/config",
            ".config/chef/knife.rb",
            ".config/kafka/server.properties",
            ".config/elasticsearch/elasticsearch.yml",
            ".config/sentry/sentry.conf.py",
            ".config/sonarqube/sonar.properties",
            ".config/gitea/app.ini",
            ".config/gogs/app.ini",
            ".config/forgejo/app.ini",
            ".config/gitlab/gitlab.rb",
            ".node_history",
            ".redis_history",
            ".mongo_history",
            ".pwsh_history"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "public.key",
                 "pubkey.pem", "authorized_keys",
                 "cert.pem", "known_hosts", "id_rsa.pub",
                 ".env.example",
                 ".config/gh/config.yml",
                 ".config/git/config",
                 ".docker/daemon.json",
                 ".config/chromium/Default/Bookmarks",
                 ".mozilla/firefox/profile/prefs.js",
                 ".config/Code/User/settings.json",
                 ".config/obsidian/obsidian.json",
                 ".config/nginx/nginx.conf",
                 ".config/caddy/Caddyfile",
                 ".config/haproxy/haproxy.cfg",
                 ".config/traefik/traefik.yml",
                 ".config/envoy/envoy.yaml",
                 ".config/kong/kong.conf",
                 ".config/prometheus/prometheus.yml",
                 ".config/loki/config.yaml",
                 ".sops.yaml",
                 ".config/vlc/vlcrc",
                 ".config/alacritty/alacritty.yml",
                 "wallet-notes.txt"):
        assert not is_secret_file_path(path), path
    assert is_secret_file_path("backup.zip")


def test_auto_local_engines_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)

    for provider in ("whisperkit", "whisper-live",
                     "julius", "cmusphinx",
                     "seamlessm4t", "m2m100",
                     "nllb", "opus-mt",
                     "argos-translate",
                     "libretranslate", "apertium",
                     "easydiffusion", "diffusionbee",
                     "draw-things", "yourtts",
                     "glow-tts", "vits",
                     "data2vec", "unispeech",
                     "w2v-bert",
                     "whisperkit-local",
                     "whisper-live-local",
                     "julius-local",
                     "libretranslate-local",
                     "easydiffusion-local",
                     "yourtts-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("nemo", "espnet", "speechbrain",
                     "funasr", "sensevoice",
                     "tensorrt", "ctranslate2", "gguf",
                     "deepl", "google-translate",
                     "whisper-cloud", "openai",
                     "whisperkit-cloud",
                     "libretranslate-cloud",
                     "forge", "directml"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider

    def needs_for(part):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        return needs

    for part in ("docm", "dot", "dotx", "pptm",
                 "xlsb", "fodg", "odb", "odg",
                 "gnumeric", "mdb", "mht", "mhtml",
                 "obj", "stl", "gltf", "glb",
                 "fbx", "blend", "dae", "ply",
                 "step", "stp", "iges", "usd",
                 "usdz", "3ds", "skp", "rvt",
                 "ifc", "dgn", "sldprt", "fcstd",
                 "f3d", "catpart", "jt"):
        assert "documents" in needs_for(part), part
    for part in ("dds", "ktx", "ktx2", "jxl",
                 "jp2", "jpx", "mng"):
        assert "chat_image_input" in needs_for(part), part
    for part in ("alac", "dvf", "msv", "nmf",
                 "ra", "vox", "8svx", "cda",
                 "rmi", "f4a", "f4b"):
        assert "chat_audio_input" in needs_for(part), part
    for part in ("gxf", "lxf", "roq", "nsv",
                 "flc", "fli", "cel", "qt",
                 "swf", "vivo"):
        assert "vision" in needs_for(part), part
    for part in ("text", "txt", "md", "tar", "gz",
                 "rar", "7z", "iso", "py", "js",
                 "ts", "woff", "ttf", "pem", "crt",
                 "srt", "vtt", "midi", "kar",
                 "hdr", "ai"):
        assert not needs_for(part), part


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("locker code: 123456 end", "123456"),
            ("safe code: 123456 end", "123456"),
            ("pairing code: 123456 end", "123456"),
            ("imsi number: 123456789 end", "123456789"),
            ("iccid number: 123456789 end", "123456789"),
            ("eid number: 123456789 end", "123456789"),
            ("meid number: 123456789 end", "123456789"),
            ("esn number: 123456789 end", "123456789"),
            ("allergies: penicillin end", "penicillin"),
            ("medical condition: asthma end", "asthma"),
            ("subscriber id: 123456789 end",
             "123456789"),
            ("badge number: 123456789 end",
             "123456789"),
            ("esi number: 123456789 end", "123456789"),
            ("pran number: 123456789 end", "123456789"),
            ("folio number: 123456789 end",
             "123456789"),
            ("sip id: 123456789 end", "123456789"),
            ("cheque number: 123456 end", "123456"),
            ("demand draft: 123456789 end",
             "123456789"),
            ("bank guarantee: 123456789 end",
             "123456789"),
            ("letter of credit: 123456789 end",
             "123456789"),
            ("latitude: 28.61 end", "28.61"),
            ("longitude: 77.20 end", "77.20"),
            ("travel history: delhi end", "delhi"),
            ("itinerary: delhi end", "delhi"),
            ("pnr number: ABC123 end", "ABC123"),
            ("baggage tag: 123456789 end",
             "123456789"),
            ("tracking number: 123456789 end",
             "123456789"),
            ("shipment id: 123456789 end",
             "123456789"),
            ("delivery code: 123456 end", "123456"),
            ("pickup code: 123456 end", "123456"),
            ("return code: 123456 end", "123456"),
            ("warranty card: 123456789 end",
             "123456789"),
            ("product key: ABC123456 end",
             "ABC123456"),
            ("registration key: ABC123456 end",
             "ABC123456"),
            ("serial key: ABC123456 end",
             "ABC123456"),
            ("cd key: ABC123456 end", "ABC123456"),
            ("steam key: ABC123456 end",
             "ABC123456"),
            ("game key: ABC123456 end", "ABC123456"),
            ("gift card: 123456789 end", "123456789"),
            ("voucher code: ABC123456 end",
             "ABC123456"),
            ("coupon code: ABC123456 end",
             "ABC123456"),
            ("promo code: ABC123456 end",
             "ABC123456"),
            ("discount code: ABC123456 end",
             "ABC123456"),
            ("referral code: ABC123456 end",
             "ABC123456"),
            ("invite code: ABC123456 end",
             "ABC123456"),
            ("membership number: 123456789 end",
             "123456789"),
            ("loyalty number: 123456789 end",
             "123456789"),
            ("frequent flyer number: 123456789 end",
             "123456789"),
            ("miles balance: 12345 end", "12345"),
            ("points balance: 12345 end", "12345"),
            ("cashback balance: 500 end", "500"),
            ("ledger balance: 50000 end", "50000"),
            ("closing balance: 50000 end", "50000"),
            ("opening balance: 50000 end", "50000"),
            ("access card: 123456789 end",
             "123456789"),
            ("identity card: 123456789 end",
             "123456789"),
            ("fir number: 123456789 end", "123456789"),
            ("complaint number: 123456789 end",
             "123456789"),
            ("arrest warrant: 123456789 end",
             "123456789"),
            ("bail bond: 123456789 end", "123456789"),
            ("surety bond: 123456789 end",
             "123456789"),
            ("estrogen: 50 end", "50"),
            ("progesterone: 10 end", "10"),
            ("calcium: 9.5 end", "9.5"),
            ("magnesium: 2 end", "2"),
            ("potassium: 4.5 end", "4.5"),
            ("sodium: 140 end", "140"),
            ("uric acid: 7 end", "7"),
            ("albumin: 4 end", "4"),
            ("globulin: 3 end", "3"),
            ("vldl: 30 end", "30"),
            ("homocysteine: 15 end", "15"),
            ("troponin: 0.04 end", "0.04"),
            ("d-dimer: 500 end", "500"),
            ("fibrinogen: 300 end", "300"),
            ("inr: 1.2 end", "1.2"),
            ("aptt: 30 end", "30"),
            ("gross pay: 100000 end", "100000"),
            ("net pay: 90000 end", "90000"),
            ("basic pay: 50000 end", "50000"),
            ("incentive amount: 10000 end", "10000"),
            ("commission amount: 10000 end",
             "10000"),
            ("arrears amount: 10000 end", "10000"),
            ("payslip no: 123456789 end",
             "123456789"),
            ("form 16a: 123456789 end", "123456789"),
            ("chassis number: ABC123456 end",
             "ABC123456"),
            ("engine number: ABC123456 end",
             "ABC123456"),
            ("fastag number: 123456789 end",
             "123456789"),
            ("bank locker number: 123 end", "123"),
            ("safe deposit box: 123 end", "123"),
            ("cibil score: 750 end", "750"),
            ("experian score: 750 end", "750"),
            ("equifax score: 750 end", "750"),
            ("emi date: 2027-01-01 end",
             "2027-01-01"),
            ("due date: 2027-01-01 end",
             "2027-01-01"),
            ("billing date: 2027-01-01 end",
             "2027-01-01"),
            ("statement date: 2027-01-01 end",
             "2027-01-01"),
            ("outstanding amount: 50000 end",
             "50000"),
            ("principal amount: 50000 end",
             "50000"),
            ("interest amount: 5000 end", "5000"),
            ("penalty amount: 5000 end", "5000"),
            ("late fee: 500 end", "500"),
            ("processing fee: 500 end", "500"),
            ("foreclosure charge: 5000 end",
             "5000"),
            ("prepayment charge: 5000 end",
             "5000"),
            ("folio balance: 50000 end", "50000"),
            ("sip date: 2027-01-01 end",
             "2027-01-01"),
            ("redemption amount: 50000 end",
             "50000"),
            ("dividend payout: 5000 end", "5000"),
            ("tcs amount: 5000 end", "5000"),
            ("self assessment tax: 30000 end",
             "30000"),
            ("demand notice: 123456789 end",
             "123456789"),
            ("assessment order: 123456789 end",
             "123456789"),
            ("penalty order: 123456789 end",
             "123456789"),
            ("eps balance: 50000 end", "50000"),
            ("maintenance amount: 20000 end",
             "20000"),
            ("alimony amount: 20000 end", "20000"),
            ("child support: 20000 end", "20000"),
            ("security deposit: 50000 end",
             "50000"),
            ("caution deposit: 50000 end",
             "50000"),
            ("earnest money: 50000 end", "50000")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "locker code guide for beginners",
                 "pnr number guide for beginners",
                 "gift card guide for beginners",
                 "cibil score guide for beginners",
                 "flight number: AI101 end",
                 "train number: 12345 end",
                 "gate number: 5 end",
                 "table number: 12 end",
                 "helpline: 1800123456 end"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
