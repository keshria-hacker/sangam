// browser_driver.mjs — Batch 2 browser driver (Node + playwright-core).
//
// Reads ONE JSON object on stdin: { actions: [...], profileDir: "..." }
//   navigate  { url }                    -> { url, title, status }
//   click     { selector }  or { a11y: { role, name, exact? } }
//   type      { selector, text }  or { a11y: {...}, text }
//             (+ optional secret: "<name>" — the value is typed but the
//             result records only "<secret:name>", never the value)
//   submit    { selector, purpose? }     -> form submit / purchase / message
//   extract   { selector? }              -> page text (or element text)
//   extract   { fields: { name: selector, ... } } -> structured records
//   screenshot { name?, fullPage? }        -> PNG under profileDir/screenshots/
//     (P3-27: fullPage renders the whole scrollable page for the
//     pixel-RAG tile reader; default false keeps containment runs
//     viewport-only.)
//   pdf       { name? }                  -> PDF under profileDir/pdfs/
//   a11y_snapshot {}                     -> accessibility tree (capped)
// RAB-F (given #125): known tracker/analytics subresources are
// blocked by default (payload.blockTrackers, default true; a
// main-frame navigation is never blocked) and counted in the final
// JSON as trackers_blocked. Privacy/speed only — no fingerprint
// spoofing, anti-detect, or evasion behaviour.
//
// P3-17 (ultrafast mode): when the payload carries
// executionMode "ultrafast", click/type/submit address elements by
// accessibility-tree role+name via page.getByRole instead of CSS
// selectors; `a11y_snapshot` returns the CDP
// Accessibility.getFullAXTree converted to a nested role/name tree
// (page.accessibility.snapshot() does not exist in playwright-core
// 1.65.2), serialised and capped at 20,000 chars (truncated: true
// when cut).
// The driver never records typed text — a `type` result carries the
// selector/a11y ref and, when the action names a secret, the
// "<secret:name>" marker only.
//
// Uses an ISOLATED profile dir (a caller-supplied workspace dir), never
// the user's daily browser profile. Prints ONE JSON object on stdout:
//   { results: [{ action, ok, ... }] }
// and exits non-zero with { error } on stdout when the engine is
// unavailable, so the Python wrapper can return 503 instead of faking
// results. Chromium comes from the repo's node_modules (playwright-core)
// with the browser binary under ~/.cache/ms-playwright.
//
// SG-0654: after each action the driver writes browser.progress.json
// into the profile dir (current action/URL + completed/total — never
// typed text, extracted text, or field values) so the live endpoint
// can show per-action progress without a progress channel.
// SG-0656: after each navigate/click the driver checks the live URL
// and title for barrier signals and stops early with a `barrier`
// marker result (the end-of-run Python detector still covers text
// markers). Navigate results carry the HTTP status.
// SG-0655 (D-BR2-4): the driver also polls a pause marker at the top
// of each action iteration (after the cancel marker) and stops with a
// `paused` marker result carrying the first unexecuted action index,
// so the route can store the remainder for resume.
import dns from 'node:dns';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

function fail(message) {
  console.log(JSON.stringify({ error: message }));
  process.exit(3);
}

function readStdin() {
  return new Promise((resolve, reject) => {
    let data = '';
    process.stdin.setEncoding('utf8');
    process.stdin.on('data', (c) => { data += c; });
    process.stdin.on('end', () => resolve(data));
    process.stdin.on('error', reject);
  });
}

// SG-0659: continuous scope enforcement. Mirrors Python
// `security_guardrails.check_scope` exactly: patterns are exact hosts
// (`example.com`) or wildcards (`*.example.com` — subdomains only, not
// the apex). An empty allowlist denies everything. Scheme/credentials
// were already validated by the route + Python wrapper before the run;
// this function answers only "is this live URL's host in scope?".
// SG-0652 (D-BR-7): patterns may pin a port (`example.com:8443`,
// `*.example.com:8443`). A bare host pattern matches only the scheme's
// default port (443 https / 80 http); a pinned pattern matches only
// its port. Kept as a pure top-level function so it can be exercised
// without a browser (see tests/test_sg0652_browser_port_scope.py,
// which extracts this exact source text and runs it under node).
function isUrlInScope(url, patterns) {
  if (!Array.isArray(patterns) || patterns.length === 0) return false;
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  // RAG-C: mirror Python check_scope — http(s) only (a pinned
  // port admitted ftp/file/gopher), IPv6 patterns judged as
  // hosts (the last-colon split made "::1" unmatchable),
  // trailing-dot spellings one host, IPv4-mapped IPv6 the IPv4
  // it embeds. One canonical spelling per host, both sides.
  const scheme = parsed.protocol.toLowerCase();
  if (scheme !== 'https:' && scheme !== 'http:') return false;
  const canon = (raw) => {
    let h = String(raw || '').trim().toLowerCase()
      .replace(/^\[|\]$/g, '').replace(/\.$/, '');
    if (!h.includes(':')) return h;
    const mapped = h.match(/::ffff:(\d+\.\d+\.\d+\.\d+)$/);
    if (mapped) return mapped[1];
    const halves = h.split('::');
    let groups;
    if (halves.length === 2) {
      const left = halves[0] ? halves[0].split(':') : [];
      const right = halves[1] ? halves[1].split(':') : [];
      groups = [...left,
        ...Array(Math.max(0, 8 - left.length - right.length)).fill('0'),
        ...right];
    } else {
      groups = h.split(':');
    }
    const nums = groups.map((g) => parseInt(g || '0', 16));
    if (nums.length !== 8 || nums.some((n) => Number.isNaN(n))) return h;
    if (nums.slice(0, 5).every((n) => n === 0) && nums[5] === 0xffff) {
      return `${nums[6] >> 8}.${nums[6] & 255}.${nums[7] >> 8}.${nums[7] & 255}`;
    }
    return nums.map((n) => n.toString(16)).join(':');
  };
  const host = canon(parsed.hostname);
  if (!host) return false;
  const defaultPort = scheme === 'https:' ? 443 : 80;
  const port = parsed.port ? Number(parsed.port) : defaultPort;
  for (const raw of patterns) {
    const pat = String(raw || '').trim().toLowerCase();
    if (!pat) continue;
    let hostPat = pat;
    let portPin = null;
    if (pat.startsWith('[') && pat.includes(']')) {
      const close = pat.indexOf(']');
      hostPat = pat.slice(1, close);
      const rest = pat.slice(close + 1);
      if (/^:\d+$/.test(rest)) portPin = Number(rest.slice(1));
      else if (rest) continue;
    } else if ((pat.match(/:/g) || []).length === 1
        && /^\d+$/.test(pat.slice(pat.lastIndexOf(':') + 1))) {
      hostPat = pat.slice(0, pat.lastIndexOf(':'));
      portPin = Number(pat.slice(pat.lastIndexOf(':') + 1));
    }
    if (portPin === null) {
      if (port !== defaultPort) continue;
    } else if (port !== portPin) {
      continue;
    }
    if (hostPat.startsWith('*.')) {
      const base = canon(hostPat.slice(2));
      if (base && host.endsWith(`.${base}`) && host !== base) return true;
    } else if (host === canon(hostPat)) {
      return true;
    }
  }
  return false;
}

