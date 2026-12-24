"""Data tables stay tables, file names keep their dots, matches need the title."""

import time
from pathlib import Path

import pytest

from citeget.acquire_references import (
    _MATCH_THRESHOLD,
    Reference,
    _finalize_acquired_file,
    _make_ref_basename,
    _match_result_to_ref,
    check_existing_downloads,
    generate_search_queries,
    parse_reference,
)
from citeget.content import drop_junk_lines
from citeget.extract import plain_lines_extractor
from citeget.fetch import html_to_markdown

PDF = b"%PDF-1.4\n" + b"x" * 2000

# --- tables --------------------------------------------------------------------


@pytest.mark.parametrize(
    "table",
    [
        "| Year | Rain |\n| --- | --- |\n| 1901 | 12 |\n| 1902 | 9 |",
        "| Year | Rain |\n|:---|---:|\n| 1901 | 12 |",
        "Year | Rain\n--- | ---\n1901 | 12",
        r"| a \| b | c |" + "\n| --- | --- |\n| 1 | 2 |",
        "|  |  |\n| --- | --- |\n| 1901 | 12 |",  # converted from a headerless table
        "| - | Rain |\n| --- | --- |\n| 1901 | 12 |",
        "* | Year | Rain |\n  | --- | --- |\n  | 1901 | 12 |",
    ],
)
def test_a_data_table_is_kept_whole(table):
    text = f"Before.\n\n{table}\n\nAfter."
    assert drop_junk_lines(text) == text


def test_html_tables_survive_conversion_and_clean_up():
    html = (
        "<table><tr><th>Year</th><th>Rain</th></tr>"
        "<tr><td>1901</td><td>12</td></tr></table>"
        "<table><tr><td>a</td><td>b</td></tr><tr><td>1</td><td>2</td></tr></table>"
    )
    out = drop_junk_lines(html_to_markdown(html))
    assert out.count("| --- | --- |") == 2


@pytest.mark.parametrize(
    "junk, left",
    [
        ("| hello |\n| --- |\n\ntext", "hello\n\ntext"),  # one column: scaffolding
        ("text\n| --- | --- |\nmore", "text\nmore"),  # no header above it
        ("| a | b | c |\n| --- | --- |\nmore", "| a | b | c |\nmore"),  # not its header
        ("text\n|  |  |\nmore", "text\nmore"),  # an empty row alone
        ("text\n\n|  |  |\n| --- | --- |\n|  |  |\n\nmore", "text\n\nmore"),  # a spacer
        ("one\n---\ntwo", "one\ntwo"),
        ("text\n\n| --- | --- |\n| --- | --- |", "text\n"),
    ],
)
def test_rule_lines_outside_a_table_are_still_dropped(junk, left):
    assert drop_junk_lines(junk) == left


# --- file names ------------------------------------------------------------------

THREE = "A. Smith, B. Jones, and C. Brown"
SMITH = Reference(1, "", title="Tides", authors=THREE, year="2020")
SMITH_LATER = Reference(2, "", title="Tides", authors=THREE, year="2021")


def test_the_whole_base_name_is_kept(tmp_path: Path):
    base = tmp_path / _make_ref_basename(SMITH)
    assert base.name == "Tides (Smith et al., 2020)"  # the premise: a dot inside
    src = tmp_path / "download.pdf"
    src.write_bytes(PDF)
    out = _finalize_acquired_file(src, target_base=base)
    assert out.name == "Tides (Smith et al., 2020).pdf" and out.exists()


def test_two_works_alike_up_to_a_dot_do_not_share_a_file(tmp_path: Path):
    src = tmp_path / "download.pdf"
    src.write_bytes(PDF)
    out = _finalize_acquired_file(src, target_base=tmp_path / _make_ref_basename(SMITH))
    to_acquire, have = check_existing_downloads([SMITH, SMITH_LATER], tmp_path)
    assert to_acquire == [SMITH_LATER]
    assert have == [(SMITH, str(out))]


def test_renaming_in_place_changes_only_the_extension(tmp_path: Path):
    src = tmp_path / "Tides (Smith et al., 2020).epub"
    src.write_bytes(PDF)
    assert _finalize_acquired_file(src).name == "Tides (Smith et al., 2020).pdf"


