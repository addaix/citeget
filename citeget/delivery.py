"""Download one open work: resume if interrupted, and check it is the right, whole file.

Takes a :class:`citeget.openaccess.Work` and tries its files in order until one passes::

    from citeget.openaccess import lookup
    from citeget.delivery import obtain

    work = lookup("pride and prejudice austen").works[0]
    got = obtain(work, "~/books")
    print(got.path, got.identity, got.checks)

What a file must pass before it gets its final name:

- **whole**: as many bytes as the server announced, the checksum when the source
  publishes one, and a PDF whose pages can be counted or an EPUB whose every entry
  reads back. A "book" of a few pages from a publisher is refused as an excerpt.
- **right**: the title is looked for in the file itself. A file that plainly holds
  something else is refused; one with no text to read (a scan) is kept, and
  :attr:`Obtained.identity` says ``"unconfirmed"``.

An interrupted download leaves a ``.part`` file beside the target. Asking for the
same work again continues it when the server can prove the file has not changed
(``If-Range``), and starts over when it cannot.

Only a work marked ``open`` is downloaded unless ``allow_unverified=True``. Every
request goes through :mod:`citeget.netguard`, whose per-response ceilings are kept:
a file larger than one response may be is fetched in ranges.

``CITEGET_TORRENT_COMMAND`` (optional) names a command that downloads one torrent:
it is run with the address of an Internet Archive item's ``.torrent`` as its last
argument and must print JSON with ``complete`` and ``files`` (``path``, ``size``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import quote, urlsplit

from citeget import netguard
from citeget.openaccess import (
    BOOK_MIN_PAGES,
    FORMAT_ORDER,
    FileLink,
    SourceError,
    Work,
    _dicts,
    _fold,
    _get,
    _is_set,
    _surnames,
    _words,
)
from citeget.joblimit import JobLimitExceeded, job_slot
from citeget.validate import ValidationPolicy, pdf_page_count, validate_download

__all__ = [
    "Obtained",
    "ObtainError",
    "check_file",
    "fetch_resumable",
    "identify",
    "obtain",
]

logger = logging.getLogger(__name__)

TORRENT_COMMAND_ENV = "CITEGET_TORRENT_COMMAND"
#: Largest file fetched, over all its ranges.
DEFAULT_MAX_BYTES = 2 * 1024**3
#: Bytes asked for at a time when a file is fetched in ranges.
DEFAULT_SEGMENT = 64 * 1024**2
#: Failures in a row, with no byte gained, before a download is given up.
DEFAULT_ATTEMPTS = 4
#: The same for a server that has not sent one byte: another copy is a better bet.
DEFAULT_FIRST_ATTEMPTS = 2
#: Seconds without a byte before a connection counts as dropped.
_TIMEOUT = 20
_MAX_WAIT = 60
_TRANSIENT = {408, 425, 429, 500, 502, 503, 504}

#: Size floors are low because the other checks are strict: short works are real.
_POLICY = ValidationPolicy(min_bytes=2_000, min_pdf_bytes=5_000, truncation_ratio=0)


class ObtainError(RuntimeError):
    """No file of the work could be had; ``tried`` lists each one and why.

    ``by_hand`` holds the addresses of open copies that a server would not give to a
    program: a person's browser usually gets them.
    """

    def __init__(
        self, message: str, tried: list | None = None, by_hand: list | None = None
    ):
        super().__init__(message)
        self.tried = tried or []
        self.by_hand = by_hand or []


class _Refused(RuntimeError):
    """This file will not do; the message says why. The next one is tried."""


@dataclass
class Obtained:
    """A downloaded file and what was checked about it."""

    path: Path
    source: str
    identity: str  # "confirmed" or "unconfirmed"
    checks: list = field(default_factory=list)
    tried: list = field(default_factory=list)  # files refused before this one
    resumed_from: int = 0
    existed: bool = False


# ---------------------------------------------------------------------------
# Fetching, with resume
# ---------------------------------------------------------------------------


def _state_path(part: Path) -> Path:
    return part.with_name(part.name + ".json")


def _load_state(part: Path, url: str) -> dict:
    try:
        state = json.loads(_state_path(part).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) and state.get("url") == url else {}


def _validator(headers) -> str:
    """What proves a file unchanged in ``If-Range``: a strong ETag, else its date."""
    etag = headers.get("ETag", "")
    return etag if etag.startswith('"') else headers.get("Last-Modified", "")


def _changed(headers, validator: str) -> bool:
    """Whether an answer's own ETag or date shows a file other than *validator*'s."""
    now = headers.get("ETag" if validator.startswith('"') else "Last-Modified")
    return bool(now) and now != validator


def _discard_part(part: Path) -> None:
    """Remove a partial download and its notes."""
    part.unlink(missing_ok=True)
    _state_path(part).unlink(missing_ok=True)


def fetch_resumable(
    url: str,
    part: Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    segment: int = DEFAULT_SEGMENT,
    attempts: int = DEFAULT_ATTEMPTS,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Download *url* into *part*, continuing what is already there.

    Returns ``{"size", "total", "resumed_from"}``; ``total`` is ``None`` when the
    server never said how long the file is. On failure *part* is left in place, so
    that the next call goes on from it.

    Raises :class:`_Refused` when the server refuses or keeps failing.

    Only one process may write *part* at a time: :func:`obtain` sees to that.
    """
    part.parent.mkdir(parents=True, exist_ok=True)
    limit = netguard.capped(netguard.default_policy()).max_response_bytes
    segment = min(segment, limit) if limit else segment
    state = _load_state(part, url)
    if not (state.get("validator") and part.exists()):
        _discard_part(part)
        state = {}

    def size() -> int:
        return part.stat().st_size if part.exists() else 0

    resumed_from = furthest = size()
    in_ranges, failures, restarts = False, 0, 0

    def restart():
        nonlocal state, resumed_from, restarts
        _discard_part(part)
        state, resumed_from, restarts = {}, 0, restarts + 1

    # It ends: a request either takes the file further than it ever was, or counts
    # as a failure; and there are only so many of those, and of fresh starts.
    while True:
        have = size()
        if state and state.get("total") == have:
            break
        if have and not state.get("validator"):
            raise _Refused(
                "too large for one answer, and its parts cannot be told apart"
            )
        headers = {
            "User-Agent": "citeget (open-access download)",
            "Accept-Encoding": "identity",  # ranges count the bytes on the wire
        }
        if have or in_ranges:
            headers["Range"] = f"bytes={have}-{have + segment - 1}"
        if have:
            headers["If-Range"] = state["validator"]
        wait, reason, received = 0.0, "", False
        try:
            resp = netguard.get(url, headers=headers, stream=True, timeout=_TIMEOUT)
            with resp:
                if resp.status_code == 416 and have:
                    restart()
                    reason = "the server could not continue the file"
                elif resp.status_code in _TRANSIENT:
                    reason = f"HTTP {resp.status_code}"
                    wait = _wait_asked(resp)
                elif resp.status_code not in (200, 206):
                    raise _Refused(f"HTTP {resp.status_code}")
                else:
                    total, start = _announced(resp)
                    if resp.status_code == 206 and total is None:
                        raise _Refused("the server sends parts without the full size")
                    if resp.status_code == 206 and (
                        start != have
                        or (have and state.get("total") not in (None, total))
                        or (have and _changed(resp.headers, state["validator"]))
                    ):
                        restart()
                        reason = "the server answered with part of another file"
                    else:
                        if resp.status_code == 200 and have:
                            restart()  # the file changed, or cannot be continued
                            have = 0
                        if total and total > max_bytes:
                            raise _Refused(
                                f"{total:,} bytes, over the {max_bytes:,} limit"
                            )
                        state = {
                            "url": url,
                            "total": total,
                            "validator": (have and state.get("validator"))
                            or _validator(resp.headers),
                        }
                        _state_path(part).write_text(
                            json.dumps(state), encoding="utf-8"
                        )
                        _append(resp, part, max_bytes=max_bytes)
                        if total is None:
                            break
                        received = size() > have
                        reason = "the server sent nothing"
        except _Refused:
            raise
        except netguard.ResponseTooLargeError as exc:
            if in_ranges and size() <= furthest:
                raise _Refused(str(exc)) from None
            if part.exists() and not state.get("validator"):
                restart()
            in_ranges = received = True  # ask for less at a time, from here
        except netguard.UnsafeURLError as exc:
            raise _Refused(str(exc)) from None
        except Exception as exc:  # a dropped connection, a timeout
            reason = type(exc).__name__
            if not state.get("validator") and part.exists():
                restart()
        if size() > furthest:
            furthest, failures = size(), 0
        if received and restarts <= attempts:
            continue
        failures += 1
        # (a server that never sent a byte gets fewer tries)
        most = attempts if furthest or restarts else DEFAULT_FIRST_ATTEMPTS
        if failures >= min(attempts, most) or restarts > attempts:
            raise _Refused(f"gave up after {failures + restarts} attempts ({reason})")
        logger.info("%s; attempt %d of %d", reason, failures + 1, attempts)
        sleep(min(max(wait, 2.0 ** (failures - 1)), _MAX_WAIT))

    return {"size": size(), "total": state.get("total"), "resumed_from": resumed_from}


