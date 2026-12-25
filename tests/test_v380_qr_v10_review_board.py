"""yf-design v3.8.0 第二波单测：ISO QR Code V7–V10 真扫码验证与单文件离线双模式交付审阅看板真浏览器验收。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import qr_svg
import review_board
import ui_audit


def _render_matrix_gray(matrix: list[list[bool]], *, quiet_zone: int = 4, scale: int = 10) -> np.ndarray:
    n = len(matrix)
    total = n + 2 * quiet_zone
    grid = np.full((total, total), 255, dtype=np.uint8)
    for r, row in enumerate(matrix):
        for c, cell in enumerate(row):
            if cell:
                grid[r + quiet_zone, c + quiet_zone] = 0
    return np.repeat(np.repeat(grid, scale, axis=0), scale, axis=1)


class V380QrV10AndReviewBoardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.detector = cv2.QRCodeDetector()

    def _assert_cv2_decodes(self, text: str, *, ec_level: str, expected_version: int) -> None:
        matrix, version = qr_svg.encode_qr_matrix(text, ec_level=ec_level)
        self.assertEqual(
            version,
            expected_version,
            f"bytes={len(text.encode('utf-8'))}, ec={ec_level}, got V{version} != V{expected_version}",
        )
        self.assertEqual(len(matrix), 17 + 4 * version)
        img = _render_matrix_gray(matrix, quiet_zone=4, scale=10)
        decoded, points, _ = self.detector.detectAndDecode(img)
        self.assertIsNotNone(points, f"OpenCV 未能定位 QR V{version}-{ec_level}")
        self.assertEqual(decoded, text, f"OpenCV 解码内容不一致（V{version}-{ec_level}）")

    def test_qr_v7_to_v10_bch_mixed_blocks_16bit_and_utf8_real_decode(self) -> None:
        # 1. 校验 V7 的 18-bit BCH(18,6) 编码恒为 0x07C94
        self.assertEqual(qr_svg._version_info_bits(7), 0x07C94)

        # 2. V7-M (~110B), V8-M (~140B 混合块长), V9-M (~170B 混合块长),
        #    V10-M (~205B 16-bit 字符计数 + 混合块长), V10-L (~260B 超长 URL)
        def _pad_to(prefix: str, target_len: int) -> str:
            alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
            need = target_len - len(prefix.encode("utf-8"))
            self.assertGreaterEqual(need, 0)
            suffix = "".join(alphabet[(i * 7 + 3) % len(alphabet)] for i in range(need))
            return prefix + suffix

        v7m_payload = _pad_to("https://github.com/huaian1124/yf-design/releases/tag/v3.8.0?mode=v7m&payload=", 110)
        self.assertEqual(len(v7m_payload.encode("utf-8")), 110)
        self._assert_cv2_decodes(v7m_payload, ec_level="M", expected_version=7)

        v8m_payload = _pad_to("https://github.com/huaian1124/yf-design/releases/tag/v3.8.0?mode=v8m_mixed_blocks&token=", 140)
        self.assertEqual(len(v8m_payload.encode("utf-8")), 140)
        self._assert_cv2_decodes(v8m_payload, ec_level="M", expected_version=8)

        v9m_payload = _pad_to("https://github.com/huaian1124/yf-design/releases/tag/v3.8.0?mode=v9m_mixed_36_37&sig=", 170)
        self.assertEqual(len(v9m_payload.encode("utf-8")), 170)
        self._assert_cv2_decodes(v9m_payload, ec_level="M", expected_version=9)

        v10m_payload = _pad_to("https://github.com/huaian1124/yf-design/releases/tag/v3.8.0?mode=v10m_16bit_count_43_44&sig=", 205)
        self.assertEqual(len(v10m_payload.encode("utf-8")), 205)
        self._assert_cv2_decodes(v10m_payload, ec_level="M", expected_version=10)

        v10l_payload = _pad_to(
            "https://github.com/huaian1124/yf-design/releases/tag/v3.8.0"
            "?utm_source=review_board&utm_medium=qr_v10_low_ec&ref=",
            260,
        )
        self.assertEqual(len(v10l_payload.encode("utf-8")), 260)
        self._assert_cv2_decodes(v10l_payload, ec_level="L", expected_version=10)

        # 3. 160+ 字节长中文 UTF-8 字符串真扫码解码
        zh_payload = "统一视觉设计与学术文档出版系统·离线交付审阅看板与矢量二维码版本十长文本编码实测验证" * 2
        self.assertGreaterEqual(len(zh_payload.encode("utf-8")), 160)
        matrix_zh, ver_zh = qr_svg.encode_qr_matrix(zh_payload, ec_level="L")
        self.assertGreaterEqual(ver_zh, 8)
        decoded_zh, pts_zh, _ = self.detector.detectAndDecode(_render_matrix_gray(matrix_zh))
        self.assertIsNotNone(pts_zh)
        self.assertEqual(decoded_zh, zh_payload)

        # 4. SVG 生成核查 + 超出 V10-L 上限 (>271B) 与 V10-M 上限 (>213B) 显式抛 ValueError
        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / "v10l.svg"
            res = qr_svg.generate_qr_svg(v10l_payload, out_svg, palette_name="warm-editorial", ec_level="L")
            self.assertTrue(res["ok"])
            self.assertEqual(res["version"], 10)
            self.assertEqual(res["modules"], 57)
            self.assertGreaterEqual(res["contrast_ratio"], 4.5)

        with self.assertRaises(ValueError):
            qr_svg.encode_qr_matrix("x" * 272, ec_level="L")
        with self.assertRaises(ValueError):
            qr_svg.encode_qr_matrix("x" * 214, ec_level="M")

    def test_review_board_offline_static_and_playwright_dual_mode_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo_project"
            (proj / "visuals").mkdir(parents=True)
            (proj / "docs").mkdir(parents=True)
            (proj / "pages").mkdir(parents=True)
            (proj / "audits").mkdir(parents=True)

            # 示例图片（含中文文件名）与矢量 SVG
            img_path = proj / "visuals" / "主视觉海报_定稿.png"
            Image.new("RGB", (480, 300), (184, 74, 39)).save(img_path)
            svg_path = proj / "visuals" / "qr_v10.svg"
            qr_svg.generate_qr_svg("https://github.com/huaian1124/yf-design", svg_path, palette_name="warm-editorial")

            # DOCX / PDF / XLSX 占位与 HTML 页面
            (proj / "docs" / "paper.docx").write_bytes(b"PK\x03\x04dummy-docx")
            (proj / "docs" / "paper.pdf").write_bytes(b"%PDF-1.7\n%dummy\n")
            (proj / "docs" / "metrics.xlsx").write_bytes(b"PK\x03\x04dummy-xlsx")
            (proj / "pages" / "landing.html").write_text("<!doctype html><html><body><h1>Demo</h1></body></html>", encoding="utf-8")

            # 审计 JSON（PASS / WARN / FAIL）
            (proj / "audits" / "ui_pass.json").write_text(
                json.dumps({"ok": True, "error_count": 0, "warning_count": 0, "issues": []}, ensure_ascii=False),
                encoding="utf-8",
            )
            (proj / "audits" / "layout_warn.json").write_text(
                json.dumps({"ok": True, "error_count": 0, "warning_count": 1, "issues": ["minor spacing"]}, ensure_ascii=False),
                encoding="utf-8",
            )
            (proj / "audits" / "contrast_fail.json").write_text(
                json.dumps({"ok": False, "error_count": 2, "warning_count": 0, "issues": ["low contrast"]}, ensure_ascii=False),
                encoding="utf-8",
            )

            review_html = proj / "review.html"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = review_board.main([
                    str(proj),
                    "--out",
                    str(review_html),
                    "--title",
                    "yf-design v3.8.0 综合交付审阅看板",
                    "--palette",
                    "warm-editorial",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            meta = json.loads(buf.getvalue())
            self.assertTrue(meta["ok"])
            self.assertEqual(meta["counts"]["visuals"], 2)
            self.assertEqual(meta["counts"]["documents"], 3)
            self.assertEqual(meta["counts"]["pages"], 1)
            self.assertEqual(meta["counts"]["reports"], 3)

            html_text = review_html.read_text(encoding="utf-8")
            self.assertIn("PASS", html_text)
            self.assertIn("WARN", html_text)
            self.assertIn("FAIL", html_text)
            self.assertIn("grayscale(1)", html_text)
            self.assertIn("<dialog", html_text)
            self.assertNotIn("data:image/png;base64,", html_text)
            self.assertIn("%E4%B8%BB%E8%A7%86%E8%A7%89", html_text)

            # 1. 静态源码门禁（0 error）
            static_res = ui_audit.audit_paths([review_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res)

            # 2. Playwright 真浏览器 1440px/320px/200% 缩放 + 浅/深双模式实测
            rendered = ui_audit.audit_rendered_html(review_html, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertTrue(rendered["metrics"].get("dark_mode_responded"), rendered["metrics"])
            errors = [f for f in rendered["findings"] if f["severity"] == "error"]
            self.assertEqual(errors, [], rendered["findings"])


if __name__ == "__main__":
    unittest.main()
