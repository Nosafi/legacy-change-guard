---
name: legacy-change-guard
description: >-
  Preserve and compare observable behavior during legacy refactoring, migration,
  cleanup, or review of an existing diff. Use for characterization tests,
  baseline/candidate comparison, regression guards, and falsification of guards.
  Do not use for greenfield work, ordinary test runs, code explanation, generic
  review, new features without behavior preservation, or browser/production E2E.
---

# Legacy Change Guard

Build evidence that an existing public behavior is preserved, intentionally changed, or regressed. Do not claim absolute equivalence: conclusions cover only executed cases and documented boundaries.

## Load references on demand

1. For an applicable request, read [the universal workflow](references/workflow.md) and [the normative contracts](references/contracts.md). The contracts define statuses, JSONL formats, normalization, evidence, and permissions.
2. Identify the project from manifests, lockfiles, configuration, entry points, and the requested public boundary. A stray source-file extension is insufficient.
3. Load a language reference only after the language and project root are clear:

| Situation | Required action |
|---|---|
| Confirmed JavaScript or TypeScript single-package project | Read [JavaScript/TypeScript adapter](references/javascript-typescript.md); load no other language profile |
| Confirmed Python single-package project | Read [Python adapter](references/python.md); load no other language profile |
| Unsupported language | Load no language reference; explain that no adapter is available and finish as `NOT_RUN` without project changes |
| Ambiguous language, root, or baseline | Load no language reference until resolved; ask a specific question or finish as `INCONCLUSIVE` without project changes |
| Confirmed language but missing runtime/dependency | Use only the confirmed profile; request permission for a concrete installation if allowed, otherwise finish as `INCONCLUSIVE` |

Never load a language profile merely because it might be useful. Greenfield and other negative triggers require no references and no workflow artifacts.

## Follow the gated workflow

### 1. Inventory and preflight

Work read-only. Identify the project root, public boundary, available runtime, existing quality commands, working-tree state, and baseline source. Resolve monorepo/workspaces, multiple candidate roots, and unclear baselines before writing anything. Do not infer a clean baseline from version-control HEAD.

### 2. Choose the observation boundary

Agree on the public functions, classes, CLI, local HTTP contract, or supported UI boundary that must remain stable. Record intentional differences separately. Do not silently replace the requested boundary with an easier one.

### 3. Freeze baseline and cases

Create only new guard-owned files under `.legacy-change-guard/` after preflight. Keep the immutable baseline and mutation copies in temporary storage outside the repository. Do not change `.gitignore` automatically.

Define cases, controls, mocks, timeouts, capture channels, and expected teardown before observing candidate behavior. Cases must cover relevant returns, errors, output streams, exit codes, files, contract responses, or supported UI state. Control time, randomness, locale, timezone, network, and filesystem effects where applicable.

### 4. Prove the guard before source edits

Run all planned cases against baseline. A technically successful command with zero executed cases is not a valid guard. Freeze cases, harness, observations, and hashes.

Run at least one relevant controlled regression in a temporary copy or special fixture. The guard or comparer must detect it. Never mutate the real source for falsification. If detection fails, report `GUARD_UNPROVEN`; if it cannot run, report `INCONCLUSIVE`. Do not proceed to source edits in either state.

### 5. Obtain explicit approval

Stop and present the proposed source changes, evidence collected so far, limitations, and required permissions. Source edits require both a proven guard and explicit user approval of the plan. Dependency installation, lockfile changes, and existing-test changes are separate permissions; existing-test weakening or deletion is always forbidden.

If the user requested guard-only work, stop here and preserve baseline metadata, guard artifacts, and the report.

### 6. Evaluate the candidate

After approval, modify only the approved source scope. For read-only review, use the supplied diff as candidate without editing it. Run existing project checks separately from guard tests. Run baseline and candidate through the same frozen harness and case hashes.

Preserve all attempts. Never hide an initial mismatch behind a retry, update expected observations to match candidate, or weaken an existing test. Any post-freeze guard change invalidates proof and requires a new baseline, falsification, and candidate comparison.

### 7. Compare and report

Use deterministic comparison: object-key order is irrelevant, array order is significant, missing results are visible, and special values retain their types. Classify every difference as an unapproved regression, an explicitly approved intentional difference, or inconclusive evidence.

Apply status aggregation from the contracts. Never present `REGRESSION_DETECTED`, `INTENTIONAL_DIFF`, `INCONCLUSIVE`, `NOT_RUN`, or `GUARD_UNPROVEN` as `OBSERVED_EQUIVALENT` or generic success.

Write Markdown and JSON evidence with cases, commands, exit codes, counts, differences, falsification, approvals, limitations, and residual risks. Match the user's report language while keeping JSON keys and status values unchanged.

## Safety boundaries

- Preflight and inventory never modify the project.
- Automated creation is limited to new guard-owned tests, fixtures, snapshots, logs, and reports.
- No automatic dependency installation, lockfile edits, or version-control mutations.
- No real external network or production calls; use explicit mocks.
- No real-browser, screenshot, layout, or browser-E2E claims in the current adapter.
- No secret or full-environment capture; use allowlists.
- Preserve baseline and evidence when the user declines a later step.
