"""P30-EXTRACT-RAG: unseen fold/charset/shell/chunk states.

Failing-first probes confirmed on base 7ae922bd: bidi/format
controls split words, Sinhala/Syriac marks fragment, compound
separators (minus/fullwidth slash) never join, Malayalam chillu
and Indic anusvara spellings never meet, Japanese homophone/
small/iteration kana never meet, Ethiopic/Georgian/Urdu variant
letters never meet, Germanic digraph spellings (Mueller/Müller)
score 0, C++/C#/.NET spellings score 0, NBSP-grouped numbers and
fractions/units never meet, Kangxi/squared letters tokenise to
nothing, rerank crashes on a -1 distance, citations claim float
chunk indexes and validate against the wrong chunk, ISO-2022
bodies without a declaration stay escape soup, legacy bytes
under a different legacy declaration stay soup, Nuxt devalue /
Remix / SvelteKit embedded payloads are refused, transcripts
and several structured facts are dropped, separator capture
groups pollute chunks, setext headings and long fences mis-split,
and hard cuts can start a chunk on a bare vowel sign.
"""
import json

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    make_citation,
    query_term_coverage,
    rerank,
    tokenize,
)
from backend.ingest_url import decode_body
from backend.rag import chunk_text, validate_citations
from backend.web_extract import extract_html

BODY = " ".join(
    ["The monsoon arrived over the hills and the river rose "
     "slowly through the green valley towns."] * 3)


def _score(query, doc):
    return bm25_scores(query, [doc, "unrelated zebra quantum"])[0]


def _clauses(query):
    clause = keyword_where_document(query)
    if clause is None:
        return []
    return clause.get("$or", [clause])


def _prefetched(query, doc):
    """Would the Chroma prefilter fetch *doc* for *query*?"""
    import re
    for clause in _clauses(query):
        if "$contains" in clause and clause["$contains"] in doc:
            return True
        if "$regex" in clause and re.search(clause["$regex"], doc):
            return True
    return False


# --- search folds ---------------------------------------------------

def test_format_controls_do_not_split_words():
    for mark in ("\u200e", "\u200f", "\u061c", "\u202a", "\u2066",
                 "\ufeff", "\ufe0f"):
        assert _score("hello", f"hel{mark}lo world") > 0, repr(mark)
        assert _prefetched("hello", f"hel{mark}lo world"), repr(mark)


def test_sinhala_and_syriac_words_stay_whole():
    # Sinhala vowel signs/virama were outside the token mark
    # ranges: every word fragmented and the signs were dropped.
    assert tokenize("ශ්‍රී ලංකාව")
    assert _score("ශ්‍රී", "ශ්‍රී ලංකාව අලංකාරයි") > 0
    assert _score("ශ්රී", "ශ්‍රී ලංකාව") > 0  # ZWJ-less spelling
    assert _prefetched("ශ්රී", "ශ්‍රී ලංකාව")
    # Syriac vowel points likewise.
    assert _score("ܫܠܡܐ", "ܫܠܡܐ ܒܪܢܫܐ") > 0


def test_more_compound_separators_join():
    for doc in ("well\u2212known", "well\u2012known",
                "well\u2015known", "TCP\uff0fIP", "node\u2024js",
                "snake\uff3fcase"):
        joined = "".join(
            ch for ch in doc.lower() if ch.isalnum())
        assert _score(joined, doc) > 0, doc
        assert _prefetched(joined, doc), doc


def test_modifier_apostrophe_contraction():
    assert _score("dont", "don\u02bct stop") > 0
    assert _prefetched("dont", "don\u02bct stop")


def test_malayalam_chillu_meets_virama_spelling():
    assert _score("അവന്", "അവൻ വന്നു") > 0
    assert _score("അവൻ", "അവന്\u200d വന്നു") > 0
    assert _prefetched("അവന്", "അവൻ വന്നു")


def test_indic_anusvara_meets_nasal_conjunct():
    assert _score("हिंदी", "हिन्दी भाषा") > 0
    assert _score("हिन्दी", "हिंदी भाषा") > 0
    assert _score("संगम", "सङ्गम कथा") > 0
    assert _score("हंसी", "हँसी आई") > 0
    assert _prefetched("हिंदी", "हिन्दी भाषा")
    assert _prefetched("हिन्दी", "हिंदी भाषा")