def _wait_asked(resp) -> float:
    from citeget.fetch import _retry_after

    return _retry_after(resp) or 0.0


def _announced(resp) -> tuple[int | None, int]:
    """``(size of the whole file, where this answer starts)``."""
    if resp.status_code == 206:
        match = re.match(
            r"bytes (\d+)-\d+/(\d+|\*)", resp.headers.get("Content-Range", "")
        )
        if not match:
            return None, -1
        total = None if match.group(2) == "*" else int(match.group(2))
        return total, int(match.group(1))
    length = resp.headers.get("Content-Length", "")
    encoded = resp.headers.get("Content-Encoding", "identity") not in ("", "identity")
    return (int(length) if length.isdigit() and not encoded else None), 0


def _append(resp, part: Path, *, max_bytes: int) -> None:
    size = part.stat().st_size if part.exists() else 0
    with part.open("ab") as out:
        for chunk in resp.iter_content(16 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise _Refused(f"over the {max_bytes:,}-byte limit")
            out.write(chunk)


# ---------------------------------------------------------------------------
# Checking
# ---------------------------------------------------------------------------


def _md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _epub_text(path: Path) -> str:
    """The title and author fields of an EPUB's package document."""
    with zipfile.ZipFile(path) as z:
        opf = next((n for n in z.namelist() if n.lower().endswith(".opf")), None)
        if opf is None or z.getinfo(opf).file_size > 5_000_000:
            return ""
        text = z.read(opf).decode("utf-8", "replace")
    found = re.findall(
        r"<dc:(?:title|creator|identifier)\b[^>]*>(.*?)</dc:", text, re.S
    )
    return " ".join(re.sub(r"<[^>]+>", " ", f) for f in found)


def _pdf_text(path: Path, *, pages: int = 15) -> str:
    """The first pages of a PDF, a form feed between them, and its title property."""
    from pypdf import PdfReader

    reader = PdfReader(str(path), strict=False)
    texts = []
    for page in reader.pages[:pages]:
        try:
            texts.append(page.extract_text() or "")
        except Exception:  # one odd page must not hide the others
            continue
    title = str((reader.metadata or {}).get("/Title") or "")
    texts = [t.replace("\f", " ") for t in texts] or [""]
    return "\f".join([f"{title} {texts[0]}", *texts[1:]])


def _file_text(path: Path, extension: str) -> str:
    try:
        if extension == "epub":
            return _epub_text(path)
        if extension == "pdf":
            return _pdf_text(path)
        if extension == "txt":
            return path.read_bytes()[:20_000].decode("utf-8", "replace")
    except Exception as exc:
        logger.debug("no text read from %s: %s", path.name, exc)
    return ""


#: Share of the title's words that settle it, and under which it is another work.
_TITLE_FOUND, _TITLE_ABSENT = 0.8, 0.5
#: Fewer letters than this is a page number or a stamp, not a page of text.
_ENOUGH_TEXT = 200


#: Pages in which the work's own DOI may stand; further on, it may be a reference.
_OWN_ID_PAGES = {"article": 1, "book": 10}
#: Shorter words than this must stand alone in the text: "emma" is in "dilemma".
_LONG_WORD = 8
#: A "word" as long as this is a line whose spaces the scan lost.
_RUN_TOGETHER = 20
_NO_SPACES = re.compile("[\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def _has_id(text: str, identifier: str) -> bool:
    """Whether *text* holds *identifier* itself, and not a longer one it begins.

    >>> _has_id("doi: 10.1000/ 12.", "10.1000/12"), _has_id("10.1000/123", "10.1000/12")
    (True, False)
    """
    # (a line may break after a separator)
    spelled = re.sub(r"((?:\\)?[/.-])", r"\1\\s*", re.escape(identifier))
    end = r"(?:v\d+)?(?![\w/-]|\.\w)"
    return bool(
        re.search(rf"(?<![\w.]){spelled}{end}|arxiv:{spelled}{end}", text, re.I)
    )


def _latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(c.isascii() for c in letters) / max(1, len(letters))


def identify(work: Work, text: str, *, listing: bool = False) -> tuple[str, str]:
    """``(verdict, why)``: is *text*, read from a file, from *work*?

    The verdict is ``"confirmed"``, ``"unconfirmed"`` (nothing to go by) or
    ``"other"``. Form feeds in *text* part its pages. *listing* says that *text* is a
    title field rather than pages, so even a short one can show another work.

    Confirming takes whole words; refusing takes their absence even inside other
    words, since text read from a PDF may run words together.

    >>> work = Work("Deep learning", "Yann LeCun; Yoshua Bengio")
    >>> identify(work, "Deep learning. Yann LeCun, Yoshua Bengio & Geoffrey Hinton")[0]
    'confirmed'
    >>> identify(work, "A field guide to alpine flowers " * 10)[0]
    'other'
    >>> identify(work, "")[0]
    'unconfirmed'
    """
    opening = " ".join(text.split("\f")[: _OWN_ID_PAGES[work.kind]])
    for name, value in (("DOI", work.doi), ("arXiv id", work.arxiv_id)):
        if value and _has_id(opening, value):
            return "confirmed", f"its {name} is in the file"
    folded = _fold(text)
    tokens, letters = set(folded.split()), folded.replace(" ", "")
    wanted = _words(work.title)
    if not wanted or not letters:
        return "unconfirmed", "the file has no text to compare with the title"

    lines = " ".join(t for t in tokens if len(t) >= _RUN_TOGETHER)

    def stands(word: str) -> bool:
        loose = len(word) >= _LONG_WORD or _NO_SPACES.search(word)
        return (
            word in tokens
            or (len(word) > 3 and word in lines)
            or bool(loose)
            and word in letters
        )

    names = _surnames(work.authors)
    author = any(map(stands, names))
    if sum(map(stands, wanted)) / len(wanted) >= _TITLE_FOUND and (author or not names):
        return "confirmed", "its title" + (
            " and author are" if author else " is"
        ) + " in the file"
    if any(map(_NO_SPACES.search, wanted)):  # (simplified or traditional, say)
        return "unconfirmed", "the title was not found in the file as it is written"
    if (
        any(c.isalpha() for c in work.title)
        and abs(_latin_share(work.title) - _latin_share(folded)) > 0.5
    ):
        return "unconfirmed", "the file is in another script than the title"
    share = sum(word in letters for word in wanted) / len(wanted)
    if share < _TITLE_ABSENT and (listing or len(letters) >= _ENOUGH_TEXT):
        return "other", "the title asked for is not in it"
    return "unconfirmed", "only part of the title or author was found in the file"


def _is_locked_pdf(path: Path) -> bool:
    """Whether a PDF is encrypted, so that its pages cannot be counted here."""
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    try:
        return PdfReader(str(path), strict=False).is_encrypted
    except DependencyError:
        return True
    except Exception:
        return False


def _ends_like_a_pdf(path: Path) -> bool:
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 2048))
        return b"%%EOF" in stream.read()


