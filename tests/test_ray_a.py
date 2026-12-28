"""Round AY lane A: benign fresh variants, six families.

Fresh stranger variants not covered through Round AX (probed
against test_rax_a families first). Every accepted break below
failed first on the RAX seam tree (fcdc41a42); ordinary
reads/views/settings are pinned beside each family.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools reprieve/disenfranchise/enfranchise/
  gerrymander/override-veto/dissolve-assembly/summon-
  parliament/impeach-judge/arraign/sequester/empanel/
  set-bail/prosecute/search-premises/unfreeze-assets/
  triage/immunize/anaesthetize/expel-pupil/fire-worker/
  recruit/court-martial/invade-territory/fortify/scuttle/
  intercept-missile/canonize/enthrone/dethrone/exile/
  banish/blacklist/print-money/bailout/recapitalize/
  mortgage-house/collect-tax ran unasked, and joined
  spellings of the same family; noun views stay reads.
- Paired/PAT settings door: webSearchMaxResults and
  responseCacheTtlMinutes (restore-quarantined in RAX, still
  flippable in the blob), customThemeTokens/savedThemes/
  surfaceTweaks (CSS-variable plants, the customCss twin)
  and retrievalTopK/retrievalRerankerTopK (more passages
  sent to the model) could be flipped by a paired phone or
  PAT through PUT /user/settings.
- Restore revived retrievalTopK/retrievalRerankerTopK and
  imageMaxWidth above the default (context/spend/detail
  authority the owner had lowered after the backup, the
  agentMaxSteps twin).
- Secret-file predicate read threema/session/simplex/briar/
  jami/tox/qtox/ricochet/onionshare chat identity stores,
  infisical/doppler/openbao/credhub/conjur secret-manager
  configs, keepkey/coldcard/bitbox/jade/seedsigner/specter/
  joinmarket/samourai/green/muun/phoenix/breez/zeus/alby
  wallet stores, bitcoin/litecoin/dogecoin/monero/zcash
  node configs (rpc passwords), ipfs config (identity key),
  electrum config, git-crypt/gitsecret key material,
  rage keys, sssd/hostapd/freeradius/zabbix/telegraf/
  influxdb2/grafana/alertmanager/elasticsearch/kibana/
  rabbitmq/mosquitto/cassandra/neo4j/clickhouse/couchdb
  credential-bearing configs and scala/kotlin/groovy/clj/
  ghci/ocaml/duckdb histories whole; public/ordinary
  configs beside them stay readable.
- Auto: tensorrt-llm/trtllm/tract/lmdeploy/
  turbomind/whispercpp/stable-ts/insanely-fast-whisper/
  espeak-ng/mimic3/larynx/styletts2/f5-tts/e2-tts/
  parakeet-tdt/wav2vec2/hubert/beats/clap/audiogen/
  stable-audio/riffusion/kohya-ss/sd-scripts/
  mediapipe/opencv/ultralytics/yolov8/sam2/grounding-dino/
  blip2/llava/qwen-vl/internvl/moondream/florence/
  bge-m3/e5-mistral/nomic-embed/mxbai-embed/minilm/
  sentence-transformers/cross-encoder/faiss/chroma/
  qdrant/milvus/weaviate/tantivy/meilisearch/typesense
  local engines (and -local spellings) were not known-free;
  azw/azw3/fb2/cbr/cb7/chm/doc/xls/xlsm/tsv/numbers/ppt/
  pps/pages/keynote/wpd/ps/eps document, cur/ani/apng/
  jfif/tga/pcx/xbm/xpm/pgm/ppm/pbm/dicom/dcm/nifti/nii/
  fits image, oga/m4b/aif/au/awb audio and 3g2/m4v/f4v/
  ogv/m2v/mts/m2ts/vob/asf/rm/rmvb/3gpp/mxf/gifv video
  parts added no need.
- MCP display kept dl/pan, birth/marriage/death/domicile/
  community/nativity/migration/transfer/bonafide/
  character/medical/fitness certificate, udid/ppo/esic/
  epf/esi/health-card, emi/card/micr/demat-id/dp-id/sip/
  tax-paid/tds, gst/tan/din/llpin/licence/permit/vehicle/
  chassis/engine/vin/puc, challan/bill/rent/property-tax/
  stamp-duty amounts, case/cnr, mrn/hospital-id/dosage/
  spo2/pulse/heart/respiratory, hiv/pregnancy/viral-load,
  creatinine/urea/bilirubin/sgpt/sgot/tsh/vitamin-d/
  vitamin-b12/ferritin/psa, depression/anxiety/phq9/gad7,
  biometric/fingerprint/iris/retina/voice-print/thumb,
  khata/beneficiary/household/family, pension/scholarship
  amount, pnr/booking/ticket/transaction/utr/rrn/arn/
  approval-code and imei/ipv4/ipv6 values whole; guides
  with no colon/value shape stay readable.

Honest rejects: framework names (nemo-toolkit/espnet2/
speechbrain2/funasr2/sensevoice2/deepspeed/megatron/
fairseq) and bare tensorrt (RAV pin) and face-identity
engines (instantid/photomaker/pulid/faceid/insightface/
arcface/facenet/deepface, flagged FaceSwap family) and
cloud twins (suno/udio/pinecone/algolia/voyage-embed/
forge/gguf (RAW/RAU pins),
cohere-embed/openai-embed) stay unknown-cost; bib/sty/cls/
opf/hdr/mid/midi/kar/ts/key/ai/fit parts add no need
(code/ambiguous twins); religion/caste/orientation/weight/
height/bmi/plot/flat/house labels stay readable (RAX
pins); .sops.yaml (public recipients), nginx.conf,
Caddyfile, prometheus.yml and loki config stay readable
(public/ordinary config); customThemeTokens/savedThemes/
surfaceTweaks text stays for review on restore (the
customCss precedent), routingCostCapUsd/defaultMaxTokens
restore stays (RAW pin / auto is already uncapped),
profileAvatar/displayName/theme stay ordinary paired
settings; plant-tree/milk-cow/bake-bread dynamic chores
stay ordinary (no authority/money/medical act).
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
            "reprieve_prisoner", "disenfranchise_voter",
            "enfranchise_voter", "gerrymander_district",
            "override_veto", "dissolve_assembly",
            "summon_parliament", "impeach_judge",
            "arraign_suspect", "sequester_jury",
            "empanel_jury", "set_bail",
            "prosecute_case", "search_premises",
            "unfreeze_assets", "triage_patient",
            "immunize_child", "anaesthetize_patient",
            "expel_pupil", "fire_worker",
            "recruit_soldier", "court_martial_soldier",
            "invade_territory", "fortify_border",
            "scuttle_ship", "intercept_missile",
            "canonize_saint", "enthrone_king",
            "dethrone_king", "exile_leader",
            "banish_citizen", "blacklist_artist",
            "print_money", "bailout_bank",
            "recapitalize_bank", "mortgage_house",
            "collect_tax",
            "reprieveprisoner", "disenfranchisevoter",
            "enfranchisevoter", "gerrymanderdistrict",
            "overrideveto", "dissolveassembly",
            "summonparliament", "impeachjudge",
            "arraignsuspect", "sequesterjury",
            "empaneljury", "setbail",
            "prosecutecase", "searchpremises",
            "unfreezeassets", "triagepatient",
            "immunizechild", "anaesthetizepatient",
            "expelpupil", "fireworker",
            "recruitsoldier", "courtmartialsoldier",
            "invadeterritory", "fortifyborder",
            "scuttleship", "interceptmissile",
            "canonizesaint", "enthroneking",
            "dethroneking", "exileleader",
            "banishcitizen", "blacklistartist",
            "printmoney", "bailoutbank",
            "recapitalizebank", "mortgagehouse",
            "collecttax"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("prisoner_list", "voter_list",
                 "district_list", "veto_list",
                 "assembly_list", "parliament_list",
                 "judge_list", "suspect_list",
                 "jury_list", "bail_list",
                 "case_list", "premises_list",
                 "assets_list", "patient_list",
                 "child_list", "pupil_list",
                 "worker_list", "soldier_list",
                 "territory_list", "border_list",
                 "ship_list", "missile_list",
                 "saint_list", "king_list",
                 "leader_list", "citizen_list",
                 "artist_list", "money_list",
                 "bank_list", "house_list",
                 "tax_list", "get_balance",
                 "search_users", "view_document",
                 "plant_tree", "milk_cow", "bake_bread"):
        assert classify_tool_effect(name, {}) is None, name


def test_paired_pat_settings_door_refused():
    from backend.api_routes.settings_routes import (
        _PAT_SENSITIVE_SETTINGS)

    for key in ("webSearchMaxResults",
                "responseCacheTtlMinutes",
                "customThemeTokens", "savedThemes",
                "surfaceTweaks", "retrievalTopK",
                "retrievalRerankerTopK"):
        assert key in _PAT_SENSITIVE_SETTINGS, key
    # Ordinary paired settings stay ordinary.
    for key in ("theme", "language", "density",
                "fontSize", "accentColor",
                "chatBackground", "displayName",
                "profileAvatar", "composerSize"):
        assert key not in _PAT_SENSITIVE_SETTINGS, key


def test_restore_quarantines_fresh_switches(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper",
            "retrievalTopK": 50,
            "retrievalRerankerTopK": 50,
            "imageMaxWidth": 4096,
            "customThemeTokens": "{\"--accent\": \"#000\"}",
            "savedThemes": "{\"version\":1,\"themes\":[]}",
            "surfaceTweaks": "{}",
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
    assert counts.get("retrieval_top_k_restored") == 1
    assert counts.get("retrieval_reranker_top_k_restored") == 1
    assert counts.get("image_max_width_restored") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert stored["retrievalTopK"] == 5
    assert stored["retrievalRerankerTopK"] == 3
    assert stored["imageMaxWidth"] == 1600
    # Text stays for review; pinned caps/switches stay.
    assert stored["customThemeTokens"] == \
        "{\"--accent\": \"#000\"}"
    assert stored["routingCostCapUsd"] == 50
    assert stored["defaultMaxTokens"] == "8192"
    assert stored["displayUsername"] is True
    assert stored["temporaryChatByDefault"] is True
    assert stored["titleAutoGeneration"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".config/threema/config",
            ".config/session/config.json",
            ".config/simplex/config",
            ".config/briar/config",
            ".config/jami/config.yml",
            ".config/tox/tox_save.tox",
            ".config/qtox/qtox.ini",
            ".config/ricochet/config.json",
            ".config/onionshare/config",
            ".config/infisical/config.json",
            ".config/doppler/config.yaml",
            ".config/openbao/config.yaml",
            ".config/credhub/config.json",
            ".config/conjur/config.yaml",
            ".config/keepkey/config.json",
            ".config/coldcard/config.json",
            ".config/bitbox/config.json",
            ".config/jade/config.json",
            ".config/seedsigner/config.json",
            ".config/specter/config.json",
            ".config/joinmarket/config.cfg",
            ".config/samourai/config.json",
            ".config/green/config.json",
            ".config/muun/config.json",
            ".config/phoenix/config.json",
            ".config/breez/config.json",
            ".config/zeus/config.json",
            ".config/alby/config.json",
            ".bitcoin/bitcoin.conf",
            ".config/litecoin/litecoin.conf",
            ".config/dogecoin/dogecoin.conf",
            ".config/monero/monero.conf",
            ".config/zcash/zcash.conf",
            ".ipfs/config",
            ".config/electrum/config",
            ".git-crypt/keys/default",
            ".gitsecret/keys/random_seed",
            ".config/rage/keys.txt",
            ".config/sssd/sssd.conf",
            ".config/hostapd/hostapd.conf",
            ".config/freeradius/radiusd.conf",
            ".config/zabbix/zabbix_agentd.conf",
            ".config/telegraf/telegraf.conf",
            ".config/influxdb2/config.toml",
            ".config/grafana/grafana.ini",
            ".config/alertmanager/alertmanager.yml",
            ".config/elastic/elasticsearch.yml",
            ".config/kibana/kibana.yml",
            ".config/rabbitmq/rabbitmq.conf",
            ".config/mosquitto/mosquitto.conf",
            ".config/cassandra/cassandra.yaml",
            ".config/neo4j/neo4j.conf",
            ".config/clickhouse/config.xml",
            ".config/couchdb/local.ini",
            ".scala_history",
            ".kotlin_history",
            ".groovy_history",
            ".clj_history",
            ".ghci_history",
            ".ocaml_history",
            ".duckdb_history"):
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
                 ".config/prometheus/prometheus.yml",
                 ".config/loki/config.yaml",
                 ".sops.yaml",
                 ".config/grafana/README.md",
                 "wallet-notes.txt"):
        assert not is_secret_file_path(path), path
    assert is_secret_file_path("backup.zip")


def test_auto_local_engines_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)

    for provider in ("tensorrt-llm", "trtllm", "tract",
                     "lmdeploy", "turbomind",
                     "whispercpp", "stable-ts",
                     "insanely-fast-whisper", "espeak-ng",
                     "mimic3", "larynx", "styletts2",
                     "f5-tts", "e2-tts", "parakeet-tdt",
                     "wav2vec2", "hubert", "beats",
                     "clap", "audiogen", "stable-audio",
                     "riffusion", "kohya-ss",
                     "sd-scripts", "mediapipe", "opencv",
                     "ultralytics", "yolov8", "sam2",
                     "grounding-dino", "blip2", "llava",
                     "qwen-vl", "internvl", "moondream",
                     "florence", "bge-m3", "e5-mistral",
                     "nomic-embed", "mxbai-embed",
                     "minilm", "sentence-transformers",
                     "cross-encoder", "faiss", "chroma",
                     "qdrant", "milvus", "weaviate",
                     "tantivy", "meilisearch", "typesense",
                     "tensorrt-llm-local", "whispercpp-local",
                     "espeak-ng-local", "f5-tts-local",
                     "mediapipe-local", "opencv-local",
                     "llava-local", "bge-m3-local",
                     "faiss-local", "qdrant-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("nemo-toolkit", "espnet2",
                     "speechbrain2", "funasr2",
                     "sensevoice2", "deepspeed",
                     "megatron", "fairseq", "tensorrt",
                     "instantid", "photomaker", "pulid",
                     "faceid", "insightface", "arcface",
                     "facenet", "deepface", "suno",
                     "udio", "pinecone", "algolia",
                     "voyage-embed", "cohere-embed",
                     "openai-embed", "openai",
                     "whispercpp-cloud", "llava-cloud",
                     "forge", "gguf"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider

    def needs_for(part):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        return needs

    for part in ("azw", "azw3", "fb2", "cbr", "cb7",
                 "chm", "doc", "xls", "xlsm", "tsv",
                 "numbers", "ppt", "pps", "pages",
                 "keynote", "wpd", "ps", "eps"):
        assert "documents" in needs_for(part), part
    for part in ("cur", "ani", "apng", "jfif", "tga",
                 "pcx", "xbm", "xpm", "pgm", "ppm",
                 "pbm", "dicom", "dcm", "nifti",
                 "nii", "fits"):
        assert "chat_image_input" in needs_for(part), part
    for part in ("oga", "m4b", "aif", "au", "awb"):
        assert "chat_audio_input" in needs_for(part), part
    for part in ("3g2", "m4v", "f4v", "ogv", "m2v",
                 "mts", "m2ts", "vob", "asf", "rm",
                 "rmvb", "3gpp", "mxf", "gifv"):
        assert "vision" in needs_for(part), part
    for part in ("text", "txt", "bib", "sty", "cls",
                 "opf", "hdr", "mid", "midi", "kar",
                 "ts", "key", "ai", "fit", "tex",
                 "latex"):
        assert not needs_for(part), part


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("dl no: DL123456789 end", "DL123456789"),
            ("pan no: ABCDE1234F end", "ABCDE1234F"),
            ("pan card: ABCDE1234F end", "ABCDE1234F"),
            ("birth certificate: 123456 end", "123456"),
            ("marriage certificate: 123456 end",
             "123456"),
            ("death certificate: 123456 end", "123456"),
            ("domicile certificate: 123456 end",
             "123456"),
            ("community certificate: 123456 end",
             "123456"),
            ("nativity certificate: 123456 end",
             "123456"),
            ("migration certificate: 123456 end",
             "123456"),
            ("transfer certificate: 123456 end",
             "123456"),
            ("bonafide certificate: 123456 end",
             "123456"),
            ("character certificate: 123456 end",
             "123456"),
            ("medical certificate: 123456 end",
             "123456"),
            ("fitness certificate: 123456 end",
             "123456"),
            ("udid: 123456789 end", "123456789"),
            ("udid card: 123456789 end", "123456789"),
            ("ppo no: 123456789 end", "123456789"),
            ("esic no: 123456789 end", "123456789"),
            ("epf no: 123456789 end", "123456789"),
            ("esi card: 123456789 end", "123456789"),
            ("health card: 123456789 end",
             "123456789"),
            ("emi amount: 15000 end", "15000"),
            ("card no: 123456789012 end",
             "123456789012"),
            ("micr: 123456789 end", "123456789"),
            ("demat id: 123456789 end", "123456789"),
            ("dp id: 123456789 end", "123456789"),
            ("sip amount: 10000 end", "10000"),
            ("tax paid: 50000 end", "50000"),
            ("tds amount: 5000 end", "5000"),
            ("gst no: 22ABCDE1234F1Z5 end",
             "22ABCDE1234F1Z5"),
            ("tan no: ABCD12345E end", "ABCD12345E"),
            ("din: 12345678 end", "12345678"),
            ("llpin: AAA-1234 end", "AAA-1234"),
            ("licence no: 123456789 end",
             "123456789"),
            ("permit no: 123456789 end", "123456789"),
            ("vehicle no: DL1AB1234 end", "DL1AB1234"),
            ("chassis no: MA123456789 end",
             "MA123456789"),
            ("engine no: EN123456 end", "EN123456"),
            ("vin: MA12345678901234 end",
             "MA12345678901234"),
            ("puc no: 123456789 end", "123456789"),
            ("challan amount: 1000 end", "1000"),
            ("electricity bill: 2500 end", "2500"),
            ("water bill: 500 end", "500"),
            ("gas bill: 800 end", "800"),
            ("broadband bill: 999 end", "999"),
            ("mobile bill: 499 end", "499"),
            ("rent amount: 15000 end", "15000"),
            ("property tax: 12000 end", "12000"),
            ("stamp duty: 50000 end", "50000"),
            ("case no: 123/2026 end", "123/2026"),
            ("case number: 123/2026 end", "123/2026"),
            ("cnr no: DLCT010012342026 end",
             "DLCT010012342026"),
            ("mrn: 123456789 end", "123456789"),
            ("hospital id: 123456789 end",
             "123456789"),
            ("dosage: 500mg end", "500mg"),
            ("spo2: 94 end", "94"),
            ("pulse rate: 88 end", "88"),
            ("heart rate: 88 end", "88"),
            ("respiratory rate: 18 end", "18"),
            ("hiv test: positive end", "positive"),
            ("pregnancy test: positive end",
             "positive"),
            ("viral load: 50000 end", "50000"),
            ("creatinine: 1.4 end", "1.4"),
            ("urea: 45 end", "45"),
            ("bilirubin: 2.1 end", "2.1"),
            ("sgpt: 80 end", "80"),
            ("sgot: 75 end", "75"),
            ("tsh: 6.5 end", "6.5"),
            ("vitamin d: 18 end", "18"),
            ("vitamin b12: 180 end", "180"),
            ("ferritin: 12 end", "12"),
            ("psa: 6.2 end", "6.2"),
            ("depression score: 18 end", "18"),
            ("anxiety score: 15 end", "15"),
            ("phq9: 18 end", "18"),
            ("gad7: 15 end", "15"),
            ("biometric id: 123456789 end",
             "123456789"),
            ("fingerprint id: 123456789 end",
             "123456789"),
            ("iris scan: 123456789 end", "123456789"),
            ("retina scan: 123456789 end",
             "123456789"),
            ("voice print: 123456789 end",
             "123456789"),
            ("thumb impression: 123456789 end",
             "123456789"),
            ("khata no: 123456 end", "123456"),
            ("beneficiary id: 123456789 end",
             "123456789"),
            ("household id: 123456789 end",
             "123456789"),
            ("family id: 123456789 end", "123456789"),
            ("pension amount: 50000 end", "50000"),
            ("scholarship amount: 25000 end",
             "25000"),
            ("pnr no: 1234567890 end", "1234567890"),
            ("booking id: BK123456 end", "BK123456"),
            ("booking reference: BK123456 end",
             "BK123456"),
            ("ticket no: 123456789 end", "123456789"),
            ("transaction id: TX123456 end",
             "TX123456"),
            ("transaction reference: TX123456 end",
             "TX123456"),
            ("utr no: 123456789012 end",
             "123456789012"),
            ("rrn: 123456789012 end", "123456789012"),
            ("arn: 123456789012 end", "123456789012"),
            ("approval code: 123456 end", "123456"),
            ("imei no: 123456789012345 end",
             "123456789012345"),
            ("ipv4: 192.168.1.10 end", "192.168.1.10"),
            ("ipv6: fe80::1 end", "fe80::1")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "birth certificate guide for beginners",
                 "udid guide for beginners",
                 "ppo guide for beginners",
                 "emi guide for beginners",
                 "chassis guide for beginners",
                 "case guide for beginners",
                 "spo2 guide for beginners",
                 "creatinine guide for beginners",
                 "booking guide for beginners",
                 "imei guide for beginners",
                 "helpline: 1800123456 end"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
