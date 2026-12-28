<!-- SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later -->
# Changelog

All notable changes to **nirs4all-recipes** are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the public surface is stable in
shape but may still change before `1.0`.

## [0.3.0] - Unreleased

Strict validation now reads recipes through `nirs4all.command` in SDK 1.11.

The project is now **nirs4all-recipes**. Its former name, nirs4all-repository, ends with
0.2.0. The old names are not accepted: there is no alias module, and files or credentials
with the old names are refused.

### Moving from nirs4all-repository

| | Old name | New name |
| --- | --- | --- |
| Distribution | `nirs4all-repository` | `nirs4all-recipes` |
| Python import | `nirs4all_repository` | `nirs4all_recipes` |
| Commands | `n4a-repository`, `n4a-repository-project` | `n4a-recipes`, `n4a-recipes-project` |
| Environment variables | `NIRS4ALL_REPOSITORY_ROOT`, `_CACHE`, `_BASE_URL`, `_ALLOWLIST` | `NIRS4ALL_RECIPES_ROOT`, `_CACHE`, `_BASE_URL`, `_ALLOWLIST` |
| Cache folder | `~/.cache/nirs4all-repository` | `~/.cache/nirs4all-recipes` |
| Service route | `/api/repository` | `/api/recipes` |
| Access service and rights | `repository`, `repository.read`, `repository.add` | `recipes`, `recipes.read`, `recipes.add` |
| Destination of a hosted publication | `repository` | `recipes` |
| Derived requirements | `nirs4all-repository.execution-requirements.v1` | `nirs4all-recipes.execution-requirements.v1` |
| Project submission | `nirs4all-repository/project-submission/v1` | `nirs4all-recipes/project-submission/v1` |
| Project record | `nirs4all-repository/project-record/v1` | `nirs4all-recipes/project-record/v1` |
| Public recipe | `repository.project-public-recipe/v1` | `recipes.project-public-recipe/v1` |
| Catalogue index | `schema_version` 1 with `repository`, `repository_version` | `schema_version` 2 with `catalog`, `catalog_version` |
| Studio presets | `repository_variants` | `catalog_variants` |
| Catalogue functions | `build_catalog`, `build_index` with `repository_version` | the same with `catalog_version` |
| Surface contract | `n4a.repository-public-v1-surface/v1`, `nirs4all.repository.catalog` | `n4a.recipes-public-v1-surface/v1`, `nirs4all.recipes.catalog` |
| Website | `https://repository.nirs4all.org` | `https://recipes.nirs4all.org` |
| Documentation | `https://nirs4all-repository.readthedocs.io` | `https://nirs4all-recipes.readthedocs.io` |
| Source code | `https://github.com/GBeurier/nirs4all-repository` | `https://github.com/GBeurier/nirs4all-recipes` |

Issue new credentials, and add the private recipes again to an empty project store: the
identity of a record contains the schema ID, so an old record reads as `corrupt_record`.
`n4a-recipes build` updates the index of a catalogue folder made with 0.2.0.

### Added

- `get` and `fetch` accept `server_url` with a token, and `upload` sends a bundle, for
  private project recipes on a loopback or verified HTTPS service. `ProjectClient` gains
  `principal`, `resolve` and `get`, with pinned identities and a private cache.
- `tests/test_recipes_run.py` runs every nirs4all recipe with nirs4all 1.11 on a small dataset, each choice
  of the sweeps, and the portable recipe in Core without Python.
- `get_public` and `fetch_public` acquire an experimental recipe that a project published
  on a nirs4all-server host, without credentials.

### Changed

- Write the 26 recipes with the classes of `n4m`, for nirs4all `>=1.11,<1.12`. The old
  default values are written where those of `n4m` differ. The O-PLS model is now an
  `OSC` filter followed by a PLS, which is what the old class computed. Their version
  is 1.1.0.
- `studio_ultra_pls_classification` takes `n4m.roles.OPLSDA`, with one column for each class.
  The old class filtered the spectra with the class numbers 0, 1, 2 as if they were a quantity.
- **Seven classification recipes give other scores**: `studio_complex_pls`, `complex_trees`,
  `nonlinear_exploration`, `deep_nonlinear_exploration`, `ultra_pls`, `ultra_trees` and
  `ultra_slow`. They no longer offer `n4m.roles.OSC` before the model. It read the class
  numbers 0, 1, 2 as a quantity, so the same classes under other names gave another
  accuracy. The regression recipes keep it.
