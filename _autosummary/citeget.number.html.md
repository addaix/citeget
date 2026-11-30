# citeget.number

Number keyed citations in a Markdown draft and append a REFERENCES section.

The draft cites sources by key – `[@rc26]` or `[@a; @b]` – and a small
registry maps each key to `title`, `url` and `note`. [`number_citations()`](#citeget.number.number_citations)
replaces every keyed citation with its number (Vancouver order: numbered by first
citation, a repeated source reuses its number) and appends a REFERENCES section
of named hyperlinks. Moving a paragraph never breaks a number again.

It fails on a key missing from the registry, and reports registry entries that
were never cited. Citations inside fenced code blocks are left alone.

The registry may be a mapping, or a path to a JSON file (`.yaml`/`.yml` too,
when `pyyaml` is installed – it is not a dependency). An entry is either a
`{"title", "url", "note"}` mapping or a `[title, url, note]` list; `note`
is optional.

Seams (all keyword-only): `pattern` (what a citation looks like),
`format_numbers` (how `[1, 2]` is written in the body), `line_template`
(one reference line), `heading` (the section title).

```pycon
>>> out = number_citations(
...     "A [@b]. B [@a; @b].",
...     {"a": ["Alpha", "https://a.example", "opened"], "b": {"title": "Beta", "url": "https://b.example"}},
... )
>>> print(out.text)
A [1]. B [2][1].

## REFERENCES

[1] [Beta](https://b.example)

[2] [Alpha](https://a.example) (opened)
```

### Module Attributes

| [`DEFAULT_PATTERN`](#citeget.number.DEFAULT_PATTERN)   | `[@key]` or `[@key1; @key2]`.   |
|--------------------------------------------------------------------|---------------------------------|

### Functions

| [`load_registry`](#citeget.number.load_registry)(registry)                       | A mapping, or a path to a JSON / (with pyyaml) YAML file, as a mapping.                                   |
|------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| [`number_citations`](#citeget.number.number_citations)(draft, registry, \*[, ...])  | Replace keyed citations by numbers and append the REFERENCES section.                                     |
| [`number_file`](#citeget.number.number_file)(draft_path, registry[, out_path]) | [`number_citations()`](#citeget.number.number_citations) on files; writes `out_path` if given. |

### Classes

| [`Numbered`](#citeget.number.Numbered)(text[, order, unused])   | Result of [`number_citations()`](#citeget.number.number_citations).   |
|------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|

### Exceptions

| [`UnknownCitationKey`](#citeget.number.UnknownCitationKey)   | A citation in the draft names a key the registry does not have.   |
|-----------------------------------------------------------------------|-------------------------------------------------------------------|

### citeget.number.DEFAULT_PATTERN *= re.compile('\\\\[(@[\\\\w:.-]+(?:\\\\s\*;\\\\s\*@[\\\\w:.-]+)\*)\\\\]')*

`[@key]` or `[@key1; @key2]`. Group 1 is the `@key; @key` body.

### *class* citeget.number.Numbered(text, order=list(), unused=list())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Result of [`number_citations()`](#citeget.number.number_citations).

### *exception* citeget.number.UnknownCitationKey

Bases: [`KeyError`](https://docs.python.org/3/builtins/exceptions.html#KeyError)

A citation in the draft names a key the registry does not have.

### citeget.number.load_registry(registry)

A mapping, or a path to a JSON / (with pyyaml) YAML file, as a mapping.

* **Return type:**
  [`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)

### citeget.number.number_citations(draft, registry, \*, pattern=re.compile('\\\\[(@[\\\\w:.-]+(?:\\\\s\*;\\\\s\*@[\\\\w:.-]+)\*)\\\\]'), format_numbers=<function \_bracket_each>, line_template='[{n}] [{title}]({url}){note}', heading='## REFERENCES')

Replace keyed citations by numbers and append the REFERENCES section.

`line_template` gets `n`, `key`, `title`, `url` and `note`;
`note` is already wrapped as \`\` (note)\`\` (empty if there is none).
Raises [`UnknownCitationKey`](#citeget.number.UnknownCitationKey) for a key not in the registry, and
`ValueError` if the draft already has the `heading` line.

* **Return type:**
  [`Numbered`](#citeget.number.Numbered)

### citeget.number.number_file(draft_path, registry, out_path=None, \*\*kwargs)

[`number_citations()`](#citeget.number.number_citations) on files; writes `out_path` if given.

* **Return type:**
  [`Numbered`](#citeget.number.Numbered)