def check_file(
    path: Path, work: Work, link: FileLink, *, total: int | None = None
) -> tuple[str, list]:
    """``(identity, checks passed)`` for a finished download; raises when it fails."""
    checks = []
    size = path.stat().st_size
    if total is not None:
        if size != total:
            raise _Refused(f"incomplete: {size:,} of {total:,} bytes")
        checks.append(f"all {size:,} bytes")
    if link.md5:
        if _md5(path) != link.md5.lower():
            raise _Refused("its checksum is not the one the source publishes")
        checks.append("checksum")
    policy = replace(_POLICY, min_pages=link.min_pages)
    verdict = validate_download(path, extension=link.format, policy=policy)
    if not verdict:
        raise _Refused(verdict.reason)
    if link.format == "pdf":
        pages = pdf_page_count(path)
        if pages:
            checks.append(f"{pages} pages")
        elif _is_locked_pdf(path) and _ends_like_a_pdf(path):
            checks.append("encrypted: its pages could not be counted")
        else:
            raise _Refused("a PDF whose pages cannot be read: damaged or cut short")
    elif link.format == "epub":
        try:
            with zipfile.ZipFile(path) as z:
                bad = z.testzip()
                names = z.namelist()
        except (
            zipfile.BadZipFile,
            OSError,
            ValueError,
            NotImplementedError,
            RuntimeError,
        ):
            raise _Refused("a damaged EPUB") from None
        if bad or "META-INF/container.xml" not in names:
            raise _Refused("a damaged EPUB")
        checks.append(f"all {len(names)} parts of the EPUB read back")
    elif not checks:
        checks.append("no size or checksum was given, so it may not be whole")
    identity, why = identify(
        work, _file_text(path, link.format), listing=link.format == "epub"
    )
    if identity == "other":
        raise _Refused(f"not this work: {why}")
    checks.append(why)
    return identity, checks


