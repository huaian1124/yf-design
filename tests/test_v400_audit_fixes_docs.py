"""yf-design v4.0.0 第一波文档出版类 P0/P1/P2 审计缺陷确定性回归测试。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

from docx import Document
from lxml import etree
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder
import latex_builder
import paper_ingest
import pdf_builder
import table_builder


class V400AuditFixesDocsTests(unittest.TestCase):
    def test_p0_1_single_pass_latex_escape_and_table_escape(self) -> None:
        raw = r"A\B & 50% $9 #1 a_b {x} ~ ^"
        esc = latex_builder._esc_tex(raw)
        self.assertIn(r"\textbackslash{}", esc)
        self.assertNotIn(r"\textbackslash\{\}", esc)
        self.assertIn(r"\&", esc)
        self.assertIn(r"\%", esc)
        self.assertIn(r"\$", esc)
        self.assertIn(r"\#", esc)
        self.assertIn(r"\_", esc)
        self.assertIn(r"\{x\}", esc)
        self.assertIn(r"\textasciitilde{}", esc)
        self.assertIn(r"\textasciicircum{}", esc)

        tex_tbl = table_builder.export_academic_table(
            ["模型", "路径与符号"],
            [["M1", r"C:\data ~ 10^3 & 50%"]],
            caption=r"测试\表格 ~ ^",
            fmt="latex",
        )
        self.assertIn(r"\textbackslash{}", tex_tbl)
        self.assertNotIn(r"\textbackslash\{\}", tex_tbl)
        self.assertIn(r"\textasciitilde{}", tex_tbl)
        self.assertIn(r"\textasciicircum{}", tex_tbl)
        self.assertIn(r"\&", tex_tbl)
        self.assertIn(r"\%", tex_tbl)

    def test_p0_2_cn_thesis_header_truncates_before_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            # 第 32 个字符正好落在特殊字符上，若先转义再截断会把 \textbackslash{} 或 \% 拦腰斩断
            tricky_title = "基于深度学习的多模态信号处理系统性能评测与优化" + "A" * 8 + r"\100%_test"
            spec = {
                "title": tricky_title,
                "authors": ["张明远"],
                "abstract": "测试摘要。",
                "sections": [{"heading": "1 引言", "paragraphs": ["正文测试。"]}],
            }
            res = latex_builder.generate_latex_project(spec, out_dir, template="cn-thesis")
            self.assertTrue(res["ok"], res)
            tex_text = Path(res["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\fancyhead[R]{\small\color{yfMuted}" + latex_builder._esc_tex(tricky_title[:32]) + "}", tex_text)
            self.assertNotIn(r"\textbackslash\{\}", tex_text)

    def test_p0_3_pdf_page_size_whitelist_and_css_running_header(self) -> None:
        spec_bad = {
            "title": "R&D \"Alpha\" \\ Test\n</style>",
            "page_size": "A4; } body { display: none; } @page { size: A4",
            "sections": [{"heading": "1 引言", "paragraphs": ["内容。"]}],
        }
        html_out = pdf_builder.render_paper_html(spec_bad)
        self.assertIn("size: A4;", html_out)
        self.assertNotIn("display: none", html_out)
        # running_header 不应包含 &amp;，且应转义双引号/反斜杠并拦截 </style
        self.assertIn(r'content: "R&D \"Alpha\" \\ Test <\/style>";', html_out)
        style_block = html_out.split("<style>", 1)[1].split("</style>", 1)[0]
        self.assertNotIn("&amp;", style_block)

        spec_ok = {
            "title": "Valid Page Size",
            "page_size": "210mm 297mm landscape",
            "sections": [{"heading": "1 Intro", "paragraphs": ["Text."]}],
        }
        html_ok = pdf_builder.render_paper_html(spec_ok)
        self.assertIn("size: 210mm 297mm landscape;", html_ok)

    def test_p0_4_cross_drive_relpath_fallback_in_import(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_path = root / "fig.png"
            Image.new("RGB", (200, 120), (40, 80, 120)).save(img_path)
            spec = {
                "title": "跨盘符导入测试",
                "sections": [
                    {
                        "heading": "1 测试",
                        "paragraphs": ["正文内容。"],
                        "figures": [{"path": str(img_path), "caption": "图 1"}],
                    }
                ],
            }
            src_docx = root / "src.docx"
            src_pdf = root / "src.pdf"
            self.assertTrue(docx_builder.build_docx(spec, src_docx)["ok"])
            self.assertTrue(pdf_builder.build_paper_pdf(spec, src_pdf, base_dir=root)["ok"])

            with mock.patch("paper_ingest.os.path.relpath", side_effect=ValueError("path is on mount 'D:', start on mount 'C:'")):
                md_docx = root / "out_docx.md"
                res_d = paper_ingest.import_docx_to_markdown(src_docx, md_docx)
                self.assertTrue(res_d["ok"], res_d)
                self.assertEqual(len(res_d["assets"]), 1)
                expected_d = Path(res_d["assets"][0]).resolve().as_posix()
                self.assertIn(f"![图 1]({expected_d})", md_docx.read_text(encoding="utf-8"))

                md_pdf = root / "out_pdf.md"
                res_p = paper_ingest.import_pdf_to_markdown(src_pdf, md_pdf)
                self.assertTrue(res_p["ok"], res_p)
                self.assertEqual(len(res_p["assets"]), 1)
                expected_p = Path(res_p["assets"][0]).resolve().as_posix()
                self.assertIn(f"![图 1]({expected_p})", md_pdf.read_text(encoding="utf-8"))

    def test_p1_1_consecutive_h3_headings_are_siblings_not_nested(self) -> None:
        md = """---
