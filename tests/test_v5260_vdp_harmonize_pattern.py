"""yf-design v5.26.0 全真机验收测试：无缝矢量底纹（pattern）+ CSV/JSON 批量印前（vdp-merge）+ Reinhard Lab 光影融合（harmonize）。"""
from __future__ import annotations

import contextlib
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np
from PIL import Image, ImageDraw
from psd_tools import PSDImage

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf
import image_to_psd
import mockup_engine
import poster_factory


def _make_cool_fg_and_warm_bg(td: Path) -> tuple[Path, Path]:
    """构造冷蓝调透明前景商品图与暖金黄棚拍背景图，供 Reinhard Lab 融合定量测试使用。"""
    fg_path = td / "cool_product_rgba.png"
    bg_path = td / "warm_studio_bg.png"

    # 冷蓝调陶瓷瓶（RGBA 透明底，内部带真实明暗层次）
    fg = Image.new("RGBA", (320, 420), (0, 0, 0, 0))
    draw_fg = ImageDraw.Draw(fg)
    draw_fg.rounded_rectangle((70, 90, 250, 385), radius=48, fill=(52, 118, 212, 255))
    draw_fg.rectangle((124, 38, 196, 108), fill=(74, 142, 228, 255))
    draw_fg.rounded_rectangle((96, 150, 154, 340), radius=18, fill=(98, 166, 238, 255))
    fg.save(fg_path, format="PNG")

    # 暖金黄棚拍背景（柔和渐变）
    h, w = 640, 800
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    r = np.clip(236.0 - 22.0 * yy + 10.0 * xx, 0, 255)
    g = np.clip(192.0 - 26.0 * yy + 6.0 * xx, 0, 255)
    b = np.clip(118.0 - 28.0 * yy + 0.0 * xx, 0, 255)
    bg_arr = np.dstack([r, g, b]).astype(np.uint8)
    Image.fromarray(bg_arr, mode="RGB").save(bg_path, format="PNG")

    return fg_path, bg_path


