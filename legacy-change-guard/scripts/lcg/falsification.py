"""Controlled source mutations for guard proof."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from .execution import copy_project


def create_falsification_copy(
    baseline_root: str | Path, mutation: dict[str, Any]
) -> dict[str, Any]:
    if not isinstance(mutation, dict):
        raise ValueError("falsification mutation must be an object")
    required = {"control_id", "description", "path", "find", "replace", "target_case_ids"}
    if not required <= set(mutation):
        raise ValueError(f"mutation requires {sorted(required)}")
    path = mutation["path"]
    if not isinstance(path, str) or "\\" in path or ":" in path:
        raise ValueError("mutation path must be project-relative POSIX")
    relative = Path(path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("mutation path escapes the project")
    if not isinstance(mutation["find"], str) or not mutation["find"]:
        raise ValueError("mutation find must be a non-empty string")
    if not isinstance(mutation["replace"], str) or not isinstance(mutation["target_case_ids"], list):
        raise ValueError("mutation replace/target_case_ids are invalid")
    if not mutation["target_case_ids"] or not all(isinstance(item, str) and item for item in mutation["target_case_ids"]):
        raise ValueError("mutation target_case_ids must be a non-empty string array")

    destination = Path(tempfile.mkdtemp(prefix="lcg-falsification-")) / "project"
    copied = copy_project(baseline_root, destination)
    target = copied / relative
    if not target.is_file():
        raise FileNotFoundError(f"mutation target is missing: {path}")
    original = target.read_text(encoding="utf-8")
    occurrences = original.count(mutation["find"])
    if occurrences != 1:
        raise ValueError(f"mutation must match exactly once; found {occurrences}")
    target.write_text(original.replace(mutation["find"], mutation["replace"], 1), encoding="utf-8")
    return {
        "root": copied,
        "control_id": mutation["control_id"],
        "description": mutation["description"],
        "target_case_ids": mutation["target_case_ids"],
        "mutation_hash": hashlib.sha256(
            json.dumps(mutation, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
    }


def load_mutations(path: str | Path) -> list[dict[str, Any]]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    mutations = [document] if isinstance(document, dict) else document
    if not isinstance(mutations, list) or not mutations or not all(isinstance(item, dict) for item in mutations):
        raise ValueError("falsification file must contain a mutation object or non-empty mutation array")
    identifiers = [item.get("control_id") for item in mutations]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("falsification control_id values must be unique")
    return mutations


def load_mutation(path: str | Path) -> dict[str, Any]:
    return load_mutations(path)[0]
