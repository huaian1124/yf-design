"""v5.37.0 验收测试：LaTeX 数学美学与人类易读排印升级（W1 轨道）。"""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _spec_schema
import latex_builder


def _find_tectonic_exe() -> str | None:
    on_path = shutil.which("tectonic")
    if on_path:
        return on_path
    win_default = Path(r"D:\Tectonic\tectonic.exe")
    if win_default.is_file():
        return str(win_default)
    return None


class TestLatexMathV5370(unittest.TestCase):
    def test_01_single_multiline_cases_and_unnumbered(self) -> None:
        spec = {
            "title": "数学排印与多行公式测试",
            "authors": ["测试作者"],
            "abstract": "验证单行、多行 align、分段 cases 与无编号公式输出。",
            "sections": [
                {
                    "heading": "方法",
                    "paragraphs": ["公式渲染覆盖常见学术数学环境。"],
                    "equations": [
                        r"E = mc^2",
                        {
                            "env": "equation",
                            "expr": r"y = W x + b",
                            "label": "eq:linear",
                            "where": [r"$W$ 为权重矩阵", r"$b$ 为偏置向量"],
                        },
                        {
                            "env": "align",
                            "lines": [
                                r"a &= b + c",
                                r"d &= e + f",
                            ],
                            "label": "eq:align",
                        },
                        {
                            "env": "cases",
                            "lines": [
                                r"x, & x \geq 0",
                                r"0, & x < 0",
                            ],
                            "numbered": False,
                        },
                        {
                            "env": "gather",
                            "lines": [
                                r"u_1 = \alpha x",
                                r"u_2 = \beta y",
                            ],
                            "numbered": False,
                        },
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            res = latex_builder.generate_latex_project(spec, Path(td) / "cn", template="cn-article")
            self.assertTrue(res["ok"], res["lint"])
            tex = Path(res["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\setlength{\abovedisplayskip}{9pt plus 2pt minus 2pt}", tex)
            self.assertIn(r"\setlength{\belowdisplayskip}{9pt plus 2pt minus 2pt}", tex)
            self.assertIn(r"E = mc^2", tex)
            self.assertIn(r"\label{eq:linear}", tex)
            self.assertIn(r"\par\vspace{0.35\baselineskip}\noindent 其中，$W$ 为权重矩阵；$b$ 为偏置向量", tex)
            self.assertIn(r"\begin{align}", tex)
            self.assertIn(r"a &= b + c \\", tex)
            self.assertIn(r"\begin{equation*}", tex)
            self.assertIn(r"\begin{cases}", tex)
            self.assertIn(r"\begin{gather*}", tex)

    def test_02_twocol_overflow_guard_and_english_where(self) -> None:
        long_expr = (
            r"\mathcal{L}(\theta) = \frac{1}{N}\sum_{i=1}^{N}"
            r"\left(\|f_\theta(x_i) - y_i\|_2^2 + \lambda \|\theta\|_2^2 + \gamma \Omega(x_i)\right)"
        )
        spec = {
            "title": "Two-Column Math Overflow Guard Evaluation",
            "authors": ["Alice Smith"],
            "abstract": "Testing equation width guard and English legend prefix.",
            "sections": [
                {
                    "heading": "Objective",
                    "paragraphs": ["We verify single-line width protection in two-column layouts."],
                    "equations": [
                        {
                            "expr": long_expr,
                            "label": "eq:obj",
                            "legend": [r"$\theta$ denotes model parameters", r"$N$ is batch size"],
                        },
                        {
                            "env": "align",
                            "lines": [r"\alpha &= \beta + \gamma", r"\delta &= \epsilon + \zeta"],
                            "label": "eq:multi",
                        },
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            for tpl in ("acl", "cvpr"):
                res = latex_builder.generate_latex_project(spec, Path(td) / tpl, template=tpl)
                self.assertTrue(res["ok"], res["lint"])
                tex = Path(res["tex"]).read_text(encoding="utf-8")
                self.assertIn(r"\sbox0{$\displaystyle ", tex)
                self.assertIn(r"\ifdim\wd0>0.82\linewidth\resizebox{0.82\linewidth}{!}{\usebox0}\else\usebox0\fi", tex)
                self.assertIn(r"\par\vspace{0.35\baselineskip}\noindent where $\theta$ denotes model parameters; $N$ is batch size", tex)
                # 多行 align 环境不应被 \sbox0 包裹
                align_block = tex.split(r"\begin{align}")[1].split(r"\end{align}")[0]
                self.assertNotIn(r"\sbox0", align_block)

    def test_03_beamer_and_cv_skip_display_skip_injection(self) -> None:
        spec = {
            "title": "Beamer Math Spacing Check",
            "authors": ["Alice"],
            "sections": [{"heading": "Intro", "paragraphs": ["Slide text."]}],
        }
        with tempfile.TemporaryDirectory() as td:
            for tpl in ("academic-beamer", "academic-cv"):
                res = latex_builder.generate_latex_project(spec, Path(td) / tpl, template=tpl)
                self.assertTrue(res["ok"], res["lint"])
                tex = Path(res["tex"]).read_text(encoding="utf-8")
                self.assertNotIn(r"\setlength{\abovedisplayskip}{9pt plus 2pt minus 2pt}", tex)

    def test_04_spec_schema_equations_and_legend_alias(self) -> None:
        schema = _spec_schema.get_spec_schema("latex")
        self.assertIn("sections[].equations[].legend", schema["aliases"])
        self.assertEqual(schema["aliases"]["sections[].equations[].legend"], "sections[].equations[].where")
        eq_desc = schema["nested_schemas"]["sections[]"]["equations"]
        for key in ("env", "lines", "numbered", "where"):
            self.assertIn(key, eq_desc)

        example = _spec_schema.get_spec_example("latex")
        eq0 = example["sections"][0]["equations"][0]
        self.assertIn("env", eq0)
        self.assertIn("where", eq0)

        raw = {
            "title": "Alias Test",
            "sections": [
                {
                    "heading": "Method",
                    "equations": [
                        {
                            "tex": r"f(x) = x^2",
                            "legend": r"$x$ is input",
                        }
                    ],
                }
            ],
        }
        norm = _spec_schema.normalize_and_validate_spec("latex", raw)
        self.assertTrue(norm["ok"], norm["errors"])
        eq_norm = norm["normalized"]["sections"][0]["equations"][0]
        self.assertEqual(eq_norm["expr"], r"f(x) = x^2")
        self.assertEqual(eq_norm["where"], r"$x$ is input")
        self.assertNotIn("legend", eq_norm)
        alias_pairs = {(a["from"], a["to"]) for a in norm["aliases_applied"]}
        self.assertIn(("legend", "where"), alias_pairs)

    def test_05_real_tectonic_compile_acl_math(self) -> None:
        tectonic_exe = _find_tectonic_exe()
        if not tectonic_exe:
            self.skipTest("未检测到 Tectonic 可执行文件，跳过真编译验证")
        spec = {
            "title": "Readable Mathematical Typography in Two-Column ACL Papers",
            "authors": ["Lin Wei", "Chen Ming"],
            "affiliation": "Sample Research Lab",
            "date": "2026-05-15",
            "year": 2026,
            "abstract": "Evaluating aligned equations, piecewise cases, matrices, and variable legends under Tectonic.",
            "sections": [
                {
                    "heading": "Formulation",
                    "paragraphs": ["We define the regularized objective and gradient updates below."],
                    "equations": [
                        {
                            "env": "align",
                            "lines": [
                                r"\mathcal{L}(\theta) &= \frac{1}{N}\sum_{i=1}^{N} \ell(f_\theta(x_i), y_i) + \lambda \|\theta\|_2^2",
                                r"\theta_{t+1} &= \theta_t - \eta \nabla_\theta \mathcal{L}(\theta_t)",
                            ],
                            "label": "eq:opt",
                            "where": [r"$\eta$ is the learning rate", r"$\lambda > 0$ controls regularization"],
                        },
                        {
                            "env": "cases",
                            "lines": [
                                r"z, & z > 0",
                                r"\alpha z, & z \leq 0",
                            ],
                            "label": "eq:lrelu",
                            "where": r"$\alpha \in (0, 1)$ is the negative slope",
                        },
                        {
                            "env": "equation",
                            "expr": r"A = \begin{pmatrix} a_{11} & a_{12} \\ a_{21} & a_{22} \end{pmatrix}",
                            "label": "eq:mat",
                        },
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            gen = latex_builder.generate_latex_project(spec, Path(td) / "acl_math", template="acl")
            self.assertTrue(gen["ok"], gen["lint"])
            built = latex_builder.compile_latex(Path(gen["tex"]))
            self.assertTrue(built["ok"], f"ACL 数学真编译失败：{built}")
            pdf_path = Path(built["output"])
            self.assertTrue(pdf_path.is_file())
            self.assertGreater(pdf_path.stat().st_size, 1024)
            self.assertEqual(pdf_path.read_bytes()[:5], b"%PDF-")


if __name__ == "__main__":
    unittest.main()
