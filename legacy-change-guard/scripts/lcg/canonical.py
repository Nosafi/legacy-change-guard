"""Canonical JSON handling and deterministic structural diffs."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any


class CanonicalizationError(ValueError):
    pass


_SIMPLE_TAGS = {"undefined", "hole"}
_VALUE_TAGS = {"number", "bigint", "date", "decimal", "datetime", "time"}
_ALLOWED_TAGS = _SIMPLE_TAGS | _VALUE_TAGS | {"circular", "error", "bytes", "object", "class_instance", "tuple", "set", "mapping"}
_BIGINT = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")
_MISSING = object()


def _reject_constant(value: str) -> None:
    raise CanonicalizationError(f"non-standard JSON number {value!r}; use an $lcg number tag")


def _parse_int(raw: str) -> Any:
    if raw == "-0":
        return {"$lcg": "number", "value": "-0"}
    return int(raw)


def _parse_float(raw: str) -> Any:
    value = float(raw)
    if not math.isfinite(value):
        raise CanonicalizationError(f"non-finite JSON number {raw!r}; use an $lcg number tag")
    if value == 0 and math.copysign(1, value) < 0:
        return {"$lcg": "number", "value": "-0"}
    return value


def _normalize_number(value: float) -> Any:
    if not math.isfinite(value):
        raise CanonicalizationError("non-finite floats require an $lcg number tag")
    if value == 0 and math.copysign(1, value) < 0:
        return {"$lcg": "number", "value": "-0"}
    if value.is_integer():
        return int(value)
    return value


def _validate_tag(value: dict[str, Any]) -> None:
    tag = value.get("$lcg")
    if tag not in _ALLOWED_TAGS:
        raise CanonicalizationError(f"unknown $lcg tag {tag!r}")
    if tag in _SIMPLE_TAGS and set(value) != {"$lcg"}:
        raise CanonicalizationError(f"{tag} tag has unexpected fields")
    if tag in _VALUE_TAGS:
        if set(value) != {"$lcg", "value"} or not isinstance(value.get("value"), str):
            raise CanonicalizationError(f"{tag} tag requires only a string value")
        if tag == "number" and value["value"] not in {"NaN", "Infinity", "-Infinity", "-0"}:
            raise CanonicalizationError("invalid tagged number")
        if tag == "bigint" and not _BIGINT.fullmatch(value["value"]):
            raise CanonicalizationError("invalid tagged bigint")
    elif tag == "circular":
        if set(value) != {"$lcg", "path"} or not isinstance(value.get("path"), str):
            raise CanonicalizationError("circular tag requires only a string path")
    elif tag == "bytes":
        if set(value) != {"$lcg", "encoding", "value"} or value.get("encoding") != "base64":
            raise CanonicalizationError("bytes tag requires base64 encoding and value")
        try:
            base64.b64decode(value["value"], validate=True)
        except Exception as exc:
            raise CanonicalizationError("invalid base64 bytes") from exc
    elif tag == "error":
        required = {"$lcg", "name", "message", "code", "properties", "cause"}
        if set(value) != required or not isinstance(value["name"], str) or not isinstance(value["message"], str):
            raise CanonicalizationError("invalid error tag fields")
        if not isinstance(value["properties"], dict):
            raise CanonicalizationError("error properties must be an object")
    elif tag in {"tuple", "set"}:
        if set(value) != {"$lcg", "items"} or not isinstance(value.get("items"), list):
            raise CanonicalizationError(f"{tag} tag requires an items array")
    elif tag == "mapping":
        entries = value.get("entries")
        if set(value) != {"$lcg", "entries"} or not isinstance(entries, list):
            raise CanonicalizationError("mapping tag requires entries")
        if any(not isinstance(entry, list) or len(entry) != 2 for entry in entries):
            raise CanonicalizationError("mapping entries must be [key, value] pairs")
    elif tag == "class_instance":
        if set(value) != {"$lcg", "name", "properties"} or not isinstance(value.get("properties"), dict):
            raise CanonicalizationError("class_instance tag requires name and properties")
        if value.get("name") is not None and not isinstance(value.get("name"), str):
            raise CanonicalizationError("class_instance name must be a string or null")
    elif tag == "object":
        entries = value.get("entries")
        if set(value) != {"$lcg", "entries"} or not isinstance(entries, list):
            raise CanonicalizationError("object tag requires entries")
        keys = []
        for entry in entries:
            if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str):
                raise CanonicalizationError("object entries must be [string, value] pairs")
            keys.append(entry[0])
        if len(keys) != len(set(keys)):
            raise CanonicalizationError("duplicate escaped object key")


def normalize(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return _normalize_number(value)
    if isinstance(value, list):
        return [normalize(item) for item in value]
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise CanonicalizationError("JSON object keys must be strings")
        if "$lcg" in value:
            _validate_tag(value)
        return {key: normalize(value[key]) for key in sorted(value)}
    raise CanonicalizationError(f"unsupported Python value {type(value).__name__}")


def loads(text: str) -> Any:
    try:
        value = json.loads(text, parse_int=_parse_int, parse_float=_parse_float, parse_constant=_reject_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise CanonicalizationError(str(exc)) from exc
    return normalize(value)


def dumps(value: Any) -> str:
    return json.dumps(normalize(value), ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(dumps(value).encode("utf-8")).hexdigest()


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    records = []
    source = Path(path)
    with source.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = loads(line)
            except CanonicalizationError as exc:
                raise CanonicalizationError(f"{source}:{line_number}: {exc}") from exc
            if not isinstance(record, dict):
                raise CanonicalizationError(f"{source}:{line_number}: JSONL record must be an object")
            records.append(record)
    return records


def write_jsonl(path: str | Path, records: list[dict[str, Any]]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(dumps(record) + "\n" for record in records)
    target.write_text(content, encoding="utf-8", newline="\n")


def _pointer_token(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _difference(path: str, before: Any, after: Any) -> dict[str, Any]:
    return {
        "path": path,
        "before": None if before is _MISSING else before,
        "after": None if after is _MISSING else after,
        "before_present": before is not _MISSING,
        "after_present": after is not _MISSING,
    }


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def diff_values(before: Any, after: Any, path: str = "") -> list[dict[str, Any]]:
    if _is_number(before) and _is_number(after):
        return [] if before == after else [_difference(path, before, after)]
    if type(before) is not type(after):
        return [_difference(path, before, after)]
    if isinstance(before, dict):
        differences = []
        for key in sorted(set(before) | set(after)):
            child = f"{path}/{_pointer_token(key)}"
            if key not in before:
                differences.append(_difference(child, _MISSING, after[key]))
            elif key not in after:
                differences.append(_difference(child, before[key], _MISSING))
            else:
                differences.extend(diff_values(before[key], after[key], child))
        return differences
    if isinstance(before, list):
        differences = []
        for index in range(max(len(before), len(after))):
            child = f"{path}/{index}"
            if index >= len(before):
                differences.append(_difference(child, _MISSING, after[index]))
            elif index >= len(after):
                differences.append(_difference(child, before[index], _MISSING))
            else:
                differences.extend(diff_values(before[index], after[index], child))
        return differences
    return [] if before == after else [_difference(path, before, after)]
