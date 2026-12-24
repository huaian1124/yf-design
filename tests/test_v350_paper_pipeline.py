"""yf-design v3.5.0 第一波单测：外部 .bib 解析与三端统一引用、*.chart.json 自动图表驱动、subfigures 三端并排渲染与 Tectonic 真编译端到端验收。"""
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


class V350PaperPipelineTests(unittest.TestCase):
    def test_parse_bibtex_nested_braces_quotes_multiline_and_commas(self) -> None:
        bib = r"""
% 头部注释
@comment{ignored comment {with nested braces}}

@inproceedings{vaswani2017,
  author = {Vaswani, Ashish and Shazeer, Noam and
            Parmar, Niki},
  title = {Attention Is {All} You {Need}: A {Transformer} Study, Part 1},
  booktitle = "Advances in {Neural} Information Processing Systems (NeurIPS)",
  year = {2017},
  pages = {5998--6008}
}

@article{he2016,
  author = "He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian",
  title = {{Deep} Residual Learning for {Image} Recognition},
  journal = {CVPR},
  year = 2016
}
"""
        entries = paper_ingest.parse_bibtex(bib)
        self.assertEqual(len(entries), 2)
        e1, e2 = entries
        self.assertEqual(e1["key"], "vaswani2017")
        self.assertEqual(e1["type"], "inproceedings")
        self.assertEqual(e1["author"], "Vaswani, Ashish and Shazeer, Noam and Parmar, Niki")
        self.assertEqual(e1["title"], "Attention Is All You Need: A Transformer Study, Part 1")
        self.assertEqual(e1["booktitle"], "Advances in Neural Information Processing Systems (NeurIPS)")
        self.assertEqual(e1["year"], "2017")

        self.assertEqual(e2["key"], "he2016")
        self.assertEqual(e2["type"], "article")
        self.assertEqual(e2["title"], "Deep Residual Learning for Image Recognition")
        self.assertEqual(e2["journal"], "CVPR")
        self.assertEqual(e2["year"], "2016")

    def test_end_to_end_markdown_bib_chart_subfigures_all_three_targets(self) -> None:
        engine, exe = latex_builder.detect_tex_engine()
        self.assertIsNotNone(engine, "本机未检测到 Tectonic/XeLaTeX 编译器，无法执行真编译验收")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "out"

            # 1. 外部 refs.bib（含嵌套花括号与多条文献，另含一条未引用文献验证按需排序）
            bib_path = root / "refs.bib"
            bib_path.write_text(
                """@inproceedings{vaswani2017,
  author = {Vaswani, Ashish and Shazeer, Noam and Parmar, Niki},
  title = {Attention Is {All} You {Need}: A {Transformer} Architecture},
  booktitle = {NeurIPS},
  year = {2017}
}

@inproceedings{he2016,
  author = "He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian",
  title = {{Deep} Residual Learning for {Image} Recognition, Vol. 1},
  booktitle = "CVPR",
  year = {2016}
}

@article{uncited1998,
  author = {LeCun, Yann},
  title = {Gradient-Based Learning Applied to Document Recognition},
  journal = {Proceedings of the IEEE},
  year = {1998}
}
""",
                encoding="utf-8",
            )

            # 2. 自动图表配置 loss_curve.chart.json（折线图）
            chart_path = root / "loss_curve.chart.json"
            chart_spec = {
                "type": "line",
                "title": "训练与验证损失收敛曲线",
                "xlabel": "Epoch",
                "ylabel": "Loss",
                "series": [
                    {"name": "Train", "x": [1, 2, 3, 4, 5], "y": [1.45, 0.92, 0.61, 0.43, 0.31]},
                    {"name": "Val", "x": [1, 2, 3, 4, 5], "y": [1.52, 1.01, 0.72, 0.55, 0.46]},
                ],
            }
            chart_path.write_text(json.dumps(chart_spec, ensure_ascii=False, indent=2), encoding="utf-8")

            # 3. 两张用于 subfigures 并排测试的子图 PNG
            fig_a = root / "sub_a.png"
            fig_b = root / "sub_b.png"
            Image.new("RGB", (480, 320), (31, 78, 121)).save(fig_a)
            Image.new("RGB", (480, 320), (168, 72, 48)).save(fig_b)

            # 4. 单源 Markdown（含 bibliography、单引/多引、缺失引用键、*.chart.json 与 subfigures）
            md_path = root / "paper.md"
            md_path.write_text(
                """---
title: 基于单源 Markdown 的三端学术论文自动化编排研究
authors:
  - 陈一
  - 林二
affiliation: 计算传播与智能排版实验室
date: 2026年12月
template: cn-paper
latex_template: cn-article
palette: academic-paper
bibliography: refs.bib
abstract: 本文验证外部 BibTeX 统一引用、自动图表驱动与多子图并排渲染在 DOCX、PDF 与 LaTeX 三端的一致性。
keywords:
  - 单源出版
  - BibTeX
  - 科研图表
---

## 1 引言

自注意力机制在序列建模中展现了卓越性能 [@vaswani2017]。后续研究进一步结合残差连接与多尺度表征 [@vaswani2017; @he2016]，在学习率 $\\eta = 0.01$ 与 `AdamW` 优化器下实现了 **稳定收敛**。

- 关键发现：联合架构在多个基准上显著优于单分支基线 [@he2016]，但缺失文献 [@missing2099] 应记录告警而非静默失败。

## 2 实验结果与可视化

![图 1 训练与验证损失收敛曲线](loss_curve.chart.json)

<!-- subfigures: 图 2 不同模块消融与延迟并排对比 -->
![准确率对比](sub_a.png)
![端侧延迟对比](sub_b.png)
""",
                encoding="utf-8",
            )

            res = paper_ingest.compile_markdown_paper(
                md_path,
                out_dir,
                targets=("docx", "pdf", "latex"),
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(
                any("missing2099" in w for w in res.get("warnings", [])),
                f"缺失引用键应记录在 warnings 中：{res.get('warnings')}",
            )

            # 校验 .paper.json 记录 bibtex、按引用顺序的 references 与 generated_figures
            paper_json = json.loads(Path(res["spec"]).read_text(encoding="utf-8"))
            self.assertIn("bibtex", paper_json)
            self.assertEqual([r["key"] for r in paper_json["references"]], ["vaswani2017", "he2016"])
            self.assertEqual(len(paper_json.get("generated_figures", [])), 1)
            gen_fig = paper_json["generated_figures"][0]
            self.assertTrue(Path(gen_fig["png"]).is_file())
            self.assertTrue(Path(gen_fig["pdf"]).is_file())

            # === A. 校验 DOCX ===
            docx_out = Path(res["outputs"]["docx"]["output"])
            self.assertTrue(docx_out.is_file())
            self.assertTrue(res["outputs"]["docx"]["ok"], res["outputs"]["docx"])
            docx_ext = docx_builder.extract_docx(docx_out)
            joined_docx = "\n".join(docx_ext["paragraphs"])
            self.assertIn("[1]", joined_docx)
            self.assertIn("[1, 2]", joined_docx)
            self.assertIn("[@missing2099]", joined_docx)
            self.assertIn("Attention Is All You Need", joined_docx)
            self.assertIn("Deep Residual Learning", joined_docx)
            with zipfile.ZipFile(docx_out, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                media = [n for n in zf.namelist() if n.startswith("word/media/")]
            self.assertGreaterEqual(len(media), 3, f"应嵌入自动生成图表 PNG 与 2 张子图，实得：{media}")
            self.assertIn('w:tblLayout w:type="fixed"', doc_xml)
            self.assertIn("(a) 准确率对比", doc_xml)
            self.assertIn("(b) 端侧延迟对比", doc_xml)
            self.assertIn("图 2 不同模块消融与延迟并排对比", doc_xml)

            # === B. 校验 PDF HTML 与 PDF ===
            pdf_res = res["outputs"]["pdf"]
            self.assertTrue(pdf_res["ok"], pdf_res)
            html_text = Path(pdf_res["html"]).read_text(encoding="utf-8")
            self.assertIn('<a class="cite-link" href="#ref-1">[1]</a>', html_text)
            self.assertIn('<a class="cite-link" href="#ref-2">[2]</a>', html_text)
            self.assertIn('<li id="ref-1">', html_text)
            self.assertIn('<li id="ref-2">', html_text)
            self.assertNotIn("{'key':", html_text)
            self.assertNotIn('{"key":', html_text)
            self.assertIn("Attention Is All You Need", html_text)
            self.assertIn("subfig-grid", html_text)
            self.assertIn("(a) 准确率对比", html_text)
            self.assertIn("(b) 端侧延迟对比", html_text)
            pdf_insp = pdf_builder.inspect_pdf(Path(pdf_res["output"]))
            self.assertTrue(pdf_insp["ok"], pdf_insp)

            # === C. 校验 LaTeX 工程与 Tectonic 真编译 ===
            latex_res = res["outputs"]["latex"]
            tex_path = Path(latex_res["generate"]["tex"])
            tex_text = tex_path.read_text(encoding="utf-8")
            self.assertIn(r"\cite{vaswani2017}", tex_text)
            self.assertIn(r"\cite{vaswani2017,he2016}", tex_text)
            self.assertNotIn(r"\nocite{*}", tex_text)
            self.assertIn("loss_curve.pdf", tex_text)
            self.assertTrue((tex_path.parent / "loss_curve.pdf").is_file())
            self.assertIn(r"\begin{subfigure}", tex_text)

            build_res = latex_res["build"]
            self.assertTrue(build_res["ok"], build_res)
            self.assertEqual(build_res["engine"], "tectonic", f"期望本机 Tectonic 真编译，实得：{build_res}")
            self.assertTrue(Path(build_res["output"]).is_file())


if __name__ == "__main__":
    unittest.main()
