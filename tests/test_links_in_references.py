"""References and source lists written as Markdown links, and URLs inside brackets."""

import pytest

from citeget.acquire_references import _make_ref_basename, parse_reference
from citeget.extract import markdown_link_extractor, plain_lines_extractor
from citeget.fetch import extract_urls_from_text

A = "https://a.example/tides"


@pytest.mark.parametrize(
    "text, title, authors, url",
    [
        (f"[1] [Alpha]({A})", "Alpha", "", A),
        (f"[1] [Alpha]({A}) (opened 2019)", "Alpha", "", A),
        (f"[1] [Alpha, beta]({A}), by L. Moreau, 2014.", "Alpha, beta", "L. Moreau", A),
        (f'[1] ["Alpha"]({A})', "Alpha", "", A),
        (f'[1] [Alpha]({A} "a tooltip")', "Alpha", "", A),
        (f"[1] [Alpha]({A}_(sea))", "Alpha", "", f"{A}_(sea)"),
        (f"[1] [Alpha]({A}), 2014.", "Alpha", "", A),
        (f'[1] [The "Great" Tide]({A})', 'The "Great" Tide', "", A),
        (f'[1] [L. Moreau, "Tides," Notes, 2014]({A})', "Tides", "L. Moreau", A),
        (f'[1] [link]({A}) L. Moreau, "Tides," 2014.', "Tides", None, A),
        (f"[1] [PDF]({A})", "", "", A),
        (f"[1] [Full text]({A})", "", "", A),
        (f"[1] [doi:10.1000/182]({A})", "", "", A),
        (f"[1] [a.example/t]({A})", "", "", A),
        (f"[1] [Moreau et al.]({A})", "", "", A),
        (f"[1] [L. Moreau]({A})", "", "", A),
        (f"[1] [PDF]({A}) Moreau, L. (2014). Tides of the coast.", "", None, A),
        (f"[1] Moreau. {A}?q=[1,2)&z=1", "", None, f"{A}?q=[1,2)&z=1"),
        (f'L. Moreau, "Tides," 2014. [link]({A})', "Tides", "L. Moreau", A),
        (f"[1] [{A}]({A})", "", "", A),
        (f'L. Moreau, "Tides," 2014 (see {A}).', "Tides", "L. Moreau", A),
        (f'L. Moreau, "Tides," 2014. {A}_(sea).', "Tides", "L. Moreau", f"{A}_(sea)"),
        (f'L. Moreau, "Tides," 2014. {A}.', "Tides", "L. Moreau", A),
    ],
)
def test_a_reference_with_a_link(text, title, authors, url):
    ref = parse_reference(text)
    assert (ref.title, ref.url) == (title, url)
    assert authors is None or ref.authors == authors  # None: as good as it was


def test_two_works_behind_the_same_label_are_two_files(tmp_path):
    lines = [
        f"[1] [PDF]({A}/1) Moreau, L. (2014). Tides of the northern coast.",
        f"[2] [PDF]({A}/2) Dupont, J. (2014). A history of bread.",
    ]
    names = {_make_ref_basename(parse_reference(line)) for line in lines}
    assert len(names) == 2


@pytest.mark.parametrize("line", [f"[Home]({A}) | [Docs]({A}/docs)", f"- [Home]({A})"])
def test_a_menu_is_not_a_citation(line):
    assert plain_lines_extractor()(line) == []


def test_a_link_in_prose_keeps_its_whole_url():
    (ref,) = markdown_link_extractor()(f"See [Tides]({A}_(sea)), 2014.")
    assert (ref.title, ref.url) == ("Tides", f"{A}_(sea)")


@pytest.mark.parametrize(
    "text, found",
    [
        (f"[1] [Alpha]({A})", [(A, "Alpha")]),
        (f"[1] Moreau, [Alpha]({A})", [(A, "Alpha")]),
        (f"[1] [Alpha]({A}_(sea)).", [(f"{A}_(sea)", "Alpha")]),
        (f"[1] [{A}]({A})", [(A, A)]),
        (f"[1] Moreau, Tides. {A}", [(A, "Moreau, Tides")]),
        (f"See ({A}_(sea)), and more", [(f"{A}_(sea)", None)]),
    ],
)
def test_each_link_is_one_source(text, found):
    assert [(e.url, e.title) for e in extract_urls_from_text(text)] == found
