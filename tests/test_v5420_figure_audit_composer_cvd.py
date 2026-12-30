"""yf-design v5.42.0 Pillar 2: offset-points label repulsion, CVD palette healing, and composer layout audit/SARIF tests."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _figure_audit  # noqa: E402
import figure_composer  # noqa: E402


class TestV5420FigureAuditComposerCvd(unittest.TestCase):
    def test_repel_offset_points_volcano_annotations(self) -> None:
        """火山图/散点风格 12 个密集 offset-points Annotation 经避让后碰撞归零且自动带细引线。"""
        fig, ax = plt.subplots(figsize=(8.0, 6.0), dpi=100)
        try:
            points = [
                (0.0, 4.0 + i * 0.04) if i < 6 else (0.08, 4.0 + (i - 6) * 0.04)
                for i in range(12)
            ]
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            ax.scatter(xs, ys, s=24)
            ax.set_xlim(-3.0, 3.0)
            ax.set_ylim(0.0, 9.0)

            anns = []
            for idx, (x, y) in enumerate(points):
                ann = ax.annotate(
                    f"GENE_{idx + 1}",
                    xy=(x, y),
                    xycoords="data",
                    xytext=(2, 2),
                    textcoords="offset points",
                    fontsize=8,
                )
                anns.append(ann)

            stats = _figure_audit.repel_figure_labels(fig, max_iter=240, pad_px=4.0)
            self.assertGreater(stats["before_overlaps"], 0)
            self.assertGreater(stats["moved_count"], 0)
            self.assertEqual(stats["after_overlaps"], 0)

            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            ax_bbox = ax.bbox
            for ann in anns:
                bb = ann.get_window_extent(renderer=renderer)
                self.assertGreaterEqual(bb.x0, ax_bbox.x0 - 2.0)
                self.assertLessEqual(bb.x1, ax_bbox.x1 + 2.0)
                self.assertGreaterEqual(bb.y0, ax_bbox.y0 - 2.0)
                self.assertLessEqual(bb.y1, ax_bbox.y1 + 2.0)

            with_arrows = [ann for ann in anns if getattr(ann, "arrowprops", None) is not None]
            self.assertGreater(len(with_arrows), 0)
            for ann in with_arrows:
                self.assertEqual(ann.arrowprops.get("arrowstyle"), "-")
                self.assertEqual(ann.arrowprops.get("color"), "#6B7280")
            empty_anns = [t for t in ax.texts if not str(t.get_text() or "").strip()]
            self.assertEqual(len(empty_anns), 0)

            # 复检 audit_figure_layout 绝不把引线矩形误判为 FIG001 文字重叠
            post_audit = _figure_audit.audit_figure_layout(fig)
            self.assertEqual(post_audit["overlap_pairs"], 0, post_audit["issues"])
        finally:
            plt.close(fig)

    def test_heal_cvd_palette_fixes_red_green_and_preserves_safe(self) -> None:
        """红绿色盲冲突色板应被修复至无 FIG004；安全色板保持原样 changed=False。"""
        bad = ["#D62728", "#2CA02C", "#1F77B4"]
        healed_res = _figure_audit.heal_cvd_palette(bad, min_delta_e=18.0)
        self.assertTrue(healed_res["changed"])
        self.assertEqual(healed_res["original"], bad)
        self.assertGreater(healed_res["before_issues"], 0)
        self.assertEqual(healed_res["after_issues"], 0)
        self.assertGreaterEqual(len(healed_res["mapping"]), 1)
        self.assertEqual(_figure_audit._check_cvd_palette(healed_res["healed"]), [])

        safe = ["#0072B2", "#E69F00", "#009E73"]
        safe_res = _figure_audit.heal_cvd_palette(safe, min_delta_e=18.0)
        self.assertFalse(safe_res["changed"])
        self.assertEqual(safe_res["mapping"], {})
        self.assertEqual(safe_res["before_issues"], 0)
        self.assertEqual(safe_res["after_issues"], 0)
        self.assertEqual(safe_res["healed"], safe)

    def test_auto_heal_figure_layout_optional_cvd_heal(self) -> None:
        """auto_heal_figure_layout 在 heal_cvd=True 时应附带 cvd_heal 结果。"""
        fig, ax = plt.subplots(figsize=(5.0, 3.5), dpi=100)
        try:
            ax.plot([0, 1, 2], [1, 2, 3], color="#D62728")
            ax.plot([0, 1, 2], [2, 1, 2], color="#2CA02C")
            res = _figure_audit.auto_heal_figure_layout(
                fig,
                heal_cvd=True,
                palette_colors=["#D62728", "#2CA02C", "#1F77B4"],
            )
            self.assertIn("cvd_heal", res)
            self.assertTrue(res["cvd_heal"]["changed"])
            self.assertEqual(res["cvd_heal"]["after_issues"], 0)
        finally:
            plt.close(fig)

    def test_figure_composer_layout_audit_and_sarif(self) -> None:
        """figure_composer.compose_figure 应返回 layout_audit 且 --sarif 产出合法 OASIS SARIF 2.1.0。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            img_a = tmp_path / "panel_a.png"
            img_b = tmp_path / "panel_b.png"
            Image.new("RGB", (600, 400), color=(240, 245, 250)).save(img_a)
            Image.new("RGB", (600, 400), color=(250, 245, 240)).save(img_b)

            out_base = tmp_path / "composite"
            sarif_path = tmp_path / "layout_audit.sarif"

            spec = {
                "suptitle": "Composite Demo Figure",
                "cols": 2,
                "panels": [
                    {"path": str(img_a), "title": "Panel Alpha"},
                    {"path": str(img_b), "title": "Panel Beta"},
                ],
            }
            res = figure_composer.compose_figure(
                spec,
                out_base,
                journal="nature-double",
                dpi=150,
                formats=("png",),
                sarif_out=sarif_path,
            )
            self.assertIn("layout_audit", res)
            self.assertIsInstance(res["layout_audit"], dict)
            self.assertIn("error_count", res["layout_audit"])
            self.assertIn("issues", res["layout_audit"])

            self.assertTrue(sarif_path.is_file())
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertIn("sarif-2.1.0", str(sarif.get("$schema", "")))
            self.assertIsInstance(sarif.get("runs"), list)
            self.assertEqual(len(sarif["runs"]), 1)

            cli_out = tmp_path / "cli_composite"
            cli_sarif = tmp_path / "cli_audit.sarif"
            rc = figure_composer.main([
                "--images", str(img_a), str(img_b),
                "--cols", "2",
                "--dpi", "150",
                "--formats", "png",
                "--sarif", str(cli_sarif),
                "--out", str(cli_out),
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(cli_sarif.is_file())
            cli_sarif_data = json.loads(cli_sarif.read_text(encoding="utf-8"))
            self.assertEqual(cli_sarif_data.get("version"), "2.1.0")


if __name__ == "__main__":
    unittest.main()
