# JavaScript/TypeScript adapter contract

Load this reference only after confirming a JavaScript or TypeScript single-package project and its root. It defines adapter selection and constraints; the universal workflow and normative contracts remain authoritative.

## Project identification

Use converging evidence rather than a file extension:

- root `package.json` with relevant package metadata, exports, entry points, or scripts;
- npm/yarn/pnpm lockfile belonging to that root;
- `tsconfig.json` and existing TypeScript build/test configuration when applicable;
- the user-selected module, CLI entry, local server, or component boundary;
- installed runtime and existing dependencies.

A random `.js`, `.mjs`, `.cjs`, `.ts`, or `.tsx` file elsewhere in a repository does not establish this adapter. `package.json` with `workspaces`, multiple plausible package roots, or unclear ownership of the target is outside MVP until the user resolves the ambiguity. Never select a nested package merely to avoid clarifying the root.

Preflight is read-only: do not install packages, run code generators, update snapshots, alter scripts, create guards, or modify lockfiles while determining the project.

## Executable preflight

Run from the skill root after loading this profile:

```bash
python3 scripts/js_ts_preflight.py --root /path/to/package
```

The command reads `package.json`, lockfiles, `tsconfig.json`, source entries, dependencies, and existing test/build/typecheck scripts. It reports JavaScript or TypeScript, ESM/CommonJS, the selected `node_module`/`cli`/`http`/`react_dom` boundary, existing commands, Node/Python runtime availability, working-tree state, and baseline availability. It does not create a baseline copy or modify the project.

`READY` means adapter preflight is unambiguous; it is not behavioral success. `NOT_RUN` means no root `package.json` established the adapter. `INCONCLUSIVE` includes a concrete issue and, where clarification is needed, a specific `question`. Resolve it before creating guard files.

When inference is ambiguous, rerun only after the user chooses the boundary and entry:

```bash
python3 scripts/js_ts_preflight.py \
  --root /path/to/package \
  --interface cli \
  --target src/cli.js
```

Do not guess `--interface` or `--target` to suppress an ambiguity. Default output is stdout and read-only. `--output` is an explicit post-preflight artifact action, not a reason to write into the target during inventory.

Detection fixtures live in `assets/fixtures/preflight/`: CommonJS CLI, TypeScript ESM module, CommonJS HTTP, React DOM ESM, workspaces, stray JavaScript, and multiple plausible interfaces. The unit suite verifies recognition and file-tree equality before/after preflight.

## Module system and toolchain

Determine module loading from the nearest relevant `package.json` `type`, file extension, exports, and existing runtime configuration. Use `.mjs`/`.cjs` and `.mts`/`.cts` signals where present. Mixed or syntax-dependent ambiguous loading must be resolved explicitly rather than guessed.

Use the project's existing TypeScript compiler, loader, and scripts. Do not add `tsx`, `ts-node`, another loader, or a new test runner automatically. If no existing route can execute the selected TypeScript boundary, request permission for one concrete dependency/config action or finish `INCONCLUSIVE` without source edits.

## Supported boundaries

The adapter uses `node:test` for newly generated guards and supports:

- CommonJS/ESM public functions, methods, constructors, promises, and rejected promises through `node_module` cases;
- local command-line programs through `cli` cases with explicit arguments, stdin, environment, cwd, timeout, and output-file capture;
- local in-process or loopback APIs through `http` cases with explicit request and response contracts;
- React DOM through `react_dom` cases only when an existing DOM test environment can render, dispatch events, inspect state, and clean up without a real browser.

Existing test commands run separately and unchanged. Guard tests do not require rewriting `package.json` scripts. Browser automation, screenshots, layout, visual equality, production APIs, and real external network calls are outside scope.

## Runtime and dependency failures

Confirm Node.js and the selected execution route before source edits. Python 3 is also required for language-independent comparison, validation, and reporting utilities. Do not substitute another implementation silently when either required runtime is missing.

Ask permission for a specific install command only when the workflow cannot proceed with existing tools. Source-plan approval does not imply dependency approval. If the user declines or the runtime remains unavailable, preserve any existing evidence and return `INCONCLUSIVE` without changing source or lockfiles.

## Generated node:test guards

Generate a new guard-owned run directory from the skill root:

```bash
python3 scripts/node_test_guard.py generate \
  --cases /path/to/cases.jsonl \
  --run-dir /path/to/project/.legacy-change-guard/runs/<run_id>
```

The generator accepts `node_module`, `cli`, `http`, and `react_dom` cases. Class methods capture return/error behavior and post-call instance state. CLI targets define `entry`, `args`, `stdin`, `cwd`, and an explicit environment allowlist; stdout, stderr, and application exit codes are observations. The generator copies frozen cases, the runtime, per-case hashes, and a guard manifest. The run directory must be new or empty. To compare a candidate or falsification copy, also pass `--expected /path/to/frozen-baseline.results.jsonl`; expected records must use the baseline side. Candidate/falsification execution without expected baseline is rejected.

