# citeget.delivery

Download one open work: resume if interrupted, and check it is the right, whole file.

Takes a [`citeget.openaccess.Work`](citeget.openaccess.html.md#citeget.openaccess.Work) and tries its files in order until one passes:

```default
from citeget.openaccess import lookup
from citeget.delivery import obtain

work = lookup("pride and prejudice austen").works[0]
got = obtain(work, "~/books")
print(got.path, got.identity, got.checks)
```

What a file must pass before it gets its final name:

- **whole**: as many bytes as the server announced, the checksum when the source
  publishes one, and a PDF whose pages can be counted or an EPUB whose every entry
  reads back. A “book” of a few pages from a publisher is refused as an excerpt.
- **right**: the title is looked for in the file itself. A file that plainly holds
  something else is refused; one with no text to read (a scan) is kept, and
  `Obtained.identity` says `"unconfirmed"`.

An interrupted download leaves a `.part` file beside the target. Asking for the
same work again continues it when the server can prove the file has not changed
(`If-Range`), and starts over when it cannot.

Only a work marked `open` is downloaded unless `allow_unverified=True`. Every
request goes through [`citeget.netguard`](citeget.netguard.html.md#module-citeget.netguard), whose per-response ceilings are kept:
a file larger than one response may be is fetched in ranges.

`CITEGET_TORRENT_COMMAND` (optional) names a command that downloads one torrent:
it is run with the address of an Internet Archive item’s `.torrent` as its last
argument and must print JSON with `complete` and `files` (`path`, `size`).

### Functions

| [`check_file`](#citeget.delivery.check_file)(path, work, link, \*[, total])        | `(identity, checks passed)` for a finished download; raises when it fails.     |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`fetch_resumable`](#citeget.delivery.fetch_resumable)(url, part, \*[, max_bytes, ...]) | Download *url* into *part*, continuing what is already there.                  |
| [`identify`](#citeget.delivery.identify)(work, text, \*[, listing])              | `(verdict, why)`: is *text*, read from a file, from *work*?                    |
| [`obtain`](#citeget.delivery.obtain)(work[, folder, format, ...])              | Download *work* into *folder*: the first of its files that passes every check. |

### Classes

| [`Obtained`](#citeget.delivery.Obtained)(path, source, identity[, checks, ...])   | A downloaded file and what was checked about it.   |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------|

### Exceptions

| [`ObtainError`](#citeget.delivery.ObtainError)(message[, tried, by_hand])   | No file of the work could be had; `tried` lists each one and why.   |
|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------|

### *exception* citeget.delivery.ObtainError(message, tried=None, by_hand=None)

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

No file of the work could be had; `tried` lists each one and why.

`by_hand` holds the addresses of open copies that a server would not give to a
program: a person’s browser usually gets them.

### *class* citeget.delivery.Obtained(path, source, identity, checks=list(), tried=list(), resumed_from=0, existed=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A downloaded file and what was checked about it.

### citeget.delivery.check_file(path, work, link, `*`, total=None)

`(identity, checks passed)` for a finished download; raises when it fails.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

### citeget.delivery.fetch_resumable(url, part, \*, max_bytes=2147483648, segment=67108864, attempts=4, sleep=<built-in function sleep>)

Download *url* into *part*, continuing what is already there.

Returns `{"size", "total", "resumed_from"}`; `total` is `None` when the
server never said how long the file is. On failure *part* is left in place, so
that the next call goes on from it.

Raises `_Refused` when the server refuses or keeps failing.

Only one process may write *part* at a time: [`obtain()`](#citeget.delivery.obtain) sees to that.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### citeget.delivery.identify(work, text, `*`, listing=False)

`(verdict, why)`: is *text*, read from a file, from *work*?

The verdict is `"confirmed"`, `"unconfirmed"` (nothing to go by) or
`"other"`. Form feeds in *text* part its pages. *listing* says that *text* is a
title field rather than pages, so even a short one can show another work.

Confirming takes whole words; refusing takes their absence even inside other
words, since text read from a PDF may run words together.

```pycon
>>> work = Work("Deep learning", "Yann LeCun; Yoshua Bengio")
>>> identify(work, "Deep learning. Yann LeCun, Yoshua Bengio & Geoffrey Hinton")[0]
'confirmed'
>>> identify(work, "A field guide to alpine flowers " * 10)[0]
'other'
>>> identify(work, "")[0]
'unconfirmed'
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### citeget.delivery.obtain(work, folder='.', `*`, format='', allow_unverified=False, torrent=False, on_try=None)

Download *work* into *folder*: the first of its files that passes every check.

* **Parameters:**
  * **work** ([`Work`](citeget.openaccess.html.md#citeget.openaccess.Work)) – A work from [`citeget.openaccess.lookup()`](citeget.openaccess.html.md#citeget.openaccess.lookup).
  * **folder** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)) – Where the file goes, named `title (authors, year)`.
  * **format** ([`str`](https://docs.python.org/3/builtins/stdtypes.html#str)) – Only this format (`"pdf"`, `"epub"`…).
  * **allow_unverified** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Also download an upload whose rights nobody checked.
  * **torrent** ([`bool`](https://docs.python.org/3/builtins/functions.html#bool)) – Use an Internet Archive item’s torrent (see the module’s notes).
  * **on_try** ([`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`FileLink`](citeget.openaccess.html.md#citeget.openaccess.FileLink)], [`None`](https://docs.python.org/3/builtins/constants.html#None)] | [`None`](https://docs.python.org/3/builtins/constants.html#None)) – Called with each file before it is tried.
* **Return type:**
  [`Obtained`](#citeget.delivery.Obtained)

Raises [`ObtainError`](#citeget.delivery.ObtainError), whose `tried` says what was wrong with each file.