- Two operators give other values. `EMSC` divided by a mean of zero, and its spectra reached
  1e21: they are now usable. `WaveletDenoise` stops at the largest level that PyWavelets advises,
  which changes spectra below 224 wavelengths by about 0.1 %.
- The five regression recipes with `SPXYFold` and a choice of preprocessing name the
  splitter first. All choices are compared on the same folds. nirs4all 1.10 refused them.
- The four `studio_*nonlinear_exploration_*` recipes no longer give a cyclic learning rate.
  The Torch controller of nirs4all never read these options and refuses them.
- The AOM-PLS classifier is `n4m.roles.AOMPLSDA`, new in Methods 1.11, with the same number
  of components. The regression model is `n4m.roles.AOMPLS`. It tries the operators of the AOM
  paper with 5 folds, the defaults of Methods 1.11, and no longer names `scale_x`, which never
  had an effect.
- The `nirs4all` extra asks for nirs4all `>=1.11,<1.12`. The support of the versions 0.10 to
  1.0.0rc2 ends, with the pinned source trees in `contracts/public-v1-surface.n4a.json`.
  `scripts/check_public_v1_surface.py` reads every nirs4all recipe with the Core of the installed nirs4all.
- The `datasets` extra asks for Datasets `>=0.5,<0.6`, whose extras fit nirs4all 1.11.
- The security scan admits the complete path of a public class in `n4m.roles`,
  `n4m.model_selection` and `n4m.model_selection.aom_search`, and the complete ID of a native method,
  as `n4m:preprocessing.scatter.snv`. It still refuses `n4m:pls` and `n4m.SNV`.
- `core_portable_snv_savgol_pls` names native methods only, with `root_seed`: Core runs the same file in
  every language. Its PLS was a class of scikit-learn, which needs Python. `to_nirs4all` admits `root_seed`.
- The four `studio_*nonlinear_exploration_*` recipes name their network by `class`. nirs4all 1.11 refused
  `function` with `framework`.
- `validate --strict` asks Core to read the recipe, with the keywords of DAG-ML, and names an unknown one. It
  called `nirs4all.PipelineConfigs`, which 1.11 does not have, and said that nirs4all was not installed. The
  own list of step keywords is gone: `{"step": ...}`, a keyword of DAG-ML, is no longer refused.
- `evaluate` compares each recorded score with the score of its own partition. It compared the validation
  score with the one of the test.
- `validate --strict` and `publish` refuse a class of `n4m` that the installed
  nirs4all-methods does not have, such as `n4m.roles.StandardNormalVariate` for
  `n4m.roles.SNV`. Without nirs4all-methods, a line says that the classes were not checked.
- `publish` also reads the recipe with nirs4all, as `validate --strict`, and both commands
  print the warnings of this check. They were not shown.
- `ProjectClient` takes an explicit token first, then a token file, then
  `NIRS4ALL_PROJECT_TOKEN`. The environment variable came first before.
- A token file must belong to the current user and have no other hard link.

## [0.2.0] - 2026-12-19

### Added

- Preserve DAG-ML GraphSpec v1 recipes and their optional `requirements.json`
  through catalogues and local project records. Install the `dagml` extra
  for owner validation. Retrieval preserves bytes without installing or
  executing an extension.

### Changed

- The execution requirements schema admits `dag-ml/graph-spec`. Consumers
  with a closed set of recipe formats need to opt into this series before
  using the new format. Existing catalogue recipes are unchanged.
- Distinguish graph revisions by descriptor and requirements hashes in the
  download cache. Check the source files against project record metadata
  before materialization.

## [0.1.15] - 2026-11-10

### Fixed

- Write generated catalogue JSON, descriptor/card files and the exported registry
  with explicit LF line endings, consistent with the existing checkout contract.
- Test scaffold LF/CRLF inputs against its defined ordered LF output and read
  UTF-8 catalogue references independently of the test host's locale.

### Changed

- Synchronize package, citation, public-surface and catalogue release metadata.
  Existing recipe content, byte hashes and execution requirements are unchanged.

## [0.1.14]

### Added

- Add the optional POSIX localhost project-token recipe service, independent access
  leaf, immutable project records, byte-preserving submission contract and dedicated
  Python client. Public delivery, YAML/fitted admission and consumer integration
  remain deferred; see `docs/PROJECT_SERVICE.md`.

### Fixed

