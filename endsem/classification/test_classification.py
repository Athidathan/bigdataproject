"""Run classification with the shared, typed chronological fixture."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from endsem.classification import run
from endsem.contracts import SCHEMAS, fixture_rows
from endsem.runtime import save, session


class ClassificationFixture(unittest.TestCase):
    def test_chronological_baselines_and_model_selection(self):
        spark = session()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                rows = fixture_rows()["job_examples"]
                save(spark.createDataFrame(rows, SCHEMAS["job_examples"]), root / "job_examples")
                result = run(spark, root, root / "out")
                self.assertEqual(result["selected_mlp"], "MLP [8]")
                self.assertEqual(result["test"]["Majority"]["metrics"]["confusion_matrix"], [[12, 0], [6, 0]])
                self.assertEqual(result["test"]["MLP [8]"]["metrics"]["macro_f1"], 1)
                self.assertEqual(result["test"]["MLP [8]"]["by_user"]["unseen"]["rows"], 0)
                self.assertEqual(result["examples"]["first_correct_positive"]["collection_id"], 72)
                self.assertIsNone(result["examples"]["first_misclassified"])
                self.assertEqual(result["one_feature_sensitivity"][0]["feature"], "priority")
                self.assertEqual(json.loads((root / "out" / "summary.json").read_text())["splits"]["test"]["rows"], 18)
                self.assertIn("Model inputs at submission", (root / "out" / "executed_output.html").read_text(encoding="utf-8"))
                with (root / "out" / "test_predictions.csv").open(newline="") as stream:
                    predictions = list(csv.DictReader(stream))
                self.assertEqual(len(predictions), 18 * 4)
                self.assertEqual(predictions[-1]["collection_id"], "89")
        finally:
            spark.stop()


if __name__ == "__main__":
    unittest.main()
