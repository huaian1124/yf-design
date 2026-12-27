"""v5.17.0 M1 单元测试：位图分层矢量化转 SVG（vtracer 分层与空洞保留）+ 5 套 1:1 物理毫米专业刀版。"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS = Path(__file__).resolve().parents[1] / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf
import image_to_psd
import mockup_engine
import numpy as np
import poster


def _make_hollow_logo_rgba(path: Path, size: tuple[int, int] = (240, 240)) -> Path:
    """生成带透明底、双色结构与中央镂空圆环（donut）的扁平标志。"""
    w, h = size
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # 外圆环（青绿色）+ 内空洞（透明）
    draw.ellipse((24, 24, w - 24, h - 24), fill=(31, 94, 81, 255))
    draw.ellipse((74, 74, w - 74, h - 74), fill=(0, 0, 0, 0))
    # 右上角暖金装饰实心圆点
    draw.ellipse((w - 72, 22, w - 26, 68), fill=(198, 134, 66, 255))
    img.save(path, format="PNG")
    return path


def _make_solid_bg_logo(path: Path, size: tuple[int, int] = (240, 240)) -> Path:
    """生成纯米白底上的双色扁平几何标志（含镂空方环与矩形块）。"""
    w, h = size
    img = Image.new("RGB", (w, h), (244, 242, 236))
    draw = ImageDraw.Draw(img)
    draw.rectangle((30, 30, 140, 140), fill=(26, 77, 68))
    draw.rectangle((62, 62, 108, 108), fill=(244, 242, 236))
    draw.ellipse((115, 115, 212, 212), fill=(196, 74, 58))
    img.save(path, format="PNG")
    return path


def _make_mono_stamp(path: Path, *, dark_bg: bool = False, size: tuple[int, int] = (220, 220)) -> Path:
    """生成单色印章测试图（支持白底深墨与深底浅墨反相检测）。"""
    bg = (22, 24, 28) if dark_bg else (250, 248, 244)
    fg = (240, 236, 226) if dark_bg else (30, 28, 26)
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((26, 26, 194, 194), radius=18, outline=fg, width=16)
    draw.rectangle((68, 68, 152, 92), fill=fg)
    draw.rectangle((98, 92, 122, 162), fill=fg)
    img.save(path, format="PNG")
    return path


def _assert_pdf_1to1_mm(tc: unittest.TestCase, pdf_path: Path, expected_sheet_mm: list[float]) -> None:
    pymupdf = import_pymupdf()
    doc = pymupdf.open(str(pdf_path))
    try:
        tc.assertEqual(doc.page_count, 1)
        rect = doc[0].rect
        w_mm = rect.width * 25.4 / 72.0
        h_mm = rect.height * 25.4 / 72.0
        tc.assertLess(abs(w_mm - expected_sheet_mm[0]), 1.5)
        tc.assertLess(abs(h_mm - expected_sheet_mm[1]), 1.5)
    finally:
        doc.close()


class V5170VectorizeAndDielineTests(unittest.TestCase):
    def test_01_vectorize_color_transparent_logo_and_evenodd_hole(self) -> None:
        """测试 1：透明底多色镂空圆环标志矢量化，保留 evenodd 内空洞且 SSIM >= 0.85。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_hollow_logo_rgba(root / "ring_logo.png")
            out_svg = root / "ring_logo.svg"
            res = image_to_psd.vectorize_image_to_svg(src, out_svg, colors=4, mode="color", smooth=0.25)

            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "color")
            self.assertEqual(res["size"], [240, 240])
            self.assertGreaterEqual(res["layer_count"], 2)
            self.assertGreaterEqual(res["path_count"], 2)
            self.assertGreaterEqual(res["ssim"], 0.85)
            self.assertGreater(res["svg_bytes"], 100)
            self.assertIn("标志", res["note"])
            self.assertTrue(out_svg.is_file())

            svg_text = out_svg.read_text(encoding="utf-8")
            self.assertIn('viewBox="0 0 240 240"', svg_text)
            self.assertIn('id="layer-color-01"', svg_text)
            self.assertIn('fill-rule="evenodd"', svg_text)
            # 至少有一条复合路径同时包含外轮廓与内空洞（>= 2 个 M 子路径）
            path_ds = re.findall(r'<path d="([^"]+)"', svg_text)
            self.assertTrue(any(d.count("M") >= 2 for d in path_ds), "镂空圆环应合并外轮廓与内空洞子路径")

    def test_02_vectorize_color_solid_bg_removal(self) -> None:
        """测试 2：纯色底自动去背景（remove_bg=True vs False）与 SSIM >= 0.85。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_solid_bg_logo(root / "solid_logo.png")
            svg_no_bg = root / "no_bg.svg"
            svg_keep_bg = root / "keep_bg.svg"

            res_no_bg = image_to_psd.vectorize_image_to_svg(src, svg_no_bg, colors=4, remove_bg=True)
            res_keep_bg = image_to_psd.vectorize_image_to_svg(src, svg_keep_bg, colors=4, remove_bg=False)

            self.assertTrue(res_no_bg["ok"])
            self.assertTrue(res_keep_bg["ok"])
            self.assertLess(res_no_bg["layer_count"], res_keep_bg["layer_count"])
            self.assertEqual(res_no_bg["layer_count"], 2)
            self.assertEqual(res_keep_bg["layer_count"], 3)
            self.assertGreaterEqual(res_no_bg["ssim"], 0.85)
            self.assertGreaterEqual(res_keep_bg["ssim"], 0.85)

    def test_03_vectorize_mono_stamp_light_and_dark_bg(self) -> None:
        """测试 3：mode='mono' 单色印章支持亮底与暗底自动反相提取。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            light_src = _make_mono_stamp(root / "stamp_light.png", dark_bg=False)
            dark_src = _make_mono_stamp(root / "stamp_dark.png", dark_bg=True)

            res_light = image_to_psd.vectorize_image_to_svg(light_src, root / "stamp_light.svg", mode="mono")
            res_dark = image_to_psd.vectorize_image_to_svg(dark_src, root / "stamp_dark.svg", mode="mono")

            for res in (res_light, res_dark):
                self.assertTrue(res["ok"])
                self.assertEqual(res["mode"], "mono")
                self.assertEqual(res["layer_count"], 1)
                self.assertGreaterEqual(res["path_count"], 1)
                self.assertGreaterEqual(res["ssim"], 0.85)

    def test_04_vectorize_smooth_bezier_vs_polyline(self) -> None:
        """测试 4：smooth=0 输出纯折线 M/L/Z，smooth=0.25 输出三次贝塞尔 C 曲线。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_hollow_logo_rgba(root / "curve_logo.png")
            poly_svg = root / "poly.svg"
            bez_svg = root / "bezier.svg"

            r_poly = image_to_psd.vectorize_image_to_svg(src, poly_svg, colors=4, smooth=0.0, simplify_eps=1.5)
            r_bez = image_to_psd.vectorize_image_to_svg(src, bez_svg, colors=4, smooth=0.25, simplify_eps=1.5)

            self.assertTrue(r_poly["ok"] and r_bez["ok"])
            poly_ds = re.findall(r'<path d="([^"]+)"', poly_svg.read_text(encoding="utf-8"))
            bez_ds = re.findall(r'<path d="([^"]+)"', bez_svg.read_text(encoding="utf-8"))
            self.assertTrue(poly_ds and all("C" not in d and "L" in d for d in poly_ds))
            self.assertTrue(bez_ds and any("C" in d for d in bez_ds))

    def test_05_vectorize_invalid_params_and_missing_file(self) -> None:
        """测试 5：缺失源文件抛 FileNotFoundError，非法参数抛 ValueError。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_solid_bg_logo(root / "ok.png")
            out_svg = root / "out.svg"

            with self.assertRaises(FileNotFoundError):
                image_to_psd.vectorize_image_to_svg(root / "missing.png", out_svg)
            with self.assertRaises(ValueError):
                image_to_psd.vectorize_image_to_svg(src, out_svg, mode="photo")
            with self.assertRaises(ValueError):
                image_to_psd.vectorize_image_to_svg(src, out_svg, colors=1)
            with self.assertRaises(ValueError):
                image_to_psd.vectorize_image_to_svg(src, out_svg, colors=25)
            with self.assertRaises(ValueError):
                image_to_psd.vectorize_image_to_svg(src, out_svg, smooth=0.8)
            with self.assertRaises(ValueError):
                image_to_psd.vectorize_image_to_svg(src, out_svg, simplify_eps=-0.1)

    def test_06_vectorize_cli_subcommand_and_standalone_flag(self) -> None:
        """测试 6：CLI image_to_psd.py vectorize --json 与 --vectorize-out 端到端通过。"""
        cli = [sys.executable, str(SCRIPTS / "image_to_psd.py")]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_solid_bg_logo(root / "cli_logo.png")
            out_svg = root / "cli_vec.svg"

            p1 = subprocess.run(
                [*cli, "vectorize", str(src), "--out", str(out_svg), "--colors", "4", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            payload1 = json.loads(p1.stdout)
            self.assertTrue(payload1["ok"])
            self.assertGreaterEqual(payload1["ssim"], 0.85)
            self.assertTrue(out_svg.is_file())

            out_svg2 = root / "standalone_vec.svg"
            p2 = subprocess.run(
                [*cli, str(src), "--vectorize-out", str(out_svg2), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            payload2 = json.loads(p2.stdout)
            self.assertTrue(payload2["ok"])
            self.assertTrue(out_svg2.is_file())
            self.assertNotIn("psd", payload2)

    def test_07_mailer_box_dieline_svg_and_1to1_pdf(self) -> None:
        """测试 7：mailer-box（FEFCO 0427 飞机盒）5 图层、mm SVG 与 1:1 物理毫米 PDF。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mailer"
            res = mockup_engine.build_packaging_dieline(
                "mailer-box",
                out_dir,
                brand="青瓷工坊",
                product_name="电商飞机礼盒",
                barcode_data="690123456789",
                export_pdf=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["dieline_type"], "mailer-box")
            self.assertEqual(res["dimensions_mm"]["width_mm"], 180.0)
            self.assertEqual(res["dimensions_mm"]["depth_mm"], 120.0)
            self.assertEqual(res["dimensions_mm"]["height_mm"], 48.0)

            svg_text = Path(res["svg"]).read_text(encoding="utf-8")
            for layer_id in ("layer-artwork", "layer-bleed", "layer-crease", "layer-cut", "layer-dimensions"):
                self.assertIn(f'id="{layer_id}"', svg_text)
            self.assertLess(svg_text.index('id="layer-artwork"'), svg_text.index('id="layer-bleed"'))
            self.assertLess(svg_text.index('id="layer-bleed"'), svg_text.index('id="layer-cut"'))
            self.assertIn("rotate(180", svg_text)
            self.assertIn('data-lock-tabs="4"', svg_text)
            self.assertEqual(svg_text.count('data-role="ear-cut-slit"'), 4)
            self.assertIn('mm"', svg_text)
            self.assertIn("FEFCO 0427", svg_text)
            self.assertIn("6901234567892", svg_text)
            _assert_pdf_1to1_mm(self, Path(res["pdf"]), res["sheet_mm"])

    def test_08_pillow_box_dieline_svg_arcs_and_1to1_pdf(self) -> None:
        """测试 8：pillow-box（弧形枕头礼盒）5 图层、真实圆弧 A 命令、指抠缺口与 1:1 PDF。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "pillow"
            res = mockup_engine.build_packaging_dieline(
                "pillow-box",
                out_dir,
                brand="青瓷工坊",
                product_name="冷杉枕头礼盒",
                barcode_data="690123456789",
                export_pdf=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["dieline_type"], "pillow-box")
            self.assertEqual(res["dimensions_mm"]["width_mm"], 115.0)
            self.assertEqual(res["dimensions_mm"]["height_mm"], 155.0)

            svg_text = Path(res["svg"]).read_text(encoding="utf-8")
            for layer_id in ("layer-artwork", "layer-bleed", "layer-crease", "layer-cut", "layer-dimensions"):
                self.assertIn(f'id="{layer_id}"', svg_text)
            self.assertIn('id="pillow-bleed-clip"', svg_text)
            self.assertLess(svg_text.index('id="layer-artwork"'), svg_text.index('id="layer-bleed"'))
            self.assertLess(svg_text.index('id="layer-bleed"'), svg_text.index('id="layer-cut"'))
            self.assertIn("A8 8 0 0 0", svg_text)
            self.assertIn("6901234567892", svg_text)
            _assert_pdf_1to1_mm(self, Path(res["pdf"]), res["sheet_mm"])

    def test_09_trifold_brochure_dieline_98_99_100_and_1to1_pdf(self) -> None:
        """测试 9：trifold-brochure 标准包心折外页 98/99/100mm 面板宽、图层顺序与 1:1 物理毫米 PDF。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "trifold"
            res = mockup_engine.build_packaging_dieline(
                "trifold-brochure",
                out_dir,
                brand="青瓷工坊",
                product_name="品牌三折宣传册",
                barcode_data="690123456789",
                export_pdf=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["dieline_type"], "trifold-brochure")
            self.assertEqual(res["dimensions_mm"]["width_mm"], 297.0)
            self.assertEqual(res["dimensions_mm"]["height_mm"], 210.0)
            self.assertEqual(res["dimensions_mm"]["panel_widths_mm"], [98.0, 99.0, 100.0])

            svg_text = Path(res["svg"]).read_text(encoding="utf-8")
            for layer_id in ("layer-artwork", "layer-bleed", "layer-crease", "layer-cut", "layer-dimensions"):
                self.assertIn(f'id="{layer_id}"', svg_text)
            self.assertLess(svg_text.index('id="layer-artwork"'), svg_text.index('id="layer-bleed"'))
            self.assertLess(svg_text.index('id="layer-bleed"'), svg_text.index('id="layer-cut"'))
            self.assertIn("内折门 98mm (-2mm 防鼓包)", svg_text)
            self.assertIn("封底 99mm", svg_text)
            self.assertIn("封面 100mm", svg_text)
            self.assertIn("包心三折", svg_text)
            self.assertNotIn("压痕对折", svg_text)
            self.assertIn("总宽 297mm", svg_text)
            self.assertIn("总高 210mm", svg_text)
            _assert_pdf_1to1_mm(self, Path(res["pdf"]), res["sheet_mm"])

    def test_10_dieline_cli_end_to_end_new_types(self) -> None:
        """测试 10：CLI mockup_engine.py dieline --type mailer-box|pillow-box|trifold-brochure --json。"""
        cli = [sys.executable, str(SCRIPTS / "mockup_engine.py")]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for dtype in ("mailer-box", "pillow-box", "trifold-brochure"):
                out_dir = root / dtype
                proc = subprocess.run(
                    [*cli, "dieline", "--type", dtype, "--out-dir", str(out_dir), "--no-pdf", "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                data = json.loads(proc.stdout)
                self.assertTrue(data["ok"])
                self.assertEqual(data["dieline_type"], dtype)
                self.assertTrue(Path(data["svg"]).is_file())


def _make_card_pdf(
    path: Path,
    *,
    width_mm: float = 90.0,
    height_mm: float = 54.0,
    accent_rgb: tuple[float, float, float] = (0.78, 0.22, 0.18),
    label: str = "FRONT",
    left_stripe: bool = True,
) -> Path:
    """用 PyMuPDF 创建指定毫米尺寸的商业名片测试 PDF。"""
    pymupdf = import_pymupdf()
    pt_per_mm = 72.0 / 25.4
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=width_mm * pt_per_mm, height=height_mm * pt_per_mm)
        shape = page.new_shape()
        shape.draw_rect(page.rect)
        shape.finish(color=(0.82, 0.80, 0.76), fill=(0.97, 0.96, 0.93), width=0.5)
        stripe_w = 18.0 * pt_per_mm
        if left_stripe:
            stripe_rect = pymupdf.Rect(0, 0, stripe_w, height_mm * pt_per_mm)
        else:
            stripe_rect = pymupdf.Rect(
                (width_mm - 18.0) * pt_per_mm, 0, width_mm * pt_per_mm, height_mm * pt_per_mm
            )
        shape.draw_rect(stripe_rect)
        shape.finish(color=accent_rgb, fill=accent_rgb, width=0.0)
        shape.commit()
        page.insert_text(
            pymupdf.Point(24.0 * pt_per_mm, 28.0 * pt_per_mm),
            label,
            fontsize=11,
            fontname="helv",
            color=(0.12, 0.12, 0.14),
        )
        doc.save(str(path))
    finally:
        doc.close()
    return path


def _make_cmyk_quadrant_image(path: Path, size: int = 320) -> Path:
    """构造含纯青/纯品红/纯黄/极重四色黑四象限的测试图。"""
    half = size // 2
    img = Image.new("RGB", (size, size), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    # 左上纯青、右上纯品红、左下纯黄、右下极重四色黑 (0,0,0) 与 (20,20,20)
    draw.rectangle((0, 0, half - 1, half - 1), fill=(0, 255, 255))
    draw.rectangle((half, 0, size - 1, half - 1), fill=(255, 0, 255))
    draw.rectangle((0, half, half - 1, size - 1), fill=(255, 255, 0))
    draw.rectangle((half, half, size - 1, half + half // 2 - 1), fill=(0, 0, 0))
    draw.rectangle((half, half + half // 2, size - 1, size - 1), fill=(20, 20, 20))
    img.save(path, format="PNG")
    return path


def _make_minimal_poster_html(path: Path) -> Path:
    html = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
[data-yf-poster] {
  background: #F4EFE6;
  color: #1A1A1A;
  padding: 24px;
  font-family: sans-serif;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
</style>
</head>
<body>
<div data-yf-poster>
  <h1 data-yf-edit="title" style="margin:0;font-size:26px;">青瓷春季器物展</h1>
  <div style="display:flex;gap:12px;">
    <div style="width:60px;height:40px;background:#00A0E9;"></div>
    <div style="width:60px;height:40px;background:#E4007F;"></div>
    <div style="width:60px;height:40px;background:#000000;"></div>
  </div>
  <p data-yf-edit="subtitle" style="margin:0;font-size:13px;">杭城手作器皿与印前校样</p>
</div>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")
    return path


class V5170ImposeAndCmykSeparationTests(unittest.TestCase):
    def test_11_impose_sra3_single_sided_business_card(self) -> None:
        """测试 11：90×54mm 名片 SRA3 单面拼版，验证 1 页、nup>=16、页尺寸误差 < 1.5mm。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            front = _make_card_pdf(root / "card_front.pdf", label="CARD-FRONT")
            out_pdf = root / "sra3_front.pdf"
            res = poster.impose_pdf_nup(front, out_pdf, sheet="SRA3")

            self.assertTrue(res["ok"])
            self.assertEqual(res["sheet"], "SRA3")
            self.assertEqual(res["page_count"], 1)
            self.assertFalse(res["duplex"])
            self.assertEqual(res["trim_mm"], [84.0, 48.0])
            self.assertGreaterEqual(res["nup"], 16)
            self.assertEqual(res["nup"], res["cols"] * res["rows"])
            self.assertTrue(out_pdf.is_file())
            _assert_pdf_1to1_mm(self, out_pdf, res["sheet_mm"])

            pymupdf = import_pymupdf()
            doc = pymupdf.open(str(out_pdf))
            try:
                page_txt = doc[0].get_text()
                self.assertIn("SRA3", page_txt)
                self.assertIn("Item(w/bleed)", page_txt)
                self.assertIn("Trim 84.0x48.0mm", page_txt)
                self.assertIn("FRONT (Page 1/1)", page_txt)
            finally:
                doc.close()

    def test_12_impose_sra3_duplex_mirrored_alignment(self) -> None:
        """测试 12：SRA3 双面镜像套印（含多页 3 正 3 反按序填充与背面水平列镜像验证）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pymupdf = import_pymupdf()
            pt_per_mm = 72.0 / 25.4
            front_multi = root / "front_3p.pdf"
            back_multi = root / "back_3p.pdf"
            fdoc = pymupdf.open()
            bdoc = pymupdf.open()
            try:
                for idx in range(1, 4):
                    fp = fdoc.new_page(width=96.0 * pt_per_mm, height=60.0 * pt_per_mm)
                    fp.insert_text(
                        pymupdf.Point(20.0 * pt_per_mm, 30.0 * pt_per_mm),
                        f"F-CARD-0{idx}",
                        fontsize=12,
                        fontname="helv",
                        color=(0.1, 0.1, 0.1),
                    )
                    bp = bdoc.new_page(width=96.0 * pt_per_mm, height=60.0 * pt_per_mm)
                    bp.insert_text(
                        pymupdf.Point(20.0 * pt_per_mm, 30.0 * pt_per_mm),
                        f"B-CARD-0{idx}",
                        fontsize=12,
                        fontname="helv",
                        color=(0.1, 0.3, 0.6),
                    )
                fdoc.save(str(front_multi))
                bdoc.save(str(back_multi))
            finally:
                fdoc.close()
                bdoc.close()

            out_pdf = root / "sra3_duplex.pdf"
            res = poster.impose_pdf_nup(
                front_multi, out_pdf, sheet="SRA3", bleed_mm=3.0, duplex_back_pdf=back_multi
            )

            self.assertTrue(res["ok"])
            self.assertTrue(res["duplex"])
            self.assertEqual(res["page_count"], 2)
            self.assertEqual(res["item_mm"], [96.0, 60.0])
            self.assertEqual(res["trim_mm"], [90.0, 54.0])
            self.assertGreaterEqual(res["nup"], 12)

            doc = pymupdf.open(str(out_pdf))
            try:
                self.assertEqual(doc.page_count, 2)
                for idx in (0, 1):
                    w_mm = doc[idx].rect.width * 25.4 / 72.0
                    h_mm = doc[idx].rect.height * 25.4 / 72.0
                    self.assertLess(abs(w_mm - res["sheet_mm"][0]), 1.5)
                    self.assertLess(abs(h_mm - res["sheet_mm"][1]), 1.5)
                p0_text = doc[0].get_text()
                p1_text = doc[1].get_text()
                self.assertIn("FRONT (Page 1/2)", p0_text)
                self.assertIn("BACK MIRRORED (Page 2/2)", p1_text)
                self.assertIn("Item(w/bleed) 96.0x60.0mm | Trim 90.0x54.0mm | Bleed 3.0mm", p0_text)

                # 验证第 0 行正面左到右 F-CARD-01 < F-CARD-02 < F-CARD-03，背面水平镜像 B-CARD-01 > B-CARD-02 > B-CARD-03
                f1_xs = sorted(r.x0 for r in doc[0].search_for("F-CARD-01") if r.y0 < 220)
                f2_xs = sorted(r.x0 for r in doc[0].search_for("F-CARD-02") if r.y0 < 220)
                f3_xs = sorted(r.x0 for r in doc[0].search_for("F-CARD-03") if r.y0 < 220)
                b1_xs = sorted(r.x0 for r in doc[1].search_for("B-CARD-01") if r.y0 < 220)
                b2_xs = sorted(r.x0 for r in doc[1].search_for("B-CARD-02") if r.y0 < 220)
                b3_xs = sorted(r.x0 for r in doc[1].search_for("B-CARD-03") if r.y0 < 220)
                self.assertTrue(f1_xs and f2_xs and f3_xs and b1_xs and b2_xs and b3_xs)
                self.assertLess(f1_xs[0], f2_xs[0])
                self.assertLess(f2_xs[0], f3_xs[0])
                self.assertGreater(b1_xs[-1], b2_xs[0])
                self.assertGreater(b2_xs[0], b3_xs[0])

                pix0 = doc[0].get_pixmap(dpi=72)
                pix1 = doc[1].get_pixmap(dpi=72)
                arr0 = np.frombuffer(pix0.samples, dtype=np.uint8).reshape(pix0.height, pix0.width, pix0.n)
                arr1 = np.frombuffer(pix1.samples, dtype=np.uint8).reshape(pix1.height, pix1.width, pix1.n)
                self.assertGreater(float(np.abs(arr0.astype(np.int16) - arr1.astype(np.int16)).mean()), 0.1)
            finally:
                doc.close()

    def test_13_impose_a4_a3_and_invalid_inputs(self) -> None:
        """测试 13：A4/A3 规格拼版及超大尺寸、非法参数与缺失文件异常校验。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            card = _make_card_pdf(root / "card.pdf")
            res_a4 = poster.impose_pdf_nup(card, root / "a4.pdf", sheet="A4")
            res_a3 = poster.impose_pdf_nup(card, root / "a3.pdf", sheet="A3")
            self.assertGreaterEqual(res_a4["nup"], 4)
            self.assertGreater(res_a3["nup"], res_a4["nup"])

            oversized = _make_card_pdf(root / "huge.pdf", width_mm=350.0, height_mm=500.0)
            with self.assertRaises(ValueError):
                poster.impose_pdf_nup(oversized, root / "fail.pdf", sheet="A4")
            with self.assertRaises(ValueError):
                poster.impose_pdf_nup(card, root / "fail2.pdf", sheet="B5")
            with self.assertRaises(ValueError):
                poster.impose_pdf_nup(card, root / "fail3.pdf", orientation="diagonal")
            with self.assertRaises(ValueError):
                poster.impose_pdf_nup(card, root / "fail4.pdf", margin_mm=2.0)
            with self.assertRaises(FileNotFoundError):
                poster.impose_pdf_nup(root / "missing.pdf", root / "fail5.pdf")
            with self.assertRaises(FileNotFoundError):
                poster.impose_pdf_nup(card, root / "fail6.pdf", duplex_back_pdf=root / "missing_back.pdf")

    def test_14_impose_cli_subcommand_json(self) -> None:
        """测试 14：CLI poster.py impose --json 单双面端到端验收。"""
        cli = [sys.executable, str(SCRIPTS / "poster.py")]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            front = _make_card_pdf(root / "f.pdf")
            back = _make_card_pdf(root / "b.pdf", accent_rgb=(0.12, 0.45, 0.65))
            out_pdf = root / "cli_impose.pdf"

            proc = subprocess.run(
                [
                    *cli,
                    "impose",
                    str(front),
                    "--out",
                    str(out_pdf),
                    "--sheet",
                    "SRA3",
                    "--duplex-back",
                    str(back),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["sheet"], "SRA3")
            self.assertEqual(payload["page_count"], 2)
            self.assertTrue(payload["duplex"])
            self.assertGreaterEqual(payload["nup"], 16)
            self.assertTrue(out_pdf.is_file())

    def test_15_cmyk_separation_proof_channel_accuracy(self) -> None:
        """测试 15：纯青/品红/黄/四色黑测试图分色准确性、校样图导出与诚实声明校验。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_cmyk_quadrant_image(root / "quad.png", size=320)
            out_png = root / "proof.png"

            # 直接验证 GCR 四通道在纯色象限上的分离准确性
            arr = np.asarray(Image.open(src).convert("RGB"), dtype=np.float32) / 255.0
            c, m, y, k, tac = poster._compute_gcr_cmyk(arr, gcr_strength=0.75)
            # 左上纯青：C 高，M/Y/K 为 0
            self.assertGreater(float(c[40, 40]), 0.95)
            self.assertLess(float(m[40, 40]), 0.02)
            self.assertLess(float(y[40, 40]), 0.02)
            self.assertLess(float(k[40, 40]), 0.02)
            # 右上纯品红：M 高，C/Y/K 为 0
            self.assertGreater(float(m[40, 240]), 0.95)
            self.assertLess(float(c[40, 240]), 0.02)
            self.assertLess(float(y[40, 240]), 0.02)
            # 左下纯黄：Y 高，C/M/K 为 0
            self.assertGreater(float(y[240, 40]), 0.95)
            self.assertLess(float(c[240, 40]), 0.02)
            self.assertLess(float(m[240, 40]), 0.02)
            # 右下极重四色黑：K 高且 TAC 超过 300%
            self.assertGreater(float(k[200, 240]), 0.90)
            self.assertGreater(float(tac[200, 240]), 300.0)

            res = poster.render_cmyk_separation_proof(src, out_png, max_tac_pct=300.0, gcr_strength=0.75)
            self.assertTrue(res["ok"])
            self.assertTrue(out_png.is_file())
            self.assertFalse(res["passed"])
            self.assertGreater(res["max_tac_pct_actual"], 300.0)
            self.assertGreater(res["over_limit_ratio"], 0.1)
            self.assertEqual(set(res["mean_ink_pct"].keys()), {"C", "M", "Y", "K"})
            self.assertEqual(set(res["max_ink_pct"].keys()), {"C", "M", "Y", "K"})
            self.assertIn("ICC Profile", res["note"])
            self.assertIn("RIP", res["note"])

            with Image.open(out_png) as proof_img:
                self.assertEqual(list(proof_img.size), res["size"])

    def test_16_cmyk_separation_cli_subcommand_and_html_e2e(self) -> None:
        """测试 16：CLI poster.py separate-cmyk --json、直出图片 --separate-cmyk 与 HTML 端到端。"""
        cli = [sys.executable, str(SCRIPTS / "poster.py")]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = _make_cmyk_quadrant_image(root / "quad_cli.png", size=240)
            out_png = root / "sep_cli.png"

            p1 = subprocess.run(
                [*cli, "separate-cmyk", str(src), "--out", str(out_png), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            d1 = json.loads(p1.stdout)
            self.assertTrue(d1["ok"])
            self.assertTrue(out_png.is_file())

            # 图片直接传 --separate-cmyk
            img_out_dir = root / "img_dist"
            p2 = subprocess.run(
                [*cli, str(src), "--separate-cmyk", "--out-dir", str(img_out_dir), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            d2 = json.loads(p2.stdout)
            self.assertTrue(d2["ok"])
            self.assertTrue((img_out_dir / "quad_cli-cmyk-proof.png").is_file())
            self.assertTrue(d2["cmyk_proof"]["ok"])

            # HTML 海报 --formats png --separate-cmyk 端到端
            html_file = _make_minimal_poster_html(root / "sample.html")
            html_out_dir = root / "html_dist"
            p3 = subprocess.run(
                [
                    *cli,
                    str(html_file),
                    "--size",
                    "400x300",
                    "--formats",
                    "png",
                    "--separate-cmyk",
                    "--out-dir",
                    str(html_out_dir),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr)
            d3 = json.loads(p3.stdout)
            self.assertTrue(d3["ok"])
            expected_proof = html_out_dir / "poster-400x300-cmyk-proof.png"
            self.assertTrue(expected_proof.is_file())
            self.assertIn(str(expected_proof), d3["outputs"])
            self.assertTrue(d3["renders"][0]["cmyk_proof"]["ok"])


if __name__ == "__main__":
    unittest.main()
