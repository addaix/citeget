"""Find pages on a given site through a search API, keep them, open them by hand.

For sites citeget must not automate (Scribd and Everand bar bots, scrapers and
automated downloads in their terms), the useful part that is still allowed is
*finding* the page: ask a search engine for ``query`` restricted to the site,
keep the links in a reading list, and, if asked, open them in the user's own
browser, where the user downloads by hand with their own account.

Nothing here talks to the target site. The only network calls go to the search
API (through :mod:`citeget.netguard`), which is an official, keyed API, never a
scraped results page.

>>> _on_site(["https://www.scribd.com/doc/2", "https://evil.example/scribd.com"], ("scribd.com",))
['https://www.scribd.com/doc/2']

Seams (keyword-only on :func:`find_on_site`): ``sites`` (which hosts count),
``backend`` (a name from :data:`BACKENDS` or any ``(query, sites, limit) ->
list[dict]`` callable), ``limit``. A new engine is one function and one entry
in :data:`BACKENDS`.

Keys come from the environment and are sent only in the request header or
query to the search API; they are never part of an error message or a saved
file. ``TAVILY_API_KEY`` selects Tavily; ``GOOGLE_API_KEY`` with
``GOOGLE_SEARCH_ENGINE_ID`` selects Google's Programmable Search JSON API.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from citeget import netguard

#: Hosts searched by default: Scribd (documents) and Everand (ebooks, audiobooks).
#: They share one login and one terms-of-use page.
DEFAULT_SITES = ("scribd.com", "everand.com")

#: Where the reading list lives unless told otherwise.
DEFAULT_SHELF = Path("~/.local/share/citeget/reading_list.jsonl")

#: Most pages ``open_in_browser`` opens in one call, so a broad query cannot
#: open dozens of tabs.
DEFAULT_OPEN_MAX = 5

DEFAULT_LIMIT = 10
MAX_LIMIT = 100  # Google's API stops at 100 results per query
_TIMEOUT = 30
_UNSAFE_CHARS = re.compile(r"[\x00-\x20\x7f\\]")  # control chars, whitespace, backslash
_HOSTNAME = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$")


class SearchBackendError(RuntimeError):
    """No usable search backend, or the backend refused the request."""


@dataclass(frozen=True)
class Hit:
    """One search result on the target site."""

    title: str
    url: str
    snippet: str = ""
    site: str = ""


def _clean_url(url: str, sites: Sequence[str]) -> str:
    """The URL as it may be opened, or ``""`` if it may not.

    Accepts only an https URL with no whitespace, control character or
    backslash, no userinfo, no port other than 443, and a parsed host equal to
    one of *sites* or a subdomain. Returns it re-serialised from its parts, so
    what is opened is what was checked.
    """
    if not isinstance(url, str) or _UNSAFE_CHARS.search(url):
        return ""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return ""
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or port not in (None, 443)
    ):
        return ""
    if not any(host == s or host.endswith("." + s) for s in sites):
        return ""
    return urlunsplit(("https", host, parts.path, parts.query, ""))


def _host_matches(url: str, sites: Sequence[str]) -> bool:
    return bool(_clean_url(url, sites))


def _on_site(urls: Iterable[str], sites: Sequence[str]) -> list[str]:
    """Keep only https URLs whose host is one of *sites* or a subdomain of one.

    Search results are untrusted data: a result may name a lookalike host, and
    these URLs may be opened in the user's browser, so the check is on the
    parsed host, never on a substring.
    """
    return [c for c in (_clean_url(u, sites) for u in urls) if c]


# ---------------------------------------------------------------------------
# Backends: (query, sites, limit) -> list of {"title", "url", "snippet"}
# ---------------------------------------------------------------------------


def _call_json(service: str, method: str, url: str, **kwargs) -> dict:
    """One guarded request to a search API; every failure becomes a SearchBackendError.

    The message names the service and the kind of failure, never the URL: a
    ``requests`` exception text carries the full URL, query string and key
    included, so it must not reach a terminal, a log or a bug report.
    """
    try:
        resp = netguard.request(method, url, timeout=_TIMEOUT, **kwargs)
        if resp.status_code != 200:
            raise SearchBackendError(f"{service} answered HTTP {resp.status_code}")
        body = resp.json()
    except SearchBackendError:
        raise
    except Exception as exc:
        raise SearchBackendError(f"{type(exc).__name__} reaching {service}") from None
    if not isinstance(body, dict):
        raise SearchBackendError(f"{service} answered with an unexpected body")
    return body


def tavily_backend(query: str, sites: Sequence[str], limit: int) -> list[dict]:
    """Tavily's search API, restricted with ``include_domains``."""
    key = os.environ.get("TAVILY_API_KEY", "")
    if not key:
        raise SearchBackendError("TAVILY_API_KEY is not set")
    body = _call_json(
        "Tavily",
        "POST",
        "https://api.tavily.com/search",
        json={
            "query": query,
            "include_domains": list(sites),
            "max_results": max(1, min(limit, 20)),
            "search_depth": "basic",
        },
        headers={"Authorization": f"Bearer {key}"},
    )
    return [
        {
            "title": r.get("title", ""),
            "url": r.get("url", ""),
            "snippet": r.get("content", ""),
        }
        for r in (body.get("results") or [])
        if isinstance(r, dict)
    ]


