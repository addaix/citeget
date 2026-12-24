# About this build

This documentation was built on **2026-12-24 10:25 UTC** from commit 956fac1 on branch main, for **citeget 0.2.41** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 956fac1f6363b7bb2baf0c87615f73f01aa90f5e |
| Branch              | main                                     |
| Tags at this commit | 0.2.41                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/addaix/citeget        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | addaix/citeget                                                                |
| Run          | 51564753932                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 97a4e03c65894ea684dfe7dae8ae10d9cdd74f20 (in the history of the built commit) |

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

Latest release: 0.2.41, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/addaix/citeget && cd citeget
git checkout 956fac1f6363b7bb2baf0c87615f73f01aa90f5e
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
