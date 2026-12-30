"""v5.42.0 Pillar 3 端到端测试：海报/社媒卡片几何防爆框审计、DOM 缩字自愈与 SARIF 2.1.0 导出。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _poster_audit
import poster
import social_cards
from _common import open_browser


def _assert_valid_sarif(test_case: unittest.TestCase, path: Path, *, min_results: int = 0) -> dict:
    test_case.assertTrue(path.is_file(), f"SARIF 文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    test_case.assertEqual(data.get("version"), "2.1.0")
    test_case.assertIn("sarif-2.1.0", str(data.get("$schema", "")))
    runs = data.get("runs")
    test_case.assertIsInstance(runs, list)
    test_case.assertGreaterEqual(len(runs), 1)
    results = runs[0].get("results", [])
    test_case.assertGreaterEqual(len(results), min_results)
    return data


class V5420PosterCardsAutofitTests(unittest.TestCase):
    def test_01_poster_overflow_autofit_and_sarif(self) -> None:
        """① 超长标题爆框海报：auto_fit=False 抛 CanvasError；auto_fit=True 自动缩字渲染 PNG 且 error_count == 0。"""
        html = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { width: 600px; height: 400px; overflow: hidden; background: #f4efe6; color: #1b1917; font-family: sans-serif; }
  [data-yf-poster] { position: relative; width: 600px; height: 400px; padding: 32px; background: #f4efe6; }
  .headline {
    width: 536px;
    height: 120px;
    overflow: hidden;
    font-size: 64px;
    line-height: 1.35;
    font-weight: 700;
    color: #1b1917;
  }
</style>
</head>
<body>
  <main data-yf-poster>
    <h1 class="headline" data-yf-edit="title">商业视觉与排版几何防爆框自动化设计系统发布指南</h1>
  </main>
</body>
</html>"""
        size = poster.Size(600, 400, "px")
        with self.assertRaises(poster.CanvasError):
            poster.render(html, size, ("png",), auto_fit=False)

        with tempfile.TemporaryDirectory(prefix="yf-v5420-poster-") as td:
            sarif_path = Path(td) / "poster_audit.sarif.json"
            report: dict = {}
            outputs = poster.render(
                html,
                size,
                ("png",),
                report=report,
                auto_fit=True,
                min_font_px=12.0,
                sarif_out=sarif_path,
                source_path="overflow_poster.html",
            )
            self.assertIn("png", outputs)
            self.assertGreater(len(outputs["png"]), 1000)
            self.assertIn("auto_fit", report)
            self.assertTrue(report["auto_fit"]["applied"], report["auto_fit"])
            self.assertEqual(report["auto_fit"]["after"]["error_count"], 0, report["auto_fit"]["after"])
            _assert_valid_sarif(self, sarif_path, min_results=0)

    def test_02_poster_overlap_detection_pst002(self) -> None:
        """② 元素互撞场景检出 PST002-ELEMENT-OVERLAP，并忽略全画布装饰背景图。"""
        html = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  [data-yf-poster] { position: relative; width: 600px; height: 400px; background: #fffdf8; }
  .bg-decor {
    position: absolute; inset: 0; width: 600px; height: 400px;
    pointer-events: none; z-index: -1;
  }
  .a {
    position: absolute; left: 40px; top: 40px; width: 300px; height: 100px;
    font-size: 28px; background: rgba(200,100,80,0.1);
  }
  .b {
    position: absolute; left: 160px; top: 70px; width: 300px; height: 100px;
    font-size: 28px; background: rgba(80,100,200,0.1);
  }
</style>
</head>
<body>
  <main data-yf-poster>
    <img class="bg-decor" alt="bg" src="data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='600' height='400'><rect width='600' height='400' fill='%23f7f2e8'/></svg>">
    <div class="a" data-yf-edit="field_a">标题文本区域 A</div>
    <div class="b" data-yf-edit="field_b">重叠文本区域 B</div>
  </main>
</body>
</html>"""
        with open_browser() as browser:
            page = browser.new_page(viewport={"width": 600, "height": 400}, offline=True)
            try:
                page.set_content(html, wait_until="load")
                audit = _poster_audit.audit_poster_geometry(page)
                codes = [item["code"] for item in audit["issues"]]
                self.assertIn("PST002-ELEMENT-OVERLAP", codes, audit)
                self.assertGreaterEqual(audit["warning_count"], 1)
                self.assertFalse(any("bg" in str(item.get("field", "")) for item in audit["issues"]))
            finally:
                page.close()

    def test_03_social_cards_autofit_and_sarif(self) -> None:
        """③ 超长文案固定尺寸 social_cards：auto_fit=False 检出 PST001；auto_fit=True 自愈收敛并导出 SARIF 2.1.0。"""
        long_desc = (
            "这是一段用于压力测试几何防爆框与 DOM 自动缩字自愈机制的密集说明文案，"
            "详细拆解固定竖屏卡片在高信息密度下如何通过渐进缩字与行高微调保持版面完整不裁切。"
        ) * 5
        spec = {
            "title": "几何防爆框压力测试",
            "format": "xiaohongshu",
            "style": "editorial-magazine",
            "slides": [
                {
                    "type": "points",
                    "kicker": "压力测试",
                    "title": "高密度长文案卡片的几何防爆框与自动缩字收敛机制实测验证",
                    "items": [
                        {"title": "要点一：几何溢出检测", "desc": long_desc},
                        {"title": "要点二：行高与字号收敛", "desc": long_desc},
                        {"title": "要点三：SARIF 报告导出", "desc": long_desc},
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5420-cards-") as td:
            root = Path(td)
            sarif_fail = root / "cards_fail.sarif.json"
            manifest_no_fit = social_cards.render_cards_deck(
                spec,
                root / "out_no_fit",
                export_pdf=False,
                auto_fit=False,
                sarif_out=sarif_fail,
            )
            self.assertIn("layout_audit", manifest_no_fit)
            self.assertGreater(manifest_no_fit["layout_audit"]["error_count"], 0, manifest_no_fit["layout_audit"])
            codes_fail = [item["code"] for item in manifest_no_fit["layout_audit"]["issues"]]
            self.assertIn("PST001-TEXT-CLIPPED", codes_fail)
            _assert_valid_sarif(self, sarif_fail, min_results=1)

            with self.assertRaises(RuntimeError):
                social_cards.render_cards_deck(
                    spec,
                    root / "out_strict_fail",
                    export_pdf=False,
                    auto_fit=False,
                    strict_layout=True,
                )

            sarif_ok = root / "cards_autofit.sarif.json"
            manifest_fit = social_cards.render_cards_deck(
                spec,
                root / "out_autofit",
                export_pdf=False,
                auto_fit=True,
                sarif_out=sarif_ok,
            )
            self.assertIn("layout_audit", manifest_fit)
            self.assertLessEqual(
                manifest_fit["layout_audit"]["error_count"],
                manifest_no_fit["layout_audit"]["error_count"],
            )
            self.assertTrue(manifest_fit["pages"][0]["overflow_fixed"] or manifest_fit["layout_audit"]["error_count"] == 0)
            _assert_valid_sarif(self, sarif_ok, min_results=0)


if __name__ == "__main__":
    unittest.main()
