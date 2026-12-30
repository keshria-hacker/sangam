"""P32-EXTRACT-RAG: spelling/abbreviation/number search forms,
metadata URL honesty, embed/frontmatter extraction, list/heading
chunk context, citation presentation folding, reindex resilience.

Failing-first probes on base d7a7f4d4: British/American spellings
(colour/color, centre/center, organise/organize, travelled/
traveled, grey/gray) scored BM25 0 both ways; cardinal number
words never met digits (two/2, twenty/20, twenty-one/21,
half/1/2, per cent/%); comparatives and irregular verbs/plurals
(bigger/big, better/good, went/go, made/make, lives/life,
analyses/analysis — the P31 leftover) never met; month/unit/
title abbreviations (Jan/January, km/kilometers, Dr/doctor,
vs/versus) and space compounds (website/web site, wellknown/
well known — the other P31 leftover) never met; contractions
(don't/do not, can't/cannot) never met. Extraction kept a
javascript: og:video and relative og:audio/twitter:player as
provenance, dropped citation_title/DC.title/DC.language/
inLanguage/JSON-LD keywords, let a repeated article:author URL
poison the name after it, claimed any <time> (an event date) as
the published date, kept a schema.org URL as the type, dropped
iframe/object embeds and <q cite>/<dfn title>, and ignored
Markdown frontmatter (title/author/date) while chunking it as
body. Chunking split lists/blockquotes mid-item with an overlap
fragment and dropped the heading from continuation chunks.
Citation validation refused accent/punctuation/contraction/
percent presentation variants and crashed on non-dict
citations/chunks. Reindexing a file whose text became empty
left its stale chunks searchable, and corrupt (None) chunk
metadata crashed whole retrievals.
"""
import re

from backend.hybrid_retrieval import (
    bm25_scores,
    keyword_where_document,
    query_term_coverage,
    tokenize,
)
from backend.rag import chunk_text, validate_citations
from backend.web_extract import extract_html, extract_markdown_document

BODY = " ".join(
    ["The monsoon arrived over the hills and the river rose "
     "slowly through the green valley towns."] * 3)


def _score(query, doc):
    return bm25_scores(query, [doc, "unrelated zebra quantum"])[0]


def _prefetched(query, doc):
    clause = keyword_where_document(query)
    if clause is None:
        return False
    for part in clause.get("$or", [clause]):
        if "$contains" in part and part["$contains"] in doc:
            return True
        if "$regex" in part and re.search(part["$regex"], doc):
            return True
    return False


def _page(head="", body=None, title="T"):
    return extract_html(
        f"<html><head><title>{title}</title>{head}</head>"
        f"<body><article><p>{body or BODY}</p></article></body></html>",
        "https://example.com/a/page")


def _pairs(pairs):
    for query, doc in pairs:
        assert _score(query, doc) > 0, (query, doc)
        assert _prefetched(query, doc), (query, doc)


# --- search: spelling variants ---------------------------------------

def test_british_american_spellings_meet():
    _pairs([
        ("color", "colour of the sky"), ("colour", "color of sky"),
        ("organize", "organise the team"),
        ("organised", "organized team"),
        ("center", "centre of town"), ("theatre", "theater play"),
        ("traveled", "travelled far"), ("travelling", "traveling far"),
        ("gray", "grey sky"), ("check", "cheque paid"),
        ("program", "programme show"), ("defense", "defence case"),
        ("license", "licence office"), ("catalog", "catalogue list"),
        ("dialogue", "dialog box"), ("anemia", "anaemia clinic"),
        ("estrogen", "oestrogen level"), ("analyze", "analyse data"),
        ("fiber", "fibre cable"), ("liter", "litre bottle"),
        ("behavior", "behaviour study"), ("neighbor", "neighbour house"),
        ("aluminum", "aluminium foil"), ("tire", "tyre shop"),
        ("cozy", "cosy room"), ("mold", "mould growth"),
    ])
    # Guards: ordinary -or/-er words do not invent variants that
    # collide with other real words.
    assert "actour" not in tokenize("actor")
    assert "moth" not in tokenize("mother")
    assert _score("moth", "mother stands here") == 0
    assert query_term_coverage("purple colour", "teal color") == 0.5


def test_cardinal_numbers_and_fractions_meet():
    _pairs([
        ("two", "2 cats"), ("2", "two cats"),
        ("twenty", "20 cats"), ("20", "twenty cats"),
        ("twenty-one", "21 cats"), ("21", "twenty one cats"),
        ("21", "twenty-one cats"), ("twenty one", "21 cats"),
        ("hundred", "100 people"), ("100", "hundred people"),
        ("thousand", "1,000 people"), ("million", "1,000,000 people"),
        ("half", "1/2 done"), ("1/2", "half done"),
        ("half", "½ done"), ("quarter", "1/4 done"),
        ("percent", "50 per cent done"), ("per cent", "50% done"),
        ("forty", "40 cats"), ("ninety", "90 cats"),
    ])