# ---------------------------------------------------------------------------
# From a work to its files
# ---------------------------------------------------------------------------


def _archive_files(link: FileLink) -> list[FileLink]:
    """The readable files of an Internet Archive item, best first."""
    base = f"https://archive.org/download/{link.item}/"
    try:
        record = _get(f"https://archive.org/metadata/{link.item}").json()
    except (SourceError, ValueError) as exc:
        raise _Refused(f"its file list: {exc}") from None
    if _is_set((record.get("metadata") or {}).get("access-restricted-item")):
        raise _Refused("loan only")
    found = []
    for f in _dicts(record.get("files")):
        name, kind = str(f.get("name") or ""), str(f.get("format") or "")
        extension = name.rsplit(".", 1)[-1].lower()
        if (
            extension not in FORMAT_ORDER["book"]
            or "encrypted" in kind.lower()
            or _is_set(f.get("private"))
            or extension == "txt"
            and f.get("source") != "original"
        ):
            continue
        size = str(f.get("size") or "")
        # An EPUB the archive made itself is raw machine reading of the scan.
        made = extension == "epub" and f.get("source") == "derivative"
        found.append(
            (
                made,
                FORMAT_ORDER["book"].index(extension),
                FileLink(
                    base + quote(name),
                    format=extension,
                    source=link.source,
                    size=int(size) if size.isdigit() else 0,
                    year=link.year,
                    md5=str(f.get("md5") or ""),
                ),
            )
        )
    if not found:
        raise _Refused("it holds no PDF, EPUB, DjVu or plain text")
    return [f for _, _, f in sorted(found, key=lambda x: x[:2])]


