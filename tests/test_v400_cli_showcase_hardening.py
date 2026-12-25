"""yf-design v4.0.0 Wave B 审计加固、统一 CLI 总入口与全链路 showcase 端到端验收测试。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_kit
import figure_chart
import poster_factory
import qr_svg
import review_board
import ui_audit


class V400AuditHardeningTests(unittest.TestCase):
    def test_review_board_rel_href_cross_drive_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-rb-uri-") as td:
            target = Path(td) / "report.pdf"
            target.write_bytes(b"%PDF-1.4\n")
            base = Path(td) / "board"
            base.mkdir()
            with mock.patch("review_board.os.path.relpath", side_effect=ValueError("path is on mount 'D:', start on mount 'C:'")):
                href = review_board._rel_href(target, base)
            self.assertTrue(href.startswith("file://"))
            self.assertTrue(href.endswith("/report.pdf"))

    def test_brand_gallery_cross_dir_and_url_encoding(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-gal-") as td:
            root = Path(td)
            assets_dir = root / "assets" / "brand_items"
            assets_dir.mkdir(parents=True)
            img_path = assets_dir / "品牌#1 封面.svg"
            img_path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>', encoding="utf-8")

            out_html = root / "dist" / "gallery.html"
            brand_kit.render_brand_gallery("测试品牌", assets_dir, out_html)
            html_text = out_html.read_text(encoding="utf-8")

            self.assertIn("../assets/brand_items/", html_text)
            self.assertIn("%23", html_text)
            self.assertIn("%20", html_text)
            self.assertNotIn('src="品牌#1', html_text)

    def test_figure_chart_name_key_validation_and_no_figure_leak(self) -> None:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        with tempfile.TemporaryDirectory(prefix="yf-fig-hard-") as td:
            out_dir = Path(td)
            before_figs = list(plt.get_fignums())

            # 1. 兼容 "name" 图例键与 ncols <= 0 归正
            ok_spec = {
                "type": "line",
                "ncols": 0,
                "title": "Name Key Test",
                "x": [1, 2, 3],
                "series": [
                    {"name": "Alpha-Method", "y": [1.0, 2.0, 3.0]},
                    {"name": "Beta-Method", "y": [1.5, 2.5, 3.5]},
                ],
            }
            res = figure_chart.render_figure(ok_spec, out_dir / "line_name", formats=("svg",))
            self.assertTrue(res["ok"])
            svg_text = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
            self.assertIn("Alpha-Method", svg_text)
            self.assertIn("Beta-Method", svg_text)
            self.assertEqual(list(plt.get_fignums()), before_figs)

            # 2. 空 groups / 空 values / 空 radar / 空或非 2D heatmap 均显式抛 ValueError 且不泄漏 open figure
            invalid_specs = [
                {"type": "box", "groups": []},
                {"type": "box", "groups": [{"name": "G1", "values": []}]},
                {"type": "violin", "groups": []},
                {"type": "radar", "categories": [], "series": [{"name": "S1", "values": [1, 2]}]},
                {"type": "radar", "categories": ["A", "B", "C"], "series": [{"name": "S1", "values": []}]},
                {"type": "heatmap", "matrix": []},
                {"type": "heatmap", "matrix": [1, 2, 3]},
            ]
            for idx, bad in enumerate(invalid_specs):
                with self.subTest(idx=idx, kind=bad["type"]):
                    with self.assertRaises(ValueError):
                        figure_chart.render_figure(bad, out_dir / f"bad_{idx}", formats=("png",))
                    self.assertEqual(list(plt.get_fignums()), before_figs)

    def test_poster_factory_accepts_string_metrics(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-pf-str-") as td:
            out_dir = Path(td)
            # academic-poster: list[str] metrics
            ac_out = out_dir / "academic.html"
            res_ac = poster_factory.generate_poster_html(
                {
                    "template": "academic-poster",
                    "title": "字符串指标兼容测试",
                    "metrics": ["96.8% 准确率", "3.8ms 推理延迟", "1.9M"],
                },
                ac_out,
            )
            self.assertTrue(res_ac["ok"])
            ac_html = ac_out.read_text(encoding="utf-8")
            self.assertIn("96.8%", ac_html)
            self.assertIn("准确率", ac_html)
            self.assertIn("1.9M", ac_html)

            # product-launch: list[str] metrics
            pl_out = out_dir / "product.html"
            res_pl = poster_factory.generate_poster_html(
                {
                    "template": "product-launch",
                    "metrics": ["124dB 动态范围", "延迟：1.2 ms"],
                },
                pl_out,
            )
            self.assertTrue(res_pl["ok"])
            self.assertIn("124dB", pl_out.read_text(encoding="utf-8"))

            # social-cover: str metric
            sc_out = out_dir / "social.html"
            res_sc = poster_factory.generate_poster_html(
                {
                    "template": "social-cover",
                    "metric": "7大平台 响应式覆盖",
                },
                sc_out,
            )
            self.assertTrue(res_sc["ok"])
            sc_html = sc_out.read_text(encoding="utf-8")
            self.assertIn("7大平台", sc_html)
            self.assertIn("响应式覆盖", sc_html)

    def test_qr_svg_cli_main_produces_scannable_svg(self) -> None:
        payload = "https://github.com/huaian1124/yf-design?v=4.0.0"
        with tempfile.TemporaryDirectory(prefix="yf-qr-cli-") as td:
            out_svg = Path(td) / "cli_qr.svg"
            rc = qr_svg.main([payload, "--out", str(out_svg), "--palette", "warm-editorial", "--ec", "M", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(out_svg.is_file())
            svg_text = out_svg.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_text)
            self.assertIn("<path ", svg_text)

            # 如具备 cv2 + pymupdf，则做真扫码解码验证
            try:
                import cv2
                import numpy as np
                import pymupdf
            except ImportError:
                return
            doc = pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg")
            try:
                pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            finally:
                doc.close()
            decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
            self.assertEqual(decoded, payload)


class V400UnifiedCliAndShowcaseTests(unittest.TestCase):
    def test_cli_help_and_doctor(self) -> None:
        cli_script = SCRIPTS / "yf_design.py"

        proc_help = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "--help"],
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(proc_help.returncode, 0, proc_help.stderr)
        for group_label in ("学术出版", "表格与图表", "海报与抠图", "品牌与生图", "审美与审阅", "工具与演练", "showcase"):
            self.assertIn(group_label, proc_help.stdout)

        proc_doc = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "doctor", "--json"],
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc_doc.returncode, 0, proc_doc.stderr)
        doc_payload = json.loads(proc_doc.stdout)
        self.assertTrue(doc_payload["ok"])
        self.assertIn("capabilities", doc_payload)

    def test_cli_showcase_end_to_end(self) -> None:
        cli_script = SCRIPTS / "yf_design.py"
        with tempfile.TemporaryDirectory(prefix="yf-showcase-") as td:
            out_dir = Path(td) / "demo_v400"
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli_script), "showcase", str(out_dir), "--json"],
                capture_output=True,
                encoding="utf-8",
                timeout=150,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"], data)

            artifacts = data["artifacts"]
            for key in ("docx", "pdf", "latex_tex", "xlsx", "booktabs_tex", "brand_svg", "qr_svg", "poster_html", "poster_png"):
                p = Path(artifacts[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"缺失或空产物 {key}: {p}")

            self.assertTrue(artifacts["figures"], "showcase 应产出至少一张科研图表 PNG")
            for fig_p in artifacts["figures"]:
                self.assertTrue(Path(fig_p).is_file())

            review_html = Path(data["review_html"])
            self.assertTrue(review_html.is_file() and review_html.stat().st_size > 0)

            audit = ui_audit.audit_paths([review_html])
            self.assertEqual(audit["error_count"], 0, audit)


if __name__ == "__main__":
    unittest.main()
