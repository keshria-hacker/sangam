"""P26-EXTRACT-RAG: search folding, sentence terminators, shells, dedupe.

Failing-first fixtures from probing the Phase 25 tree (base 7a962790):

* Search folding stopped at Latin-1-ish letters: Vietnamese (Tiếng),
  Greek tonos (Αθήνα), Russian ё, Arabic harakat/tatweel/alef forms,
  Hebrew niqqud, fullwidth Latin, Turkish İ, Indic digits (२०२६)
  and Devanagari nukta/ZWJ spellings all scored BM25 0 for the plain
  query a user actually types. camelCase identifiers (getUserById)
  were invisible to "user id", grouped numbers (Indian 1,00,000)
  to "100000", and "dont" never matched "don't". Javanese/Balinese
  (the recorded P25 leftover) fragmented at every vowel sign.
* Sentence splitting knew only [.!?] + space, so CJK 。！？ and
  Hindi danda । text was one giant "sentence" for chunking/quotes.
* Course/Book/VideoObject/Review/LocalBusiness/SoftwareApplication
  JSON-LD shells were refused; FAQ suggestedAnswer ignored;
  AggregateOffer rendered only the low price as "the" price;
  recipe times/yield dropped; MathML alttext-only formulas lost;
  an aria-label-only link dropped its label and href.
* Import dedupe: tracking parameters / query order / dot segments /
  percent-encoded unreserved chars / IDN spellings each made a
  "new" document, and a non-Latin URL path slugged to the bare host
  (हिंदी and मराठी pages collided into one dedupe key, so the
  second import silently returned the first page).

Search/extraction correctness for text already stored — not UI i18n
(held). SSRF/robots paths untouched; no JS rendering faked.
"""
from __future__ import annotations

import json

from backend.hybrid_retrieval import (
    best_quote,
    bm25_scores,
    count_words,
    keyword_where_document,
    query_term_coverage,
    split_sentences,
    tokenize,
)
from backend.ingest_url import normalize_url, slug_from_url
from backend.rag import chunk_text
from backend.web_extract import extract_html

URL = "https://example.com/page"
FILLER = "<p>" + " ".join(["word"] * 60) + "</p>"


def _page(body: str, head: str = "") -> str:
    return (f"<html><head><title>T</title>{head}</head>"
            f"<body><main>{body}</main></body></html>")


def _shell(obj: dict) -> str:
    head = (f"<script type='application/ld+json'>"
            f"{json.dumps(obj, ensure_ascii=False)}</script>")
    return _page("<div id='root'></div><script src='/app.js'></script>", head)


def _contains(clause) -> list[str]:
    if clause is None:
        return []
    if "$contains" in clause:
        return [clause["$contains"]]
    out: list[str] = []
    for sub in clause.get("$or", []):
        out.extend(_contains(sub))
    return out


def _prefetched(query: str, doc: str) -> bool:
    return any(v and v in doc
               for v in _contains(keyword_where_document(query)))


# ---------------------------------------------------------- search folding

def test_vietnamese_folds_to_plain_latin():
    assert tokenize("Tiếng Việt") == ["tieng", "viet"]
    assert bm25_scores("tieng viet", ["Tiếng Việt hay", "other text"])[0] > 0
    assert query_term_coverage("tieng", "Tiếng Việt") == 1.0
    # Prefilter must be able to spell the document form.
    assert _prefetched("tieng", "Tiếng Việt là ngôn ngữ đẹp")


def test_greek_tonos_and_final_sigma_fold():
    assert tokenize("Αθήνα") == ["αθηνα"]
    assert bm25_scores("αθηνα", ["Αθήνα είναι πρωτεύουσα", "άλλο"])[0] > 0
    # Medial-sigma query finds final-sigma document form and vice versa.
    assert bm25_scores("οδυσσευσ", ["Οδυσσεύς επέστρεψε", "άλλο"])[0] > 0
    assert _prefetched("αθηνα", "Η Αθήνα είναι μεγάλη πόλη")


def test_russian_yo_folds_but_short_i_stays_distinct():
    assert tokenize("Ёлка") == ["елка"]
    assert bm25_scores("елка", ["Ёлка стоит в лесу", "другое"])[0] > 0
    assert _prefetched("елка", "Ёлка стоит в лесу")
    # й is its own letter: мой and мои must not collide.
    assert tokenize("мой") != tokenize("мои")


def test_arabic_harakat_tatweel_and_alef_forms_fold():
    assert bm25_scores("كتاب", ["كِتَابٌ جَدِيدٌ على الطاولة", "أخرى"])[0] > 0
    assert bm25_scores("كتاب", ["كتــاب جديد على الطاولة", "أخرى"])[0] > 0
    assert bm25_scores("احمد", ["أحمد جاء إلى المدرسة اليوم", "أخرى"])[0] > 0
    assert bm25_scores("المدرسه", ["المدرسة كبيرة وجميلة جدا", "أخرى"])[0] > 0


