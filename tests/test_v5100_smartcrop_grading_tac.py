"""yf-design v5.10.0 M1 验收测试：智能显著性构图裁切 + 商业工作室调色 + 印前总墨量（TAC）热力检查。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import image_to_psd
import poster


def _make_offcenter_product_scene() -> tuple[Image.Image, tuple[int, int, int, int]]:
    """构造 1200×600 浅暖纸底，右侧放置高对比赤陶+青瓷产品主体并返回其包围盒。"""
    w, h = 1200, 600
    img = Image.new("RGB", (w, h), (244, 239, 230))
    draw = ImageDraw.Draw(img)
    # 主体位于右侧 [820..1020, 150..450]，质心约 (920, 300)
    subj_box = (820, 150, 1020, 450)
    draw.rounded_rectangle((830, 210, 1010, 445), radius=28, fill=(26, 94, 86))
    draw.rectangle((885, 165, 955, 220), fill=(26, 94, 86))
    draw.rounded_rectangle((878, 150, 962, 178), radius=8, fill=(186, 74, 39))
    draw.rounded_rectangle((855, 265, 985, 365), radius=10, fill=(238, 226, 206))
    draw.rectangle((872, 295, 968, 315), fill=(186, 74, 39))
    draw.rectangle((872, 330, 948, 344), fill=(32, 38, 42))
    return img, subj_box


def _make_dim_flat_photo(size: tuple[int, int] = (240, 200)) -> Image.Image:
    """构造偏暗发灰、低对比的模拟手机实拍图。"""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # 灰暗背景 ~72–94，中间放低反差偏暗产品 ~46–108
    r = 74.0 + 14.0 * (xx / max(1, w - 1))
    g = 78.0 + 12.0 * (yy / max(1, h - 1))
    b = 84.0 + 10.0 * (xx / max(1, w - 1))
    arr = np.stack([r, g, b], axis=-1)
    mask = ((xx - w * 0.5) / 52.0) ** 2 + ((yy - h * 0.52) / 64.0) ** 2 <= 1.0
    arr[mask, 0] = 104.0 - 18.0 * (yy[mask] / h)
    arr[mask, 1] = 82.0 - 14.0 * (xx[mask] / w)
    arr[mask, 2] = 68.0
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")


def _make_sample_poster_html(dark_block: bool = False) -> str:
    """构造可通过 poster.py 渲染与检查的极简测试海报源稿。"""
    extra = (
        '<div style="width:120px;height:80px;background:#000000;margin-top:12px;"></div>'
        if dark_block
        else ""
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
[data-yf-poster] {{
  background: #F6F2EA;
  color: #1D1916;
  padding: 24px;
  font-family: sans-serif;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
</style>
</head>
<body>
<div data-yf-poster>
  <h1 data-yf-edit="title" style="margin:0;font-size:28px;">山林器物展</h1>
  <p data-yf-edit="subtitle" style="margin:8px 0 0;font-size:14px;">秋季手作器皿特辑</p>
  {extra}
</div>
</body>
</html>
"""


