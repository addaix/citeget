# citeget.openaccess

One search over the open sources of books and articles.

Type a title, an author, a DOI, an arXiv id or an ISBN; every source in
[`SOURCES`](#citeget.openaccess.SOURCES) is asked at once, and what they answer is merged into one list
with one row per work:

```default
from citeget.openaccess import lookup

found = lookup("pride and prejudice austen")
for work in found.works:
    print(work.access, work.title, work.sources)
```

Each [`Work`](#citeget.openaccess.Work) says how it can be had ([`ACCESS_ORDER`](#citeget.openaccess.ACCESS_ORDER)):

- `open`: a source that vets what it lists offers the file, freely.
- `unverified`: an Internet Archive upload by a member of the public. Whatever
  licence it shows was typed by the uploader, so nothing downloads it unasked.
- `borrow`: a library loan, not a download.
- `closed`: the work is known, and no open copy of it was found.

When nothing is `open`, [`where_else()`](#citeget.openaccess.where_else) gives pages to borrow or buy it.
Downloading is [`citeget.delivery`](citeget.delivery.html.md#module-citeget.delivery)’s job.

This module never contacts libgen or sci-hub: only the hosts of its sources.

A source is a function `(Query, limit) -> list[Work]`: add one with
[`register_source()`](#citeget.openaccess.register_source). One that fails or is rate limited never fails the
search; the reason is in `Found.problems`, so a short list is never
mistaken for a complete one.

Optional settings, all environment variables: `UNPAYWALL_EMAIL` (Unpaywall
refuses to answer without a contact address, so it is skipped when unset),
`OPENALEX_API_KEY`, `SEMANTIC_SCHOLAR_API_KEY` and `CORE_API_KEY` (higher
rate limits), `CITEGET_DATA_DIR` (where the Gutenberg catalogue and the last
search are kept).

```pycon
>>> parse_query("https://doi.org/10.1371/journal.pone.0115069").doi
'10.1371/journal.pone.0115069'
>>> parse_query("978-0-262-03384-8").isbn
'9780262033848'
>>> parse_query("arXiv:1706.03762v5").arxiv_id
'1706.03762'
>>> asked = parse_query("origin of species darwin 1859")
>>> asked.text, asked.year
('origin of species darwin', '1859')
>>> parse_query("orwell 1984").text
'orwell 1984'
```

### Module Attributes

| [`ACCESS_ORDER`](#citeget.openaccess.ACCESS_ORDER)           | How a work can be had, best first.                                         |
|-------------------------------------------------------------------------|----------------------------------------------------------------------------|
| [`IA_LIBRARY_COLLECTIONS`](#citeget.openaccess.IA_LIBRARY_COLLECTIONS) | Internet Archive collections filled by libraries and by Project Gutenberg. |
| [`SOURCES`](#citeget.openaccess.SOURCES)                | Every source asked by default, by name.                                    |

### Functions

| [`load_last`](#citeget.openaccess.load_last)()                                        | The search kept by [`save_last()`](#citeget.openaccess.save_last); [`LookupError`](https://docs.python.org/3/builtins/exceptions.html#LookupError) if there is none.   |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`lookup`](#citeget.openaccess.lookup)(query, \*[, kind, limit, sources, workers]) | Ask every source for *query* and return one merged, ranked list.                                                                                                                     |
| [`merge_works`](#citeget.openaccess.merge_works)(works)                                 | One row per work, in the order first seen.                                                                                                                                           |
| [`parse_query`](#citeget.openaccess.parse_query)(text, \*[, kind])                      | Read *text* as a DOI, an arXiv id or an ISBN, else as words.                                                                                                                         |
| [`register_source`](#citeget.openaccess.register_source)(name, source)                      | Add a source, or replace the one of that name.                                                                                                                                       |
| [`save_last`](#citeget.openaccess.save_last)(found)                                   | Keep *found* so that `citeget get 2` knows which work is number 2.                                                                                                                   |
| [`where_else`](#citeget.openaccess.where_else)(work)                                   | Pages to borrow or buy *work*.                                                                                                                                                       |

### Classes

| [`FileLink`](#citeget.openaccess.FileLink)([url, format, source, size, md5, ...])   | One downloadable file.                                             |
|----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| [`Found`](#citeget.openaccess.Found)(query[, works, problems])                   | The answer to one search.                                          |
| [`Pointer`](#citeget.openaccess.Pointer)(how, where, url)                          | A page where a work that is not open can be borrowed or bought.    |
| [`Query`](#citeget.openaccess.Query)([text, doi, isbn, arxiv_id, kind, year])    | What the user typed, read as an identifier or as words.            |
| [`Work`](#citeget.openaccess.Work)(title[, authors, year, kind, access, ...])   | One book or article, with every open file the sources gave for it. |

### citeget.openaccess.ACCESS_ORDER *= ('open', 'unverified', 'borrow', 'closed')*

How a work can be had, best first.

### *class* citeget.openaccess.FileLink(url='', format='pdf', source='', size=0, md5='', item='', min_pages=0, version='', year='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One downloadable file. `item` names an Internet Archive item to look inside.

### *class* citeget.openaccess.Found(query, works=list(), problems=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

The answer to one search.

#### *property* is_clear *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether the first work is plainly the one meant, and no other is as good.

### citeget.openaccess.IA_LIBRARY_COLLECTIONS *= frozenset({'americana', 'biodiversity', 'blc', 'bostonpubliclibrary', 'cdl', 'cornell', 'europeanlibraries', 'fedlink', 'getty', 'gutenberg', 'harvard_university', 'internetarchivebooks', 'library_of_congress', 'medicalheritagelibrary', 'nationallibraryofscotland', 'newyorkpubliclibrary', 'princeton', 'smithsonian', 'toronto', 'unclibraries', 'university_of_illinois_urbana-champaign', 'wellcomelibrary', 'yale_university'})*

Internet Archive collections filled by libraries and by Project Gutenberg. Anyone
can upload to the rest, and type any year, title or licence there.

### *class* citeget.openaccess.Pointer(how, where, url)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A page where a work that is not open can be borrowed or bought.

### *class* citeget.openaccess.Query(text='', doi='', isbn='', arxiv_id='', kind='', year='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the user typed, read as an identifier or as words.

### citeget.openaccess.SOURCES *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[Query](#citeget.openaccess.Query), [int](https://docs.python.org/3/builtins/functions.html#int)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[Work](#citeget.openaccess.Work)]]]* *= {'CORE': <function core>, 'DOAB/OAPEN': <function doab_oapen>, 'Internet Archive': <function internet_archive>, 'Open Library': <function open_library>, 'OpenAlex': <function openalex>, 'Project Gutenberg': <function gutenberg>, 'Semantic Scholar': <function semantic_scholar>, 'Standard Ebooks': <function standard_ebooks>, 'Unpaywall': <function unpaywall>, 'arXiv': <function arxiv>}*

Every source asked by default, by name.

### *class* citeget.openaccess.Work(title, authors='', year='', kind='article', access='closed', doi='', arxiv_id='', isbns=(), files=(), sources=(), license='', page='', open_pages=(), note='', borrow_page='', kind_guessed=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One book or article, with every open file the sources gave for it.

### citeget.openaccess.load_last()

The search kept by [`save_last()`](#citeget.openaccess.save_last); [`LookupError`](https://docs.python.org/3/builtins/exceptions.html#LookupError) if there is none.

* **Return type:**
  [`Found`](#citeget.openaccess.Found)

### citeget.openaccess.lookup(query, `*`, kind='', limit=10, sources=None, workers=4)

Ask every source for *query* and return one merged, ranked list.

* **Parameters:**
  * **query** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Query`](#citeget.openaccess.Query)) – Words (title, author, or both), a DOI, an arXiv id or an ISBN.
  * **kind** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – `"book"` or `"article"`; empty for both.
  * **limit** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – Most works to return.
  * **sources** ([`Sequence`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – Names from [`SOURCES`](#citeget.openaccess.SOURCES) (default: all).
  * **workers** ([`int`](https://docs.python.org/3/builtins/functions.html#int)) – How many sources are asked at the same time.
* **Return type:**
  [`Found`](#citeget.openaccess.Found)

### citeget.openaccess.merge_works(works)

One row per work, in the order first seen.

A public upload never lends its files to an `open` row, so choosing an open
work can never download an unverified file.

```pycon
>>> a = Work("Dubliners", "Joyce, James", kind="book", access="open", sources=("A",))
>>> b = Work("Dubliners", "James Joyce", kind="book", access="borrow", sources=("B",))
>>> [(w.access, w.sources) for w in merge_works([a, b])]
[('open', ('A', 'B'))]
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Work`](#citeget.openaccess.Work)]

### citeget.openaccess.parse_query(text, `*`, kind='')

Read *text* as a DOI, an arXiv id or an ISBN, else as words.

* **Return type:**
  [`Query`](#citeget.openaccess.Query)

### citeget.openaccess.register_source(name, source)

Add a source, or replace the one of that name.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### citeget.openaccess.save_last(found)

Keep *found* so that `citeget get 2` knows which work is number 2.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### citeget.openaccess.where_else(work)

Pages to borrow or buy *work*. They are searches to open by hand, not checked.

```pycon
>>> [p.where for p in where_else(Work("Deep learning", doi="10.1038/nature14539"))]
['WorldCat (libraries near you)', 'the publisher']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`Pointer`](#citeget.openaccess.Pointer)]
