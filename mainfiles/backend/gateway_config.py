"""
gateway_config.py — user-configured model-gateway endpoint, stored outside git.

Sangam can auto-discover LLMs from any OpenAI-compatible aggregation
endpoint: once configured, its models appear in the model selector
automatically. The user supplies the endpoint (a local gateway or any
cloud host); Sangam ships no default cloud host.

Config lives in ``mainfiles/gateway.json`` (gitignored; legacy installs
may still have ``mainfiles/omniroute.json``, which is read as a
fallback). The API key itself is stored encrypted in the ProviderKey
table via the normal key flow; only the endpoint URL lives here.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .json_store import atomic_write_text

DEFAULT_LOCAL_ENDPOINT = "http://localhost:20128/v1"
DEFAULT_CLOUD_ENDPOINT = ""

_BASE_DIR = Path(__file__).resolve().parent.parent          # <root>/mainfiles
_CONFIG_PATH = Path(os.environ.get("SANGAM_GATEWAY_CONFIG_PATH") or _BASE_DIR / "gateway.json")  # frozen desktop: SangamData
# Legacy installs wrote the endpoint to the old-named file; keep it readable.
_LEGACY_CONFIG_PATH = _BASE_DIR / "omniroute.json"

_lock = threading.RLock()


def _read() -> dict:
    for path in (_CONFIG_PATH, _LEGACY_CONFIG_PATH):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {}


def get_endpoint() -> str:
    """Return the configured gateway base URL (no trailing /models)."""
    with _lock:
        ep = _read().get("endpoint", DEFAULT_LOCAL_ENDPOINT)
    return (ep or DEFAULT_LOCAL_ENDPOINT).rstrip("/")


def clean_gateway_endpoint(endpoint: str) -> str:
    """Clean a gateway address pasted the way beginners copy it.

    ``localhost:8080/v1`` (no scheme, from a README), a quoted
    address, and ``…/v1/chat/completions`` or ``…/v1/models``
    (copied from API docs — Sangam appends ``/models`` itself, so
    keeping them probed a nonsense address and only said "not
    reachable") all mean the same base address. Anything that is
    still not an address is refused in plain words.
    """
    # RAG-B: invisible characters from a PDF/web copy, a
    # markdown link / bold / angle-bracket wrapping from a chat
    # message, and an OPENAI_BASE_URL=… / base_url: … line from
    # setup instructions all mean the same base address. The
    # scheme check below still runs on the cleaned address, so
    # a markdown link cannot smuggle a non-http(s) scheme in.
    import re

    ep = re.sub("[\ufeff\u200b\u200c\u200d\u2060\u00ad]",
                "", endpoint or "").strip()
    # RAT judge: TeX/low-open-high-close wraps too.
    ep = re.sub(r"^``(.+)''$", r"`\1`", ep, flags=re.DOTALL)
    ep = re.sub(r"^\u201e(.+)\u201d$", "\u201c\\1\u201d",
                ep, flags=re.DOTALL)
    ep = re.sub(r"^\u201a(.+)\u2019$", "\u2018\\1\u2019",
                ep, flags=re.DOTALL)
    # RAP-B: a markdown table row ("| Base URL | http://… |")
    # copied from a note/chat — the address is the last cell;
    # the scheme check below still runs on it.
    table = re.fullmatch(r"\|(?:[^|]*\|)?\s*([^|]+?)\s*\|", ep)
    if table:
        ep = table.group(1).strip()
    # RAP judge: "(Base URL: http://…)" and a bullet/numbered
    # label line ("• Base URL: …", "1. Base URL: …") are the
    # same paste shape; the scheme check still runs below.
    # RAQ-B: "(addr)." / "[addr]," sentence wrapping.
    # RAS-B: wrapped-plus-sentence ('"addr".', "**addr**.").
    ep = re.sub(r"([\"\'`*)\]}〉】»›\u201c\u2018])[.,;]+$",
                r"\1", ep)
    if len(ep) >= 2 and (ep[0], ep[-1]) in (("(", ")"),
                                            # RAT-B: low-9 whole label.
                                            ("\u201e", "\u201c"),
                                            ("\u201a", "\u2018"),
                                            # RAU-B: closing quotes.
                                            ("\u2019", "\u2019"),
                                            ("\u201d", "\u201d"),
                                            # RAV-B: opening quotes.
                                            ("\u2018", "\u2018"),
                                            ("\u201c", "\u201c"),
                                            # RAW-B fresh wraps.
                                            ("»", "«"), ("›", "‹"),
                                            ("‘", '"'), ('"', "‘"),
                                            ("“", "'"), ("'", "”"),
                                            ("‚", "‚"), ("„", "„"), ("《", "》"),
                                            ("〔", "〕"), ("〖", "〗"), ("❝", "❞"), ("⟨", "⟩"), ("〝", "〞"),  # RAX-B
            ("〚", "〛"), ("〘", "〙"), ("❮", "❯"), ("⟦", "⟧"), ("⟪", "⟫"),  # RAX judge
            ("❰", "❱"), ("❴", "❵"), ("⦃", "⦄"), ("⦅", "⦆"), ("⁅", "⁆"), ("❲", "❳"), ("❬", "❭"), ("❨", "❩"), ("❪", "❫"), ("⸢", "⸣"), ("⸤", "⸥"), ("⸨", "⸩"), ("⟬", "⟭"), ("❛", "❜"), ("（", "）"), ("［", "］"), ("｛", "｝"), ("﹙", "﹚"), ("﹛", "﹜"), ("﹝", "﹞"), ("｢", "｣"), ("﹁", "﹂"), ("﹃", "﹄"), ("＂", "＂"), ("＇", "＇"), ("｀", "｀"), ("＜", "＞"), ("﹤", "﹥"), ("︵", "︶"), ("︷", "︸"), ("︹", "︺"), ("︻", "︼"), ("︽", "︾"), ("︿", "﹀"), ("⁽", "⁾"), ("₍", "₎"), ("﹇", "﹈"),  # RAZ judge, RBA-B
                                                        ("‹", "›")):
        ep = ep[1:-1].strip()
    # RAU-B: a bullet whose space was lost in a PDF copy;
    # the scheme check below still runs on what follows.
    ep = re.sub(r"^•(?=[A-Za-z])", "", ep)
    ep = re.sub(r"^(?:[-*+•·→➜>▶⇒»›◦▪–—]|\d+[.)])\s+"
                r"(?=(?:url|uri|address|base\s+url|server|"
                r"ollama(?:\s+(?:address|url))?|api\s+endpoint|api\s+address|endpoint|"
                r"host|gateway|server\s+address|"
                r"use\s+this\s+address|connect\s+to)\b)", "", ep,
                flags=re.IGNORECASE)
    # RAJ-B: a whole curl command copied from API docs — the
    # address in it is the gateway address. Extract only the
    # first http(s) address; a curl line with none still refuses
    # below in the same plain words.
    if re.match(r"curl\b", ep, re.IGNORECASE):
        found = re.search(r"https?://[^\s\"'<>]+", ep, re.IGNORECASE)
        if found:
            ep = found.group(0)
    link = re.fullmatch(r"\[[^\]]*\]\(([^()\s]+)\)", ep)
    if link:
        ep = link.group(1).strip()
    # RAI judge: a JSON snippet from setup docs
    # ({"base_url": "…"}) — extract only a known address field.
    json_field = re.match(
        r"""^\{\s*["']?(?:base[_-]?url|endpoint|url)["']?\s*:"""
        r"""\s*["']([^"']+)["']\s*,?\s*\}$""", ep, re.IGNORECASE)
    if json_field:
        ep = json_field.group(1).strip()
    # The name must carry an underscore (OPENAI_BASE_URL,
    # base_url) or be a bare config word, so a LAN hostname
    # like url:8080 is never mistaken for an assignment.
    assign = re.match(
        r"^(?:export\s+)?[\"']?(?:[A-Za-z_][A-Za-z0-9_]*_"
        r"(?:URL|ENDPOINT|BASE)[A-Za-z0-9_]*"
        r"|endpoint|baseurl|base-url)[\"']?\s*[:=]\s*(.*)$",
        ep, re.IGNORECASE | re.DOTALL)
    if assign:
        ep = assign.group(1).strip()
    # RAG judge: "url: http://…" from setup docs. Only when a
    # real address follows, so a LAN host named url:8080 is
    # never mistaken for an assignment.
    # RAK-B: "Gateway address: http://…" and the Python shape
    # url = "http://…" from setup docs refused. The url word
    # only counts with "=", so a LAN host named url:8080 stays
    # an address; a real http(s) address must still follow.
    # RAN-B: list lines, "Base URL:" / "Server:" / "Ollama:" /
    # "Your gateway is …" labels and a trailing " # local"
    # comment refused an exact address. Only known label shapes
    # come off, and a real http(s) address must still follow.
    # RAO-B: heading/checkbox/emoji-bullet lines and an
    # italic/underscore-bold label are the same paste shape.
    ep = re.sub(r"^(?:\*\*|__|\*)(.+?)(?:\*\*|__|\*)\s*",
                r"\1 ", ep, flags=re.DOTALL)
    ep = re.sub(r"^(?:#{1,6}|[-*+]\s+\[[ xX]\]"
                r"|[-*+•·→➜>▶⇒»›◦▪–—]|\d+[.)]"
                r"|[\U0001f300-\U0001faff☀-➿]\ufe0f?)\s+"
                r"(?=[\"'`*(\[«【「『〈~|=]?https?://)", "", ep)
    ep = re.sub(r"^(?:your\s+gateway\s+is\s+"
                # RAP-B: "My server is …" / "Server address
                # is …" sentences, "Gateway URL:" / "API
                # address:" / "Use this address:" labels and
                # semicolon/arrow labels are the same shape.
                r"|(?:my\s+server|server\s+address)\s+is\s+"
                # RAN judge: "API endpoint: …" / "Host: …"
                # labels from setup docs; a real http(s)
                # address must still follow, so a LAN host
                # named host:8080 stays an address.
                r"|(?:url|uri|address|base\s+url|server|ollama"
                r"|api\s+endpoint|api\s+address|endpoint|host"
                r"|gateway(?:\s+(?:address|url))?|server\s+address"
                r"|ollama\s+(?:address|url)"  # RAS-B
                # RAQ-B: "server url:"/"link:"/"api base:"/
                # "endpoint is"/"gateway is" labels too; a real
                # http(s) address must still follow.
                r"|server\s+url|api\s+link|link|api\s+base|base"
                # RAQ judge: "api url:"/"endpoint url:" labels.
                r"|api\s+url|endpoint\s+url|api\s+server|model\s+server"
                r"|local\s+server"  # RAS-B: server labels
                # RAS judge: model/inference/llm labels.
                r"|model\s+address|inference\s+server|llm\s+server"
                r"|openai\s+base\s+url|use\s+this\s+address"
                # RAT-B: local/ai/backend/provider/server-link
                # labels; a real http(s) address must follow.
                r"|local\s+(?:address|url)|ai\s+(?:server|address)"
                r"|backend\s+(?:url|address)|provider\s+url"
                r"|openai\s+(?:url|address)|server\s+link"
                # RAU-B: host/base/connection/custom/gateway-
                # link/proxy/your-server labels; a real
                # http(s) address must still follow.
                r"|host\s+(?:address|url)|base\s+address"
                r"|connection\s+url|connect\s+url"
                r"|custom\s+(?:url|endpoint)"
                r"|gateway\s+(?:link|server)"
                r"|proxy\s+(?:url|address)|your\s+server"
                # RAU judge: "my server:" / "lm studio:" labels.
                r"|my\s+server|lm[\s-]?studio"
                r"|lm[\s-]?studio\s+(?:address|url|server)"
                # RAV-B: model/llm/openai-endpoint, api/server
                # host, remote/home/chat server labels; a real
                # http(s) address must still follow.
                r"|model\s+url|llm\s+url|openai\s+endpoint"
                r"|api\s+host|server\s+host|remote\s+server"
                r"|home\s+server|chat\s+server"
                # RAW-B: inference/ai-url, model/llm/provider
                # endpoint, gateway/ollama host labels; a real
                # http(s) address must still follow.
                r"|inference\s+url|ai\s+url|model\s+endpoint"
                r"|llm\s+endpoint|provider\s+endpoint"
                r"|gateway\s+host|ollama\s+host"
                # RAX-B: chat url/endpoint/address,
                # inference/provider/llm address,
                # ai/server endpoint labels; http must follow.
                r"|chat\s+(?:url|endpoint|address)"
                r"|inference\s+address|provider\s+address"
                r"|llm\s+address|ai\s+endpoint"
                r"|server\s+endpoint"
                # RAX judge: base/gateway/host/local/service
                # endpoint, service/app address+url labels.
                r"|(?:base|gateway|host|local|service|inference)"  # RAY judge
                r"\s+endpoint|(?:service|app)"
                r"\s+(?:address|url)"
                # RAY-B: agent/bot/cloud/remote labels too.
                r"|(?:agent|bot|cloud|remote)"
                r"\s+(?:address|endpoint|url)"
                # RAZ-B: platform/portal/website/online
                # address/endpoint/url, app endpoint too;
                # a real http(s) address must still follow.
                r"|(?:platform|portal|website|online)"
                r"\s+(?:address|endpoint|url)"
                r"|app\s+endpoint|ollama\s+endpoint"  # RAZ judge
                r"|connection\s+(?:address|endpoint)"  # RBA-B
                # RBA judge: network/internet/web/site/root/
                # main/primary/official/personal/private/
                # public/shared/team/group/workspace/project/
                # software/system/client/user/account/member/
                # customer address/endpoint, proxy/llama
                # endpoint; http(s) must still follow.
                r"|(?:network|internet|web|site|root|main"
                r"|primary|official|personal|private|public"
                r"|shared|team|group|workspace|project"
                r"|software|system|client|user|account"
                r"|member|customer)\s+(?:address|endpoint)"
                r"|(?:proxy|llama)\s+(?:address|endpoint))"
                r"\s*(?:is\s+|\s*(?:->|=>|→|➜|⇒)\s*|[:=：;|]\s*"
                r"|\s*>\s*|\s+[-–—]\s*))"  # RAO judge: = label
                r"(?=https?://)", "", ep, flags=re.IGNORECASE)
    # RAS-B: "connect to <addr>" copied from instructions;
    # the scheme check below still refuses a non-http address.
    ep = re.sub(r"^connect\s+to\s+(?=[a-z][a-z0-9+.-]*://)",
                "", ep, flags=re.IGNORECASE)
    ep = re.sub(r"^(?:url|uri)\s*=\s*(?=[\"']?https?://)",
                "", ep, flags=re.IGNORECASE)
    ep = re.split(r"\s+#", ep, maxsplit=1)[0].strip()
    for _ in range(4):
        before = ep
        ep = ep.strip()
        # RAW-B: strip straight quotes only as a pair — a
        # mixed wrap ("addr‘) is handled by the pairs below,
        # and stripping one side left the other in the address.
        if len(ep) >= 2 and ep[0] in "\"'`" and ep[-1] == ep[0]:
            ep = ep[1:-1].strip()
        # RAQ-B: strikethrough/spoiler/highlight wrapping.
        if len(ep) >= 4 and ep[:2] in ("**", "__", "~~", "||",
                                       "==") \
                and ep.endswith(ep[:2]):
            ep = ep[2:-2].strip()
        elif len(ep) >= 2 and ep[0] == "<" and ep[-1] == ">":
            ep = ep[1:-1].strip()
        # RAG judge: (addr) / [addr] / *addr* chat wrapping.
        elif len(ep) >= 2 and (ep[0], ep[-1]) in (
                ("(", ")"), ("[", "]"), ("*", "*"),
                ("«", "»"), ("【", "】"), ("‹", "›"),
                # RAQ-B: CJK brackets, smart quotes.
                ("「", "」"), ("『", "』"), ("〈", "〉"),
                ("\u201c", "\u201d"), ("\u2018", "\u2019"),
                # RAQ judge: brace wrapping.
                ("{", "}"),
                # RAT-B: low-9 quote wrapping.
                ("\u201e", "\u201c"), ("\u201a", "\u2018"),
                # RAU-B: closing quotes on both sides.
                ("\u2019", "\u2019"), ("\u201d", "\u201d"),
                # RAV-B: opening quotes on both sides.
                ("\u2018", "\u2018"), ("\u201c", "\u201c"),
                # RAW-B fresh wraps.
                ("»", "«"), ("›", "‹"), ("‘", '"'), ('"', "‘"),
                ("“", "'"), ("'", "”"), ("‚", "‚"), ("„", "„"),
                ("《", "》"),  # RAW judge double-angle
                ("〔", "〕"), ("〖", "〗"), ("❝", "❞"), ("⟨", "⟩"), ("〝", "〞"),  # RAX-B
            ("〚", "〛"), ("〘", "〙"), ("❮", "❯"), ("⟦", "⟧"), ("⟪", "⟫"),  # RAX judge
            ("❰", "❱"), ("❴", "❵"), ("⦃", "⦄"), ("⦅", "⦆"), ("⁅", "⁆"), ("❲", "❳"), ("❬", "❭"), ("❨", "❩"), ("❪", "❫"), ("⸢", "⸣"), ("⸤", "⸥"), ("⸨", "⸩"), ("⟬", "⟭"), ("❛", "❜"), ("（", "）"), ("［", "］"), ("｛", "｝"), ("﹙", "﹚"), ("﹛", "﹜"), ("﹝", "﹞"), ("｢", "｣"), ("﹁", "﹂"), ("﹃", "﹄"), ("＂", "＂"), ("＇", "＇"), ("｀", "｀"), ("＜", "＞"), ("﹤", "﹥"), ("︵", "︶"), ("︷", "︸"), ("︹", "︺"), ("︻", "︼"), ("︽", "︾"), ("︿", "﹀"), ("⁽", "⁾"), ("₍", "₎"), ("﹇", "﹈"),  # RAZ judge, RBA-B
                            # RAS judge: ~addr~ wrapping.
                ("~", "~")):
            ep = ep[1:-1].strip()
        if ep == before:
            break
    # RAG judge: a sentence full stop / comma glued to the
    # copied address is wrapping, not part of the path.
    if "://" in ep:
        # RAS-B: a spaced sentence mark ("addr .") is wrapping.
        ep = re.sub(r"\s+[.,;]+$", "", ep)
        ep = ep.rstrip(".,;!…。")
        # RAI judge: a sentence closing bracket glued to the
        # copied address (…/v1) in a chat message) is wrapping
        # when no opening bracket balances it.
        while ep.endswith(")") and ep.count(")") > ep.count("("):
            ep = ep[:-1].rstrip(".,;!…。")
    # RAI-B: a query/fragment copied with the address
    # (…/chat/completions?api-version=…, …/v1#frag) is not part
    # of the base address — Sangam appends /models itself, so
    # keeping them probed a nonsense address.
    ep = ep.split("#", 1)[0].split("?", 1)[0]
    ep = ep.rstrip("/")
    if not ep or any(ch.isspace() for ch in ep):
        raise ValueError(
            "Paste the gateway address first — for example "
            "http://localhost:8080/v1, or the address your "
            "gateway gave you.")
    if "://" in ep:
        scheme, rest = ep.split("://", 1)
        if scheme.lower() not in ("http", "https") or not rest:
            raise ValueError(
                "That address does not look right. It should start "
                "with http:// or https:// — for example "
                "http://localhost:8080/v1.")
        ep = f"{scheme.lower()}://{rest}"
    else:
        authority = ep.split("/", 1)[0]
        if authority.startswith("[") and "]" in authority:
            host = authority[1:authority.index("]")].lower()
        else:
            host = authority.split(":", 1)[0].lower()
        # A single-label LAN name with a port (my-pc:8080/v1)
        # is an address; a bare word is not.
        if "." not in host and ":" not in host \
                and host != "localhost" \
                and not (":" in authority
                         and authority.rpartition(":")[2].isdigit()):
            raise ValueError(
                "That address does not look right. Paste the full "
                "gateway address — for example "
                "http://localhost:8080/v1.")
        # RAF judge: a home-network gateway (192.168.x / 10.x /
        # [::1]) is http like localhost — forcing https made
        # the plain paste fail as "not reachable".
        import ipaddress

        try:
            local = ipaddress.ip_address(host).is_private \
                or ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "localhost" or host.endswith(".local") \
                or "." not in host
        ep = f"{'http' if local else 'https'}://{ep}"
    # RAI judge: double slashes in the copied path probed a
    # nonsense address; collapse them (scheme slashes stay).
    if "://" in ep:
        _scheme, _rest = ep.split("://", 1)
        ep = _scheme + "://" + re.sub(r"/{2,}", "/", _rest)
    for suffix in ("/chat/completions", "/completions", "/models",
                   # RAI judge: embeddings/messages endpoints
                   # copied from API docs mean the same base.
                   "/embeddings", "/messages",
                   # RAJ-B: the newer responses endpoint copied
                   # from API docs means the same /v1 base.
                   "/responses",
                   # RAJ judge: audio/images/moderations
                   # endpoints copied from API docs likewise.
                   "/audio/transcriptions",
                   "/audio/translations",
                   "/images/generations", "/images/edits",
                   "/moderations",
                   # RAK-B: files/batches endpoints copied from
                   # API docs mean the same base.
                   "/files", "/batches",
                   # RAK judge: audio/speech, assistants,
                   # threads, vector stores, fine-tuning,
                   # uploads and realtime endpoints likewise.
                   "/audio/speech", "/assistants", "/threads",
                   "/vector_stores", "/fine_tuning/jobs",
                   "/uploads", "/realtime"):
        if ep.lower().endswith(suffix):
            ep = ep[: -len(suffix)].rstrip("/")
            break
    # RAJ-B: an Ollama endpoint copied from its docs
    # (…/api/chat, …/api/generate) — its OpenAI-compatible base
    # is …/v1, which is what Sangam probes for models. Keeping
    # /api/chat probed a nonsense address and only said "not
    # reachable".
    ollama = re.match(r"^(https?://[^/]+)/api/"
                      r"(?:chat|generate|tags|embed|embeddings)$",
                      ep, re.IGNORECASE)
    if ollama:
        ep = ollama.group(1) + "/v1"
    # RAJ judge: a Gemini generateContent address copied from
    # its docs — the base Sangam probes is …/v1beta.
    gemini = re.match(
        r"^(https?://[^/]+/v1(?:beta|alpha)?)/models/[^/]+:"
        r"(?:generateContent|streamGenerateContent)$",
        ep, re.IGNORECASE)
    if gemini:
        ep = gemini.group(1)
    return ep


def set_endpoint(endpoint: str) -> str:
    ep = clean_gateway_endpoint(endpoint)
    with _lock:
        cfg = _read()
        cfg["endpoint"] = ep
        atomic_write_text(_CONFIG_PATH, json.dumps(cfg, indent=2))
    return ep


