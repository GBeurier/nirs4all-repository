<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/horizontal-dark.svg">
    <img alt="nirs4all-recipes" src="assets/brand/horizontal.svg" width="440">
  </picture>
</p>

# nirs4all-recipes

> **Status: 0.3 beta**, for nirs4all 1.11. The index of the catalogue has the `schema_version: 2`. Catalogue website:
> **[recipes.nirs4all.org](https://recipes.nirs4all.org)**.

The public, versioned **collection of pre-configured, tested nirs4all pipelines** —
ready-to-run recipes (preprocessing → model → evaluation) stored with provenance,
validated against reference datasets, and loadable **by name** instead of rebuilt by
hand. It is the remote, name-addressable layer the ecosystem otherwise lacks.

Part of the [nirs4all ecosystem](https://github.com/GBeurier/nirs4all-ecosystem).
See also the public [open-source NIRS tools](https://nirs4all.org/open-source-nirs-tools.html)
hub for the file readers, datasets, methods engine, browser modelling app, reproducible
pipeline recipes, papers archive, benchmarks, and release cockpit.

## What it does

- **Store** pipelines — `nirs4all` recipes or `dag-ml` recipes, **with or without**
  fitted artifacts — as portable, content-addressed bundles with full provenance.
- **Validate** them statically (schema, structure, checksums) and functionally (re-run
  against a pinned reference dataset and compare to recorded metrics).
- **Secure** them — recipe class allow-listing, pickle-opcode scanning, SHA-256
  tamper-evidence, trust tiers, and a publication gate.
- **Serve** them by name through a language-agnostic static contract (a canonical-JSON
  `index.json` + content-addressed bundles over HTTPS) consumed by the Python reference
  client and thin clients in any language.
- **Publish** a catalogue website listing every pipeline, its metadata, provenance, and
  validation status.

## Install & use

```bash
pip install nirs4all-recipes
```

Install the optional execution/strict-validation integration with:

```bash
pip install "nirs4all-recipes[nirs4all]"
```

That extra installs nirs4all 1.11, the version that runs the recipes. Recipes itself remains lightweight and can browse or fetch
recipes without installing nirs4all: `n4r.list(framework="nirs4all")` lists them.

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

For provider/core clients that want explicit preset/pipeline names,
`get_pipeline_list()`, `get_pipeline()`, and `get_bundle()` are the stable
provider-facing entry points for the same read-only catalogue semantics.

The `n4a-recipes` CLI is the maintenance interface
(`list` / `show` / `get` / `add` / `validate` / `scan` / `build` / `site` / `evaluate` /
`publish`).

## How a pipeline is stored

Each pipeline is a directory `pipelines/<id>/`:

| File | Role |
|---|---|
| `descriptor.yaml` | the schema-validated descriptor (the unit of catalogue membership) |
| `pipeline.json` | the **recipe** — a nirs4all config or a dag-ml DSL |
| `card.md` | a human-readable card (rendered into the site) |
| `manifest.json` | generated content manifest (per-file SHA-256) |
| `ro-crate-metadata.json` | generated RO-Crate provenance + tamper-evidence manifest |
| `artifacts/<sha256>` | content-addressed fitted artifact blobs (fitted pipelines only) |

The generated `catalog/index.json` is the single cross-language registry, served at
`/data/index.json` and bundled into the wheel for offline resolution. The envelope is
dag-ml's Research-Provenance-Package shape, so one format serves both ecosystems.

See [`docs/DESIGN.md`](docs/DESIGN.md), [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md),
and [`docs/ROADMAP.md`](docs/ROADMAP.md). Security model: [`SECURITY.md`](SECURITY.md).

## Relationship to the rest of the ecosystem

- Recipes are expressed against the public **nirs4all** pipeline surface (or the
  **dag-ml** DSL) and executed by their engines; this repo does **not** re-implement
  NIRS, IO, or ML logic.
- They are scored and ranked in **nirs4all-benchmarks**; this repo is the *source of the
  recipes*, the benchmarks repo is *where they are run and ranked*.
- Reference datasets come from **nirs4all-datasets** (by name / DOI); never re-hosted here.

## Development (green gate)

```bash
ruff check .
mypy src/nirs4all_recipes
n4a-recipes validate --all
n4a-recipes build && git diff --exit-code   # generated artifacts are current
pytest -m "not network and not evaluate"
```

## Release hygiene

GitHub Releases are expected to carry the same wheel and sdist built by the release
workflow, so clients that fall back to GitHub Release assets do not land on source-only
tags. On `release.published`, `.github/workflows/publish.yml` builds `dist/`, uploads
those files to the GitHub Release, and verifies that a `*.whl` and `*.tar.gz` are
attached. Manual dry-runs remain build-only.

To audit an existing release without publishing or touching PyPI:

```bash
python scripts/check_release_assets.py --repo GBeurier/nirs4all-recipes
python scripts/check_release_assets.py --repo GBeurier/nirs4all-recipes --tag v0.1.8
```

The check uses `GH_TOKEN`/`GITHUB_TOKEN` or local `gh` credentials when available, to
avoid anonymous GitHub API rate limits.

## License

Pipeline **code / configurations** are dual-licensed open-source —
**`CeCILL-2.1 OR AGPL-3.0-or-later`**. The copyleft terms permit commercial use; an
optional **commercial license** is available for proprietary/closed-source use that
cannot meet the copyleft obligations (contact <nirs4all-admin@cirad.fr>). Bundled
**content** (cards, metadata, the website) is **CC-BY-4.0**. See
[`LICENSING.md`](LICENSING.md) and [`LICENSES/`](LICENSES/).

### Studio preset catalogue

The main gallery uses the ten default Studio presets, ordered by complexity, with
separate regression and classification recipe bundles. Existing recipes
remain available under **Additional recipes** and through the API.

The committed definitions still originate in Studio. Recipes serves their content;
the ownership inversion to Recipes as the authoring source remains deferred to the
joint Studio/UI batch. The following is the existing maintenance sequence for that
joint batch, not an instruction to regenerate snapshots during backend-only work.
First regenerate the shared snapshot with
`nirs4all-ui/scripts/sync-studio-presets.py --studio ../nirs4all-studio` and update
the pinned UI artifact in each consumer. Studio's `check:ui-package` checks the
original YAML hashes; the `build:cards` script of Recipes refuses a snapshot that differs
from the shared catalogue consumed by Web.

Then update the Recipes bundles from the same Studio checkout:

```bash
python scripts/sync_studio_presets.py --studio ../nirs4all-studio
npm ci --ignore-scripts
npm run build:cards
n4a-recipes validate --all
n4a-recipes site --out site
```

The snapshot records the source commit and each original YAML file's SHA-256.
Recipes are copied without translating their operators or search spaces. The
importer preserves every parsed variant key except the root `format` transport marker;
site parity compares the complete resulting tree. Synthetic fixture tests cover this
path without running sync against Studio. The
cards and their statistics are rendered by `PipelinePresetCard` and the canonical
preview helpers from the pinned `nirs4all-ui` package. `npm run check:cards` checks
rendering freshness in CI. Python site builds read these checked static artifacts,
so the installed Python package and published site need no JavaScript runtime.
Browser verification uses a locally installed Chrome/Chromium:

```bash
python -m http.server 4347 --bind 127.0.0.1 --directory site
# In another terminal; set CHROME to your Chromium executable if needed:
npm run test:site
```

Imported recipes are marked as unevaluated; importing a preset does not establish
benchmark results or install its optional model dependencies.

`Pipeline.recipe()` preserves the admitted JSON tree, including bare lists and the
`steps` alias and recursive mapping insertion order. Ambiguous aliases and non-JSON inputs are refused. `to_nirs4all()`
also refuses root fields that downstream config readers may discard. Manifest and
index entries, plus `Pipeline.execution_requirements()`, provide derived framework,
format and class-reference roots with unproven versions, profiles, operations and
artifact versions explicitly unknown. Dependency coverage is also explicitly unknown:
observations use recipe-node reference contexts, exclude ordinary dotted metadata
and parameter strings, and do not resolve indirect imports or native aliases.
Storage is not runtime qualification; see
[`SPECIFICATION.md`](docs/SPECIFICATION.md#derived-execution-requirements).
