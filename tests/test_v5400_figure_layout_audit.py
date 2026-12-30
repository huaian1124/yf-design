"""v5.40.0 Pillar 2 验收测试：科研图像素包围盒级布局自检、自动避让自愈与 SARIF 导出。"""
from __future__ import annotations

import json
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


class FigureLayoutAuditTests(unittest.TestCase):
    def test_1_long_xticks_detect_and_auto_heal(self) -> None:
        """长中文/英文 X 轴标签柱状图：关闭自愈时检出 FIG001，开启自愈后碰撞数下降并产出有效 PNG。"""
        spec = {
            "type": "bar",
            "title": "Model Comparison",
            "ylabel": "Score",
            "figsize": [4.2, 3.0],
            "x": [
                "Very Long Baseline Model Alpha",
                "Extremely Long Method Beta 中文名称",
                "Transformer Large Gamma 长标题",
                "Proposed Architecture Delta 实验组",
            ],
            "series": [{"label": "Acc", "y": [72.1, 78.4, 83.2, 88.9]}],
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
            self.assertTrue(res_no_heal["ok"], "默认 non-strict 模式绝不应把 ok 改为 False")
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
            self.assertLess(audit_healed["after_overlap_pairs"], audit_healed["before_overlap_pairs"])
            png_path = Path(res_healed["outputs"]["png"])
            self.assertTrue(png_path.exists())
            self.assertGreater(png_path.stat().st_size, 1000)

    def test_2_negative_cases_fig001_fig002_fig003_and_sarif(self) -> None:
        """故意注入重叠注释/画布外文本/4pt 微缩字号：触发 FIG001/002/003 并导出合法 SARIF 2.1.0。"""
        fig = plt.figure(figsize=(4.0, 3.0))
        try:
            ax = fig.add_subplot(111)
            ax.plot([0, 1, 2], [1, 2, 3])
            ax.text(0.5, 0.5, "Overlap Annotation A", transform=ax.transAxes, fontsize=10)
            ax.text(0.5, 0.5, "Overlap Annotation B", transform=ax.transAxes, fontsize=10)
            ax.text(1.35, 0.5, "Clipped Outside Canvas", transform=ax.transAxes, fontsize=10)
            ax.text(0.1, 0.9, "Tiny Font 4pt", transform=ax.transAxes, fontsize=4.0)

            audit = _figure_audit.audit_figure_layout(fig)
            codes = {item["code"] for item in audit["issues"]}
            self.assertIn("FIG001-TEXT-OVERLAP", codes)
            self.assertIn("FIG002-TEXT-CLIPPED", codes)
            self.assertIn("FIG003-TINY-FONT", codes)
            self.assertFalse(audit["ok"])

            with tempfile.TemporaryDirectory() as tmp:
                sarif_path = Path(tmp) / "audit.sarif.json"
                exported = _figure_audit.export_figure_audit_sarif(
                    audit, sarif_path, artifact_uri="charts/demo.png"
                )
                self.assertTrue(exported.exists())
                payload = json.loads(exported.read_text(encoding="utf-8"))
                self.assertEqual(payload["version"], "2.1.0")
                results = payload["runs"][0]["results"]
                self.assertGreaterEqual(len(results), 3)
                for r in results:
                    self.assertTrue(r.get("ruleId"))
                    self.assertTrue(r.get("message", {}).get("text", "").strip())
        finally:
            plt.close(fig)

    def test_3_strict_layout_blocks_and_cli_sarif(self) -> None:
        """strict_layout=True 时存在 error 级排版问题返回 ok=False，且 --sarif 导出合法 SARIF。"""
        spec = {
            "type": "bar",
            "title": "Overlap Stress",
            "figsize": [3.5, 2.6],
            "x": [
                "Very Long Label Number One Alpha",
                "Very Long Label Number Two Beta",
                "Very Long Label Number Three Gamma",
                "Very Long Label Number Four Delta",
            ],
            "series": [{"label": "Val", "y": [10, 20, 15, 25]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_base = Path(tmp) / "strict_out"
            sarif_path = Path(tmp) / "strict.sarif.json"
            res = figure_chart.render_figure(
                spec,
                out_base,
                formats=("png",),
                audit_layout=True,
                auto_heal_layout=False,
                strict_layout=True,
                sarif_out=sarif_path,
            )
            self.assertFalse(res["ok"])
            self.assertIn("sarif", res)
            sarif_data = json.loads(Path(res["sarif"]).read_text(encoding="utf-8"))
            self.assertEqual(sarif_data["version"], "2.1.0")
            self.assertGreater(len(sarif_data["runs"][0]["results"]), 0)

    def test_4_clean_figure_zero_false_positive(self) -> None:
        """正常简洁图表零误报 FIG001。"""
        spec = {
            "type": "bar",
            "title": "Clean Chart",
            "xlabel": "Group",
            "ylabel": "Value",
            "figsize": [5.4, 4.0],
            "x": ["A", "B", "C", "D"],
            "series": [{"label": "Mean", "y": [12.0, 18.5, 15.2, 22.1]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_base = Path(tmp) / "clean"
            res = figure_chart.render_figure(spec, out_base, formats=("png",), strict_layout=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["layout_audit"]["overlap_pairs"], 0)
            self.assertEqual(res["layout_audit"]["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
