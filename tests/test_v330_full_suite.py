"""yf-design v3.3.0 全链路进阶实测：Markdown 单源三端编译、DOCX 原生 OMML/模板/修订/LibreOffice 视觉审计、LaTeX 5 模板真编译与日志诊断、UI 真浏览器渲染审计、高阶科研图表、XLSX 跨表条件格式与一键发布上下文门禁。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from openpyxl import load_workbook
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
TOOLS = REPO / "tools"
for p in (str(SCRIPTS), str(TOOLS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import docx_builder
import figure_chart
import latex_builder
import paper_ingest
import pdf_builder
import release
import table_builder
import ui_audit


class V330FullSuiteTests(unittest.TestCase):
    def test_markdown_single_source_compiles_docx_omml_latex_and_pdf_with_visual_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig_path = root / "exp_fig.png"
            figure_chart.render_figure(
                {
                    "type": "line",
                    "title": "验证曲线",
                    "x": [1, 2, 3, 4],
                    "series": [{"label": "Ours", "y": [0.8, 0.5, 0.25, 0.12], "ci_low": [0.72, 0.44, 0.20, 0.09], "ci_high": [0.88, 0.56, 0.30, 0.15]}],
                },
                root / "exp_fig",
                formats=("png",),
                dpi=200,
            )
            self.assertTrue(fig_path.is_file())

            md_text = """---
title: 单源多端学术排版验证论文
authors:
  - 张明
  - 李华
affiliation: 智能系统实验室
date: 2026年12月
palette: academic-paper
columns: 2
latex_template: cn-article
abstract: 本文验证由单一 Markdown 文稿同步生成原生公式 DOCX、真编译 LaTeX 与出版级 PDF 的闭环能力。
keywords: [学术排版, OMML公式, Tectonic]
---

## 1 引言

统一排版内核可以消除 Word、LaTeX 与 PDF 多稿数据不一致的问题。

$$
L = \\frac{1}{N} \\sum_{i=1}^{N} (y_i - \\hat{y}_i)^2 + \\lambda \\|W\\|_2^2 \\label{eq:obj}
$$

**表 1 消融实验对比**

| 方案 | F1(%) | 延迟(ms) |
| --- | --- | --- |
| 基线模型 | 88.2 | 31.5 |
| 本文方案 | 96.4 | 11.8 |

![图 1 训练收敛与置信区间曲线](exp_fig.png)

## 参考文献

