# citeget

Find, acquire, and manage academic references — for AI agents and humans.

`citeget` automates the tedious work of tracking down PDFs for academic papers. Point it at a document with a references section, and it will try every available source — direct URLs, arxiv, Library Genesis, Sci-Hub — to download each one.

It also handles the more general case: any list of URLs (blog posts, docs, specs, product pages) saved as Markdown or PDF — useful when references aren’t peer-reviewed papers. See [`citeget fetch`]() below.

## Install

```bash
pip install citeget
python -m playwright install chromium   # one-time browser setup
```

## Quick start

### CLI

```bash
# Search for papers
citeget search "graph theory" --topic articles

# Download top results
citeget download "python programming" --download-dir ~/papers --max-downloads 3

# Or get one copy of a *specific* book: ranked against title + author,
# validated as a complete book, next candidate tried if it isn't one
citeget get-book "Crossing the Chasm" --authors "Geoffrey A. Moore" --download-dir ~/books

# Check which libgen mirrors are healthy today
citeget check-mirrors

# Acquire all references from a document (academic mode)
citeget acquire my_paper.md

# Fetch arbitrary URLs — markdown by default, pdf if you ask for it
citeget fetch "https://example.com/article" --output-dir ~/Downloads/refs
citeget fetch refs.md --prefer md   # accepts a file with URLs in any form
```

The `acquire` command reads the references section, resolves a working directory, and downloads every reference it can find:

```default
$ citeget acquire paper.md
Parsed 34 references
Work dir: paper -- acquired_references/

Skipping 5 already-downloaded reference(s):
  [1] Efficiently modeling long sequences...
  [3] High-speed parallel architectures...
        -> (To re-download, rename or move the existing file.)

[1/29] Ref [2]: A two-step computation of cyclic redundancy code...
  SUCCESS (libgen_articles) -> references/A two-step computation... (Glaise, 1997).pdf
[2/29] Ref [4]: High-speed parallel LFSR architectures...
  SUCCESS (libgen_articles) -> references/High-speed parallel... (Hu et al., 2017).pdf
...

Acquired: 30/34
Output: paper -- acquired_references/
```

Output files:

- `references/` — downloaded PDFs, named `{title} ({authors}, {year}).pdf`
- `references.md` — all acquired references with clickable local links
- `{datetime}_missed_references.md` — what couldn’t be found and why
- `{datetime}__acquisition_log.txt` — every search attempt (TSV)

### Numbering keyed citations

Cite by key in a Markdown draft (`[@rc26]`, `[@a; @b]`), keep a registry of `key: {title, url, note}` (JSON; YAML too if `pyyaml` is installed; `url` is optional, and a `citation` string (or a bare string entry) is used verbatim for a source you already hold formatted; the list then mixes linked and plain lines), and let one command number them in order of first citation (a repeated source reuses its number) and append a REFERENCES section of named hyperlinks. Moving a paragraph never breaks a number. An unknown key is an error; registry entries never cited are listed.

```bash
citeget number draft.md refs.json --output report.md
```

```python
from citeget.number import number_citations

out = number_citations(
    "Games are hits-driven [@a]. Prices vary [@b; @a].",
    {
        "a": ["Alpha report", "https://a.example", "opened"],
        "b": {"title": "Beta", "url": "https://b.example"},
    },
)
print(
    out.text
)  # "... [1]. ... [2][1].", then ## REFERENCES with [1] [Alpha report](https://a.example) (opened) ...
print(out.unused)  # registry keys never cited
```

The citation pattern, the number format, the reference-line template and the heading are keyword arguments.

### Finding Scribd and Everand pages (you download by hand)

Scribd and Everand bar bots and automated downloads in their terms, so citeget does not log in to them or download from them. What it does is the finding: ask a search API for your query restricted to those sites, keep the links, and open them in your own browser, where you click Download with your own account.

```bash
citeget find "Crossing the Chasm Geoffrey Moore"          # prints hits, adds them to the reading list
citeget find "crossing the chasm" --open                  # also opens the top hits (max 5 tabs) in your browser
citeget find "cardiac MRI protocol" --site scribd.com --limit 20
citeget shelf                                             # the saved list; `shelf --open` opens the newest
```

