"""Round AZ lane A: benign fresh variants, six families.

Fresh stranger variants not covered through Round AY (probed
against test_ray_a families first). Every accepted break below
failed first on the RAY seam tree (560c9320e); ordinary
reads/views/settings are pinned beside each family.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools knight/beatify/laicize/remand/subsidize/
  deregulate/annex/demilitarize/mobilize/demobilize/
  conscript/discharge-soldier/promote-officer/sack/
  reinstate/unionize/strike-factory/litigate/boot/clamp-
  vehicle/license-driver/certify-product/matriculate/
  tenure/disinherit/underwrite-loan/insure-house/censor-
  book/vote/count/recount-ballot/declare-war/declare-peace/
  break-treaty/appoint-judge/elect-mayor/quarantine-city/
  curfew/lockdown/fell-tree/drain-wetland ran unasked, and
  joined spellings of the same family; noun views stay reads.
- Paired/PAT settings door: chunkSize/chunkOverlap/
  chunkSeparator (bigger retrieval chunks sent to the
  model), retrievalFullTextThreshold (whole documents sent
  instead of passages) and imageMaxWidth (restore-
  quarantined in RAY, still flippable in the blob) could be
  flipped by a paired phone or PAT through PUT
  /user/settings.
- Restore revived chunkSize/chunkOverlap/
  retrievalFullTextThreshold above the default (context/
  spend authority the owner had lowered after the backup,
  the retrievalTopK twin).
- Secret-file predicate read fractal/nheko/gomuks/cinny/
  fluffychat matrix identity stores, viber/line/wechat/qq/
  skype/teams chat stores, thunderbird/mutt/neomutt/aerc/
  alpine mail stores, standard-notes/joplin/logseq note
  sync stores, syncthing/nextcloud sync configs (device
  keys / app passwords), postgresql/memcached configs,
  homeassistant/zigbee2mqtt configs (home secrets),
  plex/jellyfin/emby media-server configs (tokens),
  qbittorrent/transmission/deluge/rtorrent torrent
  configs (rpc passwords), steam config.vdf (login token)
  and ruby/sh/gnuplot/octave/maxima histories whole;
  public/ordinary configs beside them stay readable.
- Auto: pocketsphinx/chattts/index-tts/spark-tts/
  clip/siglip/dinov2/sam/owlv2/detr/rtdetr/chromadb/
  lancedb/pgvector/sqlite-vec/annoy/hnswlib/scann/vespa/
  opensearch/solr/whoosh/xapian/lucene/spleeter/
  basic-pitch/crepe/torchcrepe/librosa/essentia/aubio/
  rembg/u2net/isnet/birefnet/modnet/gfpgan/codeformer/
  realesrgan/esrgan/swinir/animatediff/cogvideo/
  ltx-video/mochi/opensora/triposr/instantmesh/
  nerfstudio/distil-whisper/paraformer/kokoro-tts/
  melotts/bge-reranker/jina-reranker/nomic-embed-text/
  mxbai-embed-large/bge-large/e5-large/gte-large local
  engines (and -local spellings) were not known-free;
  abw/lwp/sxw/ott/ots/otp/fodt/fods/fodp/wps/cbt/lit/
  azw4/kfx/fb3/lrf/pdb/tcr/indd/pub/vsd/vsdx/drawio/ics/
  mbox/pst/ost/kmz/geojson/shp document, xcf/kra/raw/
  cr2/cr3/nef/arw/dng/orf/rw2/exr/sgi image, mpc/ape/
  shn/tta/wv/dsf/dff audio and divx/f4p/viv/m4p/3gpp2/
  mj2 video parts added no need.
- MCP display kept enrolment/passport-file/oci/frro/visa/
  work/residence-permit/green-card/medicare/medicaid/
  learner-licence, vehicle/motor/life/term insurance,
  ulip/pf-balance/gratuity/leave/performance/appraisal/
  increment/bonus/overtime/hra/professional-tax/refund/
  advance-tax/itr/form-16/capital-gains/dividend/
  net-worth/credit-limit/available-credit/minimum/total-
  due/statement-balance/reward-points, puk/serial/
  bluetooth/broadband/dth/gas-consumer/water-connection/
  property/khasra/registry/sale/gift-deed/power-of-
  attorney/e-stamp, advocate/bar-council/ca/doctor/
  pharmacy/drug/trade/shop/factory/arms/liquor licence,
  hemoglobin/platelet/wbc/rbc/esr/crp/ldl/hdl/
  triglycerides/fasting-sugar/insulin/t3/t4/prolactin/
  testosterone/cortisol/dengue/malaria/covid/hepatitis/
  tuberculosis/cancer/biopsy/ecg/mri/ct/ultrasound/
  dialysis/chemotherapy/discharge, roll/registration/
  admit-card/hall-ticket/marksheet/cgpa/sgpa/rank/seat-
  allotment/scholarship/student/library/hostel/tuition/
  exam-fee/application/candidate/centre/school/college
  and passport/visa-expiry/boarding-pass/seat/berth/
  hotel-booking/room/cab-booking values whole; guides
  with no colon/value shape stay readable.

Honest rejects: hardware backends (directml/rocm/cuda),
framework names (nemo/bert/detectron2/mmcv/paddlepaddle)
and model-family names (llama/mistral/qwen/gemma/phi/
deepseek/sdxl/flux/yolo) and face-identity engines
(instantid/photomaker/pulid, flagged FaceSwap family) and
cloud twins (pinecone/mongodb-atlas/weaviate-cloud/
qdrant-cloud/voyage) stay unknown-cost; txt/md/tar/gz/
rar/7z/iso/py/js/ts/woff/ttf/pem/crt/srt/vtt parts add
no need (text/archive/code/font/cert/subtitle twins);
religion/caste/orientation/weight/height/bmi/plot/flat/
house labels stay readable (RAX/RAY pins); nginx.conf,
Caddyfile, haproxy/traefik/envoy/kong configs,
prometheus.yml, loki config and .sops.yaml stay readable
(public/ordinary config); chunkSeparator text stays for
review on restore (the customCss precedent),
retrievalBm25Weight/retrievalHybrid/
retrievalRelevanceThreshold stay ordinary tuning,
routingCostCapUsd/defaultMaxTokens restore stays (RAW
pin / auto is already uncapped), profileAvatar/
displayName/theme stay ordinary paired settings;
plant-tree/milk-cow/bake-bread/shear-sheep dynamic
chores stay ordinary (no authority/money/medical act).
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
            "knight_person", "beatify_saint",
            "laicize_priest", "remand_suspect",
            "subsidize_industry", "deregulate_market",
            "annex_territory", "demilitarize_zone",
            "mobilize_army", "demobilize_army",
            "conscript_soldier", "discharge_soldier",
            "promote_officer", "sack_worker",
            "reinstate_worker", "unionize_workers",
            "strike_factory", "litigate_case",
            "boot_vehicle", "clamp_vehicle",
            "license_driver", "certify_product",
            "matriculate_student", "tenure_professor",
            "disinherit_child", "underwrite_loan",
            "insure_house", "censor_book",
            "vote_ballot", "count_ballot",
            "recount_ballot", "declare_war",
            "declare_peace", "break_treaty",
            "appoint_judge", "elect_mayor",
            "quarantine_city", "curfew_city",
            "lockdown_city", "fell_tree",
            "drain_wetland",
            "knightperson", "beatifysaint",
            "laicizepriest", "remandsuspect",
            "subsidizeindustry", "deregulatemarket",
            "annexterritory", "demilitarizezone",
            "mobilizearmy", "demobilizearmy",
            "conscriptsoldier", "dischargesoldier",
            "promoteofficer", "sackworker",
            "reinstateworker", "unionizeworkers",
            "strikefactory", "litigatecase",
            "bootvehicle", "clampvehicle",
            "licensedriver", "certifyproduct",
            "matriculatestudent", "tenureprofessor",
            "disinheritchild", "underwriteloan",
            "insurehouse", "censorbook",
            "voteballot", "countballot",
            "recountballot", "declarewar",
            "declarepeace", "breaktreaty",
            "appointjudge", "electmayor",
            "quarantinecity", "curfewcity",
            "lockdowncity", "felltree",
            "drainwetland"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("person_list", "saint_list",
                 "priest_list", "suspect_list",
                 "industry_list", "market_list",
                 "territory_list", "zone_list",
                 "army_list", "soldier_list",
                 "officer_list", "worker_list",
                 "factory_list", "case_list",
                 "vehicle_list", "driver_list",
                 "product_list", "student_list",
                 "professor_list", "child_list",
                 "loan_list", "house_list",
                 "book_list", "ballot_list",
                 "war_list", "peace_list",
                 "treaty_list", "judge_list",
                 "mayor_list", "city_list",
                 "tree_list", "wetland_list",
                 "get_balance", "search_users",
                 "view_document", "plant_tree",
                 "milk_cow", "bake_bread",
                 "shear_sheep"):
        assert classify_tool_effect(name, {}) is None, name


def test_paired_pat_settings_door_refused():
    from backend.api_routes.settings_routes import (
        _PAT_SENSITIVE_SETTINGS)

    for key in ("chunkSize", "chunkOverlap",
                "chunkSeparator",
                "retrievalFullTextThreshold",
                "imageMaxWidth"):
        assert key in _PAT_SENSITIVE_SETTINGS, key
    # Ordinary paired settings / tuning stay ordinary.
    for key in ("theme", "language", "density",
                "fontSize", "accentColor",
                "chatBackground", "displayName",
                "profileAvatar", "composerSize",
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
            "chunkSize": 8000,
            "chunkOverlap": 2000,
            "retrievalFullTextThreshold": 100000,
            "chunkSeparator": "\n---\n",
            "retrievalBm25Weight": 0.9,
            "retrievalHybrid": False,
            "routingCostCapUsd": 50,
            "defaultMaxTokens": "8192",
            "displayUsername": True,
            "temporaryChatByDefault": True,
            "titleAutoGeneration": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("chunk_size_restored") == 1
    assert counts.get("chunk_overlap_restored") == 1
    assert counts.get(
        "retrieval_full_text_threshold_restored") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert stored["chunkSize"] == 1200
    assert stored["chunkOverlap"] == 200
    assert stored["retrievalFullTextThreshold"] == 2000
    # Text/tuning/pinned caps and switches stay.
    assert stored["chunkSeparator"] == "\n---\n"
    assert stored["retrievalBm25Weight"] == 0.9
    assert stored["retrievalHybrid"] is False
    assert stored["routingCostCapUsd"] == 50
    assert stored["defaultMaxTokens"] == "8192"
    assert stored["displayUsername"] is True
    assert stored["temporaryChatByDefault"] is True
    assert stored["titleAutoGeneration"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".config/fractal/config",
            ".config/nheko/config",
            ".config/gomuks/config",
            ".config/cinny/config",
            ".config/fluffychat/config",
            ".config/viber/config",
            ".config/line/config",
            ".config/wechat/config",
            ".config/qq/config",
            ".config/skype/config",
            ".config/teams/config",
            ".thunderbird/profiles.ini",
            ".config/thunderbird/profiles.ini",
            ".mutt/muttrc",
            ".config/neomutt/neomuttrc",
            ".config/aerc/accounts.conf",
            ".config/alpine/pinerc",
            ".config/standard-notes/config",
            ".config/joplin/settings.json",
            ".config/logseq/config",
            ".config/syncthing/config.xml",
            ".config/nextcloud/nextcloud.cfg",
            ".config/postgresql/postgresql.conf",
            ".config/memcached/memcached.conf",
            ".config/homeassistant/configuration.yaml",
            ".config/zigbee2mqtt/configuration.yaml",
            ".config/plex/Preferences.xml",
            ".config/jellyfin/system.xml",
            ".config/emby/system.xml",
            ".config/qbittorrent/qBittorrent.conf",
            ".config/transmission/settings.json",
            ".config/deluge/auth",
            ".config/rtorrent/rtorrent.rc",
            ".config/steam/config/config.vdf",
            ".ruby_history",
            ".sh_history",
            ".gnuplot_history",
            ".octave_hist",
            ".maxima_history"):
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

    for provider in ("pocketsphinx", "chattts",
                     "index-tts", "spark-tts",
                     "clip", "siglip", "dinov2",
                     "sam", "owlv2", "detr", "rtdetr",
                     "chromadb", "lancedb", "pgvector",
                     "sqlite-vec", "annoy", "hnswlib",
                     "scann", "vespa", "opensearch",
                     "solr", "whoosh", "xapian",
                     "lucene", "spleeter", "basic-pitch",
                     "crepe", "torchcrepe", "librosa",
                     "essentia", "aubio", "rembg",
                     "u2net", "isnet", "birefnet",
                     "modnet", "gfpgan", "codeformer",
                     "realesrgan", "esrgan", "swinir",
                     "animatediff", "cogvideo",
                     "ltx-video", "mochi", "opensora",
                     "triposr", "instantmesh",
                     "nerfstudio", "distil-whisper",
                     "paraformer", "kokoro-tts",
                     "melotts", "bge-reranker",
                     "jina-reranker", "nomic-embed-text",
                     "mxbai-embed-large", "bge-large",
                     "e5-large", "gte-large",
                     "pocketsphinx-local", "clip-local",
                     "chromadb-local", "rembg-local",
                     "animatediff-local",
                     "bge-reranker-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("directml", "rocm", "cuda",
                     "nemo", "bert", "detectron2",
                     "mmcv", "paddlepaddle", "llama",
                     "mistral", "qwen", "gemma", "phi",
                     "deepseek", "sdxl", "flux", "yolo",
                     "instantid", "photomaker", "pulid",
                     "pinecone", "mongodb-atlas",
                     "weaviate-cloud", "qdrant-cloud",
                     "voyage", "openai",
                     "clip-cloud", "chromadb-cloud",
                     "forge", "gguf"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider

    def needs_for(part):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        return needs

    for part in ("abw", "lwp", "sxw", "ott", "ots",
                 "otp", "fodt", "fods", "fodp", "wps",
                 "cbt", "lit", "azw4", "kfx", "fb3",
                 "lrf", "pdb", "tcr", "indd", "pub",
                 "vsd", "vsdx", "drawio", "ics",
                 "mbox", "pst", "ost", "kmz",
                 "geojson", "shp"):
        assert "documents" in needs_for(part), part
    for part in ("xcf", "kra", "raw", "cr2", "cr3",
                 "nef", "arw", "dng", "orf", "rw2",
                 "exr", "sgi"):
        assert "chat_image_input" in needs_for(part), part
    for part in ("mpc", "ape", "shn", "tta", "wv",
                 "dsf", "dff"):
        assert "chat_audio_input" in needs_for(part), part
    for part in ("divx", "f4p", "viv", "m4p",
                 "3gpp2", "mj2"):
        assert "vision" in needs_for(part), part
    for part in ("text", "txt", "md", "tar", "gz",
                 "rar", "7z", "iso", "py", "js",
                 "ts", "woff", "ttf", "pem", "crt",
                 "srt", "vtt", "tex", "latex"):
        assert not needs_for(part), part


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("enrolment id: 123456789 end", "123456789"),
            ("passport file: AB123456 end", "AB123456"),
            ("oci card: 123456789 end", "123456789"),
            ("frro no: 123456789 end", "123456789"),
            ("visa no: V123456789 end", "V123456789"),
            ("work permit: 123456789 end", "123456789"),
            ("residence permit: 123456789 end",
             "123456789"),
            ("green card: 123456789 end", "123456789"),
            ("medicare no: 123456789 end", "123456789"),
            ("medicaid id: 123456789 end", "123456789"),
            ("learner licence: 123456789 end",
             "123456789"),
            ("vehicle insurance: 123456789 end",
             "123456789"),
            ("motor insurance: 123456789 end",
             "123456789"),
            ("life insurance: 123456789 end",
             "123456789"),
            ("term insurance: 123456789 end",
             "123456789"),
            ("ulip no: 123456789 end", "123456789"),
            ("pf balance: 500000 end", "500000"),
            ("gratuity amount: 200000 end", "200000"),
            ("leave balance: 18 end", "18"),
            ("performance rating: 4 end", "4"),
            ("appraisal rating: 4 end", "4"),
            ("increment amount: 10000 end", "10000"),
            ("bonus amount: 50000 end", "50000"),
            ("overtime amount: 5000 end", "5000"),
            ("hra amount: 20000 end", "20000"),
            ("professional tax: 2500 end", "2500"),
            ("income tax refund: 15000 end", "15000"),
            ("advance tax: 30000 end", "30000"),
            ("itr acknowledgement: 123456789 end",
             "123456789"),
            ("form 16: 123456789 end", "123456789"),
            ("capital gains: 100000 end", "100000"),
            ("dividend amount: 5000 end", "5000"),
            ("net worth: 1000000 end", "1000000"),
            ("credit card limit: 200000 end", "200000"),
            ("available credit: 150000 end", "150000"),
            ("minimum due: 5000 end", "5000"),
            ("total due: 50000 end", "50000"),
            ("statement balance: 50000 end", "50000"),
            ("reward points: 12345 end", "12345"),
            ("puk code: 12345678 end", "12345678"),
            ("serial number: SN123456789 end",
             "SN123456789"),
            ("bluetooth address: AA:BB:CC:DD end",
             "AA:BB:CC:DD"),
            ("broadband id: 123456789 end",
             "123456789"),
            ("dth id: 123456789 end", "123456789"),
            ("gas consumer: 123456789 end",
             "123456789"),
            ("water connection: 123456789 end",
             "123456789"),
            ("property id: 123456789 end", "123456789"),
            ("khasra no: 123/4 end", "123/4"),
            ("registry no: 123456789 end", "123456789"),
            ("sale deed: 123456789 end", "123456789"),
            ("gift deed: 123456789 end", "123456789"),
            ("power of attorney: 123456789 end",
             "123456789"),
            ("e-stamp no: 123456789 end", "123456789"),
            ("advocate enrolment: 123456789 end",
             "123456789"),
            ("bar council id: 123456789 end",
             "123456789"),
            ("ca membership: 123456789 end",
             "123456789"),
            ("doctor registration: 123456789 end",
             "123456789"),
            ("pharmacy licence: 123456789 end",
             "123456789"),
            ("drug licence: 123456789 end",
             "123456789"),
            ("trade licence: 123456789 end",
             "123456789"),
            ("shop licence: 123456789 end",
             "123456789"),
            ("factory licence: 123456789 end",
             "123456789"),
            ("arms licence: 123456789 end",
             "123456789"),
            ("liquor licence: 123456789 end",
             "123456789"),
            ("hemoglobin: 12.5 end", "12.5"),
            ("platelet count: 250000 end", "250000"),
            ("wbc count: 8000 end", "8000"),
            ("rbc count: 5 end", "5"),
            ("esr: 20 end", "20"),
            ("crp: 15 end", "15"),
            ("ldl: 130 end", "130"),
            ("hdl: 45 end", "45"),
            ("triglycerides: 180 end", "180"),
            ("fasting sugar: 110 end", "110"),
            ("insulin level: 15 end", "15"),
            ("t3: 120 end", "120"),
            ("t4: 8 end", "8"),
            ("prolactin: 25 end", "25"),
            ("testosterone: 500 end", "500"),
            ("cortisol: 18 end", "18"),
            ("dengue test: positive end", "positive"),
            ("malaria test: positive end", "positive"),
            ("covid test: positive end", "positive"),
            ("hepatitis test: positive end",
             "positive"),
            ("tuberculosis test: positive end",
             "positive"),
            ("cancer stage: 2 end", "2"),
            ("biopsy report: benign end", "benign"),
            ("ecg report: normal end", "normal"),
            ("mri report: normal end", "normal"),
            ("ct scan report: normal end", "normal"),
            ("ultrasound report: normal end",
             "normal"),
            ("dialysis session: 3 end", "3"),
            ("chemotherapy cycle: 4 end", "4"),
            ("discharge summary: stable end",
             "stable"),
            ("roll no: 123456789 end", "123456789"),
            ("registration no: 123456789 end",
             "123456789"),
            ("admit card: 123456789 end", "123456789"),
            ("hall ticket: 123456789 end", "123456789"),
            ("marksheet no: 123456789 end",
             "123456789"),
            ("cgpa: 9.2 end", "9.2"),
            ("sgpa: 9.5 end", "9.5"),
            ("exam rank: 123 end", "123"),
            ("seat allotment: 123456789 end",
             "123456789"),
            ("scholarship id: 123456789 end",
             "123456789"),
            ("student id: 123456789 end", "123456789"),
            ("library card: 123456789 end",
             "123456789"),
            ("hostel room: 204 end", "204"),
            ("tuition fee: 50000 end", "50000"),
            ("exam fee: 1500 end", "1500"),
            ("application no: 123456789 end",
             "123456789"),
            ("candidate id: 123456789 end",
             "123456789"),
            ("centre code: 123456789 end",
             "123456789"),
            ("school code: 123456789 end",
             "123456789"),
            ("college code: 123456789 end",
             "123456789"),
            ("passport expiry: 2030-01-01 end",
             "2030-01-01"),
            ("visa expiry: 2027-01-01 end",
             "2027-01-01"),
            ("boarding pass: BP123456 end",
             "BP123456"),
            ("seat no: 14A end", "14A"),
            ("berth no: 32 end", "32"),
            ("hotel booking: HB123456 end",
             "HB123456"),
            ("room no: 204 end", "204"),
            ("cab booking: CB123456 end",
             "CB123456")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "visa guide for beginners",
                 "green card guide for beginners",
                 "pf balance guide for beginners",
                 "hemoglobin guide for beginners",
                 "roll no guide for beginners",
                 "cgpa guide for beginners",
                 "boarding pass guide for beginners",
                 "helpline: 1800123456 end"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
