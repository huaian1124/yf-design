"""v5.38.0 Pillar 1 单元测试：纯标准库 OMML->LaTeX AST 还原引擎与 paper_ingest 双向公式闭环。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _omml_to_latex import extract_omath_latex, omml_to_latex
import paper_ingest

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _parse_omml(inner_xml: str, *, use_lxml: bool = False):
    full = f'<m:oMath xmlns:m="{M_NS}" xmlns:w="{W_NS}">{inner_xml}</m:oMath>'
    if use_lxml:
        from lxml import etree
        return etree.fromstring(full.encode("utf-8"))
    return ET.fromstring(full)


class TestOmmlToLatex(unittest.TestCase):
    def test_fraction_and_binom(self) -> None:
        frac = _parse_omml(
            "<m:f><m:num><m:r><m:t>a+b</m:t></m:r></m:num><m:den><m:r><m:t>c</m:t></m:r></m:den></m:f>"
        )
        self.assertEqual(omml_to_latex(frac), r"\frac{a+b}{c}")
        self.assertEqual(extract_omath_latex(frac), r"\frac{a+b}{c}")

        binom = _parse_omml(
            '<m:f><m:fPr><m:type m:val="noBar"/></m:fPr>'
            "<m:num><m:r><m:t>n</m:t></m:r></m:num><m:den><m:r><m:t>k</m:t></m:r></m:den></m:f>"
        )
        self.assertEqual(omml_to_latex(binom), r"\binom{n}{k}")

        binom_hide = _parse_omml(
            '<m:f><m:fPr><m:barHide m:val="1"/></m:fPr>'
            "<m:num><m:r><m:t>m</m:t></m:r></m:num><m:den><m:r><m:t>r</m:t></m:r></m:den></m:f>"
        )
        self.assertEqual(omml_to_latex(binom_hide), r"\binom{m}{r}")

    def test_scripts_and_pre(self) -> None:
        sup = _parse_omml("<m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup>")
        self.assertEqual(omml_to_latex(sup), "x^{2}")

        sub = _parse_omml("<m:sSub><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sub><m:r><m:t>i</m:t></m:r></m:sub></m:sSub>")
        self.assertEqual(omml_to_latex(sub), "x_{i}")

        ss = _parse_omml(
            "<m:sSubSup><m:e><m:r><m:t>θ</m:t></m:r></m:e>"
            "<m:sub><m:r><m:t>t</m:t></m:r></m:sub><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSubSup>"
        )
        self.assertEqual(omml_to_latex(ss), r"\theta_{t}^{2}")

        pre = _parse_omml(
            "<m:sPre><m:sub><m:r><m:t>a</m:t></m:r></m:sub>"
            "<m:sup><m:r><m:t>b</m:t></m:r></m:sup><m:e><m:r><m:t>X</m:t></m:r></m:e></m:sPre>"
        )
        self.assertEqual(omml_to_latex(pre), "{}_{a}^{b}X")

    def test_radical_and_nary(self) -> None:
        sqrt = _parse_omml(
            '<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e><m:r><m:t>x+1</m:t></m:r></m:e></m:rad>'
        )
        self.assertEqual(omml_to_latex(sqrt), r"\sqrt{x+1}")

        nroot = _parse_omml(
            "<m:rad><m:deg><m:r><m:t>3</m:t></m:r></m:deg><m:e><m:r><m:t>y</m:t></m:r></m:e></m:rad>"
        )
        self.assertEqual(omml_to_latex(nroot), r"\sqrt[3]{y}")

        nary_sum = _parse_omml(
            '<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr>'
            "<m:sub><m:r><m:t>i=1</m:t></m:r></m:sub><m:sup><m:r><m:t>N</m:t></m:r></m:sup>"
            "<m:e><m:r><m:t>x</m:t></m:r></m:e></m:nary>"
        )
        self.assertEqual(omml_to_latex(nary_sum), r"\sum_{i=1}^{N} x")

        nary_int = _parse_omml(
            '<m:nary><m:naryPr><m:chr m:val="∫"/></m:naryPr>'
            "<m:sub><m:r><m:t>0</m:t></m:r></m:sub><m:sup><m:r><m:t>∞</m:t></m:r></m:sup>"
            "<m:e><m:r><m:t>f(x)dx</m:t></m:r></m:e></m:nary>"
        )
        self.assertEqual(omml_to_latex(nary_int), r"\int_{0}^{\infty} f(x)dx")

    def test_delimiters_cases_matrix_eqarr(self) -> None:
        cases = _parse_omml(
            '<m:d><m:dPr><m:begChr m:val="{"/><m:endChr m:val=""/></m:dPr><m:e>'
            "<m:m>"
            "<m:mr><m:e><m:r><m:t>x</m:t></m:r></m:e><m:e><m:r><m:t>x≥0</m:t></m:r></m:e></m:mr>"
            "<m:mr><m:e><m:r><m:t>-x</m:t></m:r></m:e><m:e><m:r><m:t>x&lt;0</m:t></m:r></m:e></m:mr>"
            "</m:m></m:e></m:d>"
        )
        self.assertEqual(omml_to_latex(cases), r"\begin{cases} x & x\ge 0 \\ -x & x<0 \end{cases}")

        aligned_m = _parse_omml(
            "<m:m>"
            '<m:mPr><m:mcs><m:mc><m:mcPr><m:count m:val="1"/><m:mcJc m:val="right"/></m:mcPr></m:mc>'
            '<m:mc><m:mcPr><m:count m:val="1"/><m:mcJc m:val="left"/></m:mcPr></m:mc></m:mcs></m:mPr>'
            "<m:mr><m:e><m:r><m:t>y</m:t></m:r></m:e><m:e><m:r><m:t>=ax+b</m:t></m:r></m:e></m:mr>"
            "<m:mr><m:e><m:r><m:t></m:t></m:r></m:e><m:e><m:r><m:t>=c</m:t></m:r></m:e></m:mr>"
            "</m:m>"
        )
        self.assertEqual(omml_to_latex(aligned_m), r"\begin{aligned} y & =ax+b \\ & =c \end{aligned}")

        bmatrix = _parse_omml(
            "<m:m>"
            "<m:mr><m:e><m:r><m:t>1</m:t></m:r></m:e><m:e><m:r><m:t>2</m:t></m:r></m:e></m:mr>"
            "<m:mr><m:e><m:r><m:t>3</m:t></m:r></m:e><m:e><m:r><m:t>4</m:t></m:r></m:e></m:mr>"
            "</m:m>"
        )
        self.assertEqual(omml_to_latex(bmatrix), r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}")

        pmatrix = _parse_omml(
            '<m:d><m:dPr><m:begChr m:val="("/><m:endChr m:val=")"/></m:dPr><m:e>'
            "<m:m>"
            "<m:mr><m:e><m:r><m:t>1</m:t></m:r></m:e><m:e><m:r><m:t>0</m:t></m:r></m:e></m:mr>"
            "<m:mr><m:e><m:r><m:t>0</m:t></m:r></m:e><m:e><m:r><m:t>1</m:t></m:r></m:e></m:mr>"
            "</m:m></m:e></m:d>"
        )
        self.assertEqual(omml_to_latex(pmatrix), r"\begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix}")

        eqarr = _parse_omml(
            "<m:eqArr><m:e><m:r><m:t>a=1</m:t></m:r></m:e><m:e><m:r><m:t>b=2</m:t></m:r></m:e></m:eqArr>"
        )
        self.assertEqual(omml_to_latex(eqarr), r"\begin{aligned} a=1 \\ b=2 \end{aligned}")

    def test_acc_bar_func_lim_groupchr_and_styles(self) -> None:
        acc_hat = _parse_omml('<m:acc><m:accPr><m:chr m:val="\u0302"/></m:accPr><m:e><m:r><m:t>y</m:t></m:r></m:e></m:acc>')
        self.assertEqual(omml_to_latex(acc_hat), r"\hat{y}")

        acc_vec = _parse_omml('<m:acc><m:accPr><m:chr m:val="\u20d7"/></m:accPr><m:e><m:r><m:t>v</m:t></m:r></m:e></m:acc>')
        self.assertEqual(omml_to_latex(acc_vec), r"\vec{v}")

        bar_top = _parse_omml('<m:bar><m:barPr><m:pos m:val="top"/></m:barPr><m:e><m:r><m:t>x</m:t></m:r></m:e></m:bar>')
        bar_bot = _parse_omml('<m:bar><m:barPr><m:pos m:val="bot"/></m:barPr><m:e><m:r><m:t>x</m:t></m:r></m:e></m:bar>')
        self.assertEqual(omml_to_latex(bar_top), r"\overline{x}")
        self.assertEqual(omml_to_latex(bar_bot), r"\underline{x}")

        func = _parse_omml("<m:func><m:fName><m:r><m:t>sin</m:t></m:r></m:fName><m:e><m:r><m:t>θ</m:t></m:r></m:e></m:func>")
        self.assertEqual(omml_to_latex(func), r"\sin\theta")

        lim_low = _parse_omml("<m:limLow><m:e><m:r><m:t>lim</m:t></m:r></m:e><m:lim><m:r><m:t>x→0</m:t></m:r></m:lim></m:limLow>")
        self.assertEqual(omml_to_latex(lim_low), r"\lim_{x\to 0}")

        gc = _parse_omml(
            '<m:groupChr><m:groupChrPr><m:chr m:val="⏟"/><m:pos m:val="bot"/></m:groupChrPr>'
            "<m:e><m:r><m:t>a+b</m:t></m:r></m:e></m:groupChr>"
        )
        self.assertEqual(omml_to_latex(gc), r"\underbrace{a+b}")

        styles = _parse_omml(
            '<m:r><m:rPr><m:scr m:val="script"/></m:rPr><m:t>L</m:t></m:r>'
            '<m:r><m:rPr><m:scr m:val="double-struck"/></m:rPr><m:t>R</m:t></m:r>'
            '<m:r><m:rPr><m:scr m:val="fraktur"/></m:rPr><m:t>g</m:t></m:r>'
            '<m:r><m:rPr><m:sty m:val="b"/></m:rPr><m:t>W</m:t></m:r>'
            '<m:r><m:rPr><m:nor/></m:rPr><m:t>err</m:t></m:r>'
        )
        self.assertEqual(omml_to_latex(styles), r"\mathcal{L}\mathbb{R}\mathfrak{g}\mathbf{W}\mathrm{err}")

    def test_unicode_macro_spacing_and_lxml_compat(self) -> None:
        node = _parse_omml("<m:r><m:t>αx+βy≤𝔼[ℒ(ℝ)]</m:t></m:r>")
        out = omml_to_latex(node)
        self.assertIn(r"\alpha x", out)
        self.assertIn(r"\beta y", out)
        self.assertIn(r"\le", out)
        self.assertIn(r"\mathbb{E}", out)
        self.assertIn(r"\mathcal{L}", out)
        self.assertIn(r"\mathbb{R}", out)

        try:
            lxml_node = _parse_omml("<m:f><m:num><m:r><m:t>αx</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f>", use_lxml=True)
            self.assertEqual(omml_to_latex(lxml_node), r"\frac{\alpha x}{2}")
        except ImportError:
            pass


class TestPaperIngestAndRoundtrip(unittest.TestCase):
    def test_parse_multiline_env_and_where(self) -> None:
        md = """---