// SG-0656 (D-BR-8): barrier signals in a live URL / page title, as a
// pure function so it can be exercised without a browser (same test
// file as isUrlInScope). Mirrors Python `browser_agent._url_barrier`
// plus the title half of `detect_access_barrier`: redirect tokens and
// CAPTCHA/login title markers. Text markers are deliberately NOT
// checked here — reading page text after every action would need an
// extra evaluate per action; the end-of-run Python detector covers
// them. Returns { kind, signal, evidence } or null.
const URL_BARRIER_TOKENS = {
  login: 'login', signin: 'login', 'sign-in': 'login',
  auth: 'login', captcha: 'captcha', challenge: 'captcha',
};
const CAPTCHA_TITLE_MARKERS = ['recaptcha', 'hcaptcha', 'captcha',
  'verify you are human', "verify you're human", "i'm not a robot"];
function detectBarrierSignal(url, title) {
  if (typeof url === 'string' && url) {
    const rest = url.toLowerCase().replace(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]*/, '');
    const tokens = rest.split(/[/:?&#=._-]+/);
    for (const token of tokens) {
      const kind = URL_BARRIER_TOKENS[token];
      if (kind) {
        return { kind, signal: `redirect to ${token} URL`, evidence: url.slice(0, 200) };
      }
    }
  }
  if (typeof title === 'string' && title) {
    const lowered = title.toLowerCase();
    for (const marker of CAPTCHA_TITLE_MARKERS) {
      if (lowered.includes(marker)) {
        return { kind: 'captcha', signal: `challenge marker in title: ${marker}`, evidence: title.slice(0, 200) };
      }
    }
    if (lowered.includes('sign in') || lowered.includes('log in') || lowered.includes('login')) {
      return { kind: 'login', signal: 'login page title', evidence: title.slice(0, 200) };
    }
  }
  return null;
}

// P3-17: convert a flat CDP Accessibility.getFullAXTree node list
// into a nested {role, name, axId, children} tree. Ignored nodes are
// dropped and their children promoted; the RootWebArea node is the
// root (a synthetic one is used if it is itself ignored). Pure, so
// it can be exercised without a browser. The axId is the CDP AX
// node id — informational only; actions address elements by
// role+name via page.getByRole, not by id.
function buildAxTree(nodes) {
  const byId = new Map();
  for (const n of nodes || []) {
    if (n && typeof n.nodeId === 'string') byId.set(n.nodeId, n);
  }
  const convertMany = (ids) => {
    const out = [];
    for (const id of ids || []) {
      const node = byId.get(id);
      if (!node) continue;
      if (node.ignored) {
        out.push(...convertMany(node.childIds));
        continue;
      }
      const entry = {
        role: typeof node.role?.value === 'string' ? node.role.value : '?',
        name: typeof node.name?.value === 'string' ? node.name.value : '',
        axId: node.nodeId,
      };
      const kids = convertMany(node.childIds);
      if (kids.length) entry.children = kids;
      out.push(entry);
    }
    return out;
  };
  let root = null;
  for (const node of byId.values()) {
    if (node.role?.value === 'RootWebArea') { root = node; break; }
  }
  if (!root) {
    const first = byId.values().next().value;
    if (!first) return null;
    const converted = convertMany([first.nodeId]);
    return converted[0] || null;
  }
  if (root.ignored) {
    return { role: 'RootWebArea', name: '', axId: root.nodeId,
             children: convertMany(root.childIds) };
  }
  const converted = convertMany([root.nodeId]);
  return converted[0] || null;
}

// Q3 SSRF: is this IP a public (globally routable) address? Mirrors
// Python ingest_url._is_public_ip (IANA special registry: private,
// loopback, link-local, CGNAT shared space, documentation,
// benchmarking, multicast, reserved, unspecified are NOT public).
// Pure top-level function so it can be exercised without a browser
// (same extraction pattern as isUrlInScope).
function isPublicIp(ip) {
  const kind = net.isIP(String(ip || ''));
  if (kind === 4) {
    const [a, b, c] = String(ip).split('.').map(Number);
    if (a === 0 || a === 10 || a === 127) return false;
    if (a === 100 && b >= 64 && b <= 127) return false; // CGNAT
    if (a === 169 && b === 254) return false; // link-local
    if (a === 172 && b >= 16 && b <= 31) return false;
    if (a === 192 && b === 0 && (c === 0 || c === 2)) return false;
    if (a === 192 && b === 88 && c === 99) return false;
    if (a === 192 && b === 168) return false;
    if (a === 198 && (b === 18 || b === 19)) return false;
    if (a === 198 && b === 51 && c === 100) return false;
    if (a === 203 && b === 0 && c === 113) return false;
    if (a >= 224) return false; // multicast + reserved
    return true;
  }
  if (kind === 6) {
    const lower = String(ip).toLowerCase();
    if (lower === '::' || lower === '::1') return false;
    // IPv4-mapped / compatible: judge the embedded IPv4.
    const mapped = lower.match(/::ffff:(\d+\.\d+\.\d+\.\d+)$/);
    if (mapped) return isPublicIp(mapped[1]);
    const halves = lower.split('::');
    let groups;
    if (halves.length === 2) {
      const left = halves[0] ? halves[0].split(':') : [];
      const right = halves[1] ? halves[1].split(':') : [];
      groups = [...left,
        ...Array(Math.max(0, 8 - left.length - right.length)).fill('0'),
        ...right];
    } else {
      groups = lower.split(':');
    }
    const nums = groups.map((g) => parseInt(g || '0', 16));
    // RAP-C: the hex mapped spelling (::ffff:808:808 is
    // 8.8.8.8) read non-public here while Python judged the
    // embedded IPv4 — judge it the same way (mapped
    // private, ::ffff:7f00:1, stays refused).
    if (nums.length === 8
        && nums.slice(0, 5).every((n) => n === 0)
        && nums[5] === 0xffff) {
      return isPublicIp(
        `${nums[6] >> 8}.${nums[6] & 255}.`
        + `${nums[7] >> 8}.${nums[7] & 255}`);
    }
    const first = nums[0] || 0;
    const second = nums[1] || 0;
    if ((first & 0xfe00) === 0xfc00) return false; // ULA fc00::/7
    if ((first & 0xffc0) === 0xfe80) return false; // link-local fe80::/10
    if ((first & 0xff00) === 0xff00) return false; // multicast
    if (first === 0x2001 && second === 0x0db8) return false; // documentation
    // RAG-C: transition/reserved ranges Python's guard refuses
    // read as public here — 6to4 (2002::/16, embeds an IPv4),
    // Teredo (2001::/32), benchmarking (2001:2::/48), ORCHID
    // (2001:10::/28 + 2001:20::/28), documentation (3fff::/20).
    if (first === 0x2002) return false;
    if (first === 0x2001 && (second === 0 || second === 2
        || (second >= 0x10 && second <= 0x2f))) return false;
    // RAO-C: EID space 2001:5::/32 read public here while
    // Python's guard refused it — one judgement.
    if (first === 0x2001 && second === 5) return false;
    // RAO judge: 2001::/23 special space Python refuses
    // (2001:4::, 2001:40::, 2001:100:: …) read public here.
    // The global exceptions inside it stay public: PCP anycast
    // 2001:1::1/2, AMT 2001:3::/32, AS112 2001:4:112::/48 and
    // drone/DET 2001:30::/28 (ORCHID 2001:20::/28 stays refused
    // by the rule above).
    if (first === 0x2001 && second < 0x200) {
      const third = nums[2] || 0;
      const restZero = nums.slice(3, 7).every((n) => n === 0);
      const globalException =
        (second === 1 && third === 0 && restZero &&
          (nums[7] === 1 || nums[7] === 2)) ||
        second === 3 ||
        (second === 4 && third === 0x112) ||
        (second >= 0x30 && second <= 0x3f);
      if (!globalException) return false;
    }
    if (first === 0x3fff && second <= 0x0fff) return false;
    if ((first & 0xe000) !== 0x2000) return false; // only global unicast 2000::/3
    return true;
  }
  return false;
}

// RAB-F (given #125): well-known tracker/analytics/ad hosts whose
// SUBRESOURCE requests are aborted (privacy + speed). Suffix match
// on the registrable host; the page the user asked for is never
// blocked, even if it is one of these. Pure top-level function so
// it can be exercised without a browser (isPublicIp pattern).
const TRACKER_HOST_SUFFIXES = [
  'doubleclick.net', 'googlesyndication.com', 'google-analytics.com',
  'googletagmanager.com', 'googleadservices.com', 'facebook.net',
  'hotjar.com', 'hotjar.io', 'mixpanel.com', 'segment.io',
  'segment.com', 'amplitude.com', 'fullstory.com', 'clarity.ms',
  'bat.bing.com', 'ads-twitter.com', 'analytics.twitter.com',
  'snap.licdn.com', 'px.ads.linkedin.com', 'mc.yandex.ru',
  'scorecardresearch.com', 'quantserve.com', 'criteo.com',
  'taboola.com', 'outbrain.com', 'mouseflow.com', 'logrocket.com',
  'bugsnag.com', 'sentry.io',
  // RAG-C: well-known tracker/analytics subresource hosts that
  // still loaded (privacy/speed only, main frame never blocked).
  'analytics.tiktok.com', 'ads.tiktok.com', 'tr.snapchat.com',
  'ct.pinterest.com', 'pixel.reddit.com', 'ads.reddit.com',
  'js.hs-scripts.com', 'js.hs-analytics.net', 'track.hubspot.com',
  'cdn.mxpnl.com', 'widget.intercom.io',
  // RAL-C: well-known tracker/analytics subresource hosts
  // that still loaded (privacy/speed only, main frame
  // never blocked).
  'ads.twitter.com', 'analytics.google.com',
  'adservice.google.com', 'cloudflareinsights.com',
  'sentry-cdn.com', 'logrocket.io', 'onesignal.com',
  'demdex.net', '2o7.net', 'amazon-adsystem.com',
  'chartbeat.com', 'criteo.net', 'hm.baidu.com',
  'tealiumiq.com', 'tiqcdn.com', 'appsflyer.com',
  'adjust.com', 'branch.io',
  // RAL judge: more well-known ad/tracker subresource
  // hosts that still loaded.
  'adnxs.com', 'pubmatic.com', 'rubiconproject.com',
  'openx.net', 'adsrvr.org', 'indexww.com', 'mathtag.com',
  'rlcdn.com', 'bluekai.com', 'moatads.com', 'krxd.net',
  'casalemedia.com', 'smartadserver.com', 'agkn.com',
  // RAN-C: more well-known tracker/analytics subresource
  // hosts that still loaded.
  'nr-data.net', 'js-agent.newrelic.com',
  'browser-intake-datadoghq.com',
  'dc.services.visualstudio.com', 'sc-static.net',
  'ads.yahoo.com', 'analytics.yahoo.com', 'flurry.com',
  'kochava.com', 'applovin.com', 'vungle.com',
  'inmobi.com', 'mopub.com', 'bidswitch.net', 'media.net',
  // RAN judge: more well-known tracker/analytics subresource
  // hosts that still loaded.
  'driftt.com', 'drift.com', 'crisp.chat', 'tawk.to',
  'intercomcdn.com', 'zdassets.com', 'heapanalytics.com',
  'analytics.pinterest.com', 'pinimg.com',
  'dc.ads.linkedin.com', 'analytics.reddit.com',
  // RAO-C: more well-known tracker/analytics subresource
  // hosts that still loaded.
  'parsely.com', 'optimizely.com', 'crazyegg.com',
  'inspectlet.com', 'luckyorange.com', 'rollbar.com',
  'airbrake.io', 'munchkin.marketo.net', 'pi.pardot.com',
  'contentsquare.net', 'smartlook.com', 'abtasty.com',
  'kameleoon.com',
  // RAO judge: more well-known tracker/analytics subresource
  // hosts that still loaded.
  'plausible.io', 'usefathom.com', 'matomo.cloud',
  'posthog.com', 'raygun.io', 'trackjs.com', 'pendo.io',
  'appcues.com', 'qualtrics.com', 'doubleverify.com',
  'integralads.com', 'liveramp.com',
  // RAP-C: more well-known tracker/analytics subresource
  // hosts that still loaded.
  'rudderlabs.com', 'snowplowanalytics.com',
  'statcounter.com', 'getclicky.com', 'woopra.com',
  'evergage.com', 'blueconic.net', 'webengage.com',
  'moengage.com', 'clevertap.com', 'useinsider.com',
  'optimove.com', 'goatcounter.com',
  'simpleanalyticscdn.com',
  // RAP judge: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'vwo.com', 'omtrdc.net', 'crwdcntrl.net',
  'sharethrough.com', '3lift.com', 'teads.tv',
  'gumgum.com', 'connatix.com', 'primis.tech',
  'pub.network', 'ezojs.com', 'sortable.com',
  'revcontent.com', 'mgid.com', 'sessioncam.com',
  'quantummetric.com', 'medallia.com', 'freshworks.com',
  'en25.com', 'umami.is', 'piwik.pro', 'kissmetrics.com',
  'piano.io',
  // RAQ-C: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'adroll.com', 'go-mpulse.net',
  'visualwebsiteoptimizer.com', 'kameleoon.eu',
  'customer.io', 'iterable.com', 'braze.com',
  'appboycdn.com', 'mparticle.com', 'adobedtm.com',
  'everesttech.net', 'klaviyo.com', 'getdrip.com',
  'honeybadger.io', 'datadoghq-browser-agent.com',
  'sprig.com',
  // RAQ judge: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'snowplow.io', 'simpleanalytics.com', 'pirsch.io',
  'counter.dev', 'zgo.at', 'convert.com',
  'dynamicyield.com', 'monetate.net', 'qubit.com',
  'attentive.com', 'privy.com', 'justuno.com',
  'wheelio.com', 'optinmonster.com', 'optnmstr.com',
  'sumome.com', 'sumo.com', 'hellobar.com', 'bouncex.com',
  'listrak.com', 'listrakbi.com', 'sailthru.com',
  'bluecore.com', 'zaius.com', 'emarsys.net',
  'selligent.com', 'pushwoosh.com', 'airship.com',
  'urbanairship.com', 'netcore.co.in', 'kaleyra.com',
  'msg91.com',
  // RAR-C: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'serving-sys.com', 'adform.net', 'triplelift.com',
  '33across.com', 'lijit.com', 'sonobi.com',
  'flashtalking.com', 'innovid.com', 'eyeota.net',
  'tapad.com', 'lotame.com', 'id5-sync.com', 'uidapi.com',
  'imrworldwide.com', 'gemius.pl', 'yadro.ru',
  // RAR judge: more well-known tracker/analytics/ad
  // subresource hosts that still loaded (ordinary
  // google/youtube/fonts/maps hosts stay loadable).
  'business-api.tiktok.com', 'alb.reddit.com',
  'events.reddit.com', 'pixel.quora.com', 'q.quora.com',
  'udc.yahoo.com', 'geo.yahoo.com', 'zergnet.com',
  'content.ad', 'undertone.com', 'adblade.com',
  'adtech.de',
  // RAS-C: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'sovrn.com', 'appnexus.com', 'spotxchange.com',
  'spotx.tv', 'sizmek.com', 'ligatus.com', 'plista.com',
  'exoclick.com', 'adsterra.com', 'propellerads.com',
  'kargo.com', 'yieldmo.com', 'owneriq.net',
  'smartclip.net', 'freewheel.tv', 'adition.com',
  'trafficjunky.net',
  // RAS judge: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'media.net', 'ezoic.com', 'mediavine.com', 'raptive.com',
  'freestar.com', 'playwire.com', 'teads.tv', 'seedtag.com',
  'xandr.com', 'magnite.com', 'sharethrough.com',
  'gumgum.com', 'integralads.com', 'doubleverify.com',
  'comscore.com', 'similarweb.com', 'clearbit.com',
  'zoominfo.com', 'apollo.io', 'lusha.com',
  // RAT-C: more well-known tracker/analytics/ad
  // subresource hosts that still loaded.
  'nitropay.com', 'adpushup.com', 'setupad.com',
  'disqus.com', 'addthis.com', 'sharethis.com',
  'pushengage.com', 'webpushr.com', 'rudderstack.com',
  'ads.google.com', 'ads.bing.com',
  'events.data.microsoft.com',
  // RAT judge: measurement/RUM tracker subresource hosts
  // that still loaded (functional CRM/support widgets stay).
  'bkrtx.com', 'permutive.com', 'nielsen.com', 'gfk.com',
  'ipsos.com', 'kantar.com', 'newrelic.com',
  'datadoghq.com',
  // RAU-C: more well-known tracker/analytics/ad
  // subresource hosts that still loaded (ordinary
  // google/youtube/fonts/maps hosts stay loadable).
  'popads.net', 'popcash.net', 'hilltopads.com',
  'clickadu.com', 'juicyads.com', 'infolinks.com',
  'skimresources.com', 'viglink.com', 'cxense.com',
  'richrelevance.com', 'nosto.com', 'glassbox.com',
  'decibel.com', 'pushalert.co', 'izooto.com',
  'truepush.com', 'pushnami.com', 'gravitec.net',
  'hsforms.com', 'hs-banner.com', 'hscollectedforms.net',
  'usemessages.com', 'vortex.data.microsoft.com',
  'browser.pipe.aria.microsoft.com', 'exacttarget.com',
  'whos.amung.us', 'clustrmaps.com', 'flagcounter.com',
  'histats.com', 'sitemeter.com',
  // RAV-C: more well-known tracker/ad subresource hosts
  // that still loaded (content CDNs stay loadable).
  'monetag.com', 'hilltopads.net', 'adcash.com',
  'evadav.com', 'push.house', 'richads.com',
  'rollerads.com', 'zeydoo.com', 'datspush.com',
  'onetag.com', 'adtarget.com', 'aniview.com',
  'springserve.com', 'tremorhub.com',
  'videologygroup.com', 'brightroll.com',
  'tubemogul.com', 'rtbhouse.com', 'sociomantic.com',
  'quantcast.com', 'adsafeprotected.com',
  'brandmetrics.com', 'tinypass.com',
  // RAW-C: more well-known tracker/ad subresource hosts
  // that still loaded (content CDNs stay loadable).
  'contextweb.com', 'advertising.com', 'addthisedge.com',
  'conversantmedia.com', 'valueclick.com', 'fastclick.net',
  'tribalfusion.com', 'yieldmanager.com', 'adtechus.com',
  'custora.com', 'liveintent.com', 'exelator.com',
  'mediametrix.com', 'bizographics.com', 'adadvisor.net',
  'invitemedia.com', 'eyeota.com', 'neustar.biz',
  // RAX-C: more well-known tracker/ad subresource hosts
  // that still loaded (content CDNs stay loadable).
  'adzerk.net', 'adsymptotic.com', 'adthrive.com',
  'adtelligent.com', 'appier.net', 'bidr.io',
  'btloader.com', 'clicktale.net', 'districtm.io',
  'emxdgt.com', 'fluct.jp', 'getsitecontrol.com',
  'innity.com', 'intentiq.com', 'justpremium.com',
  'lytics.io', 'marfeel.com', 'nativo.com',
  'netseer.com', 'nuggad.net', 'openads.net',
  'pixfuture.com', 'pulsepoint.com', 'rfihub.com',
  'richaudience.com', 'simpli.fi',
  'siteimproveanalytics.com', 'smaato.net',
  'stickyadstv.com', 'telaria.com', 'tidaltv.com',
  'turn.com', 'unrulymedia.com', 'vdopia.com',
  'vidoomy.com', 'vizury.com', 'weborama.fr',
  'xaxis.com', 'yieldlab.net', 'zedo.com',
  'zemanta.com',
  // RAY-C: more well-known tracker/ad subresource hosts
  // that still loaded (functional hosts/CDNs stay loadable).
  'adcolony.com', 'chartboost.com', 'ironsrc.com',
  'unityads.unity3d.com', 'tapjoy.com', 'fyber.com',
  'digitalturbine.com', 'loopme.com', 'ogury.com',
  'ensighten.com', 'tagcommander.com', 'commandersact.com',
  'atinternet.com', 'webtrends.com', 'piwik.com',
  'openwebanalytics.com', 'adskeeper.com', 'contentad.net',
  'monumetric.com', 'smaato.com', 'tealium.com',
  'adform.com', 'indexexchange.com', 'openx.com',
  'trafficjunky.com', 'teads.com',
  // RAZ-C: more well-known tracker/ad subresource hosts
  // that still loaded (functional hosts/CDNs stay loadable).
  'startapp.com', 'mintegral.com', 'liftoff.io',
  'moloco.com', 'smadex.com', 'kayzen.io', 'jampp.com',
  'remerge.io', 'singular.net', 'tenjin.io',
  'sessionstack.com', 'qualaroo.com', 'usabilla.com',
  'survicate.com', 'appsignal.com', 'instana.io',
  'dynatrace.com', 'pushassist.com', 'pushcrew.com',
  'pushowl.com', 'analytics.ahrefs.com', 'list-manage.com',
  'adkernel.com', 'contentabc.com', 'pixel.facebook.com',
  'tagmanager.google.com', 'analytics.snapchat.com',
  // RBA-C: more well-known tracker/ad/push subresource
  // hosts that still loaded (functional realtime/font/CDN
  // hosts stay loadable).
  'bidvertiser.com', 'clicksor.com', 'kontera.com',
  'skimlinks.com', 'yieldkit.com', 'speedcurve.com',
  'catchpoint.com', 'akstat.io', 'intelligems.io',
  'pushmonkey.com', 'letreach.com', 'pushprime.com',
  'subscribers.com', 'foxpush.com', 'notifyvisitors.com',
  'wigzo.com', 'feedify.com', 'wonderpush.com',
];
function isTrackerHost(host) {
  const h = String(host || '').toLowerCase().replace(/\.$/, '');
  return TRACKER_HOST_SUFFIXES.some(
    (suffix) => h === suffix || h.endsWith(`.${suffix}`));
}

function findChromiumExecutable() {
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) {
    return process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  }
  const cache = path.join(os.homedir(), '.cache', 'ms-playwright');
  if (!fs.existsSync(cache)) return null;
  for (const dir of fs.readdirSync(cache)) {
    if (!dir.startsWith('chromium')) continue;
    for (const candidate of [
      path.join(cache, dir, 'chrome-linux', 'chrome'),
      path.join(cache, dir, 'chrome-linux64', 'chrome'),
      path.join(cache, dir, 'chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium'),
    ]) {
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return null;
}

const main = async () => {
  let payload;
  try {
    payload = JSON.parse(await readStdin());
  } catch {
    fail('driver: stdin was not valid JSON');
    return;
  }
  const actions = payload.actions || [];
  const profileDir = payload.profileDir || path.join(os.tmpdir(), 'sangam-browser-profile');
  // SG-0659: the allowlist the Python wrapper passes for continuous
  // scope enforcement (see isUrlInScope above). Absent/empty means
  // "deny everything" — a run that reaches the driver without patterns
  // stops at its first navigation rather than browsing unscoped.
  const allowedPatterns = Array.isArray(payload.allowedPatterns) ? payload.allowedPatterns : [];
  // Q3 SSRF: pinnedHosts maps a hostname to the ONE address Python
  // already validated as public (ingest_url.resolve_url); Chromium
  // is told to use exactly that address (--host-resolver-rules), so
  // the browser never re-resolves the name and a DNS-rebinding
  // answer cannot move the connection. blockPrivateRequests (the
  // pixel-RAG render of untrusted research URLs) additionally
  // intercepts every request: non-http(s), localhost/.local names,
  // literal non-public IPs, and names resolving to any non-public
  // address are aborted at fetch time — redirects and subresources
  // included. Residual, stated plainly: for a NON-pinned subresource
  // host the driver's DNS check and Chromium's own resolution are
  // still two lookups (a narrow rebinding window remains); the main
  // host is pinned and has no such window.
  const pinnedHosts = (payload.pinnedHosts && typeof payload.pinnedHosts === 'object')
    ? payload.pinnedHosts : {};
  const blockPrivateRequests = payload.blockPrivateRequests === true;
  const blockTrackers = payload.blockTrackers !== false;
  let trackersBlocked = 0;
  // SG-0655: on-disk cancel marker, polled at the top of each action
  // iteration. The route creates it under the run's profile dir;
  // payload.cancelFile carries the exact path, defaulting to
  // <profileDir>/cancel.requested. No kill / signal handling: the
  // current action finishes (up to its timeout), then the loop
  // breaks, a cancelled marker result is appended, and the run falls
  // through the existing finally + single console.log, so partial
  // results and screenshots already on disk survive.
  const cancelFile = payload.cancelFile || path.join(profileDir, 'cancel.requested');
  // SG-0655 (D-BR2-4): on-disk pause marker, polled at the top of
  // each action iteration, after the cancel check (cancel wins when
  // both are set). The current action finishes, then the loop breaks,
  // a paused marker result is appended (with the index of the first
  // unexecuted action), and the run falls through the existing
  // finally + single console.log, so partial results and screenshots
  // already on disk survive — and, unlike cancel, the profile is NOT
  // cleaned up by the route, so resume continues in the same profile.
  const pauseFile = payload.pauseFile || path.join(profileDir, 'pause.requested');
  fs.mkdirSync(profileDir, { recursive: true });
  const shotDir = path.join(profileDir, 'screenshots');
  fs.mkdirSync(shotDir, { recursive: true });
  const pdfDir = path.join(profileDir, 'pdfs');
  fs.mkdirSync(pdfDir, { recursive: true });

  let chromium;
  try {
    const mod = await import('playwright-core');
    chromium = mod.chromium;
  } catch {
    fail('driver: playwright-core is not installed (repo node_modules missing)');
    return;
  }
  const executablePath = findChromiumExecutable();
  if (!executablePath) {
    fail('driver: no Chromium binary found under ~/.cache/ms-playwright');
    return;
  }

  let context;
  try {
    // SG-0648: --no-sandbox is a deployment-environment property,
    // not a driver toggle — the Chromium sandbox cannot be enabled in
    // this environment at all (probed 2026-12-05: refused as root,
    // SIGTRAP as a non-root user). On a host where the agent runs
    // non-root on a sandbox-capable kernel, drop the flag.
    const launchArgs = ['--no-sandbox', '--disable-dev-shm-usage'];
    const pinRules = Object.entries(pinnedHosts)
      .filter(([host, ip]) => host && net.isIP(String(ip || '')))
      .map(([host, ip]) => `MAP ${host} ${ip}`);
    if (pinRules.length) {
      launchArgs.push(`--host-resolver-rules=${pinRules.join(',')}`);
    }
    if (pinRules.length || blockPrivateRequests) {
      // A proxy would re-resolve the name and defeat the pin (the
      // ingest_url trust_env=False reasoning): guarded renders
      // connect directly to the validated address.
      launchArgs.push('--no-proxy-server');
    }
    context = await chromium.launchPersistentContext(profileDir, {
      headless: true, executablePath,
      args: launchArgs,
      // A service worker could fetch outside route interception
      // (RAD-C: tracker fetches too, not only private ones).
      ...((blockPrivateRequests || blockTrackers) ? { serviceWorkers: 'block' } : {}),
    });
    if (blockPrivateRequests || blockTrackers) {
      const dnsCache = new Map();
      const resolvesPublic = (host) => {
        if (!dnsCache.has(host)) {
          dnsCache.set(host, dns.promises.lookup(host, { all: true })
            .then((addrs) => addrs.length > 0
              && addrs.every((a) => isPublicIp(a.address)))
            .catch(() => false));
        }
        return dnsCache.get(host);
      };
      await context.route('**/*', async (route) => {
        try {
          const reqUrl = new URL(route.request().url());
          if (['data:', 'blob:', 'about:'].includes(reqUrl.protocol)) {
            return route.continue();
          }
          if (!['http:', 'https:', 'ws:', 'wss:'].includes(reqUrl.protocol)) {
            return route.abort('blockedbyclient');
          }
          // RAI-C: example.com. is example.com — the trailing
          // dot missed the pinned-host check, so a pinned page
          // spelled with one re-resolved unpinned.
          const host = reqUrl.hostname.toLowerCase()
            .replace(/^\[|\]$/g, '').replace(/\.+$/, '');
          // RAB-F: tracker/analytics subresources never load. A
          // main-frame navigation (the page asked for) is exempt.
          const req = route.request();
          const isMainFrameNav = req.isNavigationRequest()
            && req.frame() === req.frame().page().mainFrame();
          if (blockTrackers && !isMainFrameNav && isTrackerHost(host)) {
            trackersBlocked += 1;
            return route.abort('blockedbyclient');
          }
          if (!blockPrivateRequests) {
            return route.continue();
          }
          if (Object.prototype.hasOwnProperty.call(pinnedHosts, host)) {
            return route.continue(); // pinned to a validated address
          }
          if (host === 'localhost' || host.endsWith('.localhost')
              || host.endsWith('.local') || host.endsWith('.internal')) {
            return route.abort('blockedbyclient');
          }
          if (net.isIP(host)) {
            return isPublicIp(host)
              ? route.continue() : route.abort('blockedbyclient');
          }
          return (await resolvesPublic(host))
            ? route.continue() : route.abort('blockedbyclient');
        } catch {
          return route.abort('blockedbyclient');
        }
      });
      // RAH-C: context.route does not intercept WebSockets, so
      // a page could open ws://127.0.0.1/... (or a tracker
      // socket) straight past both guards above. The same
      // tracker/private judgement applies; allowed sockets
      // connect to the real server unchanged (no spoofing).
      if (typeof context.routeWebSocket === 'function') {
        await context.routeWebSocket('**/*', async (ws) => {
          try {
            const wsUrl = new URL(ws.url());
            const host = wsUrl.hostname.toLowerCase()
              .replace(/^\[|\]$/g, '').replace(/\.+$/, '');
            if (blockTrackers && isTrackerHost(host)) {
              trackersBlocked += 1;
              await ws.close({ code: 1008, reason: 'blocked' });
              return;
            }
            if (!blockPrivateRequests
                || Object.prototype.hasOwnProperty.call(
                  pinnedHosts, host)) {
              ws.connectToServer();
              return;
            }
            const allowed = host !== 'localhost'
              && !host.endsWith('.localhost')
              && !host.endsWith('.local')
              && !host.endsWith('.internal')
              && (net.isIP(host)
                ? isPublicIp(host)
                : await resolvesPublic(host));
            if (allowed) {
              ws.connectToServer();
            } else {
              await ws.close({ code: 1008, reason: 'blocked' });
            }
          } catch {
            try { await ws.close({ code: 1008, reason: 'blocked' }); }
            catch { /* already closed */ }
          }
        });
      }
    }
  } catch (err) {
    fail(`driver: failed to launch Chromium: ${err.message}`);
    return;
  }
  const page = context.pages()[0] || await context.newPage();
  // RAH-C: two pdf/screenshot actions with the same name in
  // one bounded batch overwrote each other — the first
  // artefact was silently lost and both results named the
  // same file. Later duplicates get a -2/-3 suffix.
  const usedArtefactNames = new Set();
  const artefactFile = (dir, rawName, fallback, ext) => {
    const base = String(rawName || fallback)
      .replace(/[^A-Za-z0-9._-]/g, '_');
    let name = `${base}.${ext}`;
    // RAI-C: a pre-existing artefact from an earlier run in
    // the same profile, and case variants (Page/page) on a
    // case-insensitive filesystem, overwrote each other too.
    for (let n = 2;
      usedArtefactNames.has(`${dir}/${name}`.toLowerCase())
        || fs.existsSync(path.join(dir, name));
      n += 1) {
      name = `${base}-${n}.${ext}`;
    }
    usedArtefactNames.add(`${dir}/${name}`.toLowerCase());
    return path.join(dir, name);
  };
  const results = [];
  const outOfScopeUrls = [];
  // P3-17 (ultrafast mode): resolve a click/type/submit target — a
  // CSS selector, or an accessibility-tree ref ({role, name, exact?})
  // via page.getByRole. Python validates the shape before the run;
  // an unresolvable ref throws here and lands as a per-action error
  // result (the loop's try/catch), never a crash.
  const resolveTarget = (a) => {
    if (a.a11y && typeof a.a11y === 'object') {
      return page.getByRole(a.a11y.role, {
        name: a.a11y.name, exact: a.a11y.exact === true,
      });
    }
    return page.locator(a.selector);
  };
  // P3-17: display form of an action's target for the progress file
  // (selector, or role/name for an a11y-addressed action).
  const targetDisplay = (a) => {
    if (a.selector) return a.selector;
    if (a.a11y && typeof a.a11y === 'object') {
      return `${a.a11y.role || '?'}/${a.a11y.name || '?'}`;
    }
    return null;
  };
  // SG-0654: progress file, written after each action (best-effort —
  // a failed write never stops the run). Current action + live URL +
  // completed/total only; typed text, extracted text and field values
  // are never written here, so the live endpoint can surface the file
  // without leaking them.
  const progressFile = path.join(profileDir, 'browser.progress.json');
  const writeProgress = (index, action, selector) => {
    let liveUrl = '';
    try { liveUrl = page.url(); } catch { liveUrl = ''; }
    try {
      fs.writeFileSync(progressFile, JSON.stringify({
        action_index: index, action: action || '?',
        selector: selector || null, url: liveUrl || null,
        completed: index + 1, total: actions.length,
        updated_at: new Date().toISOString(),
      }));
    } catch { /* best-effort */ }
  };
  // SG-0659: after any step that can move the page (navigate, click,
  // submit), re-check the LIVE url against the allowlist and stop the
  // run on scope exit — a redirect or onward link the pre-run check
  // never saw. Returns true when the run must stop; records the
  // offending URL.
  const checkScopeOrStop = (index) => {
    let live = '';
    try { live = page.url(); } catch { live = ''; }
    if (!isUrlInScope(live, allowedPatterns)) {
      outOfScopeUrls.push(live);
      results.push({ action: 'scope', ok: false, out_of_scope: true,
                     url: live, error: 'navigation left the approved scope' });
      writeProgress(index, 'scope', null);
      return true;
    }
    return false;
  };
  // SG-0656 (D-BR-8): after a move, check the live URL + title for a
  // barrier and stop early with a `barrier` marker result (the
  // end-of-run Python detector fires on its url/title, so the route's
  // audit/response path is unchanged). Returns true when the run must
  // stop. Text markers are not checked here (see detectBarrierSignal).
  const checkBarrierOrStop = async (index) => {
    let liveUrl = '';
    let liveTitle = '';
    try { liveUrl = page.url(); } catch { liveUrl = ''; }
    try { liveTitle = await page.title(); } catch { liveTitle = ''; }
    const barrier = detectBarrierSignal(liveUrl, liveTitle);
    if (barrier) {
      results.push({ action: 'barrier', ok: false, barrier,
                     url: liveUrl, title: liveTitle });
      writeProgress(index, 'barrier', null);
      return true;
    }
    return false;
  };
  // After a move (navigate / click / submit): scope first, then the
  // barrier check. A click can navigate (link, submit, JS redirect).
  const afterMoveOrStop = async (index) => {
    if (checkScopeOrStop(index)) return true;
    return checkBarrierOrStop(index);
  };
  try {
    for (let i = 0; i < actions.length; i++) {
      const a = actions[i];
      // SG-0655: stop after the current action when cancel was
      // requested; the marker result records where the run stopped.
      if (fs.existsSync(cancelFile)) {
        results.push({ action: a.action || '?', ok: false, cancelled: true,
                       error: 'browser run cancelled' });
        writeProgress(i, a.action || '?', a.selector || null);
        break;
      }
      // SG-0655 (D-BR2-4): pause holds state — same boundary as
      // cancel, but the marker result carries paused + the index of
      // the first unexecuted action so the route can store the
      // remainder for resume.
      if (fs.existsSync(pauseFile)) {
        results.push({ action: 'paused', ok: false, paused: true,
                       action_index: i, error: 'browser run paused' });
        writeProgress(i, 'paused', null);
        break;
      }
      try {
        if (a.action === 'navigate') {
          // SG-0656: the goto response carries the HTTP status, so a
          // 401/403 is detected from the status, not the error string.
          const response = await page.goto(a.url, { waitUntil: 'domcontentloaded', timeout: 30000 });
          const status = response ? response.status() : null;
          results.push({ action: 'navigate', ok: true, url: page.url(), title: await page.title(), status });
          if (await afterMoveOrStop(i)) break;
        } else if (a.action === 'click') {
          await resolveTarget(a).click({ timeout: 15000 });
          results.push({ action: 'click', ok: true, selector: a.selector || null,
                         ...(a.a11y ? { a11y: a.a11y } : {}) });
          if (await afterMoveOrStop(i)) break;
        } else if (a.action === 'submit') {
          // SG-0650/SG-0657: a submit is a click on the submit control
          // (form / purchase / message per `purpose`), plus the same
          // scope + barrier re-checks as a click. The route guarantees
          // a matching review exists before the driver ever runs.
          // P3-17: the control may be addressed by a11y ref instead
          // of a selector (ultrafast mode).
          await resolveTarget(a).click({ timeout: 15000 });
          results.push({ action: 'submit', ok: true, selector: a.selector || null,
                         ...(a.a11y ? { a11y: a.a11y } : {}) });
          if (await afterMoveOrStop(i)) break;
        } else if (a.action === 'type') {
          await resolveTarget(a).fill(a.text ?? '', { timeout: 15000 });
          // P3-17: the result never carries the typed text. When the
          // action names a secret, the marker is recorded so the
          // trace shows WHICH secret was typed, never its value.
          results.push({ action: 'type', ok: true, selector: a.selector || null,
                         ...(a.a11y ? { a11y: a.a11y } : {}),
                         ...(typeof a.secret === 'string' && a.secret
                             ? { secret: `<secret:${a.secret}>` } : {}) });
        } else if (a.action === 'a11y_snapshot') {
          // P3-17 (ultrafast mode): the accessibility tree the agent
          // picks role+name targets from. page.accessibility.snapshot()
          // does not exist in playwright-core 1.65.2 (verified live),
          // so the tree comes from CDP Accessibility.getFullAXTree,
          // converted by buildAxTree into a nested role/name tree.
          // Serialised + capped — a large page's tree is cut at
          // 20,000 chars with truncated: true, never an unbounded
          // result.
          const cdp = await page.context().newCDPSession(page);
          let tree = null;
          try {
            const { nodes } = await cdp.send('Accessibility.getFullAXTree', {});
            tree = buildAxTree(nodes || []);
          } finally {
            try { await cdp.detach(); } catch { /* already closed */ }
          }
          const serialized = JSON.stringify(tree || null);
          const capped = serialized.length > 20000;
          results.push({ action: 'a11y_snapshot', ok: true,
                         tree: capped ? serialized.slice(0, 20000) : serialized,
                         truncated: capped });
        } else if (a.action === 'extract') {
          if (a.fields && typeof a.fields === 'object' && !Array.isArray(a.fields)) {
            // SG-0651: structured extraction — one textContent per
            // named field; a selector matching nothing yields null
            // (listed in `missing`), never an error; each value is
            // capped at 2000 chars (Python truncates again, defence
            // in depth).
            const out = {};
            const missing = [];
            for (const [name, sel] of Object.entries(a.fields)) {
              let value = null;
              try { value = await page.textContent(sel, { timeout: 15000 }); } catch { value = null; }
              if (value == null) { missing.push(name); out[name] = null; }
              else out[name] = String(value).slice(0, 2000);
            }
            results.push({ action: 'extract', ok: true, selector: a.selector || null, fields: out, missing });
          } else {
            const text = a.selector
              ? await page.textContent(a.selector, { timeout: 15000 })
              : await page.evaluate(() => document.body ? document.body.innerText.slice(0, 8000) : '');
            results.push({ action: 'extract', ok: true, selector: a.selector || null, text: text || '' });
          }
        } else if (a.action === 'screenshot') {
          const file = artefactFile(shotDir, a.name, 'shot', 'png');
          // P3-27: fullPage is opt-in (pixel-RAG tile render); every
          // other caller keeps the viewport-only screenshot.
          await page.screenshot({ path: file, fullPage: a.fullPage === true });
          results.push({ action: 'screenshot', ok: true, screenshot: file });
        } else if (a.action === 'pdf') {
          const file = artefactFile(pdfDir, a.name, 'page', 'pdf');
          await page.pdf({ path: file, printBackground: true, format: 'A4' });
          results.push({ action: 'pdf', ok: true, pdf: file });
        } else {
          results.push({ action: a.action || '?', ok: false, error: 'unknown action' });
        }
      } catch (err) {
        results.push({ action: a.action || '?', ok: false, error: String(err.message || err).slice(0, 500) });
      }
      writeProgress(i, a.action, targetDisplay(a));
    }
  } finally {
    await context.close();
  }
  console.log(JSON.stringify({
    results,
    trackers_blocked: trackersBlocked,
    out_of_scope: outOfScopeUrls.length > 0,
    out_of_scope_urls: outOfScopeUrls,
    // SG-0655: top-level flag so the Python wrapper need not infer
    // cancellation from the marker result alone.
    cancelled: results.some((r) => r.cancelled === true),
    // SG-0655 (D-BR2-4): top-level pause flag + the index of the
    // first unexecuted action (from the paused marker result).
    paused: results.some((r) => r.paused === true),
    paused_index: (() => {
      const marker = results.find((r) => r.paused === true);
      return marker && Number.isInteger(marker.action_index) ? marker.action_index : null;
    })(),
  }));
};

main();
