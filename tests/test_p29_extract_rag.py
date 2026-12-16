"""P29-EXTRACT-RAG: compound/kana search folding, lying-charset
decoding both ways, nested structured shells, embedded app state,
citation span honesty.

Failing-first fixtures from probing the Phase 28 tree (c4fb1830):

* The recorded Phase 28 leftover: hyphenated/compound spellings
  (well-known vs wellknown, node.js vs nodejs, e-mail vs email)
  scored BM25 0 in both directions and were never prefetched.
  Hiragana/katakana spellings of one word (とうきょう vs
  トウキョウ) likewise never met.
* Decoding: a UTF-8 body under a Shift_JIS/GBK/EUC-KR/Big5 (or
  Hindi under iso-8859-1, Russian under cp1251) declaration came
  in as mojibake soup; legacy bytes (Shift_JIS, GBK, Big5,
  EUC-KR/JP, cp1251/1256/1253/1255, cp874) under a utf-8 or
  missing declaration always fell back to windows-1252 soup.
* Structured shells: an Article nested as a WebPage's mainEntity
  inside @graph, Book chapters in hasPart, ClaimReview,
  Dataset distributions/variables, DiscussionForumPosting text
  and comments, QAPage suggested answers beside the accepted
  one, and NewsArticle abstract+body were dropped/refused.
  A Next.js shell publishing its article in __NEXT_DATA__ (or
  Apollo/initial-state JSON) was refused js_only even though
  the content is in the served HTML — no JS rendering needed
  or faked, the payload is read as published and stated.
* Citation offsets: bool spans (True is an int) and spans far
  longer than the chunk text claimed provenance that cannot
  exist.

Search/extraction correctness for text already stored — not UI
i18n (held). SSRF/robots untouched; no JS rendering faked.
"""
from __future__ import annotations

import json
import re

import pytest
from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    make_citation,
    query_term_coverage,
    tokenize,
)
from backend.ingest_url import decode_body
from backend.web_extract import ExtractError, extract_html

URL = "https://example.com/page"


def _clause_matches(clause, doc: str) -> bool:
    if clause is None:
        return False
    if "$contains" in clause:
        return clause["$contains"] in doc
    if "$regex" in clause:
        return re.search(clause["$regex"], doc) is not None
    return any(_clause_matches(sub, doc) for sub in clause.get("$or", []))


def _prefetched(query: str, doc: str) -> bool:
    return _clause_matches(keyword_where_document(query), doc)


def _shell(obj: dict) -> str:
    head = (f"<script type='application/ld+json'>"
            f"{json.dumps(obj, ensure_ascii=False)}</script>")
    return (f"<html><head><title>T</title>{head}</head><body>"
            "<div id='root'></div><script src='/app.js'></script>"
            "</body></html>")


# ------------------------------------------------ compound spellings

def test_compound_spellings_score_both_ways():
    pairs = [
        ("wellknown", "a well-known fact"),
        ("well-known", "a wellknown fact"),
        ("nodejs", "the Node.js runtime"),
        ("node.js", "the nodejs runtime"),
        ("email", "send e-mail today"),
        ("e-mail", "send email today"),
        ("cooperate", "co-operate with us"),
        ("motherinlaw", "my mother-in-law visits"),
        ("stateoftheart", "state-of-the-art design"),
        ("snakecase", "the snake_case identifier"),
        ("getuserbyid", "call get_user_by_id now"),
        ("tcpip", "the TCP/IP stack"),
        ("oclock", "at o'clock sharp"),
        ("aspnet", "ASP.NET hosting"),
    ]
    for query, doc in pairs:
        assert bm25_scores(query, [doc, "unrelated zebra quantum"])[0] > 0, \
            (query, doc)
    # Parts stay searchable, exactly as before.
    assert "well" in tokenize("well-known")
    assert "known" in tokenize("well-known")
    assert "snake" in tokenize("snake_case")
    # Pure-number separators are not compounds (dates/decimals).
    # P32: cardinal words ride beside their digits.
    # P33: twelve also rides as a dozen.
    # P38: the date canonicals ride beside the parts.
    assert sorted(tokenize("2026-12-15")) == sorted([
        "2026", "12", "twelve", "dozen", "15", "fifteen",
        "date20261215", "datemd1215"])
    assert tokenize("3.14") == ["3", "three", "14", "fourteen"]


