"""v4.2.0 M1 综合验收测试：顶刊级科研复合图组图器（期刊物理栏宽、异源子图、比例尺反色、DPI 预检与 CLI 端到端）。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_chart  # noqa: E402
import figure_composer  # noqa: E402


def _make_microscopy_png(path: Path, size: tuple[int, int] = (1200, 1200), dark: bool = True) -> Path:
    """生成高对比度合成显微图（暗底荧光或亮底明场），用于验证比例尺自动反色与分辨率计算。"""
    bg = (14, 18, 24) if dark else (244, 245, 247)
    fg = (72, 196, 154) if dark else (45, 78, 120)
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    w, h = size
    for i in range(4):
        cx = int(w * (0.22 + i * 0.18))
        cy = int(h * (0.28 + (i % 2) * 0.30))
        r = int(min(w, h) * 0.09)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=fg, width=max(3, w // 200))
    img.save(path, format="PNG")
    return path


class V420FigureComposerTests(unittest.TestCase):
    def test_1_journal_presets_and_list_cli(self) -> None:
        """校验全部 11 套顶级期刊预设结构完整性及 --list-journals CLI 输出。"""
        expected_widths = {
            "nature-single": 89.0,
            "nature-1.5": 120.0,
            "nature-double": 183.0,
            "science-single": 55.0,
            "science-1.5": 120.0,
            "science-double": 175.0,
            "cell-single": 85.0,
            "cell-double": 174.0,
            "ieee-single": 88.9,
            "ieee-double": 181.9,
            "cn-thesis": 150.0,
        }
        self.assertGreaterEqual(len(figure_composer.JOURNAL_PRESETS), 11)
        for name, exp_w in expected_widths.items():
            self.assertIn(name, figure_composer.JOURNAL_PRESETS)
            cfg = figure_composer.JOURNAL_PRESETS[name]
            self.assertAlmostEqual(float(cfg["width_mm"]), exp_w, places=2)
            for key in ("width_mm", "max_height_mm", "label_style", "font_pt", "desc"):
                self.assertIn(key, cfg)
            self.assertGreater(float(cfg["max_height_mm"]), 100.0)
            self.assertGreater(float(cfg["font_pt"]), 5.0)
            self.assertTrue(str(cfg["desc"]).strip())

        script_path = SCRIPTS / "figure_composer.py"
        proc_json = subprocess.run(
            [sys.executable, "-X", "utf8", str(script_path), "--list-journals", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        parsed = json.loads(proc_json.stdout)
        for name in expected_widths:
            self.assertIn(name, parsed)

        proc_tbl = subprocess.run(
            [sys.executable, "-X", "utf8", str(script_path), "--list-journals"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        self.assertIn("nature-double", proc_tbl.stdout)
        self.assertIn("cn-thesis", proc_tbl.stdout)

    def test_2_exact_physical_dimensions_png_and_pdf(self) -> None:
        """校验 nature-single (89mm) 与 nature-double (183mm) 在 300 DPI 下导出 PNG 像素宽与 PDF 物理宽度精确无漂移。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p1 = _make_microscopy_png(root / "p1.png", size=(1200, 900), dark=True)
            p2 = _make_microscopy_png(root / "p2.png", size=(1200, 900), dark=False)

            for preset_name, target_mm, cols in (
                ("nature-single", 89.0, 1),
                ("nature-double", 183.0, 2),
            ):
                spec = {
                    "journal": preset_name,
                    "dpi": 300,
                    "cols": cols,
                    "panels": [
                        {"path": str(p1), "title": "样本 A"},
                        {"path": str(p2), "title": "样本 B"},
                    ],
                }
                res = figure_composer.compose_figure(
                    spec,
                    root / f"out_{preset_name}",
                    formats=("png", "pdf"),
                    base_dir=root,
                )
                self.assertTrue(res["ok"], res)
                self.assertAlmostEqual(res["width_mm"], target_mm, places=2)

                png_path = Path(res["outputs"]["png"])
                pdf_path = Path(res["outputs"]["pdf"])
                self.assertTrue(png_path.is_file() and png_path.stat().st_size > 1000)
                self.assertTrue(pdf_path.is_file() and pdf_path.stat().st_size > 1000)

                expected_px_w = round(target_mm / 25.4 * 300)
                with Image.open(png_path) as im:
                    actual_px_w, _ = im.size
                self.assertLessEqual(
                    abs(actual_px_w - expected_px_w),
                    2,
                    f"{preset_name}: PNG width {actual_px_w} vs expected {expected_px_w}",
                )

                doc = pymupdf.open(str(pdf_path))
                try:
                    page = doc[0]
                    pdf_width_mm = page.rect.width * 25.4 / 72.0
                finally:
                    doc.close()
                self.assertLess(
                    abs(pdf_width_mm - target_mm),
                    0.5,
                    f"{preset_name}: PDF width {pdf_width_mm:.2f}mm vs target {target_mm}mm",
                )

    def test_3_heterogeneous_spanning_composite_with_scale_bar(self) -> None:
        """校验跨行跨列异源复合图（暗底高分显微 PNG + 自动反色比例尺 / 外部矢量 PDF / 内联 chart_spec 折线图）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            micro_png = _make_microscopy_png(root / "microscopy.png", size=(1200, 1200), dark=True)

            # 现场使用 figure_chart 导出外部 PDF 矢量统计图
            bar_spec = {
                "type": "bar",
                "title": "各组荧光强度对比",
                "ylabel": "相对强度 (a.u.)",
                "categories": ["Control", "Treat-A", "Treat-B"],
                "series": [{"name": "Mean", "values": [22.4, 58.6, 84.2], "errors": [3.1, 4.8, 5.2]}],
            }
            vec_res = figure_chart.render_figure(
                bar_spec,
                root / "panel_b_vector",
                formats=("pdf",),
                dpi=300,
            )
            vec_pdf = Path(vec_res["outputs"]["pdf"])
            self.assertTrue(vec_pdf.is_file())

            # 内联 chart_spec 折线图（smooth=True, direct_labels=True）
            inline_line_spec = {
                "type": "line",
                "title": "时间序列动力学",
                "xlabel": "时间 (h)",
                "ylabel": "响应值 (%)",
                "smooth": True,
                "direct_labels": True,
                "x": [0, 2, 4, 6, 8, 10],
                "series": [
                    {"name": "实验组", "y": [12.0, 28.5, 51.2, 72.4, 86.1, 91.5]},
                    {"name": "对照组", "y": [11.5, 16.0, 22.4, 27.1, 31.8, 35.0]},
                ],
            }

            spec = {
                "journal": "nature-double",
                "dpi": 300,
                "rows": 2,
                "cols": 2,
                "col_ratios": [1.05, 1.0],
                "gap_mm": 4.0,
                "margin_mm": 3.5,
                "label_style": "lowercase-bold",
                "label_pos": "outside",
                "palette": "academic-paper",
                "suptitle": "异源跨栏复合图综合验证",
                "panels": [
                    {
                        "path": str(micro_png),
                        "label": "a",
                        "title": "显微荧光形貌",
                        "row": 0,
                        "col": 0,
                        "rowspan": 2,
                        "colspan": 1,
                        "border": True,
                        "scale_bar": {
                            "um_per_px": 0.25,
                            "length": 50,
                            "unit": "µm",
                            "loc": "lower right",
                            "color": "auto",
                        },
                    },
                    {
                        "path": str(vec_pdf),
                        "label": "b",
                        "title": "外部矢量统计图",
                        "row": 0,
                        "col": 1,
                        "rowspan": 1,
                        "colspan": 1,
                    },
                    {
                        "chart_spec": inline_line_spec,
                        "label": "c",
                        "title": "内联动力学折线",
                        "row": 1,
                        "col": 1,
                        "rowspan": 1,
                        "colspan": 1,
                    },
                ],
            }

            res = figure_composer.compose_figure(
                spec,
                root / "composite_fig",
                formats=("png", "pdf", "svg"),
                base_dir=root,
            )
            self.assertTrue(res["ok"], res)
            for fmt in ("png", "pdf", "svg"):
                out_p = Path(res["outputs"][fmt])
                self.assertTrue(out_p.is_file() and out_p.stat().st_size > 1000, f"missing/empty {fmt}")

            # 校验 SVG 文本可读且有效
            svg_text = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
            self.assertIn("<svg", svg_text)

            # 校验面板元信息与零低分辨率告警
            self.assertEqual(len(res["panels"]), 3)
            p_a, p_b, p_c = res["panels"]
            self.assertEqual(p_a["source_kind"], "raster")
            self.assertTrue(p_a["has_scale_bar"])
            self.assertFalse(p_a["low_res"])
            self.assertEqual(p_a["rowspan"], 2)

            self.assertEqual(p_b["source_kind"], "vector")
            self.assertFalse(p_b["low_res"])
            self.assertFalse(p_b["has_scale_bar"])

            self.assertEqual(p_c["source_kind"], "chart")
            self.assertFalse(p_c["low_res"])
            self.assertFalse(p_c["has_scale_bar"])

            low_res_warnings = [w for w in res["warnings"] if w.get("code") == "low_effective_dpi"]
            self.assertEqual(low_res_warnings, [], f"unexpected low_res warnings: {low_res_warnings}")

            # 抽样校验暗底显微图右下角确实绘制了高亮白色比例尺像素（说明自动反色生效）
            with Image.open(res["outputs"]["png"]) as comp_im:
                arr = comp_im.convert("RGB")
                # 面板 a 位于左半幅下方区域，检查存在高亮度像素（白色比例尺/文字）
                w_px, h_px = arr.size
                roi = arr.crop((int(w_px * 0.20), int(h_px * 0.65), int(w_px * 0.50), int(h_px * 0.96)))
                pixels = getattr(roi, "get_flattened_data", roi.getdata)()
                bright_pixels = sum(1 for r_v, g_v, b_v in pixels if r_v > 235 and g_v > 235 and b_v > 235)
                self.assertGreater(bright_pixels, 30, "expected bright auto-inverted scale bar pixels on dark panel")

    def test_4_low_resolution_preflight_warning(self) -> None:
        """校验低分辨率预检：200x150 极小位图铺满 175mm 双栏时必须触发 effective_dpi < 100 且 severity=error。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tiny = _make_microscopy_png(root / "tiny.png", size=(200, 150), dark=False)
            spec = {
                "journal": "science-double",
                "cols": 1,
                "dpi": 300,
                "panels": [
                    {"path": str(tiny), "label": "A", "title": "低分示意图"},
                ],
            }
            res = figure_composer.compose_figure(spec, root / "lowres_fig", formats=("png",), base_dir=root)
            self.assertTrue(res["ok"])
            panel_info = res["panels"][0]
            self.assertEqual(panel_info["source_kind"], "raster")
            self.assertLess(panel_info["effective_dpi"], 100.0)
            self.assertTrue(panel_info["low_res"])

            low_warns = [w for w in res["warnings"] if w.get("code") == "low_effective_dpi"]
            self.assertTrue(low_warns, "expected low_effective_dpi warning")
            self.assertEqual(low_warns[0]["severity"], "error")

    def test_5_cli_quick_images_and_spec_json_end_to_end(self) -> None:
        """端到端校验 --images 快捷拼图 CLI 与 spec.json 配置文件 CLI。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img1 = _make_microscopy_png(root / "a.png", size=(900, 600), dark=True)
            img2 = _make_microscopy_png(root / "b.png", size=(900, 600), dark=False)
            img3 = _make_microscopy_png(root / "c.png", size=(900, 600), dark=True)

            script_path = SCRIPTS / "figure_composer.py"

            # 1) --images 快捷拼图模式
            out_quick = root / "dist" / "fig_quick"
            proc_quick = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(script_path),
                    "--images",
                    str(img1),
                    str(img2),
                    str(img3),
                    "--cols",
                    "2",
                    "--journal",
                    "nature-double",
                    "--labels",
                    "paren-lower",
                    "--out",
                    str(out_quick),
                    "--dpi",
                    "300",
                    "--formats",
                    "png,pdf",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            quick_res = json.loads(proc_quick.stdout)
            self.assertTrue(quick_res["ok"])
            self.assertEqual(quick_res["journal"], "nature-double")
            self.assertEqual([p["label"] for p in quick_res["panels"]], ["(a)", "(b)", "(c)"])
            self.assertTrue(Path(quick_res["outputs"]["png"]).is_file())
            self.assertTrue(Path(quick_res["outputs"]["pdf"]).is_file())

            # 2) spec.json 配置文件模式（含 inside 角标 + crop）
            spec_file = root / "composite.json"
            spec_payload = {
                "journal": "cn-thesis",
                "dpi": 300,
                "cols": 2,
                "label_pos": "inside",
                "panels": [
                    {"path": "a.png", "crop": [0.1, 0.1, 0.9, 0.9]},
                    {"path": "b.png"},
                ],
            }
            spec_file.write_text(json.dumps(spec_payload, ensure_ascii=False, indent=2), encoding="utf-8")

            out_spec = root / "dist" / "fig_spec"
            proc_spec = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(script_path),
                    str(spec_file),
                    "--out",
                    str(out_spec),
                    "--formats",
                    "png,pdf,svg",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            spec_res = json.loads(proc_spec.stdout)
            self.assertTrue(spec_res["ok"])
            self.assertEqual(spec_res["journal"], "cn-thesis")
            self.assertAlmostEqual(spec_res["width_mm"], 150.0, places=2)
            # 裁剪后 900x600 的 [0.1..0.9] 为 720x480
            self.assertEqual(spec_res["panels"][0]["src_px"], [720, 480])
            for fmt in ("png", "pdf", "svg"):
                self.assertTrue(Path(spec_res["outputs"][fmt]).is_file())


if __name__ == "__main__":
    unittest.main()
