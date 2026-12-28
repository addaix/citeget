# About this build

This documentation was built on **2026-12-28 04:28 UTC** from commit 15c737a on branch main, for **citeget 0.2.42** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 15c737a3e8f05ccbba8118b01bd95578a5ddae95 |
| Branch              | main                                     |
| Tags at this commit | 0.2.42                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/citeget        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/citeget                                                                |
| Run          | 52224079151                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | dd1c523eea170fa1d20e24e481130acce1eef212 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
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

Latest release: 0.2.42, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/citeget && cd citeget
git checkout 15c737a3e8f05ccbba8118b01bd95578a5ddae95
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
