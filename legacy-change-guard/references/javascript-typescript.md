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
