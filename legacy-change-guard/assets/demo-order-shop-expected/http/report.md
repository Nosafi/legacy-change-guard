# legacy-change-guard evidence report

- `run_id`: `http`
- `created_at`: `2026-12-27T15:03:41.449579Z`
- `status`: **OBSERVED_EQUIVALENT**
- Behavioral success: **YES**

## Project

- `baseline.tree_hash`: `1bcfcabd37b4be0f143b0dec0a82f8f9de70b7e44a4164e528bcd8ae68b40e78`
- `candidate.tree_hash`: `1bcfcabd37b4be0f143b0dec0a82f8f9de70b7e44a4164e528bcd8ae68b40e78`
- `guard.frozen`: `True`
- `guard.valid`: `True`

## Cases / Cases

`planned=4`, `baseline_executed=4`, `candidate_executed=4`

| case_id | status | baseline attempts | candidate attempts | differences |
|---|---|---|---|---|
| http/discount-order | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| http/error-format | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| http/implicit-default | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| http/rounding | OBSERVED_EQUIVALENT | [1] | [1] | 0 |

## Differences / Differences

None

## Commands / Commands

| id | purpose | side | argv | exit_code | timed_out | log |
|---|---|---|---|---|---|---|
| cmd-baseline-guard | guard | baseline | `["node", "--test", ".legacy-change-guard/runs/http/guard/guard.test.mjs"]` | 0 | False | commands/baseline.attempt-1.log |
| cmd-baseline-existing-tests | existing_tests | baseline | `["npm", "test"]` | 0 | False | commands/baseline.existing-tests.log |
| cmd-falsification-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/http/guard/guard.test.mjs"]` | 1 | False | commands/falsification.attempt-1.log |
| cmd-falsification-control-1-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/http/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-1.attempt-1.log |
| cmd-falsification-control-2-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/http/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-2.attempt-1.log |
| cmd-falsification-control-3-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/http/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-3.attempt-1.log |
| cmd-candidate-guard | guard | candidate | `["node", "--test", ".legacy-change-guard/runs/http/guard/guard.test.mjs"]` | 0 | False | commands/candidate.attempt-1.log |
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
| baseline.results.jsonl | True | `1608a1fa97a2f52e155ff5112153309badac8462fbfadc42bd91c2ed0203c605` |
| candidate.results.jsonl | True | `30a20ff7f8081f7ea669372a8e15dfff43ae27ac09b852dae9c998501ac31df6` |
| cases.jsonl | True | `ca226863977c369a4789291ba9fdca3985e6a588075e58bd26cb2ecba3f8e8cb` |
| commands/baseline.attempt-1.log | True | `253fd62b476097164b1702219a396678fce9eaa761b5e3ac8acdf08ef791ff06` |
| commands/baseline.existing-tests.log | True | `27735c8895d11d34cce5e213b541919af3ec18ec2f0794eee71ac5b025bb92be` |
| commands/candidate.attempt-1.log | True | `7971115699a0d463a68b8ec6fd2ea472952381be55693c4c492ec7af1b569c5b` |
| commands/candidate.existing-tests.log | True | `895d4f875dd71ebed293058a4a3fc702c80284b8ce869bb55003c2c84da0aebb` |
| commands/falsification.attempt-1.log | True | `1727cb0084ef473b3b4ecbc2ab8ec8801ec7ad02304600c9d0e2ab0453f73495` |
| commands/falsification.control-1.attempt-1.log | True | `4c861b95200e61d860bf5e5024263ff600fa14cefc85cfb8317a60c9c9d33a2a` |
| commands/falsification.control-2.attempt-1.log | True | `5f7476f8d59ae07a9d25a51de454dc8ff7c74c9c3d4a29f6849c528b2477139e` |
| commands/falsification.control-3.attempt-1.log | True | `15e63dc5ce4c8e11e7f193eb61193a602d7c37f6f36d205c27a4d6ddc0842abe` |
| diff.json | True | `5990dc9e7254b1937270bfc4f19308e230685123d83aedf204c8c822502b33b8` |
| expected.results.jsonl | True | `1608a1fa97a2f52e155ff5112153309badac8462fbfadc42bd91c2ed0203c605` |
| falsification.control-1.results.jsonl | True | `1ed651a0578839babe19d9a9c7caa5739f801ff7bcb8add7c71332cfdd7c59f8` |
| falsification.control-2.results.jsonl | True | `70f48328756a41650f55ed5d65c2dde20aa115ad93af151dde890af6a5c9b346` |
| falsification.control-3.results.jsonl | True | `b4e8991138b53f8137cdba32d7c91562633f198d653a5c1cabd86228f22233c2` |
| falsification.results.jsonl | True | `0c207d85428e85c62b6023f89f413c20e8754fba8343146cf9b6b6077ba79012` |
| guard/case-runner.mjs | True | `57b5046dd79c694648083a3ac85bff0893a8ed9fda2ffb02de4c0ad2d50d621e` |
| guard/guard.test.mjs | True | `d53e7b54354df52ee53864fc75ce91fe59effcab81f9f9b450959271c095b963` |
| guard/manifest.json | True | `e53245733e94c3ecf5c1dbc59abf43ce91653039f3e8594cdee5ac17a9847022` |
| guard/mock-bootstrap.mjs | True | `db59d8394175e4c1195b49624fd5debf757f6e7624eb4325a3be46a12998db37` |
| report.md | True | `see report.json` |
