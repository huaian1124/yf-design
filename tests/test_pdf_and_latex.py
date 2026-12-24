"""出版级 PDF 排版与拆合转图审计（pdf_builder.py）及 LaTeX 论文生成/静态校验/双引擎编译（latex_builder.py）单测。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import latex_builder
import pdf_builder


class PdfAndLatexTests(unittest.TestCase):
    def _sample_paper(self, fig_name: str) -> dict:
        return {
            "title": "面向边缘计算的低功耗视觉识别架构",
            "authors": ["陈一", "林二"],
            "affiliation": "智能系统研究所",
            "date": "2026年12月",
            "columns": 2,
            "palette": "academic-paper",
            "abstract": "本文提出一种轻量化特征压缩与动态量化联合架构，在保持精度的同时显著降低端侧能耗。",
            "keywords": ["边缘计算", "动态量化", "视觉识别"],
            "sections": [
                {
                    "heading": "1 引言",
                    "paragraphs": [
                        "随着边缘视觉任务的普及，模型部署面临算力与功耗双重约束。",
                        "本文在经典方法基础上引入感知均匀量化与结构化剪枝策略。",
                    ],
                    "equations": [{"expr": "Q(x) = \\Delta \\cdot \\mathrm{round}(x / \\Delta)", "number": "1", "label": "eq:quant"}],
                    "tables": [{
                        "caption": "表 1 端侧芯片实测延迟与精度",
                        "label": "tab:edge",
                        "headers": ["方案", "Top-1(%)", "延迟(ms)"],
                        "rows": [["FP32 原模型", 76.4, 42.1], ["INT8 动态量化", 76.1, 13.8]],
                    }],
                    "figures": [{"path": fig_name, "caption": "图 1 精度与功耗权衡曲线", "label": "fig:tradeoff"}],
                }
            ],
            "references": [
                {"key": "jacob2018", "type": "inproceedings", "author": "Jacob, Benoit and others", "title": "Quantization and Training of Neural Networks", "booktitle": "CVPR", "year": "2018"},
            ],
        }

    def test_pdf_render_inspect_merge_split_and_visual_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig = root / "fig_tradeoff.png"
            Image.new("RGB", (640, 360), (31, 78, 121)).save(fig)
            spec = self._sample_paper(fig.name)
            pdf1 = root / "paper.pdf"
            res = pdf_builder.build_paper_pdf(spec, pdf1, base_dir=root, audit_visual=True)
            self.assertTrue(res["ok"], res)
            self.assertGreaterEqual(res["inspect"]["pages"], 1)
            self.assertTrue(res["visual_audit"]["ok"], res["visual_audit"])
            self.assertTrue(Path(res["visual_audit"]["compare_sheet"]).is_file())

            merged = root / "merged.pdf"
            m_res = pdf_builder.merge_pdfs([pdf1, pdf1], merged)
            self.assertEqual(m_res["pages"], res["inspect"]["pages"] * 2)

            split_out = root / "page1.pdf"
            s_res = pdf_builder.split_pdf(merged, split_out, start_page=1, end_page=1)
            self.assertEqual(s_res["pages"], 1)

    def test_latex_four_templates_lint_and_dual_engine_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig = root / "fig_tradeoff.png"
            Image.new("RGB", (640, 360), (31, 78, 121)).save(fig)
            spec = self._sample_paper(fig.name)
            spec_path = root / "paper.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            for tpl in latex_builder.TEMPLATES:
                with self.subTest(template=tpl):
                    out_dir = root / f"tex_{tpl}"
                    out_dir.mkdir()
                    (out_dir / fig.name).write_bytes(fig.read_bytes())
                    gen = latex_builder.generate_latex_project(spec, out_dir, template=tpl)
                    self.assertTrue(gen["ok"], gen)
                    self.assertTrue(Path(gen["tex"]).is_file())
                    self.assertTrue(Path(gen["bib"]).is_file())
                    self.assertTrue(Path(gen["colors"]).is_file())

            # 双引擎编译验证（无 TeX 时走同色板 HTML-PDF 兜底并如实汇报引擎名）
            cn_tex = root / "tex_cn-article" / "main.tex"
            built = latex_builder.compile_latex(cn_tex, spec_path=spec_path, fallback_pdf=True)
            self.assertTrue(built["ok"], built)
            self.assertIn(built["engine"], ("tectonic", "xelatex", "lualatex", "pdflatex", "html-fallback-pdf"))
            self.assertTrue(Path(built["output"]).is_file())

    def test_latex_linter_catches_syntax_cite_figure_and_vertical_rule_issues(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "references.bib").write_text("@article{real2025, title={Ok}, year={2025}}\n", encoding="utf-8")
            bad_tex = root / "bad.tex"
            bad_tex.write_text(
                r"""\documentclass{article}
\begin{document}
\begin{tabular}{|l|r|}
A & B \\
\end{tabular}
\cite{missing2099}
\includegraphics{nonexistent_fig.png}
TODO finish this {unclosed
\end{document}
""",
                encoding="utf-8",
            )
            lint = latex_builder.lint_latex(bad_tex)
            self.assertFalse(lint["ok"])
            codes = {i["code"] for i in lint["issues"]}
            warn_codes = {w["code"] for w in lint["warnings"]}
            self.assertIn("unmatched-brace", codes)
            self.assertIn("undefined-cite", codes)
            self.assertIn("missing-figure", codes)
            self.assertIn("placeholder-leak", codes)
            self.assertIn("tabular-vertical-rule", warn_codes)


if __name__ == "__main__":
    unittest.main()
