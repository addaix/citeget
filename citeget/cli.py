"""CLI entry points for citeget.

Provides search, download, and reference acquisition commands.
Can be used standalone or dispatched via cw.
"""

import sys

import cw
from datetime import datetime


def _ts():
    """Return a bracketed timestamp string for progress messages."""
    return datetime.now().strftime("[%H:%M:%S]")


def search(
    query: str,
    *,
    topic: str = "books",
    results_per_page: int = 100,
    base_url: str = "",
    mirrors: str = "",
):
    """Search libgen and print results as a numbered table.

    Args:
        query: Search terms.
        topic: "books", "articles", "fiction", "comics", "magazines", "standards".
        results_per_page: Results per page (25, 50, or 100).
        base_url: Force a single mirror (e.g. https://libgen.vg).
        mirrors: Comma-separated ordered list of mirror base URLs to try.
    """
    from citeget import search as do_search, MirrorUnreachableError

    mirror_list = [m.strip() for m in mirrors.split(",") if m.strip()] or None

    try:
        results = do_search(
            query,
            topic=topic,
            results_per_page=results_per_page,
            base_url=base_url or None,
            mirrors=mirror_list,
        )
    except MirrorUnreachableError as exc:
        print(f"ERROR: {exc}")
        return

    if not results:
        print("No results found.")
        return

    print(f"Found {len(results)} results:\n")
    for i, r in enumerate(results, 1):
        title = r["title"][:80] or "(no title)"
        authors = r["authors"][:50] or "?"
        year = r["year"] or "?"
        ext = r["extension"]
        size = r["size"]
        print(f"  {i:3d}. [{ext:4s} {size:>8s}] {title}")
        print(f"       {authors} ({year})")
    print()


def download(
    query: str,
    *,
    topic: str = "books",
    download_dir: str = ".",
    max_downloads: int = 5,
    delay: float = 2.0,
    no_distinct: bool = False,
    base_url: str = "",
    mirrors: str = "",
):
    """Search libgen and download top results.

    Counts distinct works towards --max-downloads, since libgen lists one
    edition once per format. To acquire one copy of a specific book, use
    ``citeget get-book`` instead, which ranks results against title and author.

    Args:
        query: Search terms.
        topic: "books", "articles", "fiction", etc.
        download_dir: Directory to save files into.
        max_downloads: Max number of files to download (0 = all).
        delay: Seconds between downloads (rate limiting).
        no_distinct: Take libgen's raw result order, including the same
            edition repeated once per file format.
        base_url: Force a single mirror (e.g. https://libgen.vg).
        mirrors: Comma-separated ordered list of mirror base URLs to try.
    """
    from citeget import search_and_download, MirrorUnreachableError

    mirror_list = [m.strip() for m in mirrors.split(",") if m.strip()] or None

    try:
        downloaded = search_and_download(
            query,
            topic=topic,
            download_dir=download_dir,
            max_downloads=max_downloads,
            delay=delay,
            distinct=not no_distinct,
            base_url=base_url or None,
            mirrors=mirror_list,
        )
    except MirrorUnreachableError as exc:
        print(f"ERROR: {exc}")
        return

    successes = sum(1 for _, f in downloaded if f)
    print(
        f"\n{_ts()} Done: {successes}/{len(downloaded)} files downloaded to {download_dir}"
    )


