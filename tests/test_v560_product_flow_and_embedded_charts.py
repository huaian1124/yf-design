"""yf-design v5.6.0 模块二验收测试：社媒卡片与海报直嵌 viz_editorial 商图、分组 PSD、印前出血与 product-flow 一键全套交付。"""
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
import social_cards


def _make_studio_product_photo(size: tuple[int, int] = (320, 380)) -> Image.Image:
    """合成带清晰暖米底色的深青釉陶瓷香氛瓶实拍测试图（高对比、带金属瓶盖与标签）。"""
    w, h = size
    img = Image.new("RGB", (w, h), (242, 236, 224))
    draw = ImageDraw.Draw(img)
    # 瓶身主体（深青绿）
    draw.rounded_rectangle((84, 122, 236, 326), radius=28, fill=(24, 92, 84))
    # 瓶颈
    draw.rectangle((132, 82, 188, 128), fill=(24, 92, 84))
    # 瓶盖（赤陶铜）
    draw.rounded_rectangle((124, 52, 196, 86), radius=8, fill=(178, 78, 42))
    # 瓶身贴标（柔和暖金，防内部空洞）
    draw.rounded_rectangle((108, 174, 212, 266), radius=6, fill=(208, 172, 112))
    draw.rectangle((124, 204, 196, 212), fill=(24, 92, 84))
    draw.rectangle((134, 224, 186, 230), fill=(120, 62, 36))
    return img


class V560ProductFlowAndEmbeddedChartsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. 社媒卡片直嵌 viz_editorial waterfall chart_spec + CSV data_path 自动推断，0 溢出
    def test_social_cards_embeds_viz_editorial_chart_spec_and_csv(self) -> None:
        csv_path = self.root / "channel_growth.csv"
        csv_path.write_text(
            "渠道,季度营收(万元)\n小红书,186.5\n抖音电商,242.0\n微信视频号,154.2\n线下买手店,98.4\n",
            encoding="utf-8",
        )
        spec = {
            "title": "Q4 品牌增长复盘",
            "format": "xiaohongshu",
            "style": "data-infographic",
            "palette": "editorial-slate",
            "slides": [
                {
                    "type": "data",
                    "title": "毛利变动瀑布拆解",
                    "subtitle": "从期初基准到期末净增的逐项贡献",
                    "chart_spec": {
                        "type": "waterfall",
                        "title": "Q4 毛利变动拆解（万元）",
                        "unit": "万",
                        "steps": [
                            {"label": "期初基准", "value": 420, "kind": "start"},
                            {"label": "新品溢价", "value": 135, "kind": "delta"},
                            {"label": "渠道扩量", "value": 88, "kind": "delta"},
                            {"label": "履约成本", "value": -46, "kind": "delta"},
                            {"label": "期末毛利", "value": 597, "kind": "total"},
                        ],
                    },
                    "insight": "新品溢价与渠道扩量贡献核心增量，整体毛利净增 177 万元。",
                },
                {
                    "type": "chart",
                    "title": "分渠道季度营收对比",
                    "subtitle": "直接由原始 CSV 自动推断商业图表",
                    "data_path": str(csv_path),
                    "insight": "抖音电商与小红书合计贡献超六成季度营收。",
                },
            ],
        }
        out_dir = self.root / "cards_charts"
        manifest = social_cards.build_social_cards(spec, out_dir, scale=1, pdf=True, psd=False)
        self.assertTrue(manifest["ok"])
        self.assertEqual(manifest["page_count"], 2)
        self.assertEqual(len(manifest["pngs"]), 2)
        for p_info in manifest["pages"]:
            self.assertFalse(p_info["dom_check"]["overflow"], p_info)
            self.assertTrue(Path(p_info["png"]).is_file())
            html_txt = Path(p_info["html"]).read_text(encoding="utf-8")
            self.assertIn("<svg", html_txt)
            self.assertIn("editorial-chart-box", html_txt)
        pdf_path = Path(manifest["pdf"])
        self.assertTrue(pdf_path.is_file())
        self.assertEqual(count_pdf_pages(pdf_path), 2)

    # 2. social_cards psd=True, psd_grouped=True 产出真实 lsct 图层组文件夹
    def test_social_cards_psd_grouped_flag(self) -> None:
        spec = {
            "title": "分组 PSD 卡片测试",
            "format": "xiaohongshu",
            "style": "product-showcase",
            "palette": "celadon-craft",
            "slides": [
                {
                    "type": "points",
                    "title": "三个核心卖点",
                    "items": [
                        {"title": "天然青釉", "tag": "工艺", "desc": "1280 度高温还原烧制，温润耐看。"},
                        {"title": "精准控温", "tag": "体验", "desc": "双层隔热握持舒适不烫手。"},
                    ],
                    "takeaway": "兼顾东方器物美感与现代日常实用。",
                }
            ],
        }
        out_dir = self.root / "cards_psd_grouped"
        manifest = social_cards.build_social_cards(
            spec,
            out_dir,
            scale=1,
            pdf=False,
            psd=True,
            psd_grouped=True,
        )
        self.assertTrue(manifest["ok"])
        self.assertEqual(len(manifest["psds"]), 1)
        psd_path = Path(manifest["psds"][0])
        self.assertTrue(psd_path.is_file())
        psd = PSDImage.open(psd_path)
        self.assertTrue(any(layer.kind == "group" for layer in psd), [layer.kind for layer in psd])

    # 3. poster_factory event-poster 内嵌 bar_ranked 商图 + psd_grouped + 3mm 印前出血
    def test_poster_factory_embeds_viz_editorial_chart_and_prepress(self) -> None:
        spec = {
            "template": "event-poster",
            "eyebrow": "2026 年度消费洞察峰会",
            "title": "重构新消费增长曲线",
            "subtitle": "汇聚一线品牌主理人与数据科学家，解析核心品类的复购与渠道跃迁。",
            "brand": "清禾研究院",
            "cta": "扫码锁定现场席位",
            "palette": "warm-editorial",
            "chart_spec": {
                "type": "bar_ranked",
                "title": "重点品类年度复购率排名（%）",
                "unit": "%",
                "labels": ["精品香氛", "手冲器具", "天然洗护", "轻户外装"],
                "values": [64.2, 58.7, 51.4, 44.8],
            },
        }
        out_dir = self.root / "event_chart_prepress"
        res = poster_factory.build_poster_package(
            spec,
            out_dir,
            sizes="1080x1350",
            formats=("html", "png", "psd"),
            scale=1.0,
            strict_aesthetic=True,
            psd_grouped=True,
            bleed_mm=3.0,
            crop_marks=True,
        )
        self.assertTrue(res["ok"], res)
        src_html = Path(res["source_html"]).read_text(encoding="utf-8")
        self.assertIn('data-yf-layer="数据图表"', src_html)
        self.assertIn("<svg", src_html)

        png_path = out_dir / "poster-1080x1350.png"
        psd_path = out_dir / "poster-1080x1350.psd"
        pre_pdf = out_dir / "poster-1080x1350-prepress.pdf"
        pre_png = out_dir / "poster-1080x1350-prepress.png"
        self.assertTrue(png_path.is_file())
        self.assertTrue(psd_path.is_file())
        self.assertTrue(pre_pdf.is_file())
        self.assertTrue(pre_png.is_file())

        psd = PSDImage.open(psd_path)
        self.assertTrue(any(layer.kind == "group" for layer in psd), [layer.kind for layer in psd])
        self.assertEqual(count_pdf_pages(pre_pdf), 1)

    # 4. run_product_flow 端到端全套交付（抠图+实景阴影+抽色+海报PNG/PDF/分组PSD/印前PDF+3页小红书卡片）
    def test_product_flow_end_to_end_cutout_shadow_poster_and_cards(self) -> None:
        src_photo = self.root / "celadon_bottle.png"
        _make_studio_product_photo().save(src_photo)

        out_dir = self.root / "product_flow_e2e"
        res = poster_factory.run_product_flow(
            src_photo,
            out_dir,
            brand="清禾器物",
            title="青釉扩香瓶 S1",
            subtitle="1280℃ 龙泉青釉烧制，以克制线条承载东方木质调香氛。",
            highlights=["高温还原青釉质感", "天然植物精油缓释 90 天", "可替换内胆环保设计"],
            price_tag="¥399 首发价",
            cta="立即预约首发礼盒",
            scale=1.5,
        )
        self.assertTrue(res["ok"], res)

        cutout_path = Path(res["product_cutout"])
        hero_path = Path(res["product_hero_scene"])
        theme_path = Path(res["extracted_theme"])
        self.assertTrue(cutout_path.is_file())
        self.assertTrue(hero_path.is_file())
        self.assertTrue(theme_path.is_file())
        with Image.open(hero_path) as him:
            self.assertEqual(him.size, (960, 1080))

        poster_outputs = [Path(p) for p in res["poster"]["outputs"]]
        by_name = {p.name: p for p in poster_outputs}
        self.assertTrue(any(n.endswith(".png") and not n.endswith("-prepress.png") for n in by_name), by_name)
        self.assertTrue(any(n.endswith(".pdf") and not n.endswith("-prepress.pdf") for n in by_name), by_name)
        psd_files = [p for n, p in by_name.items() if n.endswith(".psd")]
        pre_pdfs = [p for n, p in by_name.items() if n.endswith("-prepress.pdf")]
        self.assertEqual(len(psd_files), 1)
        self.assertEqual(len(pre_pdfs), 1)

        psd = PSDImage.open(psd_files[0])
        self.assertTrue(any(layer.kind == "group" for layer in psd))
        self.assertEqual(count_pdf_pages(pre_pdfs[0]), 1)

        cards = res["cards"]
        self.assertIsNotNone(cards)
        self.assertTrue(cards["ok"])
        self.assertEqual(cards["page_count"], 3)
        for p_info in cards["pages"]:
            self.assertFalse(p_info["dom_check"]["overflow"], p_info)
            self.assertTrue(Path(p_info["png"]).is_file())

    # 5. CLI 子进程实测 poster_factory.py product-flow ... --no-cards --scale 1 --json
    def test_poster_factory_cli_product_flow_json(self) -> None:
        src_photo = self.root / "cli_bottle.png"
        _make_studio_product_photo().save(src_photo)
        out_dir = self.root / "cli_pf_out"

        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "poster_factory.py"),
                "product-flow",
                str(src_photo),
                "--out-dir",
                str(out_dir),
                "--brand",
                "清禾器物",
                "--title",
                "青釉扩香瓶",
                "--highlights",
                "龙泉青釉|植物缓释|可替换内胆",
                "--price-tag",
                "¥399",
                "--no-cards",
                "--scale",
                "1",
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
        self.assertIsNone(data["cards"])
        self.assertTrue(Path(data["product_cutout"]).is_file())
        self.assertTrue(Path(data["product_hero_scene"]).is_file())

    # 6. yf_design.py factory product-flow -h 透传正常
    def test_yf_design_factory_product_flow_passthrough(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "yf_design.py"),
                "factory",
                "product-flow",
                "-h",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("--out-dir", proc.stdout)
        self.assertIn("--bleed-mm", proc.stdout)
        self.assertIn("--no-cards", proc.stdout)


if __name__ == "__main__":
    unittest.main()
