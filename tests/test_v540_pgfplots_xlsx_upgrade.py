"""yf-design v5.4.0 M2 验收测试：纯矢量 LaTeX PGFPlots 科研出图引擎与存量 Excel 图表无损升级。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart, Reference

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import data_to_chart
import figure_pgfplots
import yf_design


def _build_legacy_xlsx_with_two_charts(path: Path) -> Path:
    """用 openpyxl 编程构建含中文表名、公式单元格与 2 张原生图表的存量 .xlsx。"""
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "年度趋势"
    ws1.append(["年份", "云服务营收", "传统软件营收", "合计营收"])
    rows_1 = [
        ("2021", 18.4, 12.0, "=B2+C2"),
        ("2022", 22.1, 10.5, "=B3+C3"),
        ("2023", 26.5, 9.8, "=B4+C4"),
        ("2024", 29.8, 8.6, "=B5+C5"),
        ("2025", 34.2, 7.9, "=B6+C6"),
    ]
    for r in rows_1:
        ws1.append(list(r))

    line_chart = LineChart()
    line_chart.title = "核心业务营收年度趋势"
    data_ref1 = Reference(ws1, min_col=2, max_col=3, min_row=1, max_row=6)
    cats_ref1 = Reference(ws1, min_col=1, min_row=2, max_row=6)
    line_chart.add_data(data_ref1, titles_from_data=True)
    line_chart.set_categories(cats_ref1)
    ws1.add_chart(line_chart, "F2")

    ws2 = wb.create_sheet("区域绩效")
    ws2.append(["大区", "净留存率(%)", "达标加成(%)"])
    rows_2 = [
        ("华东大区", 124.5, "=B2*1.05"),
        ("华南大区", 116.8, "=B3*1.05"),
        ("华北大区", 108.2, "=B4*1.05"),
        ("西南大区", 99.4, "=B5*1.05"),
    ]
    for r in rows_2:
        ws2.append(list(r))

    bar_chart = BarChart()
    bar_chart.title = "各大区年度净留存率对比"
    data_ref2 = Reference(ws2, min_col=2, min_row=1, max_row=5)
    cats_ref2 = Reference(ws2, min_col=1, min_row=2, max_row=5)
    bar_chart.add_data(data_ref2, titles_from_data=True)
    bar_chart.set_categories(cats_ref2)
    ws2.add_chart(bar_chart, "E2")

    wb.save(str(path))
    wb.close()
    return path


class V540PgfplotsXlsxUpgradeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. 双系列 + 置信带 line 图，Tectonic 真编译产出 1 页 PDF + 300 DPI PNG + _snippet.tex
    def test_pgfplots_line_with_confidence_band_tectonic_compile(self) -> None:
        spec = {
            "type": "line",
            "title": "Validation Accuracy Across Training Epochs",
            "xlabel": "Epoch",
            "ylabel": "Accuracy (%)",
            "x": [1, 5, 10, 15, 20],
            "series": [
                {
                    "name": "YF-Attn (Ours)",
                    "values": [78.5, 87.2, 92.4, 95.1, 96.8],
                    "ci_low": [76.8, 85.7, 91.1, 94.0, 95.9],
                    "ci_high": [80.2, 88.7, 93.7, 96.2, 97.7],
                },
                {
                    "name": "Baseline-CNN",
                    "values": [74.0, 81.2, 85.6, 87.9, 89.3],
                    "ci_low": [72.1, 79.4, 84.0, 86.4, 87.9],
                    "ci_high": [75.9, 83.0, 87.2, 89.4, 90.7],
                },
            ],
        }
        res = figure_pgfplots.render_pgfplots(spec, self.root / "fig_line_ci", dpi=300)
        self.assertTrue(res["ok"], f"PGFPlots line 编译失败：{res}")
        self.assertTrue(res["compiled"])
        self.assertEqual(res["pages"], 1)
        for key in ("tex", "snippet_tex", "pdf", "png"):
            p = Path(res["outputs"][key])
            self.assertTrue(p.is_file(), f"缺少产物 {key}")
            self.assertGreater(p.stat().st_size, 200)
        snippet_text = Path(res["outputs"]["snippet_tex"]).read_text(encoding="utf-8")
        self.assertIn("\\begin{tikzpicture}", snippet_text)
        self.assertIn("\\closedcycle", snippet_text)
        self.assertNotIn("fillbetween", snippet_text)
        self.assertNotIn("\\documentclass", snippet_text)

    # 2. 中文标题 + 中文分类轴标 + 误差棒 bar 图，Tectonic 真编译产出 PDF + PNG
    def test_pgfplots_bar_with_error_bars_and_cjk(self) -> None:
        spec = {
            "type": "bar",
            "title": "不同模型架构在基准测试上的准确率对比",
            "xlabel": "模型方案",
            "ylabel": "准确率 (%)",
            "categories": ["基线卷积", "多尺度网络", "图注意力", "本文方法"],
            "series": [
                {
                    "name": "五折均值",
                    "values": [88.4, 91.7, 93.5, 96.4],
                    "error_y": [1.2, 0.9, 0.8, 0.5],
                }
            ],
        }
        res = figure_pgfplots.render_pgfplots(spec, self.root / "fig_bar_cjk", dpi=300)
        self.assertTrue(res["ok"], f"PGFPlots 中文 bar 编译失败：{res}")
        self.assertTrue(res["has_cjk"])
        self.assertEqual(res["pages"], 1)
        tex_text = Path(res["outputs"]["tex"]).read_text(encoding="utf-8")
        self.assertIn("\\usepackage{xeCJK}", tex_text)
        self.assertNotIn("symbolic x coords", tex_text)
        self.assertIn("xtick={0,1,2,3}", tex_text)
        self.assertTrue(Path(res["outputs"]["pdf"]).is_file())
        self.assertTrue(Path(res["outputs"]["png"]).is_file())

    # 3. 带 OLS 回归线与 R^2 标注的 scatter 图真编译
    def test_pgfplots_scatter_with_regression_r2(self) -> None:
        spec = {
            "type": "scatter",
            "title": "Feature Alignment vs. Downstream F1",
            "xlabel": "Alignment Score",
            "ylabel": "Macro F1 (%)",
            "regression": True,
            "series": [
                {
                    "name": "Evaluated Checkpoints",
                    "x": [0.42, 0.51, 0.58, 0.66, 0.73, 0.81, 0.88, 0.94],
                    "y": [76.2, 79.8, 82.4, 85.9, 88.1, 91.5, 94.0, 96.3],
                }
            ],
        }
        res = figure_pgfplots.render_pgfplots(spec, self.root / "fig_scatter_ols", dpi=300)
        self.assertTrue(res["ok"], f"PGFPlots scatter 编译失败：{res}")
        self.assertEqual(res["pages"], 1)
        snippet = Path(res["outputs"]["snippet_tex"]).read_text(encoding="utf-8")
        self.assertIn("$R^2 = 0.99", snippet)
        self.assertTrue(Path(res["outputs"]["pdf"]).is_file())
        self.assertTrue(Path(res["outputs"]["png"]).is_file())

    # 4. (a) 折线 + (b) 柱状双子图 groupplot 真编译
    def test_pgfplots_groupplot_two_panels(self) -> None:
        spec = {
            "type": "groupplot",
            "ncols": 2,
            "hsep_cm": 2.2,
            "vsep_cm": 2.2,
            "panels": [
                {
                    "type": "line",
                    "title": "Convergence Curve",
                    "xlabel": "Step (k)",
                    "ylabel": "Loss",
                    "x": [1, 2, 4, 8, 16],
                    "series": [
                        {"name": "Ours", "values": [1.45, 0.92, 0.54, 0.31, 0.19]},
                        {"name": "Base", "values": [1.52, 1.12, 0.78, 0.55, 0.42]},
                    ],
                },
                {
                    "type": "bar",
                    "title": "Ablation Study",
                    "xlabel": "Variant",
                    "ylabel": "Score (%)",
                    "categories": ["Full", "w/o Gate", "w/o Norm"],
                    "series": [{"name": "F1", "values": [96.2, 93.1, 91.4]}],
                },
            ],
        }
        res = figure_pgfplots.render_pgfplots(spec, self.root / "fig_groupplot", dpi=300)
        self.assertTrue(res["ok"], f"PGFPlots groupplot 编译失败：{res}")
        self.assertEqual(res["pages"], 1)
        snippet = Path(res["outputs"]["snippet_tex"]).read_text(encoding="utf-8")
        self.assertIn("{(a)}", snippet)
        self.assertIn("{(b)}", snippet)
        self.assertTrue(Path(res["outputs"]["pdf"]).is_file())
        self.assertTrue(Path(res["outputs"]["png"]).is_file())

    # 5. 从时序 CSV 直出 PGFPlots .tex + 真编译 PDF + PNG
    def test_pgfplots_from_csv_direct(self) -> None:
        csv_path = self.root / "latency_trend.csv"
        csv_path.write_text(
            "Year,Model-A,Model-B\n"
            "2021,18.2,24.5\n"
            "2022,15.4,21.8\n"
            "2023,12.1,19.2\n"
            "2024,9.6,17.0\n",
            encoding="utf-8",
        )
        res = figure_pgfplots.pgfplots_from_data(
            csv_path,
            self.root / "fig_from_csv",
            title="Inference Latency Trend",
            ylabel="Latency (ms)",
            dpi=300,
        )
        self.assertTrue(res["ok"], f"CSV 直出 PGFPlots 失败：{res}")
        self.assertEqual(res["chart_type"], "line")
        self.assertEqual(res["pages"], 1)
        self.assertTrue(Path(res["outputs"]["pdf"]).is_file())
        self.assertTrue(Path(res["outputs"]["png"]).is_file())

    # 6. 存量 Excel 双原生图抽取 + sheet/inplace 双模式无损升级
    def test_extract_and_upgrade_xlsx_charts_sheet_and_inplace(self) -> None:
        src_xlsx = _build_legacy_xlsx_with_two_charts(self.root / "legacy_report.xlsx")
        src_bytes_before = src_xlsx.read_bytes()

        extracted = data_to_chart.extract_xlsx_charts(src_xlsx)
        self.assertEqual(len(extracted), 2)
        self.assertEqual(extracted[0]["sheet_name"], "年度趋势")
        self.assertEqual(extracted[0]["raw_chart_type"], "lineChart")
        self.assertEqual(extracted[0]["categories"], ["2021", "2022", "2023", "2024", "2025"])
        self.assertEqual(len(extracted[0]["series"]), 2)
        self.assertAlmostEqual(extracted[0]["series"][0]["values"][-1], 34.2, places=2)

        self.assertEqual(extracted[1]["sheet_name"], "区域绩效")
        self.assertEqual(extracted[1]["raw_chart_type"], "barChart")
        self.assertEqual(extracted[1]["categories"], ["华东大区", "华南大区", "华北大区", "西南大区"])
        self.assertAlmostEqual(extracted[1]["series"][0]["values"][0], 124.5, places=2)

        # mode="sheet" + assets_dir
        out_sheet = self.root / "upgraded_sheet.xlsx"
        assets_dir = self.root / "xlsx_assets"
        res_sheet = data_to_chart.upgrade_xlsx_charts(
            src_xlsx,
            out_sheet,
            style="economist",
            mode="sheet",
            scale=2,
            assets_dir=assets_dir,
        )
        self.assertTrue(res_sheet["ok"])
        self.assertEqual(res_sheet["charts_found"], 2)
        self.assertEqual(res_sheet["charts_upgraded"], 2)
        self.assertEqual(src_xlsx.read_bytes(), src_bytes_before)

        wb_s = load_workbook(str(out_sheet), data_only=False)
        try:
            self.assertIn("出版级图表", wb_s.sheetnames)
            self.assertEqual(wb_s["年度趋势"]["D2"].value, "=B2+C2")
            self.assertEqual(wb_s["区域绩效"]["C2"].value, "=B2*1.05")
            self.assertEqual(len(wb_s["年度趋势"]._charts), 0)
            self.assertEqual(len(wb_s["区域绩效"]._charts), 0)
            self.assertEqual(len(wb_s["出版级图表"]._images), 2)
        finally:
            wb_s.close()

        self.assertEqual(len(list(assets_dir.glob("*.png"))), 2)
        self.assertEqual(len(list(assets_dir.glob("*.svg"))), 2)

        # mode="inplace"
        out_inplace = self.root / "upgraded_inplace.xlsx"
        res_in = data_to_chart.upgrade_xlsx_charts(
            src_xlsx,
            out_inplace,
            style="ft",
            mode="inplace",
            scale=2,
        )
        self.assertTrue(res_in["ok"])
        self.assertEqual(res_in["charts_upgraded"], 2)
        wb_i = load_workbook(str(out_inplace), data_only=False)
        try:
            self.assertEqual(wb_i["年度趋势"]["D6"].value, "=B6+C6")
            self.assertEqual(len(wb_i["年度趋势"]._charts), 0)
            self.assertEqual(len(wb_i["区域绩效"]._charts), 0)
            total_imgs = len(wb_i["年度趋势"]._images) + len(wb_i["区域绩效"]._images)
            self.assertEqual(total_imgs, 2)
        finally:
            wb_i.close()

    # 7. 严禁原地覆盖源 .xlsx
    def test_upgrade_xlsx_rejects_in_place_overwrite(self) -> None:
        src_xlsx = _build_legacy_xlsx_with_two_charts(self.root / "same_path.xlsx")
        with self.assertRaises(ValueError):
            data_to_chart.upgrade_xlsx_charts(src_xlsx, src_xlsx)

    # 8. CLI 子进程实测 data_to_chart.py upgrade-xlsx --json
    def test_data_to_chart_cli_upgrade_xlsx_json(self) -> None:
        src_xlsx = _build_legacy_xlsx_with_two_charts(self.root / "cli_src.xlsx")
        out_xlsx = self.root / "cli_out.xlsx"
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "data_to_chart.py"),
                "upgrade-xlsx",
                str(src_xlsx),
                "--out",
                str(out_xlsx),
                "--mode",
                "sheet",
                "--scale",
                "2",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["charts_found"], 2)
        self.assertEqual(payload["charts_upgraded"], 2)
        self.assertTrue(out_xlsx.is_file())

    # 9. CLI 子进程实测 figure_pgfplots.py list --json 与 render --no-compile --json
    def test_pgfplots_cli_list_and_render_json(self) -> None:
        proc_list = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS / "figure_pgfplots.py"), "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc_list.returncode, 0, proc_list.stderr)
        list_payload = json.loads(proc_list.stdout)
        self.assertTrue(list_payload["ok"])
        self.assertEqual(tuple(list_payload["chart_types"]), figure_pgfplots.PGFPLOTS_TYPES)

        spec_path = self.root / "quick_spec.json"
        spec_path.write_text(
            json.dumps(
                {
                    "type": "bar",
                    "title": "CLI Quick Bar",
                    "categories": ["A", "B", "C"],
                    "series": [{"name": "Metric", "values": [12.3, 18.6, 24.1]}],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        out_base = self.root / "cli_bar"
        proc_ren = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "figure_pgfplots.py"),
                "render",
                str(spec_path),
                "--out",
                str(out_base),
                "--no-compile",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc_ren.returncode, 0, proc_ren.stderr)
        ren_payload = json.loads(proc_ren.stdout)
        self.assertTrue(ren_payload["ok"])
        self.assertFalse(ren_payload["compiled"])
        self.assertTrue(Path(ren_payload["outputs"]["tex"]).is_file())
        self.assertTrue(Path(ren_payload["outputs"]["snippet_tex"]).is_file())

    # 10. yf_design.py 第 35 项子命令 pgfplots 注册与透传
    def test_yf_design_pgfplots_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES["pgfplots"], "figure_pgfplots.py")
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS / "yf_design.py"), "pgfplots", "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertIn("groupplot", payload["chart_types"])


if __name__ == "__main__":
    unittest.main()