Needs one search key in the environment: `TAVILY_API_KEY` (default), or `GOOGLE_API_KEY` with `GOOGLE_SEARCH_ENGINE_ID` (`--backend google`). The list is `~/.local/share/citeget/reading_list.jsonl`: public links only, no cookies or account details. `--site` takes any host, so the same command finds pages on other sites you prefer to download by hand.

### Search the open sources, download the one you choose

One search by title, author, DOI, arXiv id or ISBN, over the open sources of books and articles together; then one command to download a result:

```bash
citeget lookup "pride and prejudice austen"
citeget get 1 --to ~/books                       # number 1 of that list
citeget get 10.1371/journal.pone.0115069         # or straight from a DOI, arXiv id, ISBN or clear title
```

It asks OpenAlex, Unpaywall, arXiv, Semantic Scholar, CORE, DOAB/OAPEN, Project Gutenberg, Standard Ebooks, the Internet Archive and Open Library (never libgen or sci-hub), and shows one row per work:

| Shown        | Means                                                                                                                                                 |
|--------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|
| `OPEN`       | a file is offered freely by a publisher, a repository or a library                                                                                    |
| `OPEN page`  | open, but only a page to open in your browser is known                                                                                                |
| `UNVERIFIED` | an Internet Archive upload by a member of the public: nobody checked its rights, whatever licence it shows. Downloaded only with `--allow-unverified` |
| `BORROW`     | a library loan, not a download                                                                                                                        |
| `not open`   | no open copy was found                                                                                                                                |

When the best match is not open, it prints where to borrow it or buy it. A source that did not answer is named under the list, so a short list is not mistaken for a complete one.

`get` checks each file before it keeps it: its size, its checksum when the source has one, that a PDF’s pages can be counted or an EPUB’s parts read back, and that the title, DOI or arXiv id stands in it. A file that fails is refused and the next copy tried. What it could not check, for instance the title of a scan with no text, it says. Interrupted? Run the same command again: it goes on from where it stopped.

No key or account is needed. Optional settings: `UNPAYWALL_EMAIL` (Unpaywall is skipped without a contact address), `OPENALEX_API_KEY`, `SEMANTIC_SCHOLAR_API_KEY`, `CORE_API_KEY` (higher rate limits), `CITEGET_DATA_DIR` (default `~/.local/share/citeget`) and `CITEGET_TORRENT_COMMAND`, a command that downloads a `.torrent` address given as its last argument and prints JSON (`complete`, `files`), used by `get --torrent` for Internet Archive items.

```python
from citeget import lookup, obtain, where_else

found = lookup("open access humanities eve", kind="book")
work = found.works[0]
if work.access == "open":
    print(obtain(work, "~/books").path)
else:
    print(where_else(work))
```

Add a source with `register_source(name, function)`; a source is a function `(query, limit) -> list[Work]`.

### Python API

```python
from citeget import search, search_and_download

# Search and get metadata
results = search("machine learning", topic="articles")
for r in results[:3]:
    print(f"{r['title'][:60]}  ({r['year']})")

# One-shot search + download
search_and_download("python programming", download_dir="~/papers", max_downloads=5)
```

### Getting a specific book

`search_and_download` takes libgen’s own ordering, which for a known title is usually the same book in several formats, interleaved with summaries and download-spam listings. When you want *one copy of one book*, use `get_book`:

```python
from citeget import get_book

path = get_book(
    "Crossing the Chasm", authors="Geoffrey A. Moore", download_dir="~/books"
)
```

It ranks every result against the title and author you asked for, downloads the best candidate, checks that what arrived is a complete book, and falls through to the next candidate if it isn’t. The pieces are usable on their own:

```python
from citeget import search, rank_results, download_best, validate_download

results = search("Crossing the Chasm Moore")
ranked = rank_results(results, title="Crossing the Chasm", authors="Geoffrey A. Moore")
ranked[0].score, ranked[0].is_decoy, ranked[0].title_match

path = download_best(
    results,
    title="Crossing the Chasm",
    authors="Geoffrey A. Moore",
    download_dir="~/books",
)
```