def test_compound_spellings_prefetched():
    assert _prefetched("wellknown", "a well-known fact")
    assert _prefetched("nodejs", "the Node.js runtime")
    assert _prefetched("email", "send e-mail today")
    assert _prefetched("motherinlaw", "my mother-in-law visits")
    assert _prefetched("snakecase", "the snake_case identifier")
    assert _prefetched("well-known", "a wellknown fact")
    # A space is still a word boundary, not a compound separator.
    assert not _prefetched("hello", "hell o world today")
    assert not _prefetched("wellknown", "the kitchen is open today")


def test_compound_coverage_counts_as_covered():
    assert query_term_coverage("well-known", "a wellknown fact") == 1.0
    assert query_term_coverage("wellknown", "a well-known fact") == 1.0
    assert query_term_coverage("well-known", "a well fact") < 1.0


def test_kana_spellings_fold_and_prefetch():
    assert bm25_scores("とうきょう",
                       ["トウキョウは首都です", "別の文章です"])[0] > 0
    assert bm25_scores("カタカナ", ["かたかなの練習", "別の文章"])[0] > 0
    assert bm25_scores("かたかな", ["ｶﾀｶﾅの練習", "別の文章"])[0] > 0
    assert _prefetched("とうきょう", "トウキョウは首都です")
    assert _prefetched("カタカナ", "かたかなの練習です")


# ------------------------------------------------------------ decoding

def test_utf8_body_wins_over_legacy_declaration():
    cases = [
        ("これはテストです。日本語の文章です。今日は良い天気ですね。",
         "shift_jis"),
        ("这是中文测试文章，包含很多汉字内容。今天天气很好。",
         "gbk"),
        ("이것은 한국어 테스트 문장입니다. 오늘 날씨가 좋습니다.",
         "euc-kr"),
        ("這是繁體中文測試文章內容。今天天氣很好，我們去公園。",
         "big5"),
        ("यह हिंदी परीक्षण वाक्य है। आज मौसम अच्छा है।",
         "iso-8859-1"),
        ("Это русский тестовый текст для проверки системы поиска.",
         "windows-1251"),
        ("Αυτό είναι ελληνικό κείμενο για δοκιμή αναζήτησης.",
         "iso-8859-7"),
    ]
    for text, declared in cases:
        assert decode_body(text.encode("utf-8"), declared) == text, declared


def test_genuine_legacy_declaration_still_honoured():
    jp = "これはテストです。日本語の文章です。"
    assert decode_body(jp.encode("shift_jis"), "shift_jis") == jp
    zh = "这是中文测试文章，包含很多汉字内容。"
    assert decode_body(zh.encode("gbk"), "gbk") == zh
    fr = "café résumé naïve façade très bien"
    assert decode_body(fr.encode("cp1252"), "windows-1252") == fr
    ru = "Это русский тестовый текст для проверки."
    assert decode_body(ru.encode("cp1251"), "windows-1251") == ru


def test_legacy_bytes_recovered_under_utf8_or_no_declaration():
    cases = [
        ("これはテストです。日本語の文章です。今日は良い天気ですね。",
         "shift_jis"),
        ("これはテストです。日本語の文章です。", "euc-jp"),
        ("这是中文测试文章，包含很多汉字内容。今天天气很好，我们去公园。",
         "gbk"),
        ("這是繁體中文測試文章內容。今天天氣很好，我們去公園。",
         "big5"),
        ("이것은 한국어 테스트 문장입니다. 오늘 날씨가 좋습니다.",
         "euc-kr"),
        ("Это русский тестовый текст для проверки системы поиска.",
         "cp1251"),
        ("هذا نص عربي للاختبار في نظام البحث اليوم.", "cp1256"),
        ("Αυτό είναι ελληνικό κείμενο για δοκιμή αναζήτησης.",
         "cp1253"),
        ("זהו טקסט בעברית לבדיקת מערכת החיפוש היום.", "cp1255"),
        ("นี่คือข้อความภาษาไทยสำหรับการทดสอบระบบค้นหา", "cp874"),
    ]
    for text, codec in cases:
        body = text.encode(codec)
        assert decode_body(body, "utf-8") == text, codec
        assert decode_body(body) == text, codec


