import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import fitz

from offline_regression import compare_scores, inspect_pdf


class OfflineRegressionTests(unittest.TestCase):
    def test_scores_cli_retains_decimal_precision_of_json_numbers(self):
        script = Path(__file__).resolve().parents[1] / "offline_regression.py"
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / name for name in ("expected.json", "reported.json")]
            for path, value in zip(paths, ("1.0000000000000001", "1.0000000000000000")):
                path.write_text(
                    '[{"source":"source","state":"state","metric":"metric",'
                    '"unit":"unit","window":"window","value":' + value + '}]',
                    encoding="utf-8",
                )
            check = subprocess.run(
                [sys.executable, script, "scores", *paths], capture_output=True, text=True,
            )
            self.assertEqual(check.returncode, 1, check.stdout)
            self.assertIn("Score mismatch:", check.stdout)

    def test_first_page_and_figure_font_distinguish_both_regressions(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)

            def pdf(name, text, y, font):
                path = root / name
                with fitz.open() as doc:
                    doc.new_page().insert_text((50, y), text, fontname=font)
                    doc.save(path)
                return path

            good = pdf("good.pdf", "Abstract", 100, "tiro")
            blank = pdf("blank.pdf", "Abstract", 170, "tiro")
            serif = pdf("serif.pdf", "time", 50, "tiro")
            mixed = pdf("mixed.pdf", "time", 50, "helv")
            check = lambda doc, fig: inspect_pdf(doc, [fig], "Abstract", 130, ["Times-Roman"])
            self.assertEqual(check(good, serif), [])
            self.assertEqual(len(check(blank, serif)), 1)
            self.assertEqual(len(check(good, mixed)), 1)
            self.assertEqual(len(check(blank, mixed)), 2)
            self.assertTrue(inspect_pdf(good, [serif], "Missing", 130, ["Times-Roman"]))

    def test_values_must_match_metric_and_forecast_window(self):
        source = "10.1002/bit.28670, Table 4"
        expected = [
            {"source": source, "state": "biomass", "metric": "NRMSE", "unit": "%",
             "window": "mechanistic forecast after 35% normalized process time", "value": "18"},
            {"source": source, "state": "biomass", "metric": "NRMSE", "unit": "%",
             "window": "mechanistic forecast after glucose depletion", "value": "26"},
        ]
        correct = [{**row, "value": float(row["value"])} for row in reversed(expected)]
        self.assertEqual(compare_scores(expected, correct), [])
        swapped = [{**expected[0], "value": "26"}, {**expected[1], "value": "18"}]
        self.assertEqual(len(compare_scores(expected, swapped)), 2)
        self.assertTrue(compare_scores(expected, [expected[0], expected[0]]))
        self.assertTrue(compare_scores(expected, [{**expected[0], "metric": "MSE"}, expected[1]]))