def test_hebrew_niqqud_folds():
    assert bm25_scores("שלום", ["שָׁלוֹם עולם טוב", "אחר"])[0] > 0
    assert query_term_coverage("שלום", "שָׁלוֹם עולם") == 1.0


def test_fullwidth_and_turkish_dotted_capital_fold():
    assert tokenize("Ｈｅｌｌｏ") == ["hello"]
    assert bm25_scores("hello", ["Ｈｅｌｌｏ world today", "other"])[0] > 0
    assert _prefetched("hello", "Ｈｅｌｌｏ world today")
    # P42-EXTRACT-RAG: constantinople/istanbul joined the
    # renamed-place aliases, so the folded token carries
    # its alias beside it; the dotted capital still folds.
    # P43-EXTRACT-RAG: byzantium joined the same family
    # (alias order is set order, so compare sorted).
    assert sorted(tokenize("İstanbul")) == [
        "byzantium", "constantinople", "istanbul"]
    assert bm25_scores("istanbul", ["İstanbul is a big city", "other"])[0] > 0
    assert _prefetched("istanbul", "İstanbul is a big city")


def test_indic_and_arabic_digits_fold_to_ascii():
    assert bm25_scores("2026", ["वर्ष २०२६ में होगा", "other"])[0] > 0
    assert bm25_scores("٢٠٢٦", ["The year 2026 arrives", "other"])[0] > 0
    assert _prefetched("2026", "वर्ष २०२६ में होगा")
    assert tokenize("२०२६") == ["2026"]


def test_devanagari_nukta_and_zwj_spellings_fold():
    assert bm25_scores("कानून", ["क़ानून सबके लिए है", "other"])[0] > 0
    assert bm25_scores("क्षत्रिय", ["क्\u200dषत्रिय योद्धा था", "other"])[0] > 0
    # Vowel signs are meaning and stay: कि and का remain distinct.
    assert tokenize("कि") != tokenize("का")


def test_camel_case_parts_searchable_whole_kept():
    tokens = tokenize("getUserById")
    assert "getuserbyid" in tokens
    assert "user" in tokens and "id" in tokens
    assert bm25_scores("user id", ["call getUserById now", "other"])[0] > 0
    assert bm25_scores("github", ["GitHub hosts code", "other"])[0] > 0
    assert bm25_scores("http server", ["the HTTPServer class", "other"])[0] > 0
    assert _prefetched("user", "call getUserById now")
    # Pinned shapes stay: snake_case splits, HTTP2 stays one token.
    # P29-EXTRACT-RAG: parts kept, joined compound added.
    assert tokenize("snake_case HTTP2") == [
        "snake", "case", "http2", "snakecase"]


def test_grouped_numbers_and_apostrophes():
    assert bm25_scores("100000", ["Price is 1,00,000 rupees total", "x"])[0] > 0
    assert bm25_scores("1,00,000", ["Price is 100000 rupees total", "x"])[0] > 0
    assert bm25_scores("1000", ["about 1,000 people came", "x"])[0] > 0
    assert bm25_scores("dont", ["don't stop believing now", "x"])[0] > 0
    assert bm25_scores("don't", ["dont stop believing now", "x"])[0] > 0
    # A plain list is not a grouped number.
    assert "100200" not in tokenize("items 100, 200 and 300")


def test_javanese_balinese_spaceless_search():
    javanese = "ꦱꦸꦒꦼꦁꦫꦮꦸꦃꦱꦼꦢꦪꦱꦸꦒꦼꦁꦫꦮꦸꦃ"
    assert bm25_scores("ꦱꦸꦒꦼꦁ", [javanese, "unrelated filler"])[0] > 0
    assert query_term_coverage("ꦱꦸꦒꦼꦁ", javanese) == 1.0
    balinese = "ᬒᬁᬲ᭄ᬯᬲ᭄ᬢ᭄ᬬᬲ᭄ᬢᬸᬲᬫᬸᬤ᭄ᬭ"
    assert bm25_scores("ᬲ᭄ᬯᬲ᭄ᬢ᭄ᬬᬲ᭄ᬢᬸ", [balinese, "filler"])[0] > 0
    # A full Javanese paragraph is not one "word".
    assert count_words(javanese * 4) > 10


def test_folded_quote_finds_vietnamese_evidence():
    sentence = ("word " * 160) + "Tiếng Việt được nói ở đây."
    quote = best_quote("tieng viet", sentence)
    assert "Tiếng" in quote
    assert quote in sentence


