"""Unit tests for yf-design v5.46.0 Pillar 1: Clinical AI Explainability (SHAP)."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _clinical_omics.explainability import (
    draw_shap_beeswarm_panel,
    draw_shap_waterfall_panel,
)
import _figure_audit


class TestV5460ShapExplainability(unittest.TestCase):
    def test_beeswarm_sorting_collapse_and_audit_300dpi(self) -> None:
        rng = np.random.default_rng(123)
        n_samples = 60
        features = [f"Biomarker_{i + 1}" for i in range(15)]
        # Create strictly decreasing true scales so ordering is unambiguous.
        scales = np.linspace(0.05, 1.5, len(features))
        shap_values = rng.normal(0.0, scales, size=(n_samples, len(features)))
        feature_values = rng.uniform(1.0, 100.0, size=(n_samples, len(features)))

        fig, ax = plt.subplots(figsize=(7.6, 5.2), dpi=300)
        res = draw_shap_beeswarm_panel(
            ax,
            {
                "title": "SHAP Feature Impact Summary",
                "features": features,
                "shap_values": shap_values,
                "feature_values": feature_values,
                "max_display": 10,
            },
        )
        fig.tight_layout(pad=1.0)
        audit = _figure_audit.audit_figure_layout(fig)
        plt.close(fig)

        self.assertEqual(res["n_samples"], n_samples)
        self.assertEqual(res["n_features"], len(features))
        self.assertEqual(len(res["ordered_features"]), 10)
        self.assertEqual(res["ordered_features"][-1], "Sum of 6 other features")

        # Verify top 9 features are sorted strictly descending by mean(|SHAP|).
        top_means = [res["mean_abs_shap"][f] for f in res["ordered_features"][:-1]]
        self.assertEqual(top_means, sorted(top_means, reverse=True))

        # Verify 0 layout audit errors at 300 DPI.
        self.assertEqual(audit["error_count"], 0, msg=audit["issues"])
        self.assertTrue(audit["ok"], msg=audit["issues"])

    def test_beeswarm_items_format_and_no_feature_values(self) -> None:
        rng = np.random.default_rng(7)
        items = [
            {"name": "Age", "shap": rng.normal(0.0, 0.9, 40)},
            {"name": "CRP", "shap": rng.normal(0.0, 0.3, 40), "values": rng.uniform(0, 10, 40)},
            {"name": "LDH", "shap": rng.normal(0.0, 0.6, 40)},
        ]
        fig, ax = plt.subplots(figsize=(6.8, 3.8), dpi=300)
        res = draw_shap_beeswarm_panel(ax, {"title": "Items Format", "items": items})
        fig.tight_layout(pad=1.0)
        audit = _figure_audit.audit_figure_layout(fig)
        plt.close(fig)

        self.assertEqual(res["n_samples"], 40)
        self.assertEqual(res["n_features"], 3)
        means = [res["mean_abs_shap"][f] for f in res["ordered_features"]]
        self.assertEqual(means, sorted(means, reverse=True))
        self.assertEqual(audit["error_count"], 0, msg=audit["issues"])

    def test_waterfall_sum_conservation_and_audit_300dpi(self) -> None:
        base_value = 0.25
        features = [
            {"name": "Stage IV", "shap": 0.42, "value": 1},
            {"name": "Age", "shap": 0.28, "value": 72},
            {"name": "Albumin", "shap": -0.31, "value": 3.1},
            {"name": "ECOG", "shap": 0.19, "value": 2},
            {"name": "PD-L1", "shap": -0.15, "value": 65},
            {"name": "CRP", "shap": 0.11, "value": 18.4},
            {"name": "BMI", "shap": -0.07, "value": 21.5},
            {"name": "LDH", "shap": 0.05, "value": 290},
            {"name": "PLT", "shap": -0.04, "value": 210},
            {"name": "Hb", "shap": 0.03, "value": 11.8},
            {"name": "WBC", "shap": -0.02, "value": 6.4},
            {"name": "ALT", "shap": 0.01, "value": 24},
        ]
        expected_sum = sum(f["shap"] for f in features)
        expected_final = base_value + expected_sum

        fig, ax = plt.subplots(figsize=(7.6, 5.2), dpi=300)
        res = draw_shap_waterfall_panel(
            ax,
            {
                "title": "Patient #104 Risk Explanation",
                "base_value": base_value,
                "features": features,
                "max_display": 8,
            },
        )
        fig.tight_layout(pad=1.0)
        audit = _figure_audit.audit_figure_layout(fig)
        plt.close(fig)

        self.assertAlmostEqual(res["base_value"], base_value, places=12)
        self.assertAlmostEqual(res["sum_delta"], expected_sum, places=12)
        self.assertAlmostEqual(res["final_value"], expected_final, places=12)
        self.assertEqual(len(res["top_features"]), 8)
        self.assertEqual(res["top_features"][-1]["name"], "Sum of 5 other features")

        # Conservation across displayed (collapsed) bars.
        displayed_sum = sum(item["shap"] for item in res["top_features"])
        self.assertAlmostEqual(res["base_value"] + displayed_sum, res["final_value"], places=12)

        # Sorting of kept top features descending by |shap|.
        top_abs = [abs(item["shap"]) for item in res["top_features"][:-1]]
        self.assertEqual(top_abs, sorted(top_abs, reverse=True))

        # Verify 0 layout audit errors at 300 DPI.
        self.assertEqual(audit["error_count"], 0, msg=audit["issues"])
        self.assertTrue(audit["ok"], msg=audit["issues"])

    def test_waterfall_parallel_numpy_arrays(self) -> None:
        base_value = 0.50
        names = ["F1", "F2", "F3", "F4"]
        shaps = np.array([0.12, -0.35, 0.24, -0.01])
        vals = np.array([10.0, 20.0, 30.0, 40.0])

        fig, ax = plt.subplots(figsize=(6.8, 3.8), dpi=300)
        res = draw_shap_waterfall_panel(
            ax,
            {
                "title": "Parallel Arrays Waterfall",
                "base_value": base_value,
                "features": names,
                "shap_values": shaps,
                "feature_values": vals,
            },
        )
        fig.tight_layout(pad=1.0)
        audit = _figure_audit.audit_figure_layout(fig)
        plt.close(fig)

        self.assertAlmostEqual(res["base_value"] + res["sum_delta"], res["final_value"], places=12)
        self.assertEqual(res["top_features"][0]["name"], "F2")
        self.assertEqual(audit["error_count"], 0, msg=audit["issues"])


if __name__ == "__main__":
    unittest.main()
