<!-- SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later -->
# nirs4all-recipes

The public, versioned **collection of pre-configured, tested NIRS pipelines** for the
nirs4all ecosystem. Store a `nirs4all` or `dag-ml` pipeline — with or without fitted
artifacts — with provenance, validate and secure it, and serve it **by name** to every
nirs4all library and tool, across languages, plus a catalogue website at
[recipes.nirs4all.org](https://recipes.nirs4all.org).

```{admonition} Status
:class: note
0.3 beta, for nirs4all 1.11. The index of the catalogue has the `schema_version: 2`.
```

## Quickstart

```bash
pip install "nirs4all-recipes[nirs4all]"
```

```python
import nirs4all
import nirs4all_recipes as n4r

pipe = n4r.get("core_portable_snv_savgol_pls")          # by name: local, bundled or remote
result = nirs4all.run(pipe.to_nirs4all(), "my_dataset/")
print(result.best_rmse, result.best_r2)
```

`my_dataset/` holds your spectra and your values: `Xcal.csv` and `Ycal.csv` to train,
`Xval.csv` and `Yval.csv` to test. The [documentation of nirs4all](https://nirs4all.readthedocs.io) gives the
other forms of a dataset.

```{toctree}
:maxdepth: 2
:caption: Guide

getting_started
DESIGN
SPECIFICATION
ROADMAP
maintenance/quality_gates
maintenance/release_checklist
PROJECT_SERVICE
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
```

## The ecosystem

`nirs4all-recipes` is the **remote, name-addressable layer** the ecosystem otherwise
lacks: it stores the recipes that [`nirs4all`](https://github.com/GBeurier/nirs4all) runs
and [`nirs4all-benchmarks`](https://github.com/GBeurier/nirs4all-benchmarks) scores, and
serves them to nirs4all Studio and the portable/WASM bindings. It never re-implements NIRS,
IO, or ML logic.
