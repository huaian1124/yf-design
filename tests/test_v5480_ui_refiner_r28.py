"""Tests for yf-design v5.48.0 Pillar 4: ui_refiner R26-R28 auto-healing closure."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ui_refiner  # noqa: E402


class TestUiRefinerR26R28(unittest.TestCase):
    def test_r26_r27_r28_html_healing(self) -> None:
        html_src = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>R26-R28 Demo</title>
  <style>
    @font-face {
      font-family: "CustomSans";
      src: url("custom.woff2") format("woff2");
    }
    @font-face {
      font-family: "AlreadySwap";
      src: url("swap.woff2") format("woff2");
      font-display: optional;
    }
    .btn-no-outline:focus { outline: none; }
    .btn-zero-outline:focus { outline: 0; }
    .btn-shadow:focus { outline: none; box-shadow: 0 0 0 3px #1F5E51; }
    .btn-thin:focus { outline: 1px solid #1F5E51; }
  </style>
</head>
<body>
  <main>
    <h1>Demo</h1>
    <button style="width: 16px; height: 18px;">Tiny</button>
    <div role="button" style="width: 12px; height: 20px;">RoleBtn</div>
    <img src="bare.png" alt="bare">
    <img src="sized.png" width="400" height="300" alt="sized">
    <img src="ratio.png" style="aspect-ratio: 4/3;" alt="ratio">
    <video src="clip.mp4"></video>
    <iframe src="embed.html" title="embed"></iframe>
  </main>
</body>
</html>
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.html"
            out = Path(tmp) / "out.html"
            src.write_text(html_src, encoding="utf-8")
            res = ui_refiner.refine_ui_file(src, out, palette_name="warm-editorial")
            stats = res["stats"]
            refined = out.read_text(encoding="utf-8")

            # R26: target-size CSS injected and inline <24px clamped to 24px
            self.assertIn(
                'button, [role="button"], input[type="button"], input[type="submit"], input[type="reset"], select { min-width: 24px; min-height: 24px; }',
                refined,
            )
            self.assertEqual(stats["r26_target_size_fixed"], 4)
            self.assertIn("width: 24px", refined)
            self.assertIn("height: 24px", refined)

            # R27: :focus-visible outline: 2px, destructive outline stripped, 1px upgraded to 2px
            self.assertIn("outline: 2px solid var(--yf-focus-ring);\n  outline-offset: 2px;", refined)
            self.assertEqual(stats["r27_focus_appearance_fixed"], 3)
            self.assertIn("outline: 2px solid #1F5E51", refined)

            # R28: bare img/video/iframe + @font-face missing font-display
            self.assertEqual(stats["r28_cls_risk_fixed"], 4)
            self.assertIn('<img src="bare.png" alt="bare" style="aspect-ratio:16/9;">', refined)
            self.assertIn('<video src="clip.mp4" style="aspect-ratio:16/9;">', refined)
            self.assertIn('<iframe src="embed.html" title="embed" style="aspect-ratio:16/9;">', refined)
            self.assertIn("font-display: swap;", refined)

            # Preservation of already-sized and already-ratioed images and existing font-display
            self.assertIn('<img src="sized.png" width="400" height="300" alt="sized">', refined)
            self.assertIn('style="aspect-ratio: 4/3;"', refined)
            self.assertIn("font-display: optional;", refined)

    def test_r28_css_font_face_healing(self) -> None:
        css_src = '@font-face { font-family: "Demo"; src: url("a.woff2"); }\n'
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.css"
            out = Path(tmp) / "out.css"
            src.write_text(css_src, encoding="utf-8")
            res = ui_refiner.refine_ui_file(src, out, palette_name="warm-editorial")
            refined = out.read_text(encoding="utf-8")
            self.assertEqual(res["stats"]["r28_cls_risk_fixed"], 1)
            self.assertIn("font-display: swap;", refined)

    def test_ui_aesthetic_doc_budget_and_content(self) -> None:
        doc = ROOT / "yf-design" / "references" / "ui-aesthetic.md"
        text = doc.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 90, f"ui-aesthetic.md exceeds 90 lines ({len(lines)})")
        self.assertTrue("28 条门禁" in text or "30 条门禁" in text)
        self.assertIn("tailwind-v4", text)
        self.assertIn("@theme inline", text)
        self.assertIn("ui_kit.py registry", text)
        self.assertIn("@container", text)
        self.assertIn("R26", text)
        self.assertIn("R27", text)
        self.assertIn("R28", text)
        self.assertTrue("R01–R28" in text or "R01–R30" in text)


if __name__ == "__main__":
    unittest.main()
