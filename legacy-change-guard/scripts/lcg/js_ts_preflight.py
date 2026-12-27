"""Read-only JavaScript/TypeScript project detection and preflight."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from .inventory import EXCLUDED_DIRECTORIES, inventory_repository


INTERFACES = ("node_module", "cli", "http", "react_dom")
LOCKFILES = {
    "package-lock.json": "npm",
    "yarn.lock": "yarn",
    "pnpm-lock.yaml": "pnpm",
}
HTTP_PACKAGES = {"express", "fastify", "koa", "@hapi/hapi", "hono"}
TEST_PLACEHOLDERS = ("no test specified", "echo \"Error: no test specified\"")


def _issue(code: str, message: str, question: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"code": code, "message": message}
    if question:
        result["question"] = question
    return result


def _source_files(root: Path) -> list[str]:
    files = []
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in EXCLUDED_DIRECTORIES)
        for filename in sorted(filenames):
            path = Path(directory) / filename
            if path.suffix.lower() in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
                files.append(path.relative_to(root).as_posix())
    return sorted(files)


def _nested_package_roots(root: Path) -> list[str]:
    nested = []
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in EXCLUDED_DIRECTORIES)
        if "package.json" in filenames and Path(directory) != root:
            nested.append(Path(directory).relative_to(root).as_posix())
    return sorted(nested)


def _dependencies(package: dict[str, Any]) -> dict[str, str]:
    dependencies: dict[str, str] = {}
    for field in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        values = package.get(field, {})
        if isinstance(values, dict):
            for name, version in values.items():
                if isinstance(name, str) and isinstance(version, str):
                    dependencies[name] = version
    return dict(sorted(dependencies.items()))


def _package_manager(root: Path, package: dict[str, Any], issues: list[dict[str, Any]]) -> str | None:
    present = {name: manager for name, manager in LOCKFILES.items() if (root / name).is_file()}
    declared = package.get("packageManager")
    declared_manager = declared.split("@", 1)[0] if isinstance(declared, str) else None
    managers = sorted(set(present.values()) | ({declared_manager} if declared_manager else set()))
    if len(managers) > 1:
        issues.append(_issue(
            "PACKAGE_MANAGER_AMBIGUOUS",
            f"Conflicting package-manager evidence: {', '.join(managers)}.",
            f"Which package manager should be used: {', '.join(managers)}? Remove or resolve the conflicting metadata before preflight.",
        ))
        return None
    if managers:
        return managers[0]
    return "npm"


def _commands(package: dict[str, Any], manager: str | None) -> tuple[dict[str, list[dict[str, Any]]], str | None]:
    scripts = package.get("scripts", {})
    if not isinstance(scripts, dict):
        scripts = {}
    commands: dict[str, list[dict[str, Any]]] = {"test": [], "build": [], "typecheck": []}
    runner = None
    if manager:
        for name, script in scripts.items():
            if not isinstance(script, str):
                continue
            if name == "test" and not any(placeholder in script for placeholder in TEST_PLACEHOLDERS):
                commands["test"].append({"script": name, "argv": [manager, "test"], "command": script})
                if "node --test" in script or "node:test" in script:
                    runner = "node:test"
                else:
                    runner = "other"
            elif name == "build":
                commands["build"].append({"script": name, "argv": [manager, "run", name], "command": script})
            elif name in {"typecheck", "check-types", "check:types"}:
                commands["typecheck"].append({"script": name, "argv": [manager, "run", name], "command": script})
    return commands, runner


def _interface_candidates(package: dict[str, Any], dependencies: dict[str, str]) -> list[dict[str, str]]:
    candidates = []
    if package.get("bin"):
        candidates.append({"type": "cli", "evidence": "package.json bin"})
    http = sorted(HTTP_PACKAGES & set(dependencies))
    if http:
        candidates.append({"type": "http", "evidence": f"HTTP dependencies: {', '.join(http)}"})
    if "react" in dependencies and "react-dom" in dependencies:
        candidates.append({"type": "react_dom", "evidence": "react and react-dom dependencies"})
    if package.get("module") or package.get("exports") or (package.get("main") and not candidates):
        candidates.append({"type": "node_module", "evidence": "package.json module entry/exports"})
    return candidates


def _entry_for_interface(interface: str, package: dict[str, Any], sources: list[str]) -> str | None:
    if interface == "cli":
        binary = package.get("bin")
        if isinstance(binary, str):
            return binary
        if isinstance(binary, dict) and binary:
            first = sorted(binary)[0]
            return binary[first] if isinstance(binary[first], str) else None
    if interface in {"node_module", "http"}:
        for field in ("main", "module"):
            if isinstance(package.get(field), str):
                return package[field]
        exports = package.get("exports")
        if isinstance(exports, str):
            return exports
        if isinstance(exports, dict):
            dot = exports.get(".", exports)
            if isinstance(dot, str):
                return dot
            if isinstance(dot, dict):
                for field in ("import", "require", "default"):
                    if isinstance(dot.get(field), str):
                        return dot[field]
    if interface == "react_dom":
        for source in sources:
            if source.endswith((".tsx", ".jsx")):
                return source
    return None


def _safe_target(root: Path, target: str) -> tuple[str | None, bool]:
    if "\\" in target or ":" in target:
        return None, False
    pure = PurePosixPath(target)
    if pure.is_absolute() or ".." in pure.parts:
        return None, False
    normalized = pure.as_posix().removeprefix("./")
    return normalized, (root / pure).is_file()


def _module_system(
    package: dict[str, Any], sources: list[str], target: str | None, issues: list[dict[str, Any]]
) -> str | None:
    package_type = package.get("type", "commonjs")
    if package_type not in {"module", "commonjs"}:
        issues.append(_issue("MODULE_TYPE_INVALID", "package.json type must be module or commonjs."))
        return None
    default = "esm" if package_type == "module" else "commonjs"
    relevant = [target] if target else sources
    signals = set()
    for source in relevant:
        suffix = PurePosixPath(source).suffix.lower()
        if suffix in {".mjs", ".mts"}:
            signals.add("esm")
        elif suffix in {".cjs", ".cts"}:
            signals.add("commonjs")
    if len(signals) > 1:
        issues.append(_issue(
            "MODULE_SYSTEM_MIXED",
            "Explicit ESM and CommonJS entry signals are mixed.",
            "Select one public entry and confirm its module system with --target and package configuration.",
        ))
        return "mixed"
    return next(iter(signals)) if signals else default


def _node_runtime(issues: list[dict[str, Any]]) -> dict[str, Any]:
    executable = shutil.which("node")
    if not executable:
        issues.append(_issue(
            "NODE_RUNTIME_MISSING",
            "Node.js is not available in PATH.",
            "Install Node.js or provide an available runtime, then rerun preflight.",
        ))
        return {"available": False, "version": None}
    try:
        completed = subprocess.run(
            [executable, "--version"], capture_output=True, text=True, timeout=10, check=True
        )
    except (OSError, subprocess.SubprocessError):
        issues.append(_issue("NODE_RUNTIME_FAILED", "Node.js was found but could not be executed."))
        return {"available": False, "version": None}
    return {"available": True, "version": completed.stdout.strip().removeprefix("v")}


def run_preflight(
    root: str | Path, *, interface: str | None = None, target: str | None = None, check_runtime: bool = True
) -> dict[str, Any]:
    source = Path(root).resolve()
    issues: list[dict[str, Any]] = []
    limitations: list[str] = []
    if interface is not None and interface not in INTERFACES:
        raise ValueError(f"interface must be one of {INTERFACES}")
    if not source.is_dir():
        return {
            "schema_version": "1.0", "status": "INCONCLUSIVE", "adapter": None,
            "language_reference_loaded": False, "read_only": True,
            "issues": [_issue("ROOT_MISSING", "Project root does not exist or is not a directory.")],
        }

    package_path = source / "package.json"
    if not package_path.is_file():
        return {
            "schema_version": "1.0",
            "status": "NOT_RUN",
            "adapter": None,
            "language_reference_loaded": False,
            "read_only": True,
            "project": {"root": ".", "language": None, "module_system": None},
            "issues": [_issue(
                "PACKAGE_MANIFEST_MISSING",
                "No root package.json establishes a JavaScript/TypeScript project; stray source files are insufficient.",
            )],
            "baseline": {"available": False, "immutable_copy_created": False},
        }

    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
        if not isinstance(package, dict):
            raise ValueError("package.json root must be an object")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return {
            "schema_version": "1.0", "status": "INCONCLUSIVE", "adapter": None,
            "language_reference_loaded": False, "read_only": True,
            "issues": [_issue("PACKAGE_MANIFEST_INVALID", str(exc))],
            "baseline": {"available": False, "immutable_copy_created": False},
        }

    adapter: str | None = "javascript-typescript"
    if package.get("workspaces"):
        adapter = None
        issues.append(_issue(
            "MONOREPO_UNSUPPORTED",
            "Workspaces/monorepo projects are outside the MVP.",
            "Provide a standalone single-package project root without workspaces.",
        ))
    nested = _nested_package_roots(source)
    if nested:
        adapter = None
        issues.append(_issue(
            "MULTIPLE_PACKAGE_ROOTS",
            f"Nested package roots found: {', '.join(nested)}.",
            "Confirm the single standalone package root; nested package layouts are not selected automatically.",
        ))

    sources = _source_files(source)
    dependencies = _dependencies(package)
    manager = _package_manager(source, package, issues)
    commands, test_runner = _commands(package, manager)
    tsconfig_present = (source / "tsconfig.json").is_file()
    has_typescript = tsconfig_present or "typescript" in dependencies or any(
        path.endswith((".ts", ".tsx", ".mts", ".cts")) for path in sources
    )
    has_javascript = any(path.endswith((".js", ".jsx", ".mjs", ".cjs")) for path in sources)
    package_has_entry = any(package.get(field) for field in ("main", "module", "exports", "bin", "scripts"))
    language = "typescript" if has_typescript else "javascript" if has_javascript or package_has_entry else None
    if language is None:
        issues.append(_issue(
            "LANGUAGE_UNCLEAR",
            "package.json exists but no JavaScript/TypeScript entry or source establishes the adapter.",
            "Specify the JavaScript or TypeScript public entry to guard.",
        ))
        adapter = None

    candidates = _interface_candidates(package, dependencies)
    selected_interface = interface
    interface_evidence = "explicit user selection" if interface else None
    if interface:
        candidates = [candidate for candidate in candidates if candidate["type"] == interface] or candidates
    elif len(candidates) == 1:
        selected_interface = candidates[0]["type"]
        interface_evidence = candidates[0]["evidence"]
    elif len(candidates) > 1:
        choices = ", ".join(sorted({candidate["type"] for candidate in candidates}))
        issues.append(_issue(
            "INTERFACE_AMBIGUOUS",
            f"Multiple public interfaces are plausible: {choices}.",
            f"Which boundary should be observed: {choices}? Rerun with --interface <type>.",
        ))
    else:
        issues.append(_issue(
            "INTERFACE_UNCLEAR",
            "No supported public interface can be inferred from package metadata.",
            "Select node_module, cli, http, or react_dom and provide its public entry with --target.",
        ))

    inferred_entry = _entry_for_interface(selected_interface, package, sources) if selected_interface else None
    selected_target = target or inferred_entry
    target_exists = False
    if target:
        selected_target, target_exists = _safe_target(source, target)
        if selected_target is None or not target_exists:
            issues.append(_issue("TARGET_INVALID", f"Explicit target is unsafe, missing, or not a file: {target}."))
    elif selected_target:
        selected_target, target_exists = _safe_target(source, selected_target)
    if selected_target is None and selected_interface:
        issues.append(_issue(
            "TARGET_UNRESOLVED",
            "The public entry cannot be resolved for the selected interface.",
            "Provide the public entry explicitly with --target <relative-path>.",
        ))
    elif selected_target and not target_exists:
        if language == "typescript":
            limitations.append(f"Configured build entry is not present yet: {selected_target}; existing build may be required.")
        else:
            issues.append(_issue(
                "TARGET_MISSING",
                f"Configured public entry is not a file: {selected_target}.",
                "Confirm the existing public entry with --target <relative-path>.",
            ))

    module_system = _module_system(package, sources, selected_target, issues)
    inventory = inventory_repository(source)
    if inventory["status"] != "COMPLETE":
        issues.append(_issue("INVENTORY_INCOMPLETE", "Some project files could not be inventoried read-only."))
    runtime = _node_runtime(issues) if check_runtime else {"available": None, "version": None}
    if not (source / "node_modules").is_dir() and dependencies:
        limitations.append("node_modules is absent; execution dependencies must be available before guard runs.")
    if not commands["test"]:
        limitations.append("No existing non-placeholder test script was found.")

    status = "READY" if not issues and all((adapter, language, selected_interface, module_system)) else "INCONCLUSIVE"
    return {
        "schema_version": "1.0",
        "status": status,
        "adapter": adapter,
        "language_reference_loaded": adapter is not None,
        "read_only": True,
        "project": {
            "root": ".",
            "name": package.get("name"),
            "language": language,
            "module_system": module_system,
            "package_manager": manager,
            "tsconfig_present": tsconfig_present,
            "source_file_count": len(sources),
        },
        "interface": {
            "type": selected_interface,
            "evidence": interface_evidence,
            "target": selected_target,
            "target_exists": target_exists,
        },
        "commands": commands,
        "test_runner": test_runner,
        "dependencies": {
            "declared": dependencies,
            "node_modules_present": (source / "node_modules").is_dir(),
        },
        "runtime": {
            "node": runtime,
            "python": {"available": True, "version": sys.version.split()[0]},
        },
        "baseline": {
            "available": inventory["status"] == "COMPLETE",
            "source": "working_tree",
            "source_tree_sha256": inventory["source_tree_sha256"],
            "git": inventory["git"],
            "includes_uncommitted": inventory["git"]["dirty"] is True,
            "immutable_copy_created": False,
        },
        "issues": issues,
        "limitations": sorted(limitations),
    }
