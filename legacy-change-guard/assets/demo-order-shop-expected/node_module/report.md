# legacy-change-guard evidence report

- `run_id`: `node_module`
- `created_at`: `2026-12-27T15:02:17.204076Z`
- `status`: **OBSERVED_EQUIVALENT**
- Behavioral success: **YES**

## Project

- `baseline.tree_hash`: `a24accd37e1600a5138b9003c2d943a8def0ea85c3ceecb872901fef5d84afba`
- `candidate.tree_hash`: `a24accd37e1600a5138b9003c2d943a8def0ea85c3ceecb872901fef5d84afba`
- `guard.frozen`: `True`
- `guard.valid`: `True`

## Cases / Cases

`planned=4`, `baseline_executed=4`, `candidate_executed=4`

| case_id | status | baseline attempts | candidate attempts | differences |
|---|---|---|---|---|
| module/discount-order | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| module/error-format | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| module/implicit-default | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| module/rounding | OBSERVED_EQUIVALENT | [1] | [1] | 0 |

## Differences / Differences

None

## Commands / Commands

| id | purpose | side | argv | exit_code | timed_out | log |
|---|---|---|---|---|---|---|
| cmd-baseline-guard | guard | baseline | `["node", "--test", ".legacy-change-guard/runs/node_module/guard/guard.test.mjs"]` | 0 | False | commands/baseline.attempt-1.log |
| cmd-baseline-existing-tests | existing_tests | baseline | `["npm", "test"]` | 0 | False | commands/baseline.existing-tests.log |
| cmd-falsification-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/node_module/guard/guard.test.mjs"]` | 1 | False | commands/falsification.attempt-1.log |
| cmd-falsification-control-1-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/node_module/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-1.attempt-1.log |
| cmd-falsification-control-2-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/node_module/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-2.attempt-1.log |
| cmd-falsification-control-3-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/node_module/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-3.attempt-1.log |
| cmd-candidate-guard | guard | candidate | `["node", "--test", ".legacy-change-guard/runs/node_module/guard/guard.test.mjs"]` | 0 | False | commands/candidate.attempt-1.log |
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
| baseline.results.jsonl | True | `ea0deed4e5e636f1f7236220ce8e59a39c15de7b4ac30685184e32fa1f656b5b` |
| candidate.results.jsonl | True | `4ae3f4a2a84456efd8e0dd7e64b9d09a99df7108bd22f58fcab03faaffff05d0` |
| cases.jsonl | True | `2f69d28e413c2960732079c81f2bc5c57231f50487d44235afdc2040d739dca5` |
| commands/baseline.attempt-1.log | True | `b783ec4892a1871e63b2d1bf24db54bf207ea0912edb4a215c21c94d00670bdc` |
| commands/baseline.existing-tests.log | True | `f28a43613d02283d6ddcc8fa44f6200e13ac17fad8adf2d46250d05d5dc029c9` |
| commands/candidate.attempt-1.log | True | `d045e0d96968caa2f25f549ca0d2dcd782698c70f645506c9110d9f98419eb92` |
| commands/candidate.existing-tests.log | True | `4cb1d30f90c922a4fcf993547384c09a7fdc6373f006a7a389fa5f2906f1a891` |
| commands/falsification.attempt-1.log | True | `071fa45b489b7a449f579d243cac52dfe41dafaece95f9ee53137d21e21d20c2` |
| commands/falsification.control-1.attempt-1.log | True | `e610838675c3de199e3b0a988d01000e504ed09f535af82d94f2c64bd79a4ab3` |
| commands/falsification.control-2.attempt-1.log | True | `0c367de7ebe2ede14306a8009de654d93d265923a9218bc71cd4a77ee1eaa24b` |
| commands/falsification.control-3.attempt-1.log | True | `43ac08ee69df8a76e688080740dadc0d42adcaa1b9e95bec379962094716294d` |
| diff.json | True | `97a327ad59c7249ae35df1c504dc4a5c4d56a0b0cd1e8be2767954de45b3a997` |
| expected.results.jsonl | True | `ea0deed4e5e636f1f7236220ce8e59a39c15de7b4ac30685184e32fa1f656b5b` |
| falsification.control-1.results.jsonl | True | `282092eef05576c107c29f14aeb97dadc4ea53bd6ed28204a0ebdc3fe4e457fb` |
| falsification.control-2.results.jsonl | True | `55994a641fb24e10ac1041ed0a0383e9180b6bcfca605b36efad7a95891f1e61` |
| falsification.control-3.results.jsonl | True | `443c5962ee3a54e279afea6cfa43ea75cb458b5326967cae114b0397c9f50ebd` |
| falsification.results.jsonl | True | `eea1ccdc5f4e90903e0805ea9053b3b68635cdd8c35128fecd3f3fe6a120443c` |
| guard/case-runner.mjs | True | `57b5046dd79c694648083a3ac85bff0893a8ed9fda2ffb02de4c0ad2d50d621e` |
| guard/guard.test.mjs | True | `d53e7b54354df52ee53864fc75ce91fe59effcab81f9f9b450959271c095b963` |
| guard/manifest.json | True | `58f1423067e241a9906f5b52868427faa6fef40f1ebbd568b59fb138c43422fc` |
| guard/mock-bootstrap.mjs | True | `db59d8394175e4c1195b49624fd5debf757f6e7624eb4325a3be46a12998db37` |
| report.md | True | `see report.json` |
