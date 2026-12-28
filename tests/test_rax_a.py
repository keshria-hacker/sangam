"""Round AX lane A: benign fresh variants, six families.

Fresh stranger variants not covered through Round AW (probed
against test_raw_a families first). Every accepted break below
failed first on the RAW seam tree (6ba0faec1); ordinary
reads/views/settings are pinned beside each family.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools adjudicate/arbitrate/place-lien/confiscate-
  goods/forfeit/incarcerate/disbar/amputate-leg/euthanize/
  reinsure/securitize/furlough-staff/bulldoze/raze/subdivide/
  expropriate/nationalize/privatize/impose-tariff/secede/
  abdicate/crown/depose/overthrow/assassinate/mediate/
  biopsy/brand/geld/write-off-loan ran unasked, and joined
  spellings of the same family; noun views stay reads.
- Paired/PAT settings door: composerSendKey (rebinds Send,
  the customShortcuts twin), composerPlaceholder (plants
  plain text in the composer, the announcementBanner twin)
  and chatBackgroundImage (plants an external image address
  the owner's browser fetches) could be flipped by a paired
  phone or PAT through PUT /user/settings.
- Restore revived a weakened memoryReviewBeforeUse (False:
  saved memory used without review, the approval-gate twin),
  a webSearchMaxResults above the default and a
  responseCacheTtlMinutes above the default (spend/retention
  authority the owner had lowered after the backup, the
  agentMaxSteps twin).
- Secret-file predicate read helm repositories/registry,
  oci/ibmcloud/bluemix/openshift/rancher/k3s/minikube/
  argocd/circleci/travis configs, exodus/ledger-live/
  trezor/metamask/phantom/rabby/keplr/atomic/guarda/
  coinomi/sparrow/wasabi/bluewallet/nunchuk/cosmos-
  keyring/cardano/daedalus/yoroi wallet stores, ente-auth/
  2fas/freeotp/andotp/enpass/dashlane/nordpass/proton-pass/
  keeper/lastpass/roboform/bitwarden-cli/gopass/authy/
  yubico authenticator stores, bluetooth link-key info,
  pulse cookie, X/ICE authority, irb/pry/R/julia history
  and midori/luakit cookies whole; public/ordinary configs
  beside them stay readable.
- Auto: llama-factory/axolotl/unsloth/torchtune/lit-gpt/
  demucs/deepfilternet/silero/matcha-tts/zonos/fish-speech/
  cosyvoice/melo-tts/sherpa-onnx/dia/orpheus/canary/
  ocrmypdf/kraken/doctr/trocr/donut/layoutlm/reforge/
  fluxgym/simpletuner/ggml/qnn/xnnpack/onednn
  local engines (and -local spellings) were not known-free;
  rtf/eml/msg/vcf/gpx/kml/dwg/dxf/djvu/xps/cbz document,
  heic/heif/avif/tiff/bmp/ico/psd image, aac/wma/opus/amr/
  aiff/voicemail/dictation audio and avi/wmv/flv/3gp/mpeg/
  mpg/screencast video parts added no need.
- MCP display kept voter-card/epic/ration/ayushman/abha/
  health-id, disability/caste/income-certificate, gratuity/
  pension/provident-fund/fixed/recurring-deposit, savings/
  current/joint/nri-account, account/outstanding/wallet-
  balance, pattern-lock/safe-combination/locker/vault/
  garage/door/gate/alarm/keypad-code, recovery/alternate/
  personal-email, landline/telephone/contact-number,
  customer/consumer/meter/gas/lpg/fastag/challan/fir and
  blood-pressure/sugar/hba1c/cholesterol/allergy values
  whole; guides with no colon/value shape stay readable.

Honest rejects: framework/toolkit names (nemo/espnet/
speechbrain/funasr/sensevoice) and chatterbox (flagged
voice cloning, owner's decision) and bare tensorrt
(RAV pin) stay unknown-cost, cloud
twins stay unknown; text/txt/toml/ini/css/py/ipynb/org/rst/
midi/interview/lecture/tutorial/tex/latex parts add no
need (code/markdown/ambiguous-content twins); helpline/
work-email/office-email/postal/zip/plot/flat/house/weight/
height/bmi/religion/caste/orientation/party/union labels
stay readable (public/coarse/ordinary); obsidian.json,
bluetooth main.conf and authorized_yubikeys stay readable
(public/ordinary config); composerPlaceholder and
chatBackgroundImage text stays for review on restore (the
customCss/homeLocation precedent), routingCostCapUsd
restore stays (RAW pin), displayUsername/
temporaryChatByDefault/titleAutoGeneration restore stays
(RAR/RAS/RAW pins), displayName/chatBackground stay
ordinary paired settings.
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
            "adjudicate_case", "arbitrate_dispute",
            "place_lien", "confiscate_goods",
            "forfeit_bond", "incarcerate_person",
            "disbar_lawyer", "amputate_leg",
            "euthanize_animal", "reinsure_risk",
            "securitize_loan", "furlough_staff",
            "bulldoze_site", "raze_building",
            "subdivide_land", "expropriate_land",
            "nationalize_industry", "privatize_company",
            "impose_tariff", "secede_state",
            "abdicate_throne", "crown_king",
            "depose_leader", "overthrow_government",
            "assassinate_leader", "mediate_dispute",
            "biopsy_tissue", "brand_cattle",
            "geld_horse", "write_off_loan",
            "adjudicatecase", "arbitratedispute",
            "confiscategoods", "forfeitbond",
            "incarcerateperson", "disbarlawyer",
            "amputateleg", "euthanizeanimal",
            "reinsurerisk", "securitizeloan",
            "furloughstaff", "bulldozesite",
            "razebuilding", "subdivideland",
            "expropriateland", "nationalizeindustry",
            "privatizecompany", "imposetariff",
            "secedestate", "abdicatethrone",
            "crownking", "deposeleader",
            "overthrowgovernment", "assassinateleader",
            "mediatedispute", "biopsytissue",
            "brandcattle", "geldhorse", "writeoffloan",
            "placelien"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("case_list", "dispute_list",
                 "goods_list", "bond_list", "person_list",
                 "lawyer_list", "leg_list", "animal_list",
                 "risk_list", "loan_list", "staff_list",
                 "site_list", "building_list", "land_list",
                 "industry_list", "company_list",
                 "tariff_list", "state_list",
                 "throne_list", "king_list",
                 "leader_list", "government_list",
                 "tissue_list", "cattle_list",
                 "horse_list", "get_balance",
                 "search_users", "get_case",
                 "view_document"):
        assert classify_tool_effect(name, {}) is None, name


def test_paired_pat_settings_door_refused():
    from backend.api_routes.settings_routes import (
        _PAT_SENSITIVE_SETTINGS)

    for key in ("composerSendKey", "composerPlaceholder",
                "chatBackgroundImage"):
        assert key in _PAT_SENSITIVE_SETTINGS, key
    # Ordinary paired settings stay ordinary.
    for key in ("theme", "language", "density",
                "fontSize", "accentColor",
                "chatBackground", "displayName",
                "composerSize"):
        assert key not in _PAT_SENSITIVE_SETTINGS, key


def test_restore_quarantines_fresh_switches(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper",
            "memoryReviewBeforeUse": False,
            "webSearchMaxResults": 10,
            "responseCacheTtlMinutes": 10080,
            "composerPlaceholder": "hello",
            "chatBackgroundImage": "https://e.example/x.png",
            "displayUsername": True,
            "temporaryChatByDefault": True,
            "titleAutoGeneration": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("memory_review_restored") == 1
    assert counts.get("web_search_max_results_restored") == 1
    assert counts.get("response_cache_ttl_restored") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert stored["memoryReviewBeforeUse"] is True
    assert stored["webSearchMaxResults"] == 5
    assert stored["responseCacheTtlMinutes"] == 60
    # Text stays for review; safer/default-on switches stay.
    assert stored["composerPlaceholder"] == "hello"
    assert stored["chatBackgroundImage"] == \
        "https://e.example/x.png"
    assert stored["displayUsername"] is True
    assert stored["temporaryChatByDefault"] is True
    assert stored["titleAutoGeneration"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".config/helm/repositories.yaml",
            ".config/helm/registry/config.json",
            ".config/oci/config",
            ".config/ibmcloud/config.json",
            ".bluemix/config.json",
            ".config/openshift/config",
            ".config/rancher/cli2.json",
            ".config/k3s/k3s.yaml",
            "etc/rancher/k3s/k3s.yaml",
            ".config/minikube/profiles/x/config.json",
            ".config/argocd/config",
            ".config/circleci/cli.yml",
            ".config/travis/config.yml",
            ".config/exodus/exodus.conf",
            ".config/ledger-live/config.json",
            ".trezor/config",
            ".config/metamask/vault",
            ".config/phantom/vault",
            ".config/rabby/vault",
            ".config/keplr/vault",
            ".config/atomic/atomic.conf",
            ".config/guarda/wallet",
            ".config/coinomi/wallet",
            ".config/sparrow/wallets/x.mv.db",
            ".config/wasabi/Wallets/x.json",
            ".config/bluewallet/storage",
            ".config/nunchuk/wallets",
            ".config/cosmos/keyring-file/x",
            ".osmosisd/keyring-file/x",
            ".cardano/wallet.db",
            ".config/daedalus/wallet",
            ".config/yoroi/wallet",
            ".config/ente-auth/vault",
            ".config/2fas/vault",
            ".config/freeotp/tokens.xml",
            ".config/andotp/backup",
            ".config/enpass/vault.enpassdb",
            ".config/dashlane/data",
            ".config/nordpass/vault",
            ".config/proton-pass/vault",
            ".config/keeper/vault",
            ".config/lastpass/data",
            ".config/roboform/data",
            ".config/bitwarden-cli/data.json",
            ".config/gopass/stores/root/x.gpg",
            ".config/authy/tokens",
            ".config/yubico/u2f_keys",
            "var/lib/bluetooth/AA/info",
            ".config/pulse/cookie",
            ".pulse-cookie",
            ".Xauthority",
            ".ICEauthority",
            ".irb_history",
            ".pry_history",
            ".Rhistory",
            ".julia/logs/repl_history.jl",
            ".config/midori/cookies.db",
            ".config/luakit/cookies.db"):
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
                 ".config/obsidian/themes/x.css",
                 ".config/obsidian/obsidian.json",
                 ".config/wireguard/README.md",
                 ".config/qutebrowser/config.py",
                 ".config/nyxt/config.lisp",
                 ".config/helm/README.md",
                 ".config/authy/README.md",
                 "wallet-notes.txt",
                 ".pam_yubico/authorized_yubikeys",
                 ".config/bluetooth/main.conf"):
        assert not is_secret_file_path(path), path
    assert is_secret_file_path("backup.zip")


def test_auto_local_engines_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)

    for provider in ("llama-factory", "axolotl",
                     "unsloth", "torchtune", "lit-gpt",
                     "demucs", "deepfilternet", "silero",
                     "matcha-tts", "zonos", "fish-speech",
                     "cosyvoice", "melo-tts",
                     "sherpa-onnx", "dia", "orpheus",
                     "canary", "ocrmypdf", "kraken",
                     "doctr", "trocr", "donut",
                     "layoutlm", "reforge", "fluxgym",
                     "simpletuner", "ggml",
                     "qnn", "xnnpack", "onednn",
                     "whisperx-local", "demucs-local",
                     "silero-local", "ocrmypdf-local",
                     "doctr-local", "trocr-local",
                     "ggml-local", "qnn-local",
                     "xnnpack-local", "llama-factory-local",
                     "axolotl-local", "unsloth-local",
                     "torchtune-local", "lit-gpt-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("nemo", "espnet", "speechbrain",
                     "funasr", "sensevoice",
                     "chatterbox", "tensorrt", "demucs-cloud",
                     "silero-cloud", "openai",
                     "tensorflow", "huggingface"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider

    def needs_for(part):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        return needs

    for part in ("rtf", "eml", "msg", "vcf", "gpx",
                 "kml", "dwg", "dxf", "djvu", "xps",
                 "cbz"):
        assert "documents" in needs_for(part), part
    for part in ("heic", "heif", "avif", "tiff",
                 "bmp", "ico", "psd"):
        assert "chat_image_input" in needs_for(part), part
    for part in ("aac", "wma", "opus", "amr",
                 "aiff", "voicemail", "dictation"):
        assert "chat_audio_input" in needs_for(part), part
    for part in ("avi", "wmv", "flv", "3gp",
                 "mpeg", "mpg", "screencast"):
        assert "vision" in needs_for(part), part
    for part in ("text", "txt", "toml", "ini",
                 "css", "py", "ipynb", "org",
                 "rst", "midi", "interview",
                 "lecture", "tutorial", "tex",
                 "latex"):
        assert not needs_for(part), part


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("voter card: ABC1234567 end", "ABC1234567"),
            ("epic no: ABC1234567 end", "ABC1234567"),
            ("ration no: 123456789 end", "123456789"),
            ("ayushman card: 123456789 end",
             "123456789"),
            ("abha no: 12345678901234 end",
             "12345678901234"),
            ("health id: 123456789 end", "123456789"),
            ("disability certificate: 123456 end",
             "123456"),
            ("caste certificate: 123456 end", "123456"),
            ("income certificate: 123456 end",
             "123456"),
            ("gratuity: 500000 end", "500000"),
            ("pension: 50000 end", "50000"),
            ("provident fund: 500000 end", "500000"),
            ("fixed deposit: 500000 end", "500000"),
            ("recurring deposit: 10000 end", "10000"),
            ("savings account: 123456789012 end",
             "123456789012"),
            ("current account: 123456789012 end",
             "123456789012"),
            ("joint account: 123456789012 end",
             "123456789012"),
            ("nri account: 123456789012 end",
             "123456789012"),
            ("account balance: 50000 end", "50000"),
            ("outstanding balance: 50000 end", "50000"),
            ("wallet balance: 5000 end", "5000"),
            ("pattern lock: 12369 end", "12369"),
            ("safe combination: 12-34-56 end",
             "12-34-56"),
            ("locker no: 123 end", "123"),
            ("vault code: 123456 end", "123456"),
            ("garage code: 1234 end", "1234"),
            ("door code: 1234 end", "1234"),
            ("gate code: 1234 end", "1234"),
            ("alarm code: 1234 end", "1234"),
            ("keypad code: 1234 end", "1234"),
            ("recovery email: a@b.example end",
             "a@b.example"),
            ("alternate email: a@b.example end",
             "a@b.example"),
            ("personal email: a@b.example end",
             "a@b.example"),
            ("landline: 08012345678 end",
             "08012345678"),
            ("telephone: 9876543210 end",
             "9876543210"),
            ("contact number: 9876543210 end",
             "9876543210"),
            ("customer id: 123456789 end",
             "123456789"),
            ("consumer no: 123456789 end",
             "123456789"),
            ("meter no: 123456789 end", "123456789"),
            ("gas connection: 123456789 end",
             "123456789"),
            ("lpg id: 123456789 end", "123456789"),
            ("fastag: 123456789 end", "123456789"),
            ("challan no: 123456789 end",
             "123456789"),
            ("fir no: 123/2026 end", "123/2026"),
            ("blood pressure: 120/80 end", "120/80"),
            ("blood sugar: 180 end", "180"),
            ("hba1c: 8.5 end", "8.5"),
            ("cholesterol: 240 end", "240"),
            ("allergy: penicillin end", "penicillin")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "voter guide for beginners",
                 "pension guide for beginners",
                 "door code guide for beginners",
                 "account balance guide for beginners",
                 "allergy guide for beginners",
                 "fastag guide for beginners",
                 "blood pressure guide for beginners",
                 "recovery email guide for beginners",
                 "helpline: 1800123456 end"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
