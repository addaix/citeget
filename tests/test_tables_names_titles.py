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
    parse_reference,
)
from citeget.content import drop_junk_lines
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
        "| Year | Rain |\n| - | - |\n| 1901 | 12 |",
        "| Year | Rain |\n| :- | -: |\n| 1901 | 12 |",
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


def test_a_long_row_is_read_in_a_moment():
    started = time.perf_counter()
    drop_junk_lines("| a | b |\n|" + " " * 100_000 + "|\nx")
    assert time.perf_counter() - started < 2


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


def _row(title, authors="Moreau, Lea", year="2014"):
    return {"title": title, "authors": authors, "year": year}


QUOTED = parse_reference('L. Moreau, "Tides of the northern coast," Notes, 2014.')
UNQUOTED = [
    "Moreau, L. (2014). Tides of the northern coast. Harbour Press.",
    "Moreau, L., Finch, K., 2014. Tides of the northern coast. Coast Res. 3, 1-9.",
    "Moreau L, Finch K. Tides of the northern coast. Coast Res. 2014;3:1-9.",
    "Lea Moreau, Tides of the Northern Coast (2014). Harbour Press.",
    "Moreau, Lea. *Tides of the Northern Coast*. Harbour Press, 2014.",
]
REFS = [QUOTED, *map(parse_reference, UNQUOTED)]


def test_the_premise_unquoted_titles_are_not_read():
    assert QUOTED.title and not any(ref.title for ref in REFS[1:])


@pytest.mark.parametrize("ref", REFS, ids=lambda r: r.raw[:20])
@pytest.mark.parametrize(
    "title",
    [
        "A History of Bread",
        "The Art of a Good Loaf",  # only small words in common
        "Northern Lights",
        "Tides and Winds",
        "2014",
    ],
)
def test_author_and_year_alone_are_not_a_match(ref, title):
    assert _match_result_to_ref(_row(title), ref) == 0


@pytest.mark.parametrize("ref", REFS, ids=lambda r: r.raw[:20])
@pytest.mark.parametrize(
    "title",
    [
        "Tides of the Northern Coast",
        "Tides of the Northern Coast: A Guide",
        "Tides of the northern coast - a guide",
        "Tides of the northern coast, 2nd Edition",
        "Field Guides for Sailors and Walkers: Tides of the northern coast",
        "Tides of the northern coast 9780000000000",
        "Tides",  # catalogued without the rest
    ],
)
def test_the_work_itself_still_matches(ref, title):
    assert _match_result_to_ref(_row(title), ref) >= _MATCH_THRESHOLD


@pytest.mark.parametrize("cited", ["Tides", "Coast tides"])
@pytest.mark.parametrize(
    "rest",
    [
        ": A World History",
        " - How the Sea Shapes Us",
        ", 2nd Edition",
        " (Penlight Classics)",
        ". How the Sea Shapes Us",
        "：How the Sea Shapes Us",
        ", Second Edition, Revised and Updated",
    ],
)
def test_a_reference_without_the_subtitle_matches(cited, rest):
    ref = parse_reference(f"Moreau, L. (2014). {cited}. Harbour Press.")
    assert not ref.title
    assert _match_result_to_ref(_row(cited + rest), ref) >= _MATCH_THRESHOLD
    assert _match_result_to_ref(_row("Winds" + rest), ref) == 0


def test_an_authors_name_is_not_the_main_title():
    ref = parse_reference("Moreau, L. (2014). Tides of the northern coast. Harbour.")
    assert _match_result_to_ref(_row("Moreau: A Life in Letters"), ref) == 0


def test_words_of_an_unread_reference_alone_are_not_enough():
    # a journal's name stands in the text too
    other = _row("Coast Res", authors="Lune, K.", year="1999")
    assert _match_result_to_ref(other, REFS[2]) < _MATCH_THRESHOLD


@pytest.mark.parametrize(
    "cited, catalogued",
    [
        ("Études côtières", "Etudes cotieres"),
        ("Tides & Winds", "Tides and Winds"),
        ("潮汐研究", "潮汐研究入门"),
        ("It", "It"),
        ("1984", "1984"),
    ],
)
def test_titles_written_otherwise(cited, catalogued):
    ref = Reference(1, cited, title=cited, authors="L. Moreau", year="2014")
    assert _match_result_to_ref(_row(catalogued), ref) >= _MATCH_THRESHOLD
