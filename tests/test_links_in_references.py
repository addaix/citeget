"""URLs in Markdown links and in brackets, in references and in lists of sources."""

import time

import pytest

from citeget.acquire_references import _make_ref_basename, parse_reference
from citeget.extract import markdown_link_extractor
from citeget.fetch import MD_LINK_RE, extract_urls_from_text

A = "https://a.example/tides"


@pytest.mark.parametrize(
    "text, url",
    [
        (f"[1] [Alpha]({A})", A),
        (f"[1] [Alpha]({A}) (opened 2019)", A),
        (f'[1] [Alpha]({A} "a tooltip")', A),
        (f"[1] [Alpha]({A}_(sea))", f"{A}_(sea)"),
        (f"[1] [{A}]({A})", A),
        (f'L. Moreau, "Tides," 2014. [link]({A})', A),
        (f'L. Moreau, "Tides," 2014 (see {A}).', A),
        (f'L. Moreau, "Tides," 2014. {A}_(sea).', f"{A}_(sea)"),
        (f'L. Moreau, "Tides," 2014. {A}.', A),
        (f"Moreau. {A}?q=[1,2)&z=1", f"{A}?q=[1,2)&z=1"),
        (
            "Moreau. https://doi.example/10.1002/(SICI)1097-0258(1998)17:1",
            "https://doi.example/10.1002/(SICI)1097-0258(1998)17:1",
        ),
    ],
)
def test_the_url_of_a_reference(text, url):
    assert parse_reference(text).url == url


def test_two_works_behind_the_same_label_are_two_files():
    lines = [f"[{i}] [Google Books]({A}/{i})" for i in (1, 2)]
    assert len({_make_ref_basename(parse_reference(line)) for line in lines}) == 2


@pytest.mark.parametrize(
    "text, found",
    [
        (f"[1] [Alpha]({A})", [(A, "Alpha")]),
        (f"[1] Moreau, [Alpha]({A})", [(A, "Alpha")]),
        (f"[1] [Alpha]({A}_(sea)).", [(f"{A}_(sea)", "Alpha")]),
        (f"[1] [Alpha]({A}/F(g(h)))", [(f"{A}/F(g(h))", "Alpha")]),
        (f"[1] [{A}]({A})", [(A, A)]),
        (f"[1] Moreau, Tides. {A}", [(A, "Moreau, Tides")]),
        (f"See ({A}_(sea)), and more", [(f"{A}_(sea)", None)]),
    ],
)
def test_each_link_is_one_source(text, found):
    assert [(e.url, e.title) for e in extract_urls_from_text(text)] == found


def test_a_link_with_a_blank_keeps_its_url():
    (first, *_) = extract_urls_from_text(f"[Alpha]({A}/a b.pdf)")
    assert (first.url, first.title) == (f"{A}/a b.pdf", "Alpha")


def test_a_link_in_prose_keeps_its_whole_url():
    (ref,) = markdown_link_extractor()(f"See [Tides]({A}_(sea)), 2014.")
    assert (ref.title, ref.url) == ("Tides", f"{A}_(sea)")


@pytest.mark.parametrize(
    "inside, url",
    [
        (f"{A}/long-\nname.pdf", f"{A}/long-\nname.pdf"),
        (f"{A}/a 'b'.pdf", f"{A}/a 'b'.pdf"),
        (f"{A}?q=(a OR b", f"{A}?q=(a OR b"),
        (f"{A}?q=(a OR b)", f"{A}?q=(a OR b"),  # cut, but still listed
        (f"{A}  'a tooltip' ", A),
    ],
)
def test_no_link_is_lost(inside, url):
    (ref,) = markdown_link_extractor()(f"See [Tides]({inside}), 2014.")
    assert (ref.title, ref.url) == ("Tides", url)
    first = extract_urls_from_text(f"See [Tides]({inside}), 2014.")[0]
    assert (first.title, first.url) == ("Tides", url)


@pytest.mark.parametrize(
    "line",
    [
        '[x](https://a "' * 300 + " " * 5_000,
        "[x](https://a 'b' " * 300 + " " * 5_000,
        "[x](https://a" + " " * 10_000,
        "[x](https://a" + " b" * 10_000,
    ],
)
def test_a_hostile_link_takes_no_time(line):
    start = time.perf_counter()
    extract_urls_from_text(line)
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("tail", [")" * 20_000 + "x", "(" * 20_000, "[](" * 7_000])
def test_a_hostile_line_takes_no_time(tail):
    start = time.perf_counter()
    parse_reference(A + tail)
    extract_urls_from_text(f"[x]({A}{tail}")
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize(
    "tooltip", ['"Mercury (planet)"', "'Mercury (planet)'", '"one)"']
)
def test_a_tooltip_with_brackets_is_not_part_of_the_url(tooltip):
    (ref,) = markdown_link_extractor()(f"[X]({A}/Mercury {tooltip})")
    assert ref.url == f"{A}/Mercury"
    assert extract_urls_from_text(f"[X]({A}/Mercury {tooltip})")[0].url == ref.url


def test_a_link_after_an_unclosed_one_is_listed():
    text = f"(see [X]({A}/Tide_(sea) and [Y]({A}/2))"
    assert f"{A}/2" in [r.url for r in markdown_link_extractor()(text)]


def test_a_url_may_hold_a_closing_square_bracket():
    (ref,) = markdown_link_extractor()(f"[X]({A}?f[a]=1&g=[b])")
    assert ref.url == f"{A}?f[a]=1&g=[b]"


def test_a_long_run_of_brackets_before_an_unclosed_link_takes_no_time():
    start = time.perf_counter()
    extract_urls_from_text("[" * 10_000 + f"]({A}/" + "x" * 10_000)
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("between", [" and ", "\n", ", "])
def test_an_unclosed_link_does_not_take_in_the_next_one(between):
    text = f"[X]({A}/1{between}[Y]({A}/2)"
    assert [(r.title, r.url) for r in markdown_link_extractor()(text)] == [("Y", f"{A}/2")]
    assert [e.url for e in extract_urls_from_text(text)] == [f"{A}/2", f"{A}/1"]


def test_a_url_with_brackets_inside_brackets_stays_whole():
    (ref,) = markdown_link_extractor()(f"[X]({A}/q[1](2))")
    assert ref.url == f"{A}/q[1](2)"


@pytest.mark.parametrize(
    "line",
    [
        "[" * 4_000 + "](" + " " * 4_000 + "x)",
        "[" * 5_000 + f"]({A}/" + "x" * 5_000 + f"[Y]({A}/2)",
        f"[x]({A}/a]" * 1_500,
        f"[x]({A} b" * 1_500 + ")",
    ],
    ids=["spaces", "brackets", "square", "unclosed"],
)
def test_a_hostile_run_of_links_takes_no_time(line):
    start = time.perf_counter()
    list(MD_LINK_RE.finditer(line))
    assert time.perf_counter() - start < 5
