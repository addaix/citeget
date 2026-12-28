"""The open-source search: sources, merging, ranking, and what it never contacts."""

import json
from dataclasses import replace
from urllib.parse import urlsplit

import pytest

from citeget import openaccess as L
from citeget.openaccess import FileLink, Work, lookup, merge_works, parse_query

OPENALEX = {
    "results": [
        {
            "doi": "https://doi.org/10.1234/tides",
            "display_name": "A Study of Tides",
            "publication_year": 2020,
            "type": "article",
            "authorships": [{"author": {"display_name": "Ann Shore"}}],
            "locations": [
                {
                    "is_oa": True,
                    "pdf_url": "https://journal.example/tides.pdf",
                    "landing_page_url": "https://doi.org/10.1234/tides",
                    "license": "cc-by",
                    "version": "publishedVersion",
                    "source": {"display_name": "Journal of Tides"},
                },
                {
                    "is_oa": False,
                    "pdf_url": "https://paywall.example/tides.pdf",
                    "landing_page_url": "https://paywall.example/tides",
                },
            ],
        }
    ]
}
ARXIV = """<?xml version='1.0'?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2001.00001v2</id><title>A Study of
 Tides</title><published>2020-01-01T00:00:00Z</published>
<author><name>Ann Shore</name></author></entry></feed>"""
S2 = {
    "data": [
        {
            "title": "A Study of Tides",
            "year": 2020,
            "authors": [{"name": "A. Shore"}],
            "externalIds": {"DOI": "10.1234/TIDES"},
            "openAccessPdf": {"url": ""},
        }
    ]
}
CORE = {
    "results": [
        {
            "id": 7,
            "title": "A study of tides",
            "authors": [{"name": "Shore, Ann"}],
            "yearPublished": 2020,
            "doi": None,
            "downloadUrl": "https://core.ac.uk/download/7.pdf",
        }
    ]
}
SE = {
    "items": [
        {
            "name": "ann-shore_a-study-of-tides",
            "description": "Epub source for the Standard Ebooks edition of A Study of Tides, by Ann Shore",
        },
        {"name": "tools", "description": "The tools"},
    ]
}
IA = {
    "response": {
        "docs": [
            {
                "identifier": "tides00shor",
                "title": "A study of tides",
                "creator": "Shore, Ann, 1850-1920",
                "year": 1890,
                "collection": ["americana"],
            },
            {
                "identifier": "tides-upload",
                "title": "A study of tides",
                "creator": "Ann Shore",
                "year": 1890,
                "licenseurl": "https://creativecommons.org/publicdomain/mark/1.0/",
                "collection": ["opensource"],
            },
        ]
    }
}
OL = {
    "docs": [
        {
            "key": "/works/OL1W",
            "title": "A Study of Tides",
            "author_name": ["Ann Shore"],
            "first_publish_year": 1890,
            "ebook_access": "borrowable",
        }
    ]
}
CATALOG = (
    "Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves\n"
    '11,Text,2001-01-01,A Study of Tides,en,"Shore, Ann, 1850-1920; Reed, Bo [Illustrator]",,,\n'
    '12,Sound,2001-01-01,A Study of Tides,en,"Shore, Ann, 1850-1920",,,\n'
    '13,Text,2001-01-01,Birds,en,"Wing, Al",,,\n'
)
ANSWERS = {
    "api.openalex.org": OPENALEX,
    "api.unpaywall.org": {"title": "A Study of Tides", "oa_locations": []},
    "export.arxiv.org": ARXIV,
    "api.semanticscholar.org": S2,
    "api.core.ac.uk": CORE,
    "api.github.com": SE,
    "archive.org": IA,
    "openlibrary.org": OL,
}


class Answer:
    def __init__(self, body, status=200):
        self.status_code = status
        self.text = body if isinstance(body, (str, bytes)) else json.dumps(body)
        self.content = body if isinstance(body, bytes) else self.text.encode()
        self.headers = {}

    def json(self):
        return json.loads(self.text)


