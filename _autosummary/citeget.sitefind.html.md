# citeget.sitefind

Find pages on a given site through a search API, keep them, open them by hand.

For sites citeget must not automate (Scribd and Everand bar bots, scrapers and
automated downloads in their terms), the useful part that is still allowed is
*finding* the page: ask a search engine for `query` restricted to the site,
keep the links in a reading list, and, if asked, open them in the user’s own
browser, where the user downloads by hand with their own account.

Nothing here talks to the target site. The only network calls go to the search
API (through [`citeget.netguard`](citeget.netguard.html.md#module-citeget.netguard)), which is an official, keyed API, never a
scraped results page.

```pycon
>>> _on_site(["https://www.scribd.com/doc/2", "https://evil.example/scribd.com"], ("scribd.com",))
['https://www.scribd.com/doc/2']
```

Seams (keyword-only on [`find_on_site()`](#citeget.sitefind.find_on_site)): `sites` (which hosts count),
`backend` (a name from [`BACKENDS`](#citeget.sitefind.BACKENDS) or any `(query, sites, limit) ->
list[dict]` callable), `limit`. A new engine is one function and one entry
in [`BACKENDS`](#citeget.sitefind.BACKENDS).

Keys come from the environment and are sent only in the request header or
query to the search API; they are never part of an error message or a saved
file. `TAVILY_API_KEY` selects Tavily; `GOOGLE_API_KEY` with
`GOOGLE_SEARCH_ENGINE_ID` selects Google’s Programmable Search JSON API.

### Module Attributes

| [`DEFAULT_SITES`](#citeget.sitefind.DEFAULT_SITES)    | Scribd (documents) and Everand (ebooks, audiobooks).                                         |
|-------------------------------------------------------------------|----------------------------------------------------------------------------------------------|
| [`DEFAULT_SHELF`](#citeget.sitefind.DEFAULT_SHELF)    | Where the reading list lives unless told otherwise.                                          |
| [`DEFAULT_OPEN_MAX`](#citeget.sitefind.DEFAULT_OPEN_MAX) | Most pages `open_in_browser` opens in one call, so a broad query cannot open dozens of tabs. |
| [`BACKENDS`](#citeget.sitefind.BACKENDS)         | Name -> (backend, environment variables it needs).                                           |

### Functions

| [`available_backends`](#citeget.sitefind.available_backends)()                              | Names of the backends whose environment variables are all set.                      |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|
| [`find_on_site`](#citeget.sitefind.find_on_site)(query, \*[, sites, limit, backend])  | Search for *query* on *sites* and return the hits that really are on them.          |
| [`google_cse_backend`](#citeget.sitefind.google_cse_backend)(query, sites, limit)           | Google's Programmable Search JSON API, with `site:` operators in the query.         |
| [`load_shelf`](#citeget.sitefind.load_shelf)([shelf])                               | The reading list: one dict per saved link, oldest first.                            |
| [`open_in_browser`](#citeget.sitefind.open_in_browser)(urls, \*[, sites, max_tabs, ...]) | Open up to *max_tabs* of *urls* in the user's default browser; return those opened. |
| [`save_hits`](#citeget.sitefind.save_hits)(hits, \*[, query, shelf])               | Append *hits* not already on the shelf; return the ones added.                      |
| [`tavily_backend`](#citeget.sitefind.tavily_backend)(query, sites, limit)               | Tavily's search API, restricted with `include_domains`.                             |

### Classes

| [`Hit`](#citeget.sitefind.Hit)(title, url[, snippet, site])   | One search result on the target site.   |
|-------------------------------------------------------------------------------------|-----------------------------------------|

### Exceptions

| [`SearchBackendError`](#citeget.sitefind.SearchBackendError)   | No usable search backend, or the backend refused the request.   |
|-----------------------------------------------------------------------|-----------------------------------------------------------------|

### citeget.sitefind.BACKENDS *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Sequence](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)], [int](https://docs.python.org/3/builtins/functions.html#int)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)]], [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), ...]]]* *= {'google': (<function google_cse_backend>, ('GOOGLE_API_KEY', 'GOOGLE_SEARCH_ENGINE_ID')), 'tavily': (<function tavily_backend>, ('TAVILY_API_KEY',))}*

Name -> (backend, environment variables it needs). Tried in this order when
no backend is named.

### citeget.sitefind.DEFAULT_OPEN_MAX *= 5*

Most pages `open_in_browser` opens in one call, so a broad query cannot
open dozens of tabs.

### citeget.sitefind.DEFAULT_SHELF *= PosixPath('~/.local/share/citeget/reading_list.jsonl')*

Where the reading list lives unless told otherwise.

### citeget.sitefind.DEFAULT_SITES *= ('scribd.com', 'everand.com')*

Scribd (documents) and Everand (ebooks, audiobooks).
They share one login and one terms-of-use page.

* **Type:**
  Hosts searched by default

### *class* citeget.sitefind.Hit(title, url, snippet='', site='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One search result on the target site.

### *exception* citeget.sitefind.SearchBackendError

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

No usable search backend, or the backend refused the request.

### citeget.sitefind.available_backends()

Names of the backends whose environment variables are all set.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### citeget.sitefind.find_on_site(query, `*`, sites=('scribd.com', 'everand.com'), limit=10, backend=None)

Search for *query* on *sites* and return the hits that really are on them.

`backend` is a name from [`BACKENDS`](#citeget.sitefind.BACKENDS), a callable
`(query, sites, limit) -> [{"title", "url", "snippet"}]`, or `None` for
the first backend whose keys are set. Duplicates (same URL) are dropped.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Hit`](#citeget.sitefind.Hit)]

### citeget.sitefind.google_cse_backend(query, sites, limit)

Google’s Programmable Search JSON API, with `site:` operators in the query.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### citeget.sitefind.load_shelf(shelf=None)

The reading list: one dict per saved link, oldest first.

A line that is not a JSON object with a string `url` (a half-written
append, a merge marker, a hand edit) is skipped, so one bad line never
makes the list unreadable.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### citeget.sitefind.open_in_browser(urls, `*`, sites=('scribd.com', 'everand.com'), max_tabs=5, opener=None)

Open up to *max_tabs* of *urls* in the user’s default browser; return those opened.

Only https URLs on *sites* are opened, each re-serialised from the parts that were checked. The page loads in the user’s own
browser and session; citeget does nothing further with it.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### citeget.sitefind.save_hits(hits, `*`, query='', shelf=None)

Append *hits* not already on the shelf; return the ones added.

The shelf is a JSON-lines file of `{title, url, snippet, site, query,
found_at, status}` (`status` is `found`; a later step may set others). It holds public links only, no cookies and no account details.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Hit`](#citeget.sitefind.Hit)]

### citeget.sitefind.tavily_backend(query, sites, limit)

Tavily’s search API, restricted with `include_domains`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]
