"""Existing React DOM dependency detection without installation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class DomDependencyError(ValueError):
    def __init__(self, missing: list[str]):
        self.missing = sorted(missing)
        command = "npm install --save-dev " + " ".join(self.missing)
        super().__init__(
            f"React DOM dependencies are missing: {', '.join(self.missing)}. "
            f"No files were changed. Request user approval for `{command}` or the project's existing install command."
        )
        self.required_action = command


def _package_version(root: Path, name: str) -> str | None:
    manifest = root / "node_modules" / name / "package.json"
    if not manifest.is_file():
        return None
    try:
        package = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return package.get("version") if isinstance(package.get("version"), str) else "unknown"


def detect_dom_environment(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    react = _package_version(root, "react")
    react_dom = _package_version(root, "react-dom")
    jsdom = _package_version(root, "jsdom")
    happy_dom = _package_version(root, "happy-dom")
    missing = []
    if react is None:
        missing.append("react")
    if react_dom is None:
        missing.append("react-dom")
    if jsdom is None and happy_dom is None:
        missing.append("jsdom")
    if missing:
        raise DomDependencyError(missing)
    return {
        "react_version": react,
        "react_dom_version": react_dom,
        "dom_library": "jsdom" if jsdom is not None else "happy-dom",
        "dom_version": jsdom if jsdom is not None else happy_dom,
    }
