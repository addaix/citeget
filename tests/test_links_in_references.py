"""References and source lists written as Markdown links, and URLs inside brackets."""

import pytest

from citeget.acquire_references import parse_reference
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
        (f'L. Moreau, "Tides," 2014. [link]({A})', "Tides", "L. Moreau", A),
        (f"[1] [{A}]({A})", "", "", A),
        (f'L. Moreau, "Tides," 2014 (see {A}).', "Tides", "L. Moreau", A),
        (f'L. Moreau, "Tides," 2014. {A}_(sea).', "Tides", "L. Moreau", f"{A}_(sea)"),
        (f'L. Moreau, "Tides," 2014. {A}.', "Tides", "L. Moreau", A),
    ],
)
def test_a_reference_with_a_link(text, title, authors, url):
    ref = parse_reference(text)
    assert (ref.title, ref.authors, ref.url) == (title, authors, url)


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
