"""Read-only, language-neutral repository inventory and source hashing."""

from __future__ import annotations

import hashlib
import os
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any


EXCLUDED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".legacy-change-guard",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
}
MANIFEST_NAMES = (
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "tsconfig.json",
    "pyproject.toml",
    "requirements.txt",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_inventory(root: Path) -> dict[str, Any]:
    present = (root / ".git").exists()
    result: dict[str, Any] = {"present": present, "head": None, "dirty": None}
    if not present:
        return result
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=normal"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return result
    result["head"] = head.stdout.strip()
    result["dirty"] = bool(status.stdout.strip())
    return result


def inventory_repository(root: str | Path) -> dict[str, Any]:
    source = Path(root).resolve()
    if not source.is_dir():
        raise ValueError(f"repository root is not a directory: {root}")

    extensions: Counter[str] = Counter()
    files: list[tuple[str, str]] = []
    errors: list[str] = []
    file_count = 0
    for directory, dirnames, filenames in os.walk(source, followlinks=False):
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in EXCLUDED_DIRECTORIES and not (Path(directory) / name).is_symlink()
        )
        for filename in sorted(filenames):
            path = Path(directory) / filename
            relative = path.relative_to(source).as_posix()
            if path.is_symlink():
                errors.append(f"symlink excluded: {relative}")
                continue
            try:
                files.append((relative, _file_sha256(path)))
            except OSError as exc:
                errors.append(f"unreadable file: {relative}: {exc.strerror or exc}")
                continue
            file_count += 1
            extensions[path.suffix.lower() or "[none]"] += 1

    tree = hashlib.sha256()
    for relative, file_hash in sorted(files):
        tree.update(relative.encode("utf-8"))
        tree.update(b"\0")
        tree.update(file_hash.encode("ascii"))
        tree.update(b"\n")

    return {
        "schema_version": "1.0",
        "status": "INCONCLUSIVE" if errors else "COMPLETE",
        "root": ".",
        "git": _git_inventory(source),
        "manifests": [name for name in MANIFEST_NAMES if (source / name).is_file()],
        "files": {"count": file_count, "by_extension": dict(sorted(extensions.items()))},
        "source_tree_sha256": tree.hexdigest(),
        "limitations": sorted(errors),
    }
