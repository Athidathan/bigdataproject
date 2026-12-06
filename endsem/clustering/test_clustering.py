"""Check exact silhouette and exercise the full comparison on typed task profiles."""

import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np
from sklearn.metrics import silhouette_score

from endsem.clustering import _silhouette, run
from endsem.contracts import SCHEMAS, fixture_rows
from endsem.runtime import save, session


class ClusteringFixture(unittest.TestCase):
    def test_moment_silhouette_matches_pairwise(self):
        x = np.array([[0, 0], [0, 1], [1, 1], [4, 3], [4, 4], [10, 9]])
        labels = np.array([0, 0, 0, 1, 1, 2])
        self.assertAlmostEqual(_silhouette(x, labels), silhouette_score(x, labels, metric="sqeuclidean"))
        self.assertIsNone(_silhouette(x, np.zeros(len(x))))

    def test_chronological_cluster_grid(self):
        spark = session()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture = fixture_rows()
                for name in ("task_profiles", "task_windows"):
                    save(spark.createDataFrame(fixture[name], SCHEMAS[name]), root / name)
                out = root / "out"
                result = run(spark, root, out)
                self.assertEqual(len(result["trials"]), 30)
                self.assertEqual(len(result["validation_grid"]), 10)
                self.assertEqual(result["test"]["rows"], 18)
                self.assertEqual(sum(profile["test_rows"] for profile in result["profiles"]), 18)
                self.assertAlmostEqual(sum(p["test_wssse"] for p in result["profiles"]), result["test"]["wssse"])
                self.assertEqual(result["retrospective"]["source"]["unmatched_test_rows"], 0)
                self.assertEqual(result["retrospective"]["source"]["status"], "fallback_no_saved_key_overlap")
                self.assertEqual(
                    [sum(row[key] for row in result["retrospective"]["test_crosstab"])
                     for key in ("cpu_only", "ram_only", "both", "neither")],
                    [2, 3, 0, 13],
                )
                with (out / "test_assignments.csv").open(newline="") as stream:
                    assignments = list(csv.DictReader(stream))
                self.assertEqual(len(assignments), 18)
                self.assertAlmostEqual(
                    sum(float(row["distance_to_center_scaled_euclidean"]) ** 2 for row in assignments),
                    result["test"]["wssse"],
                )
                self.assertGreater((out / "cluster_evidence.png").stat().st_size, 10_000)
        finally:
            spark.stop()


if __name__ == "__main__":
    unittest.main()
