import runpy
import unittest
from pathlib import Path

check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "evidence_matrix_check.py"))["check"]
BASE = dict(study="A", source="study-A", locator="Table 1", task="prediction",
            cohort="shared", role="test", holdout="4", count_unit="per_split",
            scale="lab", estimation="filter", execution="unknown", timing="unknown",
            endpoint="RMSE (g/L)", notes="10 overlapping splits")


class EvidenceMatrix(unittest.TestCase):
    def test_reuse(self):
        a = dict(BASE, role="adaptation", holdout="outside_scope", count_unit="outside_scope")
        result = check([a, BASE])
        self.assertEqual((result["studies"], result["evaluations"]), (1, 2))
        self.assertNotIn("runs", result)

    def test_reject(self):
        for changes in [dict(role="fit"), dict(role="adaptation"), dict(locator=""),
                        dict(holdout="0"), dict(role="control", holdout="unknown", count_unit="unknown"),
                        dict(role="simulation", holdout="unknown", count_unit="unknown", execution="yes")]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check([dict(BASE, **changes)])
        with self.assertRaises(ValueError):
            check([BASE, BASE])

    def test_control(self):
        for timing in ["within_run", "between_runs"]:
            row = dict(BASE, role="control", execution="yes", timing=timing,
                       holdout="outside_scope", count_unit="outside_scope")
            self.assertEqual(check([row])["evaluations"], 1)
        self.assertEqual(check([dict(row, role="simulation", execution="no",
                                     timing="outside_scope")])["studies"], 1)
