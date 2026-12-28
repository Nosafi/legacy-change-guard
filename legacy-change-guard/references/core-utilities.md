# Language-independent core utilities

Load this reference when executing inventory, comparison, evidence validation, or reporting. Run commands from the skill root unless a different working directory is shown. Python 3 is required; do not install it or substitute another runtime without the user's permission.

## Inventory

```bash
python3 scripts/inventory.py --root /path/to/project
```

The command reads the repository, excludes VCS metadata, dependencies, and guard-owned artifacts from the source hash, and prints JSON. It does not modify the project. `--output <path>` writes the JSON explicitly and must not be used during strict preflight inside the target.

## Comparison

```bash
python3 scripts/compare.py \
  --cases .legacy-change-guard/runs/<run_id>/cases.jsonl \
  --baseline .legacy-change-guard/runs/<run_id>/baseline.results.jsonl \
  --candidate .legacy-change-guard/runs/<run_id>/candidate.results.jsonl \
  --falsification .legacy-change-guard/runs/<run_id>/evidence.json \
  --output .legacy-change-guard/runs/<run_id>/diff.json
```

When the falsification file is a complete evidence object, its `falsification` field and a verified `guard.valid=true` are used. Otherwise pass `--guard-valid` only after independently establishing that the frozen guard is valid. Omitting proof cannot produce `OBSERVED_EQUIVALENT`. An unproven guard is `INCONCLUSIVE`; use `--guard-invalidated` only when a previously proven guard changed without new proof, which produces `GUARD_UNPROVEN`.

Use `--intentional-changes <json>` for an array of approved changes with `id`, `approval_id`, `case_ids`, and exact diff `paths`. Use `--not-run` only for an explicit stop before candidate execution; it is not a way to convert missing or failed runs into success.

The comparer returns exit code 0 only for `OBSERVED_EQUIVALENT`. Other valid classifications return 1; malformed inputs return 2.

## Report generation

```bash
python3 scripts/report.py .legacy-change-guard/runs/<run_id>/evidence.json
```

The input contains evidence metadata and artifact declarations. The utility renders `report.md`, calculates its hash, validates the complete evidence, and only then writes `report.json`. `evidence.json` is an input file and is not part of the portable output contract.

An invalid successful claim is rejected rather than silently downgraded or written as success. Report generation success is separate from behavioral success; CLI JSON always includes `behavioral_success`.

## Evidence validation

```bash
python3 scripts/validate_evidence.py .legacy-change-guard/runs/<run_id>/report.json
```

Validation checks required artifacts, hashes, guard snapshot, command logs, approvals, planned/executed counts, Markdown consistency, and recomputes comparison from cases/results. A valid non-success report remains non-successful: `valid` and `behavioral_success` are different fields.

## Python adapter

Load `references/python.md` only for confirmed Python projects. Preflight and guard commands are:

```bash
python3 scripts/python_preflight.py --root /path/to/project --interface python_module --target src/orders.py
python3 scripts/python_guard.py generate --cases /path/to/cases.jsonl --run-dir /path/to/project/.legacy-change-guard/runs/<run_id>
python3 scripts/python_guard.py run --project-root /path/to/project --run-dir /path/to/project/.legacy-change-guard/runs/<run_id> --side baseline
```

The shared workflow additionally accepts `--adapter python`. Mixed JS/Python projects require an explicit adapter. Python evidence uses the same JSON keys and statuses and portable `python3` commands.

## Packaging and clean-install smoke test

Build and validate the distributable archive:

```bash
python3 scripts/package_skill.py build \
  --root . \
  --output ../legacy-change-guard.skill
python3 scripts/package_skill.py validate --package ../legacy-change-guard.skill
```

The archive uses the Agent Skills directory layout with root `legacy-change-guard/` and includes only 36 runtime files: `SKILL.md`, runtime scripts, references, and the Node/Python guard runtimes. Demo projects, OSS sources/evidence, trigger evals, tests, development node_modules, and packaging utilities are excluded. Secret scanning, environment allowlists, frontmatter, links, and stdlib-only Python imports are validated before packaging.

Run a clean install and offline smoke test in an empty external directory:

```bash
python3 scripts/package_skill.py smoke \
  --package ../legacy-change-guard.skill \
  --workdir /path/to/empty-smoke-directory
```

The smoke test installs the archive into a fresh directory, creates a dependency-free target, performs prepare/falsification/approve/candidate, and requires valid `OBSERVED_EQUIVALENT` evidence and an unchanged baseline.

## Trigger and reference-loading evals

From the skill root:

```bash
python3 scripts/evaluate_triggers.py \
  --cases evals/trigger-cases.json \
  --decisions evals/trigger-decisions.json \
  --skill-root .
```

The suite contains 13 positive, 8 negative, and 5 ambiguous requests in Russian and English. It verifies the independently reviewed decisions and reads only selected reference files. Negative triggers load none; ambiguous and unsupported-language scenarios load no JS/TS profile. `evals/trigger-results.json` records the latest passing result. Russian and English evidence reports are also checked for identical JSON keys and status values.

## Unit tests

Run from `scripts/`:

```bash
python3 -m unittest discover -s tests -v
```

The suite covers canonical special values, deterministic diffs, array order, missing/unstable cases, falsification, intentional differences, evidence integrity, inventory, report generation, and real CLI calls.
