"""yf-image v2.0.0 全链路单测：OKLCH 策展色板、参考图抽色、同心圆角、2K/PSD 倍率、Anti-Slop + WCAG 与灰度分层审计。"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageChops, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import aesthetic_audit
import extract_palette
import palette
import poster
from poster import build_html, parse_scale, parse_size, render


class V200AestheticsAnd2KTests(unittest.TestCase):
    def setUp(self) -> None:
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "poster.html"

    def _draft(self, body: str, styles: str = "", attrs: str = "") -> Path:
        self.source.write_text(
            f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f"<style>{styles}</style></head><body><main data-yf-poster {attrs}>{body}</main></body></html>",
            encoding="utf-8",
        )
        return self.source

    def test_rebuild_preserves_user_theme_and_font(self):
        self._draft('<span data-yf-edit="标题">原稿</span>',
                    attrs='data-yf-palette="warm-editorial" data-yf-font="editorial-tech"')
        theme = self.root / "theme.json"
        theme.write_text(json.dumps({"bg":"#123456", "ink":"#fcfcfc", "accent":"#abc",
                                     "polarity":"dark", "font_style":"literary",
                                     "palette_source":"PRIVATE-FILE.jpg"}), encoding="utf-8")
        html = build_html(self.source, parse_size("400x500"), theme_path=theme)
        self.assertNotIn("PRIVATE-FILE", html)
        self.assertIn(palette.FONT_PRESETS["literary"]["display"], html)
        theme.unlink()
        self.source.write_text(html.replace("原稿", "新标题"), encoding="utf-8")
        again = build_html(self.source, parse_size("450x600"))
        self.assertIn("新标题", again)
        self.assertIn("--bg:#123456;", again)
        self.assertIn(palette.FONT_PRESETS["literary"]["display"], again)
        self.assertIn("--yf-width:450px", again)
        self.assertEqual(again.count('name="yf-image-theme"'), 1)
        self.source.write_text(again.replace("#123456", "red;display:none"), encoding="utf-8")
        with self.assertRaises(ValueError):
            build_html(self.source, parse_size("400x500"))
        self.source.write_text(again, encoding="utf-8")
        changed = build_html(self.source, parse_size("400x500"), palette_name="ink-studio", font_style="academic")
        self.assertIn("--bg:#151311;", changed)
        self.assertNotIn("--bg:#123456;", changed)
        self.source.write_text(changed, encoding="utf-8")
        rebuilt = build_html(self.source, parse_size("400x500"))
        self.assertIn("--bg:#151311;", rebuilt)
        self.assertIn(palette.FONT_PRESETS["academic"]["display"], rebuilt)
        self.assertEqual(rebuilt.count('id="yf-image-editor"'), 1)

    def test_browser_saved_html_keeps_palette_after_edit(self):
        self._draft('<h1 data-yf-edit="标题">原标题</h1>', 'main{background:var(--bg)}')
        size = parse_size("480x600")
        html = build_html(self.source, size, palette_name="celadon-craft", font_style="poster-bold")
        saved = self.root / "edited.html"
        with poster.open_browser() as browser:
            page = browser.new_page(offline=True)
            page.set_content(html)
            page.locator("[data-yf-toggle]").click(timeout=4000)
            page.locator("[data-yf-edit]").fill("修改后的标题")
            with page.expect_download(timeout=4000) as download:
                page.locator("[data-yf-save]").click()
            download.value.save_as(saved)
            before = page.locator("main").evaluate("el => getComputedStyle(el).backgroundColor")
            rebuilt = build_html(saved, size)
            page.set_content(rebuilt)
            self.assertEqual(page.locator("[data-yf-edit]").inner_text(), "修改后的标题")
            self.assertEqual(page.locator("main").evaluate("el => getComputedStyle(el).backgroundColor"), before)
            self.assertIn(palette.FONT_PRESETS["poster-bold"]["display"], rebuilt)
            self.assertEqual(page.locator("[data-yf-toggle]").get_attribute("aria-pressed"), "false")

    def test_theme_accepts_colors_only(self):
        theme = self.root / "theme.json"
        for raw in ([], {"ink": "red;display:none"}, {"bg": 123}, {"palette": []},
                    {"accent": "#invalid"}, {"polarity": "wrong"}):
            with self.subTest(raw=raw):
                theme.write_text(json.dumps(raw), encoding="utf-8")
                with self.assertRaises(ValueError):
                    palette.resolve_theme(theme_path=theme)
        theme.write_text('{"ink":"#123","bg":"fafafa"}', encoding="utf-8")
        self.assertEqual(palette.resolve_theme(theme_path=theme)["bg"], "#fafafa")

    def test_outputs_must_preserve_sources_and_themes(self):
        self.source = self.root / "poster-1080x1350.html"
        self._draft("源稿")
        theme = self.root / "theme.json"
        theme.write_bytes(b"{}")
        for args, path in ((["--out-dir", str(self.root)], self.source),
                           (["--theme", str(theme), "--report", str(theme)], theme)):
            with self.subTest(path=path):
                before = path.read_bytes()
                with self.assertRaises(SystemExit):
                    poster.main([str(self.source), "--formats", "html", *args])
                self.assertEqual(path.read_bytes(), before)
        ref = self.root / "poster-1080x1350.png"
        self._draft(f'<img src="{ref.name}">')
        Image.new("RGB", (32, 32), "white").save(ref)
        before = ref.read_bytes()
        with self.assertRaisesRegex(ValueError, "素材"):
            poster.main([str(self.source), "--formats", "png", "--out-dir", str(self.root)])
        with self.assertRaises(ValueError):
            aesthetic_audit.audit_targets([ref], out_sheet=ref)
        with self.assertRaises(SystemExit):
            extract_palette.main([str(ref), "--out", str(ref)])
        self.assertEqual(ref.read_bytes(), before)

    def test_contrast_threshold_and_translucent_text(self):
        size = parse_size("360x200")
        self._draft('<p data-yf-edit="临界" style="color:#767776">边界</p>'
                    '<p data-yf-edit="透明" style="color:rgba(0,0,0,0.2)">浅字</p>'
                    '<p data-yf-edit="底色" style="background:#222;color:#111">深色底</p>'
                    '<p data-yf-edit="正常">深字</p>', 'main{background:white;padding:20px;color:black}')
        report = {}
        render(build_html(self.source, size), size, ("png",), audit_aesthetic=True, report=report)
        issues = report["aesthetic"]["blocking_issues"]
        self.assertEqual({i["field"] for i in issues}, {"临界", "透明", "底色"})
        self.assertTrue(all(i["contrast"] < 4.5 for i in issues))

    def test_all_seven_curated_palettes_have_zero_tailwind_hexes_and_tinted_shadows(self) -> None:
        self.assertEqual(len(palette.CURATED_PALETTES), 7)
        for name in palette.CURATED_PALETTES:
            th = palette.resolve_theme(palette_name=name)
            self.assertIsNotNone(th)
            all_hex = [th["bg"], th["ink"], th["accent"], th["shadow_tint"]]
            all_hex.extend(th["accent_scale"].values())
            all_hex.extend(th["neutral_scale"].values())
            self.assertEqual(palette.detect_tailwind_hexes(all_hex), [], f"{name} 命中 Tailwind 原值")
            self.assertNotEqual(th["shadow_tint"].upper(), "#000000")
            self.assertIn("rgba(", th["shadow_soft"])

    def test_extract_palette_avoids_tailwind_and_reads_real_example_photo(self) -> None:
        # 1. 刻意用 Tailwind slate-900 + orange-600 构造参考图，验证自动避开禁用色
        ref = self.root / "tw_ref.png"
        im = Image.new("RGB", (320, 200), (15, 23, 42))
        ImageDraw.Draw(im).rectangle((30, 30, 180, 130), fill=(234, 88, 12))
        im.save(ref)
        out_theme = self.root / "theme.json"
        rc = extract_palette.main([str(ref), "--out", str(out_theme), "--title", "策展参考", "--compact"])
        self.assertEqual(rc, 0)
        theme = json.loads(out_theme.read_text(encoding="utf-8"))
        self.assertEqual(theme["polarity"], "dark")
        self.assertEqual(palette.detect_tailwind_hexes([theme["bg"], theme["ink"], theme["accent"]]), [])

        # 2. 真实《入夜见花》主视觉抽色
        example_jpg = REPO / "examples" / "night-bloom.jpg"
        if example_jpg.is_file():
            dna = extract_palette.extract_visual_dna(example_jpg)
            self.assertTrue(dna["ok"])
            self.assertEqual(dna["polarity"], "dark")
            t = dna["theme"]
            self.assertEqual(palette.detect_tailwind_hexes([t["bg"], t["ink"], t["accent"]]), [])

    def test_size_aliases_concentric_radius_and_theme_injection(self) -> None:
        self.assertEqual((parse_size("2k-portrait").width, parse_size("2k-portrait").height), (1620, 2160))
        self.assertEqual((parse_size("2k-square").width, parse_size("2k-square").height), (2048, 2048))
        self.assertEqual((parse_size("2k-landscape").width, parse_size("2k-landscape").height), (2560, 1440))
        self.assertEqual((parse_size("a4").width, parse_size("a4").height, parse_size("a4").unit), (210, 297, "mm"))
        self.assertEqual(parse_scale("2"), 2.0)

        self._draft(
            '<div class="r-concentric-wrap"><h1 data-yf-edit="标题">入夜见花</h1></div>',
            "main{background:var(--bg);color:var(--ink)}",
            attrs='data-yf-palette="warm-editorial" data-yf-font="editorial-tech"',
        )
        html = build_html(self.source, parse_size("1080x1350"))
        self.assertIn("--r-inner:max(0px,calc(var(--r-outer) - var(--r-pad)))", html)
        self.assertIn("--bg:#F6F2EA;", html)
        self.assertIn("--accent:#B84A27;", html)
        self.assertIn("--shadow-tint:", html)
        self.assertIn("Noto Serif SC", html)

    def test_aesthetic_audit_grayscale_span_and_compare_sheet(self) -> None:
        flat_png = self.root / "flat_gray.png"
        sharp_png = self.root / "sharp_poster.png"
        # 极低反差发灰图（P99 - P01 = 20 < 110）
        im_flat = Image.new("RGB", (300, 400), (125, 125, 125))
        ImageDraw.Draw(im_flat).rectangle((40, 40, 260, 160), fill=(145, 145, 145))
        im_flat.save(flat_png)
        # 清晰高反差图（深松绿底 + 暖白主标）
        im_sharp = Image.new("RGB", (300, 400), (19, 37, 30))
        ImageDraw.Draw(im_sharp).rectangle((30, 40, 270, 160), fill=(246, 242, 234))
        im_sharp.save(sharp_png)

        res_flat = aesthetic_audit.audit_targets([flat_png], out_sheet=self.root / "flat-cmp.png")
        self.assertFalse(res_flat["ok"])
        self.assertFalse(res_flat["all_clear_hierarchy"])
        self.assertLess(res_flat["min_span"], 110)

        res_sharp = aesthetic_audit.audit_targets([sharp_png], out_sheet=self.root / "sharp-cmp.png")
        self.assertTrue(res_sharp["ok"])
        self.assertTrue(res_sharp["all_clear_hierarchy"])
        self.assertGreaterEqual(res_sharp["min_span"], 180)
        self.assertTrue((self.root / "sharp-cmp.png").is_file())

    def test_strict_aesthetic_catches_slop_and_low_wcag_contrast_while_clean_poster_passes(self) -> None:
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            self.skipTest("需要 Playwright 才能运行浏览器渲染与 WCAG 对比度实测。")

        # 1. 故意构造含 Tailwind 三原值、AI 紫蓝双色、Emoji 刷屏、假人名、DEMO 痕迹、文字墙、极低对比度文字的海报
        self._draft(
            '<h1 data-yf-edit="标题" style="position:absolute;left:24px;top:24px;margin:0;font:28px sans-serif;color:#1E293B">🚀💡🎯 DEMO Sarah Chen</h1>'
            '<p data-yf-edit="正文" style="position:absolute;left:24px;top:90px;width:340px;margin:0;font:16px sans-serif;color:#6366F1">'
            + "这是一段高密度文字墙用来验证海报字数超载拦截。" * 10
            + "</p>"
            '<span data-yf-edit="紫标" style="position:absolute;left:24px;top:360px;font:16px sans-serif;color:#A855F7">Acme Corp</span>',
            "main{background:#0F172A;position:relative;border:2px solid #EA580C}",
        )
        size = parse_size("400x440")
        report: dict = {}
        render(build_html(self.source, size), size, ("png",), report=report, audit_aesthetic=True)
        flags = set(report["aesthetic"]["flags"])
        for expected in (
            "tailwind-default-palette",
            "ai-purple-gradient",
            "tool-or-demo-leak",
            "ai-cliche-names",
            "emoji-spam",
            "wall-of-text",
            "low-contrast-text",
        ):
            self.assertIn(expected, flags, f"未捕获 {expected}，实得 {flags}")
        self.assertFalse(report["aesthetic"]["ok"])

        # 2. 干净策展海报（暖宣纸×深暖墨×赤陶 + 工程符号不误伤 Emoji）零阻断零警告通过
        self._draft(
            '<h1 data-yf-edit="标题" style="position:absolute;left:28px;top:28px;margin:0;font:36px var(--font-display);color:var(--ink)">秋日植物图鉴</h1>'
            '<p data-yf-edit="信息" style="position:absolute;left:28px;top:100px;margin:0;font:20px var(--font-sans);color:var(--ink)">09.20 · 温室 26℃ · ≥95% 覆盖</p>',
            "main{background:var(--bg);position:relative}",
            attrs='data-yf-palette="warm-editorial" data-yf-font="editorial-tech"',
        )
        clean_report: dict = {}
        render(build_html(self.source, size), size, ("png",), report=clean_report, strict_aesthetic=True)
        self.assertTrue(clean_report["aesthetic"]["ok"], clean_report["aesthetic"])
        self.assertEqual(clean_report["aesthetic"]["flags"], [])
        self.assertEqual(clean_report["aesthetic"]["warnings"], [])

    def test_scale_2x_exports_true_2k_png_and_aligned_clipped_psd(self) -> None:
        try:
            import playwright.sync_api  # noqa: F401
            from psd_tools import PSDImage
        except ImportError:
            self.skipTest("2x 真 2K 分层 PSD 实测需要 Playwright 与 psd-tools。")

        self._draft(
            '<h1 data-yf-edit="标题" data-yf-layer="主标题">入夜见花</h1>'
            '<div class="card" data-yf-layer="赤陶色块"></div>',
            "main{background:var(--bg);position:relative}"
            "h1{position:absolute;left:24px;top:22px;margin:0;color:var(--ink);font:36px sans-serif}"
            ".card{position:absolute;left:120px;top:100px;width:120px;height:80px;background:var(--accent)}",
            attrs='data-yf-palette="botanical-night"',
        )
        size = parse_size("320x240")
        report: dict = {}
        out = render(build_html(self.source, size), size, ("png", "psd"), report=report, scale=2.0)
        with Image.open(BytesIO(out["png"])) as png_im:
            self.assertEqual(png_im.size, (640, 480))
            psd = PSDImage.open(BytesIO(out["psd"]))
            self.assertEqual(psd.size, (640, 480))
            self.assertEqual([layer.name for layer in psd], ["背景", "主标题", "赤陶色块"])
            self.assertGreater(report["psd"]["clipped_layers"], 0)
            self.assertEqual(report["psd"]["scale"], 2.0)
            diff = ImageChops.difference(png_im.convert("RGB"), psd.composite(force=True).convert("RGB"))
            self.assertLessEqual(max(hi for _, hi in diff.getextrema()), 2)


if __name__ == "__main__":
    unittest.main()