def test_japanese_kana_variants_meet():
    assert _score("ず", "づ") > 0
    assert _score("じ", "ぢ") > 0
    assert _score("きや", "きゃ") > 0
    assert _score("人人", "人々") > 0
    assert _prefetched("ず", "づ")
    assert _prefetched("きや", "きゃ")


def test_ethiopic_georgian_urdu_variant_letters_meet():
    assert _score("ሠላም", "ሰላም ለዓለም") > 0
    assert _prefetched("ሠላም", "ሰላም ለዓለም")
    assert _score("აბ", "ႠႡ") > 0  # Mkhedruli vs Mtavruli
    assert _prefetched("აბგ", "ႠႡႢ")
    assert _score("ھے", "ہے") > 0
    assert _prefetched("ھے", "ہے")


def test_germanic_digraph_spellings_meet():
    assert _score("mueller", "Müller report") > 0
    assert _score("muller", "Mueller report") > 0
    assert _score("Müller", "Mueller report") > 0
    assert _score("soeren", "Søren Kierkegaard") > 0
    assert _prefetched("mueller", "Müller report")
    assert query_term_coverage("mueller report",
                               "Müller report") == 1.0
    assert query_term_coverage("muller report",
                               "Mueller report") == 1.0


def test_tech_spellings_meet():
    assert _score("cpp", "C++ programming") > 0
    assert _score("c++", "cpp programming") > 0
    assert _score("csharp", "C# code") > 0
    assert _score("dotnet", ".NET code") > 0
    assert _prefetched("cpp", "C++ programming")
    assert _prefetched("dotnet", ".NET code")


def test_grouped_numbers_fractions_units_meet():
    assert _score("1000", "1\u202f000 rupees") > 0
    assert _score("1000", "1\u00a0000 rupees") > 0
    assert _prefetched("1000", "1\u202f000 rupees")
    assert _score("1/2", "½ cup flour") > 0
    assert _score("½", "1/2 cup flour") > 0
    assert _score("30c", "30℃ outside") > 0
    assert _prefetched("30c", "30℃ outside")
    assert _score("ug", "µg dose") > 0


def test_kangxi_and_squared_letters_tokenise():
    assert _score("一", "⼀") > 0
    assert _prefetched("一", "⼀")
    assert "b" in tokenize("🄱")


def test_rerank_and_citation_honesty():
    for bad in (-1.0, -0.5, float("nan"), float("inf"), True):
        out = rerank("river", [{"text": "river valley",
                                "vector_score": bad, "id": "1"}])
        assert out[0]["score"] == out[0]["score"]  # not NaN
        assert 0.0 <= out[0]["score"] <= 1.0
    cit = make_citation({"text": "river valley", "chunk_index": 2.0,
                         "section_title": {"x": 1}, "filename": 123})
    assert cit["chunk_index"] is None
    assert cit["section_title"] == ""
    assert cit["filename"] == ""


def test_validate_citations_honours_chunk_and_trivial_quote():
    chunks = [{"text": "river valley flows", "file_id": "f1",
               "chunk_index": 2}]
    wrong = validate_citations(
        [{"quote": "river valley", "file_id": "f1",
          "chunk_index": 5}], chunks)
    assert wrong["valid"] is False
    right = validate_citations(
        [{"quote": "river valley", "file_id": "f1",
          "chunk_index": 2}], chunks)
    assert right["valid"] is True
    trivial = validate_citations([{"quote": "river"}], chunks)
    assert trivial["valid"] is False


# --- charset --------------------------------------------------------

def test_iso2022_without_declaration_decodes():
    jp = "こんにちは世界、今日は良い天気です。日本語の文章です。"
    assert decode_body(jp.encode("iso2022_jp"), "") == jp
    kr = "안녕하세요 세계 오늘은 날씨가 좋습니다 한국어 문장입니다"
    assert decode_body(kr.encode("iso2022_kr"), "") == kr


def test_superset_codecs_for_declared_labels():
    # GB18030-only characters under a gbk declaration, CP949-only
    # syllables under euc-kr, HKSCS under big5: browsers decode
    # these with the superset decoder; replacement soup is wrong.
    text = "𠀀中文文章测试内容这是简体中文的长篇文章内容。"
    assert decode_body(text.encode("gb18030"), "gbk") == text
    assert decode_body("뷁".encode("cp949"), "euc-kr") == "뷁"
    assert decode_body(b"\x87\x40", "big5") == "䏰"


