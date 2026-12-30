"""P25-EXTRACT-RAG: spaceless-script search + extraction depth.

Failing-first fixtures from probing the Phase 24 tree: Thai text
tokenised as one long run so BM25 scored it 0 for any word query;
Lao/Khmer/Myanmar combining marks were not token continuations, so
words fragmented and vowel/subscript signs were dropped entirely;
the memory FTS/keyword ladder dropped every non-ASCII term; a full
Thai/CJK article counted as ~1 whitespace "word" and was refused as
empty; query rewrite joined n-gram tokens into soup; Product/Event/
JobPosting JSON-LD shells were refused despite publishing content.
Search correctness for text already stored — not UI i18n (held).
"""
from __future__ import annotations

import json

from backend.hybrid_retrieval import (
    bm25_scores,
    count_words,
    keyword_where_document,
    query_term_coverage,
    tokenize,
)
from backend.memory.fts_index import keyword_search, search_pool, substring_coverage
from backend.web_extract import extract_html

URL = "https://example.com/page"

THAI_DOC = ("การเรียนรู้ของเครื่องเป็นสาขาหนึ่งของปัญญาประดิษฐ์"
            "ที่ใช้ข้อมูลในการฝึกโมเดลให้ทำนายผลลัพธ์ได้แม่นยำ")
THAI_OTHER = "วันนี้อากาศดีมากเราไปเดินเล่นที่สวนสาธารณะกันเถอะเพื่อนทุกคน"


def _page(body: str, head: str = "") -> str:
    return f"<html><head><title>T</title>{head}</head><body>{body}</body></html>"


# ------------------------------------------------- spaceless BM25 search

def test_thai_word_query_scores_and_covers():
    scores = bm25_scores("ปัญญาประดิษฐ์", [THAI_DOC, THAI_OTHER])
    assert scores[0] > 0
    assert scores[0] > scores[1]
    assert query_term_coverage("ปัญญาประดิษฐ์", THAI_DOC) == 1.0


def test_thai_phrase_outranks_scattered_words():
    scattered = ("ปัญญาเป็นสิ่งสำคัญและการประดิษฐ์สิ่งใหม่"
                 "ต้องใช้ความคิดสร้างสรรค์อย่างมากเลยทีเดียว")
    scores = bm25_scores("ปัญญาประดิษฐ์", [THAI_DOC, scattered])
    assert scores[0] > scores[1] > 0


def test_thai_short_word_and_syllable_queries():
    doc = "เราดื่มน้ำสะอาดทุกวันเพื่อสุขภาพที่ดี"
    assert bm25_scores("น้ำ", [doc, THAI_OTHER])[0] > 0
    assert bm25_scores("สุขภาพ", [doc, THAI_OTHER])[0] > 0


def test_lao_khmer_myanmar_word_queries():
    cases = [
        ("ການຮຽນຮູ້ຂອງເຄື່ອງແມ່ນສາຂາໜຶ່ງຂອງປັນຍາປະດິດທີ່ໃຊ້ຂໍ້ມູນ",
         "ປັນຍາປະດິດ"),
        ("ការរៀនរបស់ម៉ាស៊ីនគឺជាផ្នែកមួយនៃបញ្ញាសិប្បនិម្មិតដែលប្រើទិន្នន័យ",
         "បញ្ញាសិប្បនិម្មិត"),
        ("စက်သင်ယူမှုသည်ဉာဏ်ရည်တုနည်းပညာ၏အစိတ်အပိုင်းတစ်ခုဖြစ်သည်",
         "ဉာဏ်ရည်တု"),
    ]
    for doc, query in cases:
        scores = bm25_scores(query, [doc, THAI_OTHER])
        assert scores[0] > 0, query
        assert query_term_coverage(query, doc) == 1.0, query


def test_marks_are_not_dropped_from_tokens():
    # Khmer subscript (coeng) and vowel signs used to vanish, so
    # distinct words collided into the same fragments.
    tokens = tokenize("សួស្តី")
    assert any("្" in t for t in tokens)
    assert any("ួ" in t for t in tokens)
    lao = tokenize("ສະບາຍດີ")
    assert any("ະ" in t for t in lao)


def test_spaced_and_cjk_and_accent_search_unchanged():
    # P31: foxes also emits its base form fox (inflection variant).
    assert tokenize("The quick brown foxes") == [
        "quick", "brown", "foxes", "fox"]
    assert bm25_scores("soren cafe", ["Søren café", "other text"])[0] > 0
    cjk = bm25_scores("人工智能", ["机器学习是人工智能的一个分支", "完全无关的内容"])
    assert cjk[0] > 0 and cjk[1] == 0
    hindi = bm25_scores("कृत्रिम बुद्धिमत्ता",
                         ["कृत्रिम बुद्धिमत्ता एक तकनीक है", "अन्य पाठ यहाँ"])
    assert hindi[0] > 0
    yi = bm25_scores("ꆈꌠ", ["ꆈꌠꁱꂷꆏꃅꀋꇁ", "完全无关的内容啊"])
    assert yi[0] > 0


def test_prefilter_clauses_are_substrings_of_matching_doc():
    clause = keyword_where_document("ปัญญาประดิษฐ์")
    assert clause is not None
    variants = [c["$contains"] for c in clause.get("$or", [clause])]
    assert variants
    assert all(v in THAI_DOC for v in variants)