#: Landing pages read, at most, to find a file that no source links directly.
_MAX_PAGES = 4


def _page_link(page: str, kind: str) -> list[FileLink]:
    """The PDF that the landing page of an open copy links to, if any."""
    from bs4 import BeautifulSoup

    from citeget.fetch import _find_pdf_link

    try:
        resp = _get(page)
        if "html" not in resp.headers.get("Content-Type", ""):
            return []
        text = resp.text
    except (SourceError, ValueError):
        return []
    meta = BeautifulSoup(text, "html.parser").find("meta", {"name": "citation_pdf_url"})
    url = (meta.get("content") if meta else "") or _find_pdf_link(resp.url, text)
    if not url:
        return []
    host = urlsplit(resp.url).hostname or "its page"
    return [
        FileLink(url, source=host, min_pages=BOOK_MIN_PAGES if kind == "book" else 0)
    ]


def _target(work: Work, link: FileLink, folder: Path) -> Path:
    from citeget.core import _make_filename

    extension = link.format
    name = _make_filename(
        {
            "title": work.title,
            "authors": work.authors,
            "year": link.year or work.year,
            "extension": extension,
        }
    )
    stem, suffix = name[: -len(extension) - 1], f".{extension}"
    # (a file system's limit is in bytes, not in letters)
    while len((stem + suffix).encode("utf-8")) > 240:
        stem = stem[:-1]
    return folder / ("_" + stem[1:] + suffix if stem.startswith(".") else stem + suffix)