@pytest.fixture
def web(monkeypatch, tmp_path):
    """Every source answered from ANSWERS; ``web.calls`` records each request."""
    import gzip

    class Web:
        answers = dict(ANSWERS)
        calls = []

    Web.calls = []

    def get(url, *, params=None, headers=None, timeout=None):
        host = urlsplit(url).hostname
        Web.calls.append((host, url, params or {}, headers or {}))
        if host == "www.gutenberg.org":
            return Answer(gzip.compress(CATALOG.encode()))
        body = Web.answers.get(host)
        return body if isinstance(body, Answer) else Answer(body, 200 if body else 404)

    monkeypatch.setattr(L.netguard, "get", get)
    monkeypatch.setenv(L.DATA_DIR_ENV, str(tmp_path))
    for var in (L.UNPAYWALL_EMAIL_ENV, "OPENALEX_API_KEY", "SEMANTIC_SCHOLAR_API_KEY", "CORE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    return Web


def test_one_search_asks_every_source_and_merges_one_row_per_work(web):
    found = lookup("study of tides shore")
    assert not found.problems
    articles = [w for w in found.works if w.kind == "article"]
    books = [w for w in found.works if w.kind == "book"]
    assert len(articles) == 1
    assert {"OpenAlex", "arXiv", "Semantic Scholar", "CORE"} <= set(articles[0].sources)
    assert [f.url for f in articles[0].files] == [
        "https://journal.example/tides.pdf",
        "https://arxiv.org/pdf/2001.00001",
    ]
    assert len(books) == 1 and books[0].access == "open"
    assert {"Project Gutenberg", "Standard Ebooks", "Internet Archive"} <= set(books[0].sources)
    assert books[0].borrow_page == "https://openlibrary.org/works/OL1W"


def test_a_closed_location_is_never_a_file(web):
    urls = [f.url for w in lookup("study of tides shore").works for f in w.files]
    assert not any("paywall" in u for u in urls)


def test_an_open_row_never_carries_a_public_upload(web):
    items = [f.item for w in lookup("tides shore").works if w.access == "open" for f in w.files]
    assert "tides00shor" in items and "tides-upload" not in items


def test_no_shadow_library_is_contacted_whatever_is_asked(web):
    for query in ("study of tides shore", "10.1234/tides", "9780262033848", "2001.00001"):
        lookup(query)
    allowed = {*ANSWERS, "www.gutenberg.org"}
    assert {host for host, *_ in web.calls} <= allowed


def test_no_contact_address_is_sent_unless_it_is_set(web, monkeypatch):
    found = lookup("10.1234/tides")
    assert "UNPAYWALL_EMAIL" in found.problems["Unpaywall"]
    assert not any(host == "api.unpaywall.org" for host, *_ in web.calls)
    assert not any("@" in repr(call) for call in web.calls)
    monkeypatch.setenv(L.UNPAYWALL_EMAIL_ENV, "someone@library.example")
    lookup("10.1234/tides")
    asked = [params for host, _, params, _ in web.calls if host == "api.unpaywall.org"]
    assert asked == [{"email": "someone@library.example"}]


def test_a_source_that_fails_is_named_and_loses_nothing_else(web):
    web.answers["api.semanticscholar.org"] = Answer("{}", 429)
    web.answers["api.core.ac.uk"] = Answer([1, 2])
    found = lookup("study of tides shore")
    assert "rate limited" in found.problems["Semantic Scholar"]
    assert "unexpected answer" in found.problems["CORE"]
    assert found.works


def test_a_key_never_shows_in_a_problem(web, monkeypatch):
    monkeypatch.setenv("OPENALEX_API_KEY", "s3cret")

    def broken(url, **kwargs):
        raise ConnectionError(f"{url}?{kwargs}")

    monkeypatch.setattr(L.netguard, "get", broken)
    assert "s3cret" not in repr(lookup("tides shore").problems)


def test_an_isbn_is_named_by_open_library_then_searched_by_title(web):
    found = lookup("978-0-262-03384-8")
    gutenberg = [w for w in found.works if "Project Gutenberg" in w.sources]
    assert gutenberg and "9780262033848" in gutenberg[0].isbns


def test_the_gutenberg_catalogue_is_fetched_once_and_only_texts_are_listed(web):
    for _ in range(2):
        works = lookup("tides shore", sources=["Project Gutenberg"]).works
    assert sum(host == "www.gutenberg.org" for host, *_ in web.calls) == 1
    assert [w.files[0].source for w in works] == ["Project Gutenberg 11"]
    assert works[0].authors == "Shore, Ann"  # not the illustrator, not the dates


def test_the_book_asked_for_comes_before_books_about_it(web):
    def source(query, limit):
        return [
            Work("Summary of Tides", "Ann Shore", kind="book", access="open"),
            Work("Tides and Their Critics", "Ann Shore", kind="book", access="open"),
            Work("Tides: A History", "Ann Shore", kind="book", access="closed"),
        ]

    L.register_source("Test", source)
    try:
        works = lookup("tides shore", sources=["Test"]).works
    finally:
        del L.SOURCES["Test"]
    assert works[0].title == "Tides: A History"


def test_volumes_and_other_authors_are_not_merged():
    rows = [
        Work("Capital", "Ann Shore", kind="book"),
        Work("Capital, Volume 2", "Ann Shore", kind="book"),
        Work("Capital", "Bo Reed", kind="book"),
        Work("Capital", "", kind="book"),
    ]
    assert len(merge_works(rows)) == 4


def test_a_row_can_join_two_rows_that_did_not_match():
    a = Work("Tides", "Ann Shore", doi="10.1/a", sources=("A",))
    b = Work("Les marées", "Ann Shore", arxiv_id="2001.00001", sources=("B",))
    both = Work("Tides", "A. N. Other", doi="10.1/a", arxiv_id="2001.00001", sources=("C",))
    (one,) = merge_works([a, b, both])
    assert set(one.sources) == {"A", "B", "C"}


def test_the_last_search_reads_back(web):
    found = lookup("study of tides shore")
    L.save_last(found)
    assert L.load_last().works == found.works


def test_no_saved_search_says_what_to_do(web):
    with pytest.raises(LookupError, match="citeget lookup"):
        L.load_last()


@pytest.mark.parametrize(
    "scores, clear",
    [
        ([("Tides", "Ann Shore")], True),
        ([("Tides", "Ann Shore"), ("Tides", "Bo Shore")], False),
        ([("Tides of the North", "Ann Shore")], False),
    ],
)
def test_a_title_is_clear_only_when_one_work_answers_it(scores, clear):
    works = [Work(t, a, kind="book") for t, a in scores]
    assert L.Found(parse_query("tides shore"), works).is_clear is clear


def test_empty_and_unknown_input_is_refused(web):
    for bad in ({"query": "  "}, {"query": "x", "kind": "film"}, {"query": "x", "sources": ["Nope"]}):
        with pytest.raises(ValueError):
            lookup(**bad)


def test_where_else_names_a_loan_first_and_escapes_the_title():
    work = Work("Q&A", "Ann Shore", kind="book", borrow_page="https://openlibrary.org/works/OL1W")
    pointers = L.where_else(work)
    assert pointers[0].url == "https://openlibrary.org/works/OL1W"
    assert "Q%26A+shore" in pointers[1].url


def test_files_put_a_reading_format_first():
    a = Work("T", "A Shore", kind="book", access="open", files=(FileLink("https://x/1.pdf"),))
    b = Work("T", "A Shore", kind="book", access="open", files=(FileLink("https://x/1.epub", "epub"),))
    assert [f.format for f in merge_works([a, b])[0].files] == ["epub", "pdf"]


@pytest.mark.parametrize(
    "record, access",
    [
        ({"licenseurl": "http://rightsstatements.org/vocab/InC/1.0/"}, "unverified"),
        ({"licenseurl": "https://creativecommons.org/licenses/by/4.0/"}, "open"),
        ({"licenseurl": "https://example.org/creativecommons.org/licenses/by/4.0/"}, "unverified"),
        ({"possible-copyright-status": "NOT_IN_COPYRIGHT"}, "open"),
        (
            {
                "possible-copyright-status": ["IN_COPYRIGHT"],
                "licenseurl": "https://creativecommons.org/publicdomain/mark/1.0/",
            },
            "unverified",
        ),
        ({"access-restricted-item": ["true"], "year": 1890}, "closed"),
        ({}, "unverified"),
        ({"year": 1890, "licenseurl": "http://rightsstatements.org/vocab/InC/1.0/"}, "unverified"),
        ({"collection": ["gutenberg"], "possible-copyright-status": "Copyrighted"}, "unverified"),
        ({"year": 1890, "possible-copyright-status": "IN_COPYRIGHT - DO NOT COPY"}, "unverified"),
        ({"collection": ["gutenberg"]}, "open"),
        ({"possible-copyright-status": "The Library of Congress is unaware of any copyright restrictions for this item."}, "open"),
        ({"possible-copyright-status": "No known copyright restrictions"}, "open"),
        ({"possible-copyright-status": "Copyright held by the author."}, "unverified"),
    ],
)
def test_a_library_item_is_open_only_when_its_record_says_it_is_free(record, access):
    assert L._ia_access({"collection": ["americana"], "year": 2015, **record})[0] == access


def ask(monkeypatch, query, *rows):
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: list(rows))
    return lookup(query, sources=["Test"])