def test_comparatives_and_irregulars_meet():
    _pairs([
        ("big", "bigger house"), ("bigger", "big house"),
        ("biggest", "big house"), ("happy", "happier day"),
        ("large", "larger house"), ("fast", "fastest runner"),
        ("good", "better day"), ("better", "good day"),
        ("bad", "worse day"), ("far", "farther road"),
        ("go", "went home"), ("went", "go home"),
        ("make", "made bread"), ("made", "make bread"),
        ("take", "took the bus"), ("write", "wrote a book"),
        ("teach", "taught school"), ("buy", "bought rice"),
        ("run", "ran fast"), ("ran", "run fast"),
        ("learn", "learnt quickly"), ("life", "lives story"),
        ("wolf", "wolves howl"), ("knife", "knives drawer"),
        ("analysis", "analyses done"), ("index", "indices page"),
        ("criterion", "criteria met"), ("phenomenon", "phenomena seen"),
    ])
    # Agent nouns / ordinary -er words are not comparatives.
    assert _score("din", "dinner is ready") == 0
    assert _score("butt", "butter melts") == 0


def test_abbreviations_and_space_compounds_meet():
    _pairs([
        ("january", "Jan 5 meeting"), ("jan", "January 5 meeting"),
        ("september", "Sept 5 meeting"), ("sept", "September 5"),
        ("kilometers", "5 km road"), ("km", "5 kilometers road"),
        ("kilometres", "5 km road"), ("centimeters", "5 cm rope"),
        ("kilograms", "5 kg rice"), ("seconds", "5 sec wait"),
        ("minutes", "5 min wait"), ("hours", "5 hr wait"),
        ("doctor", "Dr. Rao came"), ("dr", "Doctor Rao came"),
        ("versus", "cats vs dogs"), ("approximately", "approx. 50"),
        ("department", "dept store"), ("university", "Univ. town"),
        ("government", "govt office"), ("mister", "Mr. Rao"),
        ("avenue", "Main Ave"), ("gigabytes", "5 GB disk"),
        ("information", "info desk"), ("photograph", "photo here"),
        ("website", "web site here"), ("web site", "website here"),
        ("wellknown", "well known fact"),
        ("well known", "wellknown fact"),
        ("database", "data base here"), ("username", "user name field"),
        ("smartphone", "smart phone here"),
        ("healthcare", "health care plan"),
    ])
    # A sentence boundary is not a space compound.
    assert "website" not in tokenize("the web. Site owners met")
    assert query_term_coverage("well known", "wellknown fact") == 1.0
    assert query_term_coverage("purple website", "teal web site") == 0.5


def test_contractions_meet():
    _pairs([
        ("do not", "don't go"), ("don't", "do not go"),
        ("cannot", "can't go"), ("can't", "cannot go"),
        ("not", "isn't ready"), ("not", "won't go"),
    ])


# --- extraction metadata honesty -------------------------------------

def test_og_twitter_url_fields_resolve_or_drop():
    out = _page(
        '<meta property="og:video" content="javascript:alert(1)">'
        '<meta property="og:audio" content="/a.mp3">'
        '<meta property="og:video:url" content="/v.mp4">'
        '<meta name="twitter:player" content="/player">'
        '<meta name="twitter:image:src" content="data:image/png,x">')
    meta = out["metadata"]
    assert "javascript" not in str(meta)
    assert meta["open_graph"]["audio"] == "https://example.com/a.mp3"
    assert meta["open_graph"]["video:url"] == \
        "https://example.com/v.mp4"
    assert meta["twitter"]["player"] == "https://example.com/player"
    assert "image:src" not in meta["twitter"]


def test_scholarly_title_language_keywords():
    out = _page(
        '<meta name="citation_title" content="Paper Title Here">'
        '<meta name="DC.language" content="hi">'
        '<meta name="keywords" content="rain; river, hills">',
        title="")
    assert out["title"] == "Paper Title Here"
    assert out["metadata"]["language"] == "hi"
    assert out["metadata"]["keywords"] == ["rain", "river", "hills"]
    out = _page('<meta name="DC.title" content="DC Title Here">',
                title="")
    assert out["title"] == "DC Title Here"
    # JSON-LD inLanguage / keywords are published metadata too.
    html = (
        '<html><head><script type="application/ld+json">'
        '{"@type":"https://schema.org/Article","headline":"H",'
        f'"articleBody":"{BODY}","inLanguage":"mr",'
        '"keywords":["rain","river"]}'
        '</script></head><body><div></div></body></html>')
    out = extract_html(html, "https://example.com/a")
    assert out["metadata"]["language"] == "mr"
    assert out["metadata"]["keywords"] == ["rain", "river"]
    # A schema.org URL type is the type, not a URL to hand out.
    assert out["metadata"]["type"] == "Article"


