import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from original_research import analyze, read_inputs, run


class OriginalResearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.study = self.root / "study.json"
        self.data = self.root / "data.csv"
        self.output = self.root / "output"
        self.manifest = {
            "title": "A controlled example",
            "question": "Does the response differ between groups?",
            "background": "The underlying response is measured at the endpoint.",
            "outcome": "Response",
            "unit": "g",
            "id_column": "id",
            "group_column": "group",
            "value_column": "value",
            "control": "control",
            "source": "Supplied test fixture",
            "design": "One endpoint per independent experimental unit.",
            "limitations": "Small samples limit precision.",
            "assume_independent": True,
        }
        self.study.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.data.write_text("id,group,value\n1,control,1\n2,control,2\n3,control,3\n4,treatment,4\n5,treatment,5\n6,treatment,6\n", encoding="utf-8")

    def test_anova_uses_each_independent_unit_once(self):
        study, groups = read_inputs(self.study.read_bytes(), self.data.read_bytes())
        results = analyze(study, groups)
        self.assertEqual([group["mean"] for group in results["groups"]], [2.0, 5.0])
        self.assertEqual(results["anova"]["df_between"], 1)
        self.assertEqual(results["anova"]["df_within"], 4)
        self.assertAlmostEqual(results["anova"]["f"], 13.5)
        self.assertAlmostEqual(results["anova"]["eta_squared"], 27 / 35)

    def test_duplicate_experimental_unit_is_rejected(self):
        content = self.data.read_bytes().replace(b"6,treatment,6", b"1,treatment,6")
        with self.assertRaisesRegex(ValueError, "duplicate experimental unit"):
            read_inputs(self.study.read_bytes(), content)

    def test_missing_independence_declaration_is_rejected(self):
        del self.manifest["assume_independent"]
        with self.assertRaisesRegex(ValueError, "assume_independent"):
            read_inputs(json.dumps(self.manifest).encode(), self.data.read_bytes())

    def test_cache_is_reused_and_damaged_output_is_rejected(self):
        def export(stage, study, groups, results):
            for name in ("article.pdf", "overleaf.zip", "figure.pdf"):
                (stage / name).write_text(name, encoding="utf-8")

        with patch("original_research.export", side_effect=export) as mocked:
            self.assertFalse(run(self.study, self.data, self.output))
            self.assertTrue(run(self.study, self.data, self.output))
            mocked.assert_called_once()
            (self.output / "article.pdf").write_text("modified", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "output directory"):
                run(self.study, self.data, self.output)
