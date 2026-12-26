"""yf-design v5.10.0 M2 验收测试：6 渠道商业传播一键套件流水线 run_campaign_pipeline 与 campaign CLI。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw
from psd_tools import PSDImage

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import count_pdf_pages
import poster_factory


def _make_campaign_product_photo(size: tuple[int, int] = (960, 720)) -> Image.Image:
    """合成高对比度商业感实拍测试图（暖米背景 + 青釉陶瓷主瓶 + 赤陶铜盖 + 金色贴标）。"""
    w, h = size
    img = Image.new("RGB", (w, h), (242, 236, 224))
    draw = ImageDraw.Draw(img)
    # 柔和台面投影底带
    draw.rectangle((0, int(h * 0.78), w, h), fill=(231, 223, 208))
    # 居中略偏右的陶瓷器物主体，确保智能裁切高覆盖率且 GrabCut 抠图清晰
    cx = int(w * 0.52)
    draw.rounded_rectangle((cx - 135, 195, cx + 135, 610), radius=42, fill=(24, 92, 84))
    draw.rectangle((cx - 52, 128, cx + 52, 210), fill=(24, 92, 84))
    draw.rounded_rectangle((cx - 64, 76, cx + 64, 136), radius=14, fill=(182, 76, 40))
    # 瓶身暖金贴标与细节条纹
    draw.rounded_rectangle((cx - 94, 305, cx + 94, 480), radius=12, fill=(214, 178, 120))
    draw.rectangle((cx - 68, 355, cx + 68, 372), fill=(24, 92, 84))
    draw.rectangle((cx - 54, 396, cx + 54, 408), fill=(124, 62, 36))
    draw.rectangle((cx - 40, 428, cx + 40, 438), fill=(36, 44, 48))
    return img


class V5100CampaignPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._shared_tmp = tempfile.TemporaryDirectory()
        cls.shared_root = Path(cls._shared_tmp.name)
        cls.photo_path = cls.shared_root / "celadon_hero.png"
        _make_campaign_product_photo().save(cls.photo_path)

        # 主端到端流水线结果供测试 1–4 共享校验，避免重复启动多次浏览器
        cls.main_out = cls.shared_root / "campaign_warm_editorial"
        cls.main_res = poster_factory.run_campaign_pipeline(
            cls.photo_path,
            cls.main_out,
            brand="清禾器物",
            title="青釉扩香瓶 S1",
            subtitle="1280℃ 龙泉青釉烧制，以克制线条承载东方木质调香氛。",
            highlights=[
                "高温还原青釉质感：手拉坯温润包浆",
                "天然植物精油缓释 90 天：层次柔和持久",
                "可替换内胆环保设计：一瓶长伴日常空间",
            ],
            price_tag="¥399 首发价",
            cta="立即预约首发礼盒",
            qr_url="https://github.com/huaian1124/yf-design",
            palette_name="warm-editorial",
            font_style="poster-bold",
            grade_preset="editorial-film",
            grain=0.08,
            bleed_mm=3.0,
            check_tac=True,
            max_tac_pct=300.0,
            scale=1.5,
            cutout_hero=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._shared_tmp.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. 端到端 6 渠道尺寸、分组 PSD 与 3mm 印前 PDF 校验
    def test_01_campaign_pipeline_all_six_channels_exact_dimensions(self) -> None:
        res = self.main_res
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["palette"], "warm-editorial")
        self.assertEqual(res["grade_preset"], "editorial-film")
        self.assertTrue(Path(res["graded_source"]).is_file())
        self.assertTrue(Path(res["hero_studio"]).is_file())

        channels = res["channels"]
        self.assertEqual(len(channels), 6)

        expected_dims = {
            "main_poster": (1620, 2025),
            "xiaohongshu_cards": (1080, 1440),
            "wechat_header": (1800, 766),
            "video_cover": (1920, 1080),
            "social_square": (1080, 1080),
            "mobile_story": (1080, 1920),
        }
        for key, (ew, eh) in expected_dims.items():
            with self.subTest(channel=key):
                ch = channels[key]
                self.assertTrue(ch["ok"], ch)
                p = Path(ch["path"])
                self.assertTrue(p.is_file(), f"{key} missing: {p}")
                self.assertEqual((ch["width"], ch["height"]), (ew, eh))
                with Image.open(p) as im:
                    self.assertEqual(im.size, (ew, eh))

        # 验证主海报分组 lsct PSD 与 3mm 印前出血 PDF
        mp = channels["main_poster"]
        psd_path = Path(mp["psd"])
        pre_pdf = Path(mp["prepress_pdf"])
        self.assertTrue(psd_path.is_file())
        self.assertTrue(pre_pdf.is_file())
        psd = PSDImage.open(psd_path)
        self.assertTrue(any(layer.kind == "group" for layer in psd), [layer.kind for layer in psd])
        self.assertEqual(count_pdf_pages(pre_pdf), 1)

        # 验证小红书 3 页套卡 + PDF + overview-grid.png
        xhs = channels["xiaohongshu_cards"]
        self.assertEqual(len(xhs["pngs"]), 3)
        self.assertTrue(Path(xhs["pdf"]).is_file())
        self.assertEqual(count_pdf_pages(Path(xhs["pdf"])), 3)
        self.assertTrue(Path(xhs["overview_grid"]).is_file())

    # 2. smart_crops 4 组裁切均记录 crop_box 且 subject_coverage > 0.5
    def test_02_smart_crops_recorded_with_high_subject_coverage(self) -> None:
        crops = self.main_res["smart_crops"]
        expected_keys = ("wechat_header", "video_cover", "social_square", "mobile_story")
        self.assertEqual(set(crops.keys()), set(expected_keys))
        for k in expected_keys:
            with self.subTest(crop=k):
                entry = crops[k]
                self.assertEqual(len(entry["crop_box"]), 4)
                self.assertGreater(entry["subject_coverage"], 0.5, entry)
                self.assertTrue(Path(entry["path"]).is_file())

    # 3. tac_report 含 max_tac_pct / mean_tac_pct / heatmap_path 与 ICC/RIP 诚实声明
    def test_03_tac_report_and_heatmap_valid(self) -> None:
        tac = self.main_res["tac_report"]
        self.assertIsNotNone(tac)
        self.assertIn("max_tac_pct", tac)
        self.assertIn("mean_tac_pct", tac)
        self.assertIn("heatmap_path", tac)
        self.assertGreater(tac["max_tac_pct"], 0.0)
        self.assertGreaterEqual(tac["mean_tac_pct"], 0.0)
        note = str(tac.get("note") or "")
        self.assertIn("ICC", note)
        self.assertIn("RIP", note)
        hm_path = Path(tac["heatmap_path"])
        self.assertTrue(hm_path.is_file())
        self.assertGreater(hm_path.stat().st_size, 1024)

    # 4. campaign_overview.png 与 campaign_manifest.json 落盘与 JSON 结构完整性
    def test_04_overview_collage_and_manifest_json(self) -> None:
        ov_path = Path(self.main_res["overview_png"])
        mf_path = Path(self.main_res["manifest"])
        self.assertTrue(ov_path.is_file())
        self.assertTrue(mf_path.is_file())
        with Image.open(ov_path) as ov_im:
            self.assertEqual(ov_im.size, (2400, 1600))

        payload = json.loads(mf_path.read_text(encoding="utf-8"))
        for req_key in (
            "ok",
            "brand",
            "title",
            "palette",
            "grade_preset",
            "graded_source",
            "hero_studio",
            "extracted_theme",
            "smart_crops",
            "tac_report",
            "channels",
            "overview_png",
        ):
            self.assertIn(req_key, payload)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["channels"]), 6)

    # 5. 自动抽色模式（palette_name=None, studio-clean, cutout_hero=False）
    def test_05_auto_extract_theme_and_no_cutout_mode(self) -> None:
        out_dir = self.root / "campaign_auto_extract"
        res = poster_factory.run_campaign_pipeline(
            self.photo_path,
            out_dir,
            spec={
                "brand": "山岚茶器",
                "title": "手造粗陶盖碗",
                "subtitle": "柴烧自然落灰肌理，呈现东方茶席静谧层次。",
                "highlights": ["天然原矿陶泥", "柴烧落灰釉色", "隔热舒握杯沿"],
                "price_tag": "¥268",
                "cta": "进店品鉴",
            },
            palette_name=None,
            grade_preset="studio-clean",
            scale=1.0,
            bleed_mm=0.0,
            check_tac=False,
            cutout_hero=False,
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["palette"], "extracted")
        ext_theme = Path(res["extracted_theme"])
        self.assertTrue(ext_theme.is_file())
        theme_data = json.loads(ext_theme.read_text(encoding="utf-8"))
        self.assertIn("bg", theme_data)
        self.assertIn("ink", theme_data)
        self.assertIn("accent", theme_data)
        self.assertEqual(len(res["channels"]), 6)
        for ch in res["channels"].values():
            self.assertTrue(ch["ok"], ch)
            self.assertTrue(Path(ch["path"]).is_file())

    # 6. CLI 子命令 poster_factory.py campaign ... --json 端到端校验
    def test_06_cli_campaign_subcommand_json(self) -> None:
        out_dir = self.root / "campaign_cli"
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "poster_factory.py"),
                "campaign",
                str(self.photo_path),
                "--out-dir",
                str(out_dir),
                "--brand",
                "素简声学",
                "--title",
                "桌面监听音箱 M2",
                "--subtitle",
                "木质声腔与近场平直调音，还原书桌上的真实录音棚听感。",
                "--highlights",
                "胡桃木阻尼箱体|双功放独立分频|USB-C 无损直连",
                "--price-tag",
                "¥1299",
                "--cta",
                "预约试听",
                "--palette",
                "celadon-craft",
                "--grade-preset",
                "warm-matte",
                "--scale",
                "1.0",
                "--no-cutout",
                "--json",
            ],
            cwd=str(ROOT),
            capture_output=True,
            encoding="utf-8",
            timeout=150,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(len(payload["channels"]), 6)
        self.assertTrue(Path(payload["overview_png"]).is_file())
        self.assertTrue(Path(payload["manifest"]).is_file())

    # 7. 异常边界校验（不存在的原图、非法 grade_preset、空 brand/title）
    def test_07_validation_errors(self) -> None:
        with self.assertRaises(FileNotFoundError):
            poster_factory.run_campaign_pipeline(
                self.root / "does_not_exist.png",
                self.root / "out_missing",
                brand="测试品牌",
                title="测试标题",
            )

        with self.assertRaises(ValueError):
            poster_factory.run_campaign_pipeline(
                self.photo_path,
                self.root / "out_bad_grade",
                brand="测试品牌",
                title="测试标题",
                grade_preset="nonexistent-preset",
            )

        with self.assertRaises(ValueError):
            poster_factory.run_campaign_pipeline(
                self.photo_path,
                self.root / "out_empty_title",
                brand="测试品牌",
                title="",
            )


if __name__ == "__main__":
    unittest.main()
