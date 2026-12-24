# About this build

This documentation was built on **2026-12-24 05:22 UTC** from commit 5f36eaa on branch main, for **citeget 0.2.39** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 5f36eaaea101a2a92a45bdc1b5fdc0b49175b87e |
| Branch              | main                                     |
| Tags at this commit | 0.2.39                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/citeget        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/citeget                                                                |
| Run          | 51516769492                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 65ba03ea8bd41f396ed1611166c0ab88dbf3ad2c (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #7c397d                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.2.39, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/citeget && cd citeget
git checkout 5f36eaaea101a2a92a45bdc1b5fdc0b49175b87e
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
