"""Runtime packaging, validation, safe installation, and smoke tests."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .canonical import write_jsonl
from .evidence import is_success_status, validate_evidence
from .workflow import candidate, prepare


PACKAGE_NAME = "legacy-change-guard"
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
)
RUNTIME_SCRIPTS = {
    "baseline.py",
    "compare.py",
    "inventory.py",
    "js_ts_preflight.py",
    "node_test_guard.py",
    "python_guard.py",
    "python_preflight.py",
    "report.py",
    "validate_evidence.py",
    "workflow.py",
}
RUNTIME_REFERENCES = {"contracts.md", "core-utilities.md", "javascript-typescript.md", "python.md", "workflow.md"}
RUNTIME_ASSETS = {"case-runner.mjs", "guard.test.mjs", "mock-bootstrap.mjs"}
PYTHON_ASSETS = {"case_runner.py", "guard_test.py", "sitecustomize.py"}
ENV_ALLOWLIST = {
    "PATH", "SystemRoot", "windir", "ComSpec", "PATHEXT", "TEMP", "TMP", "HOME", "USERPROFILE",
    "TZ", "NODE_OPTIONS", "LCG_PROJECT_ROOT", "LCG_RESULTS_PATH", "LCG_RUN_ID", "LCG_SIDE",
    "LCG_ATTEMPT", "LCG_APPEND", "LCG_ARTIFACT_STEM", "LCG_CASE_FILE", "LCG_CASE_RESULT_PATH",
    "LCG_CASE_SHA256", "LCG_NODE_ARGS", "LCG_DOM_LIBRARY", "LCG_FAKE_TIME", "LCG_RANDOM_SEED",
    "LCG_NETWORK_ROUTES", "LCG_TEST",
}


def runtime_files(root: Path) -> list[Path]:
    files = [root / "SKILL.md"]
    files.extend(root / "scripts" / name for name in sorted(RUNTIME_SCRIPTS))
    files.extend(
        path for path in (root / "scripts" / "lcg").glob("*.py")
        if path.name not in {"packaging.py", "trigger_evals.py"}
    )
    files.extend(root / "references" / name for name in sorted(RUNTIME_REFERENCES))
    files.extend(root / "assets" / "node-test-runtime" / name for name in sorted(RUNTIME_ASSETS))
    files.extend(root / "assets" / "python-runtime" / name for name in sorted(PYTHON_ASSETS))
    files.append(root / "scripts" / "lcg" / "__init__.py")
    return sorted(set(files), key=lambda path: path.as_posix())


def _frontmatter(root: Path) -> list[str]:
    text = (root / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"\A---\r?\n([\s\S]*?)\r?\n---\r?\n", text)
    if not match:
        return ["SKILL.md frontmatter is missing"]
    keys = re.findall(r"^([a-z][a-z0-9_-]*):", match.group(1), flags=re.MULTILINE)
    issues = []
    if keys != ["name", "description"]:
        issues.append("frontmatter must contain only name and description")
    name_match = re.search(r"^name:\s*(.+?)\s*$", match.group(1), flags=re.MULTILINE)
    if not name_match or not NAME_PATTERN.fullmatch(name_match.group(1)):
        issues.append("skill name is invalid")
    elif name_match.group(1) != root.name:
        issues.append("skill name must match the parent directory")
    if len(text.splitlines()) > 500:
        issues.append("SKILL.md exceeds 500 lines")
    description_match = re.search(r"^description:\s*>-\s*$", match.group(1), flags=re.MULTILINE)
    description_lines = []
    if description_match:
        start = match.group(1).splitlines().index(description_match.group(0)) + 1
        for line in match.group(1).splitlines()[start:]:
            if line and not line.startswith(" "):
                break
            description_lines.append(line.strip())
    description = " ".join(description_lines).strip()
    if not description or len(description) > 1024:
        issues.append("description is empty or exceeds 1024 characters")
    return issues


def _scan_text(path: Path, text: str) -> list[str]:
    issues = []
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            issues.append(f"potential secret in {path.name}")
    for match in re.finditer(r"process\.env\.([A-Z][A-Z0-9_]*)", text):
        if match.group(1) not in ENV_ALLOWLIST:
            issues.append(f"unexpected environment variable {match.group(1)} in {path.name}")
    if re.search(r"\b(?:TODO|TBD|NotImplementedError|PLACEHOLDER)\b", text):
        issues.append(f"unfinished placeholder in {path.name}")
    return issues


def validate_skill_tree(root: str | Path) -> list[str]:
    source = Path(root).resolve()
    issues = list(_frontmatter(source))
    for relative in ("scripts", "references", "assets/node-test-runtime", "assets/python-runtime"):
        if not (source / relative).is_dir():
            issues.append(f"missing required directory {relative}")
    for path in runtime_files(source):
        if not path.is_file():
            issues.append(f"missing runtime file {path.relative_to(source)}")
            continue
        relative = path.relative_to(source).as_posix()
        if relative.endswith((".py", ".md", ".mjs", ".json", ".jsonl")):
            text = path.read_text(encoding="utf-8")
            issues.extend(_scan_text(path, text))
            if relative.endswith(".md"):
                for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                    if "://" in link or link.startswith("#"):
                        continue
                    if not (path.parent / link).exists():
                        issues.append(f"broken link {link} in {relative}")
    for path in (source / "scripts").rglob("*.py"):
        if path not in runtime_files(source):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            issues.append(f"Python syntax error in {path.name}: {exc}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in {"requests", "numpy", "pydantic", "yaml", "pytest"}:
                        issues.append(f"third-party Python dependency in {path.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[0] in {"requests", "numpy", "pydantic", "yaml", "pytest"}:
                    issues.append(f"third-party Python dependency in {path.name}")
    for path in source.rglob("*"):
        relative = path.relative_to(source).as_posix()
        if any(part in {".git", "__pycache__", "node_modules"} for part in path.parts):
            continue
        if path.suffix in {".pem", ".key", ".p12", ".pfx"} or path.name in {".env", "credentials.json"}:
            issues.append(f"secret-bearing file in source tree: {relative}")
    return sorted(set(issues))


def build_package(root: str | Path, output: str | Path) -> dict[str, Any]:
    source = Path(root).resolve()
    issues = validate_skill_tree(source)
    if issues:
        raise ValueError("skill validation failed: " + "; ".join(issues))
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in runtime_files(source):
            relative = path.relative_to(source).as_posix()
            info = zipfile.ZipInfo(f"{PACKAGE_NAME}/{relative}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    return validate_package(target)


def validate_package(package: str | Path) -> dict[str, Any]:
    with zipfile.ZipFile(package) as archive:
        names = archive.namelist()
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or path.parts[0] != PACKAGE_NAME:
                raise ValueError(f"unsafe package entry: {name}")
        if f"{PACKAGE_NAME}/SKILL.md" not in names:
            raise ValueError("package has no root SKILL.md")
        forbidden = [name for name in names if any(part in {"node_modules", "__pycache__", "evals", "fixtures", "tests"} for part in PurePosixPath(name).parts)]
        if forbidden:
            raise ValueError(f"development artifacts in package: {forbidden}")
        with tempfile.TemporaryDirectory(prefix="lcg-package-check-") as temporary:
            archive.extractall(temporary)
            issues = validate_skill_tree(Path(temporary) / PACKAGE_NAME)
    if issues:
        raise ValueError("packaged skill validation failed: " + "; ".join(issues))
    return {
        "package": str(package),
        "sha256": hashlib.sha256(Path(package).read_bytes()).hexdigest(),
        "files": len(names),
        "status": "VALID",
    }


def install_package(package: str | Path, destination: str | Path) -> Path:
    target = Path(destination).resolve()
    if target.exists() and any(target.iterdir()):
        raise FileExistsError(f"refusing to overwrite install directory: {target}")
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(package) as archive:
        for name in archive.namelist():
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or path.parts[0] != PACKAGE_NAME:
                raise ValueError(f"unsafe package entry: {name}")
        archive.extractall(target)
    return target / PACKAGE_NAME


def _run(command: list[str], cwd: Path) -> dict[str, Any]:
    environment = os.environ.copy()
    environment["npm_config_offline"] = "true"
    completed = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"command failed: {command}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def _smoke_python(installed: Path, work: Path) -> dict[str, Any]:
    target = work / "target-python"
    (target / "src").mkdir(parents=True)
    (target / "pyproject.toml").write_text("[project]\nname = 'python-smoke'\nversion = '1.0.0'\n", encoding="utf-8")
    (target / "src/orders.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    case = {
        "schema_version": "1.0", "case_id": "python/add", "interface": "python_module",
        "target": {"module": "src/orders.py", "export": "add", "kind": "function", "args": [2, 3]},
        "controls": {"timeout_ms": 2000, "timezone": "UTC", "locale": "en-US", "random_seed": 7, "fake_time": "2025-01-01T00:00:00.000Z", "network": {"mode": "deny", "routes": []}, "filesystem": {"reads": [], "writes": []}},
        "capture": {"stdout": True, "stderr": True, "output_files": [], "http_headers": []},
    }
    write_jsonl(target / "cases.jsonl", [case])
    (target / "mutation.json").write_text(json.dumps({"control_id": "python-change", "description": "Change Python addition", "path": "src/orders.py", "find": "return a + b", "replace": "return a - b", "target_case_ids": ["python/add"]}), encoding="utf-8")
    run_dir = target / ".legacy-change-guard/runs/python-smoke"
    workflow = installed / "scripts" / "workflow.py"
    prepared = _run([sys.executable, str(workflow), "prepare", "--root", str(target), "--cases", str(target / "cases.jsonl"), "--run-dir", str(run_dir), "--interface", "python_module", "--target", "src/orders.py", "--adapter", "python", "--mode", "full", "--mutation", str(target / "mutation.json")], work)
    if prepared["status"] != "AWAITING_SOURCE_APPROVAL":
        raise RuntimeError(f"Python smoke prepare failed: {prepared}")
    approved = _run([sys.executable, str(workflow), "approve", "--run-dir", str(run_dir), "--action", "source_edit", "--approval-id", "python-approval", "--scope", "Equivalent Python refactor", "--files", "src/orders.py"], work)
    if approved["status"] != "AWAITING_SOURCE_APPROVAL":
        raise RuntimeError(f"Python smoke approval failed: {approved}")
    source = target / "src/orders.py"
    source.write_text(source.read_text(encoding="utf-8").replace("return a + b", "return b + a"), encoding="utf-8")
    evaluated = _run([sys.executable, str(workflow), "candidate", "--run-dir", str(run_dir)], work)
    if evaluated["status"] != "OBSERVED_EQUIVALENT":
        raise RuntimeError(f"Python smoke candidate failed: {evaluated}")
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    issues = validate_evidence(report, run_dir)
    if issues:
        raise RuntimeError(f"Python smoke evidence is invalid: {issues}")
    return evaluated


def smoke_test_package(package: str | Path, workdir: str | Path) -> dict[str, Any]:
    work = Path(workdir).resolve()
    if work.exists() and any(work.iterdir()):
        raise FileExistsError(f"refusing to overwrite smoke directory: {work}")
    work.mkdir(parents=True, exist_ok=True)
    installed = install_package(package, work / "install")
    target = work / "target"
    (target / "src").mkdir(parents=True)
    (target / "package.json").write_text(json.dumps({
        "name": "smoke-target", "version": "1.0.0", "private": True,
        "type": "commonjs", "main": "src/index.js", "scripts": {},
    }), encoding="utf-8")
    (target / "src/index.js").write_text("module.exports.add = function add(a, b) { return a + b; };\n", encoding="utf-8")
    case = {
        "schema_version": "1.0",
        "case_id": "smoke/add",
        "interface": "node_module",
        "target": {"module": "src/index.js", "export": "add", "kind": "function", "args": [2, 3]},
        "controls": {
            "timeout_ms": 2000, "timezone": "UTC", "locale": "en-US", "random_seed": 7,
            "fake_time": "2025-01-01T00:00:00.000Z",
            "network": {"mode": "deny", "routes": []}, "filesystem": {"reads": [], "writes": []},
        },
        "capture": {"stdout": True, "stderr": True, "output_files": [], "http_headers": []},
    }
    cases_path = target / "cases.jsonl"
    write_jsonl(cases_path, [case])
    mutation_path = target / "mutation.json"
    mutation_path.write_text(json.dumps({
        "control_id": "smoke-return-change",
        "description": "Change addition to subtraction in an external copy",
        "path": "src/index.js",
        "find": "return a + b;",
        "replace": "return a - b;",
        "target_case_ids": ["smoke/add"],
    }), encoding="utf-8")
    run_dir = target / ".legacy-change-guard" / "runs" / "smoke"
    workflow = installed / "scripts" / "workflow.py"
    prepared = _run([
        sys.executable, str(workflow), "prepare", "--root", str(target),
        "--cases", str(cases_path), "--run-dir", str(run_dir),
        "--interface", "node_module", "--target", "src/index.js",
        "--mode", "full", "--mutation", str(mutation_path),
    ], work)
    if prepared["status"] != "AWAITING_SOURCE_APPROVAL":
        raise RuntimeError(f"smoke prepare failed: {prepared}")
    approved = _run([
        sys.executable, str(workflow), "approve", "--run-dir", str(run_dir),
        "--action", "source_edit", "--approval-id", "smoke-approval",
        "--scope", "Equivalent addition refactor", "--files", "src/index.js",
    ], work)
    if approved["status"] != "AWAITING_SOURCE_APPROVAL":
        raise RuntimeError(f"smoke approval failed: {approved}")
    source = target / "src/index.js"
    source.write_text(source.read_text(encoding="utf-8").replace("return a + b;", "return b + a;"), encoding="utf-8")
    evaluated = _run([sys.executable, str(workflow), "candidate", "--run-dir", str(run_dir)], work)
    if evaluated["status"] != "OBSERVED_EQUIVALENT":
        raise RuntimeError(f"smoke candidate failed: {evaluated}")
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    issues = validate_evidence(report, run_dir)
    if issues:
        raise RuntimeError(f"smoke evidence is invalid: {issues}")
    python_result = _smoke_python(installed, work)
    return {
        "status": "OBSERVED_EQUIVALENT",
        "behavioral_success": is_success_status(evaluated["status"]),
        "python_status": python_result["status"],
        "installed_files": len(list(installed.rglob("*"))),
        "evidence_valid": True,
        "baseline_unchanged": report["baseline"]["immutable_copy"],
        "offline_install": True,
    }
