"""yf-design v5.2.0 支柱 2 验收测试：离线智能抠图分层 PSD + 多页商业社媒视觉卡片与长信息图。"""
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

from _common import count_pdf_pages
import image_to_psd
import palette
import social_cards
import yf_design


def _make_synthetic_product_image(size: tuple[int, int] = (240, 280)) -> Image.Image:
    """合成高对比暖米背景上的深青几何产品瓶身图，用于离线 GrabCut 抠图验收。"""
    w, h = size
    img = Image.new("RGB", (w, h), (242, 236, 224))
    draw = ImageDraw.Draw(img)
    # 瓶身主体（深青绿）+ 瓶颈 + 瓶盖（赤陶铜）
    draw.rounded_rectangle((72, 92, 168, 228), radius=20, fill=(24, 92, 84))
    draw.rectangle((100, 62, 140, 96), fill=(24, 92, 84))
    draw.rounded_rectangle((96, 44, 144, 66), radius=6, fill=(178, 78, 42))
    # 瓶身标签（柔和暖白高亮区，验证内部不空洞）
    draw.rectangle((86, 132, 154, 188), fill=(196, 154, 88))
    return img


class V520ImageCardsCutoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. 纯 NumPy/OpenCV GrabCut + Guided Filter 抠图分离度与软边过渡验证
    def test_grabcut_guided_filter_subject_mask_clean_separation(self) -> None:
        img = _make_synthetic_product_image()
        mask = image_to_psd.grabcut_subject_mask(img)
        self.assertEqual(mask.mode, "L")
        self.assertEqual(mask.size, img.size)

        arr = np.asarray(mask, dtype=np.uint8)
        # 四角背景必须严格 0
        for cx, cy in ((2, 2), (237, 2), (2, 277), (237, 277)):
            self.assertEqual(int(arr[cy, cx]), 0)
        # 前景核心区接近 255
        core = arr[110:210, 90:150]
        self.assertGreaterEqual(float(core.mean()), 240.0)
        # 边缘存在平滑过渡像素 (0 < alpha < 255)
        soft_pixels = int(((arr > 0) & (arr < 255)).sum())
        self.assertGreater(soft_pixels, 10)

    # 1b. 封闭内部空洞填充与外围 Alpha 噪声归零回归验证（中央浅暖白纸标与外围背景近色）
    def test_grabcut_interior_hole_filling_light_label(self) -> None:
        w, h = 240, 280
        img = Image.new("RGB", (w, h), (242, 236, 224))
        draw = ImageDraw.Draw(img)
        # 深青釉瓶身 + 瓶颈 + 赤陶瓶盖
        draw.rounded_rectangle((66, 86, 174, 236), radius=22, fill=(24, 92, 84))
        draw.rectangle((98, 58, 142, 92), fill=(24, 92, 84))
        draw.rounded_rectangle((94, 40, 146, 62), radius=6, fill=(178, 78, 42))
        # 正中央暖白纸质标贴（与外围背景颜色极近）+ 3 条横线
        draw.rectangle((88, 124, 152, 198), fill=(244, 238, 228))
        for ly in (144, 160, 176):
            draw.line((98, ly, 142, ly), fill=(96, 92, 86), width=2)

        mask = image_to_psd.grabcut_subject_mask(img)
        arr = np.asarray(mask, dtype=np.uint8)
        # 外围四角背景严格 0
        for cx, cy in ((2, 2), (237, 2), (2, 277), (237, 277)):
            self.assertEqual(int(arr[cy, cx]), 0)
        # 外围纯背景区域无微弱残留噪声（<=3 已归零）
        self.assertEqual(int(arr[:8, :].max()), 0)
        self.assertEqual(int(arr[-8:, :].max()), 0)
        # 中央浅暖白标贴中心区域不透明度 >= 250（绝不被挖空）
        label_center = arr[136:186, 100:140]
        self.assertGreaterEqual(int(label_center.min()), 250)
        self.assertGreaterEqual(float(label_center.mean()), 250.0)

    # 2. 端到端 GrabCut + 可编辑蒙版 PSD + verify_psd + 透明 PNG & 边缘核验图
    def test_image_to_psd_grabcut_e2e_editable_masks_and_verify(self) -> None:
        src = self.root / "茶瓶主图.png"
        _make_synthetic_product_image().save(src)
        review_dir = self.root / "review"

        meta: dict = {}
        psd_bytes = image_to_psd.convert_image(
            src,
            review_dir=review_dir,
            editable_masks=True,
            engine="grabcut",
            metadata=meta,
            quiet=True,
        )
        psd = PSDImage.open(BytesIO(psd_bytes))
        self.assertEqual(psd.size, (240, 280))
        self.assertEqual([layer.name for layer in psd], ["原图备份", "背景（修补）", "主体"])
        self.assertFalse(psd[0].visible)
        self.assertTrue(psd[-1].has_mask())
        self.assertEqual(meta["engine"], "grabcut")
        self.assertIn("GrabCut", meta.get("note", ""))

        # verify_psd 回读叠合误差 <= 2
        original = image_to_psd.load_image(src)
        image_to_psd.verify_psd(psd_bytes, original, ["原图备份", "背景（修补）", "主体"], {"主体"})

        # 核验目录产出透明 PNG 与棋盘底边缘核验图
        t_path, e_path = image_to_psd.preview_paths(review_dir, src.stem, 1)
        self.assertTrue(t_path.is_file())
        self.assertTrue(e_path.is_file())

    # 3. CLI 子进程实测 --engine grabcut --editable-masks --json
    def test_image_to_psd_cli_grabcut_and_json_output(self) -> None:
        src = self.root / "bottle.png"
        out_psd = self.root / "out" / "bottle.psd"
        _make_synthetic_product_image().save(src)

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
        self.assertEqual(data["engine"], "grabcut")
        self.assertIn("GrabCut", data["note"])
        self.assertIn("rembg", data["note"])
        self.assertTrue(out_psd.is_file())
        self.assertEqual(data["layers"], ["原图备份", "背景（修补）", "主体"])

    # 4. init_cards_spec + 小红书 4 页套组完整输出与 DOM 零溢出
    def test_social_cards_init_and_xiaohongshu_4page_deck(self) -> None:
        spec_path = self.root / "xhs_spec.json"
        spec = social_cards.init_cards_spec(spec_path, style="editorial-magazine", fmt="xiaohongshu")
        self.assertTrue(spec_path.is_file())
        self.assertEqual(len(spec["slides"]), 4)

        out_dir = self.root / "xhs_out"
        manifest = social_cards.render_cards_deck(spec, out_dir, scale=1, export_pdf=True, export_psd=False)
        self.assertTrue(manifest["ok"])
        self.assertEqual(manifest["page_count"], 4)
        self.assertEqual(len(manifest["pngs"]), 4)
        for page_info in manifest["pages"]:
            self.assertFalse(page_info["dom_check"]["overflow"])
            with Image.open(page_info["png"]) as im:
                self.assertEqual(im.size, (1080, 1440))
        pdf_path = Path(manifest["pdf"])
        self.assertTrue(pdf_path.is_file())
        self.assertEqual(count_pdf_pages(pdf_path), 4)
        grid_path = Path(manifest["overview_grid"])
        self.assertTrue(grid_path.is_file())
        with Image.open(grid_path) as gim:
            # 2 行 × (720px 缩略图 + 44px 独立外部顶条) + 2×44px 外边距 + 36px 间距 = 1652px
            self.assertGreaterEqual(gim.height, 1640)
        self.assertTrue((out_dir / "cards_manifest.json").is_file())

    # 5. swiss-grid + instagram (1080x1350，2页) 与 data-infographic + square (1080x1080) 内联 SVG 数据图
    def test_social_cards_swiss_grid_instagram_and_square(self) -> None:
        ig_spec = {
            "title": "瑞士网格排版实验室",
            "slides": [
                {
                    "type": "compare",
                    "title": "传统堆砌与瑞士网格对比",
                    "left_title": "失衡排版",
                    "left_items": ["字号缺乏层级", "边距随意变动", "高饱和色喧宾夺主"],
                    "right_title": "国际主义网格",
                    "right_items": ["严格基线与分栏对齐", "数字编号强化扫描秩序", "主色仅锚定关键决策"],
                    "verdict": "统一网格可让跨页识别成本显著下降。",
                },
                {
                    "type": "data",
                    "title": "改版后四周期完读率提升走势",
                    "kpis": [
                        {"value": "94.6%", "label": "第 4 周完读率"},
                        {"value": "+22.1 pp", "label": "较基线提升"},
                    ],
                    "chart": {
                        "kind": "line",
                        "title": "四周期完读率趋势 (%)",
                        "labels": ["W1", "W2", "W3", "W4"],
                        "values": [72.5, 80.4, 88.2, 94.6],
                        "unit": "%",
                    },
                    "insight": "清晰网格秩序显著降低跨页扫描疲劳。",
                },
            ],
        }
        ig_dir = self.root / "ig_out"
        ig_res = social_cards.render_cards_deck(
            ig_spec, ig_dir, fmt="instagram", style="swiss-grid", export_pdf=False
        )
        self.assertEqual(len(ig_res["pngs"]), 2)
        for p_info in ig_res["pages"]:
            with Image.open(p_info["png"]) as im:
                self.assertEqual(im.size, (1080, 1350))
            self.assertFalse(p_info["dom_check"]["overflow"])
        line_html = Path(ig_res["pages"][1]["html"]).read_text(encoding="utf-8")
        self.assertIn("100%", line_html)

        sq_spec = {
            "title": "季度增长数据速览",
            "slides": [
                {
                    "type": "data",
                    "title": "各渠道自然留存排名",
                    "kpis": [
                        {"value": "82.5%", "label": "核心用户次月留存"},
                        {"value": "+14.3%", "label": "同比提升"},
                    ],
                    "chart": {
                        "kind": "bar",
                        "title": "渠道次月留存对比 (%)",
                        "labels": ["深度长文", "专题卡片", "短视频", "信息流"],
                        "values": [82.5, 76.0, 54.2, 41.8],
                        "unit": "%",
                    },
                    "insight": "高信息密度专题卡片在留存端接近长文表现。",
                }
            ],
        }
        sq_dir = self.root / "sq_out"
        sq_res = social_cards.render_cards_deck(
            sq_spec, sq_dir, fmt="square", style="data-infographic", export_pdf=False
        )
        with Image.open(sq_res["pngs"][0]) as im:
            self.assertEqual(im.size, (1080, 1080))
        html_text = Path(sq_res["pages"][0]["html"]).read_text(encoding="utf-8")
        self.assertIn("<svg", html_text)
        self.assertFalse(sq_res["pages"][0]["dom_check"]["overflow"])

    # 6. long-infographic 宽 1080px 高度自适应 (>1800px) PNG 与 PDF
    def test_social_cards_long_infographic_auto_height(self) -> None:
        spec = social_cards.init_cards_spec(
            self.root / "long_spec.json",
            style="product-showcase",
            fmt="long-infographic",
            palette_name="celadon-craft",
        )
        out_dir = self.root / "long_out"
        res = social_cards.render_cards_deck(spec, out_dir, export_pdf=True)
        long_png = Path(res["pngs"][0])
        self.assertEqual(long_png.name, "infographic-long.png")
        with Image.open(long_png) as im:
            self.assertEqual(im.width, 1080)
            self.assertGreater(im.height, 1800)
        self.assertTrue(Path(res["pdf"]).is_file())
        self.assertEqual(count_pdf_pages(Path(res["pdf"])), 1)

    # 7. 参考图抽色 + 矢量二维码封底 + 零 Tailwind 脏色
    def test_social_cards_reference_image_palette_and_qr(self) -> None:
        ref_img = self.root / "ref_brand.png"
        canvas = Image.new("RGB", (200, 200), (244, 240, 232))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((40, 40, 160, 160), fill=(31, 94, 81))
        draw.rectangle((70, 70, 130, 130), fill=(184, 74, 39))
        canvas.save(ref_img)

        spec = {
            "title": "青瓷品牌视觉手册",
            "slides": [
                {
                    "type": "cta",
                    "title": "扫码领取完整品牌色卡与版式规范",
                    "subtitle": "从标杆参考图自动抽取 OKLCH 感知色板并生成离线矢量二维码。",
                    "bullets": ["全流程零外部 CDN 依赖", "严格过滤 Tailwind 默认原值"],
                    "action_text": "立即查阅在线手册",
                    "qr_url": "https://github.com/huaian1124/yf-design",
                    "qr_label": "扫码访问手册",
                }
            ],
        }
        out_dir = self.root / "ref_qr_out"
        res = social_cards.render_cards_deck(
            spec,
            out_dir,
            fmt="square",
            style="product-showcase",
            reference_image=ref_img,
            export_pdf=False,
        )
        self.assertEqual(res["tailwind_hits"], [])
        html_text = Path(res["pages"][0]["html"]).read_text(encoding="utf-8")
        self.assertIn("<svg", html_text)
        self.assertIn('shape-rendering="crispEdges"', html_text)
        # 再次校验 HTML 内联颜色无 Tailwind 禁用原值
        import re
        hexes = set(re.findall(r"#([0-9A-Fa-f]{6})\b", html_text))
        self.assertEqual(palette.detect_tailwind_hexes(hexes), [])

    # 8. 精选 1 页卡片导出可编辑分层 PSD 并用 psd-tools 回读验证中文层名与精确尺寸
    def test_social_cards_export_layered_psd(self) -> None:
        spec = {
            "title": "分层 PSD 卡片测试",
            "slides": [
                {
                    "type": "cover",
                    "eyebrow": "视觉工坊",
                    "title": "可编辑分层社媒卡片",
                    "subtitle": "同时交付高清 PNG 与中文命名多图层 PSD。",
                    "highlights": ["中文图层名", "像素精准对齐"],
                    "meta": "支持在 Photoshop 中二次微调页眉、主体与页脚",
                }
            ],
        }
        out_dir = self.root / "psd_out"
        res = social_cards.render_cards_deck(
            spec,
            out_dir,
            fmt="square",
            style="editorial-magazine",
            export_pdf=False,
            export_psd=True,
        )
        self.assertEqual(len(res["psds"]), 1)
        psd_path = Path(res["psds"][0])
        self.assertTrue(psd_path.is_file())
        psd = PSDImage.open(psd_path)
        self.assertEqual(psd.size, (1080, 1080))
        layer_names = [layer.name for layer in psd]
        self.assertGreaterEqual(len(layer_names), 3)
        self.assertIn("背景", layer_names)
        self.assertIn("页眉", layer_names)
        self.assertIn("主体内容", layer_names)

    # 9. 超长密集文案触发 DOM 溢出自检并自动缩放收敛至 overflow=False
    def test_social_cards_dom_overflow_auto_shrink_recovery(self) -> None:
        long_desc = "这是一段用于压力测试 DOM 溢出自愈机制的密集说明文案，详细拆解多页社媒卡片在固定竖屏比例下如何平衡信息密度、行高、留白与字阶。" * 3
        spec = {
            "title": "DOM 溢出压力测试",
            "slides": [
                {
                    "type": "points",
                    "title": "高密度长文案卡片自动缩放收敛验证",
                    "subtitle": "当内容超出固定画幅高度时，自动按阶梯缩减根字号直至零溢出。",
                    "items": [
                        {"title": f"核心原则 {i}", "tag": "必读", "desc": long_desc}
                        for i in range(1, 6)
                    ],
                    "takeaway": "确保最终导出图像绝不出现底部文字被硬截断的情况。",
                }
            ],
        }
        out_dir = self.root / "overflow_out"
        res = social_cards.render_cards_deck(
            spec, out_dir, fmt="square", style="editorial-magazine", export_pdf=False
        )
        page_info = res["pages"][0]
        self.assertTrue(page_info["overflow_fixed"])
        self.assertLess(page_info["scale_applied"], 1.0)
        self.assertFalse(page_info["dom_check"]["overflow"])

    # 10. yf_design.py cards 子命令注册与 CLI 透传验证
    def test_yf_design_cards_cli_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES["cards"], "social_cards.py")
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "yf_design.py"),
                "cards",
                "list",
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
        self.assertEqual(set(data["formats"].keys()), {"xiaohongshu", "instagram", "square", "long-infographic"})
        self.assertEqual(
            set(data["styles"].keys()),
            {"editorial-magazine", "swiss-grid", "data-infographic", "product-showcase"},
        )


if __name__ == "__main__":
    unittest.main()