title: 公式解析测试
---

## 1 方法

$$
\\begin{aligned}
y &= ax + b \\\\
z &= cy + d
\\end{aligned}
$$ {#eq:sys}
<!-- where: x 为输入特征 | y 为中间变量 | z 为输出结果 -->

$$
\\begin{cases}
x, & x \\ge 0 \\\\
0, & x < 0
\\end{cases}
$$
其中：
- $x$ 为实数输入
- 输出非负
"""
        spec = paper_ingest.parse_markdown_paper(md)
        eqs = spec["sections"][0]["equations"]
        self.assertEqual(len(eqs), 2)
        self.assertIn("\n", eqs[0]["expr"])
        self.assertEqual(eqs[0]["env"], "aligned")
        self.assertEqual(eqs[0]["label"], "eq:sys")
        self.assertEqual(eqs[0]["where"], ["x 为输入特征", "y 为中间变量", "z 为输出结果"])
        self.assertEqual(eqs[1]["env"], "cases")
        self.assertEqual(eqs[1]["where"], ["$x$ 为实数输入", "输出非负"])

    def test_import_3col_2col_and_mathtype_tex(self) -> None:
        from docx import Document
        from lxml import etree

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            src = td_path / "mixed_eqs.docx"
            out_md = td_path / "out.md"

            doc = Document()
            doc.add_heading("1 公式导入", level=1)

            # 3 列对称居中公式表（v5.37.0）
            t3 = doc.add_table(rows=1, cols=3)
            om3 = etree.fromstring(
                f'<m:oMath xmlns:m="{M_NS}"><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num>'
                "<m:den><m:r><m:t>N</m:t></m:r></m:den></m:f></m:oMath>"
            )
            t3.cell(0, 1).paragraphs[0]._p.append(om3)
            t3.cell(0, 2).paragraphs[0].text = "(2-1)"

            # 2 列旧式公式表
            t2 = doc.add_table(rows=1, cols=2)
            om2 = etree.fromstring(
                f'<m:oMath xmlns:m="{M_NS}"><m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e>'
                "<m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup></m:oMath>"
            )
            t2.cell(0, 0).paragraphs[0]._p.append(om2)
            t2.cell(0, 1).paragraphs[0].text = "(2)"

            # 独立 MathType Toggle TeX 段落
            doc.add_paragraph(r"\[ E = mc^2 \]")
            doc.save(src)

            res = paper_ingest.import_docx_to_markdown(src, out_md)
            self.assertTrue(res["ok"])
            self.assertEqual(res["equations"], 3)
            md_text = out_md.read_text(encoding="utf-8")
            self.assertIn(r"\frac{1}{N}", md_text)
            self.assertIn("{#eq:2-1}", md_text)
            self.assertIn("x^{2}", md_text)
            self.assertIn("{#eq:2}", md_text)
            self.assertIn("E = mc^2", md_text)

    def test_full_md_docx_roundtrip_and_math_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            md_src = td_path / "paper.md"
            md_src.write_text(
                "---\n"
                "title: 往返闭环测试\n"
                "template: cn-paper\n"
                "palette: academic-paper\n"
                "---\n\n"
                "## 1 模型定义\n\n"
                "目标函数如下：\n\n"
                "$$\n"
                r"\mathcal{L}(\theta) = \frac{1}{N} \sum_{i=1}^{N} x_i^2"
                "\n$$ {#eq:1}\n"
                "<!-- where: N 为样本数量 | x_i 为第 i 个样本 -->\n",
                encoding="utf-8",
            )

            out_omml = td_path / "out_omml"
            res_omml = paper_ingest.compile_markdown_paper(
                md_src, out_omml, targets=("docx",), math_mode="omml", compile_tex=False
            )
            self.assertTrue(res_omml["ok"])
            docx_omml = Path(res_omml["outputs"]["docx"]["output"])
            self.assertTrue(docx_omml.is_file())

            # DOCX -> Markdown -> parse -> DOCX
            imp_md = td_path / "imported.md"
            imp_res = paper_ingest.import_docx_to_markdown(docx_omml, imp_md)
            self.assertTrue(imp_res["ok"])
            self.assertGreaterEqual(imp_res["equations"], 1)
            imp_text = imp_md.read_text(encoding="utf-8")
            self.assertIn(r"\frac", imp_text)
            self.assertIn(r"\sum", imp_text)

            out_rt = td_path / "out_roundtrip"
            res_rt = paper_ingest.compile_markdown_paper(
                imp_md, out_rt, targets=("docx",), math_mode="omml", compile_tex=False
            )
            self.assertTrue(res_rt["ok"])

            # CLI compile --math-mode mathtype-tex
            out_mt = td_path / "out_mt"
            rc = paper_ingest.main([
                "compile", str(md_src),
                "--out-dir", str(out_mt),
                "--targets", "docx",
                "--math-mode", "mathtype-tex",
            ])
            self.assertEqual(rc, 0)
            mt_docx = out_mt / "paper.docx"
            self.assertTrue(mt_docx.is_file())
            mt_md = td_path / "mt_imported.md"
            mt_imp = paper_ingest.import_docx_to_markdown(mt_docx, mt_md)
            self.assertTrue(mt_imp["ok"])
            self.assertEqual(mt_imp["equations"], 1)
            self.assertIn(r"\mathcal{L}", mt_md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