title: 三级标题并列测试
---

## 2 实验

总述段落。

### 2.1 数据集

数据集说明。

### 2.2 评价指标

指标说明。

### 2.3 消融分析

消融说明。
"""
        spec = paper_ingest.parse_markdown_paper(md)
        self.assertEqual(len(spec["sections"]), 1)
        sec2 = spec["sections"][0]
        self.assertEqual(sec2["heading"], "2 实验")
        subs = sec2.get("subsections", [])
        self.assertEqual([s["heading"] for s in subs], ["2.1 数据集", "2.2 评价指标", "2.3 消融分析"])
        for sub in subs:
            self.assertNotIn("subsections", sub)
        self.assertEqual(subs[0]["paragraphs"], ["数据集说明。"])
        self.assertEqual(subs[1]["paragraphs"], ["指标说明。"])
        self.assertEqual(subs[2]["paragraphs"], ["消融说明。"])

        # 无 ## 前导的 ### 应挂载到默认节
        spec_orphan = paper_ingest.parse_markdown_paper("### 独立子节A\n\n段A\n\n### 独立子节B\n\n段B\n")
        self.assertEqual(len(spec_orphan["sections"]), 1)
        self.assertEqual(
            [s["heading"] for s in spec_orphan["sections"][0]["subsections"]],
            ["独立子节A", "独立子节B"],
        )

    def test_p1_2_latex_inline_code_currency_bold_italic_and_compile(self) -> None:
        rendered = latex_builder._render_tex_inline(
            "使用 `lr_schedule $1 @fig:a` 将成本从 $100 降至 $200，实现 **显著提升** 与 *稳定收敛*，满足 $E = mc^2$。"
        )
        self.assertIn(r"\texttt{lr\_schedule \$1 @fig:a}", rendered)
        self.assertIn(r"\$100 降至 \$200", rendered)
        self.assertIn(r"\textbf{显著提升}", rendered)
        self.assertIn(r"\textit{稳定收敛}", rendered)
        self.assertIn(r"$E = mc^2$", rendered)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            spec = {
                "title": "LaTeX 行内富文本与货币实测",
                "authors": ["测试作者"],
                "abstract": "在摘要中验证 `opt_v2`、成本 $100 降至 $200 与公式 $\\alpha = 0.5$。",
                "sections": [
                    {
                        "heading": "1 验证",
                        "paragraphs": [
                            "核心函数 `calc_loss_v1` 将推理成本从 $100 降至 $200，达成 **95% 准确率** 与 *低方差*，并满足 $y = ax + b$。"
                        ],
                    }
                ],
            }
            gen = latex_builder.generate_latex_project(spec, out_dir, template="cn-article")
            self.assertTrue(gen["ok"], gen)
            engine, _exe = latex_builder.detect_tex_engine(out_dir)
            if engine:
                build = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
                self.assertTrue(build["ok"], build)
                self.assertTrue(Path(build["output"]).is_file())

    def test_p1_3_init_paper_project_uses_series_label(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = paper_ingest.init_paper_project(Path(td) / "proj", template="cn-article")
            self.assertTrue(res["ok"], res)
            chart_spec = json.loads(Path(res["chart"]).read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(chart_spec["series"]), 2)
            for s in chart_spec["series"]:
                self.assertIn("label", s)
                self.assertNotIn("name", s)

    def test_p1_4_docx_list_paragraph_fallback_without_list_styles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base_tpl = root / "base.docx"
            stripped_tpl = root / "no_list_styles.docx"
            Document().save(base_tpl)

            # 从模板 word/styles.xml 中移除 List Bullet 与 List Number 样式
            w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            with zipfile.ZipFile(base_tpl, "r") as zin, zipfile.ZipFile(stripped_tpl, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    raw = zin.read(item.filename)
                    if item.filename == "word/styles.xml":
                        s_root = etree.fromstring(raw)
                        for st in list(s_root.findall(f"{{{w_ns}}}style")):
                            name_el = st.find(f"{{{w_ns}}}name")
                            nm = (name_el.get(f"{{{w_ns}}}val") if name_el is not None else "") or ""
                            if nm.lower() in ("list bullet", "list number"):
                                s_root.remove(st)
                        raw = etree.tostring(s_root, xml_declaration=True, encoding="UTF-8", standalone=True)
                    zout.writestr(item, raw)

            out_docx = root / "out.docx"
            spec = {
                "title": "缺失列表样式母版回退测试",
                "sections": [
                    {
                        "heading": "1 列表测试",
                        "bullets": ["无序项甲", "无序项乙"],
                        "ordered_bullets": ["有序项一", "有序项二"],
                    }
                ],
            }
            res = docx_builder.build_docx(spec, out_docx, template_docx=stripped_tpl)
            self.assertTrue(res["ok"], res)
            doc = Document(str(out_docx))
            texts = [p.text for p in doc.paragraphs]
            self.assertIn("• 无序项甲", texts)
            self.assertIn("• 无序项乙", texts)
            self.assertIn("1. 有序项一", texts)
            self.assertIn("2. 有序项二", texts)

    def test_p1_5_bib_dict_escaping_special_chars(self) -> None:
        spec = {
            "references": [
                {
                    "key": "smith2026",
                    "type": "article",
                    "author": "Smith, A. & Lee, B.",
                    "title": "Achieving 99% Precision on data_v2 #1",
                    "journal": "Journal of {AI} & ML",
                    "url": "https://example.com/a_b?x=1&y=2#top",
                    "doi": "10.1000/test_123",
                    "year": "2026",
                }
            ]
        }
        bib_text, keys = latex_builder._build_bib_entries(spec)
        self.assertEqual(keys, ["smith2026"])
        self.assertIn(r"author = {Smith, A. \& Lee, B.}", bib_text)
        self.assertIn(r"title = {Achieving 99\% Precision on data\_v2 \#1}", bib_text)
        self.assertIn(r"journal = {Journal of {AI} \& ML}", bib_text)
        self.assertIn("url = {https://example.com/a_b?x=1&y=2#top}", bib_text)
        self.assertIn("doi = {10.1000/test_123}", bib_text)

    def test_p1_6_compile_markdown_paper_no_same_basename_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            d1 = root / "exp1"
            d2 = root / "exp2"
            d1.mkdir()
            d2.mkdir()
            img1 = d1 / "loss.png"
            img2 = d2 / "loss.png"
            Image.new("RGB", (120, 80), (220, 40, 40)).save(img1)
            Image.new("RGB", (120, 80), (40, 80, 220)).save(img2)
            self.assertNotEqual(img1.read_bytes(), img2.read_bytes())

            md_path = root / "paper.md"
            md_path.write_text(
                """---
