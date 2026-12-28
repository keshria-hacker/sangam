"""Round AS lane A: controller/agent/browser/MCP/model/file floors.

Brief/invariants: typed prompt never lost; email never
auto-sends; automations born off; delete/publish/spend/send
always ask (never Always); restore never revives authority;
reads/views stay ordinary. Reproduced before the fix
(mock/local, no live provider):
- Dynamic tools ran unasked under automatic/allow_always:
  disconnect electricity, hotlist card, issue chequebook,
  convert to EMI, initiate NEFT/RTGS/IMPS, writeoff/
  restructure loan, gift deed, activate eSIM, disconnect
  broadband, install fiber, apply/surrender connection,
  increase load, change meter, apply driving licence/birth/
  income/caste certificate, register shop/society/trust/
  partnership, dissolve society, add director/rider,
  convert policy, schedule dialysis, promote student,
  award/disburse scholarship, collect fees, allot/vacate
  hostel, file suit, serve summons, issue warrant,
  pronounce judgment, register FIR, vest options, clawback
  bonus, create namespace, resize disk, claim airdrop,
  create multisig, add signer, private/unlist video,
  schedule premiere, memorialize account — and joined
  spellings of the wider banking/telecom/utility/govt/
  legal/HR/devops/crypto/commerce/media family.
- Shell: glab release/ci, nft add rule, redis-cli
  bgsave/save, codesign, dism enable-feature, doctl/
  linode/vultr/hcloud/openstack create, helm repo add,
  docker/podman volume create ran unasked. Code: os.kill/
  killpg, pthread_kill, socket connect, firestore set,
  showSaveFilePicker, vm runIn*Context, imap delete,
  playwright/selenium click, keyboard press_and_release,
  ctypes.windll, winreg create/delete ran unasked.
- Browser/computer clicks on the fresh family needed no
  review on one or both surfaces (update nominee, unfreeze
  account, enroll/cancel autopay, release mortgage, pledge
  securities, refer patient, admit student, waive fees,
  cancel bail, close FIR, deport person, exercise options,
  cordon node, encrypt volume, unstake/bridge tokens, list
  NFT, verify seller/account, hold/release payout,
  copyright strike, start/end livestream, port mobile
  number, apply home loan, change tariff plan, apply
  passport renewal, open demat, create access key, ...).
- Refusal: Fifth Third/BMO/Netlify/Vercel/Heroku/Render
  opened unrefused; clicking in already-open Zerodha/
  Groww/OKX/Auth0/OneLogin/Ping Identity/DigitalOcean/
  Linode/Vultr/ADP/Deel/Netlify/Vercel/Heroku windows was
  unrefused too.
- MCP: credit/debit-card-number, retina-scan, medical-
  record-number, prescription-id, salary-amount, tax-
  return-id, gps-coordinates, mac-address, serial-number,
  device-imei query keys accepted; JAVA_OPTS/PGDATA/
  AIRFLOW_HOME/DBT_PROFILES_DIR/CLOUDSDK_CONFIG/
  CommonProgramFiles accepted as env; display kept salary
  amount/gps coordinates/imei number/mac address whole.
- Secret-file predicate read deel/bamboohr/sentry-dsn/
  credit-card-statement/form16/loan-agreement/property-
  deed/sale-deed/credit-report/cibil-report whole.
- Auto: librechat/open-webui/swarmui/kohya/onnxruntime/
  dia/orpheus/canary/speechbrain/funasr/sensevoice/
  qwen-image/hunyuan-video/wan-video -local spellings were
  not known-free, and flowchart/mindmap/scanner/xray/mri/
  ultrasound/ecg/calendar/prescription/resume/certificate/
  marksheet/passport/aadhaar parts added no need.
- PAT/paired doors: an admin-lite PAT could flip
  autoWebSearchEnabled (auto-send shortened queries out),
  defaultUploadMode=full, contextCompression and
  responseCache in the settings blob — the restore-
  quarantine consent twins the blob guard missed; a paired
  phone could PUT /user/personalization (custom CSS /
  prompts / location) where a PAT already could not.
- Restore: security-catalog tool enablement and the
  contextCompression/responseCache consent switches came
  back live from a restored backup.

Rejected with reasons: Datadog/New Relic/Sentry/Grafana
(monitoring stays ordinary, RAP judge precedent),
Lattice/Lever/Greenhouse (ordinary productivity; hiring
labels still ask), Monzo/Wise/N26/Starling/Chime/SoFi/
Railway/Render already-open titles (ordinary words in a
title; refused on open), driver.get navigation and
showOpenFilePicker (reads), terminal part need (text),
owner-set MCP server keys in env and HOME/PATH/LC_ALL
(plain process config, pinned), routine/agent template
instantiate (born off / always-ask templates, pinned
ordinary), preset apply/undo and security-catalog enable
(already refused for PAT and paired, pinned below).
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
    'activate_sim', 'port_mobile_number', 'disconnect_electricity',
    'transfer_property', 'register_deed', 'apply_home_loan',
    'foreclose_loan', 'prepay_loan', 'open_fixed_deposit',
    'close_fixed_deposit', 'add_nominee', 'update_nominee', 'freeze_account',
    'unfreeze_account', 'block_card', 'unblock_card', 'hotlist_card',
    'issue_chequebook', 'stop_cheque', 'activate_credit_card',
    'increase_credit_limit', 'convert_to_emi', 'enroll_autopay',
    'cancel_autopay', 'add_beneficiary', 'delete_beneficiary',
    'initiate_neft', 'initiate_rtgs', 'initiate_imps', 'approve_loan',
    'disburse_loan', 'writeoff_loan', 'settle_loan', 'restructure_loan',
    'auction_property', 'evict_tenant', 'register_lease', 'terminate_lease',
    'renew_lease', 'transfer_ownership', 'gift_deed', 'mortgage_property',
    'release_mortgage', 'activate_esim', 'deactivate_sim', 'swap_sim',
    'buy_data_pack', 'change_tariff_plan', 'disconnect_broadband',
    'install_fiber', 'apply_new_connection', 'transfer_connection',
    'surrender_connection', 'increase_load', 'change_meter', 'cancel_flight',
    'reschedule_flight', 'upgrade_seat', 'add_baggage', 'purchase_baggage',
    'claim_refund', 'cancel_hotel', 'modify_booking',
    'apply_driving_licence', 'renew_driving_licence',
    'transfer_vehicle_registration', 'apply_birth_certificate',
    'register_marriage', 'apply_passport_renewal',
    'apply_income_certificate', 'apply_caste_certificate', 'register_shop',
    'apply_trade_licence', 'renew_trade_licence', 'pay_property_tax',
    'register_society', 'dissolve_society', 'register_trust',
    'register_partnership', 'add_director', 'remove_director',
    'allot_shares', 'transfer_shares', 'buyback_shares', 'declare_dividend',
    'pay_dividend', 'issue_bonus_shares', 'split_shares', 'pledge_shares',
    'open_demat', 'close_demat', 'freeze_demat', 'place_order',
    'cancel_order', 'modify_order', 'exercise_option', 'pledge_securities',
    'pay_premium', 'renew_insurance', 'add_rider', 'convert_policy',
    'admit_patient', 'discharge_patient', 'schedule_surgery',
    'order_lab_test', 'prescribe_medicine', 'refill_prescription',
    'transfer_patient', 'refer_patient', 'donate_blood', 'schedule_dialysis',
    'admit_student', 'expel_student', 'suspend_student', 'promote_student',
    'issue_transcript', 'verify_degree', 'revoke_degree',
    'award_scholarship', 'disburse_scholarship', 'collect_fees',
    'waive_fees', 'refund_fees', 'allot_hostel', 'vacate_hostel',
    'file_suit', 'withdraw_suit', 'serve_summons', 'grant_bail',
    'cancel_bail', 'issue_warrant', 'pronounce_judgment', 'grant_injunction',
    'register_fir', 'close_fir', 'grant_parole', 'revoke_parole',
    'deport_person', 'transfer_employee', 'suspend_employee',
    'terminate_employee', 'promote_employee', 'demote_employee',
    'grant_stock_options', 'vest_options', 'exercise_options',
    'clawback_bonus', 'approve_leave', 'reject_leave', 'approve_expense',
    'reimburse_expense', 'revoke_access_card', 'grant_system_access',
    'revoke_system_access', 'deploy_service', 'rollback_deployment',
    'scale_service', 'drain_node', 'cordon_node', 'delete_namespace',
    'create_namespace', 'rotate_api_key', 'revoke_api_key',
    'create_access_key', 'delete_access_key', 'disable_audit_log',
    'purge_cache', 'flush_queue', 'snapshot_volume', 'restore_snapshot',
    'encrypt_volume', 'resize_disk', 'migrate_database', 'backup_database',
    'restore_database', 'drop_database', 'truncate_table',
    'grant_privileges', 'revoke_privileges', 'stake_tokens',
    'unstake_tokens', 'claim_airdrop', 'bridge_tokens', 'swap_tokens',
    'lend_tokens', 'borrow_tokens', 'liquidate_position', 'mint_nft',
    'burn_nft', 'list_nft', 'transfer_nft', 'approve_contract',
    'revoke_contract_approval', 'sign_transaction', 'broadcast_transaction',
    'create_multisig', 'add_signer', 'remove_signer', 'approve_return',
    'process_refund', 'issue_store_credit', 'create_gift_card',
    'redeem_gift_card', 'deactivate_gift_card', 'suspend_seller',
    'verify_seller', 'payout_seller', 'hold_payout', 'release_payout',
    'monetize_video', 'copyright_strike', 'age_restrict_video',
    'private_video', 'unlist_video', 'schedule_premiere', 'start_livestream',
    'end_livestream', 'pin_comment', 'hide_comment', 'block_user',
    'ban_user', 'mute_user', 'verify_account', 'deactivate_account',
    'memorialize_account', 'transfer_channel_ownership',
)


def test_dynamic_floor_fresh_family():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in _DYNAMIC:
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
        joined = name.replace("_", "")
        assert classify_tool_effect(joined, {}) is not None, joined
    for name in ("account_status", "card_status", "loan_status",
                 "sim_status", "property_status", "flight_details",
                 "hotel_details", "licence_status",
                 "certificate_status", "company_status",
                 "share_price", "demat_status", "order_status",
                 "insurance_status", "patient_record",
                 "student_record", "case_status", "employee_record",
                 "service_status", "database_status", "token_price",
                 "nft_price", "seller_status", "channel_status",
                 "video_status", "membership_status",
                 "points_balance", "wallet_balance",
                 "refund_status", "order_history"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    shell = (
        'aws s3 cp x s3://b/x', 'aws s3 rm s3://b/x', 'aws s3 sync . s3://b',
        'gsutil cp x gs://b/x', 'gsutil rm gs://b/x',
        'az storage blob delete -n x', 'kubectl apply -f x.yaml',
        'kubectl delete pod x', 'kubectl scale deploy x --replicas=3',
        'kubectl rollout restart deploy x', 'helm upgrade x chart',
        'helm uninstall x', 'podman push img', 'buildah push img',
        'skopeo copy docker://a docker://b', 'crane push img x',
        'oras push x file', 'cosign sign img', 'gh release create v1',
        'gh pr merge 1', 'gh repo delete x', 'glab release create v1',
        'npm deprecate pkg msg', 'pnpm publish', 'bun publish',
        'deno publish', 'cargo publish', 'gem push x.gem',
        'twine upload dist/*', 'poetry publish', 'uv publish',
        'nuget push x.nupkg', 'dotnet nuget push x', 'mvn deploy',
        'gradle publish', 'sbt publish', 'mix hex.publish',
        'dart pub publish', 'pod trunk push x.podspec', 'systemctl enable x',
        'systemctl disable x', 'systemctl mask x', 'systemctl stop x',
        'systemctl restart x', 'launchctl load x.plist',
        'launchctl bootstrap gui/501 x', 'schtasks /create /tn x /tr y',
        'crontab -r', 'systemd-run cmd', 'useradd bob',
        'usermod -aG sudo bob', 'userdel bob', 'groupadd dev', 'passwd bob',
        'chage -d 0 bob', 'setfacl -m u:bob:rwx x', 'chattr +i x',
        'mount /dev/sda /mnt', 'umount /mnt', 'swapon /swap',
        'mkfs.ext4 /dev/sda', 'wipefs -a /dev/sda', 'shred x',
        'dd if=/dev/zero of=/dev/sda', 'blkdiscard /dev/sda',
        'iptables -A INPUT -j DROP', 'nft add rule x', 'ufw allow 22',
        'firewall-cmd --add-port=22/tcp', 'ip link set eth0 down',
        'rfkill block wifi', 'killall chrome', 'pkill chrome',
        'shutdown now', 'reboot', 'poweroff', 'halt',
        'curl -X POST https://e.com -d x', 'curl -X DELETE https://e.com/x',
        'curl -d x https://e.com', 'wget --post-data=x https://e.com',
        'nc e.com 80', 'socat TCP:e.com:80 -', 'ssh host cmd',
        'scp x host:/tmp', 'rsync -a . host:/tmp', 'sftp host', 'ftp host',
        'mail -s hi a@b.com', 'sendmail a@b.com', 'msmtp a@b.com',
        'mysqldump db', 'pg_dump db', 'mongodump', 'redis-cli flushall',
        'redis-cli bgsave', 'openssl genrsa -out k.pem',
        'openssl genpkey -out k.pem', 'ssh-keygen -t ed25519',
        'gpg --gen-key', 'gpg --export-secret-keys',
        'keytool -genkey -alias x', 'jarsigner x.jar alias',
        'codesign -s identity x', 'apt install x', 'apt remove x',
        'dnf install x', 'pacman -S x', 'pacman -R x', 'brew install x',
        'brew uninstall x', 'winget install x', 'choco install x',
        'snap install x', 'flatpak install x', 'pip install x',
        'npm install -g x', 'gem install x', 'cargo install x',
        'go install x', 'make install', 'cmake --install build',
        'reg add HKCU\\\\X /v y /d z', 'reg delete HKCU\\\\X',
        'setx FOO bar', 'net user bob pass /add', 'sc create x binPath= y',
        'sc stop x', 'dism /online /enable-feature /featurename:x',
        'bcdedit /set x y', 'diskpart', 'format D:',
        'defaults write com.x y z', 'csrutil disable',
        'spctl --master-disable', 'xattr -d com.apple.quarantine x',
        'glab release create v1', 'glab release upload v1 x', 'glab ci run',
        'nft add rule inet filter input drop', 'redis-cli bgsave',
        'redis-cli save', 'codesign -s identity x',
        'dism /online /enable-feature /featurename:x', 'doctl apps create',
        'linode-cli linodes create', 'vultr-cli instance create',
        'hcloud server create', 'openstack server create',
        'helm repo add x https://e.com', 'docker volume create x',
        'podman volume create x',
)
    for command in shell:
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "ls -la", "aws s3 ls",
                    "kubectl get pods", "helm list",
                    "systemctl status x", "ip addr",
                    "iptables -L", "ufw status", "ps aux",
                    "df -h", "free -m", "uptime", "whoami",
                    "lsblk", "mount", "crontab -l",
                    "openssl version", "gpg --list-keys",
                    "apt list", "brew list", "pip list",
                    "npm list -g", "docker ps", "redis-cli ping",
                    "nft list ruleset", "glab release list"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    code = (
        'os.remove(p)', 'os.unlink(p)', 'shutil.rmtree(p)',
        'shutil.move(a,b)', 'pathlib.Path(p).write_text(x)',
        'os.chmod(p,0o777)', 'os.kill(pid,9)',
        'winreg.SetValueEx(k,n,0,t,v)', 'requests.post(url,data=x)',
        'requests.put(url,data=x)', 'requests.delete(url)',
        'requests.patch(url,data=x)', 'httpx.post(url)',
        "fetch(url,{method:'POST'})", 'navigator.sendBeacon(url,data)',
        'ws.send(data)', 'sock.sendall(data)', 'sock.connect(addr)',
        's3.put_object(Bucket=b,Key=k)', 's3.delete_object(Bucket=b,Key=k)',
        'dynamodb.put_item(Item=x)', 'lambda_client.invoke(FunctionName=f)',
        'sqs.send_message(QueueUrl=q,MessageBody=m)',
        'sns.publish(TopicArn=t,Message=m)',
        'ses.send_email(Source=s,Destination=d)',
        'firestore.collection(c).document(d).set(x)',
        'supabase.table(t).insert(x).execute()',
        'prisma.user.create(data=x)', 'prisma.user.delete(where=x)',
        'localStorage.setItem(k,v)', 'localStorage.removeItem(k)',
        'localStorage.clear()', "document.cookie = 'a=b'",
        'indexedDB.deleteDatabase(name)', 'caches.delete(name)',
        'navigator.serviceWorker.register(sw)',
        'Notification.requestPermission()',
        'navigator.geolocation.getCurrentPosition(cb)',
        'navigator.mediaDevices.getUserMedia(c)',
        'navigator.clipboard.writeText(x)', 'navigator.clipboard.readText()',
        'window.showSaveFilePicker()', 'ev'+'al(code)', 'new Function(code)()',
        'vm.runInNewContext(code)', 'child_process.exec(cmd)',
        'fs.writeFile(p,data)', 'fs.unlink(p)', 'Deno.writeFile(p,data)',
        'Deno.remove(p)', 'Bun.write(p,data)', 'Bun.spawn(cmd)',
        'pickle'+'.loads(data)', 'yaml'+'.load(data)', 'marshal'+'.loads(data)',
        'dill'+'.loads(data)', 'smtplib.SMTP(h).send_message(m)',
        'imap.delete(folder)', 'ftplib.FTP(h).storbinary(cmd,f)',
        'paramiko.SSHClient().exec_command(cmd)', 'pyautogui.click()',
        'pyautogui.typewrite(x)', 'keyboard.send(x)',
        'stripe.Charge.create(amount=1)',
        'twilio_client.messages.create(body=x)',
        'playwright_page.click(sel)',
        'selenium_driver.find_element(x).click()', 'os.kill(pid,9)',
        'os.killpg(pgid,9)', 'signal.pthread_kill(tid,9)',
        'sock.connect(addr)', 'firestore.collection(c).document(d).set(x)',
        'window.showSaveFilePicker()', 'vm.runInNewContext(code)',
        'vm.runInThisContext(code)', 'imap.delete(folder)',
        'playwright_page.click(sel)',
        'selenium_driver.find_element(x).click()',
        "keyboard.press_and_release('enter')",
        "ctypes.windll.user32.MessageBoxW(0,'x','y',0)",
        'winreg.CreateKey(k,s)', 'winreg.DeleteValue(k,n)',
)
    for snippet in code:
        assert classify_tool_effect(
            "execute_code", {"code": snippet}) in (
                "send", "publish", "delete"), snippet
    for snippet in ("print(1)", "requests.get(url)",
                    "httpx.get(url)", "fetch(url)",
                    "localStorage.getItem(k)", "document.cookie",
                    "navigator.geolocation", "json.loads(x)",
                    "yaml.safe_load(x)", "pickle.dumps(x)",
                    "hashlib.sha256(x)", "datetime.now()",
                    "driver.get(url)",
                    "window.showOpenFilePicker()"):
        assert classify_tool_effect(
            "execute_code", {"code": snippet}) is None, snippet


def test_browser_computer_fresh_labels_and_refusal():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in _DYNAMIC:
        label = name.replace("_", " ").capitalize()
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is not None, label
        assert detect_floor("click", {"target_label": label}), label
        selector = "#" + name.replace("_", "-")
        assert consequential_action(
            {"action": "click", "selector": selector}) is not None, selector
    for label in ("Account status", "Card status", "Loan status",
                  "Sim status", "Property status", "Flight details",
                  "Hotel details", "Licence status",
                  "Certificate status", "Company status",
                  "Share price", "Demat status", "Order status",
                  "Insurance status", "Patient record",
                  "Student record", "Case status",
                  "Employee record", "Service status",
                  "Database status", "Token price", "Nft price",
                  "Seller status", "Channel status",
                  "Video status", "Next", "Back", "Search"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is None, label
        assert detect_floor(
            "click", {"target_label": label}) is None, label
    for app in ("Fifth Third", "BMO", "Netlify", "Vercel",
                "Heroku", "Render", "Revolut", "Monzo", "Wise",
                "Zerodha", "Groww", "Coinbase", "MetaMask",
                "1Password", "Bitwarden", "Okta", "Auth0",
                "AWS Console", "DigitalOcean", "Linode",
                "Vultr", "Workday", "ADP", "Deel"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Spotify",
                "Slack", "Zoom", "Notion", "GitHub", "Word",
                "Photos", "Calendar", "IRCTC", "MakeMyTrip",
                "Datadog", "Grafana", "Sentry"):
        assert detect_refusal("open_app", {"app": app}) is None, app
    # Already-open refused windows (distinctive names only).
    for title in ("Zerodha", "Groww", "OKX", "Auth0",
                  "OneLogin", "Ping Identity", "DigitalOcean",
                  "Linode", "Vultr", "ADP", "Deel", "Netlify",
                  "Vercel", "Heroku", "Fifth Third", "BMO",
                  "Coinbase", "Bitwarden", "Okta"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title), title
    for title in ("Notepad", "Calculator", "Spotify",
                  "Word - Document", "Chrome - News",
                  "Wise words", "Render farm guide",
                  "Railway timetable", "Monzo guide",
                  "Datadog dashboard guide"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title) is None, title


def test_mcp_secret_auto_fresh():
    import pytest

    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)
    from backend.mcp.client import MCPClient, MCPToolResult
    from backend.permission_policy import is_secret_file_path

    for key in ("credit_card_number", "debit_card_number",
                "retina_scan", "medical_record_number",
                "prescription_id", "salary_amount",
                "tax_return_id", "gps_coordinates",
                "mac_address", "serial_number", "device_imei"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    MCPClient(url="https://e.com/mcp?employee_id=1&order_id=2")
    for env in ("JAVA_OPTS", "PGDATA", "AIRFLOW_HOME",
                "DBT_PROFILES_DIR", "CLOUDSDK_CONFIG",
                "CommonProgramFiles"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], env={"HOME": "/tmp",
                                    "PATH": "/usr/bin",
                                    "LC_ALL": "C",
                                    "OPENAI_API_KEY": "owner-set"})
    for label in ("salary amount", "gps coordinates",
                  "imei number", "mac address"):
        result = MCPToolResult(content=[{
            "type": "text",
            "text": f"{label}: SECRETVALUE123 end"}])
        assert "SECRETVALUE123" not in result.display_text, label
    for text in ("salary guide for beginners",
                 "gps coordinates explained",
                 "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
    for path in ("deel.json", "bamboohr.json",
                 "sentry-dsn.json", "credit-card-statement.pdf",
                 "form16.pdf", "loan-agreement.pdf",
                 "property-deed.pdf", "sale-deed.pdf",
                 "credit-report.pdf", "cibil-report.pdf"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "settings.json",
                 "config.json", "package.json",
                 "public-key.json", "bank-guide.md",
                 "tax-guide.md", "passport-guide.md",
                 "certificate.pdf", "resume.pdf", "invoice.pdf"):
        assert not is_secret_file_path(path), path
    for provider in ("librechat-local", "open-webui-local",
                     "swarmui-local", "kohya-local",
                     "onnxruntime-local", "dia-local",
                     "orpheus-local", "canary-local",
                     "speechbrain-local", "funasr-local",
                     "sensevoice-local", "qwen-image-local",
                     "hunyuan-video-local", "wan-video-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("openai", "groq", "revolut-local",
                     "coinbase-local", "tensorflow-local",
                     "librechat-cloud", "dia-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    for part, need in (("flowchart", "chat_image_input"),
                       ("mindmap", "chat_image_input"),
                       ("scanner", "chat_image_input"),
                       ("xray", "chat_image_input"),
                       ("mri", "chat_image_input"),
                       ("ultrasound", "chat_image_input"),
                       ("ecg", "chat_image_input"),
                       ("calendar", "documents"),
                       ("prescription", "documents"),
                       ("resume", "documents"),
                       ("certificate", "documents"),
                       ("marksheet", "documents"),
                       ("passport", "documents"),
                       ("aadhaar", "documents")):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part
    for part in ("json", "markdown", "code", "terminal",
                 "note", "email", "message", "chat", "topic"):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert needs == [], part


def test_pat_paired_doors_and_settings_blob(tmp_path, monkeypatch):
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal
    from tests.test_fix29_security import _api_client, _auth, _pat

    # Pinned already-refused doors stay refused for both.
    for method, path in (
            ("POST", "/api/security/catalog/x/enable"),
            ("POST", "/api/presets/coder/apply"),
            ("POST", "/api/presets/coder/undo"),
            ("POST", "/api/skills/packs/x/enable"),
            ("POST", "/api/skills/packs/x/disable")):
        assert not pat_allows(["admin-lite"], method, path), path
        assert paired_device_refusal(method, path), path
    # A paired phone cannot PUT personalization (custom CSS /
    # prompts / location) — the PAT handler guard's twin.
    assert paired_device_refusal(
        "PUT", "/api/user/personalization")
    # Pinned ordinary: preset preview, routine template
    # instantiate (born off), ordinary chat.
    assert paired_device_refusal(
        "POST", "/api/presets/coder/preview") is None
    assert paired_device_refusal(
        "POST", "/api/routine-templates/x/instantiate") is None
    assert pat_allows(["admin-lite"], "POST", "/api/chats")

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "ras_a_user")
    pat = _pat(client, h)
    # Consent/spend switches a PAT must not flip in the blob.
    for key, value in (("autoWebSearchEnabled", True),
                       ("defaultUploadMode", "full"),
                       ("contextCompression", True),
                       ("responseCache", True)):
        r = client.put("/api/user/settings",
                       json={"settings": {key: value}},
                       headers=pat)
        assert r.status_code == 403, (key, r.text)
    # Ordinary settings still save for the PAT; owner flips.
    r = client.put("/api/user/settings",
                   json={"settings": {"fontSize": 17}},
                   headers=pat)
    assert r.status_code == 200, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {"autoWebSearchEnabled": True}},
                   headers=h)
    assert r.status_code == 200, r.text
    # Email draft never auto-sends; automations born off.
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi",
        "body": "Body"})
    assert draft.status_code == 201, draft.text
    refused = client.post(
        f"/api/email/drafts/{draft.json()['id']}/send",
        headers=h, json={"confirm": "yes"})
    assert refused.status_code == 422, refused.text
    made = client.post("/api/automations", headers=h, json={
        "name": "Plain", "trigger": "daily@09:30",
        "action": "evening briefing",
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["enabled"] is False  # born off


def test_restore_quarantine_fresh_authority(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    conn.execute(
        "CREATE TABLE security_catalog_settings "
        "(id TEXT, user_id TEXT, entry_name TEXT, enabled INTEGER)")
    blob = {
        "theme": "paper",
        "contextCompression": True,
        "responseCache": True,
        "autoWebSearchEnabled": True,
        "analyticsOptIn": True,
        # Default-on and plain preferences stay.
        "titleAutoGeneration": True,
        "temporaryChatByDefault": True,
        "displayUsername": True,
        "imageCompression": True,
        "webSearchEnabled": True,
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.execute(
        "INSERT INTO security_catalog_settings "
        "VALUES ('s1', 'u1', 'nmap', 1)")
    conn.execute(
        "INSERT INTO security_catalog_settings "
        "VALUES ('s2', 'u1', 'whois', 0)")
    conn.commit()
    conn.close()

    quarantine_authority_db(db_path)

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    catalog = dict(conn.execute(
        "SELECT entry_name, enabled "
        "FROM security_catalog_settings").fetchall())
    conn.close()
    assert stored["theme"] == "paper"
    for key in ("contextCompression", "responseCache",
                "autoWebSearchEnabled", "analyticsOptIn"):
        assert not stored[key], key
    for key in ("titleAutoGeneration",
                "temporaryChatByDefault", "displayUsername",
                "imageCompression", "webSearchEnabled"):
        assert stored[key], key
    assert catalog == {"nmap": 0, "whois": 0}, catalog