def test_article_author_repeat_and_time_honesty():
    out = _page(
        '<meta property="article:author" '
        'content="https://example.com/asha">'
        '<meta property="article:author" content="Bala Rao">'
        '<meta property="article:author" content="Chet Rao">')
    assert out["metadata"]["author"] == "Bala Rao, Chet Rao"
    # An event <time> is not the publication date.
    out = _page(body=BODY + '</p><p>Event on '
                '<time datetime="2027-05-06">6 May</time> soon.</p>'
                '<p>More text follows here.')
    assert out["metadata"]["published"] == ""
    # A stated datePublished time still counts.
    out = _page(body=BODY + '</p><p>Published '
                '<time itemprop="datePublished" '
                'datetime="2026-01-02">2 Jan</time>.</p>'
                '<p>More text follows here.')
    assert out["metadata"]["published"] == "2026-01-02"


def test_embed_and_inline_source_extraction():
    out = _page(body=BODY + '</p>'
                '<iframe src="https://example.com/embed/1" '
                'title="Rain video player"></iframe>'
                '<object data="/paper.pdf" '
                'type="application/pdf">Paper fallback text</object>'
                '<p>After embeds. She said '
                '<q cite="https://example.com/source">quoted words</q> '
                'and <dfn title="rain season">monsoon</dfn> means rain.')
    assert any(link["url"] == "https://example.com/embed/1"
               for link in out["links"]), out["links"]
    assert any(link["url"] == "https://example.com/paper.pdf"
               for link in out["links"]), out["links"]
    assert "example.com/source" in out["markdown"]
    assert "rain season" in out["markdown"]
    # A javascript: embed is never handed out as a link.
    out = _page(body=BODY + '</p><iframe src="javascript:alert(1)" '
                'title="x"></iframe><p>After text here now.')
    assert "javascript" not in str(out["links"])


def test_markdown_frontmatter_metadata():
    out = extract_markdown_document(
        "---\ntitle: My Title\nauthor: Asha Rao\n"
        "date: 2026-01-02\ndescription: A short summary\n"
        "tags: rain, river\nlang: hi\n---\n\n"
        "# Heading\n\nBody words here for the document.\n",
        "https://example.com/doc.md")
    assert out["title"] == "My Title"
    assert out["metadata"]["author"] == "Asha Rao"
    assert out["metadata"]["published"] == "2026-01-02"
    assert out["metadata"]["description"] == "A short summary"
    assert out["metadata"]["keywords"] == ["rain", "river"]
    assert out["metadata"]["language"] == "hi"
    # Frontmatter is metadata, not body text to chunk/search.
    assert "author: Asha" not in out["markdown"]
    assert "Body words" in out["markdown"]
    # An unclosed frontmatter block is body, kept verbatim.
    out = extract_markdown_document(
        "---\ntitle: Not Metadata\n\n# Heading\n\nBody words here.\n",
        "https://example.com/doc.md")
    assert "title: Not Metadata" in out["markdown"]


# --- chunking context -------------------------------------------------

def test_list_and_blockquote_chunks_keep_markers():
    listing = "\n".join(
        f"- Item number {i} with some descriptive words here"
        for i in range(40))
    chunks = chunk_text(listing, chunk_size=50, overlap=5)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.startswith("- Item"), chunk[:60]
    items = [line for chunk in chunks for line in chunk.splitlines()]
    assert len(set(items)) == 40
    quoted = "\n".join(
        f"> Quoted line {i} with several words in it"
        for i in range(40))
    chunks = chunk_text(quoted, chunk_size=50, overlap=5)
    for chunk in chunks:
        assert chunk.startswith("> Quoted"), chunk[:60]


def test_heading_repeats_on_continuation_chunks():
    text = ("## Rain\n\n" + "Rain paragraph words here. " * 60)
    chunks = chunk_text(text, chunk_size=50, overlap=5)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.startswith("## Rain"), chunk[:60]


# --- citation validation ----------------------------------------------

