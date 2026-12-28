# Python adapter contract

Load this reference only after confirming a Python project and its root. The universal workflow, permissions, JSONL results, evidence, and statuses remain authoritative.

## Preflight

Run from the skill root:

```bash
python3 scripts/python_preflight.py --root /path/to/project --interface python_module --target src/orders.py
```

The detector reads `pyproject.toml`, `setup.py`/`setup.cfg` without executing them, requirements files, lockfiles, source layout, existing tests, and available build/typecheck tools. It reports `READY`, `NOT_RUN`, or `INCONCLUSIVE` with a concrete question. A stray `.py` file is insufficient. Nested package roots, multiple plausible interfaces, and missing targets require clarification.

Existing `unittest`, `pytest`, build, and typecheck commands are used separately and unchanged. Dependencies are never installed automatically. Nested package roots stop without loading the Python profile. If both `package.json` and `pyproject.toml` exist, the workflow requires an explicit adapter instead of guessing.

## Generated unittest guards

Generate and execute a Python guard:

```bash
python3 scripts/python_guard.py generate --cases /path/to/cases.jsonl --run-dir /path/to/project/.legacy-change-guard/runs/<run_id>
python3 scripts/python_guard.py run --project-root /path/to/project --run-dir /path/to/project/.legacy-change-guard/runs/<run_id> --side baseline
```

The adapter uses stdlib `unittest`, one child process and one disposable project copy per case. It supports sync functions, `async def`, classes, constructors, methods, and exceptions. Application exceptions are observations; missing exports, timeout, zero cases, harness failures, and candidate mismatches produce nonzero exit codes. Per-case `--timeout-seconds` and the overall guard timeout are preserved, and existing-test commands use portable `python3` argv in evidence while execution resolves the active interpreter.

Existing project tests run separately. Baseline and candidate use the same cases, case hashes, controls, and capture contract.

## Cases

Python modules use `interface: "python_module"`:

```json
{
  "module": "src/orders.py",
  "export": "calculate_order",
  "kind": "function",
  "args": [2, 3]
}
```

For a class method use `kind: "class_method"`, `constructor_args`, and `method`. For a constructor use `kind: "constructor"`.

CLI cases use the shared `cli` interface with `entry`, `args`, `stdin`, `cwd`, and an explicit environment allowlist. The entry executes with the current Python interpreter. stdout, stderr, application exit code, and declared output files are captured.

HTTP cases currently support **in-process WSGI** with `module`, `export`, `transport: "in_process"`, `method`, `path`, `headers`, and `body`. The adapter captures status, allowlisted repeated headers, and JSON/text/binary body without real external network access. ASGI and framework-specific adapters are not claimed by this implementation.

## Normalization and mocks

The same `$lcg` tagged representation covers NaN/Infinity/-0, arbitrary-size integers, `Decimal`, `datetime`/`date`/`time`, bytes, tuple, deterministic sets, non-string mappings, exceptions with cause/code, class instances, and circular references. Unsupported generators, open resources, and other unversioned values become `INCONCLUSIVE`, never silent strings or null.

Seed, fake time, timezone, locale, network routes, and filesystem writes are recorded. `urllib` routes are explicit mocks; external DNS and network connections are blocked. CLI processes receive the same controls through a Python bootstrap.

## Full workflow

The shared workflow accepts `--adapter python`:

```bash
python3 scripts/workflow.py prepare \
  --root /path/to/project \
  --cases /path/to/cases.jsonl \
  --run-dir /path/to/project/.legacy-change-guard/runs/python-guard \
  --interface python_module \
  --target src/orders.py \
  --adapter python \
  --mode full \
  --mutation /path/to/mutation.json
```

Approval, source scope, intentional diffs, retries, evidence validation, and non-success statuses work exactly as in other adapters. `python_module` selects Python automatically, but `--adapter python` is recommended when a project has mixed JS/Python metadata. A project containing both `package.json` and `pyproject.toml` requires an explicit adapter instead of guessing.