@pytest.mark.parametrize(
    "query, right, wrong",
    [
        ("10.1000/12", {"doi": "10.1000/12"}, {"doi": "10.1000/123"}),
        ("arXiv:2001.00001", {"arxiv_id": "2001.00001"}, {"arxiv_id": "2001.00002"}),
    ],
)
def test_an_identifier_is_answered_only_by_its_own_work(web, monkeypatch, query, right, wrong):
    other = Work("Birds", "Al Wing", access="open", **wrong)
    found = ask(monkeypatch, query, other, Work("Tides", "Ann Shore", **right))
    assert [w.title for w in found.works] == ["Tides"]
    assert not ask(monkeypatch, query, other).works


@pytest.mark.parametrize(
    "a, b, one",
    [
        (("Editorial", "Jane Smith", "10.1/a"), ("Editorial", "Jane Smith", "10.1/b"), False),
        (("Tides", "Ann Shore", "10.1/a"), ("Tides", "Ann Shore", "10.31229/osf.io/x"), True),
        (("Selected Poems", "John Smith", ""), ("Selected Poems", "Kay Smith", ""), False),
        (("Selected Poems", "Smith, J.", ""), ("Selected Poems", "John Smith", ""), True),
        (("C语言程序设计", "Li Wei", ""), ("C陷阱与缺陷", "Li Wei", ""), False),
        (("Война и мир", "Лев Толстой", ""), ("Война и мир.", "Толстой, Лев", ""), True),
    ],
)
def test_what_counts_as_one_work(a, b, one):
    rows = [Work(t, who, doi=doi, kind="article") for t, who, doi in (a, b)]
    assert (len(merge_works(rows)) == 1) is one


