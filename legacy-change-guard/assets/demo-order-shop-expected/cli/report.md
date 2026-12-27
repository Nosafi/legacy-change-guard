# legacy-change-guard evidence report

- `run_id`: `cli`
- `created_at`: `2026-12-27T15:02:59.582584Z`
- `status`: **OBSERVED_EQUIVALENT**
- Behavioral success: **YES**

## Project

- `baseline.tree_hash`: `ecbe7b8f9a706f7fe262938074a314d941021239d0d5962e138b859b5e70b285`
- `candidate.tree_hash`: `ecbe7b8f9a706f7fe262938074a314d941021239d0d5962e138b859b5e70b285`
- `guard.frozen`: `True`
- `guard.valid`: `True`

## Cases / Cases

`planned=4`, `baseline_executed=4`, `candidate_executed=4`

| case_id | status | baseline attempts | candidate attempts | differences |
|---|---|---|---|---|
| cli/discount-order | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| cli/error-format | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| cli/implicit-default | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| cli/rounding | OBSERVED_EQUIVALENT | [1] | [1] | 0 |

## Differences / Differences

None

## Commands / Commands

| id | purpose | side | argv | exit_code | timed_out | log |
|---|---|---|---|---|---|---|
| cmd-baseline-guard | guard | baseline | `["node", "--test", ".legacy-change-guard/runs/cli/guard/guard.test.mjs"]` | 0 | False | commands/baseline.attempt-1.log |
| cmd-baseline-existing-tests | existing_tests | baseline | `["npm", "test"]` | 0 | False | commands/baseline.existing-tests.log |
| cmd-falsification-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/cli/guard/guard.test.mjs"]` | 1 | False | commands/falsification.attempt-1.log |
| cmd-falsification-control-1-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/cli/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-1.attempt-1.log |
| cmd-falsification-control-2-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/cli/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-2.attempt-1.log |
| cmd-falsification-control-3-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/cli/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-3.attempt-1.log |
| cmd-candidate-guard | guard | candidate | `["node", "--test", ".legacy-change-guard/runs/cli/guard/guard.test.mjs"]` | 0 | False | commands/candidate.attempt-1.log |
| cmd-candidate-existing-tests | existing_tests | candidate | `["npm", "test"]` | 0 | False | commands/candidate.existing-tests.log |

## Existing tests

{"baseline_status": "PASSED", "candidate_status": "PASSED", "command_ids": ["cmd-baseline-existing-tests", "cmd-candidate-existing-tests"], "status": "PASSED"}

## Falsification / Falsification

| control_id | status | detected | description |
|---|---|---|---|
| rounding | DETECTED | true | Change intermediate rounding from Math.round to Math.trunc |
| discount-order | DETECTED | true | Apply fixed coupon before percentage loyalty discount |
| implicit-default | DETECTED | true | Change the implicit default quantity from one to two |
| error-format | DETECTED | true | Change the public validation error message |

## Approvals

None

## Intentional changes

None

## Limitations / Limitations

- The synthetic demo intentionally has no initial characterization tests.

## Residual risks / Residual risks

- Conclusions are limited to executed cases and selected public boundaries.

## Artifacts

| path | required | sha256 |
|---|---|---|
| baseline.results.jsonl | True | `ff28ecd986f5f6a652496ec46daa32dde9ef840526484bda399bc54c4e2163b8` |
| candidate.results.jsonl | True | `beb4a0af17fe441d60d6132a30feec4b38771547ab0f6cda9e4ea34077bf5f99` |
| cases.jsonl | True | `dd1e1db63b7cb5a4a02d29912e3c69439180e80c1ac04635d015544c23abc353` |
| commands/baseline.attempt-1.log | True | `599f750748a3cde87484c9a88a02cdfc2d5350f1e7e85123b305036e8bf25e14` |
| commands/baseline.existing-tests.log | True | `3c3b211ff4f3944a0b1045e8135d29723f21d0626c242b8d1cb8af07da20ac68` |
| commands/candidate.attempt-1.log | True | `831fb97b3fda12ee4e1580ae6ecd24d84bef6c558625d10e1db469707f189d02` |
| commands/candidate.existing-tests.log | True | `47e4620e7653fc28774d31bc13dd666b6a54b401726a89088c04752210228360` |
| commands/falsification.attempt-1.log | True | `90c2ef1127ca0b6b359034e0e581888916a76f9ea79d7fe5649b5dae3f00f052` |
| commands/falsification.control-1.attempt-1.log | True | `6b4ecc36b5c989e8efdae70a1f3dff25edd49e7698d4e556768c2a8a1e6e5376` |
| commands/falsification.control-2.attempt-1.log | True | `97c281c8a13f32b9b5e74e1842bc8367352418f1a0d681a54a463de12755452b` |
| commands/falsification.control-3.attempt-1.log | True | `6c0105ee8794f3b90fc542659c03fc0cd129adaee45c21a8ce56e3a8c69be47d` |
| diff.json | True | `ecdb06cc2dfef8e2711c40368f1be5b0eefdf1707b77b531bca476e72475cef4` |
| expected.results.jsonl | True | `ff28ecd986f5f6a652496ec46daa32dde9ef840526484bda399bc54c4e2163b8` |
| falsification.control-1.results.jsonl | True | `3743d196f09bd4c72177deade7f09520bffb31c72ff4e7162b4f7a015b580cf6` |
| falsification.control-2.results.jsonl | True | `b7e4454f8b843cb5bd884307a85d1d8bd57fc94ab700b84f0408ef1784b9e70f` |
| falsification.control-3.results.jsonl | True | `1f203396be241391832d36177319acb9324e75e13ccb872b1623929494364b41` |
| falsification.results.jsonl | True | `d8d31d908a1055cb478f90fa4eb36f3a3e127db30f6d485f2be3feeeb11d6114` |
| guard/case-runner.mjs | True | `57b5046dd79c694648083a3ac85bff0893a8ed9fda2ffb02de4c0ad2d50d621e` |
| guard/guard.test.mjs | True | `d53e7b54354df52ee53864fc75ce91fe59effcab81f9f9b450959271c095b963` |
| guard/manifest.json | True | `86d4327cd4487b71d3685ecde5f0ea74b3c46e3ffeabf147003eb0c5ae317a57` |
| guard/mock-bootstrap.mjs | True | `db59d8394175e4c1195b49624fd5debf757f6e7624eb4325a3be46a12998db37` |
| report.md | True | `see report.json` |