def test_mixed_script_token():
    doc = "กรุงเทพมหานคร Bangkok เป็นเมืองหลวงของประเทศไทย"
    assert bm25_scores("Bangkok", [doc, THAI_OTHER])[0] > 0
    assert bm25_scores("เมืองหลวง", [doc, THAI_OTHER])[0] > 0


# ------------------------------------------------------- memory FTS ladder

def test_memory_pool_finds_spaceless_and_accented():
    docs = [("1", THAI_DOC), ("2", "hello world unrelated"),
            ("3", "Søren café résumé notes")]
    ids, _mode = search_pool(docs, "ปัญญาประดิษฐ์")
    assert ids and ids[0] == "1"
    ids, _mode = search_pool(docs, "soren cafe")
    assert ids and ids[0] == "3"
    assert keyword_search(docs, "ปัญญาประดิษฐ์") == ["1"]
    assert substring_coverage("ปัญญาประดิษฐ์", THAI_DOC) == 1.0
    assert substring_coverage("cafe", "café notes") == 1.0


# ------------------------------------------------------------ query rewrite

def test_rewrite_keeps_spaceless_phrase_intact():
    from backend.api_routes.knowledge_routes import rewrite_query

    assert rewrite_query("what is the capital of France") == "capital france"
    rewritten = rewrite_query("ปัญญาประดิษฐ์คืออะไร")
    assert "ปัญญาประดิษฐ์" in rewritten
    # No n-gram soup: the rewrite is no longer than the query.
    assert len(rewritten) <= len("ปัญญาประดิษฐ์คืออะไร")


# -------------------------------------------------------------- word count

def test_count_words_spaced_unchanged_spaceless_sensible():
    assert count_words("one two three") == 3
    assert count_words("") == 0
    assert count_words(THAI_DOC) >= 15
    assert count_words("机器学习是人工智能的一个分支它使用大量数据训练模型") >= 10


def test_thai_article_extracts_instead_of_empty_refusal():
    html = _page(f"<article><p>{THAI_DOC}</p><p>{THAI_OTHER}</p></article>")
    out = extract_html(html, URL)
    assert "ปัญญาประดิษฐ์" in out["markdown"]
    assert out["word_count"] >= 20


def test_cjk_article_extracts_instead_of_empty_refusal():
    cjk = ("机器学习是人工智能的一个分支它使用大量数据来训练模型"
           "以便准确预测结果并应用于世界各地的许多任务之中")
    out = extract_html(_page(f"<article><p>{cjk}</p></article>"), URL)
    assert "人工智能" in out["markdown"]
    assert out["word_count"] >= 15


def test_short_thai_shell_still_refused_honestly():
    import pytest
    from backend.web_extract import ExtractError

    html = _page("<div id='root'></div><script src='/a.js'></script>"
                 "<p>สวัสดี</p>")
    with pytest.raises(ExtractError):
        extract_html(html, URL)


# ---------------------------------------------- structured-data-first depth

def _ld_page(item: dict) -> str:
    head = ("<script type='application/ld+json'>"
            + json.dumps(item) + "</script>")
    return _page("<div id='root'></div><script src='/a.js'></script>", head)


def test_product_shell_reads_published_structured_data():
    html = _ld_page({
        "@context": "https://schema.org", "@type": "Product",
        "name": "Trail Shoes",
        "description": "Lightweight waterproof trail running shoes "
                       "with grippy soles for wet mountain paths "
                       "and long distance comfort on rough ground.",
        "brand": {"@type": "Brand", "name": "Acme"},
        "offers": {"@type": "Offer", "price": "2499",
                   "priceCurrency": "THB"},
    })
    out = extract_html(html, URL)
    assert "Trail Shoes" in out["markdown"]
    assert "waterproof" in out["markdown"]
    assert "2499" in out["markdown"] and "THB" in out["markdown"]
    assert any("structured data" in w for w in out["warnings"])


def test_event_and_job_shells_read_published_structured_data():
    event = _ld_page({
        "@context": "https://schema.org", "@type": "Event",
        "name": "River Cleanup Day",
        "description": "Volunteers gather at the pier to clean the "
                       "river banks, sort recyclables and plant "
                       "native trees along the walking path together.",
        "startDate": "2026-12-20T09:00:00+07:00",
        "location": {"@type": "Place", "name": "Central Pier"},
    })
    out = extract_html(event, URL)
    assert "River Cleanup Day" in out["markdown"]
    assert "2026-12-20" in out["markdown"]
    assert "Central Pier" in out["markdown"]

    job = _ld_page({
        "@context": "https://schema.org", "@type": "JobPosting",
        "title": "Backend Engineer",
        "description": "Build local-first search and extraction "
                       "services with Python, write honest tests, "
                       "and keep the product fast on weak laptops.",
        "hiringOrganization": {"@type": "Organization", "name": "Sangam"},
        "employmentType": "FULL_TIME",
    })
    out = extract_html(job, URL)
    assert "Backend Engineer" in out["markdown"]
    assert "local-first" in out["markdown"]
    assert "Sangam" in out["markdown"]