# ------------------------------------------------------- sentence splitting

def test_cjk_sentence_terminators_split_without_spaces():
    text = "これはテストです。次の文です！本当ですか？はい、そうです。"
    assert split_sentences(text) == [
        "これはテストです。", "次の文です！", "本当ですか？", "はい、そうです。"]
    quote = best_quote("次の文", text)
    assert quote == "次の文です！"


def test_danda_and_other_terminators_split():
    hindi = "यह पहला वाक्य है। यह दूसरा वाक्य है॥ तीसरा वाक्य?"
    assert split_sentences(hindi) == [
        "यह पहला वाक्य है।", "यह दूसरा वाक्य है॥", "तीसरा वाक्य?"]
    assert len(split_sentences("Սա առաջինն է։ Սա երկրորդն է։")) == 2
    assert len(split_sentences("ይህ የመጀመሪያ ነው። ይህ ሁለተኛ ነው።")) == 2
    # Abbreviation behaviour is unchanged.
    assert split_sentences("Dr. Smith went home. He slept.") == [
        "Dr. Smith went home.", "He slept."]


def test_sentence_chunking_hindi_and_cjk():
    hindi = "यह एक परीक्षण वाक्य है जो लंबा है। " * 40
    chunks = chunk_text(hindi, chunk_size=50, overlap=10, mode="sentence")
    assert len(chunks) > 1
    assert all("।" in c for c in chunks)
    cjk = "これは長いテストの文です。" * 60
    chunks = chunk_text(cjk, chunk_size=50, overlap=10, mode="sentence")
    assert len(chunks) > 1


# ------------------------------------------------------- structured shells

def test_course_shell_extracts():
    result = extract_html(_shell({
        "@type": "Course", "name": "Python Basics",
        "description": "Learn Python from zero with projects, exercises "
                       "and quizzes for complete beginners at home.",
        "provider": {"@type": "Organization", "name": "Example Academy"},
        "hasCourseInstance": {"@type": "CourseInstance",
                              "courseMode": "online",
                              "startDate": "2027-01-10"},
    }), URL)
    assert "Python Basics" in result["markdown"]
    assert "Example Academy" in result["markdown"]
    assert "2027-01-10" in result["markdown"]


def test_book_and_video_shells_extract():
    book = extract_html(_shell({
        "@type": "Book", "name": "The Guide",
        "description": "A novel about a tour guide in the fictional "
                       "town of Malgudi and his slow transformation.",
        "author": {"@type": "Person", "name": "R. K. Narayan"},
        "isbn": "978-0-14-000000-0", "numberOfPages": 220,
    }), URL)
    assert "R. K. Narayan" in book["markdown"]
    assert "978-0-14-000000-0" in book["markdown"]
    video = extract_html(_shell({
        "@type": "VideoObject", "name": "Lecture One",
        "description": "Introduction to thermodynamics and heat engines "
                       "for first year engineering students everywhere.",
        "duration": "PT12M30S", "uploadDate": "2026-12-01",
        "contentUrl": "https://example.com/v.mp4",
    }), URL)
    assert "12" in video["markdown"] and "30" in video["markdown"]
    assert "PT12M30S" not in video["markdown"]


def test_review_and_local_business_and_app_shells_extract():
    review = extract_html(_shell({
        "@type": "Review",
        "itemReviewed": {"@type": "Product", "name": "Widget Pro"},
        "author": {"@type": "Person", "name": "Asha"},
        "reviewRating": {"@type": "Rating", "ratingValue": "4.5",
                         "bestRating": "5"},
        "reviewBody": "Battery lasts two full days and the screen stays "
                      "bright and readable even in direct sunlight.",
    }), URL)
    assert "Widget Pro" in review["markdown"]
    assert "4.5" in review["markdown"]
    assert "Battery lasts" in review["markdown"]
    shop = extract_html(_shell({
        "@type": "Restaurant", "name": "Sharma Sweets",
        "description": "Family sweet shop serving fresh mithai and "
                       "savoury snacks since nineteen eighty in town.",
        "address": {"@type": "PostalAddress",
                    "streetAddress": "12 MG Road",
                    "addressLocality": "Bengaluru",
                    "postalCode": "560001"},
        "telephone": "+91-80-12345678",
        "openingHours": "Mo-Su 09:00-21:00",
    }), URL)
    assert "12 MG Road" in shop["markdown"]
    assert "+91-80-12345678" in shop["markdown"]
    app = extract_html(_shell({
        "@type": "SoftwareApplication", "name": "Sangam",
        "description": "All in one workspace for documents, automation "
                       "and everyday tasks on your own computer.",
        "applicationCategory": "Productivity",
        "operatingSystem": "Windows, Linux",
        "offers": {"@type": "Offer", "price": "0",
                   "priceCurrency": "INR"},
    }), URL)
    assert "Productivity" in app["markdown"]
    assert "Windows, Linux" in app["markdown"]