For TypeScript module/CLI entries, pass `--project-root /path/to/project` during generation. The adapter reuses loader/runtime flags already present in project scripts. If no execution route exists, generation stops before creating guard files; do not install a loader without separate user approval.

Execute the generated tests separately from existing project tests:

```bash
python3 scripts/node_test_guard.py run \
  --project-root /path/to/project \
  --run-dir /path/to/project/.legacy-change-guard/runs/<run_id> \
  --side baseline \
  --run-id <run_id>
```

Use `candidate` or `falsification` for those respective executions. Existing results are not overwritten; an explicit retry uses `--append --attempt <n>` and retains every attempt.

The adapter uses `node:test` in the parent process and one isolated Node.js child process plus one disposable project copy per case. This provides fresh module and filesystem state, sync/async observation, application throw/rejection capture, stdout/stderr capture, fake time, seeded randomness, per-case timeout, teardown, and process-group termination on an overall timeout. Special values are serialized with the normative `$lcg` tags.

Declared `capture.output_files` are captured with relative path, UTF-8/base64 content, SHA-256, and an explicit missing marker. `controls.filesystem.writes` is the allowed-write list; any other source-tree change inside the case sandbox fails the case. Real external HTTP/HTTPS/net/TLS requests are blocked. `controls.network.routes` provides declarative fetch mocks; CLI processes receive the same controls through a `NODE_OPTIONS` bootstrap. Only `http` cases may open a local server on an ephemeral loopback port and make loopback requests; this exception never includes remote hosts.

Machine output includes `<side>.results.jsonl`, `<side>.summary.json`, and `commands/<side>.attempt-<n>.log`. The summary reconciles planned, actual, completed, failed, and timed-out cases. Missing exports, harness errors, assertion mismatches, timeouts, and zero planned/executed cases produce nonzero exit codes. Application errors captured as observations are not automatically harness failures.

The fixture `assets/fixtures/node-test-basic/` exercises the adapter on a minimal JavaScript project. Its pre-existing tests run only through the project's own `npm test` command and are never included implicitly in generated guard execution. `assets/fixtures/node-test-typescript/` verifies an existing TypeScript execution route without dependency installation.

## Full permission-gated workflow

Use `scripts/workflow.py` when the task needs inventory through evidence rather than isolated guard runs. Prepare a baseline and prove the guard:

```bash
python3 scripts/workflow.py prepare \
  --root /path/to/project \
  --cases /path/to/cases.jsonl \
  --run-dir /path/to/project/.legacy-change-guard/runs/<run_id> \
  --interface node_module \
  --target src/index.js \
  --mode full \
  --mutation /path/to/mutation.json
```

The mutation JSON contains a mutation object or a non-empty array of independent mutations. Each contains `control_id`, `description`, project-relative `path`, exact-once `find`/`replace`, and `target_case_ids`. Mutations are applied only to external baseline copies and have separate results/logs. Every targeted case must show a comparer-detected difference; a missed control makes the guard `GUARD_UNPROVEN`. Prepare runs baseline, existing tests separately, and all falsification controls, then freezes expected results and writes evidence. `guard-only` stops with `NOT_RUN`; `read-only` evaluates an existing diff without source approval.

For `full`, show the evidence and proposed source plan to the user. Only after explicit user approval record it:

```bash
python3 scripts/workflow.py approve \
  --run-dir /path/to/project/.legacy-change-guard/runs/<run_id> \
  --action source_edit \
  --approval-id approval-source-1 \
  --scope "Refactor src/index.js only" \
  --files src/index.js
```

Apply the approved source edit outside the workflow, then run `python3 scripts/workflow.py candidate --run-dir <path>`. The candidate gate compares the actual source diff with baseline and rejects changes before approval, out-of-scope files, existing-test edits, and package/lockfile changes without separate `dependency_install` or `lockfile` approval. It never installs dependencies or performs Git mutations.

Use `decline --reason <text>` when the user rejects a later step. Baseline and evidence are preserved and no candidate runs. Any frozen guard/cases/expected-results modification is recorded in guard history and produces `GUARD_UNPROVEN`. Existing tests run separately in disposable copies; a previously passing suite that fails on candidate is `REGRESSION_DETECTED` even when observations match.

For intentional differences, pass `--intentional-changes <json>` during prepare. Every entry needs `id`, `description`, `approval_id`, `case_ids`, and exact diff `paths`. Pending declarations are shown to the user, but candidate cannot execute until each required approval is recorded. Use `approve --action intentional_diff --approval-id <id> --scope <description>` (including read-only mode). An approved path never masks adjacent differences.

After an `INCONCLUSIVE` comparison, `retry --run-dir <path> --attempt <n> --reason <text>` repeats baseline and candidate with the same attempt number, appends expected/results/logs, and preserves all earlier attempts. The candidate source hash must be unchanged. A retry cannot erase an earlier timeout, failure, regression, or unstable result and cannot turn simple repetition into automatic success.

