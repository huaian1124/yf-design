"""yf-design v5.37.0 验收测试：原生 MathML Core 矢量公式与人类易读排印。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _pdf_builder import math_inline  # noqa: E402
import pdf_builder  # noqa: E402


class V5370PdfMathMLTests(unittest.TestCase):
    """验证 MathML Core 生成、无 Pandoc 降级、多行/分段/矩阵与出版级 PDF 审计。"""

    def test_01_mathml_and_offline_fallback(self) -> None:
        expr = r"\mathcal{L}(\theta) = \frac{1}{N}\sum_{i=1}^{N} (y_i - \hat{y}_i)^2"
        if math_inline._find_pandoc_exe():
            rendered = math_inline._latex_to_math_html(expr, display=True)
            self.assertIn("<math", rendered)
            self.assertIn('xmlns="http://www.w3.org/1998/Math/MathML"', rendered)
            self.assertNotIn(r"\frac{", rendered)
            self.assertNotIn("<script", rendered.lower())
        else:
            self.skipTest("本机未安装 Pandoc，跳过原生 MathML 断言")

        # 模拟无 Pandoc 环境，必须安全降级回纯 Python HTML 且不崩溃
        with mock.patch.object(math_inline, "_find_pandoc_exe", return_value=None):
            fallback = math_inline._latex_to_math_html(expr, display=True)
        self.assertNotIn("<math", fallback)
        self.assertIn("math-frac", fallback)
        self.assertNotIn(r"\frac{", fallback)

    def test_02_prepare_equation_tex_variants(self) -> None:
        tex, numbered, where_items = math_inline._prepare_equation_tex({
            "env": "align",
            "lines": [r"f(x) &= ax + b", r"g(x) &= \frac{1}{x}"],
            "where": [r"$a$ 为斜率", r"$b$ 为截距"],
        })
        self.assertIn(r"\begin{aligned}", tex)
        self.assertIn(r"\end{aligned}", tex)
        self.assertIn(r"\\", tex)
        self.assertTrue(numbered)
        self.assertEqual(len(where_items), 2)

        tex2, numbered2, legend_items = math_inline._prepare_equation_tex({
            "latex": r"y = \begin{cases} 1, & x \ge 0 \\ 0, & x < 0 \end{cases}",
            "numbered": False,
            "legend": r"$x$ 为输入特征",
        })
        self.assertIn(r"\begin{cases}", tex2)
        self.assertFalse(numbered2)
        self.assertEqual(legend_items, [r"$x$ 为输入特征"])

    def test_03_render_paper_html_layout_and_mathml(self) -> None:
        spec = {
            "title": "MathML Core 出版级数学排版测试",
            "authors": ["测试作者"],
            "abstract": "验证多行对齐公式、分段函数、矩阵与变量释义渲染。",
            "sections": [
                {
                    "heading": "核心模型",
                    "paragraphs": ["考虑 @eq:align_demo 与 @eq:cases_demo。"],
                    "equations": [
                        {
                            "label": "eq:align_demo",
                            "env": "align",
                            "lines": [
                                r"z &= \frac{\alpha x + \beta}{\sqrt{1 + \gamma^2}}",
                                r"p &= \sigma(z)",
                            ],
                            "where": [r"$x$ 为输入向量", r"$\sigma(\cdot)$ 为激活函数"],
                        },
                        {
                            "label": "eq:cases_demo",
                            "tex": r"f(x) = \begin{cases} x^2, & x \ge 0 \\ -x, & x < 0 \end{cases}",
                            "where": [r"$x \in \mathbb{R}$ 为实数标量"],
                        },
                        {
                            "label": "eq:mat_demo",
                            "latex": r"A = \begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}",
                            "numbered": False,
                        },
                    ],
                }
            ],
        }
        html_out = pdf_builder.render_paper_html(spec, palette_name="academic-paper")
        self.assertIn("grid-template-columns: 3.4em minmax(0, 1fr) 3.4em;", html_out)
        self.assertIn('class="eq-row"', html_out)
        self.assertIn('class="eq-where"', html_out)
        self.assertNotIn(r"\frac{", html_out)
        if math_inline._find_pandoc_exe():
            self.assertIn("<math", html_out)
            self.assertIn('xmlns="http://www.w3.org/1998/Math/MathML"', html_out)

    def test_04_build_paper_pdf_and_audit_zero_errors(self) -> None:
        spec = {
            "title": "MathML Core Vector PDF Audit",
            "authors": ["Dr. Test"],
            "abstract": "End-to-end PDF generation and 7-dimension publication audit.",
            "sections": [
                {
                    "heading": "Formulation",
                    "paragraphs": ["We define the objective in @eq:obj."],
                    "equations": [
                        {
                            "label": "eq:obj",
                            "expr": r"J(\theta) = \frac{1}{2m} \sum_{i=1}^{m} (h_\theta(x^{(i)}) - y^{(i)})^2",
                            "where": [r"$m$ is the sample size", r"$\theta$ denotes parameters"],
                        }
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5370-pdf-") as td:
            out_pdf = Path(td) / "math_paper.pdf"
            res = pdf_builder.build_paper_pdf(spec, out_pdf, palette_name="academic-paper")
            self.assertTrue(out_pdf.is_file(), res)
            audit = pdf_builder.audit_publication_pdf(out_pdf)
            self.assertEqual(audit.get("error_count", -1), 0, audit)


if __name__ == "__main__":
    unittest.main()
