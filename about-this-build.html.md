# About this build

This documentation was built on **2026-12-24 08:50 UTC** from commit 8be99af on branch main, for **citeget 0.2.40** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 8be99afa52142e50c0fcb2107db6ea694b55d94b |
| Branch              | main                                     |
| Tags at this commit | 0.2.40                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/citeget        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/citeget                                                                |
| Run          | 51548866598                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | f2e044a767ba10f3ec81f39cda02a0fa03408cef (in the history of the built commit) |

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

Latest release: 0.2.40, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/citeget && cd citeget
git checkout 8be99afa52142e50c0fcb2107db6ea694b55d94b
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
