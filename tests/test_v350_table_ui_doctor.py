"""yf-design v3.5.0 第二波单测：XLSX 反向抽取三线表（含公式回退）、两级分组表头 header_groups、UI 深色模式真渲染审计与 setup_runtime --doctor 自检。"""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import setup_runtime
import table_builder
import ui_audit


class V350TableUiDoctorTests(unittest.TestCase):
    def test_xlsx_reverse_extract_formula_fallback_and_booktabs_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            xlsx_path = root / "ablation.xlsx"
            wb = Workbook()
            ws = wb.active
            ws.title = "消融实验"
            # 前导空行 + 空列 + 合并标题行 + 表头 + 含未缓存公式的数据行 + 尾部空行
            ws.cell(row=2, column=2, value="表 1 模块消融与推理效率对比")
            ws.merge_cells("B2:D2")
            ws.cell(row=3, column=2, value="配置")
            ws.cell(row=3, column=3, value="准确率(%)")
            ws.cell(row=3, column=4, value="时延(ms)")
            ws.cell(row=4, column=2, value="基线")
            ws.cell(row=4, column=3, value=88.5)
            ws.cell(row=4, column=4, value=21.0)
            ws.cell(row=5, column=2, value="完整版")
            ws.cell(row=5, column=3, value=95.2)
            ws.cell(row=5, column=4, value=14.3)
            ws.cell(row=6, column=2, value="均值")
            ws.cell(row=6, column=3, value="=AVERAGE(C4:C5)")
            ws.cell(row=6, column=4, value="=AVERAGE(D4:D5)")
            ws.cell(row=8, column=2, value=None)
            wb.save(xlsx_path)

            extracted = table_builder._load_xlsx_sheet(xlsx_path, sheet_name="消融实验")
            self.assertEqual(extracted["title"], "表 1 模块消融与推理效率对比")
            self.assertEqual(extracted["headers"], ["配置", "准确率(%)", "时延(ms)"])
            self.assertEqual(len(extracted["rows"]), 3)
            self.assertEqual(extracted["formula_fallback_count"], 2)
            self.assertEqual(extracted["rows"][2][1], "=AVERAGE(C4:C5)")

            tex_out = root / "tab1.tex"
            buf_tex = StringIO()
            with redirect_stdout(buf_tex):
                rc = table_builder.main([
                    "xlsx-to-booktabs",
                    str(xlsx_path),
                    "--sheet",
                    "消融实验",
                    "--format",
                    "latex",
                    "--label",
                    "tab:ablation",
                    "--out",
                    str(tex_out),
                ])
            self.assertEqual(rc, 0)
            tex_text = tex_out.read_text(encoding="utf-8")
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\midrule", tex_text)
            self.assertIn(r"\bottomrule", tex_text)
            self.assertIn("表 1 模块消融与推理效率对比", tex_text)
            self.assertIn("=AVERAGE(C4:C5)", tex_text)

            buf_md = StringIO()
            with redirect_stdout(buf_md):
                rc_md = table_builder.main(["booktabs", str(xlsx_path), "--sheet", "消融实验", "--format", "markdown"])
            self.assertEqual(rc_md, 0)
            self.assertIn("| 配置 | 准确率(%) | 时延(ms) |", buf_md.getvalue())

            buf_html = StringIO()
            with redirect_stdout(buf_html):
                rc_html = table_builder.main(["xlsx-to-booktabs", str(xlsx_path), "--format", "html"])
            self.assertEqual(rc_html, 0)
            self.assertIn('<figure class="yf-booktabs">', buf_html.getvalue())

    def test_header_groups_xlsx_latex_html_markdown_and_invalid_span(self) -> None:
        headers = ["模型", "Top-1(%)", "F1(%)", "时延(ms)", "显存(GB)"]
        groups = [
            {"label": "", "span": 1},
            {"label": "精度指标", "span": 2},
            {"label": "效率指标", "span": 2},
        ]
        rows = [
            ["ResNet-50", 76.5, 75.8, 12.4, 2.1],
            ["本文模型", 82.9, 82.3, 9.8, 1.8],
        ]

        with tempfile.TemporaryDirectory() as td:
            out_xlsx = Path(td) / "grouped.xlsx"
            spec = {
                "palette": "academic-paper",
                "sheets": [{
                    "name": "综合评测",
                    "title": "主实验结果",
                    "header_groups": groups,
                    "headers": headers,
                    "rows": rows,
                    "chart": {"type": "bar", "title": "指标对比", "value_cols": [2, 3]},
                }],
            }
            res = table_builder.build_xlsx(spec, out_xlsx)
            self.assertTrue(res["ok"], res)
            wb = load_workbook(out_xlsx, data_only=False)
            ws = wb["综合评测"]
            merged_ranges = {str(r) for r in ws.merged_cells.ranges}
            # Row 1: title (A1:E1), Row 2: group headers (B2:C2, D2:E2), Row 3: sub-headers
            self.assertIn("B2:C2", merged_ranges)
            self.assertIn("D2:E2", merged_ranges)
            self.assertEqual(ws["B2"].value, "精度指标")
            self.assertEqual(ws["D2"].value, "效率指标")
            self.assertEqual(ws["A3"].value, "模型")
            self.assertEqual(ws.freeze_panes, "A4")
            self.assertEqual(len(ws._charts), 1)

        tex = table_builder.export_academic_table(headers, rows, header_groups=groups, fmt="latex")
        self.assertIn(r"\multicolumn{2}{c}{\textbf{精度指标}}", tex)
        self.assertIn(r"\multicolumn{2}{c}{\textbf{效率指标}}", tex)
        self.assertIn(r"\cmidrule(lr){2-3}", tex)
        self.assertIn(r"\cmidrule(lr){4-5}", tex)

        html_out = table_builder.export_academic_table(headers, rows, header_groups=groups, fmt="html")
        self.assertIn('<th colspan="2">精度指标</th>', html_out)
        self.assertIn('<th colspan="2">效率指标</th>', html_out)

        md_out = table_builder.export_academic_table(headers, rows, header_groups=groups, fmt="markdown")
        self.assertIn("精度指标 / Top-1(%)", md_out)
        self.assertIn("效率指标 / 显存(GB)", md_out)

        bad_groups = [{"label": "仅两列", "span": 2}]
        with self.assertRaises(ValueError):
            table_builder.export_academic_table(headers, rows, header_groups=bad_groups, fmt="latex")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                table_builder.build_xlsx({"headers": headers, "header_groups": bad_groups, "rows": rows}, Path(td) / "bad.xlsx")

    def test_ui_audit_dark_mode_low_contrast_and_compliant_dual_theme(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad_dark_html = root / "bad_dark.html"
            bad_dark_html.write_text(
                """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  :root { color-scheme: light dark; }
  body { margin: 0; padding: 24px; font-size: 16px; background: #ffffff; color: #1a1a1a; }
  button { min-width: 44px; min-height: 36px; background: #1f5e51; color: #ffffff; border: none; }
  @media (prefers-color-scheme: dark) {
    body { background: #141414; color: #242424; }
  }
</style>
</head>
<body>
  <main>
    <h1>深色对比度缺陷测试页</h1>
    <p>这段正文在深色模式下接近背景色，应被深色渲染审计拦截。</p>
    <button type="button">确认操作</button>
  </main>
</body>
</html>""",
                encoding="utf-8",
            )
            bad_res = ui_audit.audit_rendered_html(bad_dark_html, out_dir=root / "bad_out", check_dark=True)
            self.assertFalse(bad_res["ok"])
            self.assertTrue(bad_res["metrics"]["dark_mode_responded"])
            dark_codes = {f["code"] for f in bad_res["findings"] if f["severity"] == "error"}
            self.assertIn("dark-mode-low-contrast", dark_codes)
            self.assertTrue((root / "bad_out" / "desktop-1440-dark.png").is_file())
            self.assertTrue((root / "bad_out" / "narrow-320-dark.png").is_file())

            good_dual_html = root / "good_dual.html"
            good_dual_html.write_text(
                """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  :root { color-scheme: light dark; }
  body { margin: 0; padding: 24px; font-size: 16px; background: #f8f9fa; color: #16181a; }
  button { min-width: 48px; min-height: 36px; background: #1f5e51; color: #ffffff; border: none; }
  @media (prefers-color-scheme: dark) {
    body { background: #121517; color: #edf1f4; }
    button { background: #2d7a69; color: #ffffff; }
  }
</style>
</head>
<body>
  <main>
    <h1>深浅双合规界面</h1>
    <p>浅色与深色模式均保持高对比度且无横向溢出。</p>
    <button type="button">提交</button>
  </main>
</body>
</html>""",
                encoding="utf-8",
            )
            good_res = ui_audit.audit_rendered_html(good_dual_html, out_dir=root / "good_out", check_dark=True)
            self.assertTrue(good_res["ok"], good_res["findings"])
            self.assertTrue(good_res["metrics"]["dark_mode_responded"])

            light_only_html = root / "light_only.html"
            light_only_html.write_text(
                """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  body { margin: 0; padding: 24px; font-size: 16px; background: #ffffff; color: #1a1a1a; }
</style>
</head>
<body><p>纯浅色静态页面不应触发深色报错。</p></body>
</html>""",
                encoding="utf-8",
            )
            light_res = ui_audit.audit_rendered_html(light_only_html, out_dir=root / "light_out", check_dark=True)
            self.assertTrue(light_res["ok"], light_res["findings"])
            self.assertFalse(light_res["metrics"]["dark_mode_responded"])

    def test_setup_runtime_doctor_readonly_and_never_leaks_api_key(self) -> None:
        fake_secret = "AIzaSyTestSecretTokenNeverExpose987654"
        with tempfile.TemporaryDirectory() as td:
            stdout = StringIO()
            with (
                patch.dict(os.environ, {"GEMINI_API_KEY": fake_secret}, clear=False),
                patch.object(setup_runtime.venv, "create") as mock_venv,
                patch.object(setup_runtime.subprocess, "run") as mock_run,
                redirect_stdout(stdout),
            ):
                rc = setup_runtime.main([td, "--doctor", "--json"])
                direct = setup_runtime.run_doctor(Path(td))

            mock_venv.assert_not_called()
            mock_run.assert_not_called()
            self.assertEqual(rc, 0)
            raw_out = stdout.getvalue()
            self.assertNotIn(fake_secret, raw_out)
            parsed = json.loads(raw_out)
            for payload in (parsed, direct):
                self.assertIn("python", payload)
                self.assertIn("packages", payload)
                self.assertIn("binaries", payload)
                self.assertIn("env", payload)
                self.assertIn("capabilities", payload)
                self.assertTrue(payload["env"]["GEMINI_API_KEY_configured"])
                self.assertEqual(set(payload["env"].keys()), {"GEMINI_API_KEY_configured"})
                for pkg in (
                    "playwright", "python-docx", "openpyxl", "PyMuPDF", "matplotlib",
                    "psd-tools", "opencv-python-headless", "rembg", "reportlab", "Pillow", "google-genai",
                ):
                    self.assertIn(pkg, payload["packages"])
                for b in ("pandoc", "soffice", "tectonic", "xelatex"):
                    self.assertIn(b, payload["binaries"])
                for cap in (
                    "poster_2k_psd", "docx_omml", "xlsx_tables", "pdf_publish",
                    "latex_compile", "scientific_figures", "ui_render_audit", "cutout_psd", "ai_api",
                ):
                    self.assertIn(cap, payload["capabilities"])
                    self.assertIsInstance(payload["capabilities"][cap], bool)


if __name__ == "__main__":
    unittest.main()