def test_legacy_bytes_under_wrong_legacy_declaration():
    jp = "こんにちは世界、今日は良い天気です。日本語の文章です。"
    assert decode_body(jp.encode("euc_jp"), "shift_jis") == jp
    assert decode_body(jp.encode("cp932"), "euc-jp") == jp
    tw = "繁體中文文章測試內容這是繁體中文的長篇文章內容。"
    assert decode_body(tw.encode("big5"), "gbk") == tw
    ru = "Привет мир сегодня хорошая погода русская статья текст"
    assert decode_body(ru.encode("cp1251"), "windows-1252") == ru
    # Genuine declared readings are never second-guessed.
    fr = "Café résumé naïve façade piñata jalapeño señor élève"
    assert decode_body(fr.encode("cp1252"), "windows-1252") == fr
    assert decode_body(ru.encode("cp1251"), "windows-1251") == ru


def test_more_legacy_candidates_undeclared():
    ru = "Привет мир сегодня хорошая погода русская статья текст"
    assert decode_body(ru.encode("koi8_r"), "utf-8") == ru
    cs = "Příliš žluťoučký kůň úpěl ďábelské ódy český text"
    assert decode_body(cs.encode("cp1250"), "utf-8") == cs


def test_short_utf8_under_cp1251_declaration():
    assert decode_body("café résumé".encode(),
                       "windows-1251") == "café résumé"


# --- extraction shells ----------------------------------------------

def _page(body):
    return ("<html><head><title>T</title></head>"
            f"<body>{body}</body></html>")


def test_embedded_nuxt_devalue_remix_sveltekit():
    nuxt = _page(
        '<div id="__nuxt"></div>'
        '<script type="application/json" id="__NUXT_DATA__">'
        '[{"article":1},{"title":2,"body":3},"Monsoon",'
        f'"{BODY}"]</script>')
    result = extract_html(nuxt, "https://example.org/x")
    assert "monsoon arrived" in result["markdown"]
    assert any("embedded" in w for w in result["warnings"])

    remix = _page(
        '<div id="root"></div><script>window.__remixContext = '
        '{"state":{"loaderData":{"routes/article":'
        f'{{"title":"Monsoon","body":"{BODY}"}}}}}}}};</script>')
    result = extract_html(remix, "https://example.org/x")
    assert "monsoon arrived" in result["markdown"]

    inner = json.dumps({"title": "Monsoon", "body": BODY})
    svelte = _page(
        '<div id="app"></div>'
        '<script type="application/json" data-sveltekit-fetched '
        'data-url="/api/article">'
        + json.dumps({"status": 200, "body": inner}) + "</script>")
    result = extract_html(svelte, "https://example.org/x")
    assert "monsoon arrived" in result["markdown"]


def test_embedded_generic_json_and_wordpress_rendered():
    generic = _page(
        '<div id="root"></div>'
        '<script type="application/json" id="article-data">'
        + json.dumps({"title": "Monsoon", "body": BODY})
        + "</script>")
    result = extract_html(generic, "https://example.org/x")
    assert "monsoon arrived" in result["markdown"]

    wp = _page(
        '<div id="root"></div>'
        '<script type="application/json" id="wp-embedded">'
        + json.dumps({"title": {"rendered": "Monsoon"},
                      "content": {"rendered": f"<p>{BODY}</p>"}})
        + "</script>")
    result = extract_html(wp, "https://example.org/x")
    assert "monsoon arrived" in result["markdown"]


def test_iframe_srcdoc_content_is_read_stated():
    html = _page(
        '<div id="root"></div><iframe srcdoc="'
        f"&lt;article&gt;&lt;h1&gt;Monsoon&lt;/h1&gt;"
        f"&lt;p&gt;{BODY}&lt;/p&gt;&lt;/article&gt;"
        '"></iframe>')
    result = extract_html(html, "https://example.org/x")
    assert "monsoon arrived" in result["markdown"]
    assert any("embedded" in w.lower() or "frame" in w.lower()
               for w in result["warnings"])


def _ld(obj):
    return _page(
        '<script type="application/ld+json">'
        + json.dumps(obj) + '</script><div id="root"></div>')


