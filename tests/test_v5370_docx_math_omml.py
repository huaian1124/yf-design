"""yf-design v5.37.0: Word 对称三列真居中 OMML、MathType 双模式与源码防泄漏单元测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

import docx_builder  # noqa: E402
import thesis_audit  # noqa: E402


class TestV5370DocxMathOmml(unittest.TestCase):
    def test_equation_block_symmetric_three_columns(self) -> None:
        doc = docx.Document()
        docx_builder._add_equation_block(
            doc,
            r"\frac{a + b}{c}",
            "1",
            math_mode="omml",
            where=["其中 $a$ 为输入参数", "$c$ 为归一化常数。"],
        )
        self.assertEqual(len(doc.tables), 1)
        tbl = doc.tables[0]
        self.assertEqual(len(tbl.columns), 3)
        widths = []
        for cell in tbl.rows[0].cells:
            tcPr = cell._tc.find(qn("w:tcPr"))
            tcW = tcPr.find(qn("w:tcW")) if tcPr is not None else None
            self.assertIsNotNone(tcW)
            widths.append(int(tcW.get(qn("w:w"))))
        self.assertEqual(widths, [1272, 6528, 1272])
        self.assertEqual(tbl.cell(0, 0).text.strip(), "")
        self.assertEqual(tbl.cell(0, 2).text.strip(), "(1)")
        self.assertGreaterEqual(len(doc.element.body.findall(f".//{{{docx_builder.OMML_NS}}}oMath")), 1)
        # where 释义段紧随公式表之后
        self.assertGreaterEqual(len(doc.paragraphs), 1)
        self.assertIn("归一化常数", doc.paragraphs[-1].text)

    def test_omml_mode_complex_formulas_and_audit_pass(self) -> None:
        spec = {
            "title": "OMML 复杂公式测试",
            "template": "cn-paper",
            "sections": [
                {
                    "heading": "方法",
                    "paragraphs": ["公式推导如下："],
                    "equations": [
                        {"expr": r"\frac{\partial L}{\partial \theta} = \sum_{i=1}^{N} \int_{0}^{1} f(x_i, t)\,dt"},
                        {
                            "env": "align",
                            "lines": [r"y &= \frac{x + 1}{2}", r"z &= \sqrt{y}"],
                            "where": "其中 $x$ 为观测值，$z$ 为目标输出。",
                        },
                        {
                            "env": "cases",
                            "expr": r"f(x) = \begin{cases} 1, & x \ge 0 \\ 0, & x < 0 \end{cases}",
                            "numbered": False,
                        },
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "omml_paper.docx"
            res = docx_builder.build_docx(spec, out_path)
            self.assertTrue(res["ok"])
            self.assertTrue(out_path.is_file())

            d = docx.Document(str(out_path))
            self.assertEqual(len(d.tables), 3)
            for tbl in d.tables:
                self.assertEqual(len(tbl.columns), 3)
                # 正文纯文本单元格不得泄漏裸 \frac{ 源码
                self.assertNotIn(r"\frac{", tbl.cell(0, 1).text)
            # 无编号公式右列留空
            self.assertEqual(d.tables[2].cell(0, 2).text.strip(), "")
            # 严禁在 OMML <m:t> 中残留对齐符 &（避免 LibreOffice/WPS 渲染出可见 &=）
            xml_bytes = d.element.xml
            self.assertNotIn("<m:t>&amp;</m:t>", xml_bytes)
            self.assertNotIn("<m:t>&amp;=", xml_bytes)

            audit = thesis_audit.audit_docx(out_path)
            leak_findings = [f for f in audit["findings"] if f["code"] == "MATH_RAW_LATEX_LEAK"]
            self.assertEqual(leak_findings, [])
            self.assertGreaterEqual(audit["omml_equation_count"], 3)
            self.assertGreaterEqual(audit["stats"]["omml_equation_count"], 3)

    def test_mathtype_tex_mode_outputs_toggle_tex(self) -> None:
        spec = {
            "title": "MathType Toggle TeX 测试",
            "template": "cn-paper",
            "sections": [
                {
                    "heading": "公式",
                    "equations": [
                        {"expr": r"\frac{a}{b} + \sqrt{c}"},
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "mathtype_paper.docx"
            res = docx_builder.build_docx(spec, out_path, math_mode="mathtype-tex")
            self.assertTrue(res["ok"])
            d = docx.Document(str(out_path))
            eq_cell_text = d.tables[0].cell(0, 1).text.strip()
            self.assertTrue(eq_cell_text.startswith(r"\["))
            self.assertTrue(eq_cell_text.endswith(r"\]"))
            self.assertIn(r"\frac{a}{b}", eq_cell_text)

            # 合法 MathType Toggle TeX 不应被误报为源码泄漏
            audit = thesis_audit.audit_docx(out_path)
            leak_findings = [f for f in audit["findings"] if f["code"] == "MATH_RAW_LATEX_LEAK"]
            self.assertEqual(leak_findings, [])

    def test_audit_catches_raw_latex_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad_path = Path(td) / "leak.docx"
            d = docx.Document()
            d.add_paragraph(r"错误示例：这里直接泄漏了裸露公式 \frac{a}{b} 未渲染。")
            d.save(str(bad_path))

            audit = thesis_audit.audit_docx(bad_path)
            leak_findings = [f for f in audit["findings"] if f["code"] == "MATH_RAW_LATEX_LEAK"]
            self.assertGreaterEqual(len(leak_findings), 1)
            self.assertEqual(leak_findings[0]["severity"], "error")


if __name__ == "__main__":
    unittest.main()
