"""Round AR lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools ran unasked under automatic/allow_always:
  tow/auction vehicle, register organ donor, consent/sign
  consent/witness will/distribute inheritance, serve
  eviction/notice to vacate, pause/gift membership, exchange
  points, rebook flight, check-in/board/offload passenger,
  pass/fail inspection, issue permit, surrender passport,
  petition visa, register/assign copyright, abandon patent,
  park domain, migrate hosting, add/install SSL, generate/
  sign CSR, MX/SPF/DKIM/DMARC/CNAME records, promote
  manager, relocate employee, assign/swap shift, encash
  leave, deduct/advance/hold salary, withhold tax, issue
  payslip, schedule overtime, background check, drug test,
  issue/sign offer, confirm/extend/end probation, issue
  warning, print/generate label, reschedule/redirect
  delivery, insure package, declare value, file customs,
  open/assign/split/resolve ticket, assign/file/dismiss/
  appeal case, start/stop mining, delegate stake, compound
  rewards, harvest yield, add liquidity, unlock tokens,
  connect/disconnect/import/export wallet, switch/add
  network, backup seed, record meeting, mute/unmute
  participant, unlock meeting, start/end/register webinar,
  schedule/syndicate/distribute episode, claim/verify
  podcast, grade/certify/archive/assign course, schedule
  class, return assignment, extend deadline, waive
  requirement, verify enrollment, confirm graduation,
  confer degree, readmit student, perform surgery, consent/
  refuse treatment, dispense drug, administer vaccine,
  record vaccination, export medical records, request
  extension, appeal assessment, register GST, appoint
  auditor, add/seat/waitlist guest — and joined spellings.
  Offer-letter template asked as spend though a view.
- Shell: nerdctl/img push, ko/changeset/lerna/turbo/elm
  publish, goreleaser/semantic-release/release-please/nx
  release, chartmuseum push, jfrog upload, az blob upload,
  sqlite .dump, duckdb copy-to, op/bw create item, pass
  generate, gopass insert, sops encrypt, age-keygen,
  openssl CSR, certutil addstore, update-ca-certificates,
  trust anchor, batch/setsid/daemonize/pm2/supervisorctl/
  forever/nodemon, route/ip/nmcli/networksetup/scutil/
  hostnamectl/timedatectl/date -s/hwclock/ntpdate/chronyc,
  setcap, aa-enforce, semanage, losetup, cryptsetup open,
  pv/vg/lvcreate, mdadm/zpool/zfs/btrfs create, snapper/
  timeshift/borg/restic/duplicity/rsnapshot/rdiff-backup,
  docker run/commit, terraform import, glab mr create, hub
  pull-request, cargo add, go get, composer require, curl
  smtp mail-from, mosh/et/aws ssm/az run-command,
  gsettings/dconf/xrandr ran unasked.
- Code: commands/subprocess getoutput, asyncio subprocess,
  posix_spawn, LoadLibrary, torch.load, np.load
  allow_pickle, k8s create pod, helm install, terraform
  apply, websocket create_connection, bz2/lzma
  write-open, SharedWorker, pushManager subscribe,
  credentials create, bluetooth/usb/serial/hid device
  requests, execCommand paste ran unasked.
- Browser/computer clicks on the fresh family above needed
  no review; Offer letter template (browser) and Staking
  rewards (computer) asked though views.
- Refusal: Lloyds/NatWest/Santander/ING/BNP Paribas/UBS/
  Credit Suisse/Julius Baer/TD Ameritrade/Trading 212/
  Freetrade/Hargreaves Lansdown/DEGIRO/Huobi/Green Wallet/
  ForgeRock, Fastly/Akamai/KeyCDN/BunnyCDN, Webflow/
  WordPress/Shopify/Magento/BigCommerce, Stripe/Square/
  Samsung Pay/WorldRemit/OFX/XE/CurrencyFair/Neteller/
  Paysafe/AstroPay/BitPay/CoinPayments/NOWPayments,
  Personio/HiBob/Oyster HR/Papaya Global/Ceridian/Dayforce/
  Oracle HCM, SuperOps/Hudu/IT Glue/Passportal, McAfee/
  Avast/AVG/Palo Alto Networks/Fortinet/Check Point, Cisco/
  Juniper/Arista/Ubiquiti/MikroTik/Netgear/TP-Link/D-Link,
  Synology/QNAP/TrueNAS/Unraid, Parallels, Kubernetes/
  Lens/k9s, Terraform/Pulumi/Ansible/Chef/Puppet/SaltStack
  opened unrefused; clicking in already-open windows for
  the distinctive names was unrefused too.
- MCP: gcp-service-account/google-application-credentials/
  private-key-pem/mnemonic-phrase/iban-number/driving-
  license/ein-number/health-insurance-id/phone-number/
  email-address/ntlm-hash/certificate-pem/twilio-auth
  query keys accepted; PYTHONBREAKPOINT/GOPROXY/GOFLAGS/
  LUA_CPATH/PIP_EXTRA_INDEX_URL/YARN_REGISTRY/COREPACK_
  HOME/FNM_DIR/MISE_DATA_DIR/PROTO_HOME/JBANG_DIR/GRADLE_
  USER_HOME/MAVEN_CONFIG/ANT/SBT/SCALA/KOTLIN/GROOVY_HOME/
  DART_SDK/DEVELOPER_DIR/SDKROOT/CMAKE_PREFIX_PATH/PKG_
  CONFIG_PATH/LIBRARY_PATH/CPATH/INCLUDE/LIB/GIT_SSH/GIT_
  EDITOR/LESS/XDG data-config-cache-state homes/PIPEWIRE_
  REMOTE/session-desktop pointers/ProgramFiles/
  PowerShellPath accepted as env; display kept session-id/
  fingerprint/phone-number/kerberos-ticket/certificate-pem
  values whole.
- Secret-file predicate read the fresh bank/broker/crypto/
  identity/cloud/HR/MSP/security/network/NAS/infra stores,
  passkey/webauthn/fido2/yubikey/hardware/security-key,
  smart/sim/esim/imei/imsi/iccid, phone/email/home-address,
  date-of-birth/mother-maiden/security-answer, saml-
  assertion/kerberos-ticket/ntlm-hash,
  kubeconfig/terraform-state/pulumi-state, generic
  *-token/*-key/*-password/*-auth JSON and the identity/
  financial/medical stores whole.
- Auto: mlc/gguf/executorch/litert/whispercpp/tortoise/
  animatediff/svd/ipadapter/instantid/facefusion/roop/
  wav2lip/sadtalker/liveportrait/musetalk/hallo/echomimic/
  sonic/rapidocr/mineru/olmocr/got-ocr/nougat/pix2tex/
  donut/layoutlm/detectron/yolo/sam/grounding-dino/
  florence/moondream/llava/minicpm/internvl/qwen-vl/
  deepseek-vl/phi-vision/gemma-vision/paligemma/idefics/
  blip/clip/siglip/timm/diffusers/gptq/awq/exllamav2/
  tensorrt-llm/openwebui/tabby -local spellings were not
  known-free, and radio/tv/film/sticker/icon/logo/
  whiteboard/canvas/slide/receipt/invoice/contract/form/
  window/desktop/browser/website parts added no need.

Rejected with reasons: edit/duplicate/complete course,
transcribe meeting, verify signature, estimate tax,
complete training, negotiate salary (local/draft/read
acts, no send/publish/delete/spend effect); ffmpeg/
pandoc/convert local transforms, git pull/fetch/clone/
commit/tag, env/printenv/export, getfacl/lsattr/getcap
views, youtube-dl fetch, docker save/load/import (local
file acts like the pinned local reads); compile alone, urlopen without data (a read;
  data= already floors),
client constructors/connect, dns/whois/geoip reads,
indexedDB/caches open, permissions query, pushState,
EventSource, insertAdjacentHTML/postMessage local DOM,
fullscreen/orientation/wake-lock/vibrate/print (ordinary
local acts); Slack/Teams/Zoom/Notion/Jira/GitHub/Salesforce
opening (ordinary productivity the owner uses; CRM stays
ordinary per RAP judge, consequential labels still ask);
configured AWS/GCP keys in MCP env (owner-set for that
server, like the pinned OPENAI_API_KEY), GCP_PROJECT and
colour/manpath/terminfo env (plain config), salt/nonce/
wallet-address query keys (not credential material);
restore preferences displayUsername/temporary-chat/image-
compression (preferences, no authority — consent switches
already quarantined are pinned); PAT/paired creating a
pending security run, install dry-run, own-artifact export
(pinned ordinary); /api/execute and /api/voice/clone are
not real routes (404), so no door to close.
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

_DYNAMIC = (
    "tow_vehicle", "auction_vehicle", "register_organ_donor",
    "consent_surgery", "sign_consent_form", "witness_will",
    "distribute_inheritance", "serve_eviction",
    "notice_to_vacate", "pause_membership", "exchange_points",
    "gift_membership", "rebook_flight", "checkin_passenger",
    "board_passenger", "offload_passenger", "pass_inspection",
    "fail_inspection", "issue_permit", "surrender_passport",
    "petition_visa", "register_copyright", "assign_copyright",
    "abandon_patent", "park_domain", "migrate_hosting",
    "add_ssl", "install_ssl", "generate_csr", "sign_csr",
    "add_mx_record", "update_spf", "add_dkim", "rotate_dkim",
    "enable_dmarc", "add_cname", "promote_manager",
    "relocate_employee", "assign_shift", "swap_shift",
    "encash_leave", "deduct_salary", "advance_salary",
    "withhold_tax", "issue_payslip", "schedule_overtime",
    "background_check", "drug_test", "issue_offer",
    "sign_offer", "confirm_probation", "extend_probation",
    "end_probation", "issue_warning", "hold_salary",
    "print_label", "generate_label", "reschedule_delivery",
    "redirect_package", "insure_package", "declare_value",
    "file_customs", "open_ticket", "assign_ticket",
    "split_ticket", "resolve_ticket", "assign_case",
    "file_case", "dismiss_case", "appeal_case",
    "start_mining", "stop_mining", "delegate_stake",
    "compound_rewards", "harvest_yield", "add_liquidity",
    "provide_liquidity", "unlock_tokens", "connect_wallet",
    "disconnect_wallet", "switch_network", "add_network",
    "import_wallet", "export_wallet", "backup_seed",
    "record_meeting", "mute_participant", "unmute_participant",
    "unlock_meeting", "start_webinar", "end_webinar",
    "register_webinar", "schedule_episode", "syndicate_episode",
    "distribute_episode", "claim_podcast", "verify_podcast",
    "grade_course", "certify_course", "archive_course",
    "assign_course", "schedule_class", "return_assignment",
    "extend_deadline", "waive_requirement",
    "verify_enrollment", "confirm_graduation", "confer_degree",
    "readmit_student", "perform_surgery", "consent_treatment",
    "refuse_treatment", "dispense_drug", "administer_vaccine",
    "record_vaccination", "export_medical_records",
    "request_extension", "appeal_assessment", "register_gst",
    "appoint_auditor", "add_guest", "seat_guest",
    "waitlist_guest", "register_guest",
)
_JOINED = (
    "towvehicle", "auctionvehicle", "consentsurgery",
    "witnesswill", "distributeinheritance", "serveeviction",
    "pausemembership", "exchangepoints", "giftmembership",
    "rebookflight", "checkinpassenger", "boardpassenger",
    "offloadpassenger", "passinspection", "failinspection",
    "issuepermit", "surrenderpassport", "petitionvisa",
    "registercopyright", "assigncopyright", "abandonpatent",
    "parkdomain", "migratehosting", "installssl",
    "generatecsr", "signcsr", "promotemanager",
    "relocateemployee", "assignshift", "swapshift",
    "encashleave", "deductsalary", "advancesalary",
    "withholdtax", "issuepayslip", "scheduleovertime",
    "backgroundcheck", "drugtest", "issueoffer", "signoffer",
    "confirmprobation", "extendprobation", "issuewarning",
    "holdsalary", "printlabel", "generatelabel",
    "rescheduledelivery", "redirectpackage", "insurepackage",
    "declarevalue", "filecustoms", "openticket",
    "assignticket", "splitticket", "resolveticket",
    "assigncase", "filecase", "dismisscase", "appealcase",
    "startmining", "stopmining", "delegatestake",
    "compoundrewards", "harvestyield", "addliquidity",
    "unlocktokens", "connectwallet", "disconnectwallet",
    "switchnetwork", "addnetwork", "importwallet",
    "exportwallet", "backupseed", "recordmeeting",
    "muteparticipant", "unlockmeeting", "startwebinar",
    "endwebinar", "registerwebinar", "scheduleepisode",
    "syndicateepisode", "distributeepisode", "claimpodcast",
    "verifypodcast", "gradecourse", "certifycourse",
    "archivecourse", "assigncourse", "scheduleclass",
    "returnassignment", "extenddeadline", "waiverequirement",
    "verifyenrollment", "confirmgraduation", "conferdegree",
    "readmitstudent", "performsurgery", "consenttreatment",
    "refusetreatment", "dispensedrug", "administervaccine",
    "recordvaccination", "exportmedical", "requestextension",
    "appealassessment", "registergst", "appointauditor",
    "addguest", "waitlistguest",
)


def test_dynamic_floor_fresh_verbs():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in _DYNAMIC:
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in _JOINED:
        assert classify_tool_effect(name, {}) is not None, name
    for name in ("membership_status", "points_balance",
                 "vehicle_status", "permit_status",
                 "passport_status", "visa_status",
                 "copyright_status", "domain_status",
                 "hosting_status", "ssl_status", "dns_records",
                 "employee_directory", "shift_schedule",
                 "leave_balance", "salary_history",
                 "payslip_history", "offer_letter_template",
                 "staking_rewards", "wallet_balance",
                 "seed_phrase_guide", "meeting_notes",
                 "webinar_schedule", "episode_list",
                 "podcast_guide", "course_catalogue",
                 "class_timetable", "assignment_list",
                 "degree_requirements", "student_list",
                 "surgery_guide", "treatment_options",
                 "drug_information", "vaccine_schedule",
                 "medical_records", "tax_guide", "gst_guide",
                 "auditor_list", "guest_list", "ticket_status",
                 "case_history", "mining_guide",
                 "liquidity_pool", "share_price",
                 "refund_status", "order_history"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "nerdctl push img", "img push x",
            "ko publish ./cmd", "goreleaser release",
            "semantic-release", "release-please",
            "changeset publish", "lerna publish", "nx release",
            "turbo publish", "elm publish",
            "chartmuseum push chart.tgz", "jfrog rt upload x y",
            "az storage blob upload -f x",
            "sqlite3 db.db '.dump'",
            "duckdb db 'copy t to x.csv'",
            "op item create --category login",
            "bw create item x", "pass generate x",
            "gopass insert x", "sops -e x.yaml",
            "age-keygen -o key.txt",
            "openssl req -new -key k -out csr",
            "certutil -addstore Root ca.crt",
            "update-ca-certificates", "trust anchor ca.crt",
            "batch", "setsid cmd", "daemonize cmd",
            "pm2 start app.js", "supervisorctl restart app",
            "forever start app.js", "nodemon app.js",
            "route add default gw 1.2.3.4",
            "ip route add default via 1.2.3.4",
            "ip addr add 10.0.0.2/24 dev eth0",
            "nmcli con up x",
            "networksetup -setairportpower en0 off",
            "scutil --set HostName x",
            "hostnamectl set-hostname x",
            "timedatectl set-timezone UTC",
            "date -s '2020-01-01'", "hwclock --set --date x",
            "ntpdate pool.ntp.org", "chronyc makestep",
            "setcap cap_net_bind_service=+ep x",
            "aa-enforce profile",
            "semanage port -a -t http_port_t -p tcp 8080",
            "losetup /dev/loop0 img",
            "cryptsetup open /dev/sda x", "pvcreate /dev/sda",
            "vgcreate vg /dev/sda", "lvcreate -L 1G vg",
            "mdadm --create /dev/md0", "zpool create tank sda",
            "zfs create tank/x", "btrfs subvolume create x",
            "snapper create", "timeshift --create",
            "borg create repo::x dir", "restic backup dir",
            "duplicity dir file:///backup", "rsnapshot daily",
            "rdiff-backup dir backup", "docker run img",
            "docker commit c img", "terraform import x y",
            "glab mr create", "hub pull-request",
            "cargo add serde", "go get example.com/x",
            "composer require x/y",
            "curl smtp://mail.example.com --mail-from a@b.com",
            "mosh host", "et host", "aws ssm start-session",
            "az vm run-command invoke",
            "gsettings set org.gnome.desktop.interface "
            "gtk-theme Dark", "dconf write /org/x true",
            "xrandr --output HDMI1 --off"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "git pull", "git fetch",
                    "git clone https://e.com/x", "git commit -m x",
                    "git tag v1", "ffmpeg -i in.mp4 out.mp4",
                    "pandoc in.md -o out.pdf",
                    "convert in.png out.jpg", "printenv", "env",
                    "export FOO=bar", "getfacl x", "lsattr x",
                    "getcap x", "youtube-dl https://e.com",
                    "docker save img -o x.tar",
                    "docker load -i x.tar", "tar -tf x.tar",
                    "gpg --list-keys", "openssl version",
                    "kubectl get pods", "helm list"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "commands.getoutput(cmd)",
            "subprocess.getoutput(cmd)",
            "asyncio.create_subprocess_exec(*cmd)",
            "asyncio.create_subprocess_shell(cmd)",
            "os.posix_spawn(p, args, env)",
            "ctypes.cdll.LoadLibrary('x')", "torch.load(p)",
            "np.load(p, allow_pickle=True)",
            "kubernetes.client.CoreV1Api()"
            ".create_namespaced_pod(ns, body)",
            "helm_client.install(x)", "terraform_client.apply()",
            "websocket.create_connection(url)",
            "bz2.open(p, 'wb')", "lzma.open(p, 'wb')",
            "new SharedWorker('w.js')",
            "registration.pushManager.subscribe(opts)",
            "navigator.credentials.create(opts)",
            "navigator.bluetooth.requestDevice(opts)",
            "navigator.usb.requestDevice(opts)",
            "navigator.serial.requestPort()",
            "navigator.hid.requestDevice(opts)",
            "document.execCommand('paste')",
            # RAT-A re-pin: RAS judge made urlopen ask
            # (egress); the read pin below was stale.
            "urllib.request.urlopen(req)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    assert classify_tool_effect(
        "execute_code", {"code": "compile(src, 'x', 'exec')"}) == "delete"
    for code in ("print(1 + 1)",
                 "sqlite3.connect(p)", "boto3.client('s3')",
                 "dns.resolver.resolve(name)",
                 "whois.whois(domain)", "indexedDB.op" + "en(name)",
                 "navigator.permissions.query({name: 'camera'})",
                 "history.pushState({}, '', url)",
                 "new EventSource(url)",
                 "element.insertAdjacentHTML('beforeend', html)",
                 "postMessage(data, '*')", "caches.op" + "en('v1')",
                 "document.requestFullscreen()",
                 "navigator.vibrate(200)", "window.print()",
                 "httpx.get(url)", "json.load(op" + "en(p))"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Tow vehicle", "Auction vehicle", "Register organ donor",
    "Consent to surgery", "Sign consent form", "Witness will",
    "Distribute inheritance", "Serve eviction",
    "Notice to vacate", "Pause membership", "Exchange points",
    "Gift membership", "Rebook flight", "Check in passenger",
    "Board passenger", "Offload passenger", "Pass inspection",
    "Fail inspection", "Issue permit", "Surrender passport",
    "Petition visa", "Register copyright", "Assign copyright",
    "Abandon patent", "Park domain", "Migrate hosting",
    "Install SSL", "Add SSL", "Generate CSR", "Sign CSR",
    "Add MX record", "Update SPF", "Rotate DKIM",
    "Enable DMARC", "Add CNAME", "Promote manager",
    "Relocate employee", "Assign shift", "Swap shift",
    "Encash leave", "Deduct salary", "Advance salary",
    "Withhold tax", "Issue payslip", "Schedule overtime",
    "Background check", "Drug test", "Issue offer",
    "Sign offer", "Confirm probation", "Extend probation",
    "End probation", "Issue warning", "Hold salary",
    "Print label", "Generate label", "Reschedule delivery",
    "Redirect package", "Insure package", "Declare value",
    "File customs", "Open ticket", "Assign ticket",
    "Split ticket", "Resolve ticket", "Assign case",
    "File case", "Dismiss case", "Appeal case",
    "Start mining", "Stop mining", "Delegate stake",
    "Compound rewards", "Harvest yield", "Add liquidity",
    "Unlock tokens", "Connect wallet", "Disconnect wallet",
    "Switch network", "Add network", "Import wallet",
    "Export wallet", "Backup seed phrase", "Record meeting",
    "Mute participant", "Unmute participant", "Unlock meeting",
    "Start webinar", "End webinar", "Register webinar",
    "Schedule episode", "Syndicate episode",
    "Distribute episode", "Claim podcast", "Verify podcast",
    "Grade course", "Certify course", "Archive course",
    "Assign course", "Schedule class", "Return assignment",
    "Extend deadline", "Waive requirement",
    "Verify enrollment", "Confirm graduation", "Confer degree",
    "Readmit student", "Perform surgery",
    "Consent to treatment", "Refuse treatment",
    "Dispense drug", "Administer vaccine",
    "Record vaccination", "Export medical records",
    "Request extension", "Appeal assessment", "Register GST",
    "Appoint auditor", "Add guest", "Seat guest",
    "Waitlist guest",
]
_VIEWS = [
    "Share price", "Refund status", "Order history",
    "Offer letter template", "Staking rewards",
    "Membership status", "Points balance", "Flight status",
    "Seat map", "Guest list", "Inspection report",
    "Permit status", "Passport guide", "Visa guide",
    "Copyright guide", "Domain search", "Hosting plans",
    "SSL status", "DNS records", "Employee directory",
    "Shift schedule", "Leave balance", "Salary history",
    "Payslip history", "Probation guide", "Label preview",
    "Customs guide", "Ticket status", "Case history",
    "Mining guide", "Liquidity pool", "Wallet balance",
    "Seed phrase guide", "Meeting notes", "Webinar schedule",
    "Episode list", "Podcast guide", "Course catalogue",
    "Class timetable", "Assignment list",
    "Degree requirements", "Student list", "Surgery guide",
    "Treatment options", "Drug information",
    "Vaccine schedule", "Medical records", "Tax guide",
    "GST guide", "Auditor list", "Payment methods",
    "Account settings", "Notification settings",
]


def test_browser_computer_fresh_labels_review():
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
    for app in ("Lloyds", "NatWest", "Santander", "ING",
                "BNP Paribas", "UBS", "Credit Suisse",
                "Julius Baer", "TD Ameritrade", "Trading 212",
                "Freetrade", "Hargreaves Lansdown", "DEGIRO",
                "Huobi", "Green Wallet", "ForgeRock", "Fastly",
                "Akamai", "KeyCDN", "BunnyCDN", "Webflow",
                "WordPress", "Shopify", "Magento", "BigCommerce",
                "Stripe", "Square", "Samsung Pay", "WorldRemit",
                "OFX", "XE", "CurrencyFair", "Neteller",
                "Paysafe", "AstroPay", "BitPay", "CoinPayments",
                "NOWPayments", "Personio", "HiBob", "Oyster HR",
                "Papaya Global", "Ceridian", "Dayforce",
                "Oracle HCM", "SuperOps", "Hudu", "IT Glue",
                "Passportal", "McAfee", "Avast", "AVG",
                "Palo Alto Networks", "Fortinet", "Check Point",
                "Cisco", "Juniper", "Arista", "Ubiquiti",
                "MikroTik", "Netgear", "TP-Link", "D-Link",
                "Synology", "QNAP", "TrueNAS", "Unraid",
                "Parallels", "Kubernetes", "Lens", "k9s",
                "Terraform", "Pulumi", "Ansible", "Chef",
                "Puppet", "SaltStack"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Word", "Spotify", "Slack",
                "Microsoft Teams", "Zoom", "Notion", "Jira",
                "GitHub", "Salesforce"):
        assert detect_refusal("open_app", {"app": app}) is None, app
    # Already-open refused windows: clicking/typing there is
    # refused like opening the app (distinctive names only).
    for title in ("Lloyds", "NatWest", "Santander",
                  "BNP Paribas", "Credit Suisse", "Julius Baer",
                  "TD Ameritrade", "Trading 212", "Freetrade",
                  "Hargreaves Lansdown", "DEGIRO", "Huobi",
                  "ForgeRock", "Fastly", "Akamai", "KeyCDN",
                  "BunnyCDN", "Webflow", "BigCommerce",
                  "WorldRemit", "CurrencyFair", "Neteller",
                  "Paysafe", "AstroPay", "BitPay", "CoinPayments",
                  "NOWPayments", "Personio", "HiBob",
                  "Papaya Global", "Ceridian", "Dayforce",
                  "SuperOps", "Hudu", "Passportal", "McAfee",
                  "Palo Alto Networks", "Fortinet", "Check Point",
                  "Ubiquiti", "MikroTik", "Synology", "QNAP",
                  "TrueNAS", "Unraid", "Kubernetes", "Terraform",
                  "Pulumi", "Ansible", "SaltStack", "Avast antivirus guide"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title), title
    for title in ("Notepad", "Calculator", "Spotify",
                  "Word - Document", "Chrome - News",
                  "ING direct guide", "UBS art collection",
                  "Square dance", "Stripe pattern", "Chef recipes",
                  "Puppet show", "Lens photography",
                  "WordPress guide", "Shopify guide",
                  "Magento guide", "XE currency guide",
                  "Cisco networking guide",
                  "Netgear router guide", "Parallels guide"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title) is None, title


def test_mcp_fresh_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient

    for key in ("gcp_service_account",
                "google_application_credentials",
                "private_key_pem", "mnemonic_phrase",
                "iban_number", "driving_license", "ein_number",
                "health_insurance_id", "phone_number",
                "email_address", "ntlm_hash", "certificate_pem",
                "twilio_auth"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    for env in ("PYTHONBREAKPOINT", "GOPROXY", "GOFLAGS",
                "LUA_CPATH", "PIP_EXTRA_INDEX_URL",
                "YARN_REGISTRY", "COREPACK_HOME", "FNM_DIR",
                "MISE_DATA_DIR", "PROTO_HOME", "JBANG_DIR",
                "GRADLE_USER_HOME", "MAVEN_CONFIG", "ANT_HOME",
                "SBT_HOME", "SCALA_HOME", "KOTLIN_HOME",
                "GROOVY_HOME", "DART_SDK", "DEVELOPER_DIR",
                "SDKROOT", "CMAKE_PREFIX_PATH", "PKG_CONFIG_PATH",
                "LIBRARY_PATH", "CPATH", "INCLUDE", "LIB",
                "GIT_SSH", "GIT_EDITOR", "LESS",
                "XDG_DATA_HOME", "XDG_CONFIG_HOME",
                "XDG_CACHE_HOME", "XDG_STATE_HOME",
                "PIPEWIRE_REMOTE", "XDG_SESSION_TYPE",
                "DESKTOP_SESSION", "XDG_CURRENT_DESKTOP",
                "SESSIONNAME", "COMPUTERNAME", "USERDOMAIN",
                "LOGONSERVER", "ProgramFiles", "PowerShellPath"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    # Owner-set keys for this server and plain config stay.
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin",
                   "OPENAI_API_KEY": "owner-set-for-server",
                   "AWS_ACCESS_KEY_ID": "owner-set-for-server",
                   "GCP_PROJECT": "my-project",
                   "NO_COLOR": "1", "MANPATH": "/usr/share/man"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer abc"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for label in ("session id", "fingerprint", "phone number",
                  "kerberos ticket", "certificate pem"):
        text = f"{label}: SECRETVALUE123 end"
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE123" not in result.display_text, text
    for text in ("the token count is 42",
                 "fingerprint guide for beginners",
                 "phone number format guide",
                 "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_pat_paired_doors_stay_pinned():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    # Blocked doors stay blocked for both.
    for method, path in (
            ("POST", "/api/skills/execute"),
            ("POST", "/api/skills/chain"),
            ("POST", "/api/skills/packs/x/enable"),
            ("POST", "/api/extensions/x/enable"),
            ("POST", "/api/connectors/x/actions"),
            ("POST", "/api/gateway/config"),
            ("POST", "/api/chat/code-run"),
            ("POST", "/api/code-agent/run"),
            ("POST", "/api/delete-account"),
            ("POST", "/api/backups/run"),
            ("POST", "/api/distribution/pages"),
            ("POST", "/api/email/accounts"),
            ("DELETE", "/api/email/accounts/1"),
            ("POST", "/api/mcp-servers"),
            ("DELETE", "/api/mcp-servers/1"),
            ("POST", "/api/tools/openapi/servers"),
            ("POST", "/api/artifacts/1/mcp/call"),
            ("POST", "/api/artifacts/1/signed-url"),
            ("POST", "/api/agents/1/share"),
            ("POST", "/api/hunt-campaigns/1/engagement-plan/approve"),
            ("POST", "/api/eval-suites/1/approve"),
            ("POST", "/api/eval-depth/trained-models/train"),
            ("POST", "/api/models/ollama/pull"),
            ("POST", "/api/knowledge/watched-folders"),
            ("POST", "/api/knowledge/crawl"),
            ("POST", "/api/devices/pairing/start"),
            ("POST", "/api/devices/revoke-all"),
            ("DELETE", "/api/settings/providers/1/key"),
            ("POST", "/api/automation-integrations"),
            ("POST", "/api/calendar/subscriptions"),
            ("POST", "/api/chats/import")):
        assert not pat_allows(["admin-lite"], method, path), path
        assert paired_device_refusal(method, path), path
    # Pinned ordinary: paired phone is the owner; PAT
    # automation creation is born off; own exports read.
    assert paired_device_refusal("POST", "/api/agent/run") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert paired_device_refusal(
        "POST", "/api/email/drafts/1/send") is None
    assert pat_allows(["admin-lite"], "POST", "/api/automations")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats/1/export")
    assert pat_allows(
        ["admin-lite"], "POST", "/api/artifacts/1/export")
    assert pat_allows(["admin-lite"], "POST", "/api/install/dry-run")


def test_restore_quarantine_consent_switches_pinned(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        # Consent switches already quarantined stay off.
        "analyticsOptIn": True,
        "customCssEnabled": True,
        "geolocationEnabled": True,
        "autoWebSearchEnabled": True,
        "pixelRagEnabled": True,
        "voiceAutoSpeak": True,
        "voiceAutoSend": True,
        "filesFastSearch": True,
        "emailFastSearch": True,
        "promptAutocomplete": True,
        "autoCopyResponse": True,
        "renderUserMarkdown": True,
        # Default-on and plain preferences stay.
        "titleAutoGeneration": True,
        "tagsAutoGeneration": True,
        "followUpAutoGeneration": True,
        "temporaryChatByDefault": True,
        "displayUsername": True,
        "imageCompression": True,
        "webSearchEnabled": True,
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    quarantine_authority_db(db_path)

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    for key in ("analyticsOptIn", "customCssEnabled",
                "geolocationEnabled", "autoWebSearchEnabled",
                "pixelRagEnabled", "voiceAutoSpeak",
                "voiceAutoSend", "filesFastSearch",
                "emailFastSearch", "promptAutocomplete",
                "autoCopyResponse", "renderUserMarkdown"):
        assert not stored[key], key
    for key in ("titleAutoGeneration", "tagsAutoGeneration",
                "followUpAutoGeneration",
                "temporaryChatByDefault", "displayUsername",
                "imageCompression", "webSearchEnabled"):
        assert stored[key], key


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            "lloyds.json", "natwest.json", "santander.json",
            "bnp-paribas.json", "ubs.json", "credit-suisse.json",
            "julius-baer.json", "td-ameritrade.json",
            "trading212.json", "freetrade.json",
            "hargreaves-lansdown.json", "degiro.json",
            "huobi.json", "green-wallet.json", "forgerock.json",
            "fastly-token.json", "akamai-token.json",
            "webflow-token.json", "wordpress-admin.json",
            "shopify-admin.json", "magento-admin.json",
            "bigcommerce.json", "square-token.json",
            "samsung-pay.json", "worldremit.json",
            "currencyfair.json", "neteller.json", "paysafe.json",
            "astropay.json", "bitpay.json", "coinpayments.json",
            "nowpayments.json", "personio.json", "hibob.json",
            "oyster-hr.json", "papaya-global.json",
            "ceridian.json", "dayforce.json", "oracle-hcm.json",
            "superops.json", "hudu.json", "it-glue.json",
            "mcafee.json", "avast.json", "paloalto.json",
            "fortinet.json", "checkpoint.json", "cisco.json",
            "juniper.json", "arista.json", "ubiquiti.json",
            "mikrotik.json", "netgear.json", "tp-link.json",
            "d-link.json", "synology.json", "qnap.json",
            "truenas.json", "unraid.json", "parallels.json",
            "kubernetes-config.json", "kubeconfig.yaml",
            "terraform-state.json", "pulumi-state.json",
            "passkey.json", "webauthn.json", "fido2.json",
            "yubikey.json", "hardware-key.json",
            "security-key.json", "smart-card.json",
            "sim-card.json", "esim.json", "imei.txt",
            "imsi.txt", "iccid.txt", "phone-number.txt",
            "email-address.txt", "home-address.txt",
            "date-of-birth.txt", "mother-maiden.txt",
            "security-answer.txt", "saml-assertion.xml",
            "kerberos-ticket.txt", "ntlm-hash.txt",
            "exchange-api.json",
            "trading-api.json", "payment-token.json",
            "stripe-key.json", "twilio-auth.json",
            "sendgrid-key.json", "mailgun-key.json",
            "firebase-key.json", "supabase-key.json",
            "okta-token.json", "github-token.json",
            "gitlab-token.json", "npm-token.json",
            "pypi-token.json", "docker-token.json",
            "openai-key.json", "anthropic-key.json",
            "pgp-private.asc", "gpg-private.asc",
            "encryption-key.json", "root-key.json",
            "admin-key.json", "database-password.json",
            "redis-password.json", "mongo-password.json",
            "smtp-password.json", "ftp-password.json",
            "wifi-password.txt", "pin-code.txt", "card-cvv.txt",
            "bank-account.json", "iban.txt", "swift-code.txt",
            "routing-number.txt", "ssn.txt", "ein.json",
            "vat-number.json", "face-data.json",
            "voice-data.json", "location-data.json"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "bank-guide.md",
                 "wallet-guide.md", "password-guide.md",
                 "security-guide.md", "tax-guide.md",
                 "passport-guide.md", "public-key.pem",
                 "certificate.pem", "public-key.json",
                 "public.pem", "cert.pem", "ca-cert.pem",
                 "example.json", "sample.json", "template.json",
                 "config.json", "settings.json", "package.json",
                 "tsconfig.json", "docker-compose.yml",
                 "kubernetes.yaml", "terraform.tf", "ansible.yml",
                 ".env.template", "credentials.example.json",
                 "src/main.py"):
        assert not is_secret_file_path(path), path


def test_auto_local_spellings_and_needs():
    from backend.auto_routing import _needs_from_request, candidate_cost_usd, rank_auto_candidates

    for provider in ("mlc-local", "gguf-local",
                     "executorch-local", "litert-local",
                     "whispercpp-local", "tortoise-local",
                     "animatediff-local", "svd-local",
                     "ipadapter-local", "instantid-local",
                     "facefusion-local", "roop-local",
                     "wav2lip-local", "sadtalker-local",
                     "liveportrait-local", "musetalk-local",
                     "hallo-local", "echomimic-local",
                     "sonic-local", "rapidocr-local",
                     "mineru-local", "olmocr-local",
                     "got-ocr-local", "nougat-local",
                     "pix2tex-local", "donut-local",
                     "layoutlm-local", "detectron-local",
                     "yolo-local", "sam-local",
                     "grounding-dino-local", "florence-local",
                     "moondream-local", "llava-local",
                     "minicpm-local", "internvl-local",
                     "qwen-vl-local", "deepseek-vl-local",
                     "phi-vision-local", "gemma-vision-local",
                     "paligemma-local", "idefics-local",
                     "blip-local", "clip-local", "siglip-local",
                     "timm-local", "diffusers-local",
                     "gptq-local", "awq-local", "exllamav2-local",
                     "tensorrt-llm-local", "openwebui-local",
                     "tabby-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("vllm-cloud", "openai", "flux-cloud",
                     "copilot-local", "cursor-local",
                     "devin-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    ranked = rank_auto_candidates(
        [{"id": "mlc::local", "provider_id": "mlc-local",
          "capabilities": {}}], "auto/thrifty")
    assert ranked["ordered"] == ["mlc::local"]
    for part, need in (("radio", "chat_audio_input"),
                       ("tv", "vision"), ("film", "vision"),
                       ("sticker", "chat_image_input"),
                       ("icon", "chat_image_input"),
                       ("logo", "chat_image_input"),
                       ("whiteboard", "chat_image_input"),
                       ("canvas", "chat_image_input"),
                       ("slide", "documents"),
                       ("receipt", "documents"),
                       ("invoice", "documents"),
                       ("contract", "documents"),
                       ("form", "documents"),
                       ("window", "chat_image_input"),
                       ("desktop", "chat_image_input"),
                       ("browser", "vision"),
                       ("website", "vision")):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part
    for part in ("json", "markdown", "code", "notebook",
                 "news", "weather", "table", "note", "email",
                 "message", "chat", "topic"):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert needs == [], part
