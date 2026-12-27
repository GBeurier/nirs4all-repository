# Core Portable SNV + Savitzky-Golay + PLS

Every language runs this recipe: Python, R, JavaScript, Octave, Rust and the command line of
Core. It names only native methods:

- `n4m:splitters.kennard_stone`
- `n4m:preprocessing.scatter.snv`
- `n4m:preprocessing.derivatives.savitzky_golay`
- `n4m:models.pls.pls_regression`, with 2, 4, 6, 8 or 10 components

The recipe is not a benchmark winner. Its job is to prove that the repository
can serve a static pipeline descriptor that thin provider clients can resolve
and core language bindings can load without importing the Python provider layer.

## Requirements

Written with the methods of `n4m`, for nirs4all `>=1.11,<1.12` and nirs4all-core `>=0.11,<0.12`.
