"""One search over the open sources of books and articles.

Type a title, an author, a DOI, an arXiv id or an ISBN; every source in
:data:`SOURCES` is asked at once, and what they answer is merged into one list
with one row per work::

    from citeget.openaccess import lookup

    found = lookup("pride and prejudice austen")
    for work in found.works:
        print(work.access, work.title, work.sources)

Each :class:`Work` says how it can be had (:data:`ACCESS_ORDER`):

- ``open``: a source that vets what it lists offers the file, freely.
- ``unverified``: an Internet Archive upload by a member of the public. Whatever
  licence it shows was typed by the uploader, so nothing downloads it unasked.
- ``borrow``: a library loan, not a download.
- ``closed``: the work is known, and no open copy of it was found.

When nothing is ``open``, :func:`where_else` gives pages to borrow or buy it.
Downloading is :mod:`citeget.delivery`'s job.

This module never contacts libgen or sci-hub: only the hosts of its sources.

A source is a function ``(Query, limit) -> list[Work]``: add one with
:func:`register_source`. One that fails or is rate limited never fails the
search; the reason is in :attr:`Found.problems`, so a short list is never
mistaken for a complete one.

Optional settings, all environment variables: ``UNPAYWALL_EMAIL`` (Unpaywall
refuses to answer without a contact address, so it is skipped when unset),
``OPENALEX_API_KEY``, ``SEMANTIC_SCHOLAR_API_KEY`` and ``CORE_API_KEY`` (higher
rate limits), ``CITEGET_DATA_DIR`` (where the Gutenberg catalogue and the last
search are kept).

>>> parse_query("https://doi.org/10.1371/journal.pone.0115069").doi
'10.1371/journal.pone.0115069'
>>> parse_query("978-0-262-03384-8").isbn
'9780262033848'
>>> parse_query("arXiv:1706.03762v5").arxiv_id
'1706.03762'
>>> asked = parse_query("origin of species darwin 1859")
>>> asked.text, asked.year
('origin of species darwin', '1859')
>>> parse_query("orwell 1984").text
'orwell 1984'
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from pathlib import Path
from urllib.parse import quote, quote_plus

from citeget import netguard
from citeget.names import candidate_surnames, split_author_chunks, surname_of
from citeget.rank import DEFAULT_DECOY_PATTERN, TITLE_STOPWORDS
from citeget.resolve import UNPAYWALL_EMAIL_ENV

__all__ = [
    "ACCESS_ORDER",
    "SOURCES",
    "FileLink",
    "Found",
    "IA_LIBRARY_COLLECTIONS",
    "Pointer",
    "Query",
    "Work",
    "load_last",
    "lookup",
    "merge_works",
    "parse_query",
    "register_source",
    "save_last",
    "where_else",
]

#: How a work can be had, best first.
ACCESS_ORDER = ("open", "unverified", "borrow", "closed")

#: Formats this module lists, best first for each kind.
FORMAT_ORDER = {"article": ("pdf", "epub"), "book": ("epub", "pdf", "djvu", "txt")}

DATA_DIR_ENV = "CITEGET_DATA_DIR"
DEFAULT_LIMIT = 10
DEFAULT_WORKERS = 4
#: Works asked of each source: their own order often puts the right one tenth.
PER_SOURCE = 25
#: Share of the words asked for that a result's title and authors must hold.
MIN_COVERAGE = 0.6
#: A PDF from a publisher or repository listed as a book is often only its front
#: matter or one chapter: under this many pages it is not taken for the book.
BOOK_MIN_PAGES = 80

_TIMEOUT = 20
_HEADERS = {"User-Agent": "citeget (open-access search)"}
_CATALOG_MAX_AGE = 7 * 24 * 3600


# ---------------------------------------------------------------------------
# What is asked, and what comes back
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Query:
    """What the user typed, read as an identifier or as words."""

    text: str = ""
    doi: str = ""
    isbn: str = ""
    arxiv_id: str = ""
    kind: str = ""  # "book", "article" or "" for both
    year: str = ""  # a year typed after the words: it orders results, never excludes

    @property
    def by_id(self) -> bool:
        return bool(self.doi or self.isbn or self.arxiv_id)


@dataclass(frozen=True)
class FileLink:
    """One downloadable file. ``item`` names an Internet Archive item to look inside."""

    url: str = ""
    format: str = "pdf"
    source: str = ""
    size: int = 0
    md5: str = ""
    item: str = ""
    min_pages: int = 0
    version: str = ""
    year: str = ""  # of this edition, when the source gives it


@dataclass(frozen=True)
class Work:
    """One book or article, with every open file the sources gave for it."""

    title: str
    authors: str = ""
    year: str = ""
    kind: str = "article"
    access: str = "closed"
    doi: str = ""
    arxiv_id: str = ""
    isbns: tuple = ()
    files: tuple = ()
    sources: tuple = ()
    license: str = ""
    page: str = ""  # the page a person can open
    open_pages: tuple = ()  # pages of its open copies, where a file may be linked
    note: str = ""
    borrow_page: str = ""  # where the Internet Archive lends it
    kind_guessed: bool = False  # the source does not say: never filtered out by kind


@dataclass(frozen=True)
class Pointer:
    """A page where a work that is not open can be borrowed or bought."""

    how: str  # "borrow" or "buy"
    where: str
    url: str


@dataclass
class Found:
    """The answer to one search."""

    query: Query
    works: list = field(default_factory=list)
    problems: dict = field(default_factory=dict)  # source -> why it did not answer

    @property
    def is_clear(self) -> bool:
        """Whether the first work is plainly the one meant, and no other is as good."""
        if not self.works:
            return False
        scores = [_match(self.query, w) for w in self.works[:2]]
        if self.query.by_id:
            return not self.query.isbn or len(self.works) == 1
        return scores[0] > 0.95 and (len(scores) == 1 or scores[1] < scores[0])


class SourceError(RuntimeError):
    """A source did not answer; the message is safe to show (no URL, no key)."""


_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)
_ARXIV = re.compile(
    r"(?:arxiv[:.]\s*|arxiv\.org/(?:abs|pdf)/)?(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?(?:\.pdf)?",
    re.I,
)
_ARXIV_DOI = re.compile(r"10\.48550/arxiv\.(.+)", re.I)


def _isbn13(text: str) -> str:
    """*text* as an ISBN-13 if it is a valid ISBN, else ``""``.

    >>> _isbn13("0-262-03384-4"), _isbn13("9780262033849"), _isbn13("1234567890")
    ('9780262033848', '', '')
    """
    raw = re.sub(
        r"[\s-]", "", re.sub(r"^\s*isbn[:\s-]*(1[03][:\s])?", "", text, flags=re.I)
    ).upper()

    def check(first12: str) -> str:
        total = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(first12))
        return first12 + str(-total % 10)

    if re.fullmatch(r"97[89]\d{10}", raw):
        return raw if check(raw[:12]) == raw else ""
    if re.fullmatch(r"\d{9}[\dX]", raw):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(raw))
        return check("978" + raw[:9]) if total % 11 == 0 else ""
    return ""


def _split_doi(doi: str) -> tuple[str, str]:
    """``(doi, arxiv id)``: an arXiv DOI is the arXiv id by another name.

    >>> _split_doi("https://doi.org/10.48550/arXiv.1706.03762")
    ('', '1706.03762')
    """
    match = _DOI.search(doi or "")
    if not match:
        return "", ""
    found = match.group(0).rstrip(".,;)").lower()
    arxiv = _ARXIV_DOI.fullmatch(found)
    return ("", arxiv.group(1)) if arxiv else (found, "")


def parse_query(text: str, *, kind: str = "") -> Query:
    """Read *text* as a DOI, an arXiv id or an ISBN, else as words."""
    text = " ".join(text.split())
    if kind not in ("", "book", "article"):
        raise ValueError(f"kind must be 'book', 'article' or empty, not {kind!r}")
    if not text:
        raise ValueError("nothing to search for")
    doi, arxiv_id = _split_doi(text)
    isbn = "" if doi or arxiv_id else _isbn13(text)
    if not (doi or arxiv_id or isbn):
        match = _ARXIV.fullmatch(re.sub(r"^https?://(www\.)?", "", text))
        arxiv_id = match.group(1) if match else ""
    year = ""
    if not (doi or arxiv_id or isbn):
        # "origin of species darwin 1859": sources would look for a title with 1859
        # in it. Not with fewer words before it, where it is likely the title's own.
        match = re.fullmatch(r"((?:\S+\s+){2,}\S+)\s+\(?(1[4-9]\d\d|20\d\d)\)?", text)
        if match and len(_words(match.group(1))) >= 2:  # not "the road to 1945"
            text, year = match.groups()
    return Query(text=text, doi=doi, arxiv_id=arxiv_id, isbn=isbn, kind=kind, year=year)


# ---------------------------------------------------------------------------
# Talking to a source
# ---------------------------------------------------------------------------


def _get(url: str, *, params=None, headers=None, missing_ok: bool = False):
    """A guarded GET; every failure is a :class:`SourceError` that names no URL."""
    try:
        resp = netguard.get(
            url,
            params=params,
            headers={**_HEADERS, **(headers or {})},
            timeout=_TIMEOUT,
        )
    except Exception as exc:
        raise SourceError(f"no answer ({type(exc).__name__})") from None
    if missing_ok and resp.status_code == 404:
        return None
    if resp.status_code == 429:
        raise SourceError("rate limited, try again in a minute")
    if resp.status_code != 200:
        raise SourceError(f"HTTP {resp.status_code}")
    return resp


def _get_json(url: str, **kwargs):
    resp = _get(url, **kwargs)
    if resp is None:
        return None
    try:
        return resp.json()
    except ValueError:
        raise SourceError("answered with something that is not JSON") from None


def _keyed(env_var: str, header: str, prefix: str = "") -> dict:
    key = os.environ.get(env_var, "").strip()
    return {header: prefix + key} if key else {}


def _as_list(value) -> list:
    if value in (None, ""):
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def _dicts(value) -> list:
    """The records in *value*: one odd entry must not lose the others."""
    return [x for x in _as_list(value) if isinstance(x, dict)]


def _is_set(flag) -> bool:
    """Whether a flag of an Internet Archive record says true, however it is written."""
    return any(str(v).strip().lower() == "true" for v in _as_list(flag))


def _join(names: Iterable) -> str:
    return "; ".join(str(n).strip() for n in names if n)


def _https(url) -> str:
    """*url* if it is a web address (sources are other people's data), else ``""``."""
    return url if isinstance(url, str) and re.match(r"https?://\S+$", url) else ""


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

#: OpenAlex's ids for the two open-book directories.
_DOAB_OAPEN = "S4306400539|S4306402535"
_OPENALEX = "https://api.openalex.org/works"
_OPENALEX_FIELDS = "id,doi,display_name,publication_year,type,authorships,locations"
_BOOK_TYPES = {"book", "monograph", "edited-book", "reference-book"}


def _openalex_work(w: dict, *, source: str) -> Work:
    kind = "book" if w.get("type") in _BOOK_TYPES else "article"
    doi, arxiv_id = _split_doi(w.get("doi") or "")
    files, pages, license_ = [], [], ""
    for loc in _dicts(w.get("locations")):
        if not loc.get("is_oa"):
            continue
        license_ = license_ or loc.get("license") or ""
        pages.append(_https(loc.get("landing_page_url")))
        url = _https(loc.get("pdf_url"))
        if url:
            host = (loc.get("source") or {}).get("display_name") or source
            files.append(
                FileLink(
                    url,
                    source=host,
                    min_pages=BOOK_MIN_PAGES if kind == "book" else 0,
                    version=loc.get("version") or "",
                )
            )
    # (repositories before publishers, which often refuse a program)
    pages = sorted(filter(None, dict.fromkeys(pages)), key=lambda u: "//doi.org/" in u)
    return Work(
        title=re.sub(r"<[^>]+>", "", w.get("display_name") or ""),
        authors=_join(
            (a.get("author") or {}).get("display_name")
            for a in _dicts(w.get("authorships"))
        ),
        year=str(w.get("publication_year") or ""),
        kind=kind,
        access="open" if files or pages else "closed",
        doi=doi,
        arxiv_id=arxiv_id,
        files=tuple(files),
        sources=(source,),
        license=license_,
        page=_https(w.get("doi")) or (pages[0] if pages else ""),
        open_pages=tuple(pages),
    )


def _named(query: Query, work: Work) -> Work:
    """*work* under the identifier it was looked up by: a source may answer an arXiv
    id with the record of the published version, which names only its own DOI."""
    if query.doi:
        return replace(work, doi=query.doi)
    return replace(work, arxiv_id=query.arxiv_id) if query.arxiv_id else work


def _openalex_params(**params) -> dict:
    key = os.environ.get("OPENALEX_API_KEY", "").strip()
    return {"select": _OPENALEX_FIELDS, **params, **({"api_key": key} if key else {})}


def openalex(query: Query, limit: int) -> list[Work]:
    """OpenAlex: articles and books, with the open copies it knows (Unpaywall's data)."""
    doi = query.doi or (f"10.48550/arxiv.{query.arxiv_id}" if query.arxiv_id else "")
    if doi:
        w = _get_json(
            f"{_OPENALEX}/doi:{quote(doi, safe='/')}",
            params=_openalex_params(),
            missing_ok=True,
        )
        return [_named(query, _openalex_work(w, source="OpenAlex"))] if w else []
    if query.isbn:
        return []  # OpenAlex cannot be asked by ISBN; lookup() asks again by title
    params = _openalex_params(search=query.text, per_page=limit)
    if query.kind:
        params["filter"] = "type:book" if query.kind == "book" else "type:!book"
    body = _get_json(_OPENALEX, params=params)
    return [_openalex_work(w, source="OpenAlex") for w in _dicts(body.get("results"))]


def doab_oapen(query: Query, limit: int) -> list[Work]:
    """Open books listed by DOAB and OAPEN, asked through OpenAlex, which indexes both.

    Their own search interface admits only known addresses.
    """
    if query.by_id or query.kind == "article":
        return []
    body = _get_json(
        _OPENALEX,
        params=_openalex_params(
            search=query.text,
            per_page=limit,
            filter=f"locations.source.id:{_DOAB_OAPEN},type:book",
        ),
    )
    return [_openalex_work(w, source="DOAB/OAPEN") for w in _dicts(body.get("results"))]


def unpaywall(query: Query, limit: int) -> list[Work]:
    """Unpaywall: every open copy of one DOI. Needs a contact address to answer."""
    email = os.environ.get(UNPAYWALL_EMAIL_ENV, "").strip()
    if not query.doi:
        return []
    if not email:
        raise SourceError(
            f"not asked: it needs a contact address in ${UNPAYWALL_EMAIL_ENV}"
        )
    w = _get_json(
        f"https://api.unpaywall.org/v2/{quote(query.doi, safe='/')}",
        params={"email": email},
        missing_ok=True,
    )
    if not w:
        return []
    locations = _dicts(w.get("oa_locations"))
    kind = "book" if w.get("genre") in _BOOK_TYPES else "article"
    files = [
        FileLink(
            _https(loc.get("url_for_pdf")),
            source=loc.get("repository_institution") or "publisher",
            min_pages=BOOK_MIN_PAGES if kind == "book" else 0,
            version=loc.get("version") or "",
        )
        for loc in locations
        if _https(loc.get("url_for_pdf"))
    ]
    return [
        Work(
            title=w.get("title") or "",
            authors=_join(
                a.get("raw_author_name")
                or _join([a.get("given"), a.get("family")]).replace(";", "")
                for a in _dicts(w.get("z_authors"))
            ),
            year=str(w.get("year") or ""),
            kind=kind,
            access="open" if locations else "closed",
            doi=query.doi,
            files=tuple(files),
            sources=("Unpaywall",),
            license=next((x["license"] for x in locations if x.get("license")), ""),
            page=f"https://doi.org/{query.doi}",
        )
    ]


def arxiv(query: Query, limit: int) -> list[Work]:
    """arXiv's own search interface."""
    from xml.etree import ElementTree as ET

    if query.kind == "book" or (query.by_id and not query.arxiv_id):
        return []
    if query.arxiv_id:
        params = {"id_list": query.arxiv_id}
    else:
        words = sorted(_words(query.text), key=len, reverse=True)[:8]
        if not words:
            return []
        params = {
            "search_query": " AND ".join(f"all:{w}" for w in words),
            "max_results": limit,
        }
    text = _get("https://export.arxiv.org/api/query", params=params).text
    if "<!DOCTYPE" in text[:500]:
        raise SourceError("answered with something that is not a feed")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise SourceError("answered with something that is not a feed") from None
    atom, ns = "{http://www.w3.org/2005/Atom}", "{http://arxiv.org/schemas/atom}"
    works = []
    for entry in root.findall(f"{atom}entry"):
        match = re.search(
            r"arxiv\.org/abs/(.+?)(?:v\d+)?$", entry.findtext(f"{atom}id") or ""
        )
        if not match:
            continue
        works.append(
            Work(
                title=" ".join((entry.findtext(f"{atom}title") or "").split()),
                authors=_join(
                    a.findtext(f"{atom}name") for a in entry.findall(f"{atom}author")
                ),
                year=(entry.findtext(f"{atom}published") or "")[:4],
                access="open",
                doi=_split_doi(entry.findtext(f"{ns}doi") or "")[0],
                arxiv_id=match.group(1),
                files=(
                    FileLink(f"https://arxiv.org/pdf/{match.group(1)}", source="arXiv"),
                ),
                sources=("arXiv",),
                page=f"https://arxiv.org/abs/{match.group(1)}",
            )
        )
    return works


def semantic_scholar(query: Query, limit: int) -> list[Work]:
    """Semantic Scholar. Without a key it is often rate limited."""
    if query.kind == "book" or query.isbn:
        return []
    base = "https://api.semanticscholar.org/graph/v1/paper"
    wanted = "title,year,authors,externalIds,openAccessPdf,url"
    headers = _keyed("SEMANTIC_SCHOLAR_API_KEY", "x-api-key")
    if query.by_id:
        paper_id = f"DOI:{query.doi}" if query.doi else f"ARXIV:{query.arxiv_id}"
        paper = _get_json(
            f"{base}/{quote(paper_id, safe=':/')}",
            params={"fields": wanted},
            headers=headers,
            missing_ok=True,
        )
        papers = [paper] if paper else []
    else:
        params = {"query": query.text, "limit": limit, "fields": wanted}
        papers = (
            _get_json(f"{base}/search", params=params, headers=headers).get("data")
            or []
        )
    works = []
    for p in papers:
        ids = p.get("externalIds") or {}
        doi, arxiv_id = _split_doi(ids.get("DOI") or "")
        url = _https((p.get("openAccessPdf") or {}).get("url"))
        works.append(
            Work(
                title=p.get("title") or "",
                authors=_join(a.get("name") for a in _dicts(p.get("authors"))),
                year=str(p.get("year") or ""),
                access="open" if url else "closed",
                doi=doi,
                arxiv_id=arxiv_id or ids.get("ArXiv") or "",
                files=(FileLink(url, source="Semantic Scholar"),) if url else (),
                sources=("Semantic Scholar",),
                page=_https(p.get("url")),
            )
        )
    return [_named(query, w) for w in works]


def core(query: Query, limit: int) -> list[Work]:
    """CORE: copies held by university repositories, as pages to open.

    Its download host answers programs with a browser check, so no file is listed.
    """
    if query.isbn:
        return []
    if query.doi:
        q = f'doi:"{query.doi}"'
    elif query.arxiv_id:
        q = f'arxivId:"{query.arxiv_id}"'
    else:
        q = " AND ".join(sorted(_words(query.text)))
    body = _get_json(
        "https://api.core.ac.uk/v3/search/works",
        params={"q": q, "limit": limit},
        headers=_keyed("CORE_API_KEY", "Authorization", "Bearer "),
    )
    works = []
    for w in _dicts(body.get("results")):
        doi, arxiv_id = _split_doi(w.get("doi") or "")
        url = _https(w.get("downloadUrl"))
        document_type = str(w.get("documentType") or "").lower()
        works.append(
            Work(
                title=w.get("title") or "",
                authors=_join(a.get("name") for a in _dicts(w.get("authors"))),
                year=str(w.get("yearPublished") or ""),
                kind="book" if "book" in document_type else "article",
                # CORE calls published books "research" or "unknown" too
                kind_guessed=document_type in ("", "research", "unknown"),
                access="open" if url else "closed",
                doi=doi,
                arxiv_id=arxiv_id or w.get("arxivId") or "",
                open_pages=(url,) if url else (),
                sources=("CORE",),
                page=f"https://core.ac.uk/works/{w['id']}" if w.get("id") else "",
            )
        )
    return works


def _data_dir() -> Path:
    return Path(os.environ.get(DATA_DIR_ENV) or "~/.local/share/citeget").expanduser()


def _write_atomically(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _gutenberg_catalog() -> str:
    """The catalogue file Project Gutenberg publishes for programs, kept for a week."""
    path = _data_dir() / "catalogs" / "pg_catalog.csv.gz"
    if not path.exists() or time.time() - path.stat().st_mtime > _CATALOG_MAX_AGE:
        try:
            body = _get(
                "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"
            ).content
            gzip.decompress(body)
            _write_atomically(path, body)
        except (SourceError, OSError, EOFError):
            if not path.exists():
                raise SourceError("its catalogue could not be fetched") from None
    return gzip.decompress(path.read_bytes()).decode("utf-8")


def gutenberg(query: Query, limit: int) -> list[Work]:
    """Project Gutenberg, searched in its own catalogue file (its site asks this of programs)."""
    if query.by_id or query.kind == "article":
        return []
    wanted = _words(query.text)
    if not wanted:
        return []
    works = []
    for row in csv.DictReader(io.StringIO(_gutenberg_catalog())):
        if row["Type"] != "Text":
            continue
        # (cheap test first: the catalogue has some 80,000 rows)
        if not wanted <= _words(row["Title"] + " " + row["Authors"]):
            continue
        number = row["Text#"]
        people = [
            re.sub(
                r",?\s*\d{1,4}\??(?: BCE)?-(?:\d{1,4}\??)?(?: BCE)?|\s*\[[^\]]*\]",
                "",
                a,
            )
            for a in row["Authors"].split(";")
            if not re.search(r"\[(?!Author)[^\]]*\]", a)
        ]
        works.append(
            Work(
                title=" ".join(row["Title"].split()),
                authors=_join(people),
                kind="book",
                access="open",
                files=(
                    FileLink(
                        f"https://www.gutenberg.org/ebooks/{number}.epub3.images",
                        format="epub",
                        source=f"Project Gutenberg {number}",
                    ),
                ),
                sources=("Project Gutenberg",),
                license="public domain in the USA",
                page=f"https://www.gutenberg.org/ebooks/{number}",
            )
        )
    # (stable: the catalogue is in order of number, and the low ones are the classics)
    works.sort(key=lambda w: -_match(query, w))
    return works[:limit]


_SE_DESCRIPTION = re.compile(r"Standard Ebooks edition of (.+), by (.+?)\.?$")


def standard_ebooks(query: Query, limit: int) -> list[Work]:
    """Standard Ebooks, found through its public book repositories on GitHub.

    Its own catalogue feed is for its paying members, and its download addresses
    answer a program with a web page, so the book's page is given, to open by hand.
    """
    if query.by_id or query.kind == "article":
        return []
    body = _get_json(
        "https://api.github.com/search/repositories",
        params={"q": f"org:standardebooks {query.text[:200]}", "per_page": limit},
        headers={"Accept": "application/vnd.github+json"},
    )
    works = []
    for repo in _dicts(body.get("items")):
        match = _SE_DESCRIPTION.search(repo.get("description") or "")
        name = repo.get("name") or ""
        if not match or not re.fullmatch(r"[a-z0-9-]+(?:_[a-z0-9-]+)+", name):
            continue
        page = "https://standardebooks.org/ebooks/" + name.replace("_", "/")
        works.append(
            Work(
                title=match.group(1),
                authors=match.group(2).replace(" and ", "; "),
                kind="book",
                access="open",
                open_pages=(page,),
                sources=("Standard Ebooks",),
                license="public domain (CC0)",
                page=page,
            )
        )
    return works


#: Internet Archive collections filled by libraries and by Project Gutenberg. Anyone
#: can upload to the rest, and type any year, title or licence there.
IA_LIBRARY_COLLECTIONS = frozenset(
    "americana biodiversity blc bostonpubliclibrary cdl cornell europeanlibraries "
    "fedlink getty gutenberg harvard_university internetarchivebooks "
    "library_of_congress medicalheritagelibrary nationallibraryofscotland "
    "newyorkpubliclibrary princeton smithsonian toronto unclibraries "
    "university_of_illinois_urbana-champaign wellcomelibrary yale_university".split()
)
#: US copyright on a published work ends after this many calendar years.
_US_TERM = 95


#: Licence addresses that let anyone have the file. The field also holds statements
#: of the opposite, such as rightsstatements.org's "In Copyright".
_FREE_LICENSE = re.compile(
    r"https?://(?:www\.)?(?:creativecommons\.org/(?:licenses|publicdomain)/"
    r"|rightsstatements\.org/(?:vocab|page)/(?:NoC-US|NKC)/|gutenberg\.org/)",
    re.I,
)


#: The same for the copyright field, which is free text: whatever else it says
#: ("In copyright", "Copyrighted"...) does not make an item open.
_FREE_STATUS = re.compile(
    r"\s*(?:not[ _-]in[ _-]copyright|out of copyright|(?:in the )?public[ _-]domain"
    r"|no[ _-]known[ _-]copyright"
    r"|the library of congress is unaware of any (?:possible )?copyright)",
    re.I,
)


def _ia_access(doc: dict) -> tuple[str, str]:
    """``(access, why)`` for an Internet Archive item, from what its record says.

    The two mistakes do not cost the same. Calling an infringing upload ``open``
    downloads it without a word; calling a free book ``unverified`` costs one flag.
    So a licence typed by an uploader never makes an item open (recent textbooks
    are there marked "public domain"): a library must hold it, and its age, its
    rights field or its licence must say it is free.

    >>> _ia_access({"collection": ["folkscanomy"], "year": 2022,
    ...     "licenseurl": "https://creativecommons.org/publicdomain/mark/1.0/"})[0]
    'unverified'
    >>> _ia_access({"collection": ["americana"], "year": 1890})[0]
    'open'
    >>> _ia_access({"collection": ["americana"], "year": 2015,
    ...     "licenseurl": "http://rightsstatements.org/vocab/InC/1.0/"})[0]
    'unverified'
    >>> _ia_access({"collection": ["inlibrary"], "access-restricted-item": "true"})[0]
    'borrow'
    """
    collections = {str(c).lower() for c in _as_list(doc.get("collection"))}
    if _is_set(doc.get("access-restricted-item")):
        if "inlibrary" in collections:
            return "borrow", "loan only: borrow it on archive.org with a free account"
        return "closed", "on archive.org only for readers with print disabilities"
    if not collections & IA_LIBRARY_COLLECTIONS:
        return "unverified", "uploaded by a member of the public; rights not checked"
    # What speaks against it comes first: a reprint often carries the original year.
    licenses = [str(u) for u in _as_list(doc.get("licenseurl"))]
    if not all(map(_FREE_LICENSE.match, licenses)):
        return "unverified", "its licence field does not say that it is free"
    status = [str(s) for s in _as_list(doc.get("possible-copyright-status"))]
    if not all(map(_FREE_STATUS.match, status)):
        return "unverified", "its copyright field does not say that it is free"
    year = re.match(r"\d{4}", str(doc.get("year") or ""))
    if year and int(year.group(0)) < date.today().year - _US_TERM:
        return "open", "public domain in the USA by age"
    if status:
        return "open", "marked not in copyright by the library"
    if "gutenberg" in collections:
        return "open", "public domain in the USA"
    if licenses:
        return "open", licenses[0]
    return "unverified", "the item does not say that it is free"


def internet_archive(query: Query, limit: int) -> list[Work]:
    """Internet Archive texts: open items, loans, and public uploads told apart."""
    if query.kind == "article" or query.doi or query.arxiv_id:
        return []
    if query.isbn:
        q = f"isbn:{query.isbn}"
    else:
        words = sorted(_words(query.text))
        if not words:
            return []
        q = " AND ".join(f"(title:({w}) OR creator:({w}))" for w in words)
    body = _get_json(
        "https://archive.org/advancedsearch.php",
        params={
            "q": f"{q} AND mediatype:texts",
            "fl[]": [
                "identifier",
                "title",
                "creator",
                "year",
                "licenseurl",
                "collection",
                "access-restricted-item",
                "possible-copyright-status",
                "isbn",
            ],
            "sort[]": "downloads desc",
            "rows": limit,
            "output": "json",
        },
    )
    works = []
    for doc in _dicts((body.get("response") or {}).get("docs")):
        item = str(doc.get("identifier") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", item):
            continue
        access, why = _ia_access(doc)
        downloadable = access in ("open", "unverified")
        works.append(
            Work(
                title=" ".join(str(t) for t in _as_list(doc.get("title"))[:1]),
                authors=_join(
                    re.sub(r",?\s*\d{4}-(\d{4})?\.?$", "", str(c))
                    for c in _as_list(doc.get("creator"))
                ),
                year=str(doc.get("year") or ""),
                kind="book",
                access=access,
                isbns=tuple(
                    filter(None, map(_isbn13, map(str, _as_list(doc.get("isbn")))))
                ),
                files=(
                    FileLink(
                        format="",
                        source=f"Internet Archive {item}",
                        item=item,
                        year=str(doc.get("year") or ""),
                    ),
                )
                if downloadable
                else (),
                sources=("Internet Archive",),
                license=why if access == "open" else "",
                page=f"https://archive.org/details/{item}",
                note="" if access == "open" else why,
                borrow_page=f"https://archive.org/details/{item}"
                if access == "borrow"
                else "",
            )
        )
    return works


def open_library(query: Query, limit: int) -> list[Work]:
    """Open Library: what a book is, and whether the Internet Archive lends it."""
    if query.kind == "article" or query.doi or query.arxiv_id:
        return []
    body = _get_json(
        "https://openlibrary.org/search.json",
        params={
            "q": f"isbn:{query.isbn}" if query.isbn else query.text,
            "fields": "key,title,author_name,first_publish_year,ebook_access,isbn",
            "limit": min(limit, 5),
        },
    )
    notes = {
        "borrowable": "loan only: borrow it on Open Library with a free account",
        "printdisabled": "on Open Library only for readers with print disabilities",
    }
    works = []
    for doc in _dicts(body.get("docs")):
        lent = doc.get("ebook_access") or ""
        works.append(
            Work(
                title=doc.get("title") or "",
                authors=_join(_as_list(doc.get("author_name"))[:4]),
                year=str(doc.get("first_publish_year") or ""),
                kind="book",
                access="borrow" if lent == "borrowable" else "closed",
                # (a work lists the ISBNs of all its editions: keep the one asked for)
                isbns=(query.isbn,) if query.isbn else (),
                sources=("Open Library",),
                page=f"https://openlibrary.org{doc.get('key', '')}",
                note=notes.get(lent, ""),
                borrow_page=f"https://openlibrary.org{doc.get('key', '')}"
                if lent == "borrowable"
                else "",
            )
        )
    return works


Source = Callable[[Query, int], "list[Work]"]

#: Every source asked by default, by name.
SOURCES: dict[str, Source] = {
    "OpenAlex": openalex,
    "Unpaywall": unpaywall,
    "arXiv": arxiv,
    "Semantic Scholar": semantic_scholar,
    "CORE": core,
    "DOAB/OAPEN": doab_oapen,
    "Project Gutenberg": gutenberg,
    "Standard Ebooks": standard_ebooks,
    "Internet Archive": internet_archive,
    "Open Library": open_library,
}


def register_source(name: str, source: Source) -> None:
    """Add a source, or replace the one of that name."""
    SOURCES[name] = source


# ---------------------------------------------------------------------------
# Merging and ranking
# ---------------------------------------------------------------------------


_LETTERS = str.maketrans(
    {"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i"}
)


def _fold(text: str) -> str:
    """*text* without case, accents and punctuation; letters of every script stay.

    >>> _fold("Émile, Søren & ʻAnolani: «Война и мир» C语言")
    'emile soren anolani воина и мир c语言'
    """
    text = unicodedata.normalize("NFKD", (text or "").casefold()).translate(_LETTERS)
    text = "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Lm"))
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


def _words(text: str) -> set:
    """The words of *text* that say something, folded; in any script."""
    words = set(_fold(text).split())
    return {w for w in words if w not in TITLE_STOPWORDS} or words


def _people(authors: str) -> dict:
    """Surname (its last word) -> initials of the given names that go with it."""
    people: dict = {}
    for chunk in split_author_chunks(authors or ""):
        surname = _fold(surname_of(chunk)).split()
        if surname:
            given = set(_fold(chunk).split()) - set(surname)
            initials = {w[0] for w in given if w[0].isalpha()}
            people.setdefault(surname[-1], set()).update(initials)
    return people


def _surnames(authors: str) -> set:
    """Surnames in *authors*, folded, for either order of the names."""
    if not authors:
        return set()
    return {_fold(n) for n in candidate_surnames(authors)} - {""} | set(
        _people(authors)
    )


def _share_an_author(a: str, b: str) -> bool:
    """Whether two author lists have a person in common: Jane Smith is not Kim Smith.

    >>> _share_an_author("Austen, Jane", "J. Austen"), _share_an_author("Jane Smith", "Kim Smith")
    (True, False)
    """
    if not _surnames(a) & _surnames(b):
        return False
    in_a, in_b = _people(a), _people(b)
    common = in_a.keys() & in_b.keys()
    return not common or any(
        not in_a[s] or not in_b[s] or in_a[s] & in_b[s] for s in common
    )


def _match(query: Query, work: Work) -> float:
    """How well *work* answers the words asked for, 0 to 1.

    Mostly how many of the words it holds, then how little else is in its title,
    so that a book about a book comes after the book.
    """
    if query.by_id:
        return 1.0
    wanted, title = _words(query.text), _words(work.title)
    if not wanted or not title:
        return 0.0
    covered = len(wanted & (title | _words(work.authors))) / len(wanted)
    exact = len(title & wanted) / len(title)
    main = _words(re.split(r":| [-–—] ", work.title, maxsplit=1)[0])
    if main and main != title:  # people leave subtitles out; that costs a little only
        exact = max(exact, 0.95 * len(main & wanted) / len(main))
    decoy = DEFAULT_DECOY_PATTERN.search(
        work.title
    ) and not DEFAULT_DECOY_PATTERN.search(query.text)
    return 0.6 * covered + 0.4 * exact - (0.3 if decoy else 0.0)


def _coverage(query: Query, work: Work) -> float:
    if query.by_id:
        return 1.0
    wanted = _words(query.text)
    return len(wanted & (_words(work.title) | _words(work.authors))) / max(
        1, len(wanted)
    )


def _is_main_title_of(query: Query, work: Work) -> bool:
    """Whether *work* is listed under the start of the title asked for, by an author
    also named. One word is not enough: "Dune" is not "Dune Messiah". Two can still
    be another book by that author, so such a row says so in its ``note``.

    >>> cut = Work("Unit Testing", "Vladimir Khorikov", kind="book")
    >>> _is_main_title_of(parse_query("unit testing principles khorikov"), cut)
    True
    """

    def sequence(text: str) -> list:
        return [w for w in _fold(text).split() if w not in TITLE_STOPWORDS]

    wanted, title = sequence(query.text), sequence(work.title)
    if (
        work.kind != "book"
        or len(title) < 2
        or not _surnames(work.authors) & set(wanted)
    ):
        return False
    names = set(sequence(work.authors))  # a title may hold one of them, too
    without_names = [w for w in wanted if w not in names]
    return title in (wanted[: len(title)], without_names[: len(title)])


_CUT_TITLE_NOTE = "listed under the first words of the title only"


def _is_known_already(row: Work, asked_kind: str, rows: list) -> bool:
    """Whether the guessed *row* only repeats a row of *asked_kind*, no more open."""
    return row.kind_guessed and any(
        not other.kind_guessed
        and other.kind == asked_kind
        and ACCESS_ORDER.index(other.access) <= ACCESS_ORDER.index(row.access)
        and (other.files or not row.files)  # never drop the only direct file
        and _same_work(replace(row, kind=other.kind), other)
        for other in rows
    )


def _guess_contradicted(row: Work, asked_kind: str, rows: list) -> bool:
    """Whether a source that knows says the work of *row* is not of *asked_kind*."""
    return any(
        not other.kind_guessed
        and other.kind != asked_kind
        and _same_work(replace(row, kind=other.kind), other)
        for other in rows
    )


#: DOIs given by preprint servers: the published version of the same work has another.
_PREPRINT_DOI = re.compile(
    r"10\.(?:1101|2139|20944|21203|26434|31219|31222|31223|31224|31228|31229|31234"
    r"|31235|31730|35542|36227|48550)/"
)


def _is_asked_for(query: Query, work: Work) -> bool:
    """For a DOI or an arXiv id: whether *work* has exactly that one."""
    if query.doi:
        return work.doi.lower() == query.doi.lower()
    if query.arxiv_id:
        return re.sub(r"v\d+$", "", work.arxiv_id.lower()) == query.arxiv_id.lower()
    return True


def _same_work(a: Work, b: Work) -> bool:
    """Whether two rows are one work: a shared identifier, or same title and an author."""
    if a.kind == b.kind == "article":
        if a.doi and a.doi == b.doi or a.arxiv_id and a.arxiv_id == b.arxiv_id:
            return True
    elif a.doi and a.doi == b.doi:
        return True
    if set(a.isbns) & set(b.isbns):
        return True
    if a.kind != b.kind or _words(a.title) != _words(b.title):
        return False
    if (
        a.kind == "article"  # (a book often has a DOI per publisher and library)
        and a.doi
        and b.doi
        and a.doi != b.doi
        and not (_PREPRINT_DOI.match(a.doi) or _PREPRINT_DOI.match(b.doi))
    ):
        return False  # two "Editorial"s by one person are two works
    if a.arxiv_id and b.arxiv_id and a.arxiv_id != b.arxiv_id:
        return False
    return _share_an_author(a.authors, b.authors)


def _file_rank(work_kind: str) -> Callable[[FileLink], tuple]:
    order = FORMAT_ORDER[work_kind]
    versions = ("publishedVersion", "", "acceptedVersion", "submittedVersion")

    def rank(link: FileLink) -> tuple:
        fmt = order.index(link.format) if link.format in order else len(order)
        version = versions.index(link.version) if link.version in versions else 1
        return fmt, version

    return rank


def _merge_two(a: Work, b: Work) -> Work:
    """*a* completed by *b*. Only files as open as the row itself are kept on it."""
    best, other = sorted((a, b), key=lambda w: ACCESS_ORDER.index(w.access))
    if best.kind_guessed and not other.kind_guessed:
        best = replace(best, kind=other.kind, kind_guessed=False)
    files = list(best.files)
    if other.access == best.access:
        files += [
            f
            for f in other.files
            if (f.url, f.item) not in {(g.url, g.item) for g in files}
        ]
    return replace(
        best,
        authors=best.authors or other.authors,
        year=min(filter(None, (a.year, b.year)), default=""),
        # (the published one: a preprint's would go on to match other works)
        doi=min(
            filter(None, (a.doi, b.doi)),
            key=lambda d: bool(_PREPRINT_DOI.match(d)),
            default="",
        ),
        arxiv_id=a.arxiv_id or b.arxiv_id,
        isbns=tuple(dict.fromkeys(a.isbns + b.isbns)),
        files=tuple(sorted(files, key=_file_rank(best.kind))),
        sources=tuple(dict.fromkeys(a.sources + b.sources)),
        open_pages=tuple(
            dict.fromkeys(
                best.open_pages
                + (other.open_pages if other.access == best.access else ())
            )
        ),
        license=best.license or (other.license if other.access == best.access else ""),
        page=best.page or other.page,
        note=best.note or (other.note if other.access == best.access else ""),
        borrow_page=best.borrow_page or other.borrow_page,
    )


def merge_works(works: Iterable[Work]) -> list[Work]:
    """One row per work, in the order first seen.

    A public upload never lends its files to an ``open`` row, so choosing an open
    work can never download an unverified file.

    >>> a = Work("Dubliners", "Joyce, James", kind="book", access="open", sources=("A",))
    >>> b = Work("Dubliners", "James Joyce", kind="book", access="borrow", sources=("B",))
    >>> [(w.access, w.sources) for w in merge_works([a, b])]
    [('open', ('A', 'B'))]
    """
    merged: list[Work] = []
    for work in works:
        while True:  # a row can join two rows that did not match each other
            twin = next((i for i, m in enumerate(merged) if _same_work(m, work)), None)
            if twin is None:
                break
            work = _merge_two(merged.pop(twin), work)
        merged.append(work)
    return merged


# ---------------------------------------------------------------------------
# The search
# ---------------------------------------------------------------------------


def _is_sound(row) -> bool:
    """Whether *row* is a :class:`Work` that the rest of the module can handle."""
    texts = "title authors year kind access doi arxiv_id license page note borrow_page"
    return (
        isinstance(row, Work)
        and all(isinstance(getattr(row, name), str) for name in texts.split())
        and bool(row.title)
        and row.access in ACCESS_ORDER
        and row.kind in FORMAT_ORDER
        and all(
            isinstance(getattr(row, name), tuple)
            for name in ("isbns", "files", "sources", "open_pages")
        )
        and all(isinstance(f, FileLink) for f in row.files)
    )


def _ask_all(query: Query, sources: dict, *, limit: int, workers: int):
    """``(works, problems)`` from every source, in the order of *sources*."""

    def ask(item):
        name, source = item
        try:
            rows = [row for row in source(query, limit) or [] if _is_sound(row)]
            return name, rows, ""
        except SourceError as exc:
            return name, [], str(exc)
        except Exception as exc:  # one source's odd record must not lose the others
            return name, [], f"unexpected answer ({type(exc).__name__})"

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        answers = list(pool.map(ask, sources.items()))
    return (
        [w for _, works, _ in answers for w in works],
        {name: problem for name, _, problem in answers if problem},
    )


def lookup(
    query: str | Query,
    *,
    kind: str = "",
    limit: int = DEFAULT_LIMIT,
    sources: Sequence[str] | None = None,
    workers: int = DEFAULT_WORKERS,
) -> Found:
    """Ask every source for *query* and return one merged, ranked list.

    Args:
        query: Words (title, author, or both), a DOI, an arXiv id or an ISBN.
        kind: ``"book"`` or ``"article"``; empty for both.
        limit: Most works to return.
        sources: Names from :data:`SOURCES` (default: all).
        workers: How many sources are asked at the same time.
    """
    query = query if isinstance(query, Query) else parse_query(query, kind=kind)
    unknown = set(sources or ()) - set(SOURCES)
    if unknown:
        raise ValueError(f"unknown source {sorted(unknown)}; there are {list(SOURCES)}")
    chosen = {n: s for n, s in SOURCES.items() if sources is None or n in sources}
    works, problems = _ask_all(
        query, chosen, limit=max(limit, PER_SOURCE), workers=workers
    )

    asked = query
    if query.isbn and works:
        # Most sources cannot be asked by ISBN: ask them for the book it names,
        # as the library catalogue names it when it knows (uploads are loose).
        book = next((w for w in works if "Open Library" in w.sources), works[0])
        asked = named = replace(
            query,
            isbn="",
            kind="book",
            text=f"{book.title} {' '.join(sorted(_surnames(book.authors))[:1])}",
        )
        more, more_problems = _ask_all(
            named,
            {n: s for n, s in chosen.items() if s is not core},  # it has no ISBNs
            limit=max(limit, PER_SOURCE),
            workers=workers,
        )
        works += more
        problems.update(more_problems)

    kept = []
    for w in works:
        if not _is_asked_for(asked, w):
            continue
        if _coverage(asked, w) < MIN_COVERAGE:
            # (a title made up from an ISBN is not one the person typed)
            if query.isbn or not _is_main_title_of(asked, w):
                continue
        if asked.kind and w.kind != asked.kind:
            # A guess yields to the kind asked for, unless an identifier was given.
            if (
                not w.kind_guessed
                or query.by_id
                or _guess_contradicted(w, asked.kind, works)
            ):
                continue
        kept.append(w)
    # Merged under the guess, so that it never takes over a row of a known kind.
    merged = merge_works(kept)
    if asked.kind:
        merged = [
            replace(w, kind=asked.kind) if w.kind_guessed else w
            for w in merged
            if not _is_known_already(w, asked.kind, merged)
        ]
    works = [
        replace(w, note="; ".join(filter(None, (w.note, _CUT_TITLE_NOTE))))
        if _coverage(asked, w) < MIN_COVERAGE
        else w
        for w in merged
    ]
    works.sort(
        key=lambda w: (
            bool(query.isbn) and query.isbn not in w.isbns,
            -round(_match(asked, w), 1),
            bool(asked.year) and w.year[:4] != asked.year,
            w.kind_guessed,
            ACCESS_ORDER.index(w.access),
            -len(w.sources),
        )
    )
    return Found(query=query, works=works[:limit], problems=problems)


def where_else(work: Work) -> list[Pointer]:
    """Pages to borrow or buy *work*. They are searches to open by hand, not checked.

    >>> [p.where for p in where_else(Work("Deep learning", doi="10.1038/nature14539"))]
    ['WorldCat (libraries near you)', 'the publisher']
    """
    names = sorted(_surnames(work.authors.split(";")[0]))[:1]
    asked = quote_plus(work.isbns[0] if work.isbns else " ".join([work.title, *names]))
    pointers = []
    if work.borrow_page:
        pointers.append(
            Pointer("borrow", "online, with a free account", work.borrow_page)
        )
    pointers.append(
        Pointer(
            "borrow",
            "WorldCat (libraries near you)",
            f"https://search.worldcat.org/search?q={asked}",
        )
    )
    if work.doi:
        pointers.append(Pointer("buy", "the publisher", f"https://doi.org/{work.doi}"))
    if work.kind == "book":
        pointers.append(
            Pointer(
                "buy", "Bookshop.org", f"https://bookshop.org/search?keywords={asked}"
            )
        )
        pointers.append(
            Pointer(
                "buy",
                "AbeBooks (used copies)",
                f"https://www.abebooks.com/servlet/SearchResults?kn={asked}",
            )
        )
    return pointers


# ---------------------------------------------------------------------------
# The last search, so that a result can be named by its number
# ---------------------------------------------------------------------------


def _last_path() -> Path:
    return _data_dir() / "last_lookup.json"


def save_last(found: Found) -> Path:
    """Keep *found* so that ``citeget get 2`` knows which work is number 2."""
    path = _last_path()
    body = {"query": asdict(found.query), "works": [asdict(w) for w in found.works]}
    _write_atomically(path, json.dumps(body, indent=1).encode("utf-8"))
    return path


def load_last() -> Found:
    """The search kept by :func:`save_last`; :class:`LookupError` if there is none."""
    try:
        body = json.loads(_last_path().read_text(encoding="utf-8"))
        works = [
            Work(
                **{
                    **w,
                    "isbns": tuple(w["isbns"]),
                    "sources": tuple(w["sources"]),
                    "open_pages": tuple(w["open_pages"]),
                    "files": tuple(FileLink(**f) for f in w["files"]),
                }
            )
            for w in body["works"]
        ]
        return Found(query=Query(**body["query"]), works=works)
    except (OSError, ValueError, KeyError, TypeError):
        raise LookupError(
            "there is no saved search: run `citeget lookup` first"
        ) from None