class V5100SmartCropGradingTacTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. smart_crop 偏置主体多宽高比裁切精度与防截断检验
    def test_smart_crop_offcenter_subject_multiple_aspects(self) -> None:
        scene, (sx0, sy0, sx1, sy1) = _make_offcenter_product_scene()
        cx = (sx0 + sx1) / 2.0
        cy = (sy0 + sy1) / 2.0

        targets = (
            (600, 600),   # 1:1
            (450, 600),   # 3:4
            (900, 383),   # 2.35:1
            (360, 640),   # 9:16
        )
        for tw, th in targets:
            with self.subTest(target=(tw, th)):
                res = image_to_psd.smart_crop(scene, tw, th)
                self.assertTrue(res["ok"])
                self.assertEqual(res["source_size"], [1200, 600])
                self.assertEqual(res["target_size"], [tw, th])
                self.assertEqual(res["image"].size, (tw, th))
                self.assertGreaterEqual(res["subject_coverage"], 0.80)

                x, y, cw, ch = res["crop_box"]
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + cw, 1200)
                self.assertLessEqual(y + ch, 600)
                # 主体质心完全落在裁切框内且不被边缘截断
                self.assertTrue(x < cx < x + cw, msg=f"cx={cx} not in [{x}, {x + cw}]")
                self.assertTrue(y < cy < y + ch, msg=f"cy={cy} not in [{y}, {y + ch}]")

    # 2. smart_crop out_path 落盘与独立 CLI 调用（不强制生成 PSD）
    def test_smart_crop_out_path_and_standalone_cli(self) -> None:
        scene, _ = _make_offcenter_product_scene()
        src_path = self.root / "offcenter.png"
        scene.save(src_path)

        api_out = self.root / "api" / "crop_1x1.png"
        res = image_to_psd.smart_crop(src_path, 600, 600, out_path=api_out)
        self.assertTrue(api_out.is_file())
        self.assertEqual(Path(res["out_path"]).resolve(), api_out.resolve())

        cli_out = self.root / "cli" / "crop_3x4.jpg"
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "image_to_psd.py"),
                str(src_path),
                "--smart-crop",
                "450x600",
                "--out-crop",
                str(cli_out),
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
        self.assertNotIn("psd", payload)
        self.assertIn("smart_crop", payload)
        self.assertNotIn("image", payload["smart_crop"])
        self.assertTrue(cli_out.is_file())
        with Image.open(cli_out) as im:
            self.assertEqual(im.size, (450, 600))

    # 3. grade_studio_photo 偏暗实拍图 studio-clean 亮度与对比度提升，5 套预设全部有效且互不雷同
    def test_grade_studio_photo_all_five_presets_distinct(self) -> None:
        dim_img = _make_dim_flat_photo()
        outputs: dict[str, np.ndarray] = {}

        for preset_name in image_to_psd.GRADE_PRESETS:
            res = image_to_psd.grade_studio_photo(
                dim_img,
                preset=preset_name,
                palette_name="warm-editorial",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["preset"], preset_name)
            self.assertEqual(res["image"].size, dim_img.size)
            arr = np.asarray(res["image"].convert("RGB"), dtype=np.float32)
            outputs[preset_name] = arr
            if preset_name == "studio-clean":
                self.assertGreater(res["after_luma_mean"], res["before_luma_mean"])
                self.assertGreater(res["after_luma_std"], res["before_luma_std"])

        self.assertEqual(len(outputs), 5)
        names = list(outputs.keys())
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                diff = float(np.abs(outputs[names[i]] - outputs[names[j]]).mean())
                self.assertGreater(diff, 2.0, msg=f"{names[i]} 与 {names[j]} 差异过小 ({diff:.2f})")

    # 4. grade_studio_photo 保留 RGBA Alpha 通道完整，且非法预设抛出 ValueError
    def test_grade_studio_photo_preserves_alpha_and_rejects_invalid_preset(self) -> None:
        base = _make_dim_flat_photo((120, 100)).convert("RGBA")
        alpha = Image.new("L", (120, 100), 0)
        draw = ImageDraw.Draw(alpha)
        draw.ellipse((20, 15, 100, 85), fill=255)
        draw.rectangle((50, 40, 70, 60), fill=128)
        base.putalpha(alpha)

        res = image_to_psd.grade_studio_photo(base, preset="duotone", palette_name="celadon-craft")
        self.assertEqual(res["image"].mode, "RGBA")
        out_alpha = np.asarray(res["image"].getchannel("A"), dtype=np.uint8)
        in_alpha = np.asarray(alpha, dtype=np.uint8)
        self.assertTrue(np.array_equal(out_alpha, in_alpha))

        with self.assertRaises(ValueError):
            image_to_psd.grade_studio_photo(base, preset="non-existent-preset")

    # 5. image_to_psd.py --grade duotone --palette celadon-craft --out-graded --json 独立 CLI 调用
    def test_grade_cli_standalone_duotone_json(self) -> None:
        src_path = self.root / "dim_photo.png"
        _make_dim_flat_photo().save(src_path)
        out_graded = self.root / "graded" / "celadon-duotone.png"

        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "image_to_psd.py"),
                str(src_path),
                "--grade",
                "duotone",
                "--palette",
                "celadon-craft",
                "--out-graded",
                str(out_graded),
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
        self.assertNotIn("psd", payload)
        self.assertIn("grade", payload)
        self.assertEqual(payload["grade"]["preset"], "duotone")
        self.assertEqual(payload["grade"]["palette"], "celadon-craft")
        self.assertNotIn("image", payload["grade"])
        self.assertTrue(out_graded.is_file())

    # 6. check_print_ink_coverage 物理边界检验与 ICC/RIP 诚实声明
    def test_check_print_ink_coverage_physical_boundaries(self) -> None:
        # 浅暖编辑纸底：安全通过且最大总墨量 < 120%
        warm_paper = Image.new("RGB", (160, 120), (246, 242, 234))
        light_res = poster.check_print_ink_coverage(warm_paper)
        self.assertTrue(light_res["ok"])
        self.assertLess(light_res["max_tac_pct"], 120.0)
        self.assertEqual(light_res["over_limit_pixels"], 0)
        self.assertIn("ICC", light_res["note"])
        self.assertIn("RIP", light_res["note"])

        # 正常深灰 #1C2026：<= 290% 安全通过
        deep_gray = Image.new("RGB", (100, 100), (0x1C, 0x20, 0x26))
        gray_res = poster.check_print_ink_coverage(deep_gray)
        self.assertTrue(gray_res["ok"])
        self.assertLessEqual(gray_res["max_tac_pct"], 290.0)

        # 含大块纯黑 #000000 图像：精准触发超墨告警
        heavy_black = Image.new("RGB", (200, 200), (246, 242, 234))
        draw = ImageDraw.Draw(heavy_black)
        draw.rectangle((40, 40, 160, 160), fill=(0, 0, 0))
        black_res = poster.check_print_ink_coverage(heavy_black)
        self.assertGreater(black_res["max_tac_pct"], 300.0)
        self.assertFalse(black_res["ok"])
        self.assertGreater(black_res["over_limit_ratio"], 0.1)
        self.assertIn("ICC", black_res["note"])
        self.assertIn("RIP", black_res["note"])
        self.assertEqual(set(black_res["channel_max_pct"].keys()), {"C", "M", "Y", "K"})

    # 7. check_print_ink_coverage 生成 heatmap_out 有效 PNG
    def test_check_print_ink_coverage_exports_heatmap_png(self) -> None:
        img = Image.new("RGB", (240, 180), (244, 239, 230))
        draw = ImageDraw.Draw(img)
        draw.rectangle((20, 20, 110, 150), fill=(26, 28, 32))
        draw.rectangle((130, 20, 220, 150), fill=(0, 0, 0))

        hm_path = self.root / "tac" / "heatmap.png"
        res = poster.check_print_ink_coverage(img, heatmap_out=hm_path)
        self.assertTrue(hm_path.is_file())
        self.assertGreater(hm_path.stat().st_size, 500)
        self.assertEqual(Path(res["heatmap"]).resolve(), hm_path.resolve())
        with Image.open(hm_path) as hm_im:
            self.assertEqual(hm_im.format, "PNG")
            self.assertEqual(hm_im.width, 240)
            self.assertGreater(hm_im.height, 180)

    # 8. poster.py --check-tac --json 端到端渲染并输出 tac 报告与 *-tac-heatmap.png
    def test_poster_cli_check_tac_json_and_heatmap(self) -> None:
        src_html = self.root / "poster_tac.html"
        src_html.write_text(_make_sample_poster_html(dark_block=False), encoding="utf-8")
        out_dir = self.root / "dist"

        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "poster.py"),
                str(src_html),
                "--size",
                "320x240",
                "--formats",
                "png",
                "--check-tac",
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
        self.assertEqual(len(payload["renders"]), 1)
        tac_info = payload["renders"][0]["tac"]
        self.assertTrue(tac_info["ok"])
        self.assertIn("max_tac_pct", tac_info)
        self.assertIn("mean_tac_pct", tac_info)
        self.assertIn("over_limit_ratio", tac_info)
        self.assertIn("ICC", tac_info["note"])
        hm_path = out_dir / "poster-320x240-tac-heatmap.png"
        self.assertTrue(hm_path.is_file())
        self.assertEqual(Path(tac_info["heatmap"]).resolve(), hm_path.resolve())

    # 9. 核心公共 API 与导出常量回归契约检查
    def test_public_api_exports_and_backward_compatibility(self) -> None:
        for fn_name in (
            "convert_image",
            "grabcut_subject_mask",
            "decontaminate_foreground",
            "extract_subject_rgba",
            "composite_subject_on_scene",
            "smart_crop",
            "grade_studio_photo",
        ):
            self.assertTrue(callable(getattr(image_to_psd, fn_name, None)), msg=f"缺少公开函数 {fn_name}")
        self.assertEqual(
            image_to_psd.GRADE_PRESETS,
            ("studio-clean", "editorial-film", "warm-matte", "duotone", "risograph"),
        )
        self.assertTrue(callable(getattr(poster, "check_print_ink_coverage", None)))
        self.assertTrue(callable(getattr(poster, "apply_print_prepress", None)))


if __name__ == "__main__":
    unittest.main()