def test_genuine_cp1252_not_misread_as_legacy():
    fr = "Café résumé naïve façade — “bonjour” à la française, très bien."
    assert decode_body(fr.encode("cp1252"), "utf-8") == fr
    assert decode_body(fr.encode("cp1252")) == fr
    # Binary-ish bytes keep the old replacement behaviour, not a
    # confident legacy reading.
    blob = bytes(range(256)) * 2
    assert "�" in decode_body(blob, "utf-8")


# -------------------------------------------------- structured shells

def test_graph_main_entity_article_extracted():
    result = extract_html(_shell({
        "@context": "https://schema.org",
        "@graph": [{
            "@type": "WebPage", "name": "Page",
            "mainEntity": {
                "@type": "Article", "headline": "Graph Article",
                "articleBody": "Graph article body text that should "
                               "be extracted fully for the reader "
                               "without running any JavaScript.",
            },
        }],
    }), URL)
    assert "Graph Article" in result["markdown"]
    assert "extracted fully" in result["markdown"]


def test_book_has_part_chapters_extracted():
    result = extract_html(_shell({
        "@type": "Book", "name": "Big Book",
        "description": "A big book about retrieval systems and "
                       "how they are built in practice today.",
        "hasPart": [
            {"@type": "Chapter", "name": "Chapter One",
             "text": "Chapter one text is here with enough detail."},
            {"@type": "Chapter", "name": "Chapter Two",
             "text": "Chapter two text follows with more detail."},
        ],
    }), URL)
    assert "Chapter One" in result["markdown"]
    assert "Chapter two text" in result["markdown"]


def test_claim_review_and_dataset_facts_extracted():
    claim = extract_html(_shell({
        "@type": "ClaimReview",
        "claimReviewed": "The moon is made of cheese",
        "reviewRating": {"@type": "Rating", "ratingValue": 1,
                         "alternateName": "False"},
        "author": {"@type": "Organization", "name": "FactCheck"},
    }), URL)
    assert "moon is made of cheese" in claim["markdown"]
    assert "False" in claim["markdown"]
    dataset = extract_html(_shell({
        "@type": "Dataset", "name": "Rainfall",
        "description": "Rainfall measurements for every district.",
        "distribution": [{
            "@type": "DataDownload", "encodingFormat": "text/csv",
            "contentUrl": "https://example.com/rain.csv"}],
        "variableMeasured": ["rainfall", "temperature"],
        "temporalCoverage": "2020/2026",
    }), URL)
    assert "rain.csv" in dataset["markdown"]
    assert "temperature" in dataset["markdown"]


def test_discussion_text_and_comments_extracted():
    result = extract_html(_shell({
        "@type": "DiscussionForumPosting",
        "headline": "Help needed with extraction",
        "text": "My extraction fails on application shells and "
                "returns nothing readable at all today.",
        "author": {"@type": "Person", "name": "Asha"},
        "comment": [
            {"@type": "Comment", "text": "Try the structured data.",
             "author": {"@type": "Person", "name": "Ravi"}},
            {"@type": "Comment", "text": "The payload has it all.",
             "author": {"@type": "Person", "name": "Meera"}},
        ],
    }), URL)
    assert "fails on application shells" in result["markdown"]
    assert "Try the structured data" in result["markdown"]
    assert "Ravi" in result["markdown"]


def test_qa_page_keeps_accepted_and_suggested_answers():
    result = extract_html(_shell({
        "@type": "QAPage",
        "mainEntity": {
            "@type": "Question", "name": "How to fix the shell?",
            "text": "It broke after the update yesterday.",
            "acceptedAnswer": {"@type": "Answer",
                               "text": "Restart it and clear cache."},
            "suggestedAnswer": [{"@type": "Answer",
                                 "text": "Check the server logs first."}],
        },
    }), URL)
    assert "Restart it" in result["markdown"]
    assert "Check the server logs" in result["markdown"]