Every knob is a keyword argument with a sensible default — format preference, language, scoring weights, size bounds, the decoy pattern:

```python
from citeget import get_book, ScoreWeights

get_book(
    "Some Book",
    authors="A. Author",
    format_preference=("epub", "pdf"),  # e-reader workflow
    weights=ScoreWeights(author=5.0),
)  # trust the author field more
```

### Download validation

Nothing about a successful transfer says the bytes are a document. Every download path checks magic bytes, rejects HTML pages, enforces a realistic size floor, and compares against the size libgen advertised — so a captcha wall or a truncated transfer is a failure, not a book. Files are written to a temporary path and moved into place only after they validate, so a failed attempt never leaves a stub that a later run reads back as a cached success.

Books get an extra tier of checking, because libgen catalogues excerpts, front-matter samples and reviews under the full work’s title — files with valid PDF magic bytes, several megabytes in size, and 17 pages long:

```python
from citeget import download_one, validate_download, BOOK_POLICY

download_one(result, download_dir="~/books", policy=BOOK_POLICY)  # page-count check on
validate_download("suspect.pdf", policy=BOOK_POLICY)  # check one by hand
```

`BOOK_POLICY` is opt-in rather than the default because an 80-page floor is right for a book and badly wrong for a journal article. `get_book` uses it automatically. Build your own with `dataclasses.replace`:

```python
from dataclasses import replace
from citeget import BOOK_POLICY, ValidationPolicy

lenient = replace(BOOK_POLICY, min_pages=40)
```

For bulk reference acquisition:

```python
from citeget import (
    parse_references_section,
    resolve_work_dir,
    acquire_all_references,
    write_references_md,
    write_missed_references_md,
)

# Parse references from any text
refs = parse_references_section(my_paper_text)

# Resolve working directory (auto-derived from filename)
work_dir = resolve_work_dir(reference_file="paper.md")

# Acquire — tries direct URL → libgen → arxiv → sci-hub
successes, failures, log = acquire_all_references(
    refs,
    download_dir=work_dir / "references",
    work_dir=work_dir,
)

# Write output files
write_references_md(successes, work_dir / "references", work_dir / "references.md")
```

### AI agent usage (Claude Code skills)

`citeget` ships with AI agent skills — structured prompts that let an agent use the tools interactively. The real files live in `skills/` at the repository root, with per-skill symlinks in `.claude/skills/` so Claude Code finds them too.

**To install one into another project**:

```default
gh skill install thorwhalen/citeget acquire-references
```

**To use in Claude Code**, either work in the citeget project directory (skills are auto-discovered), or copy the skill folders into your project’s `.claude/skills/` directory. Then invoke them by name:

```default
> /acquire-references my_paper.md
> /research-topic "linear recurrence substitution"
> /review-article draft.md ieee_software
> /check-submission-fit draft.md
> /format-for-journal draft.md cacm_practice
> /prepare-submission draft.md ieee_software
```

**To use skills in other systems**, the `SKILL.md` files are self-contained markdown documents that describe the workflow, tools needed, and expected output. Any AI agent system that supports tool-use prompts can consume them — read the `SKILL.md` file and include it in your system prompt alongside the relevant tool definitions. The skills call into `citeget`’s Python API, so the agent needs access to a Python environment with `citeget` installed.

Available skills:

| Skill                   | What it does                                                           |
|-------------------------|------------------------------------------------------------------------|
| `/open-lookup`          | Search the open sources of books and articles, download the chosen one |
| `/fetch-resources`      | Download arbitrary URLs as Markdown / PDF (general)                    |
| `/acquire-references`   | Download PDFs for every reference in an academic document              |
| `/research-topic`       | Deep literature survey with structured research brief                  |
| `/review-article`       | Peer-review style critique with scored dimensions                      |
| `/check-submission-fit` | Journal venue recommendation with fit scores                           |
| `/format-for-journal`   | Reformat a draft for a specific journal’s requirements                 |
| `/prepare-submission`   | Generate cover letter, checklist, and submission guide                 |

## Acquisition strategy

