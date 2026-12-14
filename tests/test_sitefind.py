"""Finding pages on a site through a search API: host checks, backends, shelf, opening.

No test dials out: the backends are exercised with ``netguard.request`` replaced
by a table, and the browser opener is a list's ``append``.
"""

import json

import pytest

from citeget import netguard, sitefind
from citeget.sitefind import Hit, SearchBackendError

SCRIBD = "https://www.scribd.com/document/1/a"
EVERAND = "https://www.everand.com/book/2/b"


class FakeResp:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload


@pytest.fixture
def no_keys(monkeypatch):
    for v in ("TAVILY_API_KEY", "GOOGLE_API_KEY", "GOOGLE_SEARCH_ENGINE_ID"):
        monkeypatch.delenv(v, raising=False)


def raw(*urls):
    return lambda q, sites, limit: [{"title": f"t{i}", "url": u, "snippet": "s"} for i, u in enumerate(urls)]


@pytest.mark.parametrize(
    "url,ok",
    [
        (SCRIBD, True),
        ("https://scribd.com/doc/2", True),
        ("http://www.scribd.com/doc/2", False),  # not https
        ("https://evil.example/scribd.com", False),  # substring is not the host
        ("https://scribd.com.evil.example/x", False),
        ("https://notscribd.com/x", False),
        ("javascript:alert(1)", False),
    ],
)
def test_only_https_urls_on_the_site_pass(url, ok):
    assert sitefind._on_site([url], ("scribd.com",)) == ([url] if ok else [])


def test_find_drops_off_site_and_duplicate_results():
    hits = sitefind.find_on_site(
        "x", backend=raw(SCRIBD, SCRIBD, "https://evil.example/scribd.com", EVERAND)
    )
    assert [h.url for h in hits] == [SCRIBD, EVERAND]
    assert [h.site for h in hits] == ["scribd.com", "everand.com"]


def test_find_respects_the_limit():
    urls = [f"https://www.scribd.com/doc/{i}" for i in range(6)]
    assert len(sitefind.find_on_site("x", backend=raw(*urls), limit=3)) == 3


def test_no_configured_backend_says_what_to_set(no_keys):
    with pytest.raises(SearchBackendError, match="TAVILY_API_KEY"):
        sitefind.find_on_site("x")


def test_unknown_backend_names_the_known_ones():
    with pytest.raises(SearchBackendError, match="tavily"):
        sitefind.find_on_site("x", backend="nope")


def test_default_backend_is_the_first_whose_keys_are_set(monkeypatch, no_keys):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("GOOGLE_SEARCH_ENGINE_ID", "c")
    assert sitefind.available_backends() == ["google"]
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    assert sitefind.available_backends() == ["tavily", "google"]


def test_tavily_restricts_domains_and_keeps_the_key_in_the_header(monkeypatch, no_keys):
    monkeypatch.setenv("TAVILY_API_KEY", "SECRET-KEY")
    seen = {}

    def fake(method, url, **kw):
        seen.update(method=method, url=url, **kw)
        return FakeResp({"results": [{"title": "T", "url": SCRIBD, "content": "c"}]})

    monkeypatch.setattr(netguard, "request", fake)
    hits = sitefind.find_on_site("deep learning book", backend="tavily")
    assert hits == [Hit("T", SCRIBD, "c", "scribd.com")]
    assert seen["json"]["include_domains"] == ["scribd.com", "everand.com"]
    assert "SECRET-KEY" not in json.dumps(seen["json"])
    assert seen["headers"]["Authorization"] == "Bearer SECRET-KEY"


def test_backend_error_does_not_leak_the_key(monkeypatch, no_keys):
    monkeypatch.setenv("TAVILY_API_KEY", "SECRET-KEY")
    monkeypatch.setattr(netguard, "request", lambda *a, **k: FakeResp({}, status=401))
    with pytest.raises(SearchBackendError) as e:
        sitefind.find_on_site("x", backend="tavily")
    assert "SECRET-KEY" not in str(e.value) and "401" in str(e.value)


def test_google_scopes_the_query_with_site_operators(monkeypatch, no_keys):
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setenv("GOOGLE_SEARCH_ENGINE_ID", "c")
    seen = {}

    def fake(method, url, **kw):
        seen.update(kw)
        return FakeResp({"items": [{"title": "T", "link": SCRIBD, "snippet": "s"}]})

    monkeypatch.setattr(netguard, "request", fake)
    assert sitefind.find_on_site("moore chasm", backend="google")[0].url == SCRIBD
    assert seen["params"]["q"] == "moore chasm (site:scribd.com OR site:everand.com)"


def test_shelf_appends_only_new_links(tmp_path):
    shelf = tmp_path / "list.jsonl"
    a, b = Hit("A", SCRIBD, "", "scribd.com"), Hit("B", EVERAND, "", "everand.com")
    assert sitefind.save_hits([a], query="q1", shelf=shelf) == [a]
    assert sitefind.save_hits([a, b], query="q2", shelf=shelf) == [b]
    rows = sitefind.load_shelf(shelf)
    assert [r["url"] for r in rows] == [SCRIBD, EVERAND]
    assert rows[1]["query"] == "q2" and "found_at" in rows[1]


def test_missing_shelf_is_empty(tmp_path):
    assert sitefind.load_shelf(tmp_path / "none.jsonl") == []


def test_open_is_capped_and_refuses_off_site_urls():
    opened = []
    urls = ["https://evil.example/x"] + [f"https://www.scribd.com/doc/{i}" for i in range(9)]
    got = sitefind.open_in_browser(urls, max_tabs=3, opener=opened.append)
    assert got == opened and len(opened) == 3 and all("scribd.com" in u for u in opened)


def test_cli_find_saves_and_prints_without_network(monkeypatch, tmp_path, capsys):
    from citeget import cli

    monkeypatch.setattr(
        sitefind, "find_on_site", lambda q, **kw: [Hit("Book", SCRIBD, "", "scribd.com")]
    )
    cli.find("moore", shelf=str(tmp_path / "s.jsonl"))
    out = capsys.readouterr().out
    assert SCRIBD in out and "Saved 1 new link" in out
    cli.find("moore", shelf=str(tmp_path / "s.jsonl"))
    assert "Saved 0 new link(s)" in capsys.readouterr().out


def test_cli_find_without_keys_exits_with_a_message(no_keys, capsys):
    from citeget import cli

    with pytest.raises(SystemExit):
        cli.find("x")
    assert "no search backend is configured" in capsys.readouterr().err
