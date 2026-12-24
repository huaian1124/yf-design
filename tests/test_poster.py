import base64
from io import BytesIO, StringIO
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "yf-design"
sys.path.insert(0, str(SKILL / "scripts"))

from poster import build_html, parse_size, render


PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aFpkAAAAASUVORK5CYII="
)


class PosterTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.project = Path(work.name)
        self.source = self.project / "poster.html"
        self.asset = self.project / "花朵 图.png"
        self.asset.write_bytes(PIXEL)
        self.size = parse_size("1080x1350")

    def draft(self, body, styles=""):
        self.source.write_text(
            f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f"<style>{styles}</style></head><body><main data-yf-poster>{body}</main></body></html>",
            encoding="utf-8",
        )

    def test_embeds_images_and_keeps_chinese_text_when_rebuilt(self):
        self.draft(
            '<h1 data-yf-edit="标题">入夜见花 &amp; 夜游</h1><img src="花朵 图.png" alt="昙花">',
            "main { background-image: url('花朵 图.png'); }",
        )
        content = build_html(self.source, self.size)
        self.assertEqual(content.count("data:image/png;base64,"), 2)
        self.assertIn("入夜见花 &amp; 夜游", content)
        self.assertNotIn("花朵 图.png", content)
        self.source.write_text(content, encoding="utf-8")
        again = build_html(self.source, parse_size("1080x1080"))
        self.assertEqual(again.count('id="yf-image-editor"'), 1)
        self.assertIn("--yf-height:1080px", again)
        self.assertNotIn("--yf-height:1350px", again)

    def test_keeps_project_assets_local(self):
        for invalid in ("https://example.org/flower.png", "../flower.png", "file:///C:/flower.png"):
            with self.subTest(invalid=invalid):
                self.draft(f'<img alt="" src="{invalid}">')
                with self.assertRaises(ValueError):
                    build_html(self.source, self.size)

    def test_disallows_arbitrary_scripts_and_remote_css(self):
        self.draft('<img src="data:image/png">')
        with self.assertRaises(ValueError):
            build_html(self.source, self.size)
        self.draft('<a href="#menu">目录</a>')
        self.assertIn('href="#menu"', build_html(self.source, self.size))
        self.draft('<a href="https://example.org/">外链</a>')
        with self.assertRaises(ValueError):
            build_html(self.source, self.size)
        self.draft("<script>console.log(1)</script>")
        with self.assertRaises(ValueError):
            build_html(self.source, self.size)
        self.draft("<h1>夜游</h1>", '@import "https://example.org/extra.css";')
        with self.assertRaises(ValueError):
            build_html(self.source, self.size)

    def test_psd_preserves_chinese_names_and_the_composed_image(self):
        try:
            import playwright.sync_api
            from PIL import Image, ImageChops
            from psd_tools import PSDImage
        except ImportError:
            self.skipTest("需要可运行的 Playwright 和 psd-tools")

        self.draft(
            '<h1 data-yf-edit="标题" data-yf-layer="文字">入夜</h1>'
            '<div class="hero" data-yf-layer="主视觉"></div>',
            "main {background:#122720;position:relative}"
            "h1 {position:absolute;left:18px;top:14px;margin:0;color:#fff;font:38px sans-serif}"
            ".hero {position:absolute;left:110px;top:65px;width:90px;height:70px;background:#bf845f}",
        )
        size = parse_size("280x210")
        output = render(build_html(self.source, size), size, ("png", "psd"))
        psd = PSDImage.open(BytesIO(output["psd"]))
        self.assertEqual(psd.size, (280, 210))
        self.assertEqual([layer.name for layer in psd], ["背景", "文字", "主视觉"])
        self.assertLess(psd[1].width, psd.width)
        with Image.open(BytesIO(output["png"])) as reference:
            difference = ImageChops.difference(reference.convert("RGB"), psd.composite(force=True).convert("RGB"))
        self.assertLessEqual(max(high for _, high in difference.getextrema()), 2)

    def test_batch_exports_each_size_and_matches_single_render(self):
        from PIL import Image

        self.draft('<h1 data-yf-edit="title">海报</h1>')
        out = self.project / "batch"
        result = subprocess.run([sys.executable, str(SKILL / "scripts/poster.py"), str(self.source),
                                 "--sizes", "280x210,300x260", "--formats", "html,png",
                                 "--out-dir", str(out)], capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        for label in ("280x210", "300x260"):
            size = parse_size(label)
            html = build_html(self.source, size)
            self.assertEqual((out / f"poster-{label}.html").read_text(encoding="utf-8"), html)
            with Image.open(out / f"poster-{label}.png") as image:
                with Image.open(BytesIO(render(html, size, ("png",))["png"])) as single:
                    self.assertEqual(image.tobytes(), single.tobytes())


    def test_batch_compilation_reads_each_asset_once(self):
        from contextlib import redirect_stdout
        from unittest.mock import patch
        import poster

        self.draft('<img src="花朵 图.png" alt="花朵">')
        reads = []
        real_read = Path.read_bytes
        def count_read(path):
            if path == self.asset:
                reads.append(path)
            return real_read(path)

        out = self.project / "batch"
        with (patch.object(sys, "argv", ["poster.py", str(self.source), "--sizes", "280x210,300x260",
                                          "--formats", "html", "--out-dir", str(out)]),
              patch.object(Path, "read_bytes", count_read), redirect_stdout(StringIO())):
            poster.main()
        self.assertEqual(len(reads), 1)
        for label in ("280x210", "300x260"):
            self.assertEqual((out / f"poster-{label}.html").read_text(encoding="utf-8"),
                             build_html(self.source, parse_size(label)))


    def test_json_keeps_canvas_issue_details_and_cli_exit_status(self):
        import json
        self.draft('<h1 data-yf-edit="title" style="margin:0;position:absolute;left:300px">海报</h1>')
        result = subprocess.run([sys.executable, str(SKILL / "scripts/poster.py"), str(self.source),
                                 "--size", "280x210", "--formats", "png", "--json"],
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outputs"], [])
        self.assertEqual(report["issues"][0]["code"], "text-outside")
        self.assertEqual(report["issues"][0]["field"], "title")
        self.assertEqual(report["issues"][0]["size"], "280x210")


    def test_psd_clips_safe_layers_and_preserves_effect_overflow(self):
        from PIL import ImageChops
        from psd_tools import PSDImage

        self.draft('<h1 data-yf-edit="标题">夜间观测</h1><span data-yf-layer="阴影块"></span>',
                   "main{background:#14221b;position:relative}"
                   "h1{position:absolute;left:12px;top:18px;margin:0;font:22px sans-serif;color:white}"
                   "span{position:absolute;top:75px;left:180px;width:38px;height:30px;background:#84c273;"
                   "box-shadow:-24px 18px 16px #fff9}")
        size = parse_size("300x230")
        html = build_html(self.source, size)
        report = {}
        clipped = render(html, size, ("png", "psd"), report=report)
        full = render(html, size, ("png", "psd"), full_psd_capture=True)
        self.assertGreater(report["psd"]["clipped_layers"], 0)
        self.assertGreater(report["psd"]["full_layers"], 0)
        self.assertLess(report["psd"]["capture_pixels"], size.width * size.height * 2)
        first, second = (PSDImage.open(BytesIO(item["psd"])) for item in (clipped, full))
        self.assertEqual(len(first), len(second))
        for a, b in zip(first, second):
            self.assertEqual((a.name, a.bbox), (b.name, b.bbox))
            difference = ImageChops.difference(a.topil(), b.topil())
            self.assertLessEqual(max(hi for lo, hi in difference.getextrema()), 1)


    def test_psd_uses_validated_preview_without_recomposing_on_save(self):
        from PIL import Image, ImageChops
        from psd_tools import PSDImage
        from unittest.mock import patch

        self.draft('<h1 style="font:24px sans-serif;color:white">合成预览</h1>', "main{background:#222}")
        size = parse_size("240x160")
        with patch("psd_tools.composite.composite", side_effect=AssertionError("重复合成 PSD 预览")):
            output = render(build_html(self.source, size), size, ("png", "psd"))
        saved = PSDImage.open(BytesIO(output["psd"]))
        with Image.open(BytesIO(output["png"])) as png:
            preview = ImageChops.difference(png.convert("RGB"), saved.topil().convert("RGB"))
        self.assertLessEqual(max(high for _, high in preview.getextrema()), 2)


if __name__ == "__main__":
    unittest.main()
