"""品牌视觉（brand_kit.py）、生图提示词引擎（image_gen.py）与科研图表引擎（figure_chart.py）单测。"""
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

import brand_kit
import figure_chart
import image_gen
import palette


class BrandAndFigureTests(unittest.TestCase):
    def test_brand_search_brief_and_gallery(self) -> None:
        logo_hits = brand_kit.search_domain("logo-style", "minimalist geometric", limit=3)
        self.assertGreaterEqual(len(logo_hits), 1)
        cip_hits = brand_kit.search_domain("cip-deliverable", "business card", limit=3)
        self.assertGreaterEqual(len(cip_hits), 1)
        icon_hits = brand_kit.search_domain("icon-style", "outlined", limit=2)
        self.assertGreaterEqual(len(icon_hits), 1)

        brief = brand_kit.build_brand_brief("BioPulse", "biotech research lab", palette_name="celadon-craft")
        self.assertEqual(brief["brand"], "BioPulse")
        self.assertEqual(palette.detect_tailwind_hexes([brief["palette"]["bg"], brief["palette"]["ink"], brief["palette"]["accent"]]), [])
        self.assertIn("wechat-cover", brief["banner_presets"])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_dir = root / "assets"
            img_dir.mkdir()
            Image.new("RGB", (120, 90), (31, 94, 81)).save(img_dir / "logo-primary.png")
            out_html = root / "gallery.html"
            brand_kit.render_brand_gallery("BioPulse", img_dir, out_html, palette_name="celadon-craft")
            content = out_html.read_text(encoding="utf-8")
            self.assertIn("BioPulse", content)
            self.assertIn("logo-primary.png", content)

    def test_image_gen_brief_specs(self) -> None:
        logo_spec = image_gen.build_prompt_spec(mode="logo", brand="BioPulse", style="minimalist", prompt="leaf pulse", palette_name="celadon-craft")
        self.assertIn("#FFFFFF", logo_spec["prompt"])
        self.assertIn("BioPulse", logo_spec["prompt"])
        vis_spec = image_gen.build_prompt_spec(mode="visual", prompt="夜间白花温室", palette_name="botanical-night", no_text=True)
        self.assertIn("无文字", vis_spec["prompt"])
        self.assertEqual(vis_spec["palette"]["polarity"], "dark")
        icon_spec = image_gen.build_prompt_spec(mode="icon", style="outlined", prompt="microscope")
        self.assertIn("viewBox='0 0 24 24'", icon_spec["prompt"])

    def test_scientific_figure_multipanel_png_svg_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "fig1"
            spec = {
                "suptitle": "步进电机控制性能对比",
                "palette": "academic-paper",
                "ncols": 2,
                "panels": [
                    {
                        "type": "line",
                        "title": "误差收敛曲线",
                        "xlabel": "迭代次数",
                        "ylabel": "均方误差",
                        "x": [1, 2, 3, 4, 5],
                        "series": [
                            {"label": "传统 PID", "y": [0.9, 0.65, 0.50, 0.42, 0.39], "yerr": [0.05, 0.04, 0.03, 0.03, 0.02]},
                            {"label": "本文算法", "y": [0.85, 0.40, 0.21, 0.12, 0.08], "yerr": [0.04, 0.03, 0.02, 0.01, 0.01]},
                        ],
                    },
                    {
                        "type": "bar",
                        "title": "消融实验准确率",
                        "categories": ["基线", "+滤波", "+融合"],
                        "ylabel": "准确率 (%)",
                        "series": [{"label": "验证集", "values": [88.4, 93.1, 96.8]}],
                    },
                ],
            }
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=300)
            self.assertTrue(res["ok"])
            png_path = Path(res["outputs"]["png"])
            svg_path = Path(res["outputs"]["svg"])
            pdf_path = Path(res["outputs"]["pdf"])
            self.assertTrue(png_path.is_file() and png_path.stat().st_size > 10_000)
            self.assertTrue(svg_path.is_file() and "<svg" in svg_path.read_text(encoding="utf-8"))
            self.assertTrue(pdf_path.is_file() and pdf_path.read_bytes().startswith(b"%PDF"))
            with Image.open(png_path) as im:
                self.assertGreaterEqual(im.width, 1500)


if __name__ == "__main__":
    unittest.main()
