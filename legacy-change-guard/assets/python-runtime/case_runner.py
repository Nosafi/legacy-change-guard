from __future__ import annotations

import asyncio
import base64
import contextlib
import dataclasses
import datetime as dt
import decimal
import hashlib
import importlib.util
import inspect
import io
import json
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit, parse_qsl
import urllib.request


class UnsupportedValueError(ValueError):
    pass


def pointer(value: str) -> str:
    return str(value).replace("~", "~0").replace("/", "~1")


def normalize(value: Any, ancestors=None, path=""):
    ancestors = ancestors or {}
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int):
        if abs(value) > 9007199254740991:
            return {"$lcg": "bigint", "value": str(value)}
        return value
    if isinstance(value, float):
        if value != value:
            return {"$lcg": "number", "value": "NaN"}
        if value == float("inf"):
            return {"$lcg": "number", "value": "Infinity"}
        if value == float("-inf"):
            return {"$lcg": "number", "value": "-Infinity"}
        if value == 0 and str(value).startswith("-"):
            return {"$lcg": "number", "value": "-0"}
        return int(value) if value.is_integer() else value
    if isinstance(value, decimal.Decimal):
        return {"$lcg": "decimal", "value": str(value)}
    if isinstance(value, dt.datetime):
        return {"$lcg": "datetime", "value": value.isoformat()}
    if isinstance(value, dt.date):
        return {"$lcg": "date", "value": value.isoformat()}
    if isinstance(value, dt.time):
        return {"$lcg": "time", "value": value.isoformat()}
    if isinstance(value, (bytes, bytearray)):
        return {"$lcg": "bytes", "encoding": "base64", "value": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, BaseException):
        return {
            "$lcg": "error",
            "name": type(value).__name__,
            "message": str(value).replace(str(Path.cwd()), "<PROJECT>"),
            "code": normalize(getattr(value, "code", getattr(value.__cause__ or value.__context__, "code", None)), ancestors, f"{path}/code"),
            "properties": normalize(getattr(value, "details", {}), ancestors, f"{path}/properties"),
            "cause": normalize(value.__cause__ or value.__context__, ancestors, f"{path}/cause") if value.__cause__ or value.__context__ else None,
        }
    if id(value) in ancestors:
        return {"$lcg": "circular", "path": ancestors[id(value)]}
    next_ancestors = {**ancestors, id(value): path}
    if isinstance(value, tuple):
        return {"$lcg": "tuple", "items": [normalize(item, next_ancestors, f"{path}/{index}") for index, item in enumerate(value)]}
    if isinstance(value, (set, frozenset)):
        items = [normalize(item, next_ancestors, f"{path}/{index}") for index, item in enumerate(value)]
        items.sort(key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return {"$lcg": "set", "items": items}
    if isinstance(value, list):
        return [normalize(item, next_ancestors, f"{path}/{index}") for index, item in enumerate(value)]
    if isinstance(value, dict):
        if all(isinstance(key, str) for key in value):
            return {key: normalize(value[key], next_ancestors, f"{path}/{pointer(key)}") for key in sorted(value)}
        entries = [[normalize(key, next_ancestors, f"{path}/key"), normalize(item, next_ancestors, f"{path}/{pointer(key)}")] for key, item in value.items()]
        entries.sort(key=lambda entry: json.dumps(entry[0], ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return {"$lcg": "mapping", "entries": entries}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        properties = {field.name: normalize(getattr(value, field.name), next_ancestors, f"{path}/properties/{field.name}") for field in dataclasses.fields(value)}
        return {"$lcg": "class_instance", "name": type(value).__name__, "properties": properties}
    if hasattr(value, "__dict__"):
        properties = {key: normalize(item, next_ancestors, f"{path}/properties/{pointer(key)}") for key, item in sorted(vars(value).items())}
        return {"$lcg": "class_instance", "name": type(value).__name__, "properties": properties}
    raise UnsupportedValueError(f"Unsupported observation value: {type(value).__name__}")


def restore(value):
    if isinstance(value, list):
        return [restore(item) for item in value]
    if not isinstance(value, dict):
        return value
    if "$lcg" not in value:
        return {key: restore(item) for key, item in value.items()}
    tag = value["$lcg"]
    if tag == "undefined":
        return None
    if tag == "number":
        return {"NaN": float("nan"), "Infinity": float("inf"), "-Infinity": float("-inf"), "-0": -0.0}[value["value"]]
    if tag == "bigint":
        return int(value["value"])
    if tag == "decimal":
        return decimal.Decimal(value["value"])
    if tag == "datetime":
        return dt.datetime.fromisoformat(value["value"])
    if tag == "date":
        return dt.date.fromisoformat(value["value"])
    if tag == "time":
        return dt.time.fromisoformat(value["value"])
    if tag == "bytes":
        return base64.b64decode(value["value"])
    if tag == "tuple":
        return tuple(restore(item) for item in value["items"])
    if tag == "set":
        return set(restore(item) for item in value["items"])
    if tag == "mapping":
        return {restore(key): restore(item) for key, item in value["entries"]}
    if tag == "object":
        return {key: restore(item) for key, item in value["entries"]}
    raise UnsupportedValueError(f"Unsupported input tag: {tag}")


def snapshot_files(root: Path):
    result = {}
    for directory, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in {".git", ".legacy-change-guard", "node_modules", "__pycache__"}]
        for filename in filenames:
            path = Path(directory) / filename
            result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def capture_files(root: Path, paths):
    result = []
    for name in paths:
        pure = PurePosixPath(name)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"Output file escapes sandbox: {name}")
        path = root / pure
        if not path.is_file():
            result.append({"path": name, "encoding": None, "content": None, "sha256": None, "missing": True})
            continue
        content = path.read_bytes()
        try:
            text = content.decode("utf-8")
            encoding = "utf8"
            output = text
        except UnicodeDecodeError:
            encoding = "base64"
            output = base64.b64encode(content).decode("ascii")
        result.append({"path": name, "encoding": encoding, "content": output, "sha256": hashlib.sha256(content).hexdigest(), "missing": False})
    return sorted(result, key=lambda item: item["path"])


def safe_entry(root: Path, name: str):
    pure = PurePosixPath(name)
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"Unsafe entry: {name}")
    return root / pure