- Vaswani A, et al. Attention Is All You Need. NeurIPS, 2017.
"""
            md_path = root / "manuscript.md"
            md_path.write_text(md_text, encoding="utf-8")

            has_lo = docx_builder.detect_libreoffice() is not None
            res = paper_ingest.compile_markdown_paper(
                md_path,
                root / "dist",
                targets=("docx", "latex", "pdf"),
                visual_audit=has_lo,
            )
            self.assertTrue(res["ok"], res)
            docx_out = res["outputs"]["docx"]
            self.assertGreaterEqual(docx_out["audit"]["omml_equations"], 1, "DOCX 应包含原生 <m:oMath> 可编辑公式")
            if has_lo:
                self.assertTrue(docx_out["visual_audit"]["ok"])
                self.assertTrue(Path(docx_out["visual_audit"]["compare_sheet"]).is_file())
            self.assertTrue(res["outputs"]["pdf"]["ok"])
            self.assertTrue(res["outputs"]["latex"]["build"]["ok"])

    def test_docx_template_inheritance_and_tracked_changes_revision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl_path = root / "school_template.docx"
            docx_builder.build_docx({"title": "母版示例", "sections": [{"heading": "示例", "paragraphs": ["旧示例文本"]}]}, tpl_path)

            out_docx = root / "from_template.docx"
            res = docx_builder.build_docx(
                {"title": "正式论文", "sections": [{"heading": "1 背景", "paragraphs": ["原始方案延迟为 32ms，精度一般。"]}]},
                out_docx,
                template_docx=tpl_path,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["used_template_docx"], str(tpl_path))

            orig_bytes = out_docx.read_bytes()
            rev_docx = root / "from_template_rev.docx"
            rev = docx_builder.patch_docx_with_revision(out_docx, rev_docx, {"32ms": "11.5ms"}, author="评审修订")
            self.assertTrue(rev["ok"], rev)
            self.assertEqual(rev["revisions_applied"], 1)
            self.assertEqual(rev["audit"]["tracked_changes"], {"ins": 1, "del": 1})
            self.assertEqual(out_docx.read_bytes(), orig_bytes, "修订改稿不得覆盖原稿")

    def test_latex_all_five_templates_real_tectonic_and_log_parser(self) -> None:
        # 1. 日志解析单元测试
        sample_log = (
            "Overfull \\hbox (14.23pt too wide) in paragraph at lines 42--48\n"
            "LaTeX Warning: Reference `fig:missing' on page 2 undefined on input line 50.\n"
            "LaTeX Warning: Citation `unknown2026' on page 3 undefined on input line 61.\n"
            "! Undefined control sequence.\n"
        )
        diag = latex_builder.parse_tex_log(sample_log)
        self.assertFalse(diag["clean"])
        self.assertEqual(len(diag["overfull_hbox"]), 1)
        self.assertEqual(diag["overfull_hbox"][0]["overflow"], "14.23pt")
        self.assertEqual(diag["undefined_refs"], ["fig:missing"])
        self.assertEqual(diag["undefined_cites"], ["unknown2026"])
        self.assertEqual(len(diag["errors"]), 1)

        # 2. 5 套模板生成与真编译（若检测到 Tectonic/XeLaTeX）
        engine, _ = latex_builder.detect_tex_engine()
        spec = {
            "title": "端侧智能控制系统设计与验证",
            "subtitle": "硕士学位与会议双模板测试",
            "authors": ["陈一", "林二"],
            "affiliation": "自动化工程研究所",
            "date": "2026年12月",
            "abstract": "中文摘要：验证五套 LaTeX 模板在轻量引擎下的完整编译与引用一致性。",
            "abstract_en": "Abstract: Validating all five LaTeX templates with bilingual support and booktabs tables.",
            "keywords": ["边缘计算", "LaTeX"],
            "keywords_en": ["Edge Computing", "LaTeX"],
            "sections": [{
                "heading": "引言",
                "paragraphs": ["本文在文献 \\cite{ref2025} 的基础上提出改进方案。"],
                "equations": [{"expr": "E = mc^2", "label": "eq:e"}],
                "tables": [{
                    "caption": "指标对比",
                    "label": "tab:m",
                    "headers": ["方法", "分数"],
                    "rows": [["Baseline", 88.5], ["Ours", 95.2]],
                }],
            }],
            "references": [
                {"key": "ref2025", "type": "article", "author": "Li, Ming", "title": "Efficient Edge Control", "journal": "IEEE TII", "year": "2025"}
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for tpl in ("cn-article", "cn-thesis", "ieee", "acm", "arxiv"):
                with self.subTest(template=tpl):
                    out_dir = root / tpl
                    gen = latex_builder.generate_latex_project(spec, out_dir, template=tpl)
                    self.assertTrue(gen["ok"], gen)
                    if engine:
                        built = latex_builder.compile_latex(Path(gen["tex"]))
                        self.assertTrue(built["ok"], f"{tpl} 编译失败: {built}")
                        self.assertEqual(built["engine"], engine)
                        insp = pdf_builder.inspect_pdf(Path(built["output"]))
                        self.assertTrue(insp["ok"], insp)
                        if tpl == "cn-thesis":
                            self.assertGreaterEqual(insp["pages"], 3, "学位论文模板应包含封面、摘要/目录与正文页")

    def test_ui_audit_rendered_catches_real_browser_defects_and_passes_clean_page(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad_html = root / "bad_ui.html"
            bad_html.write_text(
                """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
                body{margin:0;background:#FFFFFF;font-family:sans-serif}
                .wide{width:640px;padding:16px;color:#BDBDBD}
                .tiny{width:16px;height:16px;padding:0;border:1px solid #333}
                </style></head><body><div class="wide"><p>低对比且 320px 溢出的段落</p><button class="tiny">x</button></div></body></html>""",
                encoding="utf-8",
            )
            bad_rep = ui_audit.audit_rendered_html(bad_html, out_dir=root / "bad_shots")
            codes = {f["code"] for f in bad_rep["findings"]}
            self.assertIn("horizontal-overflow", codes)
            self.assertIn("rendered-low-contrast", codes)
            self.assertIn("rendered-small-target", codes)
            self.assertFalse(bad_rep["ok"])

            good_html = root / "good_ui.html"
            good_html.write_text(
                """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>
                :root{color-scheme:light;}
                *{box-sizing:border-box}
                body{margin:0;padding:24px;background:#F6F2EA;color:#1D1916;font:16px/1.55 sans-serif}
                main{max-width:60ch;margin:0 auto}
                button{min-width:44px;min-height:44px;padding:8px 16px;background:#1F5E51;color:#FFFFFF;border:none;border-radius:8px}
                button:focus-visible{outline:3px solid #B84A27;outline-offset:2px}
                </style></head><body><main><h1>清晰可读的界面</h1><p>在 320px 与 200% 放大下均可自然换行且对比度达标。</p><button type="button">确认操作</button></main></body></html>""",
                encoding="utf-8",
            )
            good_rep = ui_audit.audit_rendered_html(good_html, out_dir=root / "good_shots")
            self.assertTrue(good_rep["ok"], good_rep)
            self.assertEqual(good_rep["metrics"]["first_tab_focus"], "button")
            self.assertTrue(Path(good_rep["visual_audit"]["compare_sheet"]).is_file())

    def test_advanced_scientific_figures_box_violin_dual_y_significance_and_diagram(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "fig_adv"
            spec = {
                "suptitle": "高阶科研图型与架构流程图综合验证",
                "palette": "academic-paper",
                "ncols": 2,
                "panels": [
                    {
                        "type": "line",
                        "title": "双Y轴与置信带",
                        "x": [1, 2, 3, 4],
                        "ylabel": "准确率(%)",
                        "y2label": "功耗(W)",
                        "series": [{"label": "精度", "y": [82, 89, 94, 96], "ci_low": [80, 87, 92, 95], "ci_high": [84, 91, 96, 97]}],
                        "y2_series": [{"label": "功耗", "y": [14.2, 11.8, 9.4, 8.1]}],
                    },
                    {
                        "type": "box",
                        "title": "误差分布与显著性",
                        "ylabel": "RMSE",
                        "groups": [
                            {"label": "Baseline", "values": [0.42, 0.45, 0.39, 0.48, 0.44]},
                            {"label": "Ours", "values": [0.14, 0.12, 0.16, 0.13, 0.15]},
                        ],
                        "significance": [{"x1": 1, "x2": 2, "label": "***"}],
                    },
                    {
                        "type": "violin",
                        "title": "延迟分布小提琴图",
                        "ylabel": "ms",
                        "groups": [
                            {"label": "FP32", "values": [38, 41, 39, 43, 40, 42]},
                            {"label": "INT8", "values": [11, 13, 12, 14, 12, 11]},
                        ],
                    },
                    {
                        "type": "diagram",
                        "title": "端侧融合推理架构",
                        "nodes": [
                            {"id": "in", "label": "多传感输入", "x": 0.4, "y": 2.4, "w": 2.1, "h": 1.2},
                            {"id": "enc", "label": "稀疏融合编码", "x": 3.8, "y": 2.4, "w": 2.3, "h": 1.2, "accent": True},
                            {"id": "out", "label": "动态量化输出", "x": 7.4, "y": 2.4, "w": 2.1, "h": 1.2},
                        ],
                        "edges": [
                            {"from": "in", "to": "enc", "label": "特征流"},
                            {"from": "enc", "to": "out", "label": "INT8"},
                        ],
                    },
                ],
            }
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=300)
            self.assertTrue(res["ok"])
            for fmt in ("png", "svg", "pdf"):
                self.assertTrue(Path(res["outputs"][fmt]).is_file())

    def test_xlsx_cross_sheet_color_scale_validation_and_libreoffice_visual_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_xlsx = root / "multi.xlsx"
            spec = {
                "palette": "finance-ink",
                "sheets": [
                    {
                        "name": "实验明细",
                        "title": "多组测试明细",
                        "headers": ["分组", "F1(%)", "状态"],
                        "rows": [["A组", 91.2, "通过"], ["B组", 96.8, "通过"]],
                        "summary_row": {"label": "均值", "columns": {"B": "AVERAGE"}},
                        "color_scale_cols": ["B"],
                        "validations": {"C": ["通过", "待复核", "阻塞"]},
                    },
                    {
                        "name": "总览",
                        "title": "跨表引用汇总",
                        "headers": ["指标项", "引用结果"],
                        "rows": [["平均 F1(%)", "='实验明细'!B5"]],
                        "number_formats": {"B": "0.00"},
                    },
                ],
            }
            has_lo = docx_builder.detect_libreoffice() is not None
            res = table_builder.build_xlsx(spec, out_xlsx, visual_audit=has_lo)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["audit"]["cross_sheet_refs"], 1)
            if has_lo:
                self.assertTrue(res["visual_audit"]["ok"], res["visual_audit"])
                self.assertEqual(res["visual_audit"]["issues"], [])

            # 破坏跨表引用应被 audit_xlsx 捕获
            wb = load_workbook(out_xlsx)
            wb["总览"]["B3"].value = "='不存在表'!B5"
            bad_xlsx = root / "bad_ref.xlsx"
            wb.save(bad_xlsx)
            bad_audit = table_builder.audit_xlsx(bad_xlsx)
            self.assertFalse(bad_audit["ok"])
            self.assertEqual({i["code"] for i in bad_audit["issues"]}, {"broken-sheet-ref"})

    def test_release_context_budget_and_deterministic_zip(self) -> None:
        budget = release.audit_context_budget()
        self.assertTrue(budget["ok"], budget)
        self.assertLessEqual(budget["skill_md_lines"], 60)
        with tempfile.TemporaryDirectory() as td:
            zpath, digest = release.build_zip(Path(td) / "yf-design.zip")
            self.assertTrue(zpath.is_file())
            self.assertEqual(len(digest), 64)


if __name__ == "__main__":
    unittest.main()
