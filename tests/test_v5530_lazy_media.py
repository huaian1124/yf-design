"""yf-design v5.53.0 Pillar 3: Zero top-level heavy imports across visual diff, media, poster, cutout & editorial scripts."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
POSTER_FACTORY_DIR = SCRIPTS_DIR / "_poster_factory"

FORBIDDEN_HEAVY = (
    "cv2",
    "numpy",
    "PIL",
    "onnxruntime",
    "psd_tools",
    "matplotlib",
    "scipy",
)

TARGET_MODULES = (
    ("visual_diff", SCRIPTS_DIR),
    ("image_to_psd", SCRIPTS_DIR),
    ("aesthetic_audit", SCRIPTS_DIR),
    ("arch_diagram", SCRIPTS_DIR),
    ("extract_palette", SCRIPTS_DIR),
    ("social_cards", SCRIPTS_DIR),
    ("viz_editorial", SCRIPTS_DIR),
    ("viz_storyboard", SCRIPTS_DIR),
    ("_saliency_audit", SCRIPTS_DIR),
    ("_poster_factory.spot_prepress", SCRIPTS_DIR),
)


def _import_probe(module_name: str, extra_path: Path) -> list[str]:
    """Import module_name in a clean Python subprocess and return any forbidden heavy modules loaded."""
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(extra_path)!r}); "
        f"import {module_name}; "
        f"loaded = [m for m in {FORBIDDEN_HEAVY!r} if m in sys.modules]; "
        "print('\\n'.join(loaded))"
    )
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Failed importing {module_name}:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


class LazyMediaImportsTests(unittest.TestCase):
    """Verify zero top-level heavy imports and functional integrity across all 10 scripts."""

    def test_01_visual_diff_lazy_import(self) -> None:
        self.assertEqual(_import_probe("visual_diff", SCRIPTS_DIR), [])

    def test_02_image_to_psd_lazy_import(self) -> None:
        self.assertEqual(_import_probe("image_to_psd", SCRIPTS_DIR), [])

    def test_03_aesthetic_audit_lazy_import(self) -> None:
        self.assertEqual(_import_probe("aesthetic_audit", SCRIPTS_DIR), [])

    def test_04_arch_diagram_lazy_import(self) -> None:
        self.assertEqual(_import_probe("arch_diagram", SCRIPTS_DIR), [])

    def test_05_extract_palette_lazy_import(self) -> None:
        self.assertEqual(_import_probe("extract_palette", SCRIPTS_DIR), [])

    def test_06_social_cards_lazy_import(self) -> None:
        self.assertEqual(_import_probe("social_cards", SCRIPTS_DIR), [])

    def test_07_viz_editorial_and_storyboard_lazy_import(self) -> None:
        self.assertEqual(_import_probe("viz_editorial", SCRIPTS_DIR), [])
        self.assertEqual(_import_probe("viz_storyboard", SCRIPTS_DIR), [])

    def test_08_saliency_and_spot_prepress_lazy_import(self) -> None:
        self.assertEqual(_import_probe("_saliency_audit", SCRIPTS_DIR), [])
        self.assertEqual(_import_probe("_poster_factory.spot_prepress", SCRIPTS_DIR), [])

    def test_09_visual_diff_line_budget_cli_help_and_pep562(self) -> None:
        facade = SCRIPTS_DIR / "visual_diff.py"
        lines = facade.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 350, f"visual_diff.py exceeded 350 lines: {len(lines)}")

        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(facade), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("compare", proc.stdout)

        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import visual_diff

        for sym in ("_compute_delta_e76", "compare_dom_pages", "_RASTER_EXTS", "export_compare_sarif"):
            self.assertTrue(callable(getattr(visual_diff, sym)) or isinstance(getattr(visual_diff, sym), frozenset))

        with self.assertRaises(AttributeError):
            _ = visual_diff.__getattr__("__definitely_missing_symbol__")

    def test_10_functional_extract_palette_and_aesthetic_audit(self) -> None:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from PIL import Image, ImageDraw
        import aesthetic_audit
        import extract_palette

        with tempfile.TemporaryDirectory(prefix="yf-v5530-func-") as td:
            img_path = Path(td) / "sample.png"
            im = Image.new("RGB", (120, 120), (242, 238, 230))
            ImageDraw.Draw(im).rectangle([20, 20, 80, 80], fill=(180, 60, 40))
            im.save(img_path)

            dna = extract_palette.extract_visual_dna(img_path, title="Smoke")
            self.assertTrue(dna["ok"])
            self.assertIn("bg", dna["theme"])
            self.assertIn("accent", dna["theme"])

            info = aesthetic_audit.analyze_poster_image(img_path)
            self.assertEqual(info["size"], [120, 120])
            self.assertGreater(info["dynamic_span"], 0)

    def test_11_functional_viz_editorial_saliency_and_spot_prepress(self) -> None:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        from PIL import Image, ImageDraw
        import _saliency_audit
        from _poster_factory import spot_prepress
        import viz_editorial

        cat = viz_editorial.list_catalog()
        self.assertGreaterEqual(len(cat["chart_types"]), 10)
        svg_res = viz_editorial.render_editorial_svg(
            {"type": "bar_ranked", "title": "Test", "labels": ["A", "B"], "values": [10, 20]}
        )
        self.assertIn("<svg", svg_res["svg"])

        with tempfile.TemporaryDirectory(prefix="yf-v5530-sal-spot-") as td:
            img_path = Path(td) / "poster.png"
            im = Image.new("RGB", (160, 200), (245, 245, 245))
            ImageDraw.Draw(im).ellipse([50, 60, 110, 120], fill=(20, 40, 120))
            im.save(img_path)

            sal = _saliency_audit.audit_visual_saliency(img_path, out_heatmap=Path(td) / "hm.png")
            self.assertIn("hierarchy_score", sal)
            self.assertTrue((Path(td) / "hm.png").is_file())

            out_pdf = Path(td) / "spot.pdf"
            out_proof = Path(td) / "proof.png"
            res = spot_prepress.build_spot_overprint_pdf(
                img_path,
                [{"channel": "Spot-Foil-Gold", "shape": "rect", "x": 0.2, "y": 0.2, "w": 0.4, "h": 0.2}],
                out_pdf,
                proof_png=out_proof,
            )
            self.assertTrue(out_pdf.is_file())
            self.assertTrue(out_proof.is_file())
            self.assertIn("Spot-Foil-Gold", res.get("channels", []))


if __name__ == "__main__":
    unittest.main()
