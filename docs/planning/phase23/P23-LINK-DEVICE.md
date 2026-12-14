# P23-LINK-DEVICE — phone scans QR but page does not open (Phase 23)

Branch `phase23/link`, base `39b4a726`. Counts unchanged: 729 / 4 / 0.
Language held, flagged untouched, no push/packaging/merge.
Real defect (Abhishek, 2026-12-15 01:15 IST): "the link device not
working", clarified: **"Phone scans but page doesn't open."** QR
renders and scans; the phone browser cannot load the page.

## Root causes found (all provable in code)

1. **Loopback bind on the normal start path (prime suspect).**
   `start.bat` → `python start.py` with no `--lan` bound the backend
   to `127.0.0.1:8001` only, so no phone could ever open the pairing
   page. Worse, the Devices panel still offered "Pair a new device"
   and issued a QR in that state (form gating checked only the
   LAN_ENABLED toggle, backend start checked only the toggle) — a
   dead QR with no explanation at scan time.
2. **Wrong-adapter QR address.** `lan_ipv4_addresses()` returned
   `sorted(ips)` (lexicographic) and the QR took `ips[0]`. On a
   Windows laptop, APIPA `169.254.x`, Hyper-V/WSL `172.x`, VMware or
   VirtualBox `192.168.56.1` addresses sort before / compete with the
   real Wi-Fi `192.168.1.x` address — the phone opens an address it
   cannot reach. Adapter names were never consulted; the
   default-route address was collected then sorted away.
3. **Loopback QR fallback.** With no LAN address detected,
   `_pair_url_base` fell back to `127.0.0.1` — a QR that opens
   nothing on a phone, presented as if valid.
4. **TLS-required dead QR.** With `LAN_REQUIRE_TLS` on but the server
   serving HTTP, a QR was still issued; the phone got the
   TLS-required refusal page.
5. **Guidance gaps.** Windows Firewall guidance existed only in the
   loopback banner/console; the pair card showed the LAN address but
   not the exact QR URL for manual typing, and no same-Wi-Fi /
   guest-Wi-Fi / firewall checklist at the point of failure. The
   phone unreachable ladder lacked firewall/guest-Wi-Fi lines and
   still told users to run `python start.py --lan`.

Token behaviour was already sound and is unchanged: 128-bit QR
secret in the fragment, hash-only storage, 5-minute single-use code,
host approval bound to the requesting device, failure-only rate
limits, HttpOnly cookie token (P7-2b tests stand).

## Fixes

- **Ranked LAN addresses** (`lan_pairing.rank_lan_addresses`, pure +
  unit-pinned with simulated Windows adapter lists): psutil adapter
  names (already a dependency) + hostname + default-route source;
  real Wi-Fi/Ethernet and default-route first, virtual/VPN adapters
  (VirtualBox/VMware/Hyper-V/WSL/Docker/TAP/Tailscale/Bluetooth…)
  last even on the default route, RFC1918 > CGNAT > other,
  loopback/link-local/multicast/reserved dropped. QR, cert SAN,
  mDNS and the LAN list all consume the ranked order.
- **No dead QRs.** `POST /devices/pairing/start` returns 409 with a
  plain-language fix when pairing provably cannot work: known
  loopback bind, no usable Wi-Fi address, or TLS required but not
  serving. `_pair_url_base` returns `None` instead of loopback.
  An unknown bind (direct uvicorn) is not blocked and is reported
  as state `unknown`, never guessed. `/devices/lan` gains
  `problem` + `reachable` and states `no_lan_address` /
  `tls_required_not_serving` / `unknown`; start response gains
  ranked `lan_ips`.
- **Restart the usual way.** Turning LAN mode on in Settings writes
  a machine-local marker (`mainfiles/config/lan-enabled`,
  gitignored; removed when LAN mode turns off; `/devices/lan`
  self-heals it). The launcher binds `0.0.0.0` when the marker
  exists, so `start.bat` / `python start.py` after enabling LAN
  mode listens on Wi-Fi with no CLI flag; `--no-lan` forces
  loopback, `--lan`/`SANGAM_LAN=1` still work. Security does not
  weaken: LanGateMiddleware still enforces the Settings toggle on
  every non-loopback request, so the marker alone exposes nothing
  while LAN mode is off.
- **Panel honesty + guidance** (devices.js, lazy-loaded): pair form
  gated on reachability, not just the toggle; named-problem banners
  in plain language (one-restart steps, firewall Private networks,
  no-Wi-Fi-address, TLS-not-serving); pair card shows the exact QR
  URL for manual typing and a "Phone page not opening?" checklist
  (same Wi-Fi not guest/mobile/VPN, Windows Firewall allow Python
  on Private networks, type the exact address, certificate-warning
  proceed-after-fingerprint when TLS, restart + fresh QR).
  pair.js unreachable ladder gains guest-Wi-Fi/firewall/restart
  lines. `--lan` jargon removed from user-facing text.

## Evidence

- New `tests/test_p23_link_device.py`: **13 passed** (failing-first:
  8 failed + 5 errors on base). Simulated Windows lists pin ranking;
  route tests pin QR host = best IP (never loopback), 409 blocks for
  loopback/no-address/TLS-required, marker sync on toggle, launcher
  marker/`--no-lan` behaviour, frontend guidance pins.
- Neighbours: P7-2b mobile QR + Batch 6 LAN + P7-2 account security
  + settings API + P14 perf (first-load budget) **55 passed**.
- Modules **155/155** parse+link; design-slop **0 FAIL / 1 WARN**
  (deliberate); ruff: new test file clean, touched backend files at
  base counts except +3 TID252 relative-import entries matching the
  files' existing convention (87 → 90 across the four files).
- First-load **454,948 B gz** (< 455,000; 14 B lighter than base
  454,962 — devices.js/pair.js are lazy, schema text trimmed).
- Internal Chromium probe (worktree servers, loopback bind, LAN on):
  `/devices/lan` reported `state=loopback_only, reachable=false`
  and pairing start returned the plain-language 409 live.
  Screenshot internal only, not sent.

## Honest leftovers — unproven without his phone/Windows laptop

- No Windows machine or real phone here: adapter ranking is pinned
  against simulated Windows lists, not his actual adapters; the
  firewall prompt behaviour, guest-Wi-Fi client isolation, router
  behaviour, and phone-browser certificate-warning flow remain
  live legs.
- If his laptop was already started with `--lan` and the QR encoded
  the real Wi-Fi address, the remaining suspects are the Windows
  Firewall (guidance now in-panel) and network isolation — neither
  fixable from code alone.
- First enable still needs one restart (a running server cannot
  rebind); the panel now says so plainly and the restart is the
  usual start, no flag.
