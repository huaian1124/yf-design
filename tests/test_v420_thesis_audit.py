"""v4.2.0 M2 综合验收测试：学位论文与学术稿件形式审查器（DOCX + PDF 12 条规范、精准捕虫、离线双模式 HTML + ui_audit 零缺陷、CLI 端到端）。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import docx
from docx.shared import Cm, Inches
from PIL import Image, ImageDraw

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder  # noqa: E402
import figure_chart  # noqa: E402
import paper_ingest  # noqa: E402
import pdf_builder  # noqa: E402
import thesis_audit  # noqa: E402
import ui_audit  # noqa: E402


def _make_low_res_png(path: Path, size: tuple[int, int] = (120, 80)) -> Path:
    """生成一张低分辨率 PNG，用于精准触发 low-dpi-image 阻断。"""
    img = Image.new("RGB", size, (240, 242, 245))
    draw = ImageDraw.Draw(img)
    draw.rectangle([6, 6, size[0] - 7, size[1] - 7], outline=(31, 78, 121), width=3)
    draw.line([10, size[1] - 12, size[0] - 10, 12], fill=(184, 74, 39), width=3)
    img.save(path, format="PNG")
    return path


def _build_clean_tsinghua_sources(tmp: Path) -> tuple[Path, Path]:
    """用 figure_chart 生成 300 DPI 高清科研配图并构造规范清华硕士学位论文 Markdown + BibTeX。"""
    chart_spec = {
        "figsize": [7.6, 4.6],
        "panels": [
            {
                "type": "bar",
                "title": "不同排版方案规范通过率对比",
                "xlabel": "排版方案",
                "ylabel": "通过率 (%)",
                "categories": ["传统手工", "半自动脚本", "本文引擎"],
                "series": [{"label": "规范通过率", "values": [84.2, 92.6, 99.6]}],
            }
        ],
    }
    fig_res = figure_chart.render_figure(chart_spec, tmp / "fig_perf", formats=("png",), dpi=300)
    fig_png = Path(fig_res["outputs"]["png"])

    md = f"""---
title: 基于多模态版面约束的学术论文自动排版研究
title_en: Research on Automated Academic Typesetting with Multimodal Layout Constraints
authors:
  - 林晨
affiliation: 计算机科学与技术系
date: 2026年5月
template: cn-thesis-tsinghua
latex_template: cn-thesis-tsinghua
bib_style: numeric
cite_superscript: true
thesis_meta:
  degree: 硕士学位论文
  school: 计算机科学与技术系
  major: 计算机科学与技术
  student_id: 2024210001
  advisor: 张伟 教授
  classification: TP391
  udc: 004.9
  declaration: true
  acknowledgements: 衷心感谢导师张伟教授在课题研究与论文撰写全过程中的悉心指导，同时感谢实验室同门的支持与帮助。
keywords:
  - 学术排版
  - 形式审查
  - 学位论文
keywords_en:
  - Academic Typesetting
  - Formal Audit
  - Thesis Template
---

## 摘要

本文针对高校学位论文多格式同步编排与质量控制问题，提出一套单源驱动的自动化排版与形式审查引擎，实现封面、中英文摘要、目录、章节图表公式与参考文献的端到端规范化输出。

## Abstract

This thesis presents a single-source automated academic typesetting and formal audit engine supporting Chinese university thesis presets and GB/T 7714-2015 bibliography verification.

# 1 绪论

学术出版与高校学位论文对版面规范、图表清晰度及参考文献著录一致性有着严格要求 [@zhang2024; @zhou2016]。如图 @fig:perf 所示，本文构建的自动化引擎在规范通过率上显著优于传统手工排版。