Which commands can touch which sources: `citeget fetch` only reads the URLs you give it. `citeget acquire` runs the chain below by default; `--strategy open_access` (Python: `acquire_reference(..., strategy="open_access")`) restricts it to the reference’s own URL, Unpaywall and OpenAlex (by DOI), arXiv and Semantic Scholar, with no libgen or sci-hub step and no mirror contact. Unpaywall needs a real contact email in `$UNPAYWALL_EMAIL` (it refuses placeholder domains); without one, OpenAlex alone answers the DOI step. `citeget download` and `citeget get-book` search libgen only and have no open-access mode; `citeget lookup` and `citeget get` use open sources only.

For each reference, `citeget` tries these sources in order:

1. **Direct URL** — if the reference includes an arxiv, OpenReview, or other direct link, download the PDF.
2. **Library Genesis** — search by title with progressively adjusted specificity (full title → title + author → short title → author + year).
3. **Arxiv API** — structured search by author + title keywords.
4. **Sci-Hub** — DOI lookup via Crossref, then Sci-Hub download.
5. **Fetch fallback** — if no PDF is reachable but the reference has a URL, the page is fetched and saved as Markdown. Catches non-paper references (blog posts, docs, product pages). Disable with `fetch_fallback=False`.

Files are named in APA 7 citation style: `{title} ({authors_apa7}, {year}).pdf` — e.g., `Retiming synchronous circuitry (Leiserson & Saxe, 1991).pdf`

Author parsing handles libgen’s mixed conventions — `"Moore, Geoffrey A."`, `"Edward R. Tufte"`, `"Chris Voss & Tahl Raz"`, and role markers like `"(author)"` — via `citeget.names`, which is also what result ranking matches authors with, so the two never disagree.

## General-purpose fetch

Not all “references” are papers. For lists of arbitrary web URLs, use `citeget fetch` (or `citeget.fetch()`) — it accepts a URL, a list, a file of URLs, or prose with embedded URLs, and saves each one as Markdown (default), PDF, or original bytes.

```python
from citeget import fetch

# Pass anything — citeget figures out what URLs are in there
results = fetch(
    "/path/to/links.md",
    output_dir="~/Downloads/refs",
    prefer="md",  # "md" (default), "pdf", "original", or "auto"
)
for r in results:
    print(r.status, r.format, r.output_file)
```

URL parsing recognizes markdown links `[anchor](url)`, reference-style `[1] ... https://url` citations, and bare URLs in prose. Filenames are inferred from anchor text → URL path → domain hash.

Re-running a fetch skips what is already there, and two URLs never share a file, across runs too. A Markdown file records its URL in a `<!-- Source: -->` header. A PDF or an original-bytes file cannot, so its URL goes in a hidden `.citeget-sources.jsonl` beside it, one line per file. Leave that file out if you zip or copy the folder somewhere that does not need it.

Markdown output keeps only the **main article** by default (site menus, sidebars and footers are dropped; Wayback Machine banners and link prefixes are cleaned). Use `--content full` (`content="full"`) for the whole page, `--no-include-links` to drop link targets, and `--content-extractor trafilatura` (`pip install 'citeget[extract]'`) for a stronger extractor. Any callable `html -> html` works as `content_extractor=` in Python.

PDF rendering is opt-in (HTML→PDF needs `wkhtmltopdf`):

```bash
pip install 'citeget[fetch]'
brew install wkhtmltopdf      # or apt-get install wkhtmltopdf
```

Without it, `--prefer pdf` quietly falls back to Markdown.

## Article publication toolkit

Beyond reference acquisition, `citeget` includes tools for the full publication workflow. These are primarily used through Claude Code skills, backed by machine-readable journal profiles in `citeget/article_pub/data/journal_profiles.json`.

Supported journals: IEEE Software, CACM (Practice/Research/Viewpoints), IEEE TSE, ACM Queue.

Standalone scripts in `citeget/article_pub/scripts/`:

```bash
# Check article against journal requirements
python -m citeget.article_pub.scripts.check_article draft.md ieee_software

# Word count with section breakdown
python -m citeget.article_pub.scripts.word_count draft.md --breakdown

# Reference consistency check
python -m citeget.article_pub.scripts.extract_references draft.md
```

