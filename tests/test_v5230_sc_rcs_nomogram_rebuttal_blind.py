"""v5.23.0 验收测试：单细胞 DotPlot / 限制性立方样条 RCS / 临床列线图 Nomogram + 审稿回复信 rebuttal（LaTeX/Tectonic + HTML/PDF）+ 双盲防泄密审计与无损脱敏。"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
from docx import Document as DocxDocument
from PIL import Image

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_chart  # noqa: E402
import figure_clinical_omics  # noqa: E402
import figure_composer  # noqa: E402
import latex_builder  # noqa: E402
import pdf_builder  # noqa: E402
import thesis_audit  # noqa: E402
import ui_audit  # noqa: E402


def _assert_non_blank_png(testcase: unittest.TestCase, png_path: Path) -> None:
    testcase.assertTrue(png_path.is_file(), f"缺少输出 PNG: {png_path}")
    testcase.assertGreater(png_path.stat().st_size, 4000, f"PNG 文件过小: {png_path}")
    with Image.open(png_path) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float32)
        testcase.assertGreater(float(np.std(arr)), 4.0, f"PNG 画面接近空白: {png_path}")


def _make_rebuttal_spec(blind_mode: str = "double-blind") -> dict:
    return {
        "title": "Nonlinear Dose-Response and Single-Cell Biomarker Discovery in Clinical Cohorts",
        "manuscript_id": "NATMED-2026-08421",
        "journal": "Nature Medicine",
        "date": "2026-12-28",
        "authors": ["Zhixing Lin", "Ming Zhao"],
        "affiliation": "Department of Biostatistics, Tsinghua University",
        "blind_mode": blind_mode,
        "cover_letter": [
            "Dear Editors and Reviewers, we sincerely thank you for the constructive feedback on our manuscript.",
            "We have carefully addressed every comment, added sensitivity analyses (p ≤ 0.001, effect ≥ 1.8 ± 0.2), and revised the manuscript accordingly.",
        ],
        "reviewers": [
            {
                "name": "Reviewer 1",
                "summary": "We appreciate Reviewer 1's insightful comments regarding statistical rigor and visualization clarity.",
                "points": [
                    {
                        "id": "R1.C1",
                        "comment": "Please clarify the knot placement strategy for the restricted cubic spline and report both P_overall and P_nonlinear.",
                        "response": "We now specify Harrell's 4-knot quantile placement (5th, 35th, 65th, 95th percentiles) and report exact LRT P_overall and P_nonlinear values.",
                        "revision": "Restricted cubic splines with four knots placed at the 5th, 35th, 65th, and 95th percentiles demonstrated significant nonlinearity (P_overall < 0.001, P_nonlinear = 0.004).",
                        "location": "Section 2.3, Page 5",
                        "status": "Revised",
                    },
                    {
                        "id": "R1.C2",
                        "comment": "Add a summary table mapping each comment to the revised manuscript location.",
                        "response": "We have included a structured Summary of Revisions table at the beginning of this response letter.",
                        "location": "Response Letter, Page 1",
                        "status": "Added",
                    },
                ],
            },
            {
                "name": "Reviewer 2",
                "summary": "We thank Reviewer 2 for the positive assessment of the clinical nomogram.",
                "points": [
                    {
                        "id": "R2.C1",
                        "comment": "Verify that the nomogram points scale aligns proportionally with regression coefficients.",
                        "response": "Confirmed: the predictor with the largest linear predictor span maps to 0–100 Points and all other predictors scale proportionally.",
                        "revision": "Figure 3C presents the rms-aligned clinical nomogram with 1-, 3-, and 5-year survival probability axes.",
                        "location": "Section 3.4, Page 9",
                        "status": "Clarified",
                    },
                ],
            },
        ],
    }


class V5230ScRcsNomogramRebuttalBlindTests(unittest.TestCase):
    """v5.23.0 模块四：3 类科研新图 + rebuttal 模板 + 双盲审计与脱敏 10 项验收测试。"""

    def test_01_dotplot_sc_grouped_and_transposed_render(self) -> None:
        """测试 1：dotplot_sc 含基因通路分组括号+双图例（0-1 自动归一化 + 0-100 + transpose）。"""
        self.assertIn("dotplot_sc", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES), 14)

        spec = {
            "type": "dotplot_sc",
            "title": "PBMC Single-Cell Marker Gene DotPlot",
            "cell_types": ["CD4+ T", "CD8+ T", "B Cell", "Monocyte", "NK Cell"],
            "genes": ["CD3D", "CD3E", "MS4A1", "CD79A", "LYZ", "S100A8", "NKG7"],
            "gene_groups": {
                "T cell": ["CD3D", "CD3E"],
                "B cell": ["MS4A1", "CD79A"],
                "Myeloid": ["LYZ", "S100A8"],
                "NK": ["NKG7"],
            },
            "pct_expressed": [
                [0.92, 0.88, 0.04, 0.03, 0.05, 0.02, 0.08],
                [0.86, 0.84, 0.03, 0.02, 0.04, 0.03, 0.45],
                [0.05, 0.04, 0.94, 0.91, 0.06, 0.04, 0.02],
                [0.03, 0.02, 0.04, 0.05, 0.96, 0.93, 0.05],
                [0.12, 0.10, 0.02, 0.02, 0.08, 0.05, 0.95],
            ],
            "mean_expression": [
                [2.4, 2.1, -0.6, -0.5, -0.7, -0.8, -0.3],
                [2.0, 1.9, -0.7, -0.6, -0.7, -0.7, 0.9],
                [-0.8, -0.7, 2.6, 2.4, -0.6, -0.7, -0.8],
                [-0.9, -0.8, -0.7, -0.6, 2.8, 2.5, -0.7],
                [-0.4, -0.5, -0.8, -0.8, -0.6, -0.7, 2.9],
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5230-dotplot-") as td:
            res = figure_chart.render_figure(spec, Path(td) / "dotplot_sc", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "dotplot_sc")
            self.assertEqual(st["n_cell_types"], 5)
            self.assertEqual(st["n_genes"], 7)
            self.assertAlmostEqual(st["max_pct"], 96.0, places=1)
            self.assertEqual(len(st["expr_range"]), 2)
            self.assertEqual(st["n_groups"], 4)

            spec_t = {**spec, "transpose": True}
            res_t = figure_chart.render_figure(spec_t, Path(td) / "dotplot_sc_t", formats=("png",), dpi=150)
            self.assertTrue(res_t["ok"])
            self.assertTrue(res_t["stats_results"][0]["transposed"])

    def test_02_rcs_spline_raw_logistic_continuous_and_prefit(self) -> None:
        """测试 2：rcs_spline 原始 Logistic/连续拟合计算真实 P_overall/P_nonlinear + 预拟合直绘。"""
        self.assertIn("rcs_spline", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        rng = np.random.default_rng(20261228)
        x = rng.normal(25.0, 5.0, size=260)
        # 构造明显 U 型非线性风险（BMI 偏低与偏高均升高风险）
        logits = -1.6 + 0.08 * (x - 24.0) ** 2
        probs = 1.0 / (1.0 + np.exp(-np.clip(logits, -10, 10)))
        y_bin = (rng.uniform(size=len(x)) < probs).astype(float)
        y_cont = 10.0 + 0.12 * (x - 24.0) ** 2 + rng.normal(0.0, 1.2, size=len(x))

        with tempfile.TemporaryDirectory(prefix="yf-v5230-rcs-") as td:
            # 1) Logistic 二分类拟合
            res_bin = figure_chart.render_figure(
                {
                    "type": "rcs_spline",
                    "title": "BMI vs. Cardiovascular Event (RCS Logistic)",
                    "xlabel": "Body Mass Index (kg/m²)",
                    "x": x.tolist(),
                    "y": y_bin.tolist(),
                    "n_knots": 4,
                },
                Path(td) / "rcs_logistic",
                formats=("png", "pdf"),
                dpi=150,
            )
            self.assertTrue(res_bin["ok"])
            _assert_non_blank_png(self, Path(res_bin["outputs"]["png"]))
            st_bin = res_bin["stats_results"][0]
            self.assertEqual(st_bin["kind"], "rcs_spline")
            self.assertEqual(st_bin["n_samples"], 260)
            self.assertEqual(st_bin["n_knots"], 4)
            self.assertLess(st_bin["p_overall"], 0.01)
            self.assertLess(st_bin["p_nonlinear"], 0.05)

            # 2) 连续结局 OLS 拟合
            res_cont = figure_chart.render_figure(
                {
                    "type": "rcs_spline",
                    "title": "BMI vs. Biomarker Level (RCS OLS)",
                    "x": x.tolist(),
                    "y": y_cont.tolist(),
                    "n_knots": 4,
                },
                Path(td) / "rcs_linear",
                formats=("png",),
                dpi=150,
            )
            self.assertTrue(res_cont["ok"])
            st_cont = res_cont["stats_results"][0]
            self.assertLess(st_cont["p_overall"], 0.001)
            self.assertLess(st_cont["p_nonlinear"], 0.001)

            # 3) 预拟合曲线直绘
            xg = np.linspace(15.0, 38.0, 60)
            est = np.exp(0.015 * (xg - 24.0) ** 2)
            res_pre = figure_chart.render_figure(
                {
                    "type": "rcs_spline",
                    "title": "Pre-fitted RCS Hazard Ratio",
                    "x_grid": xg.tolist(),
                    "estimate": est.tolist(),
                    "ci_low": (est * 0.82).tolist(),
                    "ci_high": (est * 1.22).tolist(),
                    "x_samples": x.tolist(),
                    "ref_x": 24.0,
                    "ref_value": 1.0,
                    "p_overall": 0.0002,
                    "p_nonlinear": 0.0031,
                },
                Path(td) / "rcs_prefit",
                formats=("png",),
                dpi=150,
            )
            self.assertTrue(res_pre["ok"])
            _assert_non_blank_png(self, Path(res_pre["outputs"]["png"]))
            self.assertEqual(res_pre["stats_results"][0]["mode"], "prefit")

    def test_03_nomogram_continuous_categorical_logistic_and_cox(self) -> None:
        """测试 3：nomogram 支持连续+分类预测变量 0-100 等比例对齐与 Logistic/Cox 生存概率轴。"""
        self.assertIn("nomogram", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        predictors = [
            {"name": "Age (years)", "coef": 0.045, "range": [30, 80], "step": 10},
            {"name": "Tumor Size (cm)", "coef": 0.35, "range": [1.0, 8.0], "ticks": [1, 2, 4, 6, 8]},
            {
                "name": "Lymph Node Stage",
                "coef": 0.85,
                "levels": [
                    {"label": "N0", "value": 0},
                    {"label": "N1", "value": 1},
                    {"label": "N2", "value": 2},
                ],
            },
            {
                "name": "Sex",
                "coef": 0.32,
                "levels": [{"label": "Female", "value": 0}, {"label": "Male", "value": 1}],
            },
        ]
        with tempfile.TemporaryDirectory(prefix="yf-v5230-nomo-") as td:
            res_cox = figure_chart.render_figure(
                {
                    "type": "nomogram",
                    "title": "Clinical Survival Nomogram (Cox Model)",
                    "predictors": predictors,
                    "intercept": -4.6,
                    "kind": "cox",
                    "baseline_surv": {"1-Year Survival": 0.91, "3-Year Survival": 0.78, "5-Year Survival": 0.65},
                },
                Path(td) / "nomogram_cox",
                formats=("png", "pdf"),
                dpi=150,
            )
            self.assertTrue(res_cox["ok"])
            _assert_non_blank_png(self, Path(res_cox["outputs"]["png"]))
            st = res_cox["stats_results"][0]
            self.assertEqual(st["kind"], "nomogram")
            self.assertEqual(st["n_predictors"], 4)
            self.assertGreater(st["max_total_points"], 100.0)
            self.assertGreater(st["points_per_unit"], 0.0)
            self.assertEqual(len(st["outcome_scales"]), 3)

            res_log = figure_chart.render_figure(
                {
                    "type": "nomogram",
                    "title": "Diagnostic Risk Nomogram (Logistic)",
                    "predictors": predictors,
                    "intercept": -5.2,
                    "kind": "logistic",
                },
                Path(td) / "nomogram_logistic",
                formats=("png",),
                dpi=150,
            )
            self.assertTrue(res_log["ok"])
            _assert_non_blank_png(self, Path(res_log["outputs"]["png"]))

    def test_04_three_new_panels_in_figure_composer_pdf_and_png(self) -> None:
        """测试 4：dotplot_sc / rcs_spline / nomogram 全部单 ax 接入 figure_composer.py 复合组图导出 PDF+PNG。"""
        rng = np.random.default_rng(7)
        x = rng.normal(24.0, 4.5, size=120)
        y = 5.0 + 0.1 * (x - 24.0) ** 2 + rng.normal(0.0, 1.0, size=120)
        comp_spec = {
            "journal": "nature-double",
            "title": "v5.23.0 Integrated Clinical & Single-Cell Multi-Panel Figure",
            "grid": {"rows": 1, "cols": 3},
            "panels": [
                {
                    "tag": "a",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "dotplot_sc",
                            "title": "Marker DotPlot",
                            "cell_types": ["T cell", "B cell", "Mono"],
                            "genes": ["CD3D", "MS4A1", "LYZ"],
                            "pct_expressed": [[90, 5, 5], [4, 92, 6], [3, 4, 95]],
                            "mean_expression": [[2.2, -0.5, -0.6], [-0.5, 2.4, -0.5], [-0.6, -0.6, 2.6]],
                        }],
                    },
                },
                {
                    "tag": "b",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "rcs_spline",
                            "title": "RCS Dose-Response",
                            "x": x.tolist(),
                            "y": y.tolist(),
                            "n_knots": 4,
                        }],
                    },
                },
                {
                    "tag": "c",
                    "row": 0,
                    "col": 2,
                    "chart_spec": {
                        "panels": [{
                            "type": "nomogram",
                            "title": "Risk Nomogram",
                            "predictors": [
                                {"name": "Age", "coef": 0.05, "range": [30, 80]},
                                {"name": "Stage", "coef": 0.9, "levels": [{"label": "I", "value": 0}, {"label": "II", "value": 1}]},
                            ],
                            "intercept": -3.2,
                        }],
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5230-comp-") as td:
            res = figure_composer.compose_figure(comp_spec, Path(td) / "v5230_composite", formats=("png", "pdf"))
            self.assertTrue(res["ok"], res)
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            pdf_p = Path(res["outputs"]["pdf"])
            self.assertTrue(pdf_p.is_file())
            self.assertGreater(pdf_p.stat().st_size, 5000)

    def test_05_rebuttal_latex_double_and_single_blind_and_tectonic_compile(self) -> None:
        """测试 5：latex_builder.py rebuttal 模板支持双盲/单盲模式、索引总表、安全符号转义与 Tectonic 真编译 PDF。"""
        self.assertIn("rebuttal", latex_builder.TEMPLATES)
        self.assertGreaterEqual(len(latex_builder.TEMPLATES), 17)

        spec_db = _make_rebuttal_spec("double-blind")
        spec_sb = _make_rebuttal_spec("single-blind")
        with tempfile.TemporaryDirectory(prefix="yf-v5230-reb-tex-") as td:
            td_p = Path(td)
            gen_db = latex_builder.generate_latex_project(spec_db, td_p / "db", template="rebuttal")
            self.assertTrue(gen_db["ok"], gen_db["lint"])
            self.assertEqual(gen_db["lint"]["issues"], [])
            self.assertEqual(gen_db["lint"]["warnings"], [])
            tex_db = Path(gen_db["tex"]).read_text(encoding="utf-8")
            self.assertIn("Anonymous Authors", tex_db)
            self.assertNotIn("Zhixing Lin", tex_db)
            self.assertNotIn("Tsinghua University", tex_db)
            self.assertIn(r"\toprule", tex_db)
            self.assertIn("R1.C1", tex_db)
            self.assertIn(r"\rebcomment{", tex_db)
            self.assertIn(r"\rebrevision{", tex_db)
            self.assertIn(r"$\le$", tex_db)
            self.assertIn(r"$\pm$", tex_db)

            gen_sb = latex_builder.generate_latex_project(spec_sb, td_p / "sb", template="rebuttal")
            self.assertTrue(gen_sb["ok"], gen_sb["lint"])
            tex_sb = Path(gen_sb["tex"]).read_text(encoding="utf-8")
            self.assertIn("Zhixing Lin", tex_sb)
            self.assertIn("Tsinghua University", tex_sb)

            engine, _ = latex_builder.detect_tex_engine(REPO)
            if not engine:
                self.skipTest("未检测到本机 LaTeX 编译器")
            comp = latex_builder.compile_latex(Path(gen_db["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            pdf_p = Path(comp["output"])
            self.assertTrue(pdf_p.is_file())
            with pymupdf.open(pdf_p) as doc:
                self.assertGreaterEqual(doc.page_count, 1)
                full_txt = "\n".join(pg.get_text("text") for pg in doc)
            self.assertIn("Anonymous Authors", full_txt)
            self.assertIn("NATMED-2026-08421", full_txt)
            self.assertIn("R1.C1", full_txt)

    def test_06_rebuttal_pdf_builder_single_source_html_and_pdf(self) -> None:
        """测试 6：pdf_builder.py rebuttal 模板同源渲染零 CDN HTML 与 A4 打印 PDF。"""
        spec = _make_rebuttal_spec("double-blind")
        with tempfile.TemporaryDirectory(prefix="yf-v5230-reb-html-") as td:
            out_pdf = Path(td) / "rebuttal.pdf"
            res = pdf_builder.build_paper_pdf(spec, out_pdf, template="rebuttal")
            self.assertTrue(res["ok"], res)
            html_txt = Path(res["html"]).read_text(encoding="utf-8")
            self.assertIn("Anonymous Authors", html_txt)
            self.assertNotIn("Zhixing Lin", html_txt)
            self.assertIn("Summary of Revisions", html_txt)
            self.assertIn("R1.C1", html_txt)
            self.assertIn("@media print", html_txt)
            self.assertNotIn("https://cdn.", html_txt)
            self.assertTrue(out_pdf.is_file())
            with pymupdf.open(out_pdf) as doc:
                self.assertGreaterEqual(doc.page_count, 1)
                pdf_txt = "\n".join(pg.get_text("text") for pg in doc)
            self.assertIn("NATMED-2026-08421", pdf_txt)
            self.assertIn("R2.C1", pdf_txt)

    def test_07_audit_double_blind_docx_and_html_ui_audit_zero_error(self) -> None:
        """测试 7：audit_double_blind 检出 DOCX 元数据/正文/页眉泄密，且离线 HTML 报告过 ui_audit 0 Error。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5230-blind-docx-") as td:
            td_p = Path(td)
            docx_p = td_p / "leaky.docx"
            doc = DocxDocument()
            doc.core_properties.author = "张三"
            doc.core_properties.last_modified_by = "李四"
            doc.add_heading("Clinical Prediction Study", level=1)
            doc.add_paragraph("Contact: zhangsan@tsinghua.edu.cn. Code: https://github.com/zhangsan/clinical-rcs")
            doc.add_paragraph("Supported by NSFC Grant No. 62670001 at 清华大学.")
            doc.add_paragraph("Acknowledgements")
            doc.add_paragraph("We thank Prof. Wang for helpful discussions.")
            doc.sections[0].header.paragraphs[0].text = "Tsinghua University Preprint"
            doc.save(str(docx_p))

            html_p = td_p / "blind_report.html"
            rep = thesis_audit.audit_double_blind(
                docx_p,
                sensitive_terms=["张三", "清华大学", "Tsinghua University"],
                report_html=html_p,
            )
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["file_type"], "docx")
            self.assertGreaterEqual(len(rep["metadata_leaks"]), 2)
            self.assertGreaterEqual(len(rep["content_leaks"]), 5)
            codes = {f["code"] for f in rep["findings"]}
            self.assertIn("BLIND_EMAIL", codes)
            self.assertIn("BLIND_REPO_OR_PROFILE", codes)
            self.assertIn("BLIND_FUNDING", codes)
            self.assertIn("BLIND_ACKNOWLEDGEMENTS", codes)
            self.assertIn("BLIND_SENSITIVE_TERM", codes)
            self.assertTrue(html_p.is_file())

            ui_findings = ui_audit.audit_file(html_p)
            ui_errors = [f for f in ui_findings if f.get("severity") == "error"]
            self.assertEqual(ui_errors, [], ui_errors)

    def test_08_anonymize_docx_and_tex_and_reject_overwrite(self) -> None:
        """测试 8：anonymize_paper 对 DOCX 与 TEX 无损脱敏、校验拒覆盖原稿且脱敏后风险骤降为 0。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5230-anon-") as td:
            td_p = Path(td)
            # DOCX
            docx_src = td_p / "orig.docx"
            doc = DocxDocument()
            doc.core_properties.author = "Zhixing Lin"
            doc.core_properties.last_modified_by = "Zhixing Lin"
            doc.add_paragraph("Author email: lin@example.edu.cn, repo https://github.com/zlin/proj")
            doc.add_paragraph("Funded by NSFC 62670001 at Tsinghua University.")
            doc.add_paragraph("Acknowledgements")
            doc.save(str(docx_src))

            with self.assertRaises(ValueError):
                thesis_audit.anonymize_paper(docx_src, docx_src)

            docx_out = td_p / "blind.docx"
            res_d = thesis_audit.anonymize_paper(
                docx_src,
                docx_out,
                sensitive_terms=["Zhixing Lin", "Tsinghua University"],
            )
            self.assertTrue(res_d["ok"])
            self.assertGreater(res_d["before_risks"], 0)
            self.assertEqual(res_d["after_risks"], 0, res_d["after_report"])
            self.assertGreater(res_d["replacements_made"], 0)

            # TEX
            tex_src = td_p / "orig.tex"
            tex_src.write_text(
                "\\documentclass{article}\n"
                "\\title{Test}\n"
                "\\author{Zhixing Lin}\n"
                "\\affiliation{Tsinghua University}\n"
                "\\begin{document}\n"
                "Email: lin@example.edu.cn, https://orcid.org/0000-0001-2345-6789\n"
                "Supported by NSFC Grant No. 82401234.\n"
                "\\section*{Acknowledgements}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            tex_out = td_p / "blind.tex"
            res_t = thesis_audit.anonymize_paper(
                tex_src,
                tex_out,
                sensitive_terms=["Zhixing Lin", "Tsinghua University"],
            )
            self.assertGreater(res_t["before_risks"], 0)
            self.assertEqual(res_t["after_risks"], 0, res_t["after_report"])
            self.assertIn(r"\author{Anonymous Authors}", tex_out.read_text(encoding="utf-8"))

    def test_09_audit_and_anonymize_pdf_metadata_and_manual_pages(self) -> None:
        """测试 9：PDF 双盲审计检出元数据与正文泄密，anonymize 清空 PDF 元数据并返回待回源页码清单。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5230-pdf-") as td:
            td_p = Path(td)
            pdf_src = td_p / "leaky.pdf"
            with pymupdf.open() as d:
                pg = d.new_page()
                pg.insert_text((72, 72), "Author: Dr. Alice Chen\nEmail: alice@uni.edu\nGrant No. 998877")
                d.set_metadata({"author": "Alice Chen", "creator": "Alice Workstation", "keywords": "AliceLab"})
                d.save(str(pdf_src))

            rep_before = thesis_audit.audit_double_blind(pdf_src, sensitive_terms=["Alice Chen"])
            self.assertFalse(rep_before["ok"])
            self.assertGreaterEqual(len(rep_before["metadata_leaks"]), 2)

            pdf_out = td_p / "blind.pdf"
            res = thesis_audit.anonymize_paper(pdf_src, pdf_out, sensitive_terms=["Alice Chen"])
            self.assertEqual(res["after_report"]["metadata_leaks"], [])
            self.assertIn(1, res["manual_source_pages"])
            self.assertLess(res["after_risks"], res["before_risks"])

    def test_10_thesis_audit_cli_blind_audit_and_anonymize_passthrough(self) -> None:
        """测试 10：thesis_audit.py blind-audit 与 anonymize CLI 子命令端到端透传正常。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5230-cli-") as td:
            td_p = Path(td)
            tex_src = td_p / "paper.tex"
            tex_src.write_text(
                "\\author{张三}\nEmail: zhangsan@pku.edu.cn\n国家自然科学基金 123456\n",
                encoding="utf-8",
            )
            html_out = td_p / "cli_blind.html"
            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                rc1 = thesis_audit.main([
                    "blind-audit",
                    str(tex_src),
                    "--terms",
                    "张三,北京大学",
                    "--report-html",
                    str(html_out),
                    "--json",
                ])
            self.assertEqual(rc1, 1)
            payload1 = json.loads(buf1.getvalue())
            self.assertFalse(payload1["ok"])
            self.assertTrue(html_out.is_file())

            tex_out = td_p / "paper_blind.tex"
            rep_json = td_p / "anon_report.json"
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = thesis_audit.main([
                    "anonymize",
                    str(tex_src),
                    "--out",
                    str(tex_out),
                    "--terms",
                    "张三,北京大学",
                    "--report-json",
                    str(rep_json),
                    "--json",
                ])
            self.assertEqual(rc2, 0)
            payload2 = json.loads(buf2.getvalue())
            self.assertEqual(payload2["after_risks"], 0)
            self.assertTrue(rep_json.is_file())


if __name__ == "__main__":
    unittest.main()
