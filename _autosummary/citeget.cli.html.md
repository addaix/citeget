# citeget.cli

CLI entry points for citeget.

Provides search, download, and reference acquisition commands.
Can be used standalone or dispatched via cw.

### Functions

| [`acquire`](#citeget.cli.acquire)(reference_file, \*[, work_dir, ...])      | Acquire PDFs for all references in a document.                                  |
|----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| [`check_mirrors`](#citeget.cli.check_mirrors)(\*[, mirrors, query])               | Probe the configured libgen mirrors and report which are healthy.               |
| [`download`](#citeget.cli.download)(query, \*[, topic, download_dir, ...])   | Search libgen and download top results.                                         |
| [`fetch`](#citeget.cli.fetch)(source, \*[, output_dir, prefer, ...])      | Fetch URLs and save them as Markdown (default), PDF, or original.               |
| [`find`](#citeget.cli.find)(query, \*[, site, limit, backend, ...])      | Find pages on Scribd/Everand (or any site) by search API; keep the links.       |
| [`get`](#citeget.cli.get)(which, \*[, to, format, kind, ...])           | Download one book or article found with `lookup`, and check the file.           |
| [`get_book`](#citeget.cli.get_book)(title, \*[, authors, download_dir, ...]) | Acquire one copy of a specific book, ranked against title and author.           |
| [`lookup`](#citeget.cli.lookup)(query, \*[, kind, limit, source, ...])     | Search the open sources of books and articles, all at once.                     |
| [`main`](#citeget.cli.main)()                                            | CLI dispatcher.                                                                 |
| [`number`](#citeget.cli.number)(draft, registry, \*[, output])             | Number keyed citations ([@a; @b]) in a Markdown draft; append REFERENCES.       |
| [`search`](#citeget.cli.search)(query, \*[, topic, results_per_page, ...]) | Search libgen and print results as a numbered table.                            |
| [`shelf`](#citeget.cli.shelf)(\*[, open, open_max, site, path])           | Show the saved reading list (links found with `find`); --open opens the newest. |

### citeget.cli.acquire(reference_file, `*`, work_dir='', delay=2.0, max_refs=0, extractor='default', strategy='', preview=False, auto=False)

Acquire PDFs for all references in a document.

Extracts references (tries headers, then broad [N] scan, then bold),
then acquires PDFs via direct URL, libgen, arxiv, and sci-hub.

* **Parameters:**
  * **reference_file** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Path to a document containing references.
  * **work_dir** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Working directory (default: derived from reference_file).
  * **delay** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Seconds between operations (rate limiting).
  * **max_refs** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Max references to process (0 = all).
  * **extractor** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Named extractor to use (default, standard, broad, bold, ai).
  * **strategy** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Named acquisition strategy (default, open_access, direct, doi,
    arxiv_search, semantic_scholar, libgen, scihub). Empty uses the legacy
    chain, which includes libgen and sci-hub; `open_access` stays with
    author, publisher and open-access copies.
  * **preview** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Show extracted references and ask for confirmation.
  * **auto** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Skip confirmation even in preview mode.

### citeget.cli.check_mirrors(`*`, mirrors='', query='design of everyday things')

Probe the configured libgen mirrors and report which are healthy.

Mirror domains rotate, so the shipped default list goes stale on its own
schedule. Run this when searches start failing: it tells you whether the
problem is your network or the mirror list, and prints a ready-to-use
CITEGET_LIBGEN_MIRRORS value for the ones that work.

* **Parameters:**
  * **mirrors** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated mirrors to probe (defaults to the configured list).
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Search terms to probe with (should be something with results).

### citeget.cli.download(query, `*`, topic='books', download_dir='.', max_downloads=5, delay=2.0, no_distinct=False, base_url='', mirrors='')

Search libgen and download top results.

Counts distinct works towards –max-downloads, since libgen lists one
edition once per format. To acquire one copy of a specific book, use
`citeget get-book` instead, which ranks results against title and author.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Search terms.
  * **topic** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “books”, “articles”, “fiction”, etc.
  * **download_dir** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Directory to save files into.
  * **max_downloads** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Max number of files to download (0 = all).
  * **delay** ([`float`](https://docs.python.org/3/builtins/functions.html#float)) – Seconds between downloads (rate limiting).
  * **no_distinct** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Take libgen’s raw result order, including the same
    edition repeated once per file format.
  * **base_url** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Force a single mirror (e.g. [https://libgen.vg](https://libgen.vg)).
  * **mirrors** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated ordered list of mirror base URLs to try.

### citeget.cli.fetch(source, `*`, output_dir='~/Downloads', prefer='md', timeout=30, skip_existing=True, manifest='', content='main', content_extractor='readability-lite', include_links=True, retries=2)

Fetch URLs and save them as Markdown (default), PDF, or original.

*source* may be a URL, a file path containing URLs, or a string with
prose / markdown / reference-style citations. Multiple URLs are extracted
automatically.

* **Parameters:**
  * **source** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – A URL, file path, or text containing URLs.
  * **output_dir** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Where to save files (default: ~/Downloads).
  * **prefer** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “md” (default), “pdf”, “original”, or “auto”.
    PDF requires the `[fetch]` extra (`pip install citeget[fetch]`)
    and a `wkhtmltopdf` system binary for HTML→PDF conversion.
  * **timeout** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – HTTP timeout per request, in seconds.
  * **skip_existing** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – If true (default), skip URLs whose output exists.
  * **manifest** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Optional path to write a JSON manifest of results.
  * **content** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “main” (default) keeps only the main article in Markdown;
    “full” keeps the whole page, site chrome included.
  * **content_extractor** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “readability-lite” (default, no extra dependency)
    or “trafilatura” (needs `pip install trafilatura`).
  * **include_links** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – If false, links are reduced to their text.
  * **retries** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Extra attempts on connection resets, 429 and 5xx (default 2;
    0 for one attempt). A server’s Retry-After is honoured, up to 60s.

### citeget.cli.find(query, `*`, site='', limit=10, backend='', no_save=False, open=False, open_max=5, shelf='')

Find pages on Scribd/Everand (or any site) by search API; keep the links.

Never touches the site itself: it asks a search API for `query` restricted
to the site, prints the hits, adds them to a reading list, and with –open
opens them in your own browser so you download by hand with your own account.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – What to look for (title, author, topic).
  * **site** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated hosts to restrict to (default: scribd.com,everand.com).
  * **limit** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Most hits to return.
  * **backend** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “tavily” or “google” (default: the first whose keys are set).
  * **no_save** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Do not add the hits to the reading list.
  * **open** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Open the hits in your default browser.
  * **open_max** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Most tabs –open will open at once.
  * **shelf** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Reading-list file (default ~/.local/share/citeget/reading_list.jsonl).

### citeget.cli.get(which, `*`, to='.', format='', kind='', allow_unverified=False, torrent=False)

Download one book or article found with `lookup`, and check the file.

Run again after an interruption: it goes on from where it stopped. The file is
kept only if it is whole and is not some other work.

* **Parameters:**
  * **which** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – A number from the last `lookup`, or a title, DOI, arXiv id or ISBN
    (then it is downloaded only if one work clearly matches).
  * **to** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Folder to save into.
  * **format** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Only this format: pdf, epub, djvu or txt.
  * **kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “book” or “article”, when WHICH is a title.
  * **allow_unverified** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Also download a public upload whose rights nobody checked.
  * **torrent** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Use the torrent of an Internet Archive item (needs
    $CITEGET_TORRENT_COMMAND).

### citeget.cli.get_book(title, `*`, authors='', download_dir='.', query='', topic='books', max_candidates=5, base_url='', mirrors='')

Acquire one copy of a specific book, ranked against title and author.

Unlike `download`, which takes libgen’s own top results (usually the same
book in several formats), this ranks every result against what you asked
for and downloads the best candidate that validates as a complete book,
falling through to the next one if it turns out to be an excerpt or a stub.

This command searches libgen only and has no open-access mode. To stay with
open sources use `citeget acquire --strategy open_access` or `citeget fetch`.

* **Parameters:**
  * **title** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – The book’s title.
  * **authors** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – The author(s), if known — strongly improves matching.
  * **download_dir** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Directory to save the file into.
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Override the libgen search string (defaults to title + surname).
  * **topic** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “books”, “fiction”, “articles”, etc.
  * **max_candidates** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – How many ranked candidates to try before giving up.
  * **base_url** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Force a single mirror (e.g. [https://libgen.vg](https://libgen.vg)).
  * **mirrors** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated ordered list of mirror base URLs to try.

### citeget.cli.lookup(query, `*`, kind='', limit=10, source='', workers=4, json=False)

Search the open sources of books and articles, all at once.

Asks OpenAlex, Unpaywall, arXiv, Semantic Scholar, CORE, DOAB/OAPEN, Project
Gutenberg, Standard Ebooks, the Internet Archive and Open Library, and merges
the answers: one row per work, and whether it is open. Then download one
with `citeget get NUMBER`. When the best match is not open, prints where to
borrow or buy it.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – A title, an author, both, a DOI, an arXiv id or an ISBN.
  * **kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “book” or “article” (default: both).
  * **limit** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Most works to list.
  * **source** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated sources to ask (default: all).
  * **workers** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – How many sources are asked at the same time.
  * **json** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Print the result as JSON.

### citeget.cli.main()

CLI dispatcher. Returns the exit code.

`cw.dispatch` returns the exit code rather than exiting, so the caller
turns it into a process status: the console script does `sys.exit(main())`
and `citeget/__main__.py` does `raise SystemExit(main())`.

### citeget.cli.number(draft, registry, `*`, output='')

Number keyed citations ([@a; @b]) in a Markdown draft; append REFERENCES.

* **Parameters:**
  * **draft** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Markdown file citing sources by key.
  * **registry** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – JSON (or YAML, if pyyaml is installed) map of
    key -> {title, url, note} or [title, url, note].
  * **output** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Where to write the result (default: print to stdout).

### citeget.cli.search(query, `*`, topic='books', results_per_page=100, base_url='', mirrors='')

Search libgen and print results as a numbered table.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Search terms.
  * **topic** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – “books”, “articles”, “fiction”, “comics”, “magazines”, “standards”.
  * **results_per_page** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Results per page (25, 50, or 100).
  * **base_url** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Force a single mirror (e.g. [https://libgen.vg](https://libgen.vg)).
  * **mirrors** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated ordered list of mirror base URLs to try.

### citeget.cli.shelf(`*`, open=False, open_max=5, site='', path='')

Show the saved reading list (links found with `find`); –open opens the newest.

* **Parameters:**
  * **open** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Open the newest links in your default browser.
  * **open_max** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Most tabs –open will open at once.
  * **site** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Comma-separated hosts –open may open (default: scribd.com,everand.com).
  * **path** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Reading-list file (default ~/.local/share/citeget/reading_list.jsonl).