def test_odd_rows_of_a_source_are_left_out(web, monkeypatch):
    good = Work("Tides", "Ann Shore")
    odd = [None, Work(["Tides"], "Ann Shore"), Work("Tides", None), Work(""), Work("Tides", isbns=None)]
    assert ask(monkeypatch, "tides shore", *odd, good).works == [good]
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: None)
    assert lookup("tides shore", sources=["Test"]).works == []


def test_one_odd_author_does_not_lose_the_record(web):
    body = json.loads(json.dumps(OPENALEX))
    body["results"][0]["authorships"].append(None)
    web.answers["api.openalex.org"] = Answer(body)
    assert lookup("study of tides", sources=["OpenAlex"]).works


def test_a_year_that_belongs_to_the_title_is_searched_for():
    assert parse_query("the road to 1945").text == "the road to 1945"


def test_a_search_that_finds_nothing_leaves_no_numbers(web, monkeypatch, capsys):
    from citeget import cli

    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [Work("Tides", "Ann Shore")])
    cli.lookup("tides shore", source="Test")
    with pytest.raises(SystemExit) as nothing:
        cli.lookup("alpine flowers", source="Test")
    assert nothing.value.code == 1
    with pytest.raises(SystemExit):
        cli.get("1")
    assert "found nothing" in capsys.readouterr().err