class V5260VdpHarmonizePatternTests(unittest.TestCase):
    def test_01_seamless_pattern_all_four_styles_and_zero_seam(self) -> None:
        """测试 1：遍历 PATTERN_STYLES 全部 4 套无缝底纹，验证有效 <pattern> SVG、tile.png、preview_2x2.png 与低边界无缝误差。"""
        self.assertEqual(
            mockup_engine.PATTERN_STYLES,
            ("guilloche", "bauhaus-tile", "terrazzo-organic", "celadon-wave"),
        )
        with tempfile.TemporaryDirectory() as td:
            for style in mockup_engine.PATTERN_STYLES:
                out_dir = Path(td) / style
                res = mockup_engine.generate_seamless_pattern(
                    style,
                    out_dir,
                    palette_name="celadon-craft",
                    tile_size=256,
                    density=1.0,
                    seed=42,
                )
                self.assertTrue(res["ok"], f"{style} 应成功生成")
                self.assertEqual(res["style"], style)
                self.assertEqual(res["tile_size"], 256)
                self.assertLess(res["seam_error_mean"], 12.0, f"{style} 接缝误差过高：{res['seam_error_mean']}")

                svg_p = Path(res["files"]["svg"])
                tile_p = Path(res["files"]["tile_png"])
                prev_p = Path(res["files"]["preview_2x2_png"])
                manifest_p = Path(res["files"]["manifest"])
                for p in (svg_p, tile_p, prev_p, manifest_p):
                    self.assertTrue(p.is_file(), f"{style} 缺少输出文件：{p}")

                svg_text = svg_p.read_text(encoding="utf-8")
                self.assertIn('<pattern id="yf-seamless-pattern"', svg_text)
                self.assertIn('patternUnits="userSpaceOnUse"', svg_text)

                with Image.open(tile_p) as im_tile:
                    self.assertEqual(im_tile.size, (256, 256))
                with Image.open(prev_p) as im_prev:
                    self.assertEqual(im_prev.size, (512, 512))

    def test_02_seamless_pattern_dark_mode_and_determinism(self) -> None:
        """测试 2：验证 dark_mode=True 深色模式底纹亮度与相同 seed 两次输出确定性一致。"""
        with tempfile.TemporaryDirectory() as td:
            d1 = Path(td) / "run1"
            d2 = Path(td) / "run2"
            r1 = mockup_engine.generate_seamless_pattern(
                "terrazzo-organic",
                d1,
                palette_name="obsidian-brass",
                tile_size=256,
                seed=2026,
                dark_mode=True,
            )
            r2 = mockup_engine.generate_seamless_pattern(
                "terrazzo-organic",
                d2,
                palette_name="obsidian-brass",
                tile_size=256,
                seed=2026,
                dark_mode=True,
            )
            self.assertTrue(r1["dark_mode"])
            self.assertEqual(
                Path(r1["files"]["svg"]).read_text(encoding="utf-8"),
                Path(r2["files"]["svg"]).read_text(encoding="utf-8"),
            )
            with Image.open(r1["files"]["tile_png"]) as im:
                mean_luma = float(np.mean(np.asarray(im.convert("L"), dtype=np.float32)))
                self.assertLess(mean_luma, 110.0, f"深色模式平均亮度应偏暗，当前：{mean_luma}")

    def test_03_vdp_merge_csv_conference_badge_and_impose_a4(self) -> None:
        """测试 3：4 条真实中文 CSV 名单生成 conference-badge、4 页卡片 PDF、1 页 A4 4-up 拼版 PDF，并用 OpenCV 验证二维码可扫且唯一。"""
        pymupdf = import_pymupdf()
        rows = [
            {"id": "BADGE-101", "name": "林清晏", "role": "特邀嘉宾", "title": "视觉总监", "org": "江南造物院", "qr_url": "https://yf-design.cn/checkin/101"},
            {"id": "BADGE-102", "name": "沈知行", "role": "核心讲者", "title": "字体架构师", "org": "西湖排印室", "qr_url": "https://yf-design.cn/checkin/102"},
            {"id": "BADGE-103", "name": "周明徽", "role": "核心讲者", "title": "色彩科学家", "org": "青瓷工坊", "qr_url": "https://yf-design.cn/checkin/103"},
            {"id": "BADGE-104", "name": "顾言汐", "role": "参会代表", "title": "品牌设计师", "org": "澄观出版", "qr_url": "https://yf-design.cn/checkin/104"},
        ]
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "attendees.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            out_dir = Path(td) / "vdp_badges"
            res = poster_factory.build_vdp_batch(
                out_dir,
                template="conference-badge",
                data_path=csv_path,
                palette_name="celadon-craft",
                impose_a4=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["count"], 4)
            self.assertEqual(len(res["items"]), 4)
            self.assertTrue(Path(res["manifest"]).is_file())

            with pymupdf.open(res["cards_pdf"]) as doc_cards:
                self.assertEqual(len(doc_cards), 4)
            with pymupdf.open(res["imposed_a4_pdf"]) as doc_a4:
                self.assertEqual(len(doc_a4), 1)
                rect = doc_a4[0].rect
                self.assertAlmostEqual(rect.width * 25.4 / 72.0, 210.0, delta=1.0)
                self.assertAlmostEqual(rect.height * 25.4 / 72.0, 297.0, delta=1.0)

            detector = cv2.QRCodeDetector()
            decoded_urls: set[str] = set()
            for item in res["items"]:
                png_p = Path(item["png"])
                self.assertTrue(png_p.is_file())
                img_bgr = cv2.imdecode(np.fromfile(str(png_p), dtype=np.uint8), cv2.IMREAD_COLOR)
                self.assertIsNotNone(img_bgr)
                val, _, _ = detector.detectAndDecode(img_bgr)
                self.assertTrue(val.startswith("https://yf-design.cn/checkin/"), f"二维码应真实可扫，当前：{val!r}")
                decoded_urls.add(val)
            self.assertEqual(len(decoded_urls), 4)

    def test_04_vdp_merge_json_certificate_and_vip_invite(self) -> None:
        """测试 4：JSON 数据源分别验证 certificate（A4 横版）与 vip-invite（A5 竖版）批量输出与 A4 拼版 PDF 尺寸合规。"""
        pymupdf = import_pymupdf()
        data = {
            "records": [
                {"id": "CERT-201", "name": "陆景深", "org": "清源设计学院", "award": "年度最佳出版装帧奖", "seat": "贵宾席 A-01"},
                {"id": "CERT-202", "name": "苏晚晴", "org": "南山美学实验室", "award": "杰出视觉系统创新奖", "seat": "贵宾席 A-02"},
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            json_path = Path(td) / "guests.json"
            json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

            res_cert = poster_factory.build_vdp_batch(
                Path(td) / "certs",
                template="certificate",
                data_path=json_path,
                impose_a4=True,
            )
            self.assertTrue(res_cert["ok"])
            self.assertEqual(res_cert["count"], 2)
            with pymupdf.open(res_cert["cards_pdf"]) as doc_c:
                self.assertEqual(len(doc_c), 2)
                r0 = doc_c[0].rect
                self.assertAlmostEqual(r0.width * 25.4 / 72.0, 297.0, delta=1.0)
                self.assertAlmostEqual(r0.height * 25.4 / 72.0, 210.0, delta=1.0)
            with pymupdf.open(res_cert["imposed_a4_pdf"]) as doc_ci:
                self.assertEqual(len(doc_ci), 2)

            res_vip = poster_factory.build_vdp_batch(
                Path(td) / "vips",
                template="vip-invite",
                data_path=json_path,
                impose_a4=True,
            )
            self.assertTrue(res_vip["ok"])
            self.assertEqual(res_vip["count"], 2)
            with pymupdf.open(res_vip["cards_pdf"]) as doc_v:
                self.assertEqual(len(doc_v), 2)
                rv = doc_v[0].rect
                self.assertAlmostEqual(rv.width * 25.4 / 72.0, 148.0, delta=1.0)
                self.assertAlmostEqual(rv.height * 25.4 / 72.0, 210.0, delta=1.0)
            with pymupdf.open(res_vip["imposed_a4_pdf"]) as doc_vi:
                # 2 张 A5 2-up 横排拼进 1 张 A4 横版
                self.assertEqual(len(doc_vi), 1)
                rvi = doc_vi[0].rect
                self.assertAlmostEqual(rvi.width * 25.4 / 72.0, 297.0, delta=1.0)
                self.assertAlmostEqual(rvi.height * 25.4 / 72.0, 210.0, delta=1.0)

    def test_05_vdp_merge_sku_price_tag_with_code128(self) -> None:
        """测试 5：验证 sku-price-tag 模板正确生成价格标签并嵌入 Code 128B 矢量条码、无占位词。"""
        with tempfile.TemporaryDirectory() as td:
            res = poster_factory.build_vdp_batch(
                Path(td) / "tags",
                template="sku-price-tag",
                palette_name="warm-editorial",
                impose_a4=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["count"], 4)
            self.assertEqual(res["render_px"], [700, 1000])
            manifest_txt = Path(res["manifest"]).read_text(encoding="utf-8")
            for forbidden in ("TODO", "DEMO", "Lorem"):
                self.assertNotIn(forbidden, manifest_txt)
            # 验证 HTML 生成器内联了 Code 128B 条码矢量路径
            theme, _, _ = poster_factory.resolve_poster_theme(palette_name="warm-editorial")
            html_out, rec_id = poster_factory._render_vdp_card_html(
                "sku-price-tag",
                res["items"][0]["record"],
                1,
                theme=theme,
                brand_name="青瓷工坊",
                event_title="春季器物展",
            )
            self.assertEqual(rec_id, "CC-2026-8801")
            self.assertIn("<svg", html_out)
            self.assertIn("CC-2026-8801", html_out)
            self.assertIn("tabular-nums", html_out)

    def test_06_harmonize_reduces_lab_color_gap_and_preserves_alpha(self) -> None:
        """测试 6：冷蓝调透明前景 + 暖金黄背景，验证 lab_color_gap_after < lab_color_gap_before，且 strength=0.0 近原色、0.8 明显更暖。"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fg_p, bg_p = _make_cool_fg_and_warm_bg(td_p)

            res_mid = image_to_psd.harmonize_composite(
                fg_p,
                bg_p,
                td_p / "out_mid.png",
                strength=0.60,
                rim_light=0.35,
            )
            self.assertTrue(res_mid["ok"])
            self.assertEqual(res_mid["size"], [800, 640])
            self.assertLess(res_mid["lab_color_gap_after"], res_mid["lab_color_gap_before"])
            self.assertGreater(res_mid["lab_gap_reduction_pct"], 25.0)
            with Image.open(res_mid["out_path"]) as im_out:
                self.assertEqual(im_out.size, (800, 640))

            res_zero = image_to_psd.harmonize_composite(
                fg_p,
                bg_p,
                td_p / "out_zero.png",
                strength=0.0,
                rim_light=0.0,
            )
            res_warm = image_to_psd.harmonize_composite(
                fg_p,
                bg_p,
                td_p / "out_warm.png",
                strength=0.80,
                rim_light=0.35,
            )
            self.assertAlmostEqual(res_zero["lab_color_gap_after"], res_zero["lab_color_gap_before"], delta=0.5)
            self.assertLess(res_warm["lab_color_gap_after"], res_mid["lab_color_gap_after"])

            # 比较主体中心区域的暖度（R - B 差值），strength=0.8 须显著大于 strength=0.0
            arr_zero = np.asarray(Image.open(res_zero["out_path"]).convert("RGB"), dtype=np.float32)
            arr_warm = np.asarray(Image.open(res_warm["out_path"]).convert("RGB"), dtype=np.float32)
            cy, cx = 360, 400
            warmth_zero = float(np.mean(arr_zero[cy - 40 : cy + 40, cx - 40 : cx + 40, 0] - arr_zero[cy - 40 : cy + 40, cx - 40 : cx + 40, 2]))
            warmth_warm = float(np.mean(arr_warm[cy - 40 : cy + 40, cx - 40 : cx + 40, 0] - arr_warm[cy - 40 : cy + 40, cx - 40 : cx + 40, 2]))
            self.assertGreater(warmth_warm, warmth_zero + 25.0)

    def test_07_harmonize_comparison_and_psd_layers(self) -> None:
        """测试 7：验证 comparison_out 生成左右双联对比图，psd_out 生成可被 psd_tools 读取的多图层 PSD。"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fg_p, bg_p = _make_cool_fg_and_warm_bg(td_p)
            cmp_p = td_p / "compare.png"
            psd_p = td_p / "harmonized.psd"

            res = image_to_psd.harmonize_composite(
                fg_p,
                bg_p,
                td_p / "final.png",
                strength=0.65,
                rim_light=0.35,
                comparison_out=cmp_p,
                psd_out=psd_p,
            )
            self.assertTrue(cmp_p.is_file())
            self.assertTrue(psd_p.is_file())
            self.assertEqual(res["comparison_out"], str(cmp_p.resolve()))
            self.assertEqual(res["psd_out"], str(psd_p.resolve()))

            with Image.open(cmp_p) as im_cmp:
                self.assertGreater(im_cmp.width, 1600)
                self.assertGreater(im_cmp.height, 640)

            psd = PSDImage.open(psd_p)
            self.assertEqual(psd.size, (800, 640))
            layer_names = [layer.name for layer in psd]
            self.assertIn("背景", layer_names)
            self.assertIn("物理阴影", layer_names)
            self.assertIn("融合前景", layer_names)
            self.assertGreaterEqual(len(layer_names), 3)

    def test_08_cli_mockup_pattern_end_to_end(self) -> None:
        """测试 8：端到端验证 mockup_engine.main(['pattern', 'guilloche', ...])。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "cli_pat"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mockup_engine.main(
                    ["pattern", "guilloche", "--out-dir", str(out_dir), "--tile-size", "256", "--json"]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["style"], "guilloche")
            self.assertTrue(Path(payload["files"]["svg"]).is_file())
            self.assertTrue(Path(payload["files"]["preview_2x2_png"]).is_file())

    def test_09_cli_poster_factory_vdp_merge_end_to_end(self) -> None:
        """测试 9：端到端验证 poster_factory.main(['vdp-merge', '--template', 'conference-badge', ...])。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "cli_vdp"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = poster_factory.main(
                    ["vdp-merge", "--template", "conference-badge", "--out-dir", str(out_dir), "--json"]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["template"], "conference-badge")
            self.assertEqual(payload["count"], 4)
            self.assertTrue(Path(payload["cards_pdf"]).is_file())
            self.assertTrue(Path(payload["imposed_a4_pdf"]).is_file())

    def test_10_cli_image_to_psd_harmonize_and_backward_compat(self) -> None:
        """测试 10：端到端验证 image_to_psd.main(['harmonize', ...]) 并回归确认原有命令行解析未受破坏。"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            fg_p, bg_p = _make_cool_fg_and_warm_bg(td_p)
            out_p = td_p / "cli_harm.png"
            cmp_p = td_p / "cli_cmp.png"
            psd_p = td_p / "cli_harm.psd"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                image_to_psd.main(
                    [
                        "harmonize",
                        str(fg_p),
                        str(bg_p),
                        "--out",
                        str(out_p),
                        "--strength",
                        "0.6",
                        "--rim-light",
                        "0.35",
                        "--comparison",
                        str(cmp_p),
                        "--psd",
                        str(psd_p),
                        "--json",
                    ]
                )
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertTrue(out_p.is_file())
            self.assertTrue(cmp_p.is_file())
            self.assertTrue(psd_p.is_file())
            self.assertLess(payload["lab_color_gap_after"], payload["lab_color_gap_before"])

            # 回归确认原有位置参数（例如 --smart-crop）解析与运行完全不受破坏
            crop_p = td_p / "compat_crop.png"
            buf_compat = io.StringIO()
            with contextlib.redirect_stdout(buf_compat):
                image_to_psd.main(
                    [str(bg_p), "--smart-crop", "300x300", "--out-crop", str(crop_p), "--json"]
                )
            compat_payload = json.loads(buf_compat.getvalue())
            self.assertTrue(compat_payload["ok"])
            self.assertTrue(crop_p.is_file())
            with Image.open(crop_p) as im_crop:
                self.assertEqual(im_crop.size, (300, 300))


if __name__ == "__main__":
    unittest.main()