def load_export(root: Path, target):
    module_path = safe_entry(root, target["module"])
    name = f"lcg_target_{hashlib.sha256(str(module_path).encode()).hexdigest()}"
    spec = importlib.util.spec_from_file_location(name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module {target['module']}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    try:
        return getattr(module, target["export"])
    except AttributeError as exc:
        raise ImportError(f"Export {target['export']} is missing") from exc


def invoke(callable_value, args, this=None):
    try:
        returned = callable_value(*args) if this is None else callable_value(this, *args)
        if inspect.isawaitable(returned):
            returned = asyncio.run(returned)
            return {"type": "resolve", "value": normalize(returned)}
        return {"type": "return", "value": normalize(returned)}
    except Exception as exc:
        return {"type": "throw", "value": normalize(exc)}


def execute_module(root: Path, target):
    exported = load_export(root, target)
    kind = target.get("kind", "function")
    args = [restore(item) for item in target.get("args", [])]
    if kind == "function":
        return invoke(exported, args)
    if kind == "constructor":
        try:
            instance = exported(*args)
            return {"type": "return", "value": normalize(instance)}
        except Exception as exc:
            return {"type": "throw", "value": normalize(exc)}
    if kind == "class_method":
        try:
            instance = exported(*[restore(item) for item in target.get("constructor_args", [])])
        except Exception as exc:
            return {"type": "throw", "value": normalize(exc)}
        method = getattr(instance, target["method"], None)
        if not callable(method):
            raise ImportError(f"Method {target['method']} is missing")
        outcome = invoke(method, args)
        outcome["instance"] = normalize(instance)
        return outcome
    raise ValueError(f"Unsupported Python kind: {kind}")


def execute_cli(root: Path, target, controls):
    entry = safe_entry(root, target["entry"])
    cwd = safe_entry(root, target.get("cwd", "."))
    allowed = ["PATH", "SystemRoot", "windir", "ComSpec", "PATHEXT", "TEMP", "TMP", "HOME", "USERPROFILE"]
    environment = {key: os.environ[key] for key in allowed if key in os.environ}
    environment.update({key: str(value) for key, value in target.get("env", {}).items()})
    environment.update({
        "TZ": controls["timezone"], "LCG_FAKE_TIME": controls.get("fake_time") or "",
        "LCG_RANDOM_SEED": str(controls.get("random_seed") or ""),
        "LCG_NETWORK_ROUTES": json.dumps(controls.get("network", {}).get("routes", [])),
        "PYTHONPATH": str(Path(__file__).resolve().parent),
    })
    timeout_ms = controls["timeout_ms"]
    process = subprocess.Popen(
        [sys.executable, str(entry), *target.get("args", [])],
        cwd=cwd,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=os.name != "nt",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    try:
        stdout, stderr = process.communicate(target.get("stdin", ""), timeout=timeout_ms / 1000)
        timed_out = False
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            os.killpg(process.pid, 9)
        stdout, stderr = process.communicate()
        timed_out = True
    if timed_out:
        error = TimeoutError(f"CLI exceeded {timeout_ms} ms")
        error.code = "LCG_CASE_TIMEOUT"
        raise error
    return {"outcome": {"type": "none", "value": None}, "stdout": stdout, "stderr": stderr, "exit_code": process.returncode}


def execute_wsgi(root: Path, target):
    app = load_export(root, target)
    body = target.get("body")
    if body is None:
        raw = b""
    elif isinstance(body, str):
        raw = body.encode("utf-8")
    else:
        raw = json.dumps(body).encode("utf-8")
    parsed = urlsplit(target["path"])
    from wsgiref.util import setup_testing_defaults
    environ = {}
    setup_testing_defaults(environ)
    environ.update({
        "REQUEST_METHOD": target["method"], "PATH_INFO": parsed.path,
        "QUERY_STRING": parsed.query, "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": io.BytesIO(raw),
    })
    for name, value in target.get("headers", {}).items():
        wsgi_name = name.upper().replace("-", "_")
        environ[wsgi_name if wsgi_name in {"CONTENT_TYPE", "CONTENT_LENGTH"} else "HTTP_" + wsgi_name] = value
    captured = {}
    def start_response(status, headers, exc_info=None):
        captured["status"] = status
        captured["headers"] = headers
    try:
        chunks = app(environ, start_response)
        raw_response = b"".join(chunk if isinstance(chunk, bytes) else chunk.encode("utf-8") for chunk in chunks)
        if hasattr(chunks, "close"):
            chunks.close()
        outcome = {"type": "none", "value": None}
    except Exception as exc:
        outcome = {"type": "throw", "value": normalize(exc)}
        raw_response = b""
    status = int(captured.get("status", "500").split(" ", 1)[0])
    headers = captured.get("headers", [])
    selected = {}
    for name in sorted(set(target.get("capture_headers", []))):
        values = [value for header, value in headers if header.lower() == name.lower()]
        selected[name.lower()] = values[0] if len(values) == 1 else values
    content_type = next((value for name, value in headers if name.lower() == "content-type"), "")
    if "json" in content_type.lower():
        response_body = normalize(json.loads(raw_response.decode("utf-8")))
    else:
        try:
            response_body = raw_response.decode("utf-8")
        except UnicodeDecodeError:
            response_body = {"$lcg": "bytes", "encoding": "base64", "value": base64.b64encode(raw_response).decode("ascii")}
    return outcome, {"method": target["method"], "path": target["path"], "status": status, "headers": selected, "body": response_body}


def main():
    definition = json.loads(Path(os.environ["LCG_CASE_FILE"]).read_text(encoding="utf-8"))
    controls = definition["controls"]
    started = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    clock = time.monotonic()
    root = Path.cwd()
    stdout = io.StringIO()
    stderr = io.StringIO()
    record = None
    original_time = time.time
    original_datetime = dt.datetime
    original_date = dt.date
    if controls.get("random_seed") is not None:
        random.seed(controls["random_seed"])
    if controls.get("fake_time"):
        fixed = dt.datetime.fromisoformat(controls["fake_time"].replace("Z", "+00:00")).timestamp()
        time.time = lambda: fixed
        class FakeDateTime(original_datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.fromtimestamp(fixed, tz)
            @classmethod
            def utcnow(cls):
                return cls.fromtimestamp(fixed)
        class FakeDate(original_date):
            @classmethod
            def today(cls):
                return cls.fromtimestamp(fixed)
        dt.datetime = FakeDateTime
        dt.date = FakeDate
    class MockResponse(io.BytesIO):
        def __init__(self, body, status=200, headers=None):
            super().__init__(body)
            self.status = status
            self.headers = headers or {}

        def getcode(self):
            return self.status

        def info(self):
            return self.headers

    original_urlopen = urllib.request.urlopen
    def mocked_urlopen(url, *args, **kwargs):
        target = url.full_url if hasattr(url, "full_url") else str(url)
        for route in controls.get("network", {}).get("routes", []):
            if route.get("url") == target:
                return MockResponse(str(route.get("body", "")).encode("utf-8"), route.get("status", 200), route.get("headers", {}))
        error = OSError("Real network requests are forbidden by legacy-change-guard")
        error.code = "LCG_NETWORK_BLOCKED"
        raise error
    urllib.request.urlopen = mocked_urlopen
    original_connect = socket.socket.connect
    original_getaddrinfo = socket.getaddrinfo
    def guarded_getaddrinfo(host, *args, **kwargs):
        if host in {"127.0.0.1", "::1", "localhost"}:
            return original_getaddrinfo(host, *args, **kwargs)
        error = OSError("External DNS resolution is forbidden by legacy-change-guard")
        error.code = "LCG_NETWORK_BLOCKED"
        raise error
    socket.getaddrinfo = guarded_getaddrinfo
    def guarded_connect(sock, address):
        host = address[0] if isinstance(address, tuple) and address else None
        if host in {"127.0.0.1", "::1", "localhost"}:
            return original_connect(sock, address)
        error = OSError("Real network requests are forbidden by legacy-change-guard")
        error.code = "LCG_NETWORK_BLOCKED"
        raise error
    socket.socket.connect = guarded_connect
    try:
        before = snapshot_files(root)
        http = None
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            if definition["interface"] == "python_module":
                outcome = execute_module(root, definition["target"])
                exit_code = None
            elif definition["interface"] == "cli":
                cli = execute_cli(root, definition["target"], controls)
                outcome, exit_code = cli["outcome"], cli["exit_code"]
                stdout.write(cli["stdout"])
                stderr.write(cli["stderr"])
            elif definition["interface"] == "http":
                target = dict(definition["target"])
                target["capture_headers"] = definition["capture"].get("http_headers", [])
                outcome, http = execute_wsgi(root, target)
                exit_code = None
            else:
                raise ValueError(f"Unsupported Python interface: {definition['interface']}")
        after = snapshot_files(root)
        allowed = set(controls.get("filesystem", {}).get("writes", []))
        unexpected = sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path) and path not in allowed)
        if unexpected:
            error = RuntimeError(f"Undeclared filesystem effects: {', '.join(unexpected)}")
            error.code = "LCG_UNDECLARED_FILE_WRITE"
            raise error
        record = {
            "execution": {"status": "COMPLETED", "started_at": started, "duration_ms": round((time.monotonic() - clock) * 1000, 3), "exit_code": 0, "timed_out": False},
            "observation": {
                "outcome": outcome,
                "stdout": stdout.getvalue().replace(str(root), "<PROJECT>"),
                "stderr": stderr.getvalue().replace(str(root), "<PROJECT>"),
                "exit_code": exit_code,
                "output_files": capture_files(root, definition["capture"].get("output_files", [])),
                "http": http,
                "dom": None,
            },
            "error": None,
        }
    except Exception as exc:
        timed_out = getattr(exc, "code", None) == "LCG_CASE_TIMEOUT"
        record = {
            "execution": {"status": "TIMEOUT" if timed_out else "FAILED", "started_at": started, "duration_ms": round((time.monotonic() - clock) * 1000, 3), "exit_code": None if timed_out else 1, "timed_out": timed_out},
            "observation": None,
            "error": normalize(exc),
        }
    finally:
        time.time = original_time
        dt.datetime = original_datetime
        dt.date = original_date
        socket.socket.connect = original_connect
        socket.getaddrinfo = original_getaddrinfo
        urllib.request.urlopen = original_urlopen
        completed = {
            "schema_version": "1.0", "run_id": os.environ["LCG_RUN_ID"],
            "case_id": definition["case_id"], "case_sha256": os.environ["LCG_CASE_SHA256"],
            "side": os.environ["LCG_SIDE"], "attempt": int(os.environ["LCG_ATTEMPT"]), "sequence": 0,
            **record,
            "environment": {
                "runtime": "python", "runtime_version": sys.version.split()[0], "platform": sys.platform,
                "timezone": controls["timezone"], "locale": controls["locale"],
                "random_seed": controls.get("random_seed"), "fake_time": controls.get("fake_time"),
                "harness_version": "1.0",
            },
        }
        Path(os.environ["LCG_CASE_RESULT_PATH"]).write_text(json.dumps(completed, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return 0 if record["execution"]["status"] == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