def test_results_are_shown_even_if_they_cannot_be_kept(web, monkeypatch, capsys):
    from citeget import cli

    def full(found):
        raise OSError("disk full")

    monkeypatch.setattr(L, "save_last", full)
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [Work("Tides", "Ann Shore")])
    cli.lookup("tides shore", source="Test")
    assert "Tides — Ann Shore" in capsys.readouterr().out


def test_an_arxiv_id_answered_with_the_published_record_is_kept(web):
    web.answers["api.openalex.org"] = Answer(OPENALEX["results"][0])
    (work,) = lookup("arXiv:2001.00001", sources=["OpenAlex"]).works
    assert (work.arxiv_id, work.doi) == ("2001.00001", "10.1234/tides")


def test_a_preprint_does_not_join_two_published_works():
    rows = [Work("Tides", "Ann Shore", doi=d) for d in ("10.1101/p", "10.1/a", "10.1/b")]
    assert [w.doi for w in merge_works(rows)] == ["10.1/a", "10.1/b"]


def test_a_book_with_a_second_doi_is_one_book():
    rows = [Work("Tides", "Ann Shore", doi=d, kind="book") for d in ("10.1/a", "10.26530/b")]
    assert len(merge_works(rows)) == 1


def test_the_work_with_the_isbn_asked_for_comes_first(web, monkeypatch):
    def source(query, limit):
        if query.isbn:
            return [Work("Tides", "", kind="book", isbns=(query.isbn,))]
        return [Work("Tides", "Al Wing", kind="book", access="open")]

    monkeypatch.setitem(L.SOURCES, "Test", source)
    first = lookup("9780262033848", sources=["Test"]).works[0]
    assert first.isbns == ("9780262033848",)


FULL_TITLE = "Unit Testing Principles, Practices, and Patterns"


@pytest.mark.parametrize("kind", ["", "book"])
@pytest.mark.parametrize(
    "asked", [f"{FULL_TITLE} Khorikov", f"Vladimir Khorikov {FULL_TITLE}"]
)
def test_a_record_cut_to_the_main_title_answers_the_full_title(
    web, monkeypatch, asked, kind
):
    row = Work("Unit Testing", "Vladimir Khorikov", kind="book")
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [row])
    found = lookup(asked, kind=kind, sources=["Test"])
    assert [w.title for w in found.works] == ["Unit Testing"]
    assert not found.is_clear  # part of the title only: the person chooses


@pytest.mark.parametrize(
    "asked, title, authors",
    [
        ("Foundation and Empire Special Edition Asimov", "Foundation", "Isaac Asimov"),
        ("Dune Messiah Special Edition Herbert", "Dune", "Frank Herbert"),
        (f"{FULL_TITLE} Khorikov", "Unit Testing", "Ann Shore"),
        (FULL_TITLE, "Unit Testing", "Vladimir Khorikov"),
        (f"{FULL_TITLE} Khorikov", "Testing Principles", "Vladimir Khorikov"),
    ],
)
def test_another_book_with_a_shorter_title_is_still_refused(
    web, monkeypatch, asked, title, authors
):
    assert not ask(monkeypatch, asked, Work(title, authors, kind="book")).works


@pytest.mark.parametrize(
    "document_type, listed", [("research", True), (None, True), ("slides", False)]
)
def test_a_book_the_source_only_guesses_to_be_an_article_is_kept(
    web, monkeypatch, document_type, listed
):
    record = {
        "id": 3,
        "title": FULL_TITLE,
        "authors": [{"name": "Khorikov, Vladimir"}],
        "documentType": document_type,
    }
    monkeypatch.setattr(L, "_get_json", lambda url, **kwargs: {"results": [record]})
    found = lookup(f"{FULL_TITLE} Khorikov", kind="book", sources=["CORE"])
    assert [w.kind for w in found.works] == (["book"] if listed else [])


def test_a_row_kept_for_its_main_title_says_so(web, monkeypatch):
    row = Work("Clean Code", "Mariano Anaya", kind="book")
    (work,) = ask(monkeypatch, "Clean Code in Python Second Edition Anaya", row).works
    assert work.note == "listed under the first words of the title only"


