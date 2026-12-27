from __future__ import annotations

import unittest

from lcg.canonical import CanonicalizationError, diff_values, dumps, loads, sha256_json
from lcg.comparer import compare_result_sets

from helpers import make_case, make_result, proven_falsification


class CanonicalTests(unittest.TestCase):
    def test_raw_non_finite_json_is_rejected(self):
        for raw in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(raw=raw), self.assertRaises(CanonicalizationError):
                loads(raw)

    def test_raw_negative_zero_is_not_lost(self):
        self.assertEqual(loads("-0"), {"$lcg": "number", "value": "-0"})
        self.assertEqual(loads("-0.0"), {"$lcg": "number", "value": "-0"})

    def test_numeric_equivalence_does_not_merge_boolean(self):
        self.assertEqual(diff_values(1, 1.0), [])
        self.assertEqual(len(diff_values(True, 1)), 1)

    def test_escaped_reserved_key_is_deterministic(self):
        value = {"$lcg": "object", "entries": [["$lcg", "literal"], ["z", 1]]}
        self.assertEqual(loads(dumps(value)), value)
        self.assertEqual(sha256_json(value), sha256_json(loads(dumps(value))))


class ComparerTests(unittest.TestCase):
    def compare(self, baseline, candidate, **kwargs):
        case = make_case()
        options = {"falsification": proven_falsification(), "guard_valid": True}
        options.update(kwargs)
        return compare_result_sets([case], baseline, candidate, **options)

    def test_object_key_and_record_order_do_not_change_diff(self):
        first = make_case("case/a")
        second = make_case("case/b")
        baseline = [
            make_result(second, "baseline", {"a": 1, "b": [1, 2]}),
            make_result(first, "baseline", {"x": 1, "y": 2}),
        ]
        candidate = [
            make_result(first, "candidate", {"y": 2, "x": 1}),
            make_result(second, "candidate", {"b": [1, 2], "a": 1}),
        ]
        result = compare_result_sets(
            [second, first], baseline, list(reversed(candidate)),
            falsification=proven_falsification(), guard_valid=True,
        )
        self.assertEqual(result["status"], "OBSERVED_EQUIVALENT")
        self.assertEqual([item["case_id"] for item in result["comparisons"]], ["case/a", "case/b"])
        self.assertTrue(all(not item["differences"] for item in result["comparisons"]))

    def test_array_order_is_significant(self):
        case = make_case()
        result = self.compare(
            [make_result(case, "baseline", [1, 2])],
            [make_result(case, "candidate", [2, 1])],
        )
        self.assertEqual(result["status"], "REGRESSION_DETECTED")
        paths = {item["path"] for item in result["comparisons"][0]["differences"]}
        self.assertIn("/outcome/value/0", paths)
        self.assertIn("/outcome/value/1", paths)

    def test_special_values_survive_and_differ_from_null(self):
        special_values = {
            "undefined": {"$lcg": "undefined"},
            "NaN": {"$lcg": "number", "value": "NaN"},
            "Infinity": {"$lcg": "number", "value": "Infinity"},
            "-Infinity": {"$lcg": "number", "value": "-Infinity"},
            "-0": {"$lcg": "number", "value": "-0"},
            "bigint": {"$lcg": "bigint", "value": "12345678901234567890"},
            "Date": {"$lcg": "date", "value": "2025-01-01T00:00:00.000Z"},
            "Error": {
                "$lcg": "error", "name": "TypeError", "message": "bad", "code": "E_BAD",
                "properties": {"retryable": False}, "cause": None,
            },
            "circular": {"$lcg": "circular", "path": ""},
        }
        case = make_case()
        for name, value in special_values.items():
            with self.subTest(name=name, candidate="same"):
                result = self.compare(
                    [make_result(case, "baseline", value)],
                    [make_result(case, "candidate", value)],
                )
                self.assertEqual(result["status"], "OBSERVED_EQUIVALENT")
            with self.subTest(name=name, candidate="null"):
                result = self.compare(
                    [make_result(case, "baseline", value)],
                    [make_result(case, "candidate", None)],
                )
                self.assertEqual(result["status"], "REGRESSION_DETECTED")
                self.assertNotEqual(result["comparisons"][0]["differences"][0]["before"], None)

    def test_missing_candidate_and_zero_cases_are_not_success(self):
        case = make_case()
        missing = self.compare([make_result(case, "baseline", 1)], [])
        self.assertEqual(missing["status"], "INCONCLUSIVE")
        empty = compare_result_sets([], [], [], falsification=proven_falsification(), guard_valid=True)
        self.assertEqual(empty["status"], "INCONCLUSIVE")

    def test_explicit_guard_only_stop_is_not_run(self):
        case = make_case()
        result = self.compare([make_result(case, "baseline", 1)], [], not_run=True)
        self.assertEqual(result["status"], "NOT_RUN")

    def test_not_run_does_not_hide_failed_baseline(self):
        case = make_case()
        result = self.compare(
            [make_result(case, "baseline", status="TIMEOUT")], [], not_run=True
        )
        self.assertEqual(result["status"], "INCONCLUSIVE")

    def test_missing_falsification_or_unverified_guard_is_inconclusive(self):
        case = make_case()
        baseline = [make_result(case, "baseline", 1)]
        candidate = [make_result(case, "candidate", 1)]
        self.assertEqual(self.compare(baseline, candidate, falsification=None)["status"], "INCONCLUSIVE")
        self.assertEqual(self.compare(baseline, candidate, guard_valid=None)["status"], "INCONCLUSIVE")
        self.assertEqual(self.compare(baseline, candidate, guard_valid=False)["status"], "INCONCLUSIVE")
        self.assertEqual(
            self.compare(baseline, candidate, guard_valid=False, guard_invalidated=True)["status"],
            "GUARD_UNPROVEN",
        )

    def test_missed_falsification_makes_guard_unproven(self):
        case = make_case()
        falsification = proven_falsification()
        falsification["controls"][0].update(status="MISSED", detected=False)
        result = self.compare(
            [make_result(case, "baseline", 1)], [make_result(case, "candidate", 1)],
            falsification=falsification,
        )
        self.assertEqual(result["status"], "GUARD_UNPROVEN")

    def test_regression_has_priority_over_missed_falsification(self):
        case = make_case()
        falsification = proven_falsification()
        falsification["controls"][0].update(status="MISSED", detected=False)
        result = self.compare(
            [make_result(case, "baseline", 1)], [make_result(case, "candidate", 2)],
            falsification=falsification,
        )
        self.assertEqual(result["status"], "REGRESSION_DETECTED")

    def test_intentional_diff_does_not_hide_adjacent_regression(self):
        case = make_case()
        approval = [{
            "id": "intentional-message", "approval_id": "approval-1",
            "case_ids": [case["case_id"]], "paths": ["/outcome/value/message"],
        }]
        intentional = self.compare(
            [make_result(case, "baseline", {"message": "old", "total": 1})],
            [make_result(case, "candidate", {"message": "new", "total": 1})],
            intentional_changes=approval,
        )
        self.assertEqual(intentional["status"], "INTENTIONAL_DIFF")
        adjacent = self.compare(
            [make_result(case, "baseline", {"message": "old", "total": 1})],
            [make_result(case, "candidate", {"message": "new", "total": 2})],
            intentional_changes=approval,
        )
        self.assertEqual(adjacent["status"], "REGRESSION_DETECTED")

    def test_unstable_retry_remains_inconclusive(self):
        case = make_case()
        result = self.compare(
            [make_result(case, "baseline", 1)],
            [make_result(case, "candidate", 1), make_result(case, "candidate", 2, attempt=2)],
        )
        self.assertEqual(result["status"], "INCONCLUSIVE")
        self.assertEqual(result["cases"]["unstable"], [case["case_id"]])
        self.assertEqual(result["comparisons"][0]["attempts"]["candidate"], [1, 2])

    def test_case_hash_mismatch_is_not_a_behavior_regression(self):
        case = make_case()
        baseline = make_result(case, "baseline", 1)
        candidate = make_result(case, "candidate", 2)
        candidate["case_sha256"] = "0" * 64
        result = self.compare([baseline], [candidate])
        self.assertEqual(result["status"], "INCONCLUSIVE")

    def test_failed_attempt_cannot_be_hidden_by_successful_retry(self):
        case = make_case()
        result = self.compare(
            [make_result(case, "baseline", 1)],
            [make_result(case, "candidate", 1), make_result(case, "candidate", status="TIMEOUT", attempt=2)],
        )
        self.assertEqual(result["status"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
