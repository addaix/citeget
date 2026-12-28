# Changelog

## Unreleased

### Added
- **`citeget lookup` and `citeget get`: one search over the open sources of books and articles, then one command to download.** A title, author, DOI, arXiv id or ISBN is asked of OpenAlex, Unpaywall, arXiv, Semantic Scholar, CORE, DOAB/OAPEN, Project Gutenberg, Standard Ebooks, the Internet Archive and Open Library; the answers are merged into one row per work that says open, unverified, loan or not open, with places to borrow or buy. `get` resumes an interrupted download and checks each file (size, checksum, pages, title) before keeping it. Python: `lookup`, `obtain`, `where_else`, `register_source`.
- **`citeget find` / `citeget shelf`: find pages on Scribd and Everand by search API, keep the links, open them in your own browser.** A query is sent to Tavily (`TAVILY_API_KEY`) or Google Programmable Search (`GOOGLE_API_KEY` + `GOOGLE_SEARCH_ENGINE_ID`) restricted to the site; results are checked to be https URLs on that host, appended to `~/.local/share/citeget/reading_list.jsonl`, and with `--open` opened (at most 5 tabs) in the default browser. citeget never contacts Scribd or Everand: their terms bar automated access and download, so the download stays a manual click in the user's own session. Python: `find_on_site`, `save_hits`, `load_shelf`, `open_in_browser`.

### Fixed
- **A book's full title finds it** (#69). A record listed under a main title of two or more words ("Unit Testing") is kept when its author is named too, and with `-k book` a source's guess that a work is an article (CORE) no longer drops it.
- **Links with a bracket in their tooltip, and links after an unclosed one, give the right URLs** (#67). A long run of `[` before an unclosed link is no longer slow.
- **A URL ends where the link around it does.** In `[1] [Title](https://a.example)`, the form `citeget number` writes, the URL had the closing bracket at its end, and `citeget fetch` listed it a second time. URLs with parentheses of their own stay whole.
- **DjVu, FB2, CHM and DOC downloads are kept.** They were taken for error pages and deleted.
- **Titles in any script are told apart in search results.** All Cyrillic or Chinese titles of one year counted as one book, and so did a Latin title by several authors whose names are in another script.
- **Data tables survive the clean-up of a fetched page.** The `| --- | --- |` row under a header of two or more columns is kept, so the table stays a table.
- **Acquired files keep their whole name.** `Title (Smith et al., 2020)` is saved as `Title (Smith et al., 2020).pdf`; it was cut at the last dot, to `Title (Smith et al.pdf`, where two works could share one file. A file saved under the short name is no longer recognised as already there: rename it, or it is fetched again.
- **A search result must share the title to count as a match.** Author and year alone were enough before, so another work by the same author could be downloaded as the one cited. Where a reference's title cannot be read (most unquoted ones), the result's title is looked for in the reference as written.
- **`fetch` no longer takes one URL's PDF for another's across runs** (#32). PDFs and `prefer="original"` files record their URL in a hidden, append-only `.citeget-sources.jsonl` in the output folder, so two URLs whose files infer the same name get two files, and a re-run skips both. A file saved by an older citeget, with no record, is still trusted as the URL's that first asks for it, and is recorded then.

### Changed
- **HTML→Markdown conversion now uses `markdownify` (MIT) instead of
  `html2text` (GPL-3.0-or-later).** `html2text` was a *core* dependency of
  this Apache-2.0 package, so `pip install citeget` pulled a copyleft
  distribution. `markdownify>=1.0` replaces it as a core dependency. It adds
  exactly one new distribution to the install closure — `six` (MIT, ~35 KB),
  which `markdownify` requires; `beautifulsoup4` and `soupsieve` were already
  there.

  `html_to_markdown()` keeps its signature and still returns unwrapped
  Markdown, but the *output text differs in detail*: code blocks are now
  fenced rather than indented, tables are GitHub-flavoured, `<title>` and
  other head content is dropped, and intra-page `#anchor` links are kept as
  links rather than flattened to plain text. HTML entities and non-breaking
  spaces are also preserved verbatim where `html2text` folded them to ASCII
  (`&copy;` stays `©` rather than becoming `(C)`, `&nbsp;` stays U+00A0
  rather than becoming a plain space). Callers that diff, grep or
  pattern-match the generated Markdown may need to re-baseline.

  Blank-line runs are normalised **outside fenced code blocks only** — the
  two blank lines PEP 8 puts between top-level `def`s survive conversion.

  The function also gained a `**markdownify_options` pass-through, overriding
  the new `HTML_TO_MARKDOWN_DEFAULTS`. Unknown option names raise `TypeError`
  rather than being silently ignored (which is what `MarkdownConverter` does
  on its own).

## 0.2.0

### Fixed
- **Saved files now always carry their real extension.** Previously, every
  acquired file was named `… .pdf` regardless of actual content — so an
  EPUB or MOBI returned by libgen was saved as `.pdf` and wouldn't open
  on a reader. Files are now saved as `.pdf`, `.epub`, `.mobi`, `.djvu`,
  `.rar`, `.lit`, `.azw`, or `.zip` based on a magic-byte sniff of the
  downloaded bytes. HTML error pages are detected and discarded as
  failures rather than written to disk.

### Added
- `acquire_reference()` and `acquire_all_references()` gained a
  `convert_to_pdf: bool = False` option. When `True`, non-PDF downloads
  are converted to PDF via `pdfdol.tools.get_format_converter` (Calibre's
  `ebook-convert` under the hood). On conversion failure or when the
  converter is missing, the native format is kept — a non-PDF is **never**
  renamed to `.pdf`.
- `check_existing_downloads()` now recognises previously-acquired files
  under any known extension, so reruns won't re-download a book because
  there's no matching `.pdf`.

### Changed (internal)
- Private helper `_make_ref_filename` renamed to `_make_ref_basename`;
  it now returns a basename without an extension. The actual extension
  is decided after download from content. If you were importing this
  private helper, update the name and drop the `.pdf` assumption.
- Protocols `Downloader` and `AcquisitionStrategy` in
  `citeget.resolve` are now documented as treating their `filepath`
  argument as **advisory** — the resulting file may have a different
  extension reflecting the real content format. Existing implementations
  still work; the high-level `acquire_reference` takes care of renaming.
