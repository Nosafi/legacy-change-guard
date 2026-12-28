"""Read-only Python project detection and preflight."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from .inventory import inventory_repository


PYTHON_INTERFACES = ("python_module", "cli", "http")
HTTP_PACKAGES = {"flask", "django", "fastapi", "starlette", "bottle", "pyramid", "aiohttp", "falcon"}
MANIFESTS = ("pyproject.toml", "setup.py", "setup.cfg")


def _issue(code: str, message: str, question: str | None = None) -> dict[str, str]:
    result = {"code": code, "message": message}
    if question:
        result["question"] = question
    return result


def _sources(root: Path) -> list[str]:
    files = []
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in {".git", ".venv", "venv", "__pycache__", "node_modules"})
        for filename in filenames:
            if filename.endswith(".py"):
                files.append((Path(directory) / filename).relative_to(root).as_posix())
    return sorted(files)


def _safe_target(root: Path, value: str) -> tuple[str | None, bool]:
    if not isinstance(value, str) or "\\" in value or ":" in value:
        return None, False
    pure = PurePosixPath(value)
    if pure.is_absolute() or ".." in pure.parts:
        return None, False
    normalized = pure.as_posix().removeprefix("./")
    return normalized, (root / pure).is_file()


def _dependency_name(value: str) -> str | None:
    match = re.match(r"\s*([A-Za-z0-9_.-]+)", value)
    return match.group(1) if match else None


def _project_document(root: Path) -> tuple[dict[str, Any], str]:
    path = root / "pyproject.toml"
    if not path.is_file():
        return {}, ""
    try:
        import tomllib
        return tomllib.loads(path.read_text(encoding="utf-8")), path.read_text(encoding="utf-8")
    except ImportError:
        return {}, path.read_text(encoding="utf-8")


def _dependencies(root: Path, project: dict[str, Any], raw_pyproject: str) -> dict[str, str]:
    result = {}
    metadata = project.get("project", {})
    for value in metadata.get("dependencies", []):
        if isinstance(value, str):
            name = _dependency_name(value)
            if name:
                result[name] = value
    for values in metadata.get("optional-dependencies", {}).values():
        if isinstance(values, list):
            for value in values:
                if isinstance(value, str):
                    name = _dependency_name(value)
                    if name:
                        result[name] = value
    for path in sorted(root.glob("requirements*.txt")):
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "-")):
                continue
            name = _dependency_name(stripped)
            if name:
                result[name] = stripped
    return dict(sorted(result.items()))


def _infer_target(root: Path, interface: str, project: dict[str, Any], sources: list[str]) -> str | None:
    if interface == "cli":
        scripts = project.get("project", {}).get("scripts", {})
        if isinstance(scripts, dict) and scripts:
            entry = sorted(scripts.values())[0]
            module = str(entry).split(":", 1)[0]
            candidates = [root / "src" / Path(*module.split(".")).with_suffix(".py"), root / Path(*module.split(".")).with_suffix(".py")]
            for candidate in candidates:
                if candidate.is_file():
                    return candidate.relative_to(root).as_posix()
    for candidate in ("src/app.py", "app.py", "src/main.py", "main.py"):
        if (root / candidate).is_file() and interface == "http":
            return candidate
    package_name = str(project.get("project", {}).get("name", "")).replace("-", "_")
    candidates = [f"src/{package_name}.py", f"src/{package_name}/__init__.py", f"{package_name}/__init__.py"]
    for candidate in candidates:
        if package_name and (root / candidate).is_file():
            return candidate
    non_tests = [path for path in sources if not path.startswith(("test/", "tests/")) and not path.endswith(("/__init__.py", "setup.py"))]
    return non_tests[0] if non_tests else sources[0] if sources else None


def _commands(root: Path, project: dict[str, Any], raw: str, sources: list[str]) -> tuple[dict[str, list[dict[str, Any]]], str | None, list[str]]:
    commands = {"test": [], "build": [], "typecheck": []}
    limitations = []
    runner = None
    if "pytest" in raw or (root / "pytest.ini").is_file():
        if importlib.util.find_spec("pytest"):
            commands["test"].append({"script": "pytest configuration", "argv": ["pytest"], "command": "pytest"})
            runner = "pytest"
        else:
            limitations.append("pytest is configured but not installed in the current environment")
    elif any(path.startswith(("test/", "tests/")) for path in sources):
        commands["test"].append({"script": "unittest discovery", "argv": ["python3", "-m", "unittest", "discover"], "command": "python -m unittest discover"})
        runner = "unittest"
    if project.get("build-system"):
        if importlib.util.find_spec("build"):
            commands["build"].append({"script": "pyproject build-system", "argv": ["python3", "-m", "build"], "command": "python -m build"})
        else:
            limitations.append("build-system is configured but python-build is unavailable")
    if "mypy" in raw or (root / "mypy.ini").is_file():
        if importlib.util.find_spec("mypy"):
            commands["typecheck"].append({"script": "mypy configuration", "argv": ["python3", "-m", "mypy", "."], "command": "python -m mypy ."})
        else:
            limitations.append("mypy is configured but unavailable")
    if not commands["test"]:
        limitations.append("No existing test command was detected")
    return commands, runner, limitations


def run_python_preflight(
    root: str | Path, *, interface: str | None = None, target: str | None = None
) -> dict[str, Any]:
    source = Path(root).resolve()
    if interface and interface not in PYTHON_INTERFACES:
        raise ValueError(f"interface must be one of {PYTHON_INTERFACES}")
    if not source.is_dir():
        return {"schema_version": "1.0", "status": "INCONCLUSIVE", "adapter": None, "issues": [_issue("ROOT_MISSING", "Project root is missing")]}
    manifests = [name for name in MANIFESTS if (source / name).is_file()]
    requirements = list(source.glob("requirements*.txt"))
    if not manifests and not requirements:
        return {
            "schema_version": "1.0", "status": "NOT_RUN", "adapter": None,
            "language_reference_loaded": False, "read_only": True,
            "project": {"root": ".", "language": None, "module_system": None},
            "issues": [_issue("PYTHON_MANIFEST_MISSING", "No Python package manifest or requirements file establishes the project")],
            "baseline": {"available": False, "immutable_copy_created": False},
        }
    issues = []
    nested = [path for path in source.rglob("pyproject.toml") if path.parent != source and "node_modules" not in path.parts]
    if nested:
        issues.append(_issue(
            "MULTIPLE_PYTHON_ROOTS",
            f"Nested pyproject roots found: {', '.join(path.parent.relative_to(source).as_posix() for path in nested)}",
            "Which single standalone Python package root should be used?",
        ))
    project, raw = _project_document(source)
    sources = _sources(source)
    dependencies = _dependencies(source, project, raw)
    candidates = []
    scripts = project.get("project", {}).get("scripts", {})
    if scripts:
        candidates.append("cli")
    if HTTP_PACKAGES & {name.lower() for name in dependencies}:
        candidates.append("http")
    if sources:
        candidates.append("python_module")
    selected = interface
    if not selected:
        if len(candidates) == 1:
            selected = candidates[0]
        elif len(candidates) > 1:
            issues.append(_issue(
                "PYTHON_INTERFACE_AMBIGUOUS",
                f"Multiple Python interfaces are plausible: {', '.join(sorted(candidates))}",
                "Which boundary should be guarded: python_module, cli, or http?",
            ))
        else:
            issues.append(_issue("PYTHON_INTERFACE_UNCLEAR", "No supported Python interface could be inferred", "Select python_module, cli, or http and provide --target."))
    selected_target = target
    target_exists = False
    if target:
        selected_target, target_exists = _safe_target(source, target)
        if selected_target is None or not target_exists:
            issues.append(_issue("PYTHON_TARGET_INVALID", f"Target is missing or unsafe: {target}"))
    elif selected:
        inferred = _infer_target(source, selected, project, sources)
        if inferred:
            selected_target, target_exists = _safe_target(source, inferred)
    if selected and not selected_target:
        issues.append(_issue("PYTHON_TARGET_UNRESOLVED", "Python public entry could not be resolved", "Provide an existing file with --target."))
    manager = "uv" if (source / "uv.lock").is_file() else "poetry" if (source / "poetry.lock").is_file() else "pip"
    commands, test_runner, limitations = _commands(source, project, raw, sources)
    inventory = inventory_repository(source)
    if inventory["status"] != "COMPLETE":
        issues.append(_issue("PYTHON_INVENTORY_INCOMPLETE", "Some project files could not be inventoried"))
    ready = not issues and selected and selected_target
    return {
        "schema_version": "1.0",
        "status": "READY" if ready else "INCONCLUSIVE",
        "adapter": None if any(issue["code"] == "MULTIPLE_PYTHON_ROOTS" for issue in issues) else "python",
        "language_reference_loaded": not any(issue["code"] == "MULTIPLE_PYTHON_ROOTS" for issue in issues),
        "read_only": True,
        "project": {
            "root": ".",
            "name": project.get("project", {}).get("name"),
            "language": "python",
            "module_system": None,
            "package_manager": manager,
            "tsconfig_present": False,
            "source_file_count": len(sources),
        },
        "interface": {"type": selected, "evidence": "explicit user selection" if interface else "inferred", "target": selected_target, "target_exists": target_exists},
        "commands": commands,
        "test_runner": test_runner,
        "dependencies": {"declared": dependencies, "node_modules_present": False},
        "runtime": {"node": {"available": None, "version": None}, "python": {"available": True, "version": sys.version.split()[0]}},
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
