# Core Portable SNV + Savitzky-Golay + PLS

This recipe is the repository-side fixture for the V1 provider/repository/core
roundtrip gate. It deliberately uses only operators in the current
`nirs4all-core` portable subset:

- `KennardStone`
- `SNV`
- `SavitzkyGolay`
- `PLSRegression`

The recipe is not a benchmark winner. Its job is to prove that the repository
can serve a static pipeline descriptor that thin provider clients can resolve
and core language bindings can load without importing the Python provider layer.

## Requirements

Written with the classes of `n4m`, for nirs4all `>=1.11,<1.12`.