def test_citation_presentation_folding():
    chunks = [{"file_id": "f", "chunk_index": 0,
               "text": "The river rose, slowly; through the valley. "
                       "Café résumé naïve. Don't go now. "
                       "Well-known fact: 50% done today."}]
    for quote in ("the river rose slowly through the valley",
                  "cafe resume naive",
                  "do not go now",
                  "well known fact",
                  "50 percent done today"):
        out = validate_citations([{"quote": quote}], chunks)
        assert out["valid"] is True, quote
        assert out["citations"][0]["match"] == "normalized", quote
    # Words themselves must still match.
    out = validate_citations(
        [{"quote": "the river fell slowly today"}], chunks)
    assert out["valid"] is False


def test_citation_corrupt_shapes_do_not_crash():
    chunks = [{"file_id": "f", "chunk_index": 0,
               "text": "the river rose slowly"}, "junk", None,
              {"file_id": "f", "chunk_index": 1, "text": 42}]
    out = validate_citations(
        [{"quote": "the river rose"}, "junk", None,
         {"quote": 42}], chunks)
    assert out["valid"] is False
    assert out["citations"][0]["valid"] is True


# --- reindex / retrieval resilience -----------------------------------

class _FakeCollection:
    def __init__(self):
        self.rows = {}
        self.fail_delete = False

    def upsert(self, ids, documents, metadatas=None, embeddings=None):  # noqa: ARG002
        for cid, doc, meta in zip(ids, documents, metadatas,
                                  strict=True):
            self.rows[cid] = (doc, dict(meta))

    def delete(self, where=None, ids=None):
        if self.fail_delete:
            raise RuntimeError("delete unavailable")
        if ids is not None:
            for cid in ids:
                self.rows.pop(cid, None)
            return
        fid = (where or {}).get("file_id")
        for cid in [c for c, (_d, m) in self.rows.items()
                    if m.get("file_id") == fid]:
            del self.rows[cid]

    def get(self, where=None, include=None, limit=None, offset=0,  # noqa: ARG002, PLR0917 — Chroma-shaped fake
            ids=None, where_document=None):  # noqa: ARG002
        rows = [(cid, doc, meta) for cid, (doc, meta)
                in self.rows.items()
                if (ids is None or cid in ids)
                and (not where
                     or meta.get("file_id") == where.get("file_id"))]
        rows = rows[offset:offset + limit if limit else None]
        return {"ids": [r[0] for r in rows],
                "documents": [r[1] for r in rows],
                "metadatas": [dict(r[2]) for r in rows]}

    def count(self):
        return len(self.rows)


def _fake_rag(monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.rag as rag_mod

    fake = _FakeCollection()
    monkeypatch.setattr(rag_mod, "_collection", fake)
    monkeypatch.setattr(embeddings_mod, "embed_texts",
                        lambda texts: [[0.1, 0.2] for _ in texts])
    rag_mod._reset_chunk_counts_cache_for_testing()
    return rag_mod, fake


def test_reindex_to_empty_removes_stale_chunks(monkeypatch):
    rag_mod, fake = _fake_rag(monkeypatch)
    assert rag_mod.index_document(
        "f1", "Alpha zebra facts. " * 40, "a.txt",
        chunk_size=20, overlap=2) > 1
    # The file's text is now empty: its old chunks must not stay
    # searchable as if the document still said that.
    assert rag_mod.index_document("f1", "", "a.txt") == 0
    assert fake.rows == {}
    # A failed cleanup is reported, and retrying is idempotent.
    rag_mod.index_document("f1", "Alpha zebra facts. " * 40, "a.txt",
                           chunk_size=20, overlap=2)
    fake.fail_delete = True
    assert rag_mod.index_document("f1", "   ", "a.txt") == -1
    assert fake.rows
    fake.fail_delete = False
    assert rag_mod.index_document("f1", "", "a.txt") == 0
    assert fake.rows == {}


def test_retrieval_survives_corrupt_metadata(monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.rag as rag_mod

    fake = _FakeCollection()
    monkeypatch.setattr(rag_mod, "_collection", fake)
    monkeypatch.setattr(
        embeddings_mod, "query_embedded",
        lambda collection, query, **kw: {  # noqa: ARG005
            "documents": [["the river rose slowly", "zebra chunk"]],
            "metadatas": [[None, {"file_id": "f2",
                                  "filename": "b.txt",
                                  "chunk_index": 0}]],
            "distances": [[0.1, 0.2]]})
    chunks = rag_mod.retrieve_relevant_chunks("river", ["f1", "f2"])
    assert len(chunks) == 2
    assert chunks[1]["filename"] == "b.txt"
    # grade_chunks with a corrupt score grades weak, never crashes.
    grade, _top = rag_mod.grade_chunks(
        "river rose", [{"score": "high", "text": "river rose"},
                       {"score": float("nan"), "text": "river"}])
    assert grade == "weak"
