"""Unit tests for yf-design v5.44.0 Pillar 3: Multi-Track Split Clustermap, Pareto Frontier & Scaling Law."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import openpyxl

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _clinical_omics.modern_stats import _compute_pareto_indices
import figure_chart
import figure_clinical_omics


def _make_complex_clustermap_spec() -> dict:
    rng = np.random.default_rng(42)
    mat_a = rng.normal(loc=2.0, scale=0.5, size=(4, 4))
    mat_b = rng.normal(loc=-1.8, scale=0.5, size=(4, 4))
    mat_c = rng.normal(loc=-1.6, scale=0.5, size=(4, 4))
    mat_d = rng.normal(loc=2.2, scale=0.5, size=(4, 4))
    mat = np.block([[mat_a, mat_b], [mat_c, mat_d]])
    return {
        "type": "clustermap",
        "title": "Multi-Track Split Clustermap",
        "matrix": np.round(mat, 4).tolist(),
        "row_labels": [f"G{i + 1}" for i in range(8)],
        "col_labels": [f"S{j + 1}" for j in range(8)],
        "row_split": 2,
        "col_split": ["Ctrl", "Ctrl", "Ctrl", "Ctrl", "Treat", "Treat", "Treat", "Treat"],
        "top_annotations": [
            {"name": "Cohort", "type": "categorical", "values": ["A", "A", "B", "B", "A", "A", "B", "B"]},
            {"name": "Purity", "type": "continuous", "values": [0.72, 0.85, 0.61, 0.78, 0.90, 0.83, 0.68, 0.94], "cmap": "viridis"},
            {"name": "TMB", "type": "bar", "values": [3.2, 4.1, 2.8, 5.0, 9.4, 8.1, 7.6, 10.2]},
        ],
        "right_annotations": [
            {"name": "Pathway", "type": "categorical", "values": ["Immune"] * 4 + ["CellCycle"] * 4},
            {"name": "Log2FC", "type": "bar", "values": [2.1, 1.8, 2.5, 1.9, -2.0, -1.7, -2.3, -1.5]},
        ],
        "figsize": [8.4, 6.2],
    }


def _make_pareto_spec() -> dict:
    return {
        "type": "pareto_frontier",
        "title": "Latency vs Accuracy Pareto Frontier",
        "xlabel": "Latency (ms)",
        "ylabel": "Top-1 Accuracy (%)",
        "x_goal": "min",
        "y_goal": "max",
        "points": [
            {"name": "Base-S", "x": 12.0, "y": 74.2, "size": 20, "group": "Baseline"},
            {"name": "Base-M", "x": 28.0, "y": 79.5, "size": 55, "group": "Baseline"},
            {"name": "Base-L", "x": 65.0, "y": 82.1, "size": 120, "group": "Baseline"},
            {"name": "SubOpt-1", "x": 35.0, "y": 76.0, "size": 60, "group": "Baseline"},
            {"name": "SubOpt-2", "x": 50.0, "y": 78.8, "size": 80, "group": "Baseline"},
            {"name": "Ours-Pro", "x": 24.0, "y": 83.4, "size": 45, "group": "Ours", "is_ours": True},
        ],
        "figsize": [6.8, 4.8],
    }


def _make_scaling_law_spec() -> dict:
    xs = [1e6, 3e6, 1e7, 3e7, 1e8, 3e8]
    # True power laws: y = a * x^alpha
    ys_a = [round(12.0 * (x ** -0.18), 5) for x in xs]
    ys_b = [round(8.5 * (x ** -0.12), 5) for x in xs]
    return {
        "type": "scaling_law",
        "title": "Chinchilla-Style Scaling Laws",
        "xlabel": "Parameters (N)",
        "ylabel": "Validation Loss",
        "extrapolate_to": 3e9,
        "n_bootstrap": 200,
        "seed": 42,
        "series": [
            {"name": "Transformer-A", "x": xs, "y": ys_a},
            {"name": "Baseline-B", "x": xs, "y": ys_b},
        ],
        "figsize": [6.8, 4.8],
    }


class TestV5440ComplexHeatmapParetoScaling(unittest.TestCase):
    def test_catalog_registered_40_types(self) -> None:
        self.assertIn("pareto_frontier", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertIn("scaling_law", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES), 24)

    def test_pareto_indices_all_four_directions(self) -> None:
        xs = np.array([1.0, 2.0, 3.0, 2.0])
        ys = np.array([3.0, 2.0, 1.0, 1.5])
        # max-max: (1,3), (2,2), (3,1) are non-dominated; (2,1.5) dominated by (2,2)
        self.assertEqual(_compute_pareto_indices(xs, ys, "max", "max"), [0, 1, 2])
        # min-min: (1,3), (2,1.5), (3,1) are non-dominated; (2,2) dominated by (2,1.5)
        self.assertEqual(_compute_pareto_indices(xs, ys, "min", "min"), [0, 3, 2])
        # min-max: only (1,3) dominates everything
        self.assertEqual(_compute_pareto_indices(xs, ys, "min", "max"), [0])
        # max-min: only (3,1) dominates everything
        self.assertEqual(_compute_pareto_indices(xs, ys, "max", "min"), [2])

    def test_clustermap_backward_compatible_and_complex_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # 1. Backward compatible basic clustermap
            basic_spec = {
                "type": "clustermap",
                "title": "Basic Clustermap",
                "matrix": [[1, 2, 5, 6], [2, 1, 6, 5], [5, 6, 1, 2], [6, 5, 2, 1]],
                "row_labels": ["R1", "R2", "R3", "R4"],
                "col_labels": ["C1", "C2", "C3", "C4"],
                "row_groups": ["G1", "G1", "G2", "G2"],
                "col_groups": ["S1", "S1", "S2", "S2"],
            }
            res_basic = figure_chart.render_figure(
                basic_spec, Path(td) / "cm_basic", formats=("png",), dpi=300
            )
            self.assertTrue(res_basic["ok"])
            self.assertTrue(Path(res_basic["outputs"]["png"]).is_file())
            self.assertEqual(res_basic["layout_audit"]["overlap_pairs"], 0)

            # 2. Complex multi-track split clustermap + Source Data xlsx
            spec = _make_complex_clustermap_spec()
            xlsx_path = Path(td) / "cm_source.xlsx"
            res = figure_chart.render_figure(
                spec,
                Path(td) / "cm_complex",
                formats=("png",),
                dpi=300,
                source_data_out=xlsx_path,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["outputs"]["png"]).is_file())
            self.assertEqual(res["layout_audit"]["overlap_pairs"], 0)
            self.assertEqual(res["layout_audit"]["clipped_count"], 0, msg=res["layout_audit"])
            stats = res["stats_results"][0]
            self.assertEqual(len(stats["row_splits"]), 2)
            self.assertEqual(len(stats["col_splits"]), 2)
            self.assertEqual(stats["top_annotation_names"], ["Cohort", "Purity", "TMB"])
            self.assertEqual(stats["right_annotation_names"], ["Pathway", "Log2FC"])

            wb = openpyxl.load_workbook(xlsx_path)
            self.assertIn("README", wb.sheetnames)
            self.assertIn("Panel_a", wb.sheetnames)
            ws = wb["Panel_a"]
            self.assertEqual(ws.max_row, 9)  # 1 header + 8 genes
            self.assertEqual(ws.max_column, 9)  # Row + 8 samples

    def test_pareto_frontier_render_math_and_sourcedata(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spec = _make_pareto_spec()
            xlsx_path = Path(td) / "pareto_source.xlsx"
            res = figure_chart.render_figure(
                spec,
                Path(td) / "pareto_fig",
                formats=("png",),
                dpi=300,
                source_data_out=xlsx_path,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["outputs"]["png"]).is_file())
            self.assertEqual(res["layout_audit"]["overlap_pairs"], 0)
            self.assertEqual(res["layout_audit"]["clipped_count"], 0, msg=res["layout_audit"])

            stats = res["stats_results"][0]
            self.assertEqual(stats["type"], "pareto_frontier")
            self.assertEqual(stats["n_points"], 6)
            self.assertEqual(stats["n_frontier"], 2)
            self.assertEqual(stats["pareto_frontier_names"], ["Base-S", "Ours-Pro"])
            self.assertEqual(stats["highlight_names"], ["Ours-Pro"])

            wb = openpyxl.load_workbook(xlsx_path)
            self.assertIn("Panel_a", wb.sheetnames)
            ws = wb["Panel_a"]
            self.assertEqual(ws.max_row, 7)  # 1 header + 6 points
            self.assertEqual(ws.cell(row=1, column=1).value, "Name")

    def test_scaling_law_render_math_and_sourcedata(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spec = _make_scaling_law_spec()
            xlsx_path = Path(td) / "scaling_source.xlsx"
            res = figure_chart.render_figure(
                spec,
                Path(td) / "scaling_fig",
                formats=("png",),
                dpi=300,
                source_data_out=xlsx_path,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["outputs"]["png"]).is_file())
            self.assertEqual(res["layout_audit"]["overlap_pairs"], 0)
            self.assertEqual(res["layout_audit"]["clipped_count"], 0, msg=res["layout_audit"])

            stats = res["stats_results"][0]
            self.assertEqual(stats["type"], "scaling_law")
            self.assertEqual(len(stats["series"]), 2)
            s_a, s_b = stats["series"]
            self.assertAlmostEqual(s_a["alpha"], -0.18, places=3)
            self.assertAlmostEqual(s_a["a"], 12.0, places=1)
            self.assertGreater(s_a["r2"], 0.9999)
            self.assertAlmostEqual(s_b["alpha"], -0.12, places=3)
            self.assertAlmostEqual(s_b["a"], 8.5, places=1)
            self.assertGreater(s_b["r2"], 0.9999)
            self.assertIsNotNone(s_a["extrapolated_y"])

            wb = openpyxl.load_workbook(xlsx_path)
            self.assertIn("Panel_a", wb.sheetnames)
            ws = wb["Panel_a"]
            self.assertEqual(ws.max_row, 13)  # 1 header + 12 observations
            self.assertEqual(ws.cell(row=1, column=1).value, "Series")


if __name__ == "__main__":
    unittest.main()
