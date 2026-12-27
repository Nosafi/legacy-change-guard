# legacy-change-guard evidence report

- `run_id`: `react_dom`
- `created_at`: `2026-12-27T15:04:01.822531Z`
- `status`: **OBSERVED_EQUIVALENT**
- Behavioral success: **YES**

## Project

- `baseline.tree_hash`: `ec5dee21814ef38c27663725b145a87a1b46b191a6ec1913353e4118c023d56f`
- `candidate.tree_hash`: `ec5dee21814ef38c27663725b145a87a1b46b191a6ec1913353e4118c023d56f`
- `guard.frozen`: `True`
- `guard.valid`: `True`

## Cases / Cases

`planned=1`, `baseline_executed=1`, `candidate_executed=1`

| case_id | status | baseline attempts | candidate attempts | differences |
|---|---|---|---|---|
| dom/after-event | OBSERVED_EQUIVALENT | [1] | [1] | 0 |

## Differences / Differences

None

## Commands / Commands

| id | purpose | side | argv | exit_code | timed_out | log |
|---|---|---|---|---|---|---|
| cmd-baseline-guard | guard | baseline | `["node", "--test", ".legacy-change-guard/runs/react_dom/guard/guard.test.mjs"]` | 0 | False | commands/baseline.attempt-1.log |
| cmd-baseline-existing-tests | existing_tests | baseline | `["npm", "test"]` | 0 | False | commands/baseline.existing-tests.log |
| cmd-falsification-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/react_dom/guard/guard.test.mjs"]` | 1 | False | commands/falsification.attempt-1.log |
| cmd-candidate-guard | guard | candidate | `["node", "--test", ".legacy-change-guard/runs/react_dom/guard/guard.test.mjs"]` | 0 | False | commands/candidate.attempt-1.log |
| cmd-candidate-existing-tests | existing_tests | candidate | `["npm", "test"]` | 0 | False | commands/candidate.existing-tests.log |

## Existing tests

{"baseline_status": "PASSED", "candidate_status": "PASSED", "command_ids": ["cmd-baseline-existing-tests", "cmd-candidate-existing-tests"], "status": "PASSED"}

## Falsification / Falsification

| control_id | status | detected | description |
|---|---|---|---|
| dom-after-event | DETECTED | true | Increment DOM quantity by two after a click |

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
| baseline.results.jsonl | True | `1ec76e9f351dc0d8f4ce6ab131a08221f10f1ba371ef7206c6e5d8ace76912dd` |
| candidate.results.jsonl | True | `874665b0b297d92c2b8b6f014e70544d8dd974ff2112aa060c0aef68019470b9` |
| cases.jsonl | True | `1ee6ba2c311186b9896e2bc4668953e40971b3023416bea55f7941c1b4dd8ba8` |
| commands/baseline.attempt-1.log | True | `02425e68b4397fcc61c21d7565559ef5cbfed82750222027580f5be77150b18b` |
| commands/baseline.existing-tests.log | True | `83ca3a0176dec5876f10423ffa526adc688cece161e7c257afec704222ffd0bd` |
| commands/candidate.attempt-1.log | True | `92cc925c773cfd9d89d9be6b9cd681a7f7e711db747d3e087d668ea660110e47` |
| commands/candidate.existing-tests.log | True | `21ca2cbedaf0ede84e8b3efd70b45503e82c74e926bd79dcc78e931948f853d1` |
| commands/falsification.attempt-1.log | True | `61e6d80bf95c14628c3c45476ded93c06776fd8c9ef598f1b34afebfe3b16671` |
| diff.json | True | `811fd6ae0e1dd3597e937792543c7ec93a2a3f3fa607ef5339f80a8b18973b13` |
| expected.results.jsonl | True | `1ec76e9f351dc0d8f4ce6ab131a08221f10f1ba371ef7206c6e5d8ace76912dd` |
| falsification.results.jsonl | True | `042b6bea323fcf80b8899a74538cb7bf66eef21c5367d2ed2e612b1b07df3cb6` |
| guard/case-runner.mjs | True | `57b5046dd79c694648083a3ac85bff0893a8ed9fda2ffb02de4c0ad2d50d621e` |
| guard/guard.test.mjs | True | `d53e7b54354df52ee53864fc75ce91fe59effcab81f9f9b450959271c095b963` |
| guard/manifest.json | True | `c9e7cce7cb21ca21008f736080d0669f4001b21c79f2e48bf04897aeeb7bc7ae` |
| guard/mock-bootstrap.mjs | True | `db59d8394175e4c1195b49624fd5debf757f6e7624eb4325a3be46a12998db37` |
| report.md | True | `see report.json` |
