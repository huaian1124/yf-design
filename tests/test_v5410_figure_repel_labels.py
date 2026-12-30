"""v5.41.0 Pillar 1 验收测试：科研图物理斥力标注避让与自动细引线引擎。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _figure_audit  # noqa: E402
import figure_chart  # noqa: E402


class FigureRepelLabelsTests(unittest.TestCase):
    def test_1_clustered_scatter_auto_heals_with_leaders(self) -> None:
        """12 个紧邻散点（中英文 point_labels）：自愈后重叠显著下降、产生引线并输出有效 PNG。"""
        xs = [5.00 + (i % 4) * 0.04 for i in range(12)]
        ys = [5.00 + (i // 4) * 0.04 for i in range(12)]
        labels = [
            "Alpha-01",
            "Beta-02",
            "Gamma-03",
            "样本四号",
            "Delta-05",
            "Epsilon-06",
            "Zeta-07",
            "对照组八",
            "Theta-09",
            "Iota-10",
            "Kappa-11",
            "Lambda-12",
        ]
        spec = {
            "type": "scatter",
            "title": "Clustered Scatter Label Repel",
            "xlabel": "Metric X",
            "ylabel": "Metric Y",
            "figsize": [6.4, 4.8],
            "xlim": [3.5, 6.5],
            "ylim": [3.5, 6.5],
            "series": [
                {
                    "label": "Samples",
                    "x": xs,
                    "y": ys,
                    "point_labels": labels,
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_no_heal = Path(tmp) / "no_heal"
            res_no_heal = figure_chart.render_figure(
                spec,
                out_no_heal,
                formats=("png",),
                audit_layout=True,
                auto_heal_layout=False,
                strict_layout=False,
            )
            self.assertTrue(res_no_heal["ok"])
            audit_raw = res_no_heal["layout_audit"]
            self.assertGreater(audit_raw["overlap_pairs"], 0)
            codes_raw = {item["code"] for item in audit_raw["issues"]}
            self.assertIn("FIG001-TEXT-OVERLAP", codes_raw)

            out_healed = Path(tmp) / "healed"
            res_healed = figure_chart.render_figure(
                spec,
                out_healed,
                formats=("png",),
                audit_layout=True,
                auto_heal_layout=True,
                strict_layout=False,
            )
            self.assertTrue(res_healed["ok"])
            audit_healed = res_healed["layout_audit"]
            self.assertTrue(audit_healed.get("auto_healed"))
            self.assertLess(
                audit_healed["after_overlap_pairs"],
                audit_healed["before_overlap_pairs"],
            )
            repel_stats = audit_healed.get("repel_stats") or {}
            self.assertGreater(repel_stats.get("moved_count", 0), 0)
            self.assertGreater(repel_stats.get("leaders_drawn", 0), 0)
            png_path = Path(res_healed["outputs"]["png"])
            self.assertTrue(png_path.exists())
            self.assertGreater(png_path.stat().st_size, 1000)

    def test_2_repel_clamps_inside_axes_and_preserves_transaxes_tag(self) -> None:
        """直接调用 repel_figure_labels：严格钳制在 Axes 内且不误动 transAxes 面板角标。"""
        fig = plt.figure(figsize=(5.6, 4.2))
        try:
            ax = fig.add_subplot(111)
            ax.set_xlim(0.0, 10.0)
            ax.set_ylim(0.0, 10.0)
            panel_tag = ax.text(
                -0.08,
                1.06,
                "A",
                transform=ax.transAxes,
                fontsize=11,
                fontweight="bold",
            )
            orig_tag_pos = panel_tag.get_position()

            pts_x = [9.5, 9.52, 9.54, 9.51, 9.53, 9.55]
            pts_y = [9.2, 9.22, 9.24, 9.21, 9.23, 9.25]
            ax.scatter(pts_x, pts_y)
            for idx, (px, py) in enumerate(zip(pts_x, pts_y)):
                ax.text(px, py, f"PtLabel-{idx + 1}", fontsize=8.0)

            stats = _figure_audit.repel_figure_labels(fig)
            self.assertGreater(stats["before_overlaps"], 0)
            self.assertGreater(stats["moved_count"], 0)
            self.assertLess(stats["after_overlaps"], stats["before_overlaps"])
            self.assertEqual(panel_tag.get_position(), orig_tag_pos)

            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            ax_bbox = ax.bbox
            for t in ax.texts:
                if t is panel_tag or not str(t.get_text() or "").strip():
                    continue
                tb = t.get_window_extent(renderer=renderer)
                self.assertGreaterEqual(tb.x0, ax_bbox.x0 - 1.0)
                self.assertLessEqual(tb.x1, ax_bbox.x1 + 1.0)
                self.assertGreaterEqual(tb.y0, ax_bbox.y0 - 1.0)
                self.assertLessEqual(tb.y1, ax_bbox.y1 + 1.0)

            audit = _figure_audit.audit_figure_layout(fig)
            self.assertEqual(audit["clipped_count"], 0)
        finally:
            plt.close(fig)

    def test_3_clean_scatter_zero_side_effect(self) -> None:
        """无重叠散点图调用 repel_figure_labels 时 moved_count == 0（零副作用）。"""
        fig = plt.figure(figsize=(5.6, 4.2))
        try:
            ax = fig.add_subplot(111)
            ax.set_xlim(0.0, 10.0)
            ax.set_ylim(0.0, 10.0)
            pts = [(1.5, 1.5, "P1"), (8.0, 1.5, "P2"), (1.5, 8.0, "P3"), (8.0, 8.0, "P4")]
            ax.scatter([p[0] for p in pts], [p[1] for p in pts])
            for px, py, lbl in pts:
                ax.text(px, py, lbl, fontsize=8.5)

            stats = _figure_audit.repel_figure_labels(fig)
            self.assertEqual(stats["before_overlaps"], 0)
            self.assertEqual(stats["after_overlaps"], 0)
            self.assertEqual(stats["moved_count"], 0)
            self.assertEqual(stats["leaders_drawn"], 0)
        finally:
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
