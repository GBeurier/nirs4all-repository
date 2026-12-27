<!-- SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later -->
# Getting started

## Install

```bash
pip install nirs4all-recipes
```

The package is pure-Python and lightweight; `numpy` / `nirs4all` / `dag-ml` are imported
only on the paths that need them (functional evaluation and opt-in framework checks).
The data bridges do not import frameworks or qualify runtime support.

For strict recipe validation and functional evaluation, install the integration extra:

```bash
pip install "nirs4all-recipes[nirs4all]"
```

It asks for nirs4all `>=1.11,<1.12`, the version for which the recipes are written.
The test `tests/test_recipes_run.py` runs every nirs4all recipe with it on a small dataset. The
recipes with TabPFN, XGBoost, LightGBM or a network also need these libraries.

## Browse and resolve pipelines

```python
import nirs4all_recipes as n4r

# Browse the catalogue (filters: framework, task, tag, kind, trust)
for entry in n4r.list(framework="nirs4all", task="regression"):
    print(entry["id"], "—", entry["summary"])

# Inspect one pipeline's full descriptor
n4r.card("snv_savgol_pls")

# Resolve by name: local checkout → wheel-bundled catalogue → remote (sha256-verified)
pipe = n4r.get("snv_savgol_pls")
print(pipe.execution_requirements())  # unproven versions/profiles/operations are unknown
```

## Run a recipe with nirs4all

```python
import nirs4all
pipe = n4r.get("snv_savgol_pls")
result = nirs4all.run(pipe.to_nirs4all(), "my_dataset/")
```

Confirm the installed runtime accepts the complete recipe before executing it.
`recipe()` returns the exact admitted JSON tree. `to_nirs4all()` raises `BridgeError`
for root keys outside `pipeline`/`steps`, `random_state`, `root_seed`, `name`, `description`;
these could otherwise be silently dropped downstream. Nested support remains the
runtime's responsibility. Recipe admission requires `.json` files and strict JSON
values; it does not convert YAML or normalize list/alias shapes.

## The command line

The `n4a-recipes` CLI is the maintenance interface:

```bash
n4a-recipes list                       # browse
n4a-recipes show snv_savgol_pls        # full descriptor
n4a-recipes get snv_savgol_pls         # fetch to cache, print path
n4a-recipes add my_pipe --recipe recipe.json --framework nirs4all
n4a-recipes validate --all             # schema + structure + checksums + security
n4a-recipes scan my_pipe               # security scan only
n4a-recipes build                      # regenerate manifests + catalog/index.json
n4a-recipes site --out site            # render the catalogue website
n4a-recipes evaluate my_pipe           # run against the reference dataset
n4a-recipes publish my_pipe            # check the publication gate
```

## Cross-language consumption

The catalogue is a static contract: any language fetches
`https://recipes.nirs4all.org/data/index.json`, looks up a pipeline, downloads its
recipe `url`, and verifies the published `sha256`. See {doc}`SPECIFICATION` §9.

A recipe runs in every language when all its operators are native methods, named `n4m:` and an ID.
`core_portable_snv_savgol_pls` is one. The others name classes of Python. Put the file of the recipe
under `dsl`. In JavaScript, with `data` from `dataset-read` of Core:

```javascript
const recipe = { schema: 'dag-ml.pipeline-dsl.v1', dsl: JSON.parse(fs.readFileSync('pipeline.json', 'utf8')) };
const model = await runPipeline(data, recipe);
```

R takes the steps, `nirs4all_run(recipe$pipeline, data)`, and Octave the same structure as JavaScript.
Without a language, the command `pipeline-run` of `nirs4all-core-archive` reads
`{"dataset": data, "pipeline": recipe}`. See
[datasets and folds](https://github.com/GBeurier/nirs4all-core/blob/main/docs/datasets_and_folds.md) of Core.
