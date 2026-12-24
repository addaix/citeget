# CLAUDE.md — citeget

## What is citeget?

A toolkit for finding, acquiring, and managing academic references. Designed
for AI agents (Claude Code skills) and humans (CLI + Python API).

**Three main capabilities:**

1. **General fetch** — any URL(s) saved as Markdown (default), PDF, or
   original bytes. Standalone or as a fallback when academic strategies
   miss. See `citeget/fetch.py`.
2. **Reference acquisition** — given a document with academic citations,
   download PDFs via direct URL, arxiv, libgen, or sci-hub. Falls back to
   the general `fetch` for non-paper URLs.
3. **Article publication** — journal profiling, pre-submission checking,
   formatting, and submission preparation (via Claude skills).

## Package structure

```
citeget/
├── __init__.py              # Public API
├── cli.py                   # CLI: search, download, get-book, acquire, fetch, check-mirrors
├── __main__.py              # python -m citeget
├── core.py                  # Libgen search & download (requires playwright)
├── names.py                 # Author-name parsing (SSOT for surnames/APA)
├── rank.py                  # Score results against a requested title+author
├── validate.py              # Is this file really the book we asked for?
├── acquire_references.py    # Multi-strategy academic-reference acquisition
├── resolve.py               # Composable resolver/downloader/strategy registries
├── fetch.py                 # General URL → file (md/pdf/original) routing
├── content.py               # Main-article extraction (extractor seam) + Wayback cleanup
├── netguard.py              # SSRF guard: every outbound HTTP request goes through it
├── joblimit.py              # Per-owner cap on concurrent acquisitions (flock slots)
├── openaccess.py            # `lookup`: one search over the open sources, merged; borrow/buy pointers
├── delivery.py              # `get`: resumable download of one Work, whole-file and right-title checks
├── sitefind.py              # Find pages on a site (Scribd/Everand) via a search API; reading list; open in browser
├── extract.py               # Reference-text parsers
├── data/                    # Reference docs
└── article_pub/             # Article publication toolkit
    ├── data/journal_profiles.json
    └── scripts/             # check_article, word_count, extract_references
```

## Dependencies

- `playwright` — headless browser for libgen (JS-rendered pages)
- `requests` + `beautifulsoup4` — direct downloads, sci-hub
- `requests` (through `netguard`) + `markdownify` — general fetch (HTML→Markdown). `markdownify` is MIT;
  the previous converter (`html2text`) is GPL-3.0-or-later and was dropped so that
  an Apache-2.0 package pulls no copyleft code.
- `cw` — CLI dispatch
- `pypdf` — PDF page count, used to reject excerpts posing as full books
- `pdfkit` (optional, `[fetch]` extra) + `wkhtmltopdf` system binary — HTML→PDF

Install playwright browsers: `python -m playwright install chromium`

## Skills (real files in `skills/`, symlinked from `.claude/skills/`)

| Skill | Purpose |
|-------|---------|
| `open-lookup` | One search over the open sources of books and articles, then download the chosen one |
| `fetch-resources` | Download arbitrary URLs as Markdown / PDF (general) |
| `acquire-references` | Bulk-acquire PDFs for academic references in a document |
| `add-references` | Find and add citations/sources to a piece of written content |
| `get-books` | Acquire one copy of each book in a list of titles (ranked + validated) |
| `research-topic` | Deep literature research for article writing |
| `review-article` | Expert peer-review style critique |
| `check-submission-fit` | Journal venue recommendation |
| `format-for-journal` | Reformat draft for target journal |
| `prepare-submission` | Full submission package generation |

## Key patterns

- **Scribd and Everand are find-only.** Their terms of use bar bots, scrapers and automated download (even for subscribers), and plain HTTP gets a bot "Client Challenge". `citeget find` asks a keyed search API (Tavily, Google Programmable Search) for pages on those hosts and never contacts them; the owner downloads by hand in their own browser. Do not add a Scribd/Everand fetcher, a logged-in browser source, or anything that reuses a cleared challenge: that is the owner's decision, not a default. Search results are untrusted: every URL is checked (https, host equals the site or a subdomain) before it is saved or opened. Research: the annals page named in the ledger `citeget-scribd`.
- **`lookup`/`get` use open sources only**: `openaccess.py` and `delivery.py` never contact libgen or sci-hub (`test_no_shadow_library_is_contacted_whatever_is_asked`), and never fall back to `resolve.py`'s default chain.
- **An Internet Archive licence field proves nothing**: uploaders mark textbooks "public domain". `_ia_access` calls an item open only when a library's collection holds it *and* its age, rights field or licence says it is free; the rest is `unverified`, and an open row never carries an unverified file. Widen `IA_LIBRARY_COLLECTIONS`, not the rule.
- **Ask each source by its sanctioned route**: Gutenberg by its catalogue file (robots.txt bars its search), Standard Ebooks by its GitHub organisation (its feed is for members), DOAB/OAPEN through OpenAlex (their API admits known addresses only). OAPEN, DOAB, CORE and Standard Ebooks answer a program's page or file requests with a browser check or a web page: give the person the link, do not work around it.
- File naming: `{title} ({authors_apa7}, {year}).pdf`
- Work dir resolution: from reference file, full path, or bare name
- Rate limiting: 2s default between operations
- Idempotent: existing downloads are skipped automatically — but only after
  re-validating, so a stub left by a failed attempt can't become permanent
- Downloads land on a temp path and are moved into place only once valid
- Libgen `get.php` keys are single-use: claim the download on the first
  attempt (`page.goto` raising "Download is starting" is success, not failure)
- Validation policy is injected, not hardcoded: `DEFAULT_POLICY` (integrity)
  vs `BOOK_POLICY` (adds page-count/markup depth checks — wrong for articles)
- `fetch` keeps the **main content** by default (`content="full"` for the whole page); the extractor is a strategy (`"readability-lite"`, `"trafilatura"`, or any `html -> html` callable). Its real-page fixtures are pages with the prose replaced by same-length filler: regenerate with `tests/fixtures/pages/make_fixtures.py`, never commit whole articles.
- `fetch` output files are owned by a URL: the `<!-- Source: -->` header (not the filename) is what `skip_existing` and collision handling check, so keep it the first line of every `.md`. Non-Markdown files carry no such record (#32).
- **Libgen returns spurious empty result sets** (~1 run in 4 for a query with
  real matches). Defended in three layers — retry per mirror, require two
  mirrors to agree, then `get_book` re-runs the whole search. Never treat one
  empty answer as "not there", in code or in a message to the user. The skills
  say this too; keep them in sync if the defence changes.
- **Never call `requests.get` / `httpx` directly.** Use `citeget.netguard.get`
  (or `guarded_session`): it refuses non-public destinations at connect time,
  on every redirect hop, and is what makes the hosted app safe from SSRF.
  `wkhtmltopdf` is never given a URL while the guard is on; it renders
  fetched HTML offline. Opt-out for desktops: `CITEGET_ALLOW_PRIVATE_NETWORK=1`.
- **The browser has no network of its own.** `_create_browser_context` launches
  Chromium via `netguard.launch_guarded_chromium`: a dead proxy (loopback bypass
  removed), service workers blocked, WebSockets never connected, and a
  `context.route("**/*")` that fetches every request through netguard and
  fulfills it (redirects are followed in Python: a route only sees the first
  URL of a chain). Navigate with `core._goto` (refuses `file:`/`data:`), and
  never use `page.request`, which bypasses routes.
