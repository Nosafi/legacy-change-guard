"""Disposable project execution copies and existing TypeScript toolchains."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .inventory import EXCLUDED_DIRECTORIES, inventory_repository


class TypeScriptToolchainError(ValueError):
    pass


def _ignore(directory: str, names: list[str]) -> set[str]:
    return {name for name in names if name in {".git", ".legacy-change-guard", "__pycache__"}}


def copy_project(project_root: str | Path, destination: str | Path) -> Path:
    source = Path(project_root).resolve()
    target = Path(destination).resolve()
    if not source.is_dir():
        raise ValueError("project root is missing")
    if target == source or source in target.parents:
        raise ValueError("execution/baseline copies must be outside the source project")
    if target.exists() and any(target.iterdir()):
        raise FileExistsError(f"refusing to overwrite execution copy: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, ignore=_ignore, dirs_exist_ok=True)
    return target


def create_baseline_snapshot(
    project_root: str | Path, destination: str | Path | None = None
) -> dict[str, Any]:
    source = Path(project_root).resolve()
    inventory = inventory_repository(source)
    if inventory["status"] != "COMPLETE":
        raise ValueError("cannot baseline an incomplete inventory")
    if destination is None:
        destination = Path(tempfile.mkdtemp(prefix="lcg-baseline-")) / "project"
    baseline = copy_project(source, destination)
    copied_inventory = inventory_repository(baseline)
    if copied_inventory["source_tree_sha256"] != inventory["source_tree_sha256"]:
        raise ValueError("baseline copy hash differs from the selected working tree")
    return {
        "root": baseline,
        "source_tree_sha256": inventory["source_tree_sha256"],
        "includes_uncommitted": inventory["git"]["dirty"] is True,
        "immutable_copy": True,
    }


def baseline_is_unchanged(snapshot: dict[str, Any]) -> bool:
    return inventory_repository(snapshot["root"])["source_tree_sha256"] == snapshot["source_tree_sha256"]


def _script_loader_arguments(scripts: list[str]) -> list[str]:
    arguments: list[str] = []
    for script in scripts:
        for flag in ("--experimental-strip-types", "--experimental-transform-types"):
            if flag in script and flag not in arguments:
                arguments.append(flag)
        for pattern, option in ((r"--loader(?:=|\s+)([^\s]+)", "--loader"), (r"--import(?:=|\s+)([^\s]+)", "--import")):
            for match in re.finditer(pattern, script):
                value = match.group(1).strip("'\"")
                arguments.extend([option, value])
    return arguments


def existing_node_arguments(project_root: str | Path, cases: list[dict[str, Any]]) -> list[str]:
    typescript = any(
        case.get("target", {}).get(field, "").endswith((".ts", ".tsx", ".mts", ".cts"))
        for case in cases
        for field in ("module", "entry")
    )
    if not typescript:
        return []
    root = Path(project_root).resolve()
    package_path = root / "package.json"
    if not package_path.is_file():
        raise TypeScriptToolchainError("TypeScript cases require a root package.json with an existing toolchain")
    package = json.loads(package_path.read_text(encoding="utf-8"))
    scripts = [value for value in package.get("scripts", {}).values() if isinstance(value, str)]
    arguments = _script_loader_arguments(scripts)
    if arguments:
        for index, value in enumerate(arguments):
            if value in {"--loader", "--import"} and index + 1 < len(arguments):
                target = arguments[index + 1]
                if target.startswith("."):
                    if not (root / target).is_file():
                        raise TypeScriptToolchainError(f"Configured TypeScript loader is missing: {target}")
                elif not (root / "node_modules" / target.split("/")[0]).exists():
                    raise TypeScriptToolchainError(
                        f"Configured TypeScript loader is not installed: {target}; request user approval before installing it"
                    )
        return arguments
    if any("tsx" in script for script in scripts) and (root / "node_modules" / "tsx").is_dir():
        return ["--import", "tsx"]
    if any("ts-node" in script for script in scripts) and (root / "node_modules" / "ts-node").is_dir():
        return ["--loader", "ts-node/esm"] if package.get("type") == "module" else ["--require", "ts-node/register"]
    raise TypeScriptToolchainError(
        "No existing TypeScript execution route was found. Do not install a loader automatically; "
        "request user approval for a concrete loader/config action or point the case at existing build output."
    )


def source_file_hashes(project_root: str | Path) -> dict[str, str]:
    root = Path(project_root).resolve()
    hashes = {}
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in EXCLUDED_DIRECTORIES)
        for filename in sorted(filenames):
            path = Path(directory) / filename
            if path.is_symlink():
                continue
            relative = path.relative_to(root).as_posix()
            hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def changed_source_files(baseline_root: str | Path, candidate_root: str | Path) -> list[str]:
    baseline = source_file_hashes(baseline_root)
    candidate = source_file_hashes(candidate_root)
    return sorted(
        path for path in set(baseline) | set(candidate)
        if baseline.get(path) != candidate.get(path)
    )
