"""yf-design v3.6.0 第一波单测：交叉引用、脚注、:::subfigures、header_groups、DOCX 双栏分节与 init 脚手架端到端验收。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder
import latex_builder
import paper_ingest
import pdf_builder


class V360XrefFootnotesLayoutTests(unittest.TestCase):
    def test_init_paper_project_and_compile_end_to_end(self) -> None:
        engine, _ = latex_builder.detect_tex_engine()
        self.assertIsNotNone(engine, "本机未检测到 Tectonic/XeLaTeX 编译器，无法执行真编译验收")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj_dir = root / "scaffold"
            out_dir = root / "dist"

            init_res = paper_ingest.init_paper_project(proj_dir, template="cn-article")
            self.assertTrue(init_res["ok"], init_res)
            manuscript = Path(init_res["manuscript"])
            self.assertTrue(manuscript.is_file())
            self.assertTrue(Path(init_res["bib"]).is_file())
            self.assertTrue(Path(init_res["chart"]).is_file())

            res = paper_ingest.compile_markdown_paper(
                manuscript,
                out_dir,
                targets=("docx", "pdf", "latex"),
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["outputs"]["docx"]["ok"], res["outputs"]["docx"])
            self.assertTrue(res["outputs"]["pdf"]["ok"], res["outputs"]["pdf"])
            self.assertTrue(res["outputs"]["latex"]["generate"]["ok"], res["outputs"]["latex"]["generate"])
            self.assertEqual(res["outputs"]["latex"]["generate"]["lint"]["warnings"], [])
            build_res = res["outputs"]["latex"]["build"]
            self.assertTrue(build_res["ok"], build_res)
            self.assertEqual(build_res["engine"], "tectonic", build_res)
            self.assertTrue(Path(build_res["output"]).is_file())

    def test_subfigures_fence_xref_footnotes_all_three_targets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out"

            bib_path = root / "refs.bib"
            bib_path.write_text(
                """@inproceedings{vaswani2017,
  author = {Vaswani, Ashish and Shazeer, Noam},
  title = {Attention Is {All} You {Need}},
  booktitle = {NeurIPS},
  year = {2017}
}
""",
                encoding="utf-8",
            )

            chart_path = root / "sub_loss.chart.json"
            chart_path.write_text(
                json.dumps(
                    {
                        "type": "line",
                        "title": "子图损失曲线",
                        "xlabel": "Step",
                        "ylabel": "Loss",
                        "series": [{"name": "Ours", "x": [1, 2, 3], "y": [1.1, 0.7, 0.4]}],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            png_path = root / "sub_lat.png"
            Image.new("RGB", (480, 320), (31, 78, 121)).save(png_path)

            md_path = root / "paper.md"
            md_path.write_text(
                """---
title: 交叉引用、脚注与子图块三端一致性测试
authors:
  - 林一
affiliation: 智能排版实验室
date: 2026年12月
template: cn-paper
latex_template: cn-article
palette: academic-paper
bibliography: refs.bib
abstract: 测试统一 label 提取、交叉引用与脚注在 DOCX/PDF/LaTeX 三端的一致输出。
keywords:
  - 交叉引用
  - 脚注
---

## 1 方法与实验

核心公式见@eq:obj，总图见@fig:ablation，其中子图@fig:loss_sub 与@fig:lat_sub 分别展示损失与延迟，表格见@tab:bench[^1]。行内代码 `@fig:ablation` 不应被替换。

- 列表中的补充说明[^2]同样指向@tab:bench 与@eq:obj。

$$
y = \\alpha x + \\beta \\label{eq:obj}
$$