def test_a_converted_file_keeps_the_whole_base_name(tmp_path: Path, monkeypatch):
    import citeget.acquire_references as m

    def convert(source, target):
        target.write_bytes(PDF)
        return target

    monkeypatch.setattr(m, "_try_convert_to_pdf", convert)
    monkeypatch.setattr(m, "_detect_real_extension", lambda p: ".epub")
    src = tmp_path / "download.epub"
    src.write_bytes(b"book")
    base = tmp_path / _make_ref_basename(SMITH)
    out = _finalize_acquired_file(src, target_base=base, convert_to_pdf=True)
    assert out.name == "Tides (Smith et al., 2020).pdf"


# --- titles ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, title, authors, year",
    [
        (
            "Moreau, L., & Finch, K. (2014). Tides of the northern coast: A field "
            "guide. Harbour Press.",
            "Tides of the northern coast: A field guide",
            "Moreau",
            "2014",
        ),
        (
            "[3] Moreau, L. (2014, May 3). Where do tides go? *Coastal Notes*, 3(2), 1-9.",
            "Where do tides go?",
            "Moreau",
            "2014",
        ),
        (
            "Moreau, L. (2014b). *Tides of the northern coast* (2nd ed.). Harbour.",
            "Tides of the northern coast",
            "Moreau",
            "2014",
        ),
        # Harvard, no final full stop, a link right after, a numbered list, abbreviations
        ("Moreau, L. (2014) Tides of the coast. Harbour: Finch.", "Tides of the coast",
         "Moreau", "2014"),
        ("Moreau, L. (2014). Tides of the coast", "Tides of the coast", "Moreau", "2014"),
        ("Moreau, L. (2014). Tides of the coast https://example.org/t",
         "Tides of the coast", "Moreau", "2014"),
        ("7. van der Berg, L., et al. (2014). Tides.", "Tides", "van der Berg", "2014"),
        ("Moreau, L. (2014). U.S. policy on St. Ives, vol. 2. Harbour.",
         "U.S. policy on St. Ives, vol. 2", "Moreau", "2014"),
        ("Moreau, L. (2014). Rain in the 1990s. Harbour.", "Rain in the 1990s", "Moreau",
         "2014"),
        ("Coastal Office. (2019). Tide tables, annual.", "Tide tables, annual",
         "Coastal Office", "2019"),
        ("Moreau, Lea. 2014. Tides of the Northern Coast. Harbour Press.",
         "Tides of the Northern Coast", "Moreau", "2014"),
    ],
)
def test_an_unquoted_title_after_the_year_is_read(text, title, authors, year):
    ref = parse_reference(text)
    assert (ref.title, ref.authors, ref.year) == (title, authors, year)


@pytest.mark.parametrize(
    "text",
    [
        "L. Moreau, Coastal Notes, vol. 3, pp. 1-9, 2014.",
        "Moreau, L. (2014).",
        "Moreau, L. (2014). https://example.org/tides.pdf",
        "https://example.org/2014/tides",
        "Harbour Press. 2014. pp. 1-9.",
        "Moreau, Lea. 2014. 120 p.",
        "Moreau, Lea. 2014. Vol. 3.",
        "J Coast Res. 2014. doi:10.1000/abc.",
        "Moreau, Lea. 2014.  https://example.org/tides",
        "Moreau, Lea. 2014. Available from: https://example.org/tides",
        "Moreau, Lea. Tides. Harbour Press, 12 Oct. 2014. Web.",
        "Moreau, Lea. Rain. Harbour Press. 2014. Web.",
        "Lea Moreau, Tides of the Coast (2014). Paperback.",
        "The new bridge opened to all (1937). It was the longest of its day.",
        "Moreau (2014) showed that tides rise.",
    ],
)
def test_no_title_is_made_up(text):
    assert parse_reference(text).title == ""


def test_the_year_is_not_taken_from_a_decade():
    ref = parse_reference('L. Moreau, "Rain in the 1990s," Coastal Notes, 2014.')
    assert ref.year == "2014"


