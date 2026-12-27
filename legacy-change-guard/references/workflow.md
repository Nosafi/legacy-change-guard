# Universal behavior-guard workflow

This reference is language-independent. Read `contracts.md` for the normative schemas and statuses. A language adapter supplies detection, harness execution, and interface-specific observations only.

## Phase gates

| Phase | Required result | Project writes | Gate to next phase |
|---|---|---|---|
| Trigger classification | Behavior-preservation intent and mode: full, guard-only, or read-only source | None | Applicable trigger; otherwise stop without artifacts |
| Inventory | Project root, language, public boundary, runtime, existing checks, working-tree state | None | Unambiguous project and baseline source |
| Baseline | Exact immutable copy and content manifest | Temporary copy outside repository; guard metadata after preflight | Baseline readable and unchanged |
| Case design | Planned cases, controls, capture contract, mocks, teardown | New guard-owned files only | At least one viable planned case |
| Baseline observation | Complete baseline results and planned/executed counts | Guard-owned run artifacts | Every required case observed; no unexplained instability |
| Guard proof | Frozen hashes and controlled-regression evidence | Temporary mutation copy and guard-owned artifacts | Every required control detected |
| Source approval | User-approved change scope and separate permissions if needed | None | Explicit approval after guard proof |
| Candidate observation | Candidate source/diff and complete paired results | Approved source scope or none in read-only mode | Complete pairs or a non-success status |
| Comparison | Deterministic per-case differences and classification | Guard-owned comparison artifacts | All differences classified without hiding attempts |
| Evidence | Markdown/JSON report and required artifact manifest | Guard-owned reports | Internally consistent evidence and status |

A failed gate does not authorize skipping ahead. Preserve evidence already created and stop with the appropriate status.

## Inventory without modification

Inspect only the information needed to answer:

- What is the single project root and selected public boundary?
- Which language and runtime are actually required?
- Which existing commands already provide tests, build, and static checks?
- Is the working tree dirty, and what exact state did the user select as baseline?
- Are external effects, generated identifiers, clocks, randomness, locale, or shared state relevant?
- Which dependencies are present, and which optional capability is blocked?

Do not run write-capable package-manager commands, test snapshot updates, code generators, formatters, or build commands during strict preflight. Do not create a report inside the target before the project is resolved.

## Baseline identity

Baseline is the exact user-selected source state, not necessarily a commit. Include uncommitted source when the current working tree is selected. Record a content hash and whether version control is present. Exclude transient guard run output from the source hash. Never restore, clean, checkout, or reset the user's working tree to manufacture a baseline.

Keep the immutable copy outside the target repository. Execute baseline and candidate through the same harness contract, case snapshot, controls, and capture rules. A missing or ambiguous baseline produces `INCONCLUSIVE`; an unsupported request that never reaches analysis produces `NOT_RUN`.

## Guard design and ownership

Guard files live under `.legacy-change-guard/` and must be newly owned by the guard. Existing tests remain separate and read-only. Capture observations rather than deriving expectations from desired candidate behavior.

A valid guard has:

- a nonzero planned-case count;
- a complete baseline observation for every planned case;
- deterministic controls or documented reasons why a case is inconclusive;
- explicit timeout and teardown behavior;
- frozen cases, harness, and expected observations with hashes;
- planned and executed counts that reconcile;
- a machine-readable result for every attempt;
- at least one required, executed, and detected falsification control.

No source edit is permitted until these conditions hold. A guard-only request ends after proof with comparison status `NOT_RUN`, while retaining `guard.valid=true` and the evidence collected.

## Falsification without source mutation

Choose a controlled difference relevant to the captured contract. Apply it only to a temporary source copy or dedicated fixture. Run the frozen guard/comparer and retain the command, exit code, mutation hash, and detected difference.

A missed required control makes the overall result `GUARD_UNPROVEN`, even when baseline and candidate happen to match. An unexecuted required control produces `INCONCLUSIVE`. Falsification proves sensitivity to the selected control, not universal correctness; name this residual risk.

## Candidate and intentional changes

The source plan must identify the allowed files and intended behavior. Approval to edit source does not approve dependencies, lockfiles, version-control mutations, or existing-test edits. If an intentional behavior difference is allowed, identify its cases and comparison paths before final classification.

For read-only source review, candidate is the user-supplied current state or diff. The skill may create guard-owned artifacts but never applies, formats, or repairs that diff.

After a source change, run existing checks independently. Their results must not be rewritten as guard results. A previously passing existing check that fails only on candidate is evidence of regression; a pre-existing failure remains visible and limits the conclusion.

## Comparison and retries

Match records by stable case identity and sequence, validate case and harness hashes, and compare normalized observations. Missing records, duplicate identities, different harnesses, and changed controls are evidence errors rather than equal behavior.

Retries diagnose instability; they never erase earlier output. Store every attempt and classify unexplained variation as `INCONCLUSIVE`. An intentional approval covers only its explicit cases and paths. Any adjacent unexplained difference produces `REGRESSION_DETECTED`.

## Evidence and stop conditions

Each run preserves a frozen case snapshot, guard snapshot, baseline/candidate/falsification results as applicable, command logs, comparison output, and both report formats. Paths in portable evidence are relative; machine-specific temporary paths and full environment values are excluded.

Stop without source edits when:

- the request is outside supported scope;
- project or baseline remains ambiguous;
- runtime or required dependency is unavailable and installation is not approved;
- no viable cases can be executed;
- baseline is unstable;
- required falsification cannot run or is missed;
- the user declines the source plan.

Use the normative status aggregation rather than treating process exit code 0 as behavioral success. Reports may be Russian or English, but machine keys and enum values remain unchanged.

For executable inventory, comparison, evidence validation, reporting, and test commands, read [core utilities](core-utilities.md). Do not reimplement these operations in an ad hoc target-project script.