def test_news_abstract_and_body_both_kept():
    result = extract_html(_shell({
        "@type": "NewsArticle", "headline": "Monsoon arrives",
        "abstract": "The monsoon reached the coast early this year.",
        "articleBody": "Full body here with details about rainfall "
                       "records and district level warnings today.",
    }), URL)
    assert "reached the coast early" in result["markdown"]
    assert "district level warnings" in result["markdown"]


# --------------------------------------------------- embedded app state

def _next_shell(payload: dict) -> str:
    return ("<html><head><title>Post</title></head><body>"
            "<div id='__next'></div>"
            "<script id='__NEXT_DATA__' type='application/json'>"
            f"{json.dumps(payload, ensure_ascii=False)}</script>"
            "<script src='/app.js'></script></body></html>")


def test_next_data_shell_extracted_and_stated():
    body = ("This is the full article body with many words about "
            "extraction and retrieval systems in practice today, "
            "published inside the page payload for every reader "
            "who opens the link on any device at all.")
    result = extract_html(_next_shell({"props": {"pageProps": {
        "post": {"title": "Deep Dive", "body": body}}}}), URL)
    assert "Deep Dive" in result["markdown"]
    assert "full article body" in result["markdown"]
    assert any("embedded" in w.lower() for w in result["warnings"])


def test_initial_state_shell_extracted_html_stripped():
    body = ("<p>Apollo article paragraph with enough published "
            "words to be the real content of this page for a "
            "reader, served inside the initial state payload.</p>")
    payload = json.dumps({"article": {"headline": "State Post",
                                      "content": body}})
    html = ("<html><head><title>Post</title></head><body>"
            "<div id='root'></div>"
            f"<script>window.__INITIAL_STATE__ = {payload};</script>"
            "<script src='/app.js'></script></body></html>")
    result = extract_html(html, URL)
    assert "State Post" in result["markdown"]
    assert "Apollo article paragraph" in result["markdown"]
    assert "<p>" not in result["markdown"]


def test_embedded_nav_only_shell_still_refused():
    with pytest.raises(ExtractError):
        extract_html(_next_shell({"props": {"pageProps": {
            "menu": [{"label": "Home"}, {"label": "About"}],
            "user": {"name": "Asha", "email": "asha@example.com"},
        }}}), URL)


def test_visible_article_not_replaced_by_embedded_state():
    visible = " ".join(
        f"Visible paragraph sentence number {i} with real words."
        for i in range(20))
    embedded = ("Embedded payload body that must not replace the "
                "visible article text on this rendered page at all, "
                "however many words it carries inside the state.")
    html = ("<html><head><title>Post</title></head><body><main>"
            f"<article><h1>Rendered</h1><p>{visible}</p></article>"
            "</main>"
            "<script id='__NEXT_DATA__' type='application/json'>"
            f"{json.dumps({'props': {'pageProps': {'post': {'title': 'Hidden', 'body': embedded}}}})}"
            "</script></body></html>")
    result = extract_html(html, URL)
    assert "Visible paragraph" in result["markdown"]
    assert "must not replace" not in result["markdown"]


# ------------------------------------------------------- citation spans

def test_citation_bool_and_overspan_offsets_not_claimed():
    base = {"id": "x", "file_id": "f", "filename": "a.txt",
            "chunk_index": 0, "text": "short chunk text"}
    bool_span = make_citation({**base, "char_start": True,
                               "char_end": 10})
    assert bool_span["char_start"] == -1
    assert bool_span["char_end"] == -1
    overspan = make_citation({**base, "char_start": 0,
                              "char_end": 999_999})
    assert overspan["char_start"] == -1
    assert overspan["char_end"] == -1
    honest = make_citation({**base, "char_start": 100,
                            "char_end": 100 + len(base["text"])})
    assert honest["char_start"] == 100
    assert honest["char_end"] == 100 + len(base["text"])
