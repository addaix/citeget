"""Downloading one work: resume, completeness, the right title. Local server only."""

import hashlib
import io
import json
import re
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from citeget import openaccess as L
from citeget import delivery as O, netguard
from citeget.openaccess import FileLink, Work
from citeget.delivery import ObtainError, fetch_resumable, obtain


def make_pdf(text, *, pages=1, pad=8000):
    """A small valid PDF showing *text* on every page."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{4 + i} 0 R" for i in range(pages))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    content = 4 + pages
    for _ in range(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents {content} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET\n" + "% pad\n" * (pad // 6)
    objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def make_epub(title, author="Ann Shore"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", "<container/>")
        z.writestr("c.opf", f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>")
        z.writestr("text.xhtml", "<p>" + "water " * 2000 + "</p>")
    return out.getvalue()


TIDES = make_pdf("A Study of Tides by Ann Shore")
WORK = Work("A Study of Tides", "Ann Shore", year="2020", access="open")


class Site:
    """What the server holds, and how it misbehaves."""

    def __init__(self):
        self.files = {}
        self.etags = {}
        self.types = {}
        self.ranges = True
        self.cut_after = []  # bytes to send before dropping, one per request
        self.status = {}
        self.no_length = False
        self.asked = []  # (path, Range header)


@pytest.fixture
def site(monkeypatch):
    s = Site()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            asked = self.headers.get("Range")
            s.asked.append((self.path, asked))
            body = s.files.get(self.path)
            status = s.status.get(self.path, 200 if body is not None else 404)
            if status != 200:
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            etag = s.etags.get(self.path, '"v1"')
            total, start = len(body), 0
            match = re.match(r"bytes=(\d+)-(\d+)", asked or "")
            same = self.headers.get("If-Range") in (None, etag)
            if match and s.ranges and same:
                start, end = int(match[1]), min(int(match[2]), total - 1)
                body = body[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            else:
                self.send_response(200)
            if etag:
                self.send_header("ETag", etag)
            self.send_header("Content-Type", s.types.get(self.path, "application/pdf"))
            if not s.no_length:
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            cut = s.cut_after.pop(0) if s.cut_after else None
            self.wfile.write(body[:cut])
            self.wfile.flush()
            self.close_connection = True

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    s.url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv(netguard.ALLOW_PRIVATE_ENV_VAR, "1")
    monkeypatch.setitem(fetch_resumable.__kwdefaults__, "sleep", lambda seconds: None)
    yield s
    server.shutdown()
    server.server_close()


def work_with(site, *names, **changes):
    files = tuple(
        FileLink(site.url + n, format=n.rsplit(".", 1)[-1], source=n) for n in names
    )
    return L.replace(WORK, files=files, **changes)


def test_a_file_is_checked_and_named(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    got = obtain(work_with(site, "/t.pdf"), tmp_path)
    assert got.path.name == "A Study of Tides (Shore, 2020).pdf"
    assert got.path.read_bytes() == TIDES
    assert got.identity == "confirmed"
    assert [p.name for p in tmp_path.iterdir()] == [got.path.name]  # no .part left


def test_a_dropped_connection_goes_on_from_where_it_stopped(site, tmp_path):
    site.files["/t.pdf"] = whole = make_pdf("A Study of Tides by Ann Shore", pad=200_000)
    site.cut_after = [100_000]
    got = obtain(work_with(site, "/t.pdf"), tmp_path)
    assert got.path.read_bytes() == whole
    start = int(re.match(r"bytes=(\d+)-", site.asked[1][1])[1])
    assert 50_000 < start <= 100_000


def interrupted(site, tmp_path):
    """The state a killed run leaves: some bytes, and notes on where they are from."""
    part = tmp_path / ".x.part"
    part.write_bytes(TIDES[:4000])
    state = {"url": site.url + "/t.pdf", "total": len(TIDES), "validator": '"v1"'}
    O._state_path(part).write_text(json.dumps(state))
    return part


def test_a_later_run_continues_a_killed_one(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    part = interrupted(site, tmp_path)
    got = fetch_resumable(site.url + "/t.pdf", part)
    assert got["resumed_from"] == 4000 and part.read_bytes() == TIDES
    assert site.asked[0][1].startswith("bytes=4000-")


def test_a_file_that_changed_meanwhile_starts_over(site, tmp_path):
    changed = make_pdf("A Study of Tides, second edition")
    site.files["/t.pdf"], site.etags["/t.pdf"] = changed, '"v2"'
    part = interrupted(site, tmp_path)
    assert fetch_resumable(site.url + "/t.pdf", part)["resumed_from"] == 0
    assert part.read_bytes() == changed


def test_a_server_that_ignores_ranges_starts_over(site, tmp_path):
    site.files["/t.pdf"], site.ranges = TIDES, False
    part = interrupted(site, tmp_path)
    fetch_resumable(site.url + "/t.pdf", part)
    assert part.read_bytes() == TIDES


def test_a_server_that_cannot_prove_the_file_unchanged_is_not_resumed(site, tmp_path):
    site.files["/t.pdf"], site.etags["/t.pdf"] = TIDES, ""
    site.cut_after = [3000]
    part = tmp_path / ".x.part"
    fetch_resumable(site.url + "/t.pdf", part)
    assert part.read_bytes() == TIDES
    assert [asked for _, asked in site.asked] == [None, None]


@pytest.mark.parametrize("etag", ['"v1"', ""])
def test_a_server_that_always_drops_is_given_up(site, tmp_path, etag):
    site.files["/t.pdf"], site.etags["/t.pdf"] = TIDES, etag
    site.cut_after = [0 if etag else 100] * 50
    with pytest.raises(O._Refused, match="gave up"):
        fetch_resumable(site.url + "/t.pdf", tmp_path / ".x.part")
    assert len(site.asked) <= O.DEFAULT_ATTEMPTS + 1


def test_a_file_over_the_ceiling_of_one_response_comes_in_ranges(site, tmp_path, monkeypatch):
    monkeypatch.setenv(netguard.MAX_RESPONSE_BYTES_ENV_VAR, "3000")
    site.files["/t.pdf"] = TIDES
    part = tmp_path / ".x.part"
    fetch_resumable(site.url + "/t.pdf", part)
    assert part.read_bytes() == TIDES
    assert len(site.asked) > 3


def test_a_ceiling_and_no_ranges_is_refused_not_retried_for_ever(site, tmp_path, monkeypatch):
    monkeypatch.setenv(netguard.MAX_RESPONSE_BYTES_ENV_VAR, "3000")
    site.files["/t.pdf"], site.ranges = TIDES, False
    with pytest.raises(O._Refused, match="3,000"):
        fetch_resumable(site.url + "/t.pdf", tmp_path / ".x.part")
    assert len(site.asked) == 2


def test_the_total_size_is_bounded(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    with pytest.raises(O._Refused, match="limit"):
        fetch_resumable(site.url + "/t.pdf", tmp_path / ".x.part", max_bytes=1000)


def test_a_private_address_is_refused(site, tmp_path, monkeypatch):
    monkeypatch.delenv(netguard.ALLOW_PRIVATE_ENV_VAR)
    site.files["/t.pdf"] = TIDES
    with pytest.raises(ObtainError):
        obtain(work_with(site, "/t.pdf"), tmp_path)
    assert not site.asked


def test_another_book_is_refused_and_the_next_file_taken(site, tmp_path):
    site.files["/wrong.pdf"] = make_pdf("Field guide to alpine flowers " * 12)
    site.files["/t.pdf"] = TIDES
    got = obtain(work_with(site, "/wrong.pdf", "/t.pdf"), tmp_path)
    assert got.path.read_bytes() == TIDES
    assert got.tried == [("/wrong.pdf", "not this work: the title asked for is not in it")]


@pytest.mark.parametrize(
    "body, why",
    [
        (b"<!doctype html><title>Log in</title>" + b" " * 9000, "HTML"),
        (b"%PDF-1.4\n" + b"x" * 9000, "damaged or cut short"),
        (b"", "gave up|empty"),
    ],
)
def test_what_is_not_a_whole_document_is_refused(site, tmp_path, body, why):
    site.files["/t.pdf"] = body
    with pytest.raises(ObtainError) as failed:
        obtain(work_with(site, "/t.pdf"), tmp_path)
    assert re.search(why, failed.value.tried[0][1])
    assert list(tmp_path.iterdir()) == []


def test_a_cut_epub_is_refused_even_when_no_size_was_announced(site, tmp_path):
    whole = make_epub("A Study of Tides")
    site.files["/t.epub"], site.no_length = whole[:-200], True
    with pytest.raises(ObtainError) as failed:
        obtain(work_with(site, "/t.epub", kind="book"), tmp_path)
    assert "damaged EPUB" in failed.value.tried[0][1]


def test_an_epub_of_another_title_is_refused(site, tmp_path):
    site.files["/a.epub"] = make_epub("Alpine Flowers", "Bo Reed")
    site.files["/b.epub"] = make_epub("A Study of Tides")
    got = obtain(work_with(site, "/a.epub", "/b.epub", kind="book"), tmp_path)
    assert got.path.read_bytes() == site.files["/b.epub"] and got.identity == "confirmed"


def test_an_excerpt_posing_as_the_book_is_refused(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    work = work_with(site, "/t.pdf", kind="book")
    work = L.replace(work, files=(L.replace(work.files[0], min_pages=80),))
    with pytest.raises(ObtainError) as failed:
        obtain(work, tmp_path)
    assert "only 1 pages" in failed.value.tried[0][1]


def test_a_wrong_checksum_is_refused(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    work = work_with(site, "/t.pdf")
    good = hashlib.md5(TIDES).hexdigest()
    for md5, passes in ((good, True), ("0" * 32, False)):
        folder = tmp_path / md5
        asked = L.replace(work, files=(L.replace(work.files[0], md5=md5),))
        if passes:
            assert "checksum" in obtain(asked, folder).checks
        else:
            with pytest.raises(ObtainError):
                obtain(asked, folder)


def test_an_unverified_upload_needs_the_flag(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    work = work_with(site, "/t.pdf", access="unverified", note="rights not checked")
    with pytest.raises(ObtainError, match="rights not checked"):
        obtain(work, tmp_path)
    assert not site.asked
    assert obtain(work, tmp_path, allow_unverified=True).path.exists()


@pytest.mark.parametrize("access", ["borrow", "closed"])
def test_what_is_not_open_is_not_downloaded(site, tmp_path, access):
    site.files["/t.pdf"] = TIDES
    with pytest.raises(ObtainError, match="no open copy"):
        obtain(work_with(site, "/t.pdf", access=access), tmp_path, allow_unverified=True)
    assert not site.asked


def test_a_file_already_there_is_not_fetched_again(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    work = work_with(site, "/t.pdf")
    first = obtain(work, tmp_path)
    again = obtain(work, tmp_path)
    assert again.existed and again.path == first.path and len(site.asked) == 1


def test_a_bad_file_already_there_is_never_overwritten(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    theirs = tmp_path / "A Study of Tides (Shore, 2020).pdf"
    theirs.write_bytes(b"my notes")
    with pytest.raises(ObtainError, match="move it away"):
        obtain(work_with(site, "/t.pdf"), tmp_path)
    assert theirs.read_bytes() == b"my notes"


def test_a_file_linked_from_the_open_page_is_found(site, tmp_path):
    site.files["/page"] = b'<meta name="citation_pdf_url" content="%s/t.pdf">' % site.url.encode()
    site.types["/page"] = "text/html; charset=utf-8"
    site.files["/t.pdf"] = TIDES
    work = L.replace(WORK, open_pages=(site.url + "/page",))
    assert obtain(work, tmp_path).path.read_bytes() == TIDES


def test_a_copy_refused_to_programs_is_handed_to_the_person(site, tmp_path):
    site.status["/t.pdf"] = 403
    with pytest.raises(ObtainError) as failed:
        obtain(work_with(site, "/t.pdf"), tmp_path)
    assert failed.value.by_hand[0] == site.url + "/t.pdf"


def archive_item(monkeypatch, files, **metadata):
    class Record:
        @staticmethod
        def json():
            return {"metadata": metadata, "files": files}

    monkeypatch.setattr(O, "_get", lambda url: Record)
    return L.replace(WORK, kind="book", files=(FileLink(format="", item="tides", year="1890"),))


FILES = [
    {"name": "t_made.epub", "format": "EPUB", "source": "derivative", "size": "9"},
    {"name": "t & u.pdf", "format": "Text PDF", "source": "derivative", "md5": "ab", "size": "9"},
    {"name": "t_lcp.epub", "format": "LCP Encrypted EPUB", "source": "derivative"},
    {"name": "p.pdf", "format": "Text PDF", "private": "true"},
    {"name": "t_djvu.txt", "format": "DjVuTXT", "source": "derivative"},
]


def test_an_archive_item_gives_its_readable_files_scan_first(monkeypatch):
    work = archive_item(monkeypatch, FILES)
    found = O._archive_files(work.files[0])
    assert [f.url.rsplit("/", 1)[-1] for f in found] == ["t%20%26%20u.pdf", "t_made.epub"]
    assert found[0].md5 == "ab" and found[0].year == "1890"


def test_an_archive_item_that_became_a_loan_is_refused(monkeypatch, tmp_path):
    work = archive_item(monkeypatch, FILES, **{"access-restricted-item": "true"})
    with pytest.raises(ObtainError) as failed:
        obtain(work, tmp_path)
    assert failed.value.tried[0][1] == "loan only"


def test_a_torrent_is_left_to_the_configured_command(monkeypatch, tmp_path):
    came = tmp_path / "came" / "t.pdf"
    came.parent.mkdir()
    came.write_bytes(TIDES)
    entry = {"name": "t.pdf", "format": "Text PDF", "size": str(len(TIDES)), "md5": hashlib.md5(TIDES).hexdigest()}
    work = archive_item(monkeypatch, [entry])
    script = tmp_path / "torrent.py"
    script.write_text(
        "import json, sys\n"
        "assert sys.argv[1] == 'https://archive.org/download/tides/tides_archive.torrent'\n"
        f"print(json.dumps({{'complete': True, 'files': [{{'path': {str(came)!r}, 'size': 1}}]}}))\n"
    )
    monkeypatch.delenv(O.TORRENT_COMMAND_ENV, raising=False)
    with pytest.raises(ObtainError, match=O.TORRENT_COMMAND_ENV):
        obtain(work, tmp_path / "out", torrent=True)
    command = f'"{sys.executable}" "{script}"'.replace("\\", "/")
    monkeypatch.setenv(O.TORRENT_COMMAND_ENV, command)
    got = obtain(work, tmp_path / "out", torrent=True)
    assert got.path.read_bytes() == TIDES and came.exists() and "checksum" in got.checks


def test_a_long_title_fits_a_file_name(site, tmp_path):
    site.files["/t.pdf"] = make_pdf("nothing")
    work = L.replace(work_with(site, "/t.pdf"), title="潮汐" * 100)
    got = obtain(work, tmp_path)
    assert len(got.path.name.encode()) <= 240 and got.identity == "unconfirmed"


@pytest.mark.parametrize("ranges, cut", [(False, 4000), (True, 0)])
def test_a_download_that_never_gets_further_ends(site, tmp_path, ranges, cut):
    """No ranges and always dropping halfway; or parts that come back empty."""
    site.files["/t.pdf"], site.ranges = TIDES, ranges
    site.cut_after = [4000] + [cut] * 200
    with pytest.raises(O._Refused, match="gave up"):
        fetch_resumable(site.url + "/t.pdf", tmp_path / ".x.part")
    assert len(site.asked) < 12


def test_unsized_answers_over_the_ceiling_end(site, tmp_path, monkeypatch):
    monkeypatch.setenv(netguard.MAX_RESPONSE_BYTES_ENV_VAR, "3000")
    site.files["/t.pdf"], site.ranges, site.no_length = TIDES, False, True
    with pytest.raises(O._Refused, match="3,000"):
        fetch_resumable(site.url + "/t.pdf", tmp_path / ".x.part")
    assert len(site.asked) < 5


def test_a_part_of_another_version_is_never_joined(tmp_path, monkeypatch):
    """A server that ignores If-Range and goes on with a changed file of equal size."""
    old, new = b"a" * 90_000, b"b" * 90_000
    asked = []

    class Reply:
        def __init__(self, status, headers, body, error=None):
            self.status_code, self.headers = status, {"ETag": '"new"', **headers}
            self.body, self.error = body, error

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def iter_content(self, size):
            yield self.body
            if self.error:
                raise self.error

    def get(url, *, headers, **kwargs):
        asked.append(headers.get("Range"))
        if len(asked) == 1:
            first = {"ETag": '"old"', "Content-Length": "90000"}
            return Reply(200, first, old[:40_000], ConnectionError())
        if headers.get("Range"):
            return Reply(206, {"Content-Range": "bytes 40000-89999/90000"}, new[40_000:])
        return Reply(200, {"Content-Length": "90000"}, new)

    monkeypatch.setattr(O.netguard, "get", get)
    part = tmp_path / ".x.part"
    fetch_resumable("https://a.example/t", part, sleep=lambda seconds: None)
    assert part.read_bytes() == new


@pytest.mark.skipif(sys.platform == "win32", reason="job slots need flock")
def test_two_runs_do_not_write_one_partial_file(site, tmp_path):
    site.files["/t.pdf"] = TIDES
    work = work_with(site, "/t.pdf")
    part = O._part_path(work.files[0], tmp_path)
    with O.job_slot(f"part:{part.resolve()}", max_concurrent=1):
        with pytest.raises(ObtainError, match="another run"):
            obtain(work, tmp_path)
    assert obtain(work, tmp_path).path.exists()


FILLER = "a field guide to alpine flowers and mosses " * 10


@pytest.mark.parametrize(
    "work, text, verdict",
    [
        (Work("Ion", "Plato", kind="book"), "The Republic, by Plato. Introduction. " + FILLER, "unconfirmed"),
        (Work("Emma", "Austen", kind="book"), "Persuasion, by Jane Austen: a dilemma " + FILLER, "unconfirmed"),
        (Work("Emma", "Jane Austen", kind="book"), "EMMA by Jane Austen " + FILLER, "confirmed"),
        (Work("Tides", "Ann Shore", doi="10.1000/12"), "doi:10.1000/123 " + FILLER, "other"),
        (Work("Tides", "Ann Shore", doi="10.1000/12"), "doi:10.1000/12. " + FILLER, "confirmed"),
        (Work("Tides", "Ann Shore", doi="10.1000/12"), FILLER + "\f[3] 10.1000/12", "other"),
        (Work("Tides", "Ann Shore", arxiv_id="2001.00001"), "arXiv:2001.00001v3 " + FILLER, "confirmed"),
        (Work("Война и мир", "Лев Толстой", kind="book"), "Лев Толстой. ВОЙНА И МИР " + FILLER, "confirmed"),
        (Work("Война и мир", "Лев Толстой", kind="book"), FILLER, "unconfirmed"),
        (Work("红楼梦", "曹雪芹", kind="book"), "红楼梦曹雪芹著第一回", "confirmed"),
        (Work("Tides", "Ann Shore", kind="book"), "astudyoftidesbyannshorewithnotes", "confirmed"),
        (Work("1984", "George Orwell", kind="book"), FILLER, "other"),
        (Work("Ion", "Plato", kind="book"), "Plato. internationalization " + FILLER, "unconfirmed"),
        (Work("战争与和平", "", kind="book"), "戰爭與和平" * 50, "unconfirmed"),
        (Work("Efficient Tides", "Søren Shore"), "Eﬃcient Tides, S. Shore " + FILLER, "confirmed"),
    ],
)
def test_whether_a_text_is_the_work(work, text, verdict):
    assert O.identify(work, text)[0] == verdict


def test_a_russian_epub_is_recognised(site, tmp_path):
    site.files["/t.epub"] = make_epub("Война и мир", "Лев Толстой")
    work = work_with(site, "/t.epub", title="Война и мир", authors="Толстой, Лев", kind="book")
    assert obtain(work, tmp_path).identity == "confirmed"


def test_an_encrypted_pdf_is_kept_and_a_cut_one_is_not(site, tmp_path, monkeypatch):
    monkeypatch.setattr(O, "pdf_page_count", lambda path: None)
    monkeypatch.setattr(O, "_is_locked_pdf", lambda path: True)
    site.files["/t.pdf"], site.files["/cut.pdf"] = TIDES, TIDES[:7000]
    assert "encrypted" in " ".join(obtain(work_with(site, "/t.pdf"), tmp_path).checks)
    with pytest.raises(ObtainError):
        obtain(work_with(site, "/cut.pdf"), tmp_path / "b")


def test_a_folder_that_is_a_file_is_said_plainly(site, tmp_path):
    (tmp_path / "taken").write_text("x")
    with pytest.raises(ObtainError, match="cannot save"):
        obtain(work_with(site, "/t.pdf"), tmp_path / "taken")


def test_a_torrent_never_overwrites_what_is_there(monkeypatch, tmp_path):
    work = archive_item(monkeypatch, [])
    link = FileLink("https://a.example/t.pdf", format="pdf", year="1890")
    came = tmp_path / "came.pdf"
    came.write_bytes(make_pdf("A Study of Tides by Ann Shore", pad=9000))
    monkeypatch.setattr(O, "_by_torrent", lambda link_, format: (came, link))
    there = O._target(work, link, tmp_path / "out")
    there.parent.mkdir()
    there.write_bytes(TIDES)
    assert obtain(work, tmp_path / "out", torrent=True).existed
    assert there.read_bytes() == TIDES