def test_structured_transcript_and_dropped_facts():
    video = extract_html(_ld({
        "@type": "VideoObject", "name": "Talk",
        "description": "A talk about rivers and mountains.",
        "transcript": "Full transcript words about the river "
                      "flowing through the green valley.",
        "duration": "PT12M"}), "https://example.org/x")
    assert "Full transcript words" in video["markdown"]

    quote = extract_html(_ld({
        "@type": "Quotation",
        "text": "The river remembers every stone it has touched "
                "in its long journey to the sea.",
        "spokenByCharacter": {"@type": "Person", "name": "Elder"}}),
        "https://example.org/x")
    assert "river remembers" in quote["markdown"]

    howto = extract_html(_ld({
        "@type": "HowTo", "name": "Make tea",
        "description": "How to make a good cup of tea at home.",
        "supply": [{"@type": "HowToSupply", "name": "tea leaves"}],
        "tool": [{"@type": "HowToTool", "name": "kettle"}],
        "step": [{"@type": "HowToStep", "text": "Boil water."}]}),
        "https://example.org/x")
    assert "tea leaves" in howto["markdown"]
    assert "kettle" in howto["markdown"]

    job = extract_html(_ld({
        "@type": "JobPosting", "title": "Dev",
        "description": "Build software with a friendly team.",
        "jobBenefits": "Health insurance and remote work"}),
        "https://example.org/x")
    assert "Health insurance" in job["markdown"]

    product = extract_html(_ld({
        "@type": "Product", "name": "Mixer",
        "description": "A sturdy kitchen mixer for daily use.",
        "gtin13": "1234567890123",
        "review": [{"@type": "Review",
                    "reviewBody": "Works very well for grinding "
                                  "spices every day.",
                    "author": {"@type": "Person",
                               "name": "Raj"}}]}),
        "https://example.org/x")
    assert "1234567890123" in product["markdown"]
    assert "Works very well" in product["markdown"]

    movie = extract_html(_ld({
        "@type": "Movie", "name": "River",
        "description": "A film about a river journey home.",
        "actor": [{"@type": "Person", "name": "Raj"}]}),
        "https://example.org/x")
    assert "Raj" in movie["markdown"]

    flat = extract_html(_ld({
        "@type": "Apartment", "name": "Sun Flat",
        "description": "A bright flat with a sunny balcony.",
        "numberOfRooms": 3,
        "floorSize": {"@type": "QuantitativeValue", "value": 1100,
                      "unitText": "sqft"}}),
        "https://example.org/x")
    assert "1100" in flat["markdown"]


# --- chunking ---------------------------------------------------------

def test_separator_capture_groups_and_empty_match():
    chunks = chunk_text("alpha---beta---gamma", chunk_size=2,
                        overlap=0, mode="separator",
                        separator="(---)")
    assert "---" not in chunks
    assert any("alpha" in c for c in chunks)
    chunks = chunk_text("abcdefghij " * 20, chunk_size=5, overlap=0,
                        mode="separator", separator="x*")
    # An empty-matching separator must not shred the text into
    # single characters joined by blank lines.
    assert not any(c.startswith("a\n\nb") for c in chunks)


def test_heading_setext_and_long_fence():
    text = ("Title One\n=========\nBody one text here.\n\n"
            "Title Two\n---------\nBody two text here.")
    chunks = chunk_text(text, chunk_size=10, overlap=0,
                        mode="heading")
    assert any("Title One" in c and "Body one" in c
               and "Title Two" not in c for c in chunks)
    fenced = ("# A\n````\n```\n# not heading\n````\nbody text\n"
              "# B\nmore text here")
    chunks = chunk_text(fenced, chunk_size=6, overlap=0,
                        mode="heading")
    assert not any(c.startswith("# not heading") for c in chunks)


def test_page_breaks_and_grapheme_safe_cuts():
    chunks = chunk_text("page one text\fpage two text\f"
                        "page three text", chunk_size=3, overlap=0)
    assert not any("\f" in c for c in chunks)
    # A hard cut must not start a chunk on a bare vowel sign
    # (Mc marks have combining class 0) or split a ZWJ emoji.
    hindi = "किताब" * 100
    for chunk in chunk_text(hindi, chunk_size=10, overlap=2):
        assert not chunk.startswith(("ा", "ि", "ी", "ु", "ू"))
    emoji = "👨\u200d👩\u200d👧\u200d👦" * 40
    for chunk in chunk_text(emoji, chunk_size=8, overlap=1):
        assert not chunk.startswith("\u200d")
