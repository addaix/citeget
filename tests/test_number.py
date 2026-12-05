"""Tests for citeget.number: keyed citations -> Vancouver numbers + REFERENCES."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from citeget.number import UnknownCitationKey, number_citations, number_file

ROOT = Path(__file__).resolve().parents[1]  # so `-m citeget` runs this checkout

ENV = {**os.environ, "PYTHONPATH": str(ROOT)}

REG = {
    "a": ["Alpha", "https://a.example", "opened"],
    "b": {"title": "Beta", "url": "https://b.example"},
    "c": ["Gamma", "https://c.example", "never cited"],
}


def test_numbers_by_first_citation_and_reuses_repeats():
    r = number_citations("X [@b]. Y [@a; @b]. Z [@a].", REG)
    assert r.text.startswith("X [1]. Y [2][1]. Z [2].")
    assert r.order == ["b", "a"]
    assert "[1] [Beta](https://b.example)\n" in r.text
    assert "[2] [Alpha](https://a.example) (opened)" in r.text
    assert "\n## REFERENCES\n" in r.text


def test_unused_keys_are_listed():
    assert number_citations("[@a]", REG).unused == ["b", "c"]


def test_unknown_key_fails_naming_it():
    with pytest.raises(UnknownCitationKey, match="nope"):
        number_citations("see [@a; @nope]", REG)


def test_every_body_number_has_a_reference_line():
    import re

    r = number_citations("[@a] [@b; @c] [@a]", REG)
    body, refs = r.text.split("## REFERENCES")
    used = set(re.findall(r"\[(\d+)\]", body))
    listed = set(re.findall(r"^\[(\d+)\] ", refs, re.MULTILINE))
    assert used == listed == {"1", "2", "3"}


def test_fenced_code_is_left_alone():
    r = number_citations("```\n[@zzz]\n```\n[@a]\n", REG)
    assert "[@zzz]" in r.text and r.order == ["a"]


def test_existing_references_heading_is_refused():
    with pytest.raises(ValueError, match="already"):
        number_citations("[@a]\n\n## REFERENCES\n", REG)


def test_seams():
    r = number_citations(
        "[@a; @b]",
        REG,
        format_numbers=lambda ns: "[" + ", ".join(map(str, ns)) + "]",
        line_template="{n}. {title} <{url}>",
        heading="## Sources",
    )
    assert r.text.startswith("[1, 2]") and "1. Alpha <https://a.example>" in r.text
    assert "## Sources" in r.text


def test_entry_without_url_is_listed_without_a_link():
    r = number_citations("[@a] [@b].", {"a": {"title": "A book"}, "b": ["Letter", "", "1998"]})
    assert "[1] A book\n" in r.text
    assert "[2] Letter (1998)\n" in r.text
    assert "](" not in r.text


def test_citation_is_used_verbatim_and_wins_over_title_and_url():
    ref = "Doe J. A *book*. Oslo: Press; 2020. https://x.example/a_b"
    entry = {"citation": ref, "title": "ignored", "url": "https://u.example", "note": "n"}
    r = number_citations("[@a]", {"a": entry})
    assert f"[1] {ref}\n" in r.text
    assert "ignored" not in r.text and "u.example" not in r.text and "(n)" not in r.text


def test_citation_alone_is_enough_and_a_mixed_registry_numbers_in_order():
    reg = {"c": {"citation": "Full string."}, "l": REG["b"], "n": {"title": "Plain"}}
    r = number_citations("[@c; @l; @n]", reg)
    assert r.text.endswith("[1] Full string.\n\n[2] [Beta](https://b.example)\n\n[3] Plain\n")


def test_plain_and_citation_templates_are_seams():
    r = number_citations(
        "[@a] [@b]",
        {"a": {"title": "T"}, "b": {"citation": "C"}},
        plain_template="{n}. {title}",
        citation_template="{n}. {citation}",
    )
    assert "1. T\n" in r.text and "2. C\n" in r.text


def test_the_old_workaround_still_works():
    reg = {"a": {"title": "Full string", "url": "-"}}
    r = number_citations("[@a]", reg, line_template="{n}. {title}")
    assert "1. Full string" in r.text


def test_entry_without_title_or_citation_is_an_error():
    with pytest.raises(ValueError, match="needs a title"):
        number_citations("[@a]", {"a": {"url": "https://a.example"}})


def test_files_and_cli(tmp_path):
    (tmp_path / "d.md").write_text("Hi [@b].\n")
    (tmp_path / "r.json").write_text(json.dumps(REG))
    out = tmp_path / "o.md"
    number_file(tmp_path / "d.md", tmp_path / "r.json", out)
    assert "[1] [Beta]" in out.read_text()
    cli = [sys.executable, "-m", "citeget", "number", str(tmp_path / "d.md"), str(tmp_path / "r.json")]
    ok = subprocess.run(cli, capture_output=True, text=True, env=ENV)
    assert ok.returncode == 0 and "Hi [1]." in ok.stdout and "not cited: a, c" in ok.stderr
    (tmp_path / "bad.md").write_text("[@nope]")
    bad = subprocess.run(cli[:4] + [str(tmp_path / "bad.md"), str(tmp_path / "r.json")], capture_output=True, text=True, env=ENV)
    assert bad.returncode == 1 and "nope" in bad.stderr


def test_a_bare_string_is_a_citation_and_bad_entries_are_named():
    r = number_citations("[@a]", {"a": "  Full reference.  "})
    assert r.text.endswith("[1] Full reference.\n")
    with pytest.raises(ValueError, match="needs a title"):
        number_citations("[@a]", {"a": []})
    with pytest.raises(ValueError, match="needs a title"):
        number_citations("[@a]", {"a": {"citation": "  "}})
    with pytest.raises(TypeError, match="'a'"):
        number_citations("[@a]", {"a": None})
    assert "[1] 0 (0)" in number_citations("[@a]", {"a": {"title": 0, "note": 0}}).text
