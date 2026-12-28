"""v5.14.0 M2：国际顶刊 LaTeX 3 模板（Springer Nature / Elsevier / NeurIPS）、参考文献双向交叉核对与 Distill 级交互学术网页论文回归测试。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gbt7714  # noqa: E402
import latex_builder  # noqa: E402
import pdf_builder  # noqa: E402
import ui_audit  # noqa: E402


class TestV5140IntlLatexDistill(unittest.TestCase):
    @staticmethod
    def _sample_intl_spec() -> dict:
        return {
            "title": "Perceptual Contrast Optimization in Offline Scientific Publishing",
            "subtitle": "A Unified OKLCH Pipeline for Multi-Target Academic Typesetting",
            "article_type": "Original Research",
            "journal": "Nature Scientific Publishing",
            "venue_notice": "Preprint. Under review at NeurIPS.",
            "authors": ["Lin Wei", "Ming Zhao"],
            "affiliation": "School of Journalism and Communication, Renmin University",
            "date": "2026-12-27",
            "abstract": "We present a deterministic, zero-CDN academic publishing pipeline supporting multi-journal LaTeX templates and interactive web papers [@vaswani2017; @oklch2020].",
            "keywords": ["OKLCH", "Scientific Publishing", "LaTeX", "Accessibility"],
            "highlights": [
                "Supports offline Tectonic compilation across Springer Nature, Elsevier, and NeurIPS.",
                "Bidirectional citation cross-check eliminates missing and ghost references.",
            ],
            "sections": [
                {
                    "heading": "Introduction",
                    "paragraphs": [
                        "Modern computational manuscripts demand reproducible typography across print PDF and web formats [@vaswani2017].",
                        "Perceptually uniform color spaces improve reading legibility under both light and dark polarity [@oklch2020].",
                    ],
                    "equations": [
                        {"expr": r"L_c = \frac{Y_{\text{bg}}^{0.56} - Y_{\text{txt}}^{0.57}}{1.14}", "label": "eq:apca"},
                    ],
                    "tables": [
                        {
                            "caption": "Comparison of International Publishing Templates",
                            "label": "tab:tpl",
                            "headers": ["Template", "Paper", "Columns", "Engine"],
                            "rows": [
                                ["Springer Nature", "A4", 1, "Tectonic"],
                                ["Elsevier", "A4", 2, "Tectonic"],
                                ["NeurIPS", "Letter", 1, "Tectonic"],
                            ],
                            "note": "All templates compile offline using standard TeX Live / Tectonic packages.",
                        }
                    ],
                    "code_blocks": [
                        {
                            "lang": "python",
                            "caption": "Cross-check invocation example",
                            "code": "res = gbt7714.cross_check_citations(src, bib_text)\nassert res['strict_ok']",
                        }
                    ],
                },
                {
                    "heading": "Conclusion",
                    "paragraphs": [
                        "Our unified pipeline bridges archival LaTeX typesetting with Distill-grade interactive web presentation.",
                    ],
                },
            ],
            "references": [
                {
                    "key": "vaswani2017",
                    "type": "inproceedings",
                    "author": "Ashish Vaswani and Noam Shazeer and Niki Parmar",
                    "title": "Attention Is All You Need",
                    "booktitle": "Advances in Neural Information Processing Systems",
                    "year": "2017",
                    "pages": "5998-6008",
                },
                {
                    "key": "oklch2020",
                    "type": "article",
                    "author": "Bjorn Ottosson",
                    "title": "A Perceptual Color Space for Image Processing",
                    "journal": "Color Engineering Notes",
                    "year": "2020",
                    "volume": "12",
                    "number": "1",
                    "pages": "1-14",
                },
            ],
        }

    def _assert_tectonic_compile(self, template: str, spec: dict) -> dict:
        self.assertIn(template, latex_builder.TEMPLATES)
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / f"proj_{template}"
            gen = latex_builder.generate_latex_project(spec, out_dir, template=template)
            self.assertTrue(gen["ok"], gen)
            self.assertEqual(gen["lint"]["issues"], [], gen["lint"])
            tex_path = Path(gen["tex"])
            tex_src = tex_path.read_text(encoding="utf-8")
            self.assertIn(r"\begin{thebibliography}", tex_src)

            engine, _ = latex_builder.detect_tex_engine(out_dir)
            self.assertIsNotNone(engine, "本机应具备 Tectonic 或 TeX 编译器以执行真编译验收")
            built = latex_builder.compile_latex(tex_path)
            self.assertTrue(built["ok"], built)
            pdf_path = Path(built["output"])
            self.assertTrue(pdf_path.is_file())
            info = pdf_builder.inspect_pdf(pdf_path)
            self.assertTrue(info["ok"], info)
            self.assertGreaterEqual(info["pages"], 1)
            extracted = pdf_builder.extract_pdf(pdf_path)
            all_text = "\n".join(p.get("text", "") for p in extracted.get("texts", []))
            self.assertGreater(len(all_text.strip()), 40)
            return {"tex_src": tex_src, "built": built, "pages": info["pages"]}

    def test_01_springer_nature_template_and_tectonic_compile(self) -> None:
        self.assertGreaterEqual(len(latex_builder.TEMPLATES), 16)
        spec = self._sample_intl_spec()
        res = self._assert_tectonic_compile("springer-nature", spec)
        self.assertIn("Original Research", res["tex_src"])
        self.assertIn(r"\vrule width 3pt", res["tex_src"])

    def test_02_elsevier_template_with_highlights_and_tectonic_compile(self) -> None:
        spec = self._sample_intl_spec()
        spec["journal"] = "Information Processing & Management"
        res = self._assert_tectonic_compile("elsevier", spec)
        self.assertIn("Highlights", res["tex_src"])
        self.assertIn("Preprint submitted to", res["tex_src"])
        self.assertIn(r"\begin{lstlisting}", res["tex_src"])

    def test_03_neurips_template_bilingual_and_tectonic_compile(self) -> None:
        spec = self._sample_intl_spec()
        spec["title"] = "NeurIPS 2026: Perceptual Typography 离线学术排版"
        res = self._assert_tectonic_compile("neurips", spec)
        self.assertIn("textwidth=5.5in", res["tex_src"])
        self.assertIn(r"\rule{\linewidth}{4pt}", res["tex_src"])
        self.assertIn(r"\rule{\linewidth}{1pt}", res["tex_src"])
        self.assertIn("Preprint. Under review at NeurIPS.", res["tex_src"])

    def test_04_cross_check_markdown_and_latex_ignores_code_and_comments(self) -> None:
        bib_entries = [
            {"key": "k1", "author": "Alice", "title": "Paper One", "year": "2024"},
            {"key": "k2", "author": "Bob", "title": "Paper Two", "year": "2025"},
            {"key": "k3", "author": "Carol", "title": "Paper Three", "year": "2026"},
        ]
        md_text = (
            "正文引用 [@k1; @k2] 以及页码 [@k1, p. 12]，另见 [cite:k3]（50% 提升）。\n"
            "行内代码 `[@fake_inline]` 不应误报。\n"
            "```python\n"
            "# 围栏代码块中的 [@fake_fence] 和 \\cite{fake_tex} 不应误报\n"
            "```\n"
        )
        res_md = gbt7714.cross_check_citations(md_text, bib_entries)
        self.assertTrue(res_md["ok"], res_md)
        self.assertTrue(res_md["strict_ok"], res_md)
        self.assertEqual(res_md["cited_keys"], ["k1", "k2", "k3"])
        self.assertEqual(res_md["citation_counts"]["k1"], 2)
        self.assertEqual(res_md["missing_in_bib"], [])
        self.assertEqual(res_md["uncited_in_bib"], [])

        tex_text = (
            r"\documentclass{article}" "\n"
            r"\begin{document}" "\n"
            r"See \cite{k1,k2} and \citep[p. 5]{k3}." "\n"
            r"% \cite{commented_out}" "\n"
            r"\begin{lstlisting}" "\n"
            r"\cite{inside_listing}" "\n"
            r"\end{lstlisting}" "\n"
            r"\end{document}" "\n"
        )
        res_tex = gbt7714.cross_check_citations(tex_text, bib_entries)
        self.assertTrue(res_tex["ok"], res_tex)
        self.assertTrue(res_tex["strict_ok"], res_tex)
        self.assertEqual(res_tex["matched_keys"], ["k1", "k2", "k3"])

    def test_05_cross_check_detects_missing_uncited_duplicates_and_cli_exit_codes(self) -> None:
        bib_raw = (
            "@article{dup2024, author={A}, title={First}, year={2024}}\n"
            "@article{dup2024, author={A}, title={Second}, year={2024}}\n"
            "@article{ghost2025, author={B}, title={Uncited}, year={2025}}\n"
        )
        src = "We cite [@dup2024] and [@missing2099]."
        res = gbt7714.cross_check_citations(src, bib_raw)
        self.assertFalse(res["ok"])
        self.assertFalse(res["strict_ok"])
        self.assertEqual(res["missing_in_bib"], ["missing2099"])
        self.assertEqual(res["uncited_in_bib"], ["ghost2025"])
        self.assertEqual(res["duplicate_bib_keys"], ["dup2024"])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bib_clean = root / "refs.bib"
            bib_clean.write_text(
                "@article{a2024, author={A}, title={Alpha}, year={2024}}\n"
                "@article{ghost2025, author={B}, title={Ghost}, year={2025}}\n",
                encoding="utf-8",
            )
            txt_ok = root / "ok.md"
            txt_ok.write_text("Only citing [@a2024].\n", encoding="utf-8")
            txt_miss = root / "miss.md"
            txt_miss.write_text("Citing [@a2024] and [@nope2099].\n", encoding="utf-8")

            p_ok = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "gbt7714.py"), "cross-check", "--text", str(txt_ok), "--bib", str(bib_clean)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stderr)
            j_ok = json.loads(p_ok.stdout)
            self.assertTrue(j_ok["ok"])
            self.assertFalse(j_ok["strict_ok"])

            p_strict = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "gbt7714.py"), "cross-check", "--text", str(txt_ok), "--bib", str(bib_clean), "--strict"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_strict.returncode, 1)

            p_miss = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "gbt7714.py"), "cross-check", "--text", str(txt_miss), "--bib", str(bib_clean)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_miss.returncode, 1)

    def test_06_build_web_paper_from_markdown_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig = root / "fig_curve.png"
            Image.new("RGB", (640, 360), (42, 92, 138)).save(fig)

            bib_file = root / "refs.bib"
            bib_file.write_text(
                "@article{lin2025,\n  author = {林微},\n  title = {离线交互学术出版研究},\n  journal = {新闻与传播研究},\n  year = {2025},\n  volume = {32},\n  number = {2},\n  pages = {45-58}\n}\n",
                encoding="utf-8",
            )

            md_file = root / "paper.md"
            md_file.write_text(
                f"""---