def acquire(
    reference_file: str,
    *,
    work_dir: str = "",
    delay: float = 2.0,
    max_refs: int = 0,
    extractor: str = "default",
    strategy: str = "",
    preview: bool = False,
    auto: bool = False,
):
    """Acquire PDFs for all references in a document.

    Extracts references (tries headers, then broad [N] scan, then bold),
    then acquires PDFs via direct URL, libgen, arxiv, and sci-hub.

    Args:
        reference_file: Path to a document containing references.
        work_dir: Working directory (default: derived from reference_file).
        delay: Seconds between operations (rate limiting).
        max_refs: Max references to process (0 = all).
        extractor: Named extractor to use (default, standard, broad, bold, ai).
        strategy: Named acquisition strategy (default, open_access, direct, doi,
            arxiv_search, semantic_scholar, libgen, scihub). Empty uses the legacy
            chain, which includes libgen and sci-hub; ``open_access`` stays with
            author, publisher and open-access copies.
        preview: Show extracted references and ask for confirmation.
        auto: Skip confirmation even in preview mode.
    """
    from pathlib import Path
    from datetime import datetime
    from citeget import (
        resolve_work_dir,
        acquire_all_references,
        write_references_md,
        write_missed_references_md,
    )
    from citeget.extract import extract_references, AIExtractionRequested

    ref_path = Path(reference_file).expanduser()
    text = ref_path.read_text()

    try:
        result = extract_references(text, extractor=extractor)
    except AIExtractionRequested:
        print("AI extraction mode requires an AI agent context.")
        print("Use the 'acquire-references' Claude skill instead.")
        return

    refs = result.references
    if not refs:
        print(
            f"ERROR: Could not extract references (extractor: {result.extractor_name})."
        )
        print("Try: --extractor broad  or  --extractor ai")
        return

    if preview and not auto:
        print(
            f"Extracted {len(refs)} references "
            f"(extractor: {result.extractor_name}, "
            f"confidence: {result.confidence}):\n"
        )
        for ref in refs:
            print(f"  [{ref.number}] {ref.title[:70]}")
            if ref.authors:
                print(f"         {ref.authors[:50]} ({ref.year})")
        response = input("\nProceed with acquisition? [Y/n] ")
        if response.strip().lower() in ("n", "no"):
            return

    if max_refs > 0:
        refs = refs[:max_refs]

    wd = resolve_work_dir(
        reference_file=ref_path if not work_dir else None,
        work_dir=work_dir or None,
    )
    dl_dir = wd / "references"

    print(f"{_ts()} Parsed {len(refs)} references")
    print(f"{_ts()} Work dir: {wd}")
    print(f"{_ts()} Download dir: {dl_dir}\n")

    successes, failures, _ = acquire_all_references(
        refs,
        download_dir=dl_dir,
        work_dir=wd,
        strategy=strategy or None,
        delay=delay,
    )

    write_references_md(successes, dl_dir, wd / "references.md")
    ts = datetime.now().strftime("%Y-%m-%d_%H%M")
    write_missed_references_md(failures, wd / f"{ts}_missed_references.md")

    print(f"\n{_ts()} Acquired: {len(successes)}/{len(successes) + len(failures)}")
    print(f"{_ts()} Output: {wd}")


