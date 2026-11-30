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


def test_entry_without_url_is_an_error():
    with pytest.raises(ValueError, match="title and a url"):
        number_citations("[@a]", {"a": {"title": "T"}})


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