def google_cse_backend(query: str, sites: Sequence[str], limit: int) -> list[dict]:
    """Google's Programmable Search JSON API, with ``site:`` operators in the query."""
    key = os.environ.get("GOOGLE_API_KEY", "")
    cx = os.environ.get("GOOGLE_SEARCH_ENGINE_ID", "")
    if not (key and cx):
        raise SearchBackendError(
            "GOOGLE_API_KEY and GOOGLE_SEARCH_ENGINE_ID are not both set"
        )
    scoped = f"{query} ({' OR '.join(f'site:{s}' for s in sites)})"
    out: list[dict] = []
    limit = max(1, min(limit, MAX_LIMIT))
    for start in range(1, limit + 1, 10):  # the API pages by 10
        body = _call_json(
            "Google Programmable Search",
            "GET",
            "https://www.googleapis.com/customsearch/v1",
            params={
                "key": key,
                "cx": cx,
                "q": scoped,
                "num": min(10, limit - len(out)),
                "start": start,
            },
        )
        items = [i for i in (body.get("items") or []) if isinstance(i, dict)]
        out += [
            {
                "title": i.get("title", ""),
                "url": i.get("link", ""),
                "snippet": i.get("snippet", ""),
            }
            for i in items
        ]
        if len(items) < 10 or len(out) >= limit:
            break
    return out


#: Name -> (backend, environment variables it needs). Tried in this order when
#: no backend is named.
BACKENDS: dict[
    str, tuple[Callable[[str, Sequence[str], int], list[dict]], tuple[str, ...]]
] = {
    "tavily": (tavily_backend, ("TAVILY_API_KEY",)),
    "google": (google_cse_backend, ("GOOGLE_API_KEY", "GOOGLE_SEARCH_ENGINE_ID")),
}


def available_backends() -> list[str]:
    """Names of the backends whose environment variables are all set."""
    return [
        n for n, (_, env) in BACKENDS.items() if all(os.environ.get(v) for v in env)
    ]


def _resolve_backend(backend) -> Callable[[str, Sequence[str], int], list[dict]]:
    if callable(backend):
        return backend
    if backend:
        try:
            return BACKENDS[backend][0]
        except KeyError:
            raise SearchBackendError(
                f"unknown search backend {backend!r}; known: {', '.join(BACKENDS)}"
            ) from None
    names = available_backends()
    if not names:
        needs = "; ".join(f"{n}: {' + '.join(env)}" for n, (_, env) in BACKENDS.items())
        raise SearchBackendError(
            f"no search backend is configured. Set the environment variables for one of ({needs})."
        )
    return BACKENDS[names[0]][0]


# ---------------------------------------------------------------------------
# Find, keep, open
# ---------------------------------------------------------------------------


def find_on_site(
    query: str,
    *,
    sites: Sequence[str] = DEFAULT_SITES,
    limit: int = DEFAULT_LIMIT,
    backend: str | Callable | None = None,
) -> list[Hit]:
    """Search for *query* on *sites* and return the hits that really are on them.

    ``backend`` is a name from :data:`BACKENDS`, a callable
    ``(query, sites, limit) -> [{"title", "url", "snippet"}]``, or ``None`` for
    the first backend whose keys are set. Duplicates (same URL) are dropped.
    """
    limit = max(1, min(limit, MAX_LIMIT))
    raw = _resolve_backend(backend)(query, tuple(sites), limit)
    seen: set[str] = set()
    hits: list[Hit] = []
    for r in raw:
        url = (r.get("url") or "").strip()
        if url in seen or not _host_matches(url, sites):
            continue
        seen.add(url)
        host = (urlsplit(url).hostname or "").lower()
        site = next((s for s in sites if host == s or host.endswith("." + s)), host)
        hits.append(
            Hit(
                title=(r.get("title") or "").strip(),
                url=url,
                snippet=(r.get("snippet") or "").strip(),
                site=site,
            )
        )
    return hits[:limit]


def _shelf_path(shelf) -> Path:
    return Path(shelf or DEFAULT_SHELF).expanduser()


def load_shelf(shelf=None) -> list[dict]:
    """The reading list: one dict per saved link, oldest first.

    A line that is not a JSON object with a string ``url`` (a half-written
    append, a merge marker, a hand edit) is skipped, so one bad line never
    makes the list unreadable.
    """
    path = _shelf_path(shelf)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("url"), str):
            rows.append(row)
    return rows


def save_hits(hits: Iterable[Hit], *, query: str = "", shelf=None) -> list[Hit]:
    """Append *hits* not already on the shelf; return the ones added.

    The shelf is a JSON-lines file of ``{title, url, snippet, site, query,
    found_at, status}`` (``status`` is ``found``; a later step may set others). It holds public links only, no cookies and no account details.
    """
    path = _shelf_path(shelf)
    known = {r["url"] for r in load_shelf(path)}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    added = []
    for h in hits:
        if h.url not in known:
            known.add(h.url)
            added.append(h)
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            for h in added:
                f.write(
                    json.dumps(
                        {
                            **asdict(h),
                            "query": query,
                            "found_at": now,
                            "status": "found",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
    return added


def open_in_browser(
    urls: Iterable[str],
    *,
    sites: Sequence[str] = DEFAULT_SITES,
    max_tabs: int = DEFAULT_OPEN_MAX,
    opener: Callable[[str], object] | None = None,
) -> list[str]:
    """Open up to *max_tabs* of *urls* in the user's default browser; return those opened.

    Only https URLs on *sites* are opened, each re-serialised from the parts that were checked. The page loads in the user's own
    browser and session; citeget does nothing further with it.
    """
    if opener is None:
        import webbrowser

        opener = webbrowser.open_new_tab
    opened = []
    for url in _on_site(urls, sites)[: max(0, max_tabs)]:
        opener(url)
        opened.append(url)
    return opened