def _part_path(link: FileLink, folder: Path) -> Path:
    """Where *link* is downloaded before it is checked: the same place every time."""
    return folder / f".{hashlib.sha256(link.url.encode()).hexdigest()[:16]}.part"


def _by_torrent(link: FileLink, format: str) -> tuple[Path, FileLink]:
    """Have the configured command download the item's torrent; its best file."""
    command = os.environ.get(TORRENT_COMMAND_ENV, "").strip()
    if not command:
        raise ObtainError(f"no torrent command is set (${TORRENT_COMMAND_ENV})")
    url = f"https://archive.org/download/{link.item}/{link.item}_archive.torrent"
    try:
        run = subprocess.run(
            [*shlex.split(command), url], stdout=subprocess.PIPE, text=True
        )
        answer = json.loads(run.stdout) if run.returncode == 0 else {}
        files = _dicts(answer.get("files"))
    except (OSError, ValueError, AttributeError) as exc:
        raise _Refused(f"the torrent command failed ({type(exc).__name__})") from None
    if not answer.get("complete"):
        raise _Refused(
            f"the torrent did not finish (exit code {run.returncode}); "
            "the same command goes on with it"
        )
    listed = {f.url.rsplit("/", 1)[-1]: f for f in _archive_files(link)}
    for name, wanted in listed.items():
        if format and wanted.format != format:
            continue
        for f in files:
            path = Path(str(f.get("path")))
            if quote(path.name) == name and path.is_file():
                return path, wanted
    raise _Refused("the torrent held no file of that format")