- Guard descriptor bytes at both file and remote-card owner boundaries. The Python
  reader now refuses anchors/aliases, merge keys, all explicit tags, sexagesimal
  numbers, duplicate keys, nonfinite values, invalid UTF-8 and unencodable strings,
  and enforces 1 MiB, depth 32 and 20000 event bounds before construction. Errors
  carry fixed local codes. UTF-8 BOM and quoted descriptive strings remain accepted;
  ordinary implicit YAML 1.1 and schema coercion remain.

- Preserve complete parsed recipe trees, list/alias shapes and nested mapping order
  through scaffold, APIs, exports and synthetic preset imports; refuse ambiguous
  aliases, strict-JSON coercions and lossy nirs4all root handoffs.
- Detect explicit component and recipe-node references without treating dotted
  metadata, versions, node identifiers or ordinary parameter strings as dependencies.
  Keep dependency coverage and execution qualification explicitly unknown.
- Validate derived requirements and schema versions at local/remote index and
  manifest boundaries; reject undeclared statuses and inconsistent observations.
- Refuse duplicate YAML import keys and type/order or variant-mapping differences
  in backend preset parity. Existing recipes, descriptors and Studio assets remain
  unchanged; Studio authoring ownership migration is still deferred.

## [0.1.13] - 2026-11-03

### Added
- Studio preset catalogue: the ten default Studio presets (simple, fast result, simple trees,
  complex PLS, complex trees, nonlinear exploration, ultra PLS, ultra trees, deep nonlinear
  exploration, ultra slow) as 20 `studio_*` recipes with regression and classification variants.
  Recipes are copied unchanged from Studio's authored YAML, marked `draft` and unevaluated.
  `catalog/studio-presets.json` records the Studio source commit and the SHA-256 of every
  authored file; it and the pre-rendered preset cards ship in the wheel.
- `scripts/sync_studio_presets.py` imports the presets from a Studio checkout, and
  `npm run build:cards` / `npm run check:cards` render and verify the preset cards with the
  shared `PipelinePresetCard` of the pinned `nirs4all-ui` 0.2.1 artifact, refusing a snapshot that
  differs from the catalogue consumed by Web. CI and the Pages deployment run `check:cards`.
  `npm run test:site` is a browser smoke test of the built site.
- Accept `tabpfn` among the allow-listed recipe module roots and `_cartesian_` as a nirs4all step
  keyword, as the Studio presets use both.

### Changed
- The catalogue site opens on the Studio presets with a task filter, a responsive layout and
  accessible filter chips; the previous recipes are listed under "Additional repository recipes".
- The Repository surface contract keeps the five original train recipes required and reports the
  other catalogue recipes as `additional_recipe_ids`, so new recipes do not rewrite the frozen
  R1/R2/R3 compatibility evidence. All 25 nirs4all recipes load through the public
  `nirs4all.PipelineConfigs` on nirs4all 0.13.0 and 1.4.14.
- Pin catalogue line endings to LF in `.gitattributes` so bundle checksums verify on every platform.
- Remove maintenance plans already archived in the consolidated ecosystem backlog.

### Fixed
- The `studio_fast_result_regression`, `studio_complex_pls_regression` and
  `studio_ultra_slow_regression` recipes pass the native AOM-PLS keywords (`max_components`,
  `center_x`, `scale_x`), and the ultra slow search tunes `max_components` 1..27. The previous
  `n_components`/`center`/`scale` (and `n_orth`/`operator_index`) were dropped by nirs4all 1.4, so
  the 12-component model ran with `max_components=3` and the search tuned nothing. Synced from
  Studio through `nirs4all-ui` 0.2.1.
- `core_portable_snv_savgol_pls` no longer passes `mode`/`cval` to `SavitzkyGolay`, which does not
  accept them (nirs4all 1.4.15 rejects unknown keywords); the values were the defaults.
- Every nirs4all recipe was checked on nirs4all 1.4.15: each step instantiates with all of its
  keywords, and each model step fits behind SNV and the recipe splitter with tuning trials capped
  (TabPFN and deep-learning steps not exercised).

### CI
- Update the CodeQL actions to 4.38.3 and `pypa/gh-action-pypi-publish` to 1.14.3.

## [0.1.12] - 2026-09-04

### Changed
- Repin the Repository public-surface contract to the rollback-corrected Python
  R2/R3 candidate heads, with R3 retained as the direct child of R2.
- Supersede the `0.1.11` compatibility receipt without removing that historical
  release. No public API, provider entry point, or bundled recipe changes.

## [0.1.11] - 2026-09-03