![不同排版方案规范通过率对比]({fig_png.name}){{#fig:perf}}

# 2 方法与实验

核心对比数据汇总见表 @tab:metrics [@he2016]。实验表明，单源约束与自动化审查能够有效杜绝占位符泄露、低清插图与断链引用。

| 方案 | 耗时 (s) | 规范通过率 (%) |
| --- | --- | --- |
| 传统手工 | 120.5 | 84.2 |
| 本文引擎 | 3.2 | 99.6 |
Table: 不同排版方案综合性能指标对比 {{#tab:metrics}}

# 3 总结与展望

综合测试表明，本文方法在清华硕士学位论文模板与 GB/T 7714-2015 文献规范上均达到了出版级质量。
"""
    bib = r"""
@article{zhang2024,
  author = {张三 and 李四 and 王五},
  title = {智能文档版面生成方法研究},
  journal = {计算机学报},
  year = {2024},
  volume = {47},
  number = {2},
  pages = {210--225}
}

@book{zhou2016,
  author = {周志华},
  title = {机器学习},
  address = {北京},
  publisher = {清华大学出版社},
  year = {2016}
}

@inproceedings{he2016,
  author = {Kaiming He and Xiangyu Zhang and Shaoqing Ren},
  title = {Deep Residual Learning for Image Recognition},
  booktitle = {Proceedings of the IEEE CVPR},
  address = {Las Vegas},
  publisher = {IEEE},
  year = {2016},
  pages = {770--778}
}
"""
    md_path = tmp / "clean_tsinghua.md"
    bib_path = tmp / "refs.bib"
    md_path.write_text(md, encoding="utf-8")
    bib_path.write_text(bib, encoding="utf-8")
    return md_path, bib_path


def _build_buggy_docx(path: Path, low_res_png: Path) -> Path:
    """构造故意植入多类典型排版缺陷的 .docx 稿件。"""
    doc = docx.Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2.5)
    sec.left_margin = Cm(2.5)
    sec.right_margin = Cm(2.5)

    doc.add_heading("第 1 章 绪论", level=1)
    doc.add_paragraph("本章包含未完成标记 TODO 以及裸露公式 \\mathcal{O}(n) 需要被精准拦截。")
    doc.add_paragraph("引用测试：如图 图 1-1 所示，并引用了不存在文献 [9]，同时引用了文献 [1]。")
    # 植入低清糊图（120x80 拉宽至 5 英寸 -> 有效 DPI 约 24）
    doc.add_picture(str(low_res_png), width=Inches(5.0))
    doc.add_paragraph("图 1-1 低清实验示意图")
    # 故意断号：跳过 图 1-2 直接出现 图 1-3
    doc.add_paragraph("图 1-3 断号测试示意图")
    doc.add_paragraph("正文提及图 1-3 用于覆盖连续性检查。")

    doc.add_heading("参考文献", level=1)
    doc.add_paragraph("[1] 张三. 智能排版研究[J]. 计算机学报, 2024, 47(2): 10-20.")
    doc.add_paragraph("[2] 李四. 未被正文引用的专著[M]. 北京: 科学出版社, 2023.")

    doc.add_heading("致谢", level=1)
    doc.add_paragraph("|")

    doc.save(str(path))
    return path


def _build_buggy_pdf(path: Path, low_res_png: Path) -> Path:
    """用 pymupdf 构造含纯空白页、低清糊图 (~60 DPI)、DEMO 残留与裸露 [@missing] 的缺陷 PDF。"""
    doc = pymupdf.open()
    # 第 1 页：正常 A4，含低清糊图（120x80 放入 2 英寸宽 -> 60 DPI）+ 缺陷文本
    p1 = doc.new_page(width=595.28, height=841.89)
    p1.insert_text((72, 90), "Chapter 1 Introduction", fontsize=14)
    p1.insert_text(
        (72, 130),
        "This section leaks DEMO text and unresolved citation [@missing] in body.",
        fontsize=11,
    )
    # 2.0 英寸 = 144 pt -> 120px / 2.0in = 60 DPI
    p1.insert_image(pymupdf.Rect(72, 170, 72 + 144, 170 + 96), filename=str(low_res_png))
    # 第 2 页：纯空白页
    doc.new_page(width=595.28, height=841.89)
    doc.save(str(path))
    doc.close()
    return path


class V420ThesisAuditTests(unittest.TestCase):
    def test_1_positive_clean_tsinghua_docx_and_pdf(self) -> None:
        """正向规范稿件测试：清华硕士学位论文 DOCX 与 PDF 均通过审查且插图 DPI >= 250。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            md_path, bib_path = _build_clean_tsinghua_sources(tmp)
            out_dir = tmp / "compiled"
            comp = paper_ingest.compile_markdown_paper(
                md_path,
                out_dir,
                bib_path=bib_path,
                targets=("docx",),
                latex_template="cn-thesis-tsinghua",
                compile_tex=False,
            )
            self.assertTrue(comp["ok"], comp)
            docx_path = out_dir / "clean_tsinghua.docx"
            self.assertTrue(docx_path.is_file())

            # 使用 pdf_builder 将同一份规范 spec 渲染为高质量 PDF
            spec = json.loads((out_dir / "clean_tsinghua.paper.json").read_text(encoding="utf-8"))
            pdf_path = out_dir / "clean_tsinghua.pdf"
            pdf_res = pdf_builder.build_paper_pdf(spec, pdf_path, base_dir=tmp)
            self.assertTrue(pdf_res.get("ok", pdf_path.is_file()), pdf_res)
            self.assertTrue(pdf_path.is_file())

            rep_docx = thesis_audit.audit_paper(docx_path, preset="cn-thesis-tsinghua")
            self.assertTrue(rep_docx["ok"], json.dumps(rep_docx, ensure_ascii=False, indent=2))
            self.assertEqual(rep_docx["error_count"], 0, rep_docx["findings"])
            self.assertGreaterEqual(rep_docx["score"], 88, rep_docx)
            self.assertGreaterEqual(len(rep_docx["images"]), 1)
            for img in rep_docx["images"]:
                self.assertGreaterEqual(img["effective_dpi"], 250.0, img)

            rep_pdf = thesis_audit.audit_paper(pdf_path, preset="cn-thesis-tsinghua")
            self.assertTrue(rep_pdf["ok"], json.dumps(rep_pdf, ensure_ascii=False, indent=2))
            self.assertEqual(rep_pdf["error_count"], 0, rep_pdf["findings"])
            self.assertGreaterEqual(rep_pdf["score"], 88, rep_pdf)
            self.assertGreaterEqual(len(rep_pdf["images"]), 1)
            for img in rep_pdf["images"]:
                self.assertGreaterEqual(img["effective_dpi"], 250.0, img)

    def test_2_negative_buggy_docx_detection(self) -> None:
        """负向精准捕虫测试（DOCX）：精确捕获低清图、占位符、裸露源码、双写前缀、断号、悬空/未引文献。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low.png", size=(120, 80))
            buggy_docx = _build_buggy_docx(tmp / "buggy.docx", low_png)

            rep = thesis_audit.audit_paper(buggy_docx)
            self.assertFalse(rep["ok"])
            self.assertGreater(rep["error_count"], 0)
            codes = {f["code"] for f in rep["findings"]}
            expected = {
                "low-dpi-image",
                "placeholder-leak",
                "raw-markup-leak",
                "duplicate-prefix",
                "figure-numbering-gap",
                "dangling-citation",
                "uncited-reference",
            }
            missing = expected - codes
            self.assertFalse(missing, f"漏检缺陷码: {missing}; 实际捕获: {codes}")

    def test_3_negative_buggy_pdf_detection(self) -> None:
        """负向精准捕虫测试（PDF）：精确检出纯空白页、低清糊图、DEMO 残留与裸露 [@missing]。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_pdf.png", size=(120, 80))
            buggy_pdf = _build_buggy_pdf(tmp / "buggy.pdf", low_png)

            rep = thesis_audit.audit_paper(buggy_pdf)
            self.assertFalse(rep["ok"])
            codes = {f["code"] for f in rep["findings"]}
            expected = {"blank-page", "low-dpi-image", "placeholder-leak", "raw-markup-leak"}
            missing = expected - codes
            self.assertFalse(missing, f"漏检 PDF 缺陷码: {missing}; 实际捕获: {codes}")

    def test_4_offline_html_report_passes_ui_audit_dual_mode(self) -> None:
        """离线 HTML 报告 + ui_audit 静态与双模式真渲染态门禁：严格 0 Error / 0 Warning。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_ui.png", size=(120, 80))
            buggy_docx = _build_buggy_docx(tmp / "buggy_ui.docx", low_png)
            rep = thesis_audit.audit_paper(buggy_docx)

            html_path = tmp / "audit.html"
            hres = thesis_audit.render_audit_html(rep, html_path, palette_name="warm-editorial")
            self.assertTrue(hres["ok"])
            self.assertTrue(html_path.is_file())

            static_res = ui_audit.audit_paths([html_path])
            self.assertEqual(static_res["error_count"], 0, static_res)
            self.assertEqual(static_res["warning_count"], 0, static_res)

            render_res = ui_audit.audit_rendered_html(html_path, out_dir=tmp / "ui_shots", check_dark=True)
            self.assertEqual(render_res["error_count"], 0, render_res)
            self.assertEqual(render_res["warning_count"], 0, render_res)

    def test_5_cli_end_to_end_json_html_and_strict_exit_codes(self) -> None:
        """CLI 端到端测试：--json、--report-html 与 --strict 返回码校验。"""
        script_path = SCRIPTS / "thesis_audit.py"
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_cli.png", size=(120, 80))
            buggy_docx = _build_buggy_docx(tmp / "buggy_cli.docx", low_png)
            html_out = tmp / "cli_audit.html"

            # 缺陷稿件 -> 退出码 1，且正常输出合法 JSON 与 HTML 报告
            proc_bad = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(script_path),
                    str(buggy_docx),
                    "--report-html",
                    str(html_out),
                    "--json",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_bad.returncode, 1, proc_bad.stderr)
            parsed_bad = json.loads(proc_bad.stdout)
            self.assertFalse(parsed_bad["ok"])
            self.assertTrue(html_out.is_file())

            # 规范稿件 -> 普通模式与 --strict 均返回 0
            clean_doc = docx.Document()
            sec = clean_doc.sections[0]
            sec.page_width = Cm(21.0)
            sec.page_height = Cm(29.7)
            sec.top_margin = Cm(2.5)
            sec.bottom_margin = Cm(2.5)
            sec.left_margin = Cm(2.5)
            sec.right_margin = Cm(2.5)
            clean_doc.add_heading("1 Introduction", level=1)
            clean_doc.add_paragraph("Clean academic manuscript paragraph referencing [1].")
            clean_doc.add_heading("References", level=1)
            clean_doc.add_paragraph("[1] SMITH J. Clean Academic Paper[J]. Journal of Computing, 2025, 12(1): 1-10.")
            clean_path = tmp / "clean_cli.docx"
            clean_doc.save(str(clean_path))

            proc_ok = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(script_path),
                    str(clean_path),
                    "--json",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stdout + "\n" + proc_ok.stderr)
            parsed_ok = json.loads(proc_ok.stdout)
            self.assertTrue(parsed_ok["ok"])
            self.assertEqual(parsed_ok["error_count"], 0)
            self.assertEqual(parsed_ok["warning_count"], 0)


if __name__ == "__main__":
    unittest.main()
