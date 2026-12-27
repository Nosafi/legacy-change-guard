"""Markdown and JSON evidence report generation."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .evidence import EvidenceValidationError, is_success_status, validate_evidence


_LABELS = {
    "en": {
        "success": "Behavioral success",
        "cases": "Cases / Cases",
        "commands": "Commands / Commands",
        "differences": "Differences / Differences",
        "falsification": "Falsification / Falsification",
        "existing": "Existing tests",
        "approvals": "Approvals",
        "intentional": "Intentional changes",
        "limitations": "Limitations / Limitations",
        "risks": "Residual risks / Residual risks",
        "artifacts": "Artifacts",
        "none": "None",
    },
    "ru": {
        "success": "Поведенческий успех",
        "cases": "Cases / Случаи",
        "commands": "Commands / Команды",
        "differences": "Differences / Различия",
        "falsification": "Falsification / Проверка guard",
        "existing": "Существующие тесты",
        "approvals": "Подтверждения",
        "intentional": "Намеренные изменения",
        "limitations": "Limitations / Ограничения",
        "risks": "Residual risks / Остаточные риски",
        "artifacts": "Артефакты",
        "none": "Нет",
    },
}


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _cell(value: Any) -> str:
    return _text(value).replace("|", "\\|").replace("\r", "\\r").replace("\n", "\\n")


def _list(lines: list[str], values: list[Any], none: str) -> None:
    if not values:
        lines.append(none)
    else:
        lines.extend(f"- {_text(value)}" for value in values)


def render_markdown(evidence: dict[str, Any]) -> str:
    language = evidence.get("language", "en")
    labels = _LABELS[language]
    status = evidence["status"]
    lines = [
        "# legacy-change-guard evidence report",
        "",
        f"- `run_id`: `{evidence['run_id']}`",
        f"- `created_at`: `{evidence['created_at']}`",
        f"- `status`: **{status}**",
        f"- {labels['success']}: **{'YES' if is_success_status(status) else 'NO'}**",
        "",
        "## Project",
        "",
        f"- `baseline.tree_hash`: `{evidence['baseline'].get('tree_hash')}`",
        f"- `candidate.tree_hash`: `{evidence['candidate'].get('tree_hash') if evidence['candidate'] else None}`",
        f"- `guard.frozen`: `{evidence['guard'].get('frozen')}`",
        f"- `guard.valid`: `{evidence['guard'].get('valid')}`",
        f"- `changed_files`: `{_text(evidence.get('changed_files', []))}`",
        "",
        f"## {labels['cases']}",
        "",
        f"`planned={evidence['cases']['planned']}`, `baseline_executed={evidence['cases']['baseline_executed']}`, `candidate_executed={evidence['cases']['candidate_executed']}`",
        "",
        "| case_id | status | baseline attempts | candidate attempts | differences |",
        "|---|---|---|---|---|",
    ]
    for comparison in evidence["comparisons"]:
        lines.append(
            f"| {_cell(comparison['case_id'])} | {comparison['status']} | "
            f"{_cell(comparison['attempts']['baseline'])} | {_cell(comparison['attempts']['candidate'])} | "
            f"{len(comparison['differences'])} |"
        )
    if not evidence["comparisons"]:
        lines.append(f"| {labels['none']} | INCONCLUSIVE | [] | [] | 0 |")

    lines.extend(["", f"## {labels['differences']}", ""])
    differences = [
        (comparison["case_id"], difference)
        for comparison in evidence["comparisons"]
        for difference in comparison["differences"]
    ]
    if differences:
        lines.extend(["| case_id | path | before | after | intentional_change_id |", "|---|---|---|---|---|"])
        for case_id, difference in differences:
            lines.append(
                f"| {_cell(case_id)} | `{_cell(difference['path'])}` | `{_cell(difference['before'])}` | "
                f"`{_cell(difference['after'])}` | {_cell(difference.get('intentional_change_id', ''))} |"
            )
    else:
        lines.append(labels["none"])

    lines.extend([
        "",
        f"## {labels['commands']}",
        "",
        "| id | purpose | side | argv | exit_code | timed_out | log |",
        "|---|---|---|---|---|---|---|",
    ])
    for command in evidence["commands"]:
        lines.append(
            f"| {_cell(command['id'])} | {_cell(command['purpose'])} | {_cell(command.get('side'))} | "
            f"`{_cell(command['argv'])}` | {command['exit_code']} | {command['timed_out']} | {_cell(command['log'])} |"
        )
    lines.extend(["", f"## {labels['existing']}", "", _text(evidence["existing_tests"])])

    lines.extend(["", f"## {labels['falsification']}", ""])
    controls = evidence["falsification"].get("controls", [])
    if controls:
        lines.extend(["| control_id | status | detected | description |", "|---|---|---|---|"])
        for control in controls:
            lines.append(
                f"| {_cell(control.get('control_id'))} | {_cell(control.get('status'))} | "
                f"{_cell(control.get('detected'))} | {_cell(control.get('description'))} |"
            )
    else:
        lines.append(labels["none"])

    lines.extend(["", f"## {labels['approvals']}", ""])
    _list(lines, evidence["approvals"], labels["none"])
    lines.extend(["", f"## {labels['intentional']}", ""])
    _list(lines, evidence["intentional_changes"], labels["none"])
    lines.extend(["", f"## {labels['limitations']}", ""])
    _list(lines, evidence["limitations"], labels["none"])
    lines.extend(["", f"## {labels['risks']}", ""])
    _list(lines, evidence["residual_risks"], labels["none"])

    lines.extend(["", f"## {labels['artifacts']}", "", "| path | required | sha256 |", "|---|---|---|"])
    for artifact in evidence["artifacts"]:
        digest = "see report.json" if artifact["path"] == "report.md" else artifact["sha256"]
        lines.append(f"| {_cell(artifact['path'])} | {artifact['required']} | `{digest}` |")
    return "\n".join(lines) + "\n"


def sanitize_log(text: str, replacements: dict[str, str]) -> str:
    sanitized = text
    for source, target in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
        if not source:
            continue
        sanitized = sanitized.replace(source, target)
        sanitized = sanitized.replace(source.replace("\\", "\\\\"), target)
        sanitized = sanitized.replace(source.replace("\\", "/"), target)
    sanitized = re.sub(r"<TEMP>[\\/]lcg-[^\s\"')\]]+", "<TEMP>/<run>", sanitized)
    sanitized = re.sub(r"[A-Za-z]:[\\/]+Program Files[\\/]+nodejs[\\/]+node(?:\.EXE)?", "node", sanitized, flags=re.IGNORECASE)
    return sanitized.replace("file:///", "")


def write_reports(evidence: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    payload = copy.deepcopy(evidence)
    artifacts = [artifact for artifact in payload["artifacts"] if artifact["path"] != "report.md"]
    markdown_artifact = {"path": "report.md", "sha256": "0" * 64, "required": True}
    artifacts.append(markdown_artifact)
    payload["artifacts"] = sorted(artifacts, key=lambda artifact: artifact["path"])

    markdown_path = output / "report.md"
    previous_markdown = markdown_path.read_bytes() if markdown_path.exists() else None
    markdown_path.write_text(render_markdown(payload), encoding="utf-8", newline="\n")
    markdown_artifact["sha256"] = hashlib.sha256(markdown_path.read_bytes()).hexdigest()

    issues = validate_evidence(payload, output)
    if issues:
        if previous_markdown is None:
            markdown_path.unlink(missing_ok=True)
        else:
            markdown_path.write_bytes(previous_markdown)
        raise EvidenceValidationError(issues)

    report_path = output / "report.json"
    temporary = output / ".report.json.tmp"
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temporary.replace(report_path)
    return payload
