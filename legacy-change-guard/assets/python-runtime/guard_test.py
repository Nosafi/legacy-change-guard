from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


RUN_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = Path(os.environ["LCG_PROJECT_ROOT"]).resolve()
SIDE = os.environ["LCG_SIDE"]
ATTEMPT = int(os.environ.get("LCG_ATTEMPT", "1"))
RUN_ID = os.environ["LCG_RUN_ID"]
RESULTS_PATH = Path(os.environ["LCG_RESULTS_PATH"])
CASES = [json.loads(line) for line in (RUN_DIR / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
MANIFEST = json.loads((RUN_DIR / "guard" / "manifest.json").read_text(encoding="utf-8"))
EXPECTED_PATH = RUN_DIR / "expected.results.jsonl"
EXPECTED = [json.loads(line) for line in EXPECTED_PATH.read_text(encoding="utf-8").splitlines() if line.strip()] if EXPECTED_PATH.is_file() else []
RECORDS = []


def environment_for(case):
    return {
        "runtime": "python", "runtime_version": sys.version.split()[0], "platform": sys.platform,
        "timezone": case["controls"]["timezone"], "locale": case["controls"]["locale"],
        "random_seed": case["controls"].get("random_seed"), "fake_time": case["controls"].get("fake_time"),
        "harness_version": "1.0",
    }


def failed_record(case, status, message, started, duration):
    return {
        "schema_version": "1.0", "run_id": RUN_ID, "case_id": case["case_id"],
        "case_sha256": MANIFEST["case_sha256"][case["case_id"]], "side": SIDE,
        "attempt": ATTEMPT, "sequence": 0,
        "execution": {"status": status, "started_at": started, "duration_ms": duration, "exit_code": None if status == "TIMEOUT" else 1, "timed_out": status == "TIMEOUT"},
        "observation": None,
        "environment": environment_for(case),
        "error": {"$lcg": "error", "name": "TimeoutError" if status == "TIMEOUT" else "RuntimeError", "message": message, "code": "LCG_CASE_TIMEOUT" if status == "TIMEOUT" else "LCG_RUNNER_NO_RESULT", "properties": {}, "cause": None},
    }


def execute_case(case):
    work = Path(tempfile.mkdtemp(prefix="lcg-python-case-"))
    case_root = work / "project"
    shutil.copytree(PROJECT_ROOT, case_root, ignore=shutil.ignore_patterns(".git", ".legacy-change-guard", "__pycache__", "node_modules"))
    case_path = work / "case.json"
    result_path = work / "result.json"
    case_path.write_text(json.dumps(case), encoding="utf-8")
    started = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    clock = time.monotonic()
    environment = os.environ.copy()
    environment.update({
        "LCG_CASE_FILE": str(case_path), "LCG_CASE_RESULT_PATH": str(result_path),
        "LCG_CASE_SHA256": MANIFEST["case_sha256"][case["case_id"]],
        "LCG_RUN_ID": RUN_ID, "LCG_SIDE": SIDE, "LCG_ATTEMPT": str(ATTEMPT),
        "TZ": case["controls"]["timezone"],
    })
    process = subprocess.Popen(
        [sys.executable, str(RUN_DIR / "guard" / "case_runner.py")],
        cwd=case_root, env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=os.name != "nt", creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    try:
        stdout, stderr = process.communicate(timeout=(case["controls"]["timeout_ms"] + 1000) / 1000)
        timed_out = False
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            os.killpg(process.pid, 9)
        stdout, stderr = process.communicate()
        timed_out = True
    duration = round((time.monotonic() - clock) * 1000, 3)
    if stdout or stderr:
        print(f"runner stdout: {stdout}\nrunner stderr: {stderr}")
    if timed_out:
        return failed_record(case, "TIMEOUT", f"Case exceeded {case['controls']['timeout_ms']} ms", started, duration)
    if not result_path.is_file():
        return failed_record(case, "FAILED", f"Case runner produced no result (exit {process.returncode})", started, duration)
    record = json.loads(result_path.read_text(encoding="utf-8"))
    shutil.rmtree(work, ignore_errors=True)
    return record


def canonical_observation(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


class GuardTest(unittest.TestCase):
    def test_planned_cases(self):
        self.assertGreater(len(CASES), 0, "zero planned cases cannot be a successful guard")

    @classmethod
    def tearDownClass(cls):
        summary = {
            "schema_version": "1.0", "run_id": RUN_ID, "side": SIDE, "attempt": ATTEMPT,
            "planned_cases": len(CASES), "actual_cases": len(RECORDS),
            "completed_cases": sum(record["execution"]["status"] == "COMPLETED" for record in RECORDS),
            "failed_cases": sum(record["execution"]["status"] == "FAILED" for record in RECORDS),
            "timeout_cases": sum(record["execution"]["status"] == "TIMEOUT" for record in RECORDS),
        }
        stem = os.environ.get("LCG_ARTIFACT_STEM", SIDE)
        (RUN_DIR / f"{stem}.summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def add_case_test(case):
    def test(self):
        record = execute_case(case)
        RECORDS.append(record)
        with RESULTS_PATH.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.assertEqual(record["execution"]["status"], "COMPLETED", (record.get("error") or {}).get("message"))
        if EXPECTED:
            matching = [item for item in EXPECTED if item["case_id"] == case["case_id"] and item["attempt"] == ATTEMPT and item["sequence"] == 0 and item["execution"]["status"] == "COMPLETED"]
            self.assertEqual(len(matching), 1, f"Expected baseline observation missing for {case['case_id']}")
            self.assertEqual(canonical_observation(record["observation"]), canonical_observation(matching[0]["observation"]), f"Observed behavior differs for {case['case_id']}")
    name = "test_" + hashlib.sha256(case["case_id"].encode("utf-8")).hexdigest()[:16]
    setattr(GuardTest, name, test)


for CASE in CASES:
    add_case_test(CASE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
