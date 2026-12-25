"""yf-design v3.6.0 第二波单测：纯标准库 ISO/IEC 18004 QR SVG 编码与 OpenCV 真扫码解码验收。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_kit
import palette
import qr_svg


def _render_matrix_gray(matrix: list[list[bool]], *, quiet_zone: int = 4, scale: int = 8) -> np.ndarray:
    n = len(matrix)
    total = n + 2 * quiet_zone
    grid = np.full((total, total), 255, dtype=np.uint8)
    for r, row in enumerate(matrix):
        for c, cell in enumerate(row):
            if cell:
                grid[r + quiet_zone, c + quiet_zone] = 0
    return np.repeat(np.repeat(grid, scale, axis=0), scale, axis=1)


class V360QrSvgTests(unittest.TestCase):
    def setUp(self) -> None:
        self.detector = cv2.QRCodeDetector()

    def _assert_cv2_decodes(self, text: str, *, ec_level: str = "M") -> int:
        matrix, version = qr_svg.encode_qr_matrix(text, ec_level=ec_level)
        self.assertEqual(len(matrix), 17 + 4 * version)
        img = _render_matrix_gray(matrix, quiet_zone=4, scale=8)
        decoded, points, _ = self.detector.detectAndDecode(img)
        self.assertIsNotNone(points, f"OpenCV 未能定位 QR 码（version={version}, ec={ec_level}）")
        self.assertEqual(decoded, text)
        return version

    def test_short_url_real_decode_and_svg(self) -> None:
        url = "https://github.com/huaian1124/yf-design"
        version = self._assert_cv2_decodes(url, ec_level="M")
        self.assertIn(version, (2, 3))

        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / "short.svg"
            res = brand_kit.generate_qr_svg(url, out_svg, palette_name="warm-editorial", ec_level="M")
            self.assertTrue(res["ok"])
            self.assertEqual(res["version"], version)
            self.assertEqual(res["modules"], 17 + 4 * version)
            self.assertEqual(res["ec_level"], "M")
            self.assertGreaterEqual(res["contrast_ratio"], 4.5)
            svg_text = out_svg.read_text(encoding="utf-8")
            self.assertIn('shape-rendering="crispEdges"', svg_text)
            self.assertIn("<title>", svg_text)
            self.assertEqual(svg_text.count("<path "), 1)

    def test_multiblock_interleaving_urls_real_decode(self) -> None:
        # 触发 V5-M（2 blocks of 43）、V6-M（4 blocks of 27）与 V6-L（2 blocks of 68）多块交错
        cases = [
            ("https://github.com/huaian1124/yf-design/releases/tag/v3.6.0?ref=interleave75", "M", (5, 6)),
            ("https://github.com/huaian1124/yf-design/releases/tag/v3.6.0?source=qr_svg&mode=v6m_four_blocks_check", "M", (6,)),
            ("https://github.com/huaian1124/yf-design/releases/tag/v3.6.0?source=qr_svg&verify=interleave_v6l_two_blocks_payload_120", "L", (6,)),
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, (url, ec, expected_versions) in enumerate(cases):
                self.assertGreater(len(url.encode("utf-8")), 70)
                ver = self._assert_cv2_decodes(url, ec_level=ec)
                self.assertIn(ver, expected_versions, f"url len={len(url.encode('utf-8'))}, ec={ec}, ver={ver}")
                out_svg = Path(td) / f"long_{idx}.svg"
                res = brand_kit.generate_qr_svg(url, out_svg, palette_name="cobalt-press", ec_level=ec)
                self.assertTrue(res["ok"])
                self.assertEqual(res["version"], ver)
                self.assertGreaterEqual(res["contrast_ratio"], 4.5)

    def test_chinese_utf8_real_decode(self) -> None:
        text = "入夜见花·2026温室展"
        ver = self._assert_cv2_decodes(text, ec_level="M")
        self.assertGreaterEqual(ver, 2)

        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / "zh.svg"
            res = brand_kit.generate_qr_svg(text, out_svg, palette_name="celadon-craft", ec_level="M")
            self.assertTrue(res["ok"])
            self.assertGreaterEqual(res["contrast_ratio"], 4.5)
            self.assertIn(text, out_svg.read_text(encoding="utf-8"))

    def test_cli_dark_palette_contrast_no_tailwind_and_overflow(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / "cli_qr.svg"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = brand_kit.main([
                    "generate-qr",
                    "https://github.com/huaian1124/yf-design",
                    "--out",
                    str(out_svg),
                    "--palette",
                    "botanical-night",
                    "--ec",
                    "M",
                    "--quiet-zone",
                    "4",
                    "--module-px",
                    "8",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertGreaterEqual(payload["contrast_ratio"], 4.5)
            self.assertTrue(any("dark_palette_auto_light_bg" in w for w in payload["warnings"]))
            svg_text = out_svg.read_text(encoding="utf-8")
            self.assertIn("<svg ", svg_text)
            self.assertIn("<path d=", svg_text)
            hexes = re.findall(r"#[0-9A-Fa-f]{6}", svg_text)
            self.assertEqual(palette.detect_tailwind_hexes(hexes), [])

            # 超长输入（>271 字节，超出 V10-L 上限）必须抛出清晰 ValueError
            with self.assertRaises(ValueError):
                qr_svg.encode_qr_matrix("x" * 280, ec_level="L")
            with self.assertRaises(ValueError):
                brand_kit.generate_qr_svg("超长中文测试" * 40, Path(td) / "too_long.svg", ec_level="M")


if __name__ == "__main__":
    unittest.main()
