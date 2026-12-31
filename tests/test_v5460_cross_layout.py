"""Unit tests for yf-design v5.46.0 Pillar 3: Declarative Cross-Layout Matrix Engine."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _clinical_omics.cross_layout import (
    _compute_cross_layout_budget,
    _symmetric_limits,
    draw_cross_layout_panel,
)
import _figure_audit


class TestV5460CrossLayout(unittest.TestCase):
    def test_four_side_heatmap_render_and_audit(self) -> None:
        rng = np.random.default_rng(7)
        mat = np.round(rng.normal(loc=0.0, scale=1.4, size=(6, 7)), 3)
        panel = {
            "center_type": "heatmap",
            "title": "4-Side Cross-Layout Heatmap",
            "matrix": mat,
            "row_labels": [f"G{i + 1}" for i in range(6)],
            "col_labels": [f"S{j + 1}" for j in range(7)],
            "cbar_label": "Z-score",
            "top": [
                {"type": "colors", "name": "Group", "values": ["Ctrl", "Ctrl", "Ctrl", "Treat", "Treat", "Treat", "Treat"]},
                {"type": "bar", "name": "Delta", "values": np.array([1.2, -0.8, 0.4, 2.1, -1.5, 1.8, 0.9])},
            ],
            "bottom": [
                {"type": "scatter", "name": "Score", "values": np.array([0.2, 0.45, 0.35, 0.72, 0.61, 0.88, 0.79])},
            ],
            "left": [
                {"type": "colors", "name": "Path", "values": ["Immune", "Immune", "Immune", "Metab", "Metab", "Metab"]},
            ],
            "right": [
                {"type": "numbers", "name": "FDR", "values": np.array([0.001, 0.012, 0.045, 0.003, 0.021, 0.180]), "fmt": "{:.3f}"},
                {"type": "bar", "name": "LogFC", "values": np.array([2.4, 1.8, -1.1, -2.0, 1.3, -0.6])},
            ],
        }

        fig, ax = plt.subplots(figsize=(9.5, 7.2), dpi=300)
        try:
            res = draw_cross_layout_panel(ax, panel)
            self.assertEqual(res["shape"], (6, 7))
            self.assertEqual(res["center_type"], "heatmap")
            self.assertFalse(res["clustered"]["rows"])
            self.assertFalse(res["clustered"]["cols"])
            self.assertEqual(len(res["sides_summary"]["top"]), 2)
            self.assertEqual(len(res["sides_summary"]["right"]), 2)
            self.assertEqual(len(res["sides_summary"]["left"]), 1)
            self.assertEqual(len(res["sides_summary"]["bottom"]), 1)

            audit = _figure_audit.audit_figure_layout(fig)
            self.assertEqual(
                audit["error_count"],
                0,
                msg=f"Unexpected audit errors: {[i for i in audit['issues'] if i.get('severity') == 'error']}",
            )

            with tempfile.TemporaryDirectory() as td:
                out_png = Path(td) / "cross_heatmap.png"
                fig.savefig(out_png, dpi=300)
                self.assertTrue(out_png.is_file())
                self.assertGreater(out_png.stat().st_size, 5000)
        finally:
            plt.close(fig)

    def test_clustered_dot_matrix_render_and_audit(self) -> None:
        rng = np.random.default_rng(19)
        block_hi = rng.normal(loc=2.0, scale=0.35, size=(3, 3))
        block_lo = rng.normal(loc=-1.8, scale=0.35, size=(3, 3))
        color_mat = np.block([[block_hi, block_lo], [block_lo, block_hi]])
        # Shuffle rows and cols so Ward clustering definitely reorders them
        perm_r = np.array([0, 3, 1, 4, 2, 5])
        perm_c = np.array([0, 3, 1, 4, 2, 5])
        color_mat = color_mat[np.ix_(perm_r, perm_c)]
        size_mat = np.abs(color_mat) * 35.0 + 10.0

        row_groups = np.array(["A", "A", "A", "B", "B", "B"])[perm_r]
        col_groups = np.array(["X", "X", "X", "Y", "Y", "Y"])[perm_c]
        box_data = [rng.normal(loc=float(idx), scale=0.4, size=8) for idx in range(6)]

        panel = {
            "center_type": "dot_matrix",
            "title": "Clustered Cross-Layout Dot Matrix",
            "color_matrix": color_mat,
            "size_matrix": size_mat,
            "row_labels": [f"Gene{i + 1}" for i in range(6)],
            "col_labels": [f"Cell{j + 1}" for j in range(6)],
            "cluster_rows": True,
            "cluster_cols": True,
            "cbar_label": "Expr",
            "top": [
                {"type": "colors", "name": "Cohort", "values": col_groups},
                {"type": "box", "name": "QC", "values": box_data},
            ],
            "left": [
                {"type": "colors", "name": "Module", "values": row_groups},
            ],
            "right": [
                {"type": "bar", "name": "Mean", "values": np.mean(color_mat, axis=1)},
            ],
        }

        fig, ax = plt.subplots(figsize=(9.5, 7.2), dpi=300)
        try:
            res = draw_cross_layout_panel(ax, panel)
            self.assertEqual(res["shape"], (6, 6))
            self.assertEqual(res["center_type"], "dot_matrix")
            self.assertTrue(res["clustered"]["rows"])
            self.assertTrue(res["clustered"]["cols"])
            self.assertEqual(sorted(res["clustered"]["row_order"]), list(range(6)))
            self.assertEqual(sorted(res["clustered"]["col_order"]), list(range(6)))

            # Verify Ward clustering grouped identical block labels together
            reordered_rows = [row_groups[i] for i in res["clustered"]["row_order"]]
            reordered_cols = [col_groups[j] for j in res["clustered"]["col_order"]]
            self.assertTrue(len(set(reordered_rows[:3])) == 1 and len(set(reordered_rows[3:])) == 1)
            self.assertTrue(len(set(reordered_cols[:3])) == 1 and len(set(reordered_cols[3:])) == 1)

            audit = _figure_audit.audit_figure_layout(fig)
            self.assertEqual(
                audit["error_count"],
                0,
                msg=f"Unexpected audit errors: {[i for i in audit['issues'] if i.get('severity') == 'error']}",
            )

            with tempfile.TemporaryDirectory() as td:
                out_png = Path(td) / "cross_dot_matrix.png"
                fig.savefig(out_png, dpi=300)
                self.assertTrue(out_png.is_file())
                self.assertGreater(out_png.stat().st_size, 5000)
        finally:
            plt.close(fig)

    def test_budget_constraints_and_symmetric_bar_padding(self) -> None:
        heavy_side = [{"type": "bar", "name": f"B{i}", "values": [1, 2, 3]} for i in range(4)]
        budget = _compute_cross_layout_budget(
            top=heavy_side,
            bottom=heavy_side,
            left=heavy_side,
            right=heavy_side,
            has_title=True,
            has_cbar=True,
            has_cat_legend=True,
            has_size_legend=True,
            has_row_labels=True,
            has_col_labels=True,
        )
        self.assertLessEqual(budget["total_width"], 0.94 + 1e-6)
        self.assertLessEqual(budget["total_height"], 0.88 + 1e-6)

        lo, hi = _symmetric_limits(np.array([-2.0, 1.0, 3.0]), include_zero=True, pad_frac=0.14)
        self.assertAlmostEqual(lo, -hi, places=6)
        self.assertLess(lo, -3.0)


if __name__ == "__main__":
    unittest.main()
