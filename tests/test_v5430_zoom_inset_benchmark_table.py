"""Tests for yf-design v5.43.0 Pillar 3: CVPR Zoom-in Inset Grid & Benchmark Table Engine."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _zoom_inset import build_qualitative_zoom_grid
from table_builder import build_benchmark_table


def _make_textured_image(path: Path, bg: tuple[int, int, int], line: tuple[int, int, int], step: int) -> None:
    """合成带高频局部网格纹理的测试图像。"""
    w, h = 320, 240
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)
    for x in range(0, w, step):
        draw.line([(x, 0), (x, h)], fill=line, width=1)
    for y in range(0, h, step):
        draw.line([(0, y), (w, y)], fill=line, width=1)
    for dx in range(180, 250, 4):
        draw.line([(dx, 90), (dx, 150)], fill=(255, 255, 255), width=1)
    draw.rectangle([40, 40, 120, 120], outline=(250, 204, 21), width=3)
    img.save(path)


class TestV5430ZoomInsetAndBenchmarkTable(unittest.TestCase):
    def test_qualitative_zoom_grid_both_layouts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            labels = ["Input", "Baseline", "Ours", "GT"]
            colors = [
                ((40, 40, 50), (110, 110, 130), 10),
                ((35, 55, 70), (90, 150, 190), 8),
                ((25, 65, 55), (70, 200, 150), 6),
                ((30, 50, 40), (100, 220, 140), 6),
            ]
            items = []
            for idx, (lbl, (bg, fg, step)) in enumerate(zip(labels, colors)):
                img_p = tmp_path / f"img_{idx}.png"
                _make_textured_image(img_p, bg, fg, step)
                items.append({
                    "label": lbl,
                    "path": str(img_p),
                    "metrics": f"PSNR {28.0 + idx * 2.3:.1f} dB / SSIM {0.86 + idx * 0.03:.3f}",
                    "highlight": lbl == "Ours",
                })

            base_spec = {
                "title": "Qualitative Comparison on High-Frequency Grid",
                "rois": [
                    {"box": [0.55, 0.35, 0.24, 0.28], "color": "#DC2626", "label": "Region A"},
                    {"box": [0.12, 0.16, 0.25, 0.32], "color": "#2563EB", "label": "Region B"},
                ],
                "items": items,
            }

            for layout in ("bottom-strip", "corner-inset"):
                spec = dict(base_spec, layout=layout)
                out_base = tmp_path / f"zoom_{layout}"
                res = build_qualitative_zoom_grid(spec, out_base, formats=("png", "pdf"), dpi=150)
                self.assertTrue(res["ok"])
                self.assertEqual(res["layout"], layout)
                self.assertEqual(res["item_count"], 4)
                self.assertEqual(res["roi_count"], 2)
                self.assertEqual(res["layout_audit"]["error_count"], 0, res["layout_audit"]["issues"])
                for fmt in ("png", "pdf"):
                    out_file = Path(res["outputs"][fmt])
                    self.assertTrue(out_file.exists())
                    self.assertGreater(out_file.stat().st_size, 512)

    def test_benchmark_table_api_and_cli(self) -> None:
        spec = {
            "title": "Main Quantitative Comparison on Standard Benchmarks",
            "label": "tab:main_results",
            "note": "Best results are bolded; second best are underlined.",
            "baseline_row": "Baseline-Net",
            "ours_row": "Ours (Full)",
            "columns": [
                {"key": "method", "label": "Method", "direction": "none"},
                {"key": "psnr", "label": "PSNR", "direction": "higher", "group": "Image Quality", "unit": "dB"},
                {"key": "ssim", "label": "SSIM", "direction": "higher", "group": "Image Quality"},
                {"key": "lpips", "label": "LPIPS", "direction": "lower", "group": "Efficiency & Error"},
                {"key": "latency", "label": "Latency", "direction": "lower", "group": "Efficiency & Error", "unit": "ms"},
            ],
            "rows": [
                {"method": "Prev-SOTA", "psnr": "31.2 ± 0.4", "ssim": "0.912", "lpips": "0.145", "latency": 42.0},
                {"method": "Baseline-Net", "psnr": "32.4 ± 0.3", "ssim": "0.925", "lpips": "0.120", "latency": 35.0},
                {"method": "Ours (Full)", "psnr": "34.8 ± 0.2", "ssim": "0.942", "lpips": "0.088", "latency": 38.5},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            api_dir = tmp_path / "api_out"
            res = build_benchmark_table(spec, api_dir, formats=("latex", "md", "html", "xlsx", "docx"))
            self.assertTrue(res["ok"])

            self.assertAlmostEqual(res["deltas"]["psnr"]["diff"], 2.4, places=4)
            self.assertTrue(res["deltas"]["psnr"]["improved"])
            self.assertAlmostEqual(res["deltas"]["lpips"]["diff"], -0.032, places=4)
            self.assertTrue(res["deltas"]["lpips"]["improved"])
            self.assertAlmostEqual(res["deltas"]["latency"]["diff"], 3.5, places=4)
            self.assertFalse(res["deltas"]["latency"]["improved"])

            tex_path = Path(res["outputs"]["latex"])
            md_path = Path(res["outputs"]["md"])
            html_path = Path(res["outputs"]["html"])
            xlsx_path = Path(res["outputs"]["xlsx"])
            docx_path = Path(res["outputs"]["docx"])

            tex_text = tex_path.read_text(encoding="utf-8")
            for token in (r"\toprule", r"\cmidrule", r"\textbf{", r"\underline{", r"\rowcolor"):
                self.assertIn(token, tex_text)
            self.assertIn("(+2.4)", tex_text)

            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("**34.8", md_text)
            self.assertIn("<u>32.4", md_text)

            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("<strong>", html_text)
            self.assertIn("<u>", html_text)
            self.assertIn("background-color:#F8F4EC", html_text)

            wb = load_workbook(xlsx_path)
            ws = wb.active
            self.assertGreaterEqual(ws.max_row, 5)
            wb.close()

            doc = Document(docx_path)
            self.assertEqual(len(doc.tables), 1)
            self.assertGreaterEqual(len(doc.tables[0].rows), 5)

            spec_file = tmp_path / "bench_spec.json"
            spec_file.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            cli_dir = tmp_path / "cli_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "table_builder.py"),
                    "benchmark",
                    str(spec_file),
                    "--out-dir",
                    str(cli_dir),
                    "--formats",
                    "latex,md,html,xlsx,docx",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            cli_payload = json.loads(proc.stdout)
            self.assertTrue(cli_payload["ok"])
            self.assertEqual(len(cli_payload["outputs"]), 5)


if __name__ == "__main__":
    unittest.main()
