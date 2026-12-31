"""yf-design v5.49.0 Pillar 3 验收测试：工业级 PDF/X-4 专色烫金/局部 UV 叠印印前通道生成器。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf
from _poster_factory import spot_prepress
import poster_factory


def _make_sample_poster_png(path: Path, size: tuple[int, int] = (900, 1200)) -> Path:
    im = Image.new("RGB", size, (22, 32, 48))
    draw = ImageDraw.Draw(im)
    draw.rectangle((60, 80, size[0] - 60, size[1] - 80), fill=(36, 52, 74), outline=(148, 163, 184), width=4)
    draw.ellipse((240, 260, 660, 680), fill=(52, 78, 110))
    im.save(path, format="PNG", dpi=(300, 300))
    return path


def _make_sample_pdf(path: Path, width_pt: float = 283.465, height_pt: float = 425.197) -> Path:
    pymupdf = import_pymupdf()
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=width_pt, height=height_pt)
        page.draw_rect(pymupdf.Rect(0, 0, width_pt, height_pt), color=(0.12, 0.16, 0.24), fill=(0.12, 0.16, 0.24))
        page.draw_rect(pymupdf.Rect(24, 24, width_pt - 24, height_pt - 24), color=(0.8, 0.85, 0.9), width=1.5)
        doc.save(str(path))
    finally:
        doc.close()
    return path


class V5490SpotPrepressTests(unittest.TestCase):
    def test_01_presets_match_spec(self) -> None:
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-Foil-Gold"]["cmyk"], [0.0, 0.22, 0.78, 0.12])
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-Foil-Gold"]["hex"], "#D4AF37")
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-Foil-Silver"]["cmyk"], [0.08, 0.04, 0.02, 0.28])
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-Foil-Silver"]["hex"], "#B8C2CC")
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-UV"]["cmyk"], [0.65, 0.0, 0.25, 0.0])
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-UV"]["hex"], "#0EA5E9")
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-Emboss"]["cmyk"], [0.0, 0.72, 0.0, 0.0])
        self.assertEqual(spot_prepress.SPOT_PRESETS["Spot-Emboss"]["hex"], "#DB2777")

    def test_02_image_to_spot_overprint_pdf_and_proof(self) -> None:
        pymupdf = import_pymupdf()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_png = _make_sample_poster_png(root / "base.png")
            out_pdf = root / "foil.pdf"
            proof_png = root / "foil_proof.png"

            regions = [
                {"channel": "Spot-Foil-Gold", "shape": "rect", "x": 0.12, "y": 0.14, "w": 0.76, "h": 0.14},
                {"channel": "Spot-Foil-Gold", "shape": "frame", "x": 0.06, "y": 0.06, "w": 0.88, "h": 0.88, "stroke_width": 2.5},
                {"channel": "Spot-UV", "shape": "circle", "cx": 0.5, "cy": 0.56, "r": 0.22},
            ]

            res = spot_prepress.build_spot_overprint_pdf(
                src_png,
                regions,
                out_pdf,
                bleed_mm=3.0,
                proof_png=proof_png,
                pdfx_intent="FOGRA39",
            )
            self.assertTrue(res["ok"])
            self.assertTrue(out_pdf.is_file())
            self.assertTrue(proof_png.is_file())
            self.assertEqual(res["channels"], ["Spot-Foil-Gold", "Spot-UV"])
            self.assertGreater(res["coverage_pct"]["Spot-Foil-Gold"], 0.0)
            self.assertGreater(res["coverage_pct"]["Spot-UV"], 0.0)

            # Verify opens cleanly in PyMuPDF
            doc = pymupdf.open(str(out_pdf))
            try:
                self.assertEqual(len(doc), 1)
                self.assertGreater(doc[0].rect.width, 0)
            finally:
                doc.close()

            # Inspect raw PDF objects
            info = spot_prepress.inspect_spot_channels(out_pdf)
            self.assertTrue(info["ok"])
            self.assertIn("Spot-Foil-Gold", info["channels"])
            self.assertIn("Spot-UV", info["channels"])
            self.assertTrue(info["overprint"]["has_overprint"])
            self.assertTrue(info["overprint"]["OP"])
            self.assertTrue(info["overprint"]["op"])
            self.assertEqual(info["overprint"]["OPM"], 1)
            self.assertTrue(info["boxes"]["has_trimbox"])
            self.assertTrue(info["boxes"]["has_bleedbox"])
            self.assertTrue(info["has_gts_pdfx"])
            self.assertEqual(info["pdfx_intent"], "FOGRA39")

            # Verify bleed margin between BleedBox and TrimBox (~3.0 mm = 8.504 pt)
            tb = info["boxes"]["trimbox"]
            bb = info["boxes"]["bleedbox"]
            expected_bleed_pt = 3.0 * (72.0 / 25.4)
            self.assertAlmostEqual(tb[0] - bb[0], expected_bleed_pt, delta=0.2)
            self.assertAlmostEqual(bb[2] - tb[2], expected_bleed_pt, delta=0.2)

            # Verify proof PNG is valid RGB image
            with Image.open(proof_png) as im:
                self.assertEqual(im.mode, "RGB")
                self.assertGreater(im.width, 640)
                self.assertGreater(im.height, 300)

    def test_03_pdf_input_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_pdf = _make_sample_pdf(root / "base.pdf")
            out_pdf = root / "out_spot.pdf"
            regions = [
                {"channel": "Spot-Foil-Silver", "shape": "rect", "x": 0.1, "y": 0.1, "w": 0.8, "h": 0.2},
                {"channel": "Spot-Emboss", "shape": "circle", "cx": 0.5, "cy": 0.65, "r": 0.18},
            ]
            res = spot_prepress.build_spot_overprint_pdf(src_pdf, regions, out_pdf, bleed_mm=3.0)
            self.assertTrue(res["ok"])
            info = spot_prepress.inspect_spot_channels(out_pdf)
            self.assertIn("Spot-Foil-Silver", info["channels"])
            self.assertIn("Spot-Emboss", info["channels"])
            self.assertTrue(info["overprint"]["has_overprint"])
            self.assertTrue(info["boxes"]["has_trimbox"])
            self.assertTrue(info["boxes"]["has_bleedbox"])

    def test_04_cli_spot_prepress_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_png = _make_sample_poster_png(root / "cli_src.png", size=(600, 800))
            spec_json = root / "regions.json"
            out_pdf = root / "dist" / "foil.pdf"
            proof_png = root / "dist" / "foil_proof.png"

            spec_json.write_text(
                json.dumps(
                    {
                        "regions": [
                            {"channel": "Spot-Foil-Gold", "shape": "rect", "x": 0.1, "y": 0.1, "w": 0.8, "h": 0.15},
                            {"channel": "Spot-UV", "shape": "circle", "cx": 0.5, "cy": 0.5, "r": 0.2},
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = poster_factory.main(
                    [
                        "spot-prepress",
                        str(src_png),
                        "--spec",
                        str(spec_json),
                        "--out",
                        str(out_pdf),
                        "--proof",
                        str(proof_png),
                        "--bleed-mm",
                        "3",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertTrue(out_pdf.is_file())
            self.assertTrue(proof_png.is_file())

            info = spot_prepress.inspect_spot_channels(out_pdf)
            self.assertIn("Spot-Foil-Gold", info["channels"])
            self.assertIn("Spot-UV", info["channels"])
            self.assertTrue(info["overprint"]["has_overprint"])
            self.assertTrue(info["boxes"]["has_trimbox"])
            self.assertTrue(info["boxes"]["has_bleedbox"])


if __name__ == "__main__":
    unittest.main()
