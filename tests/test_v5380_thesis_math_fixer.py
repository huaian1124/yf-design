"""Tests for yf-design v5.38.0 Pillar 2: thesis_fixer raw LaTeX -> native Cambria Math OMML self-healing."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import docx  # noqa: E402
import docx_builder  # noqa: E402
import thesis_audit  # noqa: E402
import thesis_fixer  # noqa: E402

_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _build_sample_leak_docx(target: Path) -> None:
    """构造含多种裸露 LaTeX 公式、合法货币、合法 MathType Toggle TeX 及代码段的真实 .docx。"""
    doc = docx.Document()
    doc.add_heading("第 1 章 数学公式自愈测试", level=1)
    doc.add_paragraph("本章单价区间为 $5 - $10，年度总预算约 $1,200，用于实验验证。")
    doc.add_paragraph("合法 MathType 标记公式：\\[E=mc^2\\]，应原样保留。")
    doc.add_paragraph(r"$$E = \frac{1}{2} m v^2$$ (1)")
    doc.add_paragraph(r"\frac{a + b}{c} = \sum_{i=1}^{n} x_i")
    doc.add_paragraph(
        "\\begin{aligned}\n"
        "f(x) &= x^2 + 2x + 1 \\\\\n"
        "&= (x + 1)^2\n"
        "\\end{aligned}"
    )
    doc.add_paragraph(r"正文行内公式示例：当 $\alpha = \frac{1}{2}$ 且 $x_i^2 > 0$ 时模型收敛。")

    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "参数"
    tbl.cell(0, 1).text = "表达式"
    tbl.cell(1, 0).text = "学习率"
    tbl.cell(1, 1).text = r"$\eta = \frac{1}{t}$"

    code_p = doc.add_paragraph(r"raw_latex = '\frac{1}{2}'")
    try:
        code_style = doc.styles.add_style("Code", docx.enum.style.WD_STYLE_TYPE.PARAGRAPH)
        code_p.style = code_style
    except Exception:
        pass

    doc.save(str(target))


def _all_text(docx_path: Path) -> str:
    doc = docx.Document(str(docx_path))
    parts = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                parts.extend(p.text for p in cell.paragraphs)
    return "\n".join(parts)


def _math_leak_count(report: dict) -> int:
    return sum(1 for f in report.get("findings", []) if f.get("code") == "MATH_RAW_LATEX_LEAK")


class TestV5380ThesisMathFixer(unittest.TestCase):
    def test_heal_raw_latex_end_to_end(self) -> None:
        if not docx_builder._find_pandoc_exe():
            self.skipTest("Pandoc not installed in this environment")

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            src = td_path / "src_leak.docx"
            out = td_path / "fixed.docx"
            html_report = td_path / "diff.html"
            _build_sample_leak_docx(src)

            before_audit = thesis_audit.audit_docx(src)
            self.assertGreater(_math_leak_count(before_audit), 0, "修复前必须检出 MATH_RAW_LATEX_LEAK")

            res = thesis_fixer.fix_docx(src, out, html_out=html_report, annotate_manual=True)
            self.assertTrue(res["ok"])

            math_actions = [a for a in res["actions_applied"] if a["code"] == "fix-raw-latex-equations"]
            self.assertEqual(len(math_actions), 1)
            self.assertEqual(math_actions[0]["category"], "math")
            self.assertGreaterEqual(math_actions[0]["count"], 5)

            after_audit = thesis_audit.audit_docx(out)
            self.assertEqual(_math_leak_count(after_audit), 0, "修复后 MATH_RAW_LATEX_LEAK 必须归零")

            fixed_doc = docx.Document(str(out))
            omath_nodes = fixed_doc.element.body.findall(f".//{{{_M_NS}}}oMath")
            self.assertGreaterEqual(len(omath_nodes), 5, "修复后必须生成原生 <m:oMath> 节点")

            full_text = _all_text(out)
            self.assertIn("$5 - $10", full_text, "合法货币区间不得误伤")
            self.assertIn("$1,200", full_text, "合法货币金额不得误伤")
            self.assertIn(r"\[E=mc^2\]", full_text, "合法 MathType Toggle TeX 不得误伤")
            self.assertIn("(1)", full_text, "块级公式尾随编号应保留")
            self.assertIn(r"raw_latex = '\frac{1}{2}'", full_text, "代码段不得误伤")

            self.assertTrue(html_report.is_file())
            html_content = html_report.read_text(encoding="utf-8")
            self.assertIn("fix-raw-latex-equations", html_content)
            self.assertIn("MATH_RAW_LATEX_LEAK", html_content)

    def test_cli_no_fix_math_disables_healing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            src = td_path / "src_leak.docx"
            out = td_path / "out_no_math.docx"
            _build_sample_leak_docx(src)

            rc = thesis_fixer.main([str(src), "--out", str(out), "--no-fix-math", "--no-comments"])
            self.assertEqual(rc, 0)

            after_audit = thesis_audit.audit_docx(out)
            self.assertGreater(_math_leak_count(after_audit), 0, "--no-fix-math 时应跳过公式自愈")

    def test_graceful_degradation_without_pandoc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            src = td_path / "src_leak.docx"
            out = td_path / "out_no_pandoc.docx"
            _build_sample_leak_docx(src)

            with mock.patch.object(docx_builder, "_find_pandoc_exe", return_value=None):
                res = thesis_fixer.fix_docx(src, out, fix_math=True, annotate_manual=True)

            math_actions = [a for a in res["actions_applied"] if a["code"] == "fix-raw-latex-equations"]
            self.assertEqual(len(math_actions), 0, "无 Pandoc 时不得记录公式自愈动作")
            self.assertIn(r"$$E = \frac{1}{2} m v^2$$ (1)", _all_text(out), "无 Pandoc 时原文必须零破坏保留")
            self.assertGreater(_math_leak_count(res["after_report"]), 0)


if __name__ == "__main__":
    unittest.main()