def _deliver(
    work: Work, link: FileLink, folder: Path, *, came: Path | None, tried: list
) -> Obtained:
    """Bring one file (*came*, if it is on the disk already), check it, and name it."""
    target = _target(work, link, folder)
    if target.exists():
        # (without the size and checksum of this link: it may be another copy)
        try:
            identity, checks = check_file(target, work, replace(link, md5=""))
        except _Refused as exc:
            raise ObtainError(
                f"{target.name} is already there and is not right ({exc}): "
                "move it away and try again",
                tried,
            ) from None
        return Obtained(target, link.source, identity, checks, tried, existed=True)
    part = _part_path(link, folder)
    try:
        # (two runs writing one partial file would make a wrong one of the right size;
        # on Windows nothing holds the second one back)
        with job_slot(f"part:{part.resolve()}", max_concurrent=1):
            if came:
                shutil.copyfile(came, part)
                got = {"total": link.size or None, "resumed_from": 0}
            else:
                got = fetch_resumable(link.url, part)
            try:
                identity, checks = check_file(part, work, link, total=got["total"])
            except _Refused:
                _discard_part(part)
                raise
            os.replace(part, target)
            _discard_part(part)
    except JobLimitExceeded:
        raise ObtainError("another run is downloading this file now", tried) from None
    except OSError as exc:
        raise ObtainError(f"cannot save into {folder}: {exc}", tried) from None
    return Obtained(target, link.source, identity, checks, tried, got["resumed_from"])


def obtain(
    work: Work,
    folder: str | Path = ".",
    *,
    format: str = "",
    allow_unverified: bool = False,
    torrent: bool = False,
    on_try: Callable[[FileLink], None] | None = None,
) -> Obtained:
    """Download *work* into *folder*: the first of its files that passes every check.

    Args:
        work: A work from :func:`citeget.openaccess.lookup`.
        folder: Where the file goes, named ``title (authors, year)``.
        format: Only this format (``"pdf"``, ``"epub"``...).
        allow_unverified: Also download an upload whose rights nobody checked.
        torrent: Use an Internet Archive item's torrent (see the module's notes).
        on_try: Called with each file before it is tried.

    Raises :class:`ObtainError`, whose ``tried`` says what was wrong with each file.
    """
    if work.access == "unverified" and not allow_unverified:
        raise ObtainError(f"not downloaded: {work.note}")
    if work.access not in ("open", "unverified"):
        raise ObtainError("no open copy of it was found")
    folder = Path(folder).expanduser()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ObtainError(f"cannot save into {folder}: {exc.strerror}") from None
    tried: list = []
    by_hand: list = []

    links = list(work.files)
    if torrent:
        links = [link for link in links if link.item]
        if not links:
            raise ObtainError("none of its copies has a torrent")
    pending = links[:]
    pages = [] if torrent else list(work.open_pages[:_MAX_PAGES])
    seen, silent = set(), set()
    while pending or pages:
        if not pending:
            page = pages.pop(0)
            if urlsplit(page).hostname not in silent:
                pending = _page_link(page, work.kind)
            continue
        link = pending.pop(0)
        if (link.url, link.item) in seen:
            continue
        seen.add((link.url, link.item))
        if link.item and not torrent:
            try:
                pending = _archive_files(link) + pending
            except _Refused as exc:
                tried.append((link.source, str(exc)))
            continue
        if format and link.format != format and not link.item:
            continue
        if on_try:
            on_try(link)
        try:
            came = None
            if torrent:
                came, link = _by_torrent(link, format)
            return _deliver(work, link, folder, came=came, tried=tried)
        except _Refused as exc:
            tried.append((link.source or link.url, str(exc)))
            if str(exc) in ("HTTP 401", "HTTP 403"):
                by_hand.append(link.url)
            if str(exc).startswith("gave up"):  # do not wait on that server again
                silent.add(urlsplit(link.url).hostname)
    if not tried:
        what = f"no {format} file" if format else "no file"
        tried.append(("", f"it is listed as open, but with {what} to download"))
    pages = [*by_hand, *work.open_pages, work.page]
    raise ObtainError(
        "none of its files could be had",
        tried,
        list(dict.fromkeys(filter(None, pages))),
    )
