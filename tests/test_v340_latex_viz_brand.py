"""yf-design v3.4.0 第二波单测：LaTeX 代码块/子图/5模板真编译与视觉审计、科研图回归/堆叠/雷达混排、品牌零 API 几何 SVG。"""
from __future__ import annotations

import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_kit
import figure_chart
import latex_builder
import palette

HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")


class V340LatexVizBrandTests(unittest.TestCase):
    def _sample_spec(self, fig_a: str, fig_b: str) -> dict:
        return {
            "title": "边缘智能多模态压缩与可视化实验",
            "subtitle": "v3.4.0 LaTeX 工程化回归测试",
            "authors": ["陈一", "林二"],
            "affiliation": "智能系统与视觉实验室",
            "date": "2026年12月",
            "palette": "academic-paper",
            "abstract": "本文验证代码块原样输出、多子图并排排版及全模板真编译与视觉审计闭环。",
            "keywords": ["边缘智能", "LaTeX", "科研配图"],
            "abstract_en": "This paper verifies code listings, subfigures, and full-template Tectonic compilation.",
            "keywords_en": ["Edge AI", "LaTeX", "Visualization"],
            "sections": [
                {
                    "heading": "1 方法与实现",
                    "paragraphs": [
                        "算法核心参数以字典结构组织，并通过双子图对比精度与延迟。",
                    ],
                    "code_blocks": [
                        {
                            "lang": "python",
                            "caption": "量化调度核心代码",
                            "label": "lst:quant",
                            "code": (
                                "# TODO: benchmark on MCU (should not trigger lint)\n"
                                "cfg = {'lr': 0.01, 'mod': 100 % 7}\n"
                                "def quantize(x, scale):\n"
                                "    return {'val': round(x / scale), 'ok': True}\n"
                            ),
                        },
                        {
                            "lang": "unknownlang_xyz",
                            "caption": "未识别语言自动省略 language 选项",
                            "code": "raw_rule: { alpha -> beta } % verbatim",
                        },
                    ],
                    "figures": [
                        {
                            "caption": "图 1 精度与能耗双子图对比",
                            "label": "fig:ab",
                            "subfigures": [
                                {"path": fig_a, "caption": "准确率变化", "label": "fig:ab_a"},
                                {"path": fig_b, "caption": "端侧延迟对比", "label": "fig:ab_b"},
                            ],
                        }
                    ],
                }
            ],
            "references": [
                {
                    "key": "chen2026",
                    "type": "article",
                    "author": "Chen, Yi",
                    "title": "Edge Quantization Systems",
                    "journal": "IEEE Trans. Systems",
                    "year": "2026",
                }
            ],
        }

    def test_latex_lint_skips_lstlisting_body_but_checks_outside(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tex_ok = Path(td) / "ok.tex"
            tex_ok.write_text(
                "\\documentclass{article}\n"
                "\\usepackage{listings}\n"
                "\\begin{document}\n"
                "\\begin{lstlisting}[style=yfcode,language=Python]\n"
                "# TODO: unmatched { brace and % comment and \\begin{fake}\n"
                "d = {'k': 1}\n"
                "\\end{lstlisting}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            res_ok = latex_builder.lint_latex(tex_ok)
            self.assertTrue(res_ok["ok"], res_ok)

            tex_bad = Path(td) / "bad.tex"
            tex_bad.write_text(
                "\\documentclass{article}\n"
                "\\begin{document}\n"
                "Outside unmatched { brace\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            res_bad = latex_builder.lint_latex(tex_bad)
            self.assertFalse(res_bad["ok"])
            self.assertIn("unmatched-brace", {i["code"] for i in res_bad["issues"]})

    def test_latex_code_blocks_subfigures_all_five_templates_and_visual_audit(self) -> None:
        engine, exe = latex_builder.detect_tex_engine()
        self.assertIsNotNone(engine, "本机未检测到 Tectonic/XeLaTeX 编译器，无法执行 5 模板真编译验收")
        self.assertIsNotNone(exe)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig_a = root / "fig_a.png"
            fig_b = root / "fig_b.png"
            Image.new("RGB", (480, 320), (31, 78, 121)).save(fig_a)
            Image.new("RGB", (480, 320), (168, 72, 46)).save(fig_b)
            spec = self._sample_spec(fig_a.name, fig_b.name)

            for tpl in latex_builder.TEMPLATES:
                with self.subTest(template=tpl):
                    out_dir = root / f"tex_{tpl}"
                    out_dir.mkdir()
                    (out_dir / fig_a.name).write_bytes(fig_a.read_bytes())
                    (out_dir / fig_b.name).write_bytes(fig_b.read_bytes())

                    gen = latex_builder.generate_latex_project(spec, out_dir, template=tpl)
                    self.assertTrue(gen["ok"], gen)
                    tex_path = Path(gen["tex"])
                    tex_text = tex_path.read_text(encoding="utf-8")

                    self.assertIn(r"\lstdefinestyle{yfcode}", tex_text)
                    self.assertIn(r"\begin{lstlisting}[style=yfcode,language=Python,", tex_text)
                    self.assertIn("cfg = {'lr': 0.01, 'mod': 100 % 7}", tex_text)
                    self.assertNotIn("language=unknownlang_xyz", tex_text)
                    if tpl == "academic-beamer":
                        self.assertIn(r"\begin{columns}[T,onlytextwidth]", tex_text)
                        self.assertIn("fig_a.png", tex_text)
                        self.assertIn("fig_b.png", tex_text)
                    else:
                        self.assertIn(r"\begin{subfigure}", tex_text)
                        self.assertIn(r"\label{fig:ab_a}", tex_text)
                        self.assertIn(r"\label{fig:ab_b}", tex_text)
                    if tpl == "ieee":
                        self.assertIn(r"\let\MYcaption\@makecaption", tex_text)

                    built = latex_builder.compile_latex(tex_path, visual_audit=(tpl == "cn-article"))
                    self.assertTrue(built["ok"], built)
                    self.assertEqual(built["engine"], engine)
                    self.assertTrue(Path(built["output"]).is_file())
                    if tpl == "cn-article":
                        va = built.get("visual_audit", {})
                        self.assertTrue(va.get("ok"), va)
                        self.assertGreaterEqual(va.get("pages", 0), 1)
                        self.assertTrue(Path(va["compare_sheet"]).is_file())

            # CLI build --visual-audit 冒烟验收
            arxiv_tex = root / "tex_arxiv" / "main.tex"
            arxiv_pdf = root / "tex_arxiv" / "cli_out.pdf"
            rc = latex_builder.main(["build", str(arxiv_tex), "--out", str(arxiv_pdf), "--visual-audit"])
            self.assertEqual(rc, 0)
            self.assertTrue(arxiv_pdf.is_file())
            self.assertTrue((root / "tex_arxiv" / "cli_out_visual_audit" / "overview-aesthetic.png").is_file())

    def test_figure_chart_scatter_regression_stacked_bar_and_radar_mixed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "fig_v340"
            spec = {
                "suptitle": "v3.4.0 高阶科研图表综合测试",
                "palette": "academic-paper",
                "ncols": 2,
                "panels": [
                    {
                        "type": "scatter",
                        "title": "线性回归与除零保护",
                        "xlabel": "算力预算 (GFLOPs)",
                        "ylabel": "准确率 (%)",
                        "regression": True,
                        "series": [
                            {"label": "主模型", "x": [1, 2, 3, 4, 5], "y": [71.0, 75.2, 79.1, 83.0, 87.2]},
                            {"label": "常量Y保护", "x": [1, 2, 3], "y": [80.0, 80.0, 80.0]},
                            {"label": "零方差X保护", "x": [2.0, 2.0, 2.0], "y": [70.0, 75.0, 80.0]},
                        ],
                    },
                    {
                        "type": "stacked_bar",
                        "title": "端侧耗时分解（绝对值）",
                        "categories": ["ARM-A53", "DSP", "NPU"],
                        "ylabel": "耗时 (ms)",
                        "series": [
                            {"label": "预处理", "values": [4.2, 2.5, 1.4]},
                            {"label": "卷积推理", "values": [18.5, 9.2, 3.8]},
                            {"label": "后处理", "values": [3.1, 1.8, 0.9]},
                        ],
                    },
                    {
                        "type": "stacked_bar",
                        "title": "能耗占比分布（100% 归一化）",
                        "categories": ["场景A", "场景B", "场景C"],
                        "ylabel": "占比 (%)",
                        "normalize": True,
                        "series": [
                            {"label": "传感", "values": [20, 15, 10]},
                            {"label": "计算", "values": [50, 60, 70]},
                            {"label": "通信", "values": [30, 25, 20]},
                        ],
                    },
                    {
                        "type": "radar",
                        "title": "多维能力雷达对比",
                        "indicators": ["精度", "速度", "低功耗", "鲁棒性", "体积"],
                        "ylim": [0, 100],
                        "series": [
                            {"label": "基线方案", "values": [78, 65, 60, 72, 68]},
                            {"label": "本文方案", "values": [92, 88, 90, 86, 94]},
                        ],
                    },
                ],
            }
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg"), dpi=300)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["panels"], 4)
            png_path = Path(res["outputs"]["png"])
            svg_path = Path(res["outputs"]["svg"])
            self.assertTrue(png_path.is_file() and png_path.stat().st_size > 20_000)
            svg_text = svg_path.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_text)
            self.assertIn("R² =", svg_text)
            self.assertIn("1.000", svg_text)

    def test_brand_kit_generate_svg_five_styles_chinese_icon_only_and_zero_tailwind(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for st in brand_kit.SVG_STYLES:
                with self.subTest(style=st):
                    out_svg = root / f"brand_{st}.svg"
                    res = brand_kit.generate_brand_svg(
                        "青瓷工坊 & Lab",
                        out_svg,
                        style=st,
                        palette_name="celadon-craft",
                        subtitle="东方极简设计系统",
                    )
                    self.assertTrue(res["ok"], res)
                    self.assertEqual(res["style"], st)
                    self.assertEqual(res["viewBox"], "0 0 420 120")
                    svg_text = out_svg.read_text(encoding="utf-8")
                    # 严格 XML 解析校验
                    elem = ET.fromstring(svg_text)
                    self.assertTrue(elem.tag.endswith("svg"))
                    self.assertIn("<title>青瓷工坊 &amp; Lab</title>", svg_text)
                    self.assertIn("Noto Sans SC", svg_text)
                    self.assertIn("东方极简设计系统", svg_text)
                    # 零 Tailwind 色值门禁
                    hexes = HEX_RE.findall(svg_text)
                    self.assertEqual(palette.detect_tailwind_hexes(hexes), [], f"style={st} 含禁用 Tailwind 色值: {hexes}")

            # --icon-only + CLI 验收
            icon_svg = root / "icon_only.svg"
            rc = brand_kit.main([
                "generate-svg",
                "--brand", "墨韵实验室",
                "--out", str(icon_svg),
                "--style", "diamond",
                "--palette", "warm-editorial",
                "--icon-only",
            ])
            self.assertEqual(rc, 0)
            icon_text = icon_svg.read_text(encoding="utf-8")
            ET.fromstring(icon_text)
            self.assertIn('viewBox="0 0 120 120"', icon_text)
            self.assertNotIn("brand-wordmark", icon_text)
            self.assertEqual(palette.detect_tailwind_hexes(HEX_RE.findall(icon_text)), [])


if __name__ == "__main__":
    unittest.main()