def test_a_title_holding_the_authors_name_is_found(web, monkeypatch):
    row = Work("Gordon Ramsay", "Gordon Ramsay", kind="book")
    asked = "Gordon Ramsay Ultimate Cookery Course Recipes"
    assert ask(monkeypatch, asked, row).works


def test_a_guess_does_not_take_over_the_book_that_is_lent(web, monkeypatch):
    lent = Work("Unit Testing", "Vladimir Khorikov", kind="book", access="borrow")
    paper = Work(
        "Unit Testing",
        "Vladimir Khorikov",
        access="open",
        doi="10.1000/paper",
        kind_guessed=True,
    )
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [paper, lent])
    found = lookup("unit testing khorikov", kind="book", sources=["Test"])
    assert [(w.access, w.kind) for w in found.works] == [
        ("borrow", "book"),
        ("open", "book"),
    ]
    assert not found.is_clear


@pytest.mark.parametrize("asked", ["10.1000/dl", "deep learning lecun"])
def test_a_guess_is_not_believed_against_a_source_that_knows(web, monkeypatch, asked):
    known = Work("Deep learning", "Yann LeCun", doi="10.1000/dl")
    guess = replace(known, access="open", kind_guessed=True)
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [known, guess])
    assert not lookup(asked, kind="book", sources=["Test"]).works


def test_an_isbn_still_names_one_book(web, monkeypatch):
    isbn = "9781617296277"
    full = Work(
        FULL_TITLE, "Vladimir Khorikov", kind="book", isbns=(isbn,), sources=("Test",)
    )
    cut = Work("Unit Testing", "Vladimir Khorikov", kind="book")
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [full if q.isbn else cut])
    found = lookup(isbn, sources=["Test"])
    assert [w.title for w in found.works] == [FULL_TITLE]
    assert found.is_clear


@pytest.mark.parametrize("guess_access", ["open", "closed"])
def test_a_guessed_twin_of_a_book_leaves_one_row(web, monkeypatch, guess_access):
    book = Work(FULL_TITLE, "Vladimir Khorikov", kind="book", access="open")
    twin = replace(book, kind="article", access=guess_access, kind_guessed=True)
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [twin, book])
    found = lookup(f"{FULL_TITLE} Khorikov", kind="book", sources=["Test"])
    assert [(w.kind, w.kind_guessed) for w in found.works] == [("book", False)]
    assert found.is_clear


def test_a_guess_that_shares_a_doi_does_not_sink_the_open_row(web, monkeypatch):
    closed = Work("Tides", "Ann Shore", doi="10.1/b")
    known = Work("Tides", "Ann Shore", doi="10.1/a")
    copy = replace(known, access="open", kind_guessed=True)
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [closed, known, copy])
    works = lookup("tides shore", sources=["Test"]).works
    assert [(w.doi, w.access, w.kind_guessed) for w in works] == [
        ("10.1/a", "open", False),
        ("10.1/b", "closed", False),
    ]


def test_a_row_with_the_whole_title_carries_no_cut_title_note(web, monkeypatch):
    full = Work(FULL_TITLE, "Vladimir Khorikov", kind="book", isbns=("9781617296277",))
    cut = replace(full, title="Unit Testing")
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [full, cut])
    (work,) = lookup(f"{FULL_TITLE} Khorikov", sources=["Test"]).works
    assert work.title == FULL_TITLE and not work.note


def test_a_guessed_twin_with_the_only_file_is_kept(web, monkeypatch):
    book = Work(FULL_TITLE, "Vladimir Khorikov", kind="book", access="open")
    twin = replace(
        book,
        kind="article",
        kind_guessed=True,
        files=(FileLink("https://core.ac.uk/a.pdf", source="CORE"),),
    )
    monkeypatch.setitem(L.SOURCES, "Test", lambda q, limit: [book, twin])
    works = lookup(f"{FULL_TITLE} Khorikov", kind="book", sources=["Test"]).works
    assert [bool(w.files) for w in works] == [False, True]