def fetch(
    source: str,
    *,
    output_dir: str = "~/Downloads",
    prefer: str = "md",
    timeout: int = 30,
    skip_existing: bool = True,
    manifest: str = "",
    content: str = "main",
    content_extractor: str = "readability-lite",
    include_links: bool = True,
    retries: int = 2,
):
    """Fetch URLs and save them as Markdown (default), PDF, or original.

    *source* may be a URL, a file path containing URLs, or a string with
    prose / markdown / reference-style citations. Multiple URLs are extracted
    automatically.

    Args:
        source: A URL, file path, or text containing URLs.
        output_dir: Where to save files (default: ~/Downloads).
        prefer: "md" (default), "pdf", "original", or "auto".
            PDF requires the `[fetch]` extra (`pip install citeget[fetch]`)
            and a `wkhtmltopdf` system binary for HTML→PDF conversion.
        timeout: HTTP timeout per request, in seconds.
        skip_existing: If true (default), skip URLs whose output exists.
        manifest: Optional path to write a JSON manifest of results.
        content: "main" (default) keeps only the main article in Markdown;
            "full" keeps the whole page, site chrome included.
        content_extractor: "readability-lite" (default, no extra dependency)
            or "trafilatura" (needs `pip install trafilatura`).
        include_links: If false, links are reduced to their text.
        retries: Extra attempts on connection resets, 429 and 5xx (default 2;
            0 for one attempt). A server's Retry-After is honoured, up to 60s.
    """
    import json
    from pathlib import Path
    from citeget import fetch as do_fetch

    def _on_result(i, total, result):
        title = f" — {result.title[:60]}" if result.title else ""
        ref = f"[{result.ref}] " if result.ref else ""
        if result.status == "ok":
            print(
                f"{_ts()} [{i}/{total}] OK   {ref}{result.url}{title}\n"
                f"           -> {result.output_file.name} ({result.format})"
            )
        elif result.status == "skipped":
            print(f"{_ts()} [{i}/{total}] SKIP {ref}{result.url} (exists)")
        else:
            print(
                f"{_ts()} [{i}/{total}] FAIL {ref}{result.url}: "
                f"{result.error or 'unknown'}"
            )

    results = do_fetch(
        source,
        output_dir=output_dir,
        prefer=prefer,
        timeout=timeout,
        skip_existing=skip_existing,
        on_result=_on_result,
        content=content,
        content_extractor=content_extractor,
        include_links=include_links,
        retries=retries,
    )

    ok = sum(1 for r in results if r.status == "ok")
    skipped = sum(1 for r in results if r.status == "skipped")
    failed = sum(1 for r in results if r.status == "failed")
    print(f"\n{_ts()} Done: {ok} fetched, {skipped} skipped, {failed} failed")

    if manifest:
        manifest_path = Path(manifest).expanduser()
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(
                [
                    {
                        "url": r.url,
                        "status": r.status,
                        "output_file": str(r.output_file) if r.output_file else None,
                        "format": r.format,
                        "title": r.title,
                        "ref": r.ref,
                        "error": r.error,
                    }
                    for r in results
                ],
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{_ts()} Manifest: {manifest_path}")


def get_book(
    title: str,
    *,
    authors: str = "",
    download_dir: str = ".",
    query: str = "",
    topic: str = "books",
    max_candidates: int = 5,
    base_url: str = "",
    mirrors: str = "",
):
    """Acquire one copy of a specific book, ranked against title and author.

    Unlike ``download``, which takes libgen's own top results (usually the same
    book in several formats), this ranks every result against what you asked
    for and downloads the best candidate that validates as a complete book,
    falling through to the next one if it turns out to be an excerpt or a stub.

    This command searches libgen only and has no open-access mode. To stay with
    open sources use ``citeget acquire --strategy open_access`` or ``citeget fetch``.

    Args:
        title: The book's title.
        authors: The author(s), if known — strongly improves matching.
        download_dir: Directory to save the file into.
        query: Override the libgen search string (defaults to title + surname).
        topic: "books", "fiction", "articles", etc.
        max_candidates: How many ranked candidates to try before giving up.
        base_url: Force a single mirror (e.g. https://libgen.vg).
        mirrors: Comma-separated ordered list of mirror base URLs to try.
    """
    from citeget import get_book as do_get_book, MirrorUnreachableError

    mirror_list = [m.strip() for m in mirrors.split(",") if m.strip()] or None

    try:
        path = do_get_book(
            title,
            authors=authors or None,
            download_dir=download_dir,
            query=query or None,
            topic=topic,
            max_candidates=max_candidates,
            base_url=base_url or None,
            mirrors=mirror_list,
            verbose=True,
        )
    except MirrorUnreachableError as exc:
        print(f"ERROR: {exc}")
        return

    if path:
        from pathlib import Path as _Path

        print(f"\n{_ts()} Saved: {path} ({_Path(path).stat().st_size:,} bytes)")
    else:
        print(
            f"\n{_ts()} No usable copy found for {title!r}. "
            "Try a different --query, or raise --max-candidates."
        )


def check_mirrors(*, mirrors: str = "", query: str = "design of everyday things"):
    """Probe the configured libgen mirrors and report which are healthy.

    Mirror domains rotate, so the shipped default list goes stale on its own
    schedule. Run this when searches start failing: it tells you whether the
    problem is your network or the mirror list, and prints a ready-to-use
    CITEGET_LIBGEN_MIRRORS value for the ones that work.

    Args:
        mirrors: Comma-separated mirrors to probe (defaults to the configured list).
        query: Search terms to probe with (should be something with results).
    """
    from citeget import check_mirrors as do_check

    mirror_list = [m.strip() for m in mirrors.split(",") if m.strip()] or None
    reports = do_check(mirrors=mirror_list, query=query)

    print(f"Probing {len(reports)} mirror(s) with query {query!r}:\n")
    print(f"  {'status':7s} {'mirror':28s} {'hits':>5s}  {'time':>7s}  detail")
    for r in reports:
        status = "OK" if r["ok"] else "FAIL"
        print(
            f"  {status:7s} {r['mirror']:28s} {r['results']:5d}  "
            f"{r['elapsed_ms']:6d}ms  {r['error']}"
        )

    healthy = [r["mirror"] for r in reports if r["ok"] and r["results"]]
    print()
    if healthy:
        print("Working mirrors — use them without editing code:")
        print(f"  export CITEGET_LIBGEN_MIRRORS='{','.join(healthy)}'")
    else:
        print(
            "No mirror returned results. Either every listed domain has moved "
            "(check for current libgen mirrors and pass --mirrors), or your "
            "network/DNS is blocking them."
        )


def number(draft: str, registry: str, *, output: str = ""):
    """Number keyed citations ([@a; @b]) in a Markdown draft; append REFERENCES.

    :param draft: Markdown file citing sources by key.
    :param registry: JSON (or YAML, if pyyaml is installed) map of
        key -> {title, url, note} or [title, url, note].
    :param output: Where to write the result (default: print to stdout).
    """
    from citeget.number import number_file

    try:
        result = number_file(draft, registry, output or None)
    except (KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1)
    if not output:
        print(result.text, end="")
    print(
        f"{len(result.order)} references numbered; "
        f"not cited: {', '.join(result.unused) or 'none'}",
        file=sys.stderr,
    )


def _parse_sites(text: str) -> tuple:
    """``"a.com, https://www.b.org/x"`` -> ``("a.com", "www.b.org")``; exit 2 on a non-host."""
    import re
    from urllib.parse import urlsplit

    out = []
    for raw in (s.strip().lower() for s in text.split(",") if s.strip()):
        host = urlsplit(raw if "//" in raw else "//" + raw).hostname or ""
        if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", host):
            print(f"error: {raw!r} is not a host name like scribd.com", file=sys.stderr)
            raise SystemExit(2)
        out.append(host)
    return tuple(out)


def find(
    query: str,
    *,
    site: str = "",
    limit: int = 10,
    backend: str = "",
    no_save: bool = False,
    open: bool = False,
    open_max: int = 5,
    shelf: str = "",
):
    """Find pages on Scribd/Everand (or any site) by search API; keep the links.

    Never touches the site itself: it asks a search API for ``query`` restricted
    to the site, prints the hits, adds them to a reading list, and with --open
    opens them in your own browser so you download by hand with your own account.

    :param query: What to look for (title, author, topic).
    :param site: Comma-separated hosts to restrict to (default: scribd.com,everand.com).
    :param limit: Most hits to return.
    :param backend: "tavily" or "google" (default: the first whose keys are set).
    :param no_save: Do not add the hits to the reading list.
    :param open: Open the hits in your default browser.
    :param open_max: Most tabs --open will open at once.
    :param shelf: Reading-list file (default ~/.local/share/citeget/reading_list.jsonl).
    """
    from citeget.sitefind import (
        DEFAULT_SITES,
        SearchBackendError,
        find_on_site,
        open_in_browser,
        save_hits,
    )

    sites = _parse_sites(site) or DEFAULT_SITES
    try:
        hits = find_on_site(query, sites=sites, limit=limit, backend=backend or None)
    except SearchBackendError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
    if not hits:
        print("No results on " + ", ".join(sites) + ".")
        return
    added = [] if no_save else save_hits(hits, query=query, shelf=shelf or None)
    for i, h in enumerate(hits, 1):
        print(f"{i:2d}. {h.title[:90] or '(no title)'}\n    {h.url}")
    if not no_save:
        print(
            f"\nSaved {len(added)} new link(s) to the reading list ({len(hits) - len(added)} already there)."
        )
    if open:
        opened = open_in_browser([h.url for h in hits], sites=sites, max_tabs=open_max)
        print(f"Opened {len(opened)} in your browser.")


def shelf(*, open: bool = False, open_max: int = 5, site: str = "", path: str = ""):
    """Show the saved reading list (links found with `find`); --open opens the newest.

    :param open: Open the newest links in your default browser.
    :param open_max: Most tabs --open will open at once.
    :param site: Comma-separated hosts --open may open (default: scribd.com,everand.com).
    :param path: Reading-list file (default ~/.local/share/citeget/reading_list.jsonl).
    """
    from citeget.sitefind import DEFAULT_SITES, load_shelf, open_in_browser

    rows = load_shelf(path or None)
    if not rows:
        print("The reading list is empty. Add to it with `citeget find <query>`.")
        return
    for i, r in enumerate(rows, 1):
        print(
            f"{i:3d}. {r['title'][:90] or '(no title)'}\n     {r['url']}   [{r.get('query', '')}]"
        )
    if open:
        sites = (
            _parse_sites(site) or DEFAULT_SITES
        )  # never read from the file being checked
        opened = open_in_browser(
            [r["url"] for r in reversed(rows)], sites=sites, max_tabs=open_max
        )
        print(f"Opened {len(opened)} (newest first) in your browser.")


def _tolerant_output() -> None:
    """Let a console that lacks a title's letters show the rest of it."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def _keep_search(found) -> None:
    """Number the results for `get`; a search that found nothing leaves no numbers."""
    from citeget.openaccess import save_last

    try:
        save_last(found)
    except OSError as exc:
        print(
            f"note: this search could not be kept for `citeget get NUMBER` ({exc})",
            file=sys.stderr,
        )


def _work_line(work) -> str:
    """``Title — Authors (year)``, on one line."""
    authors = work.authors.split("; ")
    who = ", ".join(authors[:2]) + (" and others" if len(authors) > 2 else "")
    title = work.title if len(work.title) <= 90 else work.title[:89] + "…"
    return (
        title + (f" — {who}" if who else "") + (f" ({work.year})" if work.year else "")
    )


def _print_where_else(work) -> None:
    from citeget.openaccess import where_else

    print(f"No open copy found of: {_work_line(work)}")
    if work.note:
        print(f"  ({work.note})")
    for p in where_else(work):
        print(f"  {p.how:6s} {p.where}: {p.url}")


def _print_found(found) -> None:
    labels = {
        "open": "OPEN",
        "unverified": "UNVERIFIED",
        "borrow": "BORROW",
        "closed": "not open",
    }
    for i, work in enumerate(found.works, 1):
        label = labels[work.access]
        if work.access == "open" and not work.files:
            label = "OPEN page"
        print(f"{i:3d}. [{label}] {_work_line(work)}  [{work.kind}]")
        from_ = ", ".join(work.sources)
        ids = f"  doi:{work.doi}" if work.doi else ""
        print(f"       {from_}{ids}{'  ' + work.license if work.license else ''}")
        if work.note:
            print(f"       {work.note}")
    for name, problem in found.problems.items():
        print(f"  ({name}: {problem})")


def lookup(
    query: str,
    *,
    kind: str = "",
    limit: int = 10,
    source: str = "",
    workers: int = 4,
    json: bool = False,
):
    """Search the open sources of books and articles, all at once.

    Asks OpenAlex, Unpaywall, arXiv, Semantic Scholar, CORE, DOAB/OAPEN, Project
    Gutenberg, Standard Ebooks, the Internet Archive and Open Library, and merges
    the answers: one row per work, and whether it is open. Then download one
    with `citeget get NUMBER`. When the best match is not open, prints where to
    borrow or buy it.

    :param query: A title, an author, both, a DOI, an arXiv id or an ISBN.
    :param kind: "book" or "article" (default: both).
    :param limit: Most works to list.
    :param source: Comma-separated sources to ask (default: all).
    :param workers: How many sources are asked at the same time.
    :param json: Print the result as JSON.
    """
    from citeget.openaccess import lookup as do_lookup

    _tolerant_output()
    names = [s.strip() for s in source.split(",") if s.strip()] or None
    try:
        found = do_lookup(query, kind=kind, limit=limit, sources=names, workers=workers)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
    _keep_search(found)
    if json:
        import json as json_
        from dataclasses import asdict

        print(json_.dumps(asdict(found), indent=2, ensure_ascii=False))
        if not found.works:
            raise SystemExit(1)
        return
    if not found.works:
        silent = " by the sources that answered" if found.problems else ""
        print(f"Nothing found{silent}.")
        for name, problem in found.problems.items():
            print(f"  ({name}: {problem})")
        raise SystemExit(1)
    _print_found(found)
    print()
    if found.works[0].access == "open":
        print("Download one with: citeget get NUMBER")
    else:
        _print_where_else(found.works[0])


def _choose(which: str, *, kind: str):
    """The work *which* names: a number of the last search, or a new search's clear winner."""
    from citeget.openaccess import load_last, lookup as do_lookup

    if which.isdecimal() and len(which) < 4:
        works = load_last().works
        if not 1 <= int(which) <= len(works):
            if not works:
                raise LookupError("the last search found nothing")
            raise LookupError(f"the last search has works 1 to {len(works)}")
        return works[int(which) - 1]
    found = do_lookup(which, kind=kind)
    _keep_search(found)
    if not found.works:
        why = "; ".join(f"{n}: {p}" for n, p in found.problems.items())
        raise LookupError("nothing found" + (f" ({why})" if why else ""))
    if found.is_clear:
        return found.works[0]
    _print_found(found)
    raise LookupError("several works match: choose one with `citeget get NUMBER`")


def get(
    which: str,
    *,
    to: str = ".",
    format: str = "",
    kind: str = "",
    allow_unverified: bool = False,
    torrent: bool = False,
):
    """Download one book or article found with `lookup`, and check the file.

    Run again after an interruption: it goes on from where it stopped. The file is
    kept only if it is whole and is not some other work.

    :param which: A number from the last `lookup`, or a title, DOI, arXiv id or ISBN
        (then it is downloaded only if one work clearly matches).
    :param to: Folder to save into.
    :param format: Only this format: pdf, epub, djvu or txt.
    :param kind: "book" or "article", when WHICH is a title.
    :param allow_unverified: Also download a public upload whose rights nobody checked.
    :param torrent: Use the torrent of an Internet Archive item (needs
        $CITEGET_TORRENT_COMMAND).
    """
    from citeget.delivery import ObtainError, obtain

    _tolerant_output()
    try:
        work = _choose(which, kind=kind)
    except (LookupError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
    if work.access not in ("open", "unverified"):
        _print_where_else(work)
        raise SystemExit(1)
    print(_work_line(work))
    try:
        got = obtain(
            work,
            to,
            format=format,
            allow_unverified=allow_unverified,
            torrent=torrent,
            on_try=lambda link: print(
                f"  trying {link.source} ({link.format or 'whole item'}) ..."
            ),
        )
    except ObtainError as exc:
        print(f"error: {exc}", file=sys.stderr)
        for name, why in exc.tried:
            print(f"  {name}: {why}", file=sys.stderr)
        if work.access == "unverified" and not allow_unverified:
            print("  to download it all the same: --allow-unverified", file=sys.stderr)
        for page in exc.by_hand[:3]:
            print(f"  open it by hand in your browser: {page}", file=sys.stderr)
        raise SystemExit(1)
    for name, why in got.tried:
        print(f"  passed over {name}: {why}")
    if got.existed:
        print("Already there:")
    elif got.resumed_from:
        print(f"Resumed at {got.resumed_from:,} bytes.")
    print(f"Saved: {got.path}")
    print(f"  from {got.source}; checked: {'; '.join(got.checks)}")
    if got.identity != "confirmed":
        print("  Could not confirm that it is the right work: look at it.")


# The commands the CLI dispatches. Named so a test can assert on the list
# itself rather than re-deriving it from the parser.
COMMANDS = [
    search,
    download,
    get_book,
    acquire,
    fetch,
    check_mirrors,
    number,
    find,
    shelf,
    lookup,
    get,
]


def main():
    """CLI dispatcher. Returns the exit code.

    ``cw.dispatch`` returns the exit code rather than exiting, so the caller
    turns it into a process status: the console script does ``sys.exit(main())``
    and ``citeget/__main__.py`` does ``raise SystemExit(main())``.
    """
    return cw.dispatch(COMMANDS)


if __name__ == "__main__":
    raise SystemExit(main())