@pytest.mark.parametrize(
    "text", ["(2020," * 20_000, "(2020)." + " " * 40_000, "Aa. " * 25_000 + "(2020). T."]
)
def test_long_input_is_read_in_a_moment(text):
    started = time.perf_counter()
    parse_reference(text)
    assert time.perf_counter() - started < 2


def test_plain_lines_do_not_take_prose_for_a_reference():
    lines = (
        "Lea Moreau, Tides of the Coast (2014). Paperback.\n"
        "The new bridge opened to all (1937). It was the longest of its day.\n"
    )
    (ref,) = plain_lines_extractor()(lines)
    assert ref.authors == "Lea Moreau" and ref.title.startswith("Tides of the Coast")


def test_an_italic_title_is_not_the_venue_too():
    book = parse_reference("Moreau, L. (2014). *Tides*. Harbour.")
    assert (book.title, book.venue) == ("Tides", "")
    article = parse_reference("Moreau, L. (2014). Tides. *Coastal Notes*, 3(2).")
    assert (article.title, article.venue) == ("Tides", "Coastal Notes")


def test_a_quoted_title_still_wins():
    ref = parse_reference('L. Moreau (2014). "Tides," Coastal Notes. Harbour.')
    assert ref.title == "Tides"


def _row(title, authors="Moreau, Lea", year="2014"):
    return {"title": title, "authors": authors, "year": year}


APA = parse_reference("Moreau, L. (2014). Tides of the northern coast: A guide. Harbour.")


@pytest.mark.parametrize(
    "ref, title",
    [
        (APA, "A History of Bread"),  # same author and year, another work
        (APA, "The Art of a Good Loaf"),  # only small words in common
        (Reference(1, "", authors="L. Moreau", year="2014"), "Tides"),  # no title known
    ],
)
def test_author_and_year_alone_are_not_a_match(ref, title):
    assert _match_result_to_ref(_row(title), ref) < _MATCH_THRESHOLD


@pytest.mark.parametrize(
    "title",
    [
        "Tides of the Northern Coast: A Guide",
        "Tides",  # catalogued without its subtitle
        "Tides of the northern coast (Harbour Field Guides, 7) 2nd edition 9780000000000",
    ],
)
def test_the_work_itself_still_matches(title):
    assert _match_result_to_ref(_row(title), APA) >= _MATCH_THRESHOLD


UNREAD = Reference(
    1,
    "Moreau L, Finch K. Tides of the coast. Coast Res. 2014;3:1-9.",
    authors="Moreau L",
    year="2014",
)


@pytest.mark.parametrize("title", ["Tides of the Coast", "Tides of the coast: a guide"])
def test_a_title_that_could_not_be_read_is_looked_for_in_the_text(title):
    assert UNREAD.title == parse_reference(UNREAD.raw).title == ""
    assert _match_result_to_ref(_row(title), UNREAD) >= _MATCH_THRESHOLD
    assert _match_result_to_ref(_row("Tides of the river"), UNREAD) == 0
    # the title alone is not enough there: a journal's name stands in the text too
    other = _row("Coast Res", authors="Lune, K.", year="1999")
    assert _match_result_to_ref(other, UNREAD) < _MATCH_THRESHOLD


def test_accents_do_not_matter():
    ref = Reference(1, "", title="Études côtières", authors="L. Moreau", year="2014")
    assert _match_result_to_ref(_row("Etudes cotieres"), ref) >= _MATCH_THRESHOLD


def test_a_long_title_in_any_script_fits_a_file_name():
    ref = Reference(1, "", title="潮" * 200, authors="L. Moreau", year="2014")
    assert len((_make_ref_basename(ref) + ".epub").encode()) <= 255


def test_a_title_of_small_words_can_match():
    ref = Reference(1, "", title="It", authors="S. King", year="1986")
    row = _row("It", authors="King, Stephen", year="1986")
    assert _match_result_to_ref(row, ref) >= _MATCH_THRESHOLD


def test_an_unquoted_reference_is_searched_by_its_title():
    queries = [q for q, _ in generate_search_queries(APA)]
    assert any("northern coast" in q for q in queries)
