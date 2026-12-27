# legacy-change-guard evidence report

- `run_id`: `oss-refactor`
- `created_at`: `2026-12-27T17:16:24.346059Z`
- `status`: **OBSERVED_EQUIVALENT**
- Behavioral success: **YES**

## Project

- `baseline.tree_hash`: `aae4ac4da764d8dcbe60726b40903e6d5a18889fa85f4c8833368ef4caffaf62`
- `candidate.tree_hash`: `2e02f583c4db7dd8c33b461900d5f50d61bde2f1ceac8dbf5fac56bf96310415`
- `guard.frozen`: `True`
- `guard.valid`: `True`
- `changed_files`: `["big.js"]`

## Cases / Cases

`planned=4`, `baseline_executed=4`, `candidate_executed=4`

| case_id | status | baseline attempts | candidate attempts | differences |
|---|---|---|---|---|
| oss/abs | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| oss/div-zero | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| oss/plus | OBSERVED_EQUIVALENT | [1] | [1] | 0 |
| oss/round | OBSERVED_EQUIVALENT | [1] | [1] | 0 |

## Differences / Differences

None

## Commands / Commands

| id | purpose | side | argv | exit_code | timed_out | log |
|---|---|---|---|---|---|---|
| cmd-baseline-guard | guard | baseline | `["node", "--test", ".legacy-change-guard/runs/oss-refactor/guard/guard.test.mjs"]` | 0 | False | commands/baseline.attempt-1.log |
| cmd-baseline-existing-tests | existing_tests | baseline | `["npm", "test"]` | 0 | False | commands/baseline.existing-tests.log |
| cmd-falsification-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/oss-refactor/guard/guard.test.mjs"]` | 1 | False | commands/falsification.attempt-1.log |
| cmd-falsification-control-1-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/oss-refactor/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-1.attempt-1.log |
| cmd-falsification-control-2-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/oss-refactor/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-2.attempt-1.log |
| cmd-falsification-control-3-guard | falsification | falsification | `["node", "--test", ".legacy-change-guard/runs/oss-refactor/guard/guard.test.mjs"]` | 1 | False | commands/falsification.control-3.attempt-1.log |
| cmd-candidate-guard | guard | candidate | `["node", "--test", ".legacy-change-guard/runs/oss-refactor/guard/guard.test.mjs"]` | 0 | False | commands/candidate.attempt-1.log |
| cmd-candidate-existing-tests | existing_tests | candidate | `["npm", "test"]` | 0 | False | commands/candidate.existing-tests.log |

## Existing tests

{"baseline_status": "PASSED", "candidate_status": "PASSED", "command_ids": ["cmd-baseline-existing-tests", "cmd-candidate-existing-tests"], "status": "PASSED"}

## Falsification / Falsification

| control_id | status | detected | description |
|---|---|---|---|
| abs-sign | DETECTED | true | Change abs to preserve a negative sign |
| rounding-mode | DETECTED | true | Change the default rounding mode |
| plus-accumulator | DETECTED | true | Change addition to subtraction in the accumulator |
| division-error | DETECTED | true | Change the public division-by-zero error message |

## Approvals

None

## Intentional changes

None

## Limitations / Limitations

None

## Residual risks / Residual risks

- Conclusions are limited to executed cases and selected public boundaries.

## Artifacts

| path | required | sha256 |
|---|---|---|
| baseline.results.jsonl | True | `ded0eb764922937b4f629ef839bd4add82ee964532a25ab586127dbcd323bafe` |
| candidate.results.jsonl | True | `f860ad0d4679e5bceecee1fe81f3e27cc471f5a2b6f5851c0b563313e27feae2` |
| cases.jsonl | True | `54f66a541bee1743108256de27a2c17edc49d7238b4da52f05443a0a8bada76a` |
| commands/baseline.attempt-1.log | True | `835b0870710b0bf5ca452c88963d29c45cc7345bd0ae3fcd7bdfe85db427b946` |
| commands/baseline.existing-tests.log | True | `05e32142463914a2396cdf3729206f9158649b39fb24dd769539e9f084dd1a68` |
| commands/candidate.attempt-1.log | True | `660fbbb95c8e744d805aedc618549abfa9797cbfc5d14d014570219d77eddd16` |
| commands/candidate.existing-tests.log | True | `af3402166a58140a08a57cbafa75951f0327b112a1850bb53e03cf77c0a3d94f` |
| commands/falsification.attempt-1.log | True | `839a977652b882e56040c606c13571f52fafad3eacc9b784fbacc7510905836c` |
| commands/falsification.control-1.attempt-1.log | True | `8c43799b4a83b55b605fd388571cd7cf93edec249aa5e1eb00c5157cf6d083f9` |
| commands/falsification.control-2.attempt-1.log | True | `28e4adf1c0425ea02d274c9e93644716792d90d9dc2ccc1175495f1e69cbce4f` |
| commands/falsification.control-3.attempt-1.log | True | `ce3988570bc80a533b4718339e37aa8d029579ba1b036d33ecef8310e9fdbbf4` |
| diff.json | True | `5b19bc2b78308ab3f13994737c76956b55abd6b90ca730e9683409171f76eb88` |
| expected.results.jsonl | True | `ded0eb764922937b4f629ef839bd4add82ee964532a25ab586127dbcd323bafe` |
| falsification.control-1.results.jsonl | True | `0d7940e6dda1438f17d03b94bb630bb9a739b359d985e50a7c4f33034fef1791` |
| falsification.control-2.results.jsonl | True | `144b34ad51da5db8d568a91aef1a8a4257e6322860e7e422f76d547d7ec45b41` |
| falsification.control-3.results.jsonl | True | `c62ddd700d3ff2a6780c9020d5c0a6702e3fca4fcc3d8285d1980ac9b0724cda` |
| falsification.results.jsonl | True | `0b7946a0a4c2b3b5f1e1e0a82f11047354e81af2ade7a6c6e82c43f173b170fa` |
| guard/case-runner.mjs | True | `da8baf55b00acfb18d603b2fc0c648cf2b455b54bb81cc5b7a46bef0891c673f` |
| guard/guard.test.mjs | True | `d53e7b54354df52ee53864fc75ce91fe59effcab81f9f9b450959271c095b963` |
| guard/manifest.json | True | `97da1f1b0d1349127aa0b427b879f426401955114fcd49922f0069e98f9a97b2` |
| guard/mock-bootstrap.mjs | True | `db59d8394175e4c1195b49624fd5debf757f6e7624eb4325a3be46a12998db37` |
| report.md | True | `see report.json` |