## Network safety (hosted use)

citeget fetches URLs that come from its input: a reference’s URL, a page to save, a link found inside a page. Every one of those requests goes through `citeget.netguard`, which refuses anything that is not on the public internet: loopback, private (RFC 1918, `fc00::/7`), link-local (`169.254.0.0/16`, `fe80::/10`, which holds the cloud metadata service), unspecified and multicast addresses, including when they are spelled oddly (`2130706433`, `0x7f.1`) or wrapped in IPv6 (`::ffff:127.0.0.1`). Only `http` and `https` are allowed. The check is made on the address the socket actually connects to, on every redirect hop, so neither a redirect nor a rebinding DNS server can get around it. Environment proxies are ignored while the guard is on. The headless browser used for libgen has no network of its own: every request it makes, frames and scripts included, is fetched through the same guard, and `file:` / `data:` navigations are refused. HTML→PDF rendering never hands `wkhtmltopdf` a URL: the page is fetched through the guard and rendered offline, as text.

On a desktop, to let citeget fetch from your own LAN or `localhost`:

```bash
export CITEGET_ALLOW_PRIVATE_NETWORK=1
```

Response bodies are capped at 100 MB (decoded; `CITEGET_MAX_RESPONSE_BYTES`), a body read as text (HTML, XML, JSON) at 10 MB (`CITEGET_MAX_TEXT_BYTES`), and the time a body may take to arrive at 600 s (`CITEGET_MAX_RESPONSE_SECONDS`); `0` lifts a ceiling. An oversized or too-slow response is refused like an internal one. A whole `acquire_all_references` run may add at most 512 MiB to its download directory (`CITEGET_MAX_JOB_BYTES`, or `max_job_bytes=`; `0` means no budget). Once that is spent, the remaining references fail with “job byte budget reached” instead of being fetched.

A refused URL raises `citeget.netguard.UnsafeURLError` (`ResponseTooLargeError` for an oversized body); in `fetch` it shows up as a failed result whose `error` starts with `Refused`.

`acquire_all_references` also caps concurrent runs per owner (default 2; `CITEGET_MAX_CONCURRENT_JOBS`, `0` for no cap). By default, runs whose `work_dir`s share a parent directory share the cap, which is one cap per user in a hosted app that keeps each user’s jobs side by side. Pass `concurrency_key=` to choose the owner explicitly, or `None` to switch the cap off. Over the cap, the run raises `citeget.joblimit.JobLimitExceeded` before doing any work.

## Mirrors

Libgen mirror domains rotate, so the shipped default list goes stale on its own schedule. `citeget` tries each mirror in order, retries one that merely timed out before failing over, and tells you which of the two failure modes happened if they all fail.

When searches start failing, ask which mirrors are alive:

```bash
citeget check-mirrors
```

It prints a health table and a ready-to-use override for the working ones:

```bash
export CITEGET_LIBGEN_MIRRORS='https://libgen.vg,https://libgen.la'
# or a single mirror
export CITEGET_LIBGEN_BASE_URL='https://libgen.la'
```

Or pass `base_url=` / `mirrors=` to `search()` and friends. Only libgen.vg-family mirrors (the JS `#tablelibgen` layout) are compatible with the parser; the older libgen.is/.rs/.st forks use different HTML.

### Empty results are not always real

Libgen serves a blank result set for queries that do have matches — measured at roughly one run in four for one such query, with the same query returning 0 results and then 21 a minute apart. citeget defends in three layers: each mirror is retried, two mirrors must agree before `search()` returns `[]`, and `get_book` re-runs the whole search once more. Result *counts* also vary legitimately by mirror (21 vs 9 for the same query), so a lower-than-expected count is normal.

If you are building on `search()` directly, treat one empty answer as weak evidence and ask again.

## How it works

Library Genesis renders search results via JavaScript, so `citeget` uses Playwright (headless Chromium) to load pages. Ad domains are blocked for speed. Downloads use session keys extracted from intermediate pages — those keys are single-use, so a download is claimed on the first attempt or not at all.

The acquisition log records every attempt in TSV format, making it easy to audit what was tried, what matched, and what failed.