title: 离线交互式学术论文排版实践
authors: [林微, 陈墨]
affiliation: 中国人民大学新闻学院
date: 2026-12-27
bibliography: refs.bib
abstract: 本文展示零 CDN 离线交互式学术论文页面生成与边注排版 [@lin2025]。
keywords: [交互论文, OKLCH, 边注]
---

## 一、引言

学术出版正从静态 PDF 走向交互式网页阅读 [@lin2025][^fn1]。行内公式 $E = mc^2$ 与代码块均可离线渲染。

$$
L_c = \\frac{{a + b}}{{c}}
$$

| 指标 | 静态 PDF | 交互网页 |
| --- | --- | --- |
| 边注联动 | 否 | 是 |
| 深色模式 | 否 | 是 |

```python
print("offline distill")
```

![实验对比曲线]({fig.name})

[^fn1]: 边注在桌面端悬浮于正文右侧，在 320px 移动端自动内联展示。
""",
                encoding="utf-8",
            )

            out_md_html = root / "web_from_md.html"
            res_md = pdf_builder.build_web_paper(md_file, out_md_html)
            self.assertTrue(res_md["ok"], res_md)
            self.assertGreaterEqual(res_md["sidenotes"], 1)
            self.assertGreaterEqual(res_md["references"], 1)
            self.assertGreaterEqual(res_md["figures"], 1)
            html_md = out_md_html.read_text(encoding="utf-8")
            self.assertIn('<nav class="wp-toc" aria-label="文章目录">', html_md)
            self.assertIn('class="wp-sidenote"', html_md)
            self.assertIn('id="wp-cite-popover"', html_md)
            self.assertIn('<dialog class="wp-lightbox" id="wp-lightbox"', html_md)
            self.assertIn('id="wp-bib-data"', html_md)
            self.assertIn('data-theme', html_md)
            self.assertNotIn("https://cdn", html_md)

            spec_json = root / "paper.json"
            spec_json.write_text(json.dumps(self._sample_intl_spec(), ensure_ascii=False), encoding="utf-8")
            out_json_html = root / "web_from_json.html"
            res_json = pdf_builder.build_web_paper(spec_json, out_json_html, palette_name="editorial-slate")
            self.assertTrue(res_json["ok"], res_json)
            self.assertTrue(out_json_html.is_file())

    def test_07_web_paper_passes_ui_audit_render_light_dark_320px(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig = root / "fig_audit.png"
            Image.new("RGB", (560, 320), (30, 82, 120)).save(fig)
            spec = self._sample_intl_spec()
            spec["footnotes"] = {"n1": "Sidenote verification for desktop margin and mobile inline flow."}
            spec["sections"][0]["paragraphs"][0] += "[^n1]"
            spec["sections"][0]["figures"] = [
                {"path": fig.name, "caption": "Offline contrast verification figure", "label": "fig:audit"}
            ]
            out_html = root / "web_paper_audit.html"
            res = pdf_builder.build_web_paper(spec, out_html, base_dir=root)
            self.assertTrue(res["ok"], res)

            static_audit = ui_audit.audit_paths([out_html])
            self.assertEqual(static_audit["error_count"], 0, static_audit["findings"])
            self.assertEqual(static_audit["warning_count"], 0, static_audit["findings"])

            rendered = ui_audit.audit_rendered_html(out_html, out_dir=root / "audit_out", check_dark=True)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            metrics = rendered["metrics"]
            self.assertTrue(metrics.get("apca_body_ok"), metrics)
            self.assertTrue(metrics.get("dark_mode_responded"), metrics)
            self.assertLessEqual(metrics["narrow-320"]["overflowX"], 2, metrics["narrow-320"])
            self.assertLessEqual(metrics["narrow-320-dark"]["overflowX"], 2, metrics["narrow-320-dark"])
            all_findings = list(static_audit["findings"]) + list(rendered["findings"])
            codes = {f.get("code") for f in all_findings}
            for r_code in ("R17-HEADING-HIERARCHY", "R18-LANDMARK-A11Y", "R19-FORM-LABEL-IMG-ALT", "R20-CVD-SEPARATION"):
                self.assertNotIn(r_code, codes, all_findings)

    def test_08_cli_web_paper_and_latex_neurips(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec_path = root / "paper.json"
            spec_path.write_text(json.dumps(self._sample_intl_spec(), ensure_ascii=False), encoding="utf-8")

            out_html = root / "cli_web_paper.html"
            p_wp = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "pdf_builder.py"), "web-paper", str(spec_path), "--out", str(out_html)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_wp.returncode, 0, p_wp.stderr)
            self.assertTrue(out_html.is_file())
            self.assertTrue(json.loads(p_wp.stdout)["ok"])

            tex_dir = root / "cli_neurips"
            p_tex = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "latex_builder.py"), "generate", str(spec_path), "--out-dir", str(tex_dir), "--template", "neurips"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_tex.returncode, 0, p_tex.stderr)
            res_tex = json.loads(p_tex.stdout)
            self.assertTrue(res_tex["ok"], res_tex)
            self.assertEqual(res_tex["template"], "neurips")


if __name__ == "__main__":
    unittest.main()