def test_aggregate_offer_price_range_is_honest():
    result = extract_html(_shell({
        "@type": "Product", "name": "Widget",
        "description": "A useful widget for home and office daily "
                       "work of many different kinds and sizes.",
        "offers": {"@type": "AggregateOffer", "lowPrice": "499",
                   "highPrice": "899", "priceCurrency": "INR",
                   "offerCount": "12"},
    }), URL)
    assert "499" in result["markdown"] and "899" in result["markdown"]


def test_faq_suggested_answer_and_recipe_facts():
    faq = extract_html(_shell({
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "How long does delivery take?",
             "suggestedAnswer": {"@type": "Answer",
                                 "text": "About two weeks for most "
                                         "people in most cities."}},
            {"@type": "Question", "name": "Can I return it later?",
             "acceptedAnswer": {"@type": "Answer",
                                "text": "Yes, within thirty days of "
                                        "delivery with the receipt."}},
        ],
    }), URL)
    assert "two weeks" in faq["markdown"]
    recipe = extract_html(_shell({
        "@type": "Recipe", "name": "Dal Tadka",
        "description": "Comforting lentil curry with a ghee and "
                       "garlic tempering poured over the top.",
        "recipeIngredient": ["1 cup dal", "2 tbsp ghee"],
        "recipeInstructions": [
            {"@type": "HowToStep", "text": "Boil the dal until soft."},
            {"@type": "HowToStep", "text": "Add tadka and serve hot."}],
        "prepTime": "PT10M", "cookTime": "PT25M",
        "recipeYield": "4 servings",
    }), URL)
    assert "4 servings" in recipe["markdown"]
    assert "PT10M" not in recipe["markdown"]
    assert "10" in recipe["markdown"] and "25" in recipe["markdown"]


def test_math_alttext_and_aria_label_link_kept():
    html = _page(
        f"<h1>Math</h1>{FILLER}"
        "<p>The formula <math alttext='E = mc^2'><mi>E</mi></math> "
        "is famous.</p>"
        "<p>Read <a href='/guide' aria-label='Complete setup guide'>"
        "</a> today.</p>")
    result = extract_html(html, URL)
    assert "E = mc^2" in result["markdown"]
    assert "[Complete setup guide](https://example.com/guide)" \
        in result["markdown"]
    assert any(link["text"] == "Complete setup guide"
               for link in result["links"])


# ------------------------------------------------------------ import dedupe

def test_normalize_url_strips_tracking_and_orders_query():
    plain = normalize_url("https://example.com/guide?id=5")
    assert normalize_url(
        "https://example.com/guide/?utm_source=news&id=5") == plain
    assert normalize_url(
        "https://example.com/guide?id=5&fbclid=ABC&gclid=XYZ") == plain
    assert normalize_url("https://example.com/guide?b=2&a=1") == \
        normalize_url("https://example.com/guide?a=1&b=2")
    # Real parameters still distinguish pages.
    assert normalize_url("https://example.com/guide?id=6") != plain
    assert normalize_url("https://example.com/guide?ref=branch-a") != \
        normalize_url("https://example.com/guide?ref=branch-b")


def test_normalize_url_path_and_host_canonical_forms():
    assert normalize_url("https://example.com/a/../guide") == \
        "https://example.com/guide"
    assert normalize_url("https://example.com/%67uide") == \
        "https://example.com/guide"
    assert normalize_url("https://example.com") == \
        normalize_url("https://example.com/")
    assert normalize_url("https://münchen.de/guide") == \
        normalize_url("https://xn--mnchen-3ya.de/guide")
    assert normalize_url("https://EXAMPLE.com./guide") == \
        "https://example.com/guide"
    # Encoded slash is data, not a separator: stays distinct.
    assert normalize_url("https://example.com/a%2Fb") != \
        normalize_url("https://example.com/a/b")


def test_slug_tracking_variants_and_unicode_paths():
    plain = slug_from_url("https://example.com/guide")
    assert slug_from_url(
        "https://example.com/guide?utm_source=news") == plain
    assert slug_from_url("https://example.com/docs/guide") == \
        "example.com-docs-guide.txt"
    hindi = slug_from_url("https://example.com/हिंदी")
    marathi = slug_from_url("https://example.com/मराठी")
    assert hindi != marathi
    assert hindi != "example.com.txt"
    # Same page, same slug (dedupe still works).
    assert slug_from_url("https://example.com/हिंदी") == hindi
