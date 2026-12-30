"""v5.40.0 Pillar 4: LaTeX 静态/编译诊断 + visual_diff / aesthetic_audit SARIF 2.1.0 导出单测。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import aesthetic_audit
import latex_builder
import visual_diff


def _assert_valid_sarif_210(
    tc: unittest.TestCase,
    sarif_path: Path,
    expected_tool_name: str,
    *,
    min_results: int = 0,
) -> dict:
    tc.assertTrue(sarif_path.is_file(), f"SARIF 文件未生成：{sarif_path}")
    data = json.loads(sarif_path.read_text(encoding="utf-8"))
    tc.assertEqual(data.get("version"), "2.1.0")
    runs = data.get("runs")
    tc.assertIsInstance(runs, list)
    tc.assertGreaterEqual(len(runs), 1)
    driver = runs[0]["tool"]["driver"]
    tc.assertEqual(driver["name"], expected_tool_name)
    results = runs[0].get("results")
    tc.assertIsInstance(results, list)
    tc.assertGreaterEqual(len(results), min_results)
    for r in results:
        tc.assertIsInstance(r.get("ruleId"), str)
        tc.assertTrue(r["ruleId"].strip())
        tc.assertIn(r.get("level"), {"error", "warning", "note"})
        msg_text = r.get("message", {}).get("text", "")
        tc.assertIsInstance(msg_text, str)
        tc.assertTrue(msg_text.strip())
    return data


class TestV5400LatexVisualSarif(unittest.TestCase):
    def test_latex_lint_currency_and_wide_table(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            tex = tmp_path / "main.tex"
            tex.write_text(
                r"""\documentclass[twocolumn]{IEEEtran}
\begin{document}
The total cost is $50 for the base tier and $12.50 for tax, totaling $1,200 annually.
Escaped price is \$50 and equation is $x^2+y^2=1$.
\begin{equation}
  E = mc^2
\end{equation}
\begin{table}[ht]
  \begin{tabular}{lccccc}
    A & B & C & D & E & F \\
  \end{tabular}
\end{table}
\begin{table}[ht]
  \resizebox{\columnwidth}{!}{%
  \begin{tabular}{lccccc}
    A & B & C & D & E & F \\
  \end{tabular}}
\end{table}
\end{document}
""",
                encoding="utf-8",
            )
            sarif_path = tmp_path / "lint.sarif.json"
            res = latex_builder.lint_latex(tex, sarif_out=sarif_path)
            warns = res["warnings"]
            cur_warns = [w for w in warns if w["code"] == "unescaped-currency"]
            wide_warns = [w for w in warns if w["code"] == "wide-table-unwrapped"]

            # 3 处裸货币（$50, $12.50, $1,200），且 \$50 与 $x^2+y^2=1$ 零误报
            self.assertEqual(len(cur_warns), 3, f"实际货币告警：{cur_warns}")
            self.assertTrue(all("\\$" not in w["detail"].split("应转义为")[0] for w in cur_warns))

            # 仅第 1 张未包裹的 6 列表格触发告警，第 2 张带 \resizebox 的表格零误报
            self.assertEqual(len(wide_warns), 1, f"实际宽表告警：{wide_warns}")

            data = _assert_valid_sarif_210(self, sarif_path, "yf-design-latex-lint", min_results=4)
            rule_ids = {r["ruleId"] for r in data["runs"][0]["results"]}
            self.assertIn("unescaped-currency", rule_ids)
            self.assertIn("wide-table-unwrapped", rule_ids)

    def test_latex_compile_sarif_on_lint_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            tex = tmp_path / "bad.tex"
            tex.write_text(
                r"""\documentclass{article}
