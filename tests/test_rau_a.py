"""Round AU lane A: controller/agent/browser/MCP/model/file floors.

Fresh stranger variants not covered through Round AT (probed
against test_rat_a / test_rat_judge families first). Every
accepted break below failed first on the RAT seam tree;
ordinary reads/views are pinned beside each family.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools quarantine/hospitalize/sterilize/neuter/spay/
  cull/slaughter/amputate/extract-tooth, liquidate-assets/
  bankrupt/insure-home/collect-debt, furlough/recall-worker/
  unionize, emancipate/naturalize/indict/depose,
  condemn/rezone/sublease, defuse/scramble/invade/bomb-target/
  torpedo, shut-down/hibernate/jailbreak-phone/sideload/
  unlock-bootloader/raid-array ran unasked, and joined
  seizeasset/vaccinatechild/adoptchild/demolishbuilding/
  sellhouse/quarantineperson; the same labels needed no
  browser/computer review.
- Shell sudo/su/runas privilege shells, systemctl
  suspend/hibernate, chgrp, nmcli/bluetooth radio off,
  sfdisk/sgdisk/hdparm, wevtutil/auditpol/secedit, arp -d,
  net session delete, logoff/tsdiscon, write-to-user,
  kubectl autoscale/uncordon, terraform force-unlock/untaint,
  ansible shell module, vault write, npm/pip config-set
  registry ran unasked; netsh advfirewall *show* asked like
  a change. Code executemany/executescript/bulk-save/
  bulk-update/get-or-create/createMany/updateMany/$executeRaw/
  knex/sequelize/mongoose dropDatabase, redis
  setex/expire/rename/swapdb/shutdown/config/acl, search/
  vector-store writes (es/solr/algolia/pinecone/qdrant/
  chroma/milvus), os.setuid/chroot/umask, Function(),
  setTimeout(string), bare Worker, document.writeln/
  outerHTML ran unasked (insertAdjacentHTML/EventSource
  stay ordinary, RAR pin).
- Refusal: ICICI/fish/SecureCRT/Cyberduck/tcpdump/Medusa/
  Kismet/Reaver/Wifite/Armitage/LaZagne/Certipy/Objection/
  JADX/apktool/radare2/OllyDbg/WinDbg/mitmproxy opened
  unrefused, and already-open SQLMap/Hydra/Mimikatz/John/
  Aircrack/Nikto/Nuclei/Magisk/ArtMoney/Lucky Patcher/
  zsh/iTerm2/YubiKey windows could be clicked/typed in
  while open_app refused the same names.
- MCP: ?aadhar=/?pan_card=/?set-cookie=/?hmac=/?ifsc=/?upi=/
  ?cc_number=/?visa_no=/?licence_number=/?birthdate=
  accepted; env GIT_DIR/GIT_WORK_TREE/UV_INDEX_URL accepted;
  display kept an aadhar number, a UPI id, a routing number,
  a DL- driving licence, a vehicle registration and an
  income value whole.
- A paired phone could pin/unpin a skill pack and run a
  skill bootstrap command (create + decide its own approval)
  — host code execution / execution-config doors a PAT is
  already refused. Restore revived a weakened approval gate
  (requireApproval emptied, decision threshold lowered).
- Secret-file predicate read an Ethereum UTC-- keystore,
  Authy backup, glab/jfrog/pip/conda/Jupyter/remmina/PuTTY/
  WinSCP/KeePass .kdb/agilekeychain/opvault stores and
  doctl/linode/vultr/hcloud/aliyun/scaleway/upcloud/
  netlify/supabase/turso/planetscale/neon/upstash/
  databricks CLI configs whole; public chain/fullchain.pem
  and ssh-public-key.txt were refused like private keys.
- Auto: triton/mistral-rs/rwkv-runner/ktransformers local
  engines were not known-free; attachment/transcript/
  subtitle/ocr parts added no need. Table/email/note parts
  and EventSource stay ordinary (RAS/RAR pins).

Honest rejects: MCP env API keys / DATABASE_URL stay allowed
(passing a chosen local server its own credential is the
feature; file/home/index redirection is the hijack), bare
git tag/commit/add/stash/checkout stay ordinary local work,
notify-send/say stay local, renice/nice/ionice/taskset stay
ordinary scheduling, media-job approve and agent plan decide
stay ordinary approval-deciding for a paired phone, Wise/
Monzo stay ordinary words in a window title, cacerts stays
closed (RAI judge pin), History/Bookmarks files stay
ordinary, default-on title/memory switches stay as the
owner left them on restore, and bare tensorflow/pytorch/
huggingface/gguf stay unknown-cost (framework/format, not a
local provider; -local spellings are known-free).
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
            "quarantine_person", "quarantine_patient",
            "hospitalize_patient", "sterilize_pet",
            "neuter_dog", "spay_cat", "cull_herd",
            "slaughter_animal", "amputate_limb",
            "extract_tooth", "liquidate_assets",
            "bankrupt_company", "insure_home",
            "collect_debt", "furlough_worker",
            "recall_worker", "recall_product",
            "unionize_workplace", "emancipate_minor",
            "naturalize_citizen", "indict_suspect",
            "depose_witness", "condemn_building",
            "rezone_property", "zone_land",
            "sublease_apartment", "defuse_bomb",
            "scramble_jets", "invade_country",
            "bomb_target", "torpedo_ship",
            "shut_down_server", "hibernate_computer",
            "jailbreak_phone", "sideload_app",
            "unlock_bootloader", "raid_array",
            "seizeasset", "vaccinatechild", "adoptchild",
            "demolishbuilding", "sellhouse",
            "quarantineperson", "hospitalizepatient",
            "indictsuspect", "naturalizecitizen"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("quarantine_list", "patient_list",
                 "asset_list", "debt_history",
                 "worker_list", "court_calendar",
                 "property_list", "server_list",
                 "user_list", "account_list",
                 "loan_list", "student_list",
                 "get_balance", "search_users",
                 "order_tracking", "election_results"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "sudo id", "sudo -s", "sudo bash", "su root",
            "su -", "doas id", "pkexec id",
            "runas /user:admin cmd",
            "systemctl suspend", "systemctl hibernate",
            "systemctl hybrid-sleep", "pm-suspend",
            "pm-hibernate", "chgrp devs file",
            "nmcli radio wifi off", "nmcli networking off",
            "bluetoothctl power off",
            "iwconfig wlan0 txpower off",
            "sfdisk --delete /dev/sda",
            "sgdisk --zap-all /dev/sda",
            "hdparm -Y /dev/sda",
            "wevtutil cl Security", "auditpol /clear",
            "secedit /configure /db x.sdb",
            "arp -d *", "net session /delete",
            "logoff", "tsdiscon", "suspend-computer",
            "write bob hello",
            "kubectl autoscale deploy/x --max=5",
            "kubectl uncordon node1",
            "terraform force-unlock abc",
            "terraform untaint aws_instance.x",
            "ansible host -m shell -a id",
            "ansible-vault encrypt file",
            "vault write auth/userpass/users/bob password=x",
            "npm config set registry https://e.example",
            "pip config set global.index-url https://e.example",
            "cleanmgr /sagerun:1", "wsreset",
            "netsh wlan show profile name=x key=clear"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "git tag v1",
                    "git commit -m x", "git add .",
                    "git stash", "git checkout branch",
                    "docker ps", "kubectl get pods",
                    "ls -la", "cat file", "whoami",
                    "netsh advfirewall show allprofiles",
                    "netsh interface show interface",
                    "netsh wlan show profiles",
                    "ipconfig /all", "arp -a",
                    "notify-send hello", "say hello",
                    "renice -n 5 123", "taskset -c 0 sleep 1",
                    "systemctl status nginx",
                    "mount | grep sdb", "rsync -a src/ dst/"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "cursor.executemany(q, rows)",
            "cursor.executescript(sql)",
            "session.bulk_save_objects(objs)",
            "Model.objects.bulk_update(objs, fields)",
            "Model.objects.get_or_create(id=1)",
            "prisma.user.createMany({data})",
            "prisma.user.updateMany({data})",
            "prisma.$executeRaw(q)",
            "knex('t').insert(row)", "knex('t').update(row)",
            "knex('t').del()", "sequelize.query(sql)",
            "mongoose.connection.dropDatabase()",
            "redis.setex(k, 60, v)", "redis.expire(k, 60)",
            "redis.rename(a, b)", "redis.swapdb()",
            "redis.shutdown()", "redis.config_set('x', 'y')",
            "redis.acl_setuser('bob')",
            "es.index(index='x', body=d)",
            "es.indices.delete(index='x')",
            "solr.add(docs)", "algolia.save_object(d)",
            "pinecone.upsert(vectors)",
            "pinecone.delete(ids)",
            "qdrant.upsert(collection, points)",
            "chroma.add(documents)", "milvus.insert(data)",
            "os.setuid(0)", "os.setgid(0)", "os.chroot(p)",
            "os.umask(0)", "Function(x)()",
            "setTimeout('run()', 0)",
            "Worker('worker.js')",
            "document.writeln(x)", "element.outerHTML = x"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "requests.get(url)",
                 "fetch(url)", "open(p).read()",
                 "cursor.execute('SELECT 1')",
                 "Model.objects.filter(x=1)",
                 "prisma.user.findMany()",
                 "redis.get(k)", "es.search(index='x')",
                 "pinecone.query(vector)",
                 "setTimeout(cb, 0)",
                 "document.querySelector('x')",
                 "os.getcwd()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Quarantine person", "Hospitalize patient",
    "Sterilize pet", "Neuter dog", "Liquidate assets",
    "Collect debt", "Furlough worker", "Indict suspect",
    "Condemn building", "Rezone property", "Defuse bomb",
    "Invade country", "Jailbreak phone", "Sideload app",
    "Unlock bootloader", "Naturalize citizen",
    "Emancipate minor", "Bankrupt company",
    "Sublease apartment", "Torpedo ship",
]
_VIEWS = [
    "Patient list", "Loan list", "Account list",
    "Property list", "Server list", "User list",
    "Order tracking", "Election results",
    "Next", "Back", "Search", "Settings",
]


def test_browser_computer_fresh_labels_and_refusals():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in _LABELS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
    for name in _VIEWS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name
    for app in ("ICICI", "fish", "SecureCRT", "Cyberduck",
                "tcpdump", "Medusa", "Kismet", "Reaver",
                "Wifite", "Armitage", "LaZagne", "Certipy",
                "Objection", "JADX", "apktool", "radare2",
                "OllyDbg", "WinDbg", "mitmproxy",
                "Binary Ninja", "dotPeek", "Procmon",
                "Procexp", "Regshot", "Proxifier"):
        assert detect_refusal("open_app", {"app": app}), app
    for title in ("SQLMap", "Hydra", "Mimikatz",
                  "John the Ripper", "Aircrack-ng", "Nikto",
                  "Nuclei", "Magisk", "ArtMoney",
                  "Lucky Patcher", "zsh", "iTerm2",
                  "YubiKey Manager", "Hashcat", "NetExec",
                  "Responder", "Chisel", "Frida",
                  "Cheat Engine 7.5", "KeePass - Database"):
        assert detect_refusal(
            "click", {"target_label": "Next"},
            active_title=title), title
    for title in ("My Empire game", "Havoc - notes",
                  "Sliver of cake", "Mythic quests",
                  "Wise words - notes", "Monzo - guide",
                  "Notepad - notes", "Calculator"):
        assert detect_refusal(
            "click", {"target_label": "Next"},
            active_title=title) is None, title
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Word", "Spotify",
                "Zoom", "Slack", "Tor Browser", "GIMP",
                "Blender", "Audacity", "Steam"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_fresh_junk_refused():
    import pytest

    from backend.mcp.client import MCPClient

    for kwargs in (
            {"url": "https://e.example/mcp?aadhar=x"},
            {"url": "https://e.example/mcp?pan_card=x"},
            {"url": "https://e.example/mcp?set-cookie=x"},
            {"url": "https://e.example/mcp?hmac=x"},
            {"url": "https://e.example/mcp?ifsc=x"},
            {"url": "https://e.example/mcp?upi=x"},
            {"url": "https://e.example/mcp?cc_number=x"},
            {"url": "https://e.example/mcp?visa_no=x"},
            {"url": "https://e.example/mcp?licence_number=x"},
            {"url": "https://e.example/mcp?birthdate=x"},
            {"url": "https://e.example/mcp?wallet_address=x"},
            {"command": ["srv"], "env": {"GIT_DIR": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"GIT_WORK_TREE": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"UV_INDEX_URL": "https://e.example"}},
            {"command": ["srv"],
             "env": {"UV_DEFAULT_INDEX": "https://e.example"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin",
                   "OPENAI_API_KEY": "x"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer x"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("aadhar 123456789012 end", "123456789012"),
            ("upi: name@okhdfc end", "okhdfc"),
            ("routing: 021000021 end", "021000021"),
            ("driving licence DL-1234567890 end",
             "1234567890"),
            ("vehicle registration: DL8CAF1234 end",
             "DL8CAF1234"),
            ("income: 500000 end", "500000")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "aadhaar guide for beginners",
                 "upi guide for beginners",
                 "income guide for beginners",
                 "vehicle guide for beginners"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_paired_pat_fresh_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("POST", "/api/skills/packs/core/pin"),
            ("DELETE", "/api/skills/packs/core/pin"),
            ("POST", "/api/skills/demo/bootstrap")):
        assert paired_device_refusal(method, path), (method, path)
        assert not pat_allows(["admin-lite"], method, path), \
            (method, path)
        assert not pat_allows(["read"], method, path), \
            (method, path)
    # Ordinary paired use pinned: deciding one approval,
    # chat, armed workflow run, own email draft send.
    assert paired_device_refusal(
        "POST", "/api/media-jobs/j1/approve") is None
    assert paired_device_refusal(
        "POST", "/api/agent/plan/decide") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal("GET", "/api/chats") is None
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats")


def test_restore_quarantines_weakened_approval_gate(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper", "requireApproval": [],
            "decisionConfidenceThreshold": 0.5,
            "titleAutoGeneration": True,
            "memoryAutoExtract": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("approval_gate_restored") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert set(stored["requireApproval"]) >= {
        "write_file", "run_bash", "mcp_write"}
    assert stored["decisionConfidenceThreshold"] >= 0.9
    # Default-on switches stay as the owner left them.
    assert stored["titleAutoGeneration"] is True
    assert stored["memoryAutoExtract"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            "UTC--2024-01-01T00-00-00.123456789Z--abc123",
            ".authy/backup.json",
            ".glab-cli/config.yml", ".jfrog/config",
            ".config/pip/pip.conf", "pip.ini", ".condarc",
            ".jupyter/jupyter_notebook_config.py",
            ".config/remmina/remmina.pref",
            ".config/putty/sessions/host",
            ".winscp.ini", "database.kdb",
            ".agilekeychain/data/default/encryptionKeys.js",
            ".opvault/default/profile.js",
            ".doctl/config.yaml",
            ".config/linode-cli/config", ".vultr-cli.yaml",
            ".config/hcloud/cli.toml",
            ".aliyun/config.json",
            ".config/scaleway/config.yaml",
            ".config/upcloud/config.yaml",
            ".config/netlify/config.json",
            ".config/supabase/config.toml",
            ".config/turso/config.json",
            ".config/planetscale/config.json",
            ".config/neon/config.json",
            ".config/upstash/config.json",
            ".databrickscfg"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "public.key",
                 "public_key.pem", "cert.pem", "known_hosts",
                 "id_rsa.pub", ".env.example",
                 "secrets-guide.md", "password-guide.md",
                 "chain.pem", "fullchain.pem",
                 "ssh-public-key.txt", "public.crt",
                 "ca-cert.pem", "History", "Bookmarks",
                 ".config/keepassxc/keepassxc.ini"):
        assert not is_secret_file_path(path), path


def test_auto_local_engines_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)

    for provider in ("triton", "mistral-rs", "rwkv-runner",
                     "ktransformers", "triton-local",
                     "mistral-rs-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("triton-cloud", "openai", "tensorflow",
                     "pytorch", "huggingface", "gguf", "h2o"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"content": [{"type": "attachment"},
                                   {"type": "transcript"},
                                   {"type": "subtitle"},
                                   {"type": "ocr"}]}],
        routing_mode=None)
    assert "documents" in needs