## OSS validation

The MVP is exercised on `big.js` v6.2.2 at commit `5d6a1879e299b4aecb87bf3aa140ae0086c6a1e2` (MIT). The exact source and license are in `assets/oss/big.js/`; its package has no dependencies, and the original `node ./test/runner.js` suite passes 47,456 tests.

The small refactor makes `P.abs` conditionally normalize a negative sign without changing behavior. Guard cases cover `abs`, `round`, `plus`, and division-by-zero. Independent controls cover sign, rounding mode, addition, and error format. `assets/oss-big-js-evidence/` contains portable `OBSERVED_EQUIVALENT` evidence, including both existing-suite logs and the changed source file.

Verify it with:

```bash
python3 scripts/oss_big_js.py verify --expected assets/oss-big-js-evidence
```

Runtime client validation is performed in Kimi Code, as requested. Other clients are explicitly `NOT_RUN`; this is a portability limitation, not a compatibility claim. The skill frontmatter and evidence schemas contain no proprietary fields.

## Synthetic order-shop demo

`assets/demo-order-shop/` is a JavaScript project with an order calculation module, CLI, loopback HTTP endpoint, and React DOM component. It includes intermediate rounding, sequential discounts, implicit defaults, validation errors, and DOM state after clicks. It intentionally has no initial characterization tests.

`assets/demo-order-shop-expected/` contains self-contained reference evidence for all four interfaces: cases, guard snapshots, baseline/candidate/falsification results, commands and exit codes, differences, limitations, residual risks, and Markdown/JSON reports. Absolute project, baseline, temporary, and file-URL paths in logs are normalized to portable placeholders, and `workflow-state.json` is excluded.

Verify the reference evidence:

```bash
python3 scripts/demo_order_shop.py verify --expected assets/demo-order-shop-expected
```

The five independent controls cover rounding, discount order, implicit default, error format, and DOM state after an event. The test suite runs each as a real candidate regression and also performs a full cycle after a clean `npm ci --offline` installation. Baseline immutability and evidence completeness are checked independently.

## Local HTTP contracts

An `http` target names a module and a factory export returning a closable server. The adapter starts it only on `127.0.0.1` with port 0 unless it is already loopback-listening, executes the declared method/path/headers/body, and closes all connections and the server in teardown. `in_process` and `loopback` transports never mean a production or remote URL.

The observation captures method, path, status, only `capture.http_headers`, and a JSON/text/binary body. Raw repeated response headers preserve their order. Response status 4xx/5xx and application error bodies are observations, not automatically harness failures. External requests remain blocked even while a local request is being handled. `assets/fixtures/http-basic/` verifies GET, POST, errors, teardown, external blocking, repeated headers, and controlled status/header/body regressions.

## React DOM contracts

A `react_dom` target names a component module/export, props, and declarative events. The adapter uses the project's existing React/React DOM and jsdom or happy-dom installation to render in a virtual DOM, capture text/attributes/element state, dispatch events through `act`, snapshot after each event, unmount, remove the container, close the DOM window, and restore globals. It does not launch a browser or capture screenshots/layout.

Generation verifies these dependencies before creating any files. Missing React, React DOM, or DOM environment returns `INCONCLUSIVE` with a concrete install action; installation and lockfile changes require separate user approval. No substitute DOM or package installation is performed by the adapter.

`assets/fixtures/react-dom-basic/` contains the executable render/events/cleanup and DOM regression cases. They remain skipped until its declared dependencies are actually installed.

## Immutable baseline

Create an external baseline snapshot and manifest:

```bash
python3 scripts/baseline.py create \
  --root /path/to/project \
  --destination /path/to/external-baseline/project \
  --manifest /path/to/external-baseline/manifest.json
```

The copy excludes VCS and guard-owned artifacts and must match the selected working-tree source hash. Run guards with the baseline root as `--project-root`; each case still receives its own disposable copy. Verify that neither guard execution nor file effects changed baseline:

```bash
python3 scripts/baseline.py verify --manifest /path/to/external-baseline/manifest.json
```

Verification returns nonzero after any source change. The manifest is runtime metadata and may contain an absolute path; do not copy it verbatim into portable evidence.

## Observation requirements

Use the common JSONL envelope and tagged normalization from `contracts.md`. In particular:

- preserve the difference between synchronous return, promise resolution, throw, and rejection;
- capture application errors as observations rather than automatically treating them as harness failures;
- preserve stdout, stderr, and CLI exit code exactly;
- hash and capture declared output files relative to a guard-owned sandbox;
- capture only declared HTTP contract headers and block real external requests;
- compare DOM text, selected attributes, state, and event sequence rather than pixels;
- record Node/runtime version, module system, seed, fake time, timezone, locale, and harness version;
- make timeout and teardown failures visible and isolate shared state between cases.

Unsupported runtime values must not be stringified or converted to null to force a comparison. Follow the contract's `INCONCLUSIVE` behavior until a versioned adapter representation exists.