### Fixed
- Extend the optional nirs4all integration window through R1 (`0.13.0`) and the
  R2/R3 `1.0.0rc*` train while retaining compatibility with 0.10–0.12.
- Use the public `nirs4all.PipelineConfigs` export for strict recipe validation instead
  of depending on nirs4all's internal module layout.
- Keep the public `fetch()` function callable after the same-named internal module has
  been imported, including through provider `get_bundle()` calls.
- Require exact agreement between the release tag, `VERSION`, wheel, and sdist before
  upload, and keep manual publication dispatches build-only.

### Tests
- Freeze the Repository public/provider surface and prove all five bundled nirs4all
  recipes load through public `PipelineConfigs` on the exact R1/R2/R3 source heads.

## [0.1.10] - 2026-07-08

### Fixed
- Regenerate the committed catalogue index for the provider-entry-point
  documentation release.

## [0.1.9] - 2026-07-08

### Changed
- Clarify that `get_pipeline_list()`, `get_pipeline()`, and `get_bundle()` are the
  canonical provider-facing API entry points.

## [0.1.8] - 2026-07-08

### Changed
- Reword provider-facing `get_pipeline_list()`, `get_pipeline()`, and
  `get_bundle()` as stable entry points in the provider contract. No
  behavior changed.

## [0.1.7] - 2026-07-08

### Changed
- Remove the retired `list_pipelines()` compatibility method from the public Python
  API and docs. `get_pipeline_list()` is the single provider-facing list method.

## [0.1.6] - 2026-07-06

### Added
- Add a release-asset hygiene check for latest or tagged GitHub Releases.

### Fixed
- Scan fitted pickle artifacts during validation and publication security checks.

### CI
- Attach the built wheel and sdist to GitHub Releases and verify both assets before the
  release workflow finishes.

## [0.1.5] - 2026-07-06

### Fixed
- Regenerate the committed catalogue index after the 0.1.4 package version bump.

## [0.1.4] - 2026-07-06

Changes on `main` after the `v0.1.3` tag.

### Added
- Core portable repository recipe.

### CI
- Preserve the custom GitHub Pages domain and add a dry-run dispatch path for repository publishing.

### Tests
- Reject archival paper step records in recipes.

## [0.1.2] - 2026-07-03

Released together with 0.1.1 (same tree). Additive changes on top of the 0.1.0 beta; the
storage envelope and the cross-language `index.json` contract (`schema_version: 1`) are unchanged.

### Added
- Provider-facing pipeline entry points exposed on the public API.

### Fixed
- Platform-independent `is_safe_relpath` (Windows path-safety).
- Canonical SEO metadata and the canonical nirs4all.org teal palette on the site.

### CI
- Emit a coverage artifact (`coverage.xml`) for the nirs4all cockpit; cover `rc/**` branches.

## [0.1.0] - 2026-06-17

The first beta. Freezes the storage envelope and the cross-language `index.json`
contract at `schema_version: 1`.

### Added
- `nirs4all_repository` package (pure-Python, src-layout): `get` / `fetch` / `list` /
  `card`, the `Pipeline` handle with `to_nirs4all()` / `to_dagml()` bridges, and
  `Settings`. Resolution is local checkout → wheel-bundled catalogue → remote
  (SHA-256-verified, content-addressed cache).
- `PipelineDescriptor` schema (Pydantic v2) with a dag-ml-style schema-version
  compatibility gate (`SCHEMA_VERSION` / `MIN_READABLE` / `MIN_WRITABLE`).
- Storage envelope `pipelines/<id>/` (descriptor + recipe + card + generated
  `manifest.json` + RO-Crate metadata) and the canonical-JSON `catalog/index.json`
  registry. Supports **recipe** and **fitted** (`storage: inline`) pipelines.
- Validation: hermetic static validation (schema, structure, checksums, security) and
  functional `evaluate` against a reference dataset.
- Security: curated recipe class allow-list, pickle-opcode scan, SHA-256 tamper-evidence,
  trust tiers, and a publication gate requiring functional validation for
  official/community pipelines.
- `n4a-repository` CLI (`list` / `show` / `get` / `add` / `validate` / `scan` / `build` /
  `site` / `evaluate` / `publish`).
- Static catalogue-site renderer for `repository.nirs4all.org` (brand-faithful, safe
  Markdown, GitHub Pages deploy).
- Seed catalogue: four `nirs4all` recipes and one `dag-ml` recipe.
- ReadTheDocs (Sphinx + furo) documentation and the DESIGN / SPECIFICATION / ROADMAP set.
