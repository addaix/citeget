"""Number keyed citations in a Markdown draft and append a REFERENCES section.

The draft cites sources by key -- ``[@rc26]`` or ``[@a; @b]`` -- and a small
registry maps each key to ``title``, ``url`` and ``note``. :func:`number_citations`
replaces every keyed citation with its number (Vancouver order: numbered by first
citation, a repeated source reuses its number) and appends a REFERENCES section
of named hyperlinks. Moving a paragraph never breaks a number again.

It fails on a key missing from the registry, and reports registry entries that
were never cited. Citations inside fenced code blocks are left alone.

The registry may be a mapping, or a path to a JSON file (``.yaml``/``.yml`` too,
when ``pyyaml`` is installed -- it is not a dependency). An entry is either a
``{"title", "url", "note"}`` mapping or a ``[title, url, note]`` list; ``note``
is optional.

Seams (all keyword-only): ``pattern`` (what a citation looks like),
``format_numbers`` (how ``[1, 2]`` is written in the body), ``line_template``
(one reference line), ``heading`` (the section title).

>>> out = number_citations(
...     "A [@b]. B [@a; @b].",
...     {"a": ["Alpha", "https://a.example", "opened"], "b": {"title": "Beta", "url": "https://b.example"}},
... )
>>> print(out.text)  # doctest: +NORMALIZE_WHITESPACE
A [1]. B [2][1].
<BLANKLINE>
## REFERENCES
<BLANKLINE>
[1] [Beta](https://b.example)
<BLANKLINE>
[2] [Alpha](https://a.example) (opened)
<BLANKLINE>
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

#: ``[@key]`` or ``[@key1; @key2]``. Group 1 is the ``@key; @key`` body.
DEFAULT_PATTERN = re.compile(r"\[(@[\w:.-]+(?:\s*;\s*@[\w:.-]+)*)\]")
DEFAULT_LINE_TEMPLATE = "[{n}] [{title}]({url}){note}"
DEFAULT_HEADING = "## REFERENCES"
_FENCE = re.compile(r"^\s*(```|~~~)")


class UnknownCitationKey(KeyError):
    """A citation in the draft names a key the registry does not have."""

    def __str__(self):
        return f"citation key not in the registry: {self.args[0]}"


@dataclass
class Numbered:
    """Result of :func:`number_citations`."""

    text: str
    order: list[str] = field(default_factory=list)  # keys, by first citation
    unused: list[str] = field(default_factory=list)  # registry keys never cited


def _bracket_each(numbers: list[int]) -> str:
    return "".join(f"[{n}]" for n in numbers)


def load_registry(registry) -> Mapping:
    """A mapping, or a path to a JSON / (with pyyaml) YAML file, as a mapping."""
    if isinstance(registry, Mapping):
        return registry
    path = Path(registry).expanduser()
    text = path.read_text(encoding="utf-8")
    if path.suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as e:
            raise ImportError(
                "reading a YAML registry needs pyyaml (`pip install pyyaml`); "
                "or give the registry as JSON, or as a dict"
            ) from e
        return yaml.safe_load(text)
    return json.loads(text)


def _entry(key: str, raw) -> tuple[str, str, str]:
    if isinstance(raw, Mapping):
        title, url, note = raw.get("title"), raw.get("url"), raw.get("note", "")
    else:
        title, url, note = (list(raw) + [""])[:3]
    if not title or not url:
        raise ValueError(f"registry entry {key!r} needs a title and a url")
    return str(title), str(url), str(note or "")


def _replace_outside_fences(text: str, sub: Callable[[str], str]) -> str:
    out, chunk, fenced = [], [], False
    for line in text.splitlines(keepends=True):
        if _FENCE.match(line):
            if not fenced:
                out.append(sub("".join(chunk)))
                chunk = []
            fenced = not fenced
            out.append(line)
        elif fenced:
            out.append(line)
        else:
            chunk.append(line)
    out.append(sub("".join(chunk)))
    return "".join(out)


def number_citations(
    draft: str,
    registry,
    *,
    pattern: re.Pattern = DEFAULT_PATTERN,
    format_numbers: Callable[[list[int]], str] = _bracket_each,
    line_template: str = DEFAULT_LINE_TEMPLATE,
    heading: str = DEFAULT_HEADING,
) -> Numbered:
    """Replace keyed citations by numbers and append the REFERENCES section.

    ``line_template`` gets ``n``, ``key``, ``title``, ``url`` and ``note``;
    ``note`` is already wrapped as `` (note)`` (empty if there is none).
    Raises :class:`UnknownCitationKey` for a key not in the registry, and
    ``ValueError`` if the draft already has the ``heading`` line.
    """
    registry = load_registry(registry)
    if re.search(rf"^{re.escape(heading)}\s*$", draft, re.MULTILINE):
        raise ValueError(f"the draft already has a {heading!r} section")
    order: list[str] = []

    def number(match: re.Match) -> str:
        nums = []
        for key in (k.strip().lstrip("@") for k in match.group(1).split(";")):
            if key not in registry:
                raise UnknownCitationKey(key)
            if key not in order:
                order.append(key)
            nums.append(order.index(key) + 1)
        return format_numbers(nums)

    body = _replace_outside_fences(draft, lambda chunk: pattern.sub(number, chunk))
    lines = ["", heading, ""]
    for n, key in enumerate(order, start=1):
        title, url, note = _entry(key, registry[key])
        lines += [
            line_template.format(
                n=n, key=key, title=title, url=url, note=f" ({note})" if note else ""
            ),
            "",
        ]
    unused = sorted(set(registry) - set(order))
    return Numbered(body.rstrip() + "\n" + "\n".join(lines), order, unused)


def number_file(
    draft_path, registry, out_path=None, **kwargs
) -> Numbered:
    """:func:`number_citations` on files; writes ``out_path`` if given."""
    result = number_citations(
        Path(draft_path).expanduser().read_text(encoding="utf-8"), registry, **kwargs
    )
    if out_path is not None:
        Path(out_path).expanduser().write_text(result.text, encoding="utf-8")
    return result
