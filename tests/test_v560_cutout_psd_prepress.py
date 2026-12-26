"""yf-design v5.6.0 模块二验收测试：PyMatting 去色溢 + 实景物理阴影合成 + 真 lsct 分组 PSD + 3mm 印前出血裁切线。"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw
from psd_tools import PSDImage

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf
import image_to_psd
import poster
import psd_export


def _make_terracotta_on_greenscreen(size: tuple[int, int] = (200, 220)) -> tuple[Image.Image, Image.Image, Image.Image]:
    """构造高饱和绿幕 (#18D848) 上的暖陶瓶与羽化半透明边带测试图。"""
    import cv2

    w, h = size
    fg_color = np.array([188.0, 92.0, 56.0], dtype=np.float32)
    bg_color = np.array([24.0, 216.0, 72.0], dtype=np.float32)

    hard = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(hard)
    draw.rounded_rectangle((56, 62, 144, 184), radius=24, fill=255)
    draw.rectangle((82, 36, 118, 66), fill=255)

    hard_arr = np.asarray(hard, dtype=np.float32) / 255.0
    alpha_f = cv2.GaussianBlur(hard_arr, (11, 11), 2.2)
    alpha_u8 = np.clip(np.rint(alpha_f * 255.0), 0, 255).astype(np.uint8)
    a = alpha_u8.astype(np.float32) / 255.0

    fg_img = np.broadcast_to(fg_color, (h, w, 3)).copy()
    bg_img = np.broadcast_to(bg_color, (h, w, 3)).copy()
    comp = a[..., None] * fg_img + (1.0 - a[..., None]) * bg_img
    composite_rgb = Image.fromarray(np.clip(np.rint(comp), 0, 255).astype(np.uint8), mode="RGB")
    alpha_img = Image.fromarray(alpha_u8, mode="L")
    clean_fg_rgb = Image.fromarray(fg_img.astype(np.uint8), mode="RGB")
    return composite_rgb, alpha_img, clean_fg_rgb


def _make_studio_bottle(size: tuple[int, int] = (220, 260)) -> Image.Image:
    """构造高对比暖米底上的深青陶瓷瓶用于 CLI 抠图与实景合成测试。"""
    img = Image.new("RGB", size, (242, 236, 224))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((62, 86, 158, 216), radius=20, fill=(24, 92, 84))
    draw.rectangle((90, 56, 130, 90), fill=(24, 92, 84))
    draw.rounded_rectangle((86, 38, 134, 60), radius=6, fill=(178, 78, 42))
    return img


class V560CutoutPsdPrepressTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. PyMatting 多尺度前景去色溢显著降低半透明边带绿色溢色且核心区 0 失真
    def test_foreground_decontamination_reduces_bg_color_spill(self) -> None:
        src_rgb, alpha, _ = _make_terracotta_on_greenscreen()
        raw_rgba = src_rgb.convert("RGBA")
        raw_rgba.putalpha(alpha)

        clean_rgba = image_to_psd.decontaminate_foreground(src_rgb, alpha)
        self.assertEqual(clean_rgba.mode, "RGBA")
        self.assertEqual(clean_rgba.size, src_rgb.size)

        paper = Image.new("RGBA", src_rgb.size, (248, 244, 236, 255))
        before_on_paper = np.asarray(Image.alpha_composite(paper, raw_rgba).convert("RGB"), dtype=np.float32)
        after_on_paper = np.asarray(Image.alpha_composite(paper, clean_rgba).convert("RGB"), dtype=np.float32)

        a_arr = np.asarray(alpha, dtype=np.float32) / 255.0
        edge_band = (a_arr > 0.15) & (a_arr < 0.85)
        self.assertGreater(int(edge_band.sum()), 100)

        # 绿幕溢色指标：绿色通道相对红蓝均值的正向突出量
        def green_excess(arr: np.ndarray) -> float:
            band_px = arr[edge_band]
            excess = np.maximum(0.0, band_px[:, 1] - 0.5 * (band_px[:, 0] + band_px[:, 2]))
            return float(excess.mean())

        spill_before = green_excess(before_on_paper)
        spill_after = green_excess(after_on_paper)
        self.assertGreater(spill_before, 8.0)
        self.assertLess(spill_after, spill_before * 0.35)

        # 核心不透明区 (alpha >= 0.98) 严格 0 失真
        core = a_arr >= 0.98
        self.assertGreater(int(core.sum()), 500)
        orig_arr = np.asarray(src_rgb, dtype=np.uint8)
        clean_rgb_arr = np.asarray(clean_rgba.convert("RGB"), dtype=np.uint8)
        self.assertEqual(int(np.abs(orig_arr[core].astype(int) - clean_rgb_arr[core].astype(int)).max()), 0)

    # 2. 实景物理接触阴影 + 环境投影合成验证
    def test_composite_subject_on_scene_adds_contact_and_ambient_shadows(self) -> None:
        subj = Image.new("RGBA", (120, 180), (0, 0, 0, 0))
        draw = ImageDraw.Draw(subj)
        draw.rounded_rectangle((16, 20, 104, 168), radius=16, fill=(176, 86, 54, 255))

        bg_color = (244, 239, 230)
        scene = Image.new("RGBA", (320, 360), (*bg_color, 255))
        out = image_to_psd.composite_subject_on_scene(
            subj,
            scene,
            contact_shadow=True,
            ambient_shadow=True,
            light_wrap=0.16,
            shadow_opacity=0.38,
        )
        self.assertEqual(out.mode, "RGBA")
        self.assertEqual(out.size, scene.size)

        out_arr = np.asarray(out.convert("RGB"), dtype=np.float32)
        bg_luma = float(np.mean(bg_color))
        # 主体底缘在 bg_h * 0.84 ≈ 302 附近，检查其正下方接地阴影带 (y=303..312, 居中)
        y_bottom = int(round(360 * 0.84))
        shadow_strip = out_arr[y_bottom + 1 : y_bottom + 10, 125:195]
        shadow_luma = float(shadow_strip.mean())
        self.assertLess(shadow_luma, bg_luma - 12.0)
        # 阴影绝非死黑 #000000
        self.assertGreater(float(shadow_strip.min()), 10.0)
        # 远离主体的左上角纯背景保持干净
        corner_luma = float(out_arr[4:20, 4:20].mean())
        self.assertAlmostEqual(corner_luma, bg_luma, delta=1.5)

    # 3. build_grouped_psd 产出真实 lsct 分组文件夹并经 PSDImage 回读验证
    def test_grouped_psd_creates_lsct_folders_verified_by_readback(self) -> None:
        canvas_size = (200, 160)
        entries = [
            {"name": "原图备份", "pixels": Image.new("RGB", canvas_size, (240, 235, 225)), "visible": False, "trim": False},
            {"name": "背景底纹", "pixels": Image.new("RGB", canvas_size, (245, 240, 232)), "trim": False},
            {"name": "主视觉瓶身", "pixels": Image.new("RGBA", (60, 80), (24, 92, 84, 255)), "origin": (70, 40)},
            {"name": "品牌Logo", "pixels": Image.new("RGBA", (32, 32), (188, 72, 48, 255)), "origin": (150, 110)},
            {"name": "主标题文案", "pixels": Image.new("RGBA", (100, 24), (24, 24, 24, 255)), "origin": (20, 16)},
        ]
        raw = psd_export.build_grouped_psd(canvas_size, entries)
        reopened = PSDImage.open(BytesIO(raw))
        self.assertEqual(reopened.size, canvas_size)

        top_groups = [layer for layer in reopened if layer.kind == "group"]
        group_names = [g.name for g in top_groups]
        self.assertEqual(
            group_names,
            ["原图备份", "背景与底纹", "主体与视觉", "品牌与二维码", "文案与标题"],
        )
        child_map = {g.name: [c.name for c in g] for g in top_groups}
        self.assertEqual(child_map["背景与底纹"], ["背景底纹"])
        self.assertEqual(child_map["主体与视觉"], ["主视觉瓶身"])
        self.assertEqual(child_map["品牌与二维码"], ["品牌Logo"])
        self.assertEqual(child_map["文案与标题"], ["主标题文案"])

        composed = reopened.composite(force=True)
        self.assertIsNotNone(composed)
        self.assertEqual(composed.size, canvas_size)

    # 4. poster.render(..., psd_grouped=True) 产出分组 PSD，默认 psd_grouped=False 保持平铺兼容
    def test_export_layers_grouped_true_vs_flat_default(self) -> None:
        src = self.root / "grouped_poster.html"
        src.write_text(
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            "<style>"
            "main{background:#F5F0E6;position:relative}"
            "h1{position:absolute;left:18px;top:16px;margin:0;color:#1C1917;font:28px sans-serif}"
            ".hero{position:absolute;left:90px;top:72px;width:90px;height:80px;background:#1F5A52}"
            ".brand{position:absolute;right:16px;bottom:16px;width:36px;height:24px;background:#B84A2C}"
            "</style></head><body><main data-yf-poster>"
            '<div class="hero" data-yf-layer="主视觉"></div>'
            '<div class="brand" data-yf-layer="品牌徽标"></div>'
            '<h1 data-yf-edit="标题" data-yf-layer="主标题">春季器物展</h1>'
            "</main></body></html>",
            encoding="utf-8",
        )
        size = poster.parse_size("280x210")
        html = poster.build_html(src, size)

        flat_out = poster.render(html, size, ("psd",))
        flat_psd = PSDImage.open(BytesIO(flat_out["psd"]))
        self.assertTrue(all(layer.kind != "group" for layer in flat_psd))
        self.assertEqual([layer.name for layer in flat_psd], ["背景", "主视觉", "品牌徽标", "主标题"])

        grouped_out = poster.render(html, size, ("psd",), psd_grouped=True)
        grouped_psd = PSDImage.open(BytesIO(grouped_out["psd"]))
        self.assertTrue(all(layer.kind == "group" for layer in grouped_psd))
        self.assertEqual(
            [g.name for g in grouped_psd],
            ["背景与底纹", "主体与视觉", "品牌与二维码", "文案与标题"],
        )

    # 5. apply_print_prepress 3mm 出血 + 裁切线 + 5 枚色标 + 1 页 PDF
    def test_print_prepress_bleed_and_crop_marks_png_and_pdf(self) -> None:
        w, h = 240, 300
        art = Image.new("RGB", (w, h), (36, 98, 90))
        ImageDraw.Draw(art).rectangle((30, 30, w - 30, h - 30), fill=(214, 168, 96))
        buf = BytesIO()
        art.save(buf, format="PNG")

        swatches = ("#24625A", "#D6A860", "#B84A2C", "#1C1917", "#F5F0E6")
        res = poster.apply_print_prepress(
            buf.getvalue(),
            bleed_mm=3.0,
            dpi=300,
            crop_marks=True,
            swatches=swatches,
            label="A4-POSTER",
        )
        bleed_px = res["bleed_px"]
        slug_px = res["slug_px"]
        self.assertEqual(bleed_px, 35)
        self.assertEqual(slug_px, 118)
        expected_total = [w + 2 * (bleed_px + slug_px), h + 2 * (bleed_px + slug_px)]
        self.assertEqual(res["total_size"], expected_total)

        with Image.open(BytesIO(res["png"])) as out_im:
            self.assertEqual(list(out_im.size), expected_total)
            arr = np.asarray(out_im.convert("RGB"), dtype=np.uint8)

        # 出血带像素由边缘延展填充（应接近外框色 (36, 98, 90)，绝无纯白断层）
        bleed_sample = arr[slug_px + 5, slug_px + bleed_px + w // 2]
        self.assertLess(int(np.abs(bleed_sample.astype(int) - np.array([36, 98, 90])).max()), 5)

        # 留白区存在深色裁切线（左上水平裁切线位于 y = slug_px + bleed_px）
        ty0 = slug_px + bleed_px
        crop_line_strip = arr[ty0 - 1 : ty0 + 2, 12 : slug_px - 8]
        self.assertLess(int(crop_line_strip.min()), 40)

        # 底边留白区存在彩色品牌色标块（非白且非灰）
        bottom_slug = arr[total_h - slug_px :, :] if (total_h := expected_total[1]) else arr
        chroma = bottom_slug.max(axis=-1).astype(int) - bottom_slug.min(axis=-1).astype(int)
        self.assertGreater(int((chroma > 40).sum()), 200)

        # PDF 为精确单页
        pymupdf = import_pymupdf()
        doc = pymupdf.open(stream=res["pdf"], filetype="pdf")
        try:
            self.assertEqual(doc.page_count, 1)
        finally:
            doc.close()

    # 6. poster.py CLI 子进程实测 --psd-grouped --bleed-mm 3 --crop-marks
    def test_poster_cli_bleed_crop_marks_and_grouped_psd(self) -> None:
        src = self.root / "cli_prepress.html"
        src.write_text(
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            "<style>"
            "main{background:#182B25;position:relative}"
            "h1{position:absolute;left:20px;top:20px;margin:0;color:#FAF6EE;font:26px sans-serif}"
            ".card{position:absolute;left:60px;top:80px;width:140px;height:90px;background:#C26D44}"
            "</style></head><body><main data-yf-poster>"
            '<div class="card" data-yf-layer="主视觉"></div>'
            '<h1 data-yf-edit="标题" data-yf-layer="标题文案">冬日茶叙</h1>'
            "</main></body></html>",
            encoding="utf-8",
        )
        out_dir = self.root / "dist"
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "poster.py"),
                str(src),
                "--size",
                "260x200",
                "--formats",
                "png,psd",
                "--psd-grouped",
                "--bleed-mm",
                "3",
                "--crop-marks",
                "--out-dir",
                str(out_dir),
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])

        psd_path = out_dir / "poster-260x200.psd"
        pre_png = out_dir / "poster-260x200-prepress.png"
        pre_pdf = out_dir / "poster-260x200-prepress.pdf"
        self.assertTrue(psd_path.is_file())
        self.assertTrue(pre_png.is_file())
        self.assertTrue(pre_pdf.is_file())

        psd = PSDImage.open(psd_path)
        self.assertTrue(any(layer.kind == "group" for layer in psd))
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(pre_pdf))
        try:
            self.assertEqual(doc.page_count, 1)
        finally:
            doc.close()

    # 7. image_to_psd.py CLI 子进程实测 --decontaminate --composite-bg --out-composite --json
    def test_image_to_psd_cli_composite_and_decontaminate_json(self) -> None:
        src = self.root / "ceramic.png"
        _make_studio_bottle().save(src)
        out_psd = self.root / "out" / "ceramic.psd"
        out_comp = self.root / "out" / "ceramic-scene.png"

        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "image_to_psd.py"),
                str(src),
                "--out",
                str(out_psd),
                "--engine",
                "grabcut",
                "--editable-masks",
                "--decontaminate",
                "--composite-bg",
                "#F4EFE6",
                "--out-composite",
                str(out_comp),
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertTrue(out_psd.is_file())
        self.assertTrue(out_comp.is_file())
        self.assertEqual(Path(data["composite_out"]).resolve(), out_comp.resolve())

        psd = PSDImage.open(out_psd)
        self.assertTrue(psd[-1].has_mask())
        with Image.open(out_comp) as comp_im:
            self.assertEqual(comp_im.mode, "RGBA")
            self.assertGreaterEqual(comp_im.width, 220)

    # 8. classify_layer_group 中英文语义分组路由测试
    def test_classify_layer_group_chinese_and_english_names(self) -> None:
        cases = (
            ("原图备份", "原图备份"),
            ("Original_Backup", "原图备份"),
            ("背景（修补）", "背景与底纹"),
            ("grid_texture_bg", "背景与底纹"),
            ("drop-shadow", "背景与底纹"),
            ("品牌Logo", "品牌与二维码"),
            ("QR_Badge", "品牌与二维码"),
            ("印章徽标", "品牌与二维码"),
            ("主标题", "文案与标题"),
            ("Hero Subtitle", "文案与标题"),
            ("CTA_Button_Copy", "文案与标题"),
            ("footer-meta", "文案与标题"),
            ("主视觉商品", "主体与视觉"),
            ("hero_chart_figure", "主体与视觉"),
            ("未命名自定义层", "主体与视觉"),
        )
        for layer_name, expected_group in cases:
            with self.subTest(layer_name=layer_name):
                self.assertEqual(psd_export.classify_layer_group(layer_name), expected_group)


if __name__ == "__main__":
    unittest.main()