\begin{document}
Hello TODO {unclosed
\end{document}
""",
                encoding="utf-8",
            )
            sarif_path = tmp_path / "build.sarif.json"
            res = latex_builder.compile_latex(tex, sarif_out=sarif_path)
            self.assertFalse(res["ok"])
            self.assertEqual(res.get("sarif_out"), str(sarif_path.resolve()))
            data = _assert_valid_sarif_210(self, sarif_path, "yf-design-latex-build", min_results=1)
            self.assertTrue(any(r["level"] == "error" for r in data["runs"][0]["results"]))

    def test_latex_generate_schema_normalization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            spec = {
                "title": "Schema Compat Test",
                "author": "Lin Zhixing",
                "sections": [{"heading": "Intro", "paragraphs": ["Pure math $x=1$ and escaped \\$20."]}],
                "custom_ext_key": "preserved-value",
            }
            res = latex_builder.generate_latex_project(spec, tmp_path / "out", template="arxiv")
            self.assertTrue(res["ok"])
            self.assertIn("spec_aliases", res)
            self.assertTrue(any(a.get("from") == "author" for a in res["spec_aliases"]))

    def test_visual_diff_compare_sarif(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            a = tmp_path / "a.png"
            b = tmp_path / "b.png"
            c = tmp_path / "c.png"
            im_a = Image.new("RGB", (80, 80), (240, 240, 240))
            draw_a = ImageDraw.Draw(im_a)
            draw_a.rectangle([10, 10, 50, 50], fill=(30, 80, 120))
            im_a.save(a)
            im_a.save(b)

            im_c = im_a.copy()
            ImageDraw.Draw(im_c).rectangle([10, 10, 70, 70], fill=(220, 40, 40))
            im_c.save(c)

            sarif_same = tmp_path / "same.sarif.json"
            res_same = visual_diff.compare_images(a, b, sarif_out=sarif_same)
            self.assertTrue(res_same["ok"])
            data_same = _assert_valid_sarif_210(self, sarif_same, "yf-design-visual-diff", min_results=0)
            self.assertEqual(data_same["runs"][0]["results"], [])

            sarif_diff = tmp_path / "diff.sarif.json"
            res_diff = visual_diff.compare_images(a, c, sarif_out=sarif_diff)
            self.assertFalse(res_diff["ok"])
            data_diff = _assert_valid_sarif_210(self, sarif_diff, "yf-design-visual-diff", min_results=1)
            self.assertEqual(data_diff["runs"][0]["results"][0]["ruleId"], "visual-diff-threshold-exceeded")
            self.assertEqual(data_diff["runs"][0]["results"][0]["level"], "error")

    def test_aesthetic_audit_sarif(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            flat_img = tmp_path / "flat_gray.png"
            Image.new("RGB", (120, 120), (128, 128, 128)).save(flat_img)
            sarif_flat = tmp_path / "flat.sarif.json"
            res_flat = aesthetic_audit.audit_targets(
                [flat_img],
                out_sheet=tmp_path / "flat_sheet.png",
                sarif_out=sarif_flat,
            )
            self.assertFalse(res_flat["ok"])
            data_flat = _assert_valid_sarif_210(self, sarif_flat, "yf-design-aesthetic-audit", min_results=1)
            rule_ids = {r["ruleId"] for r in data_flat["runs"][0]["results"]}
            self.assertIn("aesthetic-low-dynamic-span", rule_ids)

            good_img = tmp_path / "high_contrast.png"
            im_good = Image.new("RGB", (120, 120), (245, 245, 240))
            ImageDraw.Draw(im_good).rectangle([0, 0, 120, 60], fill=(20, 22, 26))
            im_good.save(good_img)
            sarif_good = tmp_path / "good.sarif.json"
            res_good = aesthetic_audit.audit_targets(
                [good_img],
                out_sheet=tmp_path / "good_sheet.png",
                sarif_out=sarif_good,
            )
            self.assertTrue(res_good["ok"])
            data_good = _assert_valid_sarif_210(self, sarif_good, "yf-design-aesthetic-audit", min_results=0)
            self.assertEqual(data_good["runs"][0]["results"], [])


if __name__ == "__main__":
    unittest.main()
