"""v5.18.0 M1 验收测试：临床/社科基线 Table 1 四端自动导出 + 3 类顶刊科研新图（chord_circos / manhattan_qq / dca_calibration）与单 ax 复合组图兼容性。"""
from __future__ import annotations

import csv
import io
import json
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
from docx import Document as DocxDocument
from openpyxl import load_workbook
from PIL import Image
from scipy import stats as sp_stats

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
import stats_engine  # noqa: E402


def _assert_non_blank_png(testcase: unittest.TestCase, png_path: Path) -> None:
    testcase.assertTrue(png_path.is_file(), f"缺少输出 PNG: {png_path}")
    testcase.assertGreater(png_path.stat().st_size, 5000, f"PNG 文件过小: {png_path}")
    with Image.open(png_path) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float32)
        testcase.assertGreater(float(np.std(arr)), 4.0, f"PNG 画面接近空白: {png_path}")


def _make_clinical_rows() -> list[dict[str, object]]:
    """构造含正态连续（Age）、偏态连续（CRP）、2x2 稀疏分类（RareEvent -> Fisher）、多分类（Stage -> Chi2）、ID 与缺失值的模拟临床队列。"""
    rng = np.random.default_rng(20261227)
    rows: list[dict[str, object]] = []
    n_ctrl, n_trt = 45, 45
    age_ctrl = rng.normal(58.0, 9.5, size=n_ctrl)
    age_trt = rng.normal(63.2, 10.1, size=n_trt)
    # 强右偏指数分布，确保 Shapiro-Wilk p < 0.05
    crp_ctrl = rng.exponential(scale=8.0, size=n_ctrl) + 1.0
    crp_trt = rng.exponential(scale=22.0, size=n_trt) + 1.0

    stages = ["Stage I", "Stage II", "Stage III"]
    for i in range(n_ctrl):
        rows.append({
            "PatientID": f"PT-{i + 1:04d}",
            "Arm": "Control",
            "Age": "" if i in (0, 1) else round(float(age_ctrl[i]), 1),
            "CRP": round(float(crp_ctrl[i]), 2),
            "RareEvent": "Yes" if i < 2 else "No",
            "Stage": stages[i % 3],
        })
    for j in range(n_trt):
        rows.append({
            "PatientID": f"PT-{n_ctrl + j + 1:04d}",
            "Arm": "Treatment",
            "Age": "" if j == 0 else round(float(age_trt[j]), 1),
            "CRP": round(float(crp_trt[j]), 2),
            "RareEvent": "Yes" if j < 6 else "No",
            "Stage": stages[(j + (1 if j < 20 else 0)) % 3],
        })
    return rows