:::subfigures caption="多模型消融与延迟对比" label="fig:ablation" ncols="2"
![损失收敛子图](sub_loss.chart.json){#fig:loss_sub}
![推理延迟子图](sub_lat.png){#fig:lat_sub}
:::

<!-- caption: 核心指标对比 {#tab:bench} -->
| 方法 | 准确率 | 延迟 |
| :--- | ---: | ---: |
| 基线 | 86.2 | 15.0 |
| 本文 | 92.4 | 10.5 |

**表 2 补充实验表** {#tab:extra}
| 项 | 值 |
| :--- | ---: |
| A | 1 |

<!-- label: tab:lbl3 -->
| 键 | 数 |
| :--- | ---: |
| B | 2 |

## 参考文献

[^1]: 脚注一包含引用[@vaswani2017]与说明。
[^2]: 脚注二位于参考文献标题之后。
""",
                encoding="utf-8",
            )

            parsed = paper_ingest.parse_markdown_paper(md_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["footnotes"]["1"], "脚注一包含引用[@vaswani2017]与说明。")
            self.assertEqual(parsed["footnotes"]["2"], "脚注二位于参考文献标题之后。")
            tbls = parsed["sections"][0]["tables"]
            self.assertEqual(tbls[0].get("label"), "tab:bench")
            self.assertEqual(tbls[1].get("label"), "tab:extra")
            self.assertEqual(tbls[2].get("label"), "tab:lbl3")
            fig0 = parsed["sections"][0]["figures"][0]
            self.assertEqual(fig0.get("label"), "fig:ablation")
            self.assertEqual(fig0.get("ncols"), 2)
            self.assertEqual(fig0["subfigures"][0].get("label"), "fig:loss_sub")
            self.assertEqual(fig0["subfigures"][1].get("label"), "fig:lat_sub")

            res = paper_ingest.compile_markdown_paper(
                md_path,
                out_dir,
                targets=("docx", "pdf", "latex"),
            )
            self.assertTrue(res["ok"], res)

            # A. DOCX 校验
            docx_out = Path(res["outputs"]["docx"]["output"])
            docx_ext = docx_builder.extract_docx(docx_out)
            joined_docx = "\n".join(docx_ext["paragraphs"])
            self.assertIn("式 (1)", joined_docx)
            self.assertIn("图 1", joined_docx)
            self.assertIn("图 1(a)", joined_docx)
            self.assertIn("图 1(b)", joined_docx)
            self.assertIn("表 1", joined_docx)
            self.assertIn("[注1]", joined_docx)
            self.assertIn("[注2]", joined_docx)
            self.assertIn("脚注一包含引用[1]与说明。", joined_docx)
            self.assertIn("脚注二位于参考文献标题之后。", joined_docx)
            self.assertIn("@fig:ablation", joined_docx)  # 行内代码保持原样
            headings = [s["heading"] for s in docx_ext["sections"]]
            self.assertIn("注释", headings)
            with zipfile.ZipFile(docx_out, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn('w:vertAlign w:val="superscript"', doc_xml)

            # B. PDF HTML 校验
            html_text = Path(res["outputs"]["pdf"]["html"]).read_text(encoding="utf-8")
            self.assertIn('<a class="xref-link" href="#xref-eq-obj">式 (1)</a>', html_text)
            self.assertIn('<a class="xref-link" href="#xref-fig-ablation">图 1</a>', html_text)
            self.assertIn('<a class="xref-link" href="#xref-fig-loss_sub">图 1(a)</a>', html_text)
            self.assertIn('<a class="xref-link" href="#xref-fig-lat_sub">图 1(b)</a>', html_text)
            self.assertIn('<a class="xref-link" href="#xref-tab-bench">表 1</a>', html_text)
            self.assertIn('id="xref-eq-obj"', html_text)
            self.assertIn('id="xref-fig-ablation"', html_text)
            self.assertIn('id="xref-fig-loss_sub"', html_text)
            self.assertIn('id="xref-tab-bench"', html_text)
            self.assertIn('<a class="fn-ref" href="#fn-1"><sup>1</sup></a>', html_text)
            self.assertIn('<a class="fn-ref" href="#fn-2"><sup>2</sup></a>', html_text)
            self.assertIn('<section class="footnotes"><h2>注释</h2><ol class="fn-list">', html_text)
            self.assertIn('<li id="fn-1">', html_text)
            self.assertIn('<code class="inline-code">@fig:ablation</code>', html_text)

            # C. LaTeX 校验
            tex_path = Path(res["outputs"]["latex"]["generate"]["tex"])
            tex_text = tex_path.read_text(encoding="utf-8")
            self.assertIn(r"式~\eqref{eq:obj}", tex_text)
            self.assertIn(r"图~\ref{fig:ablation}", tex_text)
            self.assertIn(r"图~\ref{fig:loss_sub}", tex_text)
            self.assertIn(r"图~\ref{fig:lat_sub}", tex_text)
            self.assertIn(r"表~\ref{tab:bench}", tex_text)
            self.assertIn(r"\footnote{脚注一包含引用\cite{vaswani2017}与说明。}", tex_text)
            self.assertIn(r"\footnote{脚注二位于参考文献标题之后。}", tex_text)
            self.assertIn(r"\label{fig:ablation}", tex_text)
            self.assertIn(r"\label{fig:loss_sub}", tex_text)
            self.assertEqual(res["outputs"]["latex"]["generate"]["lint"]["warnings"], [])

            # D. lint_latex 第 7 项非阻塞 undefined-ref 预警校验
            bad_tex = root / "undef_ref.tex"
            bad_tex.write_text(
                "\\documentclass{article}\n\\begin{document}\nSee \\ref{fig:missing} and \\eqref{eq:nope}.\n\\end{document}\n",
                encoding="utf-8",
            )
            lint_res = latex_builder.lint_latex(bad_tex)
            self.assertTrue(lint_res["ok"], "undefined-ref 应为非阻塞 warning")
            undef_codes = [w["code"] for w in lint_res["warnings"]]
            self.assertEqual(undef_codes.count("undefined-ref"), 2)

    def test_header_groups_three_targets(self) -> None:
        spec = {
            "title": "两级分组表头三端一致性测试",
            "authors": ["周衡"],
            "template": "cn-paper",
            "latex_template": "cn-article",
            "palette": "academic-paper",
            "sections": [
                {
                    "heading": "1 实验对比",
                    "paragraphs": ["分组表头结果如@tab:grp 所示。"],
                    "tables": [
                        {
                            "caption": "表 1 多维指标分组对比",
                            "label": "tab:grp",
                            "header_groups": [
                                {"label": "", "span": 1},
                                {"label": "准确率指标", "span": 2},
                                {"label": "效率指标", "span": 2},
                            ],
                            "headers": ["模型", "Top-1(%)", "F1(%)", "延迟(ms)", "显存(GB)"],
                            "rows": [
                                ["Baseline", 88.1, 87.5, 16.4, 4.2],
                                ["Ours", 93.8, 93.2, 11.2, 3.1],
                            ],
                        }
                    ],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # DOCX
            docx_out = root / "grp.docx"
            d_res = docx_builder.build_docx(spec, docx_out)
            self.assertTrue(d_res["ok"], d_res)
            with zipfile.ZipFile(docx_out, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn('w:gridSpan w:val="2"', doc_xml)
            self.assertGreaterEqual(doc_xml.count("<w:tblHeader"), 2)
            self.assertIn("准确率指标", doc_xml)
            self.assertIn("效率指标", doc_xml)

            # PDF HTML
            html_text = pdf_builder.render_paper_html(spec)
            self.assertIn('<tr class="hdr-group">', html_text)
            self.assertIn('<th colspan="2" class="grp-head grp-named">准确率指标</th>', html_text)
            self.assertIn('<th colspan="2" class="grp-head grp-named">效率指标</th>', html_text)
            p_res = pdf_builder.build_paper_pdf(spec, root / "grp.pdf")
            self.assertTrue(p_res["ok"], p_res)

            # LaTeX
            tex_res = latex_builder.generate_latex_project(spec, root / "tex")
            self.assertTrue(tex_res["ok"], tex_res)
            tex_text = Path(tex_res["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\multicolumn{2}{c}{\textbf{准确率指标}}", tex_text)
            self.assertIn(r"\multicolumn{2}{c}{\textbf{效率指标}}", tex_text)
            self.assertIn(r"\cmidrule(lr){2-3}", tex_text)
            self.assertIn(r"\cmidrule(lr){4-5}", tex_text)

    def test_docx_two_column_continuous_section(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_path = root / "fig_col.png"
            Image.new("RGB", (600, 400), (40, 90, 140)).save(img_path)

            spec = {
                "title": "双栏连续分节测试论文",
                "authors": ["陈默"],
                "template": "cn-paper",
                "palette": "academic-paper",
                "columns": 2,
                "abstract": "标题与摘要保持首节单栏，正文经连续分节切换为双栏。",
                "keywords": ["双栏排版", "连续分节"],
                "sections": [
                    {
                        "heading": "1 正文双栏节",
                        "paragraphs": ["正文内容位于双栏连续分节中，验证栏宽与单图默认收窄至 3.0 英寸。"],
                        "figures": [
                            {"path": str(img_path), "caption": "图 1 双栏单图自动收窄验证", "label": "fig:narrow"}
                        ],
                    }
                ],
            }

            docx_out = root / "two_col.docx"
            res = docx_builder.build_docx(spec, docx_out)
            self.assertTrue(res["ok"], res)

            from docx import Document
            from docx.enum.section import WD_SECTION
            from docx.oxml.ns import qn

            doc = Document(docx_out)
            self.assertEqual(len(doc.sections), 2)
            # 首节保持单栏（无 w:num="2"）
            sec0_cols = doc.sections[0]._sectPr.find(qn("w:cols"))
            if sec0_cols is not None:
                self.assertNotEqual(sec0_cols.get(qn("w:num")), "2")
            # 第二节为连续分节且设置双栏
            self.assertEqual(doc.sections[1].start_type, WD_SECTION.CONTINUOUS)
            sec1_cols = doc.sections[1]._sectPr.find(qn("w:cols"))
            self.assertIsNotNone(sec1_cols)
            self.assertEqual(sec1_cols.get(qn("w:num")), "2")
            self.assertEqual(sec1_cols.get(qn("w:space")), "420")

            # 单图默认收窄至 3.0 英寸 (2743200 EMU)
            with zipfile.ZipFile(docx_out, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn('cx="2743200"', doc_xml)


if __name__ == "__main__":
    unittest.main()