title: 同名图片防覆盖测试
---

## 1 实验

![实验一损失](exp1/loss.png){#fig:l1}

![实验二损失](exp2/loss.png){#fig:l2}
""",
                encoding="utf-8",
            )
            out_dir = root / "dist"
            res = paper_ingest.compile_markdown_paper(md_path, out_dir, targets=("latex",))
            self.assertTrue(res["ok"], res)
            tex_dir = out_dir / "latex"
            copied_1 = tex_dir / "loss.png"
            copied_2 = tex_dir / "loss_2.png"
            self.assertTrue(copied_1.is_file())
            self.assertTrue(copied_2.is_file())
            self.assertEqual(copied_1.read_bytes(), img1.read_bytes())
            self.assertEqual(copied_2.read_bytes(), img2.read_bytes())
            tex_txt = (tex_dir / "main.tex").read_text(encoding="utf-8")
            self.assertIn(r"\includegraphics[width=0.86\linewidth]{loss.png}", tex_txt)
            self.assertIn(r"\includegraphics[width=0.86\linewidth]{loss_2.png}", tex_txt)

    def test_p1_7_and_p2_2_abstract_rich_en_refs_code_lang_and_missing_fig_path(self) -> None:
        spec = {
            "title": "摘要富文本与边界防护测试",
            "abstract": "本文基于 $\\lambda=0.1$ 提出新方法[@k1]。",
            "abstract_en": "We propose a method with $\\alpha=0.2$ [@k1].",
            "keywords": ["排版", "公式"],
            "keywords_en": ["Typesetting", "Math"],
            "references": [
                {"key": "k1", "author": "Zhang, M.", "title": "Sparse Matrix Tricks"},
                {"key": "k2", "title": "Only Title And Year", "year": "2026"},
            ],
            "sections": [
                {
                    "heading": "1 测试",
                    "paragraphs": ["正文引用[@k1]。"],
                    "code_blocks": [{"language": "python", "code": "print(1)"}],
                    "figures": [
                        {"caption": "缺少 path 的坏图"},
                        {"caption": "空子图", "subfigures": [{"caption": "坏子图"}]},
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # PDF HTML
            html_out = pdf_builder.render_paper_html(spec, base_dir=root)
            self.assertIn('class="math-inline"', html_out)
            self.assertIn('href="#ref-1">[1]</a>', html_out)
            self.assertIn("Abstract: </strong>", html_out)
            self.assertIn("Keywords: </strong>Typesetting; Math", html_out)
            self.assertIn("PYTHON", html_out)
            self.assertNotIn("缺少 path 的坏图", html_out)

            # LaTeX
            tex_res = latex_builder.generate_latex_project(spec, root / "tex", template="cn-article")
            self.assertTrue(tex_res["ok"], tex_res)
            tex_txt = Path(tex_res["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"$\lambda=0.1$", tex_txt)
            self.assertIn(r"\cite{k1}", tex_txt)
            self.assertIn("Abstract:", tex_txt)
            self.assertNotIn("缺少 path 的坏图", tex_txt)

            # DOCX
            out_docx = root / "paper.docx"
            d_res = docx_builder.build_docx(spec, out_docx, base_dir=root)
            self.assertTrue(d_res["ok"], d_res)
            doc = Document(str(out_docx))
            full_text = "\n".join(p.text for p in doc.paragraphs)
            self.assertIn("[1]", full_text)
            self.assertIn("Zhang, M. Sparse Matrix Tricks.", full_text)
            self.assertIn("Only Title And Year. 2026.", full_text)
            self.assertNotIn(". .", full_text)
            self.assertNotIn(", .", full_text)
            # 代码块使用 language 字段也应正确显示 PYTHON
            tbl_text = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
            self.assertIn("PYTHON", tbl_text)

    def test_p2_1_and_p2_2_empty_table_headers_xlsx_close_and_escaped_pipe_table(self) -> None:
        with self.assertRaisesRegex(ValueError, "表头 headers 不能为空"):
            table_builder.export_academic_table([], [], fmt="latex")

        # 验证 audit_xlsx 与 _load_xlsx_sheet 关闭句柄后文件可立即删除（Windows 防锁文件）
        with tempfile.TemporaryDirectory() as td:
            xlsx_path = Path(td) / "demo.xlsx"
            res = table_builder.build_xlsx(
                {"title": "测试表", "headers": ["项", "值"], "rows": [["A", 1], ["B", 2]]},
                xlsx_path,
            )
            self.assertTrue(res["ok"], res)
            loaded = table_builder._load_xlsx_sheet(xlsx_path)
            self.assertEqual(loaded["headers"], ["项", "值"])
            xlsx_path.unlink()
            self.assertFalse(xlsx_path.exists())

        # Markdown 管道表格转义竖线 \| 往返不丢列
        md_tbl = """---
title: 转义竖线测试
---

## 1 表格

| 条件 | 表达式 | 结果 |
| --- | --- | --- |
| 场景A | P(A \\| B) | 0.92 |
| 场景B | x \\| y \\| z | 0.88 |
"""
        spec = paper_ingest.parse_markdown_paper(md_tbl)
        tbl = spec["sections"][0]["tables"][0]
        self.assertEqual(tbl["headers"], ["条件", "表达式", "结果"])
        self.assertEqual(len(tbl["rows"]), 2)
        self.assertEqual(tbl["rows"][0], ["场景A", "P(A | B)", 0.92])
        self.assertEqual(tbl["rows"][1], ["场景B", "x | y | z", 0.88])


if __name__ == "__main__":
    unittest.main()