class V5180Table1AndChartsTests(unittest.TestCase):
    def test_01_table1_shapiro_auto_routing_fisher_chi2_smd_and_missing(self) -> None:
        """测试 1：build_table1 自动跳过样本 ID、Shapiro-Wilk 分流正态/偏态、2×2 稀疏触发 Fisher、多分类触发 Chi-square、缺失计数与 SMD 精准。"""
        rows = _make_clinical_rows()
        res = stats_engine.build_table1(rows, group_col="Arm")
        self.assertTrue(res["ok"])
        self.assertEqual(res["overall_n"], 90)
        self.assertNotIn("PatientID", res["variables"])

        age = res["variables"]["Age"]
        self.assertEqual(age["kind"], "continuous")
        self.assertFalse(age["nonnormal"])
        self.assertEqual(age["test"], "Welch t-test")
        self.assertEqual(age["missing"], 3)
        self.assertIn("±", age["overall"])
        self.assertIsNotNone(age["smd"])
        self.assertGreater(age["smd"], 0.10)
        self.assertIn("Age", res["imbalanced_vars"])

        crp = res["variables"]["CRP"]
        self.assertEqual(crp["kind"], "continuous")
        self.assertTrue(crp["nonnormal"])
        self.assertEqual(crp["test"], "Mann-Whitney U")
        self.assertIn("[", crp["overall"])
        self.assertIn("]", crp["overall"])

        rare = res["variables"]["RareEvent"]
        self.assertEqual(rare["kind"], "categorical")
        self.assertEqual(rare["test"], "Fisher's exact")
        self.assertIn("Yes", rare["levels"])

        stage = res["variables"]["Stage"]
        self.assertEqual(stage["kind"], "categorical")
        self.assertEqual(stage["test"], "Chi-square")
        self.assertEqual(len(stage["levels"]), 3)

    def test_02_table1_four_format_exports_and_cli_json(self) -> None:
        """测试 2：build_table1 四端直出（md/tex/docx/xlsx）可回读验证 + CLI `stats_engine.py table1 --json`。"""
        rows = _make_clinical_rows()
        with tempfile.TemporaryDirectory(prefix="yf-v5180-t1-") as td:
            td_path = Path(td)
            csv_path = td_path / "cohort.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            out_dir = td_path / "table1_out"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = stats_engine.main([
                    "table1",
                    str(csv_path),
                    "--group-col",
                    "Arm",
                    "--title",
                    "Table 1. Baseline Clinical Characteristics",
                    "--out-dir",
                    str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertTrue({"markdown", "latex", "docx", "xlsx"}.issubset(set(payload["files"].keys())))

            md_text = Path(payload["files"]["markdown"]).read_text(encoding="utf-8")
            self.assertIn("Baseline Clinical Characteristics", md_text)
            self.assertIn("SMD > 0.10", md_text)

            tex_text = Path(payload["files"]["latex"]).read_text(encoding="utf-8")
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\midrule", tex_text)
            self.assertIn(r"\bottomrule", tex_text)
            self.assertIn(r"$\pm$", tex_text)
            self.assertIn(r"\%", tex_text)
            self.assertIn(r"\caption{Baseline Clinical Characteristics}", tex_text)
            self.assertNotIn(r"\caption{Table 1.", tex_text)
            self.assertNotIn(r"\resizebox", tex_text)
            self.assertIn("observed in:", tex_text)

            # python-docx 回读校验
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.shared import Pt
            doc = DocxDocument(payload["files"]["docx"])
            self.assertEqual(len(doc.tables), 1)
            self.assertFalse(doc.tables[0].autofit)
            self.assertGreaterEqual(len(doc.tables[0].rows), 6)
            self.assertIn("Characteristic", doc.tables[0].rows[0].cells[0].text)
            sub_cells = [
                row.cells[0]
                for row in doc.tables[0].rows[1:]
                if row.cells[0].text.strip() in ("Yes", "No", "Stage I", "Stage II", "Stage III")
            ]
            self.assertGreaterEqual(len(sub_cells), 2)
            for sc in sub_cells:
                self.assertEqual(sc.paragraphs[0].alignment, WD_ALIGN_PARAGRAPH.LEFT)
                self.assertEqual(sc.paragraphs[0].paragraph_format.left_indent, Pt(12))

            # openpyxl 回读校验
            wb = load_workbook(payload["files"]["xlsx"])
            ws = wb.active
            self.assertEqual(ws.cell(row=1, column=1).value, "Table 1. Baseline Clinical Characteristics")
            self.assertEqual(ws.cell(row=3, column=1).value, "Characteristic")
            self.assertEqual(ws.cell(row=4, column=1).value, "n")

    def test_03_table1_three_groups_anova_kruskal_and_invalid_guards(self) -> None:
        """测试 3：≥3 组自动路由 One-way ANOVA + Kruskal-Wallis H，及非法输入拦截。"""
        rng = np.random.default_rng(42)
        rows: list[dict[str, object]] = []
        for g_idx, g_name in enumerate(["Low", "Medium", "High"]):
            vals_norm = rng.normal(50.0 + g_idx * 8.0, 5.0, size=25)
            vals_skew = rng.exponential(scale=4.0 * (g_idx + 1), size=25)
            for v1, v2 in zip(vals_norm, vals_skew):
                rows.append({"Dose": g_name, "Score": round(float(v1), 2), "Biomarker": round(float(v2), 2)})

        res = stats_engine.build_table1(rows, group_col="Dose")
        self.assertEqual(len(res["groups"]), 3)
        self.assertEqual(res["variables"]["Score"]["test"], "One-way ANOVA")
        self.assertEqual(res["variables"]["Biomarker"]["test"], "Kruskal-Wallis H")
        self.assertLess(res["variables"]["Score"]["p_value"], 0.001)
        self.assertEqual(res["variables"]["Score"]["p_formatted"], "<0.001")

        # 非法输入拦截
        with self.assertRaises(ValueError):
            stats_engine.build_table1([], group_col="Dose")
        with self.assertRaises(ValueError):
            stats_engine.build_table1(rows, group_col="MissingCol")
        with self.assertRaises(ValueError):
            stats_engine.build_table1([{"Dose": "OnlyOne", "Score": 1.0}] * 5, group_col="Dose")

    def test_04_chord_circos_matrix_and_flows_render(self) -> None:
        """测试 4：chord_circos 支持 matrix+labels 与 flows 两种输入，独立导出高分 PNG/PDF 且返回流量统计。"""
        self.assertIn("chord_circos", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES), 11)

        spec_mat = {
            "type": "chord_circos",
            "title": "Immune Cell-Cell Interaction Chord Diagram",
            "labels": ["CD8+ T", "Macrophage", "DC", "NK Cell", "B Cell"],
            "groups": ["Lymphoid", "Myeloid", "Myeloid", "Lymphoid", "Lymphoid"],
            "matrix": [
                [0, 32, 18, 12, 9],
                [32, 0, 26, 8, 14],
                [18, 26, 0, 11, 15],
                [12, 8, 11, 0, 6],
                [9, 14, 15, 6, 0],
            ],
        }
        spec_flows = {
            "type": "chord_circos",
            "title": "Cross-Region Migration Flows",
            "flows": [
                {"source": "North", "target": "East", "value": 45},
                {"source": "East", "target": "South", "value": 38},
                {"source": "South", "target": "West", "value": 29},
                {"source": "West", "target": "North", "value": 22},
                {"source": "North", "target": "South", "value": 16},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5180-chord-") as td:
            res1 = figure_chart.render_figure(spec_mat, Path(td) / "chord_mat", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res1["ok"])
            _assert_non_blank_png(self, Path(res1["outputs"]["png"]))
            self.assertGreater(Path(res1["outputs"]["pdf"]).stat().st_size, 2000)
            st1 = res1["stats_results"][0]
            self.assertEqual(st1["kind"], "chord_circos")
            self.assertEqual(st1["n_nodes"], 5)
            self.assertTrue(st1["symmetric"])

            res2 = figure_chart.render_figure(spec_flows, Path(td) / "chord_flows", formats=("png",), dpi=150)
            self.assertTrue(res2["ok"])
            _assert_non_blank_png(self, Path(res2["outputs"]["png"]))
            self.assertEqual(res2["stats_results"][0]["n_nodes"], 4)

    def test_05_manhattan_qq_render_and_lambda_gc_accuracy(self) -> None:
        """测试 5：manhattan_qq 渲染 PNG/PDF，精准校验 λ_GC 与显著位点计数。"""
        rng = np.random.default_rng(2026)
        points: list[dict[str, object]] = []
        p_all: list[float] = []
        for ch in [str(c) for c in range(1, 13)] + ["X"]:
            for k in range(30):
                pv = float(rng.uniform(1e-4, 0.99))
                lbl = ""
                if ch == "2" and k == 15:
                    pv, lbl = 1.2e-11, "APOE"
                elif ch == "6" and k == 10:
                    pv, lbl = 4.5e-9, "HLA-DRB1"
                elif ch == "11" and k == 20:
                    pv, lbl = 8.0e-9, "BDNF"
                elif ch == "X" and k == 12:
                    pv, lbl = 2.5e-6, "MECP2"
                points.append({"chr": ch, "pos": (k + 1) * 100000, "p": pv, "label": lbl})
                p_all.append(pv)

        expected_lambda = float(
            np.median(sp_stats.chi2.ppf(1.0 - np.clip(p_all, 1e-300, 1.0 - 1e-15), df=1)) / 0.4549364
        )
        spec = {
            "type": "manhattan_qq",
            "title": "GWAS Manhattan & Q-Q Plot",
            "points": points,
            "top_n": 4,
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5180-mht-") as td:
            res = figure_chart.render_figure(spec, Path(td) / "manhattan", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "manhattan_qq")
            self.assertEqual(st["n_gw_significant"], 3)
            self.assertAlmostEqual(st["lambda_gc"], expected_lambda, places=5)

    def test_06_dca_calibration_render_and_brier_net_benefit(self) -> None:
        """测试 6：dca_calibration 渲染双联图并精准验证 Brier Score、ECE 与最大净获益。"""
        rng = np.random.default_rng(77)
        n = 300
        x_sig = rng.normal(0.0, 1.4, size=n)
        true_p = 1.0 / (1.0 + np.exp(-(x_sig - 0.5)))
        y_true = (rng.uniform(0.0, 1.0, size=n) < true_p).astype(int)
        prob_good = np.clip(true_p + rng.normal(0.0, 0.05, size=n), 0.01, 0.99)
        prob_base = np.clip(0.5 * true_p + 0.25 + rng.normal(0.0, 0.08, size=n), 0.01, 0.99)

        expected_brier = float(np.mean((prob_good - y_true) ** 2))
        spec = {
            "type": "dca_calibration",
            "title": "Clinical Prediction Model Calibration & Decision Curve Analysis",
            "y_true": y_true.tolist(),
            "models": [
                {"name": "Multi-omics Nomogram", "y_prob": prob_good.tolist()},
                {"name": "Clinical Baseline", "y_prob": prob_base.tolist()},
            ],
            "n_bins": 10,
            "max_threshold": 0.80,
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5180-dca-") as td:
            res = figure_chart.render_figure(spec, Path(td) / "dca_cal", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "dca_calibration")
            self.assertEqual(len(st["models"]), 2)
            self.assertAlmostEqual(st["models"][0]["brier_score"], expected_brier, places=5)
            self.assertLess(st["models"][0]["brier_score"], st["models"][1]["brier_score"])
            self.assertGreater(st["models"][0]["max_net_benefit"], 0.0)
            for m_st in st["models"]:
                self.assertIn("calibration_slope", m_st)
                self.assertIn("ece", m_st)
                self.assertTrue(math.isfinite(m_st["calibration_slope"]))
                self.assertGreater(m_st["calibration_slope"], 0.0)
                self.assertGreaterEqual(m_st["ece"], 0.0)
                self.assertLessEqual(m_st["ece"], 1.0)

    def test_07_compose_figure_with_all_three_new_panel_types(self) -> None:
        """测试 7：通过 figure_composer.compose_figure 将 3 类新图与常规图拼入双栏复合图，验证单 ax 100% 兼容。"""
        rng = np.random.default_rng(101)
        y_true = (rng.uniform(0, 1, size=120) < 0.35).astype(int)
        y_prob = np.clip(0.2 + 0.55 * y_true + rng.normal(0, 0.14, size=120), 0.02, 0.98)

        mht_pts = [
            {"chr": str((i % 6) + 1), "pos": (i + 1) * 50000, "p": 1e-9 if i == 10 else float(rng.uniform(1e-3, 0.95)), "label": "TP53" if i == 10 else ""}
            for i in range(90)
        ]

        comp_spec = {
            "journal": "nature-double",
            "title": "Composite Clinical & Multi-omics Figure (v5.18.0)",
            "grid": {"rows": 2, "cols": 2},
            "panels": [
                {
                    "tag": "a",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "chord_circos",
                            "title": "Cell-Cell Signaling",
                            "labels": ["T", "B", "NK", "Mono"],
                            "matrix": [[0, 15, 10, 8], [15, 0, 6, 12], [10, 6, 0, 9], [8, 12, 9, 0]],
                        }],
                    },
                },
                {
                    "tag": "b",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "manhattan_qq",
                            "title": "GWAS Association",
                            "points": mht_pts,
                            "top_n": 2,
                        }],
                    },
                },
                {
                    "tag": "c",
                    "row": 1,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "dca_calibration",
                            "title": "Calibration & DCA",
                            "y_true": y_true.tolist(),
                            "models": [{"name": "Model A", "y_prob": y_prob.tolist()}],
                        }],
                    },
                },
                {
                    "tag": "d",
                    "row": 1,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "bar",
                            "title": "Cohort Summary",
                            "categories": ["Control", "Treatment"],
                            "series": [{"name": "Mean", "values": [58.2, 63.5]}],
                        }],
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5180-comp-") as td:
            res = figure_composer.compose_figure(comp_spec, Path(td) / "composite_v5180", formats=("png", "pdf"))
            self.assertTrue(res["ok"], res)
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 3000)

    def test_08_new_charts_invalid_input_guards(self) -> None:
        """测试 8：3 类新图非法输入严格抛出 ValueError 防止静默崩溃。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5180-err-") as td:
            td_path = Path(td)
            with self.assertRaises(ValueError):
                figure_chart.render_figure({"type": "chord_circos", "matrix": [[0, 1]]}, td_path / "bad_c1", formats=("png",), dpi=100)
            with self.assertRaises(ValueError):
                figure_chart.render_figure({"type": "manhattan_qq", "points": []}, td_path / "bad_m1", formats=("png",), dpi=100)
            with self.assertRaises(ValueError):
                figure_chart.render_figure(
                    {"type": "dca_calibration", "y_true": [0, 1, 2, 0, 1, 0, 1, 0, 1, 0], "models": [{"name": "M", "y_prob": [0.5] * 10}]},
                    td_path / "bad_d1",
                    formats=("png",),
                    dpi=100,
                )


def _make_nsfc_proposal_spec() -> dict[str, object]:
    """构造含申请代码、楷体提纲提示、三级章节、研究进度三线表与 GB/T 7714 参考文献的国自然申请书 JSON。"""
    return {
        "title": "面向多模态学术出版的离线感知对比度自适应排版机理研究",
        "grant_type": "面上项目",
        "discipline_code": "F0601",
        "authors": ["林知行"],
        "affiliation": "中国人民大学新闻学院",
        "date": "2026-03",
        "abstract": "本项目面向科研论文与基金申报书跨媒介离线出版中的视觉一致性难题，构建基于 OKLCH 感知均匀空间的自适应排版模型 [@vaswani2017; @lin2025]。",
        "keywords": ["国家自然科学基金", "离线学术排版", "感知对比度", "多模态出版"],
        "sections": [
            {
                "heading": "立项依据与研究内容",
                "guide_prompt": "请结合国内外研究现状，阐明本项目的科学意义、关键科学问题与主要研究内容。",
                "subsections": [
                    {
                        "heading": "项目的立项依据",
                        "paragraphs": [
                            "近年来，学术出版正加速从单一纸质印刷向印刷 PDF 与交互式网页双端协同演进 [@vaswani2017]。现有排版系统缺乏统一的跨媒介色彩与字号约束机制 [@lin2025]。",
                        ],
                        "subsections": [
                            {
                                "heading": "国内外研究现状及发展动态分析",
                                "paragraphs": [
                                    "国际顶刊普遍采用感知对比度与无障碍可读性双标准，而中文学术场景亟需兼容国标引文与离线编译的工程方案。",
                                ],
                            },
                            {
                                "heading": "拟解决的关键科学问题",
                                "bullets": [
                                    "如何在零外部字体与零 CDN 条件下保证中英混排视觉密度一致；",
                                    "如何建立面向印刷灰度与暗色屏幕的统一对比度优化目标。",
                                ],
                            },
                        ],
                    },
                    {
                        "heading": "年度研究计划及预期研究结果",
                        "tables": [
                            {
                                "caption": "项目年度研究进度安排",
                                "label": "tab:nsfc_plan",
                                "headers": ["年度", "主要研究任务", "预期阶段成果"],
                                "rows": [
                                    ["第 1 年", "构建中英双语排版语料与色彩感知模型", "发表高水平论文 1 篇"],
                                    ["第 2 年", "研发离线编译引擎与多模板自动校验框架", "开源软件原型 1 套"],
                                    ["第 3 年", "开展大规模学术出版实证评估与结题总结", "结题报告与标准草案"],
                                ],
                                "note": "采用 booktabs 规范三线表排版。",
                            }
                        ],
                    },
                ],
            },
            {
                "heading": "研究基础与工作条件",
                "paragraphs": [
                    "申请团队长期从事计算传播与离线学术出版工程研究，具备完善的本地编译与自动化测试环境。",
                ],
            },
        ],
        "references": [
            {
                "key": "vaswani2017",
                "type": "inproceedings",
                "author": "Ashish Vaswani and Noam Shazeer and Niki Parmar",
                "title": "Attention Is All You Need",
                "booktitle": "Advances in Neural Information Processing Systems",
                "year": "2017",
                "pages": "5998-6008",
            },
            {
                "key": "lin2025",
                "type": "article",
                "author": "林知行 and 赵明",
                "title": "离线学术出版中的感知对比度建模与实证评估",
                "journal": "中国科学：信息科学",
                "year": "2025",
                "volume": "55",
                "number": "4",
                "pages": "812-826",
            },
        ],
    }


def _make_academic_cv_spec() -> dict[str, object]:
    """构造中英双语单源学术简历 JSON（含教育、任职、基金、论文、荣誉、服务技能与 highlight_author）。"""
    return {
        "name": "林知行 (Zhixing Lin)",
        "position": "Associate Professor of Computational Communication",
        "affiliation": "School of Journalism and Communication, Renmin University of China",
        "updated": "Updated: Dec 2026",
        "highlight_author": ["Lin, Z.", "Z. Lin", "林知行"],
        "contact": {
            "email": "z.lin@example.edu.cn",
            "orcid": "0000-0002-1825-0097",
            "github": "zhixing-lin",
            "scholar": "https://scholar.google.com/citations?user=example",
            "website": "https://zhixing-lin.example.org",
            "location": "Beijing, China",
        },
        "research_interests": ["Computational Communication", "Scientific Publishing", "Information Visualization"],
        "education": [
            {
                "institution": "Tsinghua University",
                "degree": "Ph.D. in Journalism and Communication",
                "period": "2016 – 2020",
                "location": "Beijing",
                "advisor": "Prof. Wei Zhang",
                "thesis": "Algorithmic Legibility in Cross-Media Scientific Communication",
            },
            {
                "institution": "Renmin University of China",
                "degree": "B.A. in Communication",
                "period": "2012 – 2016",
                "gpa": "3.92/4.0",
            },
        ],
        "experience": [
            {
                "role": "Associate Professor",
                "organization": "Renmin University of China",
                "period": "2023 – Present",
                "location": "Beijing",
                "highlights": [
                    "Lead the Offline Academic Publishing & Visual Design Lab.",
                    "Developed zero-CDN LaTeX/PDF/Web unified typesetting workflows.",
                ],
            },
        ],
        "grants": [
            {
                "title": "Perceptual Contrast Optimization in Multimodal Academic Publishing",
                "grant_id": "NSFC 62670001",
                "funder": "National Natural Science Foundation of China",
                "role": "Principal Investigator (主持)",
                "amount": "RMB 520,000",
                "period": "2026 – 2029",
            }
        ],
        "publications": [
            {
                "authors": "Lin, Z., Zhao, M., & Chen, Y.",
                "year": "2026",
                "title": "Unified OKLCH Typography for Offline Scientific Publishing",
                "venue": "Nature Communications",
                "tag": "Nature Communications",
                "doi": "10.1038/s41467-026-00001-x",
            },
            {
                "authors": "王涵, 林知行, 赵明",
                "year": "2025",
                "title": "多模态学术图表可读性评测框架研究",
                "venue": "新闻与传播研究",
                "tag": "CSSCI 权威",
            },
            {
                "authors": "A. Patel, Z. Lin, and K. Wu",
                "year": "2025",
                "title": "Zero-CDN Interactive Academic Papers at Scale",
                "venue": "NeurIPS",
                "tag": "NeurIPS Oral",
            },
        ],
        "honors": [
            {"title": "Young Scholar Award", "issuer": "Chinese Association for History of Journalism and Communication", "year": "2025"},
        ],
        "service": [
            {"role": "Program Committee", "venue": "ICA / ACM CHI", "period": "2024 – 2026"},
        ],
        "skills": {
            "Typesetting & Design": ["LaTeX (Tectonic/XeLaTeX)", "OKLCH Color Systems", "Playwright PDF"],
            "Programming": ["Python", "TypeScript", "R"],
        },
    }


class V5180NsfcProposalAndAcademicCvTests(unittest.TestCase):
    """v5.18.0 M2：nsfc-proposal 与 academic-cv 离线真编译及 pdf_builder 同源渲染验收测试。"""

    def test_09_templates_expanded_to_16_and_nsfc_proposal_structure(self) -> None:
        """测试 9：latex_builder.TEMPLATES 扩至 16 套，nsfc-proposal 含专色、国自然层级、楷体提纲与 GB/T 7714。"""
        self.assertGreaterEqual(len(latex_builder.TEMPLATES), 16)
        self.assertIn("nsfc-proposal", latex_builder.TEMPLATES)
        self.assertIn("academic-cv", latex_builder.TEMPLATES)

        spec = _make_nsfc_proposal_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v5180-nsfc-struct-") as td:
            res = latex_builder.generate_latex_project(spec, Path(td), template="nsfc-proposal")
            self.assertTrue(res["ok"], res["lint"])
            self.assertEqual(res["lint"]["issues"], [])
            self.assertEqual(res["lint"]["warnings"], [])
            tex = Path(res["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\definecolor{nsfcBlue}{HTML}{1F5B99}", tex)
            self.assertIn(r"\definecolor{nsfcTip}{HTML}{4A6B8A}", tex)
            self.assertIn(r"\definecolor{nsfcTint}{HTML}{F3F7FB}", tex)
            self.assertIn(r"\chinese{section}", tex)
            self.assertIn(r"\nsfcguide{", tex)
            self.assertIn("F0601", tex)
            self.assertIn("国家自然科学基金 · 面上项目（F0601）", tex)
            self.assertNotIn(r"\fancyhead[R]{\footnotesize\color{nsfcTip}面向多模态学术出版的离线感知对比度自适应排版机理研究}", tex)
            self.assertIn(r"p{0.", tex)
            self.assertIn(r"\vspace{12pt}", tex)
            self.assertNotIn("\\clearpage\n\\phantomsection\\addcontentsline{toc}{section}{参考文献}", tex)
            self.assertIn("正式提交前请核对当年基金委官方最新 Word 模板与提纲要求", tex)
            self.assertIn(r"\begin{thebibliography}", tex)

    def test_10_nsfc_proposal_tectonic_real_compile_and_pymupdf(self) -> None:
        """测试 10：nsfc-proposal 经本机真实 Tectonic 编译输出 PDF，PyMuPDF 校验页数与中文正文完整。"""
        engine, _ = latex_builder.detect_tex_engine(REPO)
        if not engine:
            self.skipTest("未检测到本机 LaTeX 编译器")
        spec = _make_nsfc_proposal_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v5180-nsfc-pdf-") as td:
            proj = Path(td)
            gen = latex_builder.generate_latex_project(spec, proj, template="nsfc-proposal")
            self.assertTrue(gen["ok"], gen["lint"])
            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            pdf_path = Path(comp["output"])
            self.assertTrue(pdf_path.is_file())
            with pymupdf.open(pdf_path) as doc:
                self.assertGreaterEqual(doc.page_count, 1)
                self.assertLessEqual(doc.page_count, 2)
                full_text = "\n".join(page.get_text("text") for page in doc)
            self.assertIn("面向多模态学术出版的离线感知对比度自适应排版机理研究", full_text)
            self.assertIn("F0601", full_text)
            self.assertIn("立项依据与研究内容", full_text)
            self.assertIn("林知行", full_text)

    def test_11_academic_cv_latex_author_bold_and_lint(self) -> None:
        """测试 11：academic-cv 生成 .tex 自动加粗中英本人姓名、含 \\cvsection 与可点击链接且 lint 0 错误。"""
        spec = _make_academic_cv_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v5180-cv-tex-") as td:
            res = latex_builder.generate_latex_project(spec, Path(td), template="academic-cv")
            self.assertTrue(res["ok"], res["lint"])
            self.assertEqual(res["lint"]["issues"], [])
            self.assertEqual(res["lint"]["warnings"], [])
            tex = Path(res["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\cvsection{", tex)
            self.assertIn(r"\textbf{Lin, Z.}", tex)
            self.assertIn(r"\textbf{林知行}", tex)
            self.assertIn(r"\textbf{Z. Lin}", tex)
            self.assertIn(r"\href{mailto:z.lin@example.edu.cn}", tex)
            self.assertIn(r"\textbar", tex)
            self.assertIn(r"\hangindent=1.9em", tex)
            self.assertIn(r"2016\,--\,2020", tex)
            self.assertNotIn("–", tex)
            self.assertIn("Nature Communications", tex)
            self.assertIn("NeurIPS Oral", tex)

    def test_12_academic_cv_tectonic_real_compile_and_pymupdf(self) -> None:
        """测试 12：academic-cv 经本机真实 Tectonic 编译输出 PDF，PyMuPDF 校验页数 >= 1 与中英文本完整。"""
        engine, _ = latex_builder.detect_tex_engine(REPO)
        if not engine:
            self.skipTest("未检测到本机 LaTeX 编译器")
        spec = _make_academic_cv_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v5180-cv-pdf-") as td:
            proj = Path(td)
            gen = latex_builder.generate_latex_project(spec, proj, template="academic-cv")
            self.assertTrue(gen["ok"], gen["lint"])
            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            pdf_path = Path(comp["output"])
            self.assertTrue(pdf_path.is_file())
            with pymupdf.open(pdf_path) as doc:
                self.assertGreaterEqual(doc.page_count, 1)
                full_text = "\n".join(page.get_text("text") for page in doc)
            self.assertIn("Zhixing Lin", full_text)
            self.assertIn("Tsinghua University", full_text)
            self.assertIn("Nature Communications", full_text)
            self.assertIn("多模态学术图表可读性评测框架研究", full_text)

    def test_13_academic_cv_pdf_builder_single_source_html_and_pdf(self) -> None:
        """测试 13：同一份 CV JSON 经 pdf_builder(template='academic-cv') 输出零 CDN HTML（含 <strong> 本人加粗）与出版级 PDF。"""
        spec = _make_academic_cv_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v5180-cv-htmlpdf-") as td:
            out_pdf = Path(td) / "academic_cv.pdf"
            res = pdf_builder.build_paper_pdf(spec, out_pdf, template="academic-cv")
            self.assertTrue(res["ok"], res)
            html_path = Path(res["html"])
            self.assertTrue(html_path.is_file())
            html_txt = html_path.read_text(encoding="utf-8")
            self.assertIn("<strong>Lin, Z.</strong>", html_txt)
            self.assertIn("<strong>林知行</strong>", html_txt)
            self.assertIn("<strong>Z. Lin</strong>", html_txt)
            self.assertIn('<span class="pub-authors">', html_txt)
            self.assertIn(".pub-authors strong", html_txt)
            self.assertIn("@media (prefers-color-scheme: dark)", html_txt)
            self.assertIn("@media print", html_txt)
            self.assertNotIn("https://cdn.", html_txt)
            self.assertNotIn("fonts.googleapis.com", html_txt)

            self.assertTrue(out_pdf.is_file())
            with pymupdf.open(out_pdf) as doc:
                self.assertGreaterEqual(doc.page_count, 1)
                pdf_txt = "\n".join(page.get_text("text") for page in doc)
            self.assertIn("Zhixing Lin", pdf_txt)
            self.assertIn("Nature Communications", pdf_txt)
            self.assertIn("NSFC 62670001", pdf_txt)

    def test_14_academic_cv_sections_fallback_and_nsfc_guide_prompts_map(self) -> None:
        """测试 14：academic-cv 向下兼容标准 sections，nsfc-proposal 支持顶层 guide_prompts 映射。"""
        cv_fallback = {
            "name": "Chen Wei",
            "sections": [
                {"heading": "Research Statement", "paragraphs": ["Focus on reproducible scientific typesetting."]},
            ],
        }
        nsfc_map_spec = {
            "title": "基金提纲映射测试项目",
            "guide_prompts": {"立项依据": "阐述研究意义与现状。"},
            "sections": [
                {"heading": "（一）立项依据", "paragraphs": ["测试正文内容。"]},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5180-compat-") as td:
            td_path = Path(td)
            r_cv = latex_builder.generate_latex_project(cv_fallback, td_path / "cv", template="academic-cv")
            self.assertTrue(r_cv["ok"], r_cv["lint"])
            self.assertIn(r"\cvsection{Research Statement}", Path(r_cv["tex"]).read_text(encoding="utf-8"))

            r_nsfc = latex_builder.generate_latex_project(nsfc_map_spec, td_path / "nsfc", template="nsfc-proposal")
            self.assertTrue(r_nsfc["ok"], r_nsfc["lint"])
            nsfc_tex = Path(r_nsfc["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\section{立项依据}", nsfc_tex)
            self.assertIn(r"\nsfcguide{阐述研究意义与现状。}", nsfc_tex)


if __name__ == "__main__":
    unittest.main()
