"""Tests for yf-design v5.46.0 Pillar 2: Spatial Transcriptomics Tissue Renderer."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _figure_audit  # noqa: E402
from _clinical_omics.spatial_omics import draw_spatial_tissue_panel  # noqa: E402


def _make_hex_grid(rows: int = 10, cols: int = 10, spacing: float = 100.0) -> tuple[np.ndarray, np.ndarray]:
    xs: list[float] = []
    ys: list[float] = []
    dy = spacing * np.sqrt(3.0) / 2.0
    for r in range(rows):
        offset = 0.5 * spacing if (r % 2 == 1) else 0.0
        for c in range(cols):
            xs.append(c * spacing + offset)
            ys.append(r * dy)
    return np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)


class SpatialOmicsRendererTests(unittest.TestCase):
    def test_continuous_visium_with_hull_scale_bar_and_zoom_roi(self) -> None:
        x, y = _make_hex_grid(rows=10, cols=10, spacing=100.0)
        values = np.sin(x / 220.0) + np.cos(y / 220.0) + 2.5
        values[0] = 50.0  # outlier to exercise percentile clipping

        fig, ax = plt.subplots(figsize=(5.6, 4.6), dpi=300)
        try:
            meta = draw_spatial_tissue_panel(
                ax,
                {
                    "x": x,
                    "y": y,
                    "values": values,
                    "spot_shape": "hexagon",
                    "cmap": "viridis",
                    "show_tissue_outline": True,
                    "scale_bar": {"length": 200.0, "label": "200 \u03bcm", "loc": "lower left"},
                    "zoom_roi": {"x0": 220.0, "y0": 220.0, "w": 260.0, "h": 260.0, "loc": "upper right"},
                    "invert_y": True,
                    "title": "Spatial Expression (MKI67)",
                    "colorbar_label": "Log1p Expr",
                },
            )
            fig.subplots_adjust(left=0.06, right=0.84, top=0.90, bottom=0.08)

            self.assertEqual(meta["mode"], "continuous")
            self.assertEqual(meta["n_spots"], 100)
            self.assertEqual(meta["spot_shape"], "hexagon")
            self.assertTrue(meta["has_tissue_outline"])
            self.assertTrue(meta["has_scale_bar"])
            self.assertTrue(meta["has_zoom_roi"])
            vmin, vmax = meta["value_range"]
            self.assertLess(vmin, vmax)
            self.assertLess(vmax, 50.0)
            self.assertEqual(ax.get_aspect(), 1.0)
            self.assertTrue(ax.yaxis_inverted())

            audit = _figure_audit.audit_figure_layout(fig)
            self.assertEqual(audit["error_count"], 0, msg=f"Layout audit errors: {audit['issues']}")
        finally:
            plt.close(fig)

    def test_categorical_cosmx_with_legend_and_explicit_outline(self) -> None:
        rng = np.random.default_rng(7)
        x, y = _make_hex_grid(rows=9, cols=9, spacing=50.0)
        x = x + rng.normal(0.0, 2.0, size=x.size)
        y = y + rng.normal(0.0, 2.0, size=y.size)
        labels = np.where(x < 160.0, "Tumor", np.where(y < 180.0, "T cell", "Fibroblast"))
        outline = np.array([
            [-25.0, -25.0],
            [450.0, -25.0],
            [450.0, 400.0],
            [-25.0, 400.0],
        ])

        fig, ax = plt.subplots(figsize=(6.0, 4.6), dpi=300)
        try:
            meta = draw_spatial_tissue_panel(
                ax,
                {
                    "x": x,
                    "y": y,
                    "clusters": labels,
                    "spot_shape": "circle",
                    "tissue_outline": outline,
                    "scale_bar": True,
                    "title": "CosMx Cell Clusters",
                },
            )
            fig.subplots_adjust(left=0.06, right=0.76, top=0.90, bottom=0.08)

            self.assertEqual(meta["mode"], "categorical")
            self.assertEqual(meta["n_spots"], 81)
            self.assertEqual(meta["n_clusters"], 3)
            self.assertEqual(meta["spot_shape"], "circle")
            self.assertTrue(meta["has_tissue_outline"])
            self.assertTrue(meta["has_scale_bar"])
            self.assertFalse(meta["has_zoom_roi"])
            self.assertEqual(ax.get_aspect(), 1.0)

            audit = _figure_audit.audit_figure_layout(fig)
            self.assertEqual(audit["error_count"], 0, msg=f"Layout audit errors: {audit['issues']}")
        finally:
            plt.close(fig)

    def test_validation_errors(self) -> None:
        fig, ax = plt.subplots(figsize=(4.0, 4.0))
        try:
            with self.assertRaises(ValueError):
                draw_spatial_tissue_panel(ax, {"x": [0, 1], "y": [0, 1]})
            with self.assertRaises(ValueError):
                draw_spatial_tissue_panel(
                    ax,
                    {"x": [0, 1], "y": [0, 1], "values": [1.0, 2.0], "clusters": ["A", "B"]},
                )
        finally:
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
