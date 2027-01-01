"""Tests for yf-design v5.50.0 Pillar 2: Pure-Python Lottie v5.7.4 Brand Logo Motion Generator."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _brand_guide.lottie_motion import LOTTIE_PRESETS, build_brand_lottie
import ui_audit


def _collect_shape_types(node: object, out: set[str]) -> None:
    if isinstance(node, dict):
        ty = node.get("ty")
        if isinstance(ty, str):
            out.add(ty)
        for v in node.values():
            _collect_shape_types(v, out)
    elif isinstance(node, list):
        for item in node:
            _collect_shape_types(item, out)


def _has_cubic_easing(obj: object) -> bool:
    if isinstance(obj, dict):
        if "o" in obj and "i" in obj and isinstance(obj["o"], dict) and isinstance(obj["i"], dict):
            if "x" in obj["o"] and "y" in obj["o"] and "x" in obj["i"] and "y" in obj["i"]:
                return True
        return any(_has_cubic_easing(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_cubic_easing(x) for x in obj)
    return False


class TestV5500LottieMotion(unittest.TestCase):
    def test_all_presets_schema_and_ui_audit(self) -> None:
        for preset in LOTTIE_PRESETS:
            with self.subTest(preset=preset), tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp) / preset
                res = build_brand_lottie(
                    "青瓷工坊",
                    out_dir,
                    style="golden-spiral",
                    palette_name="celadon-craft",
                    preset=preset,
                    fps=30,
                    duration_sec=2.4,
                    size_px=512,
                )
                self.assertTrue(res["ok"])
                self.assertEqual(res["preset"], preset)
                self.assertEqual(res["frame_count"], 72)

                lottie_path = Path(res["lottie_json"])
                preview_path = Path(res["preview_html"])
                svg_path = Path(res["static_svg"])
                self.assertTrue(lottie_path.is_file())
                self.assertTrue(preview_path.is_file())
                self.assertTrue(svg_path.is_file())

                data = json.loads(lottie_path.read_text(encoding="utf-8"))
                self.assertEqual(data["v"], "5.7.4")
                self.assertEqual(data["fr"], 30)
                self.assertEqual(data["ip"], 0)
                self.assertEqual(data["op"], round(30 * 2.4))
                self.assertEqual(data["w"], 512)
                self.assertEqual(data["h"], 512)
                self.assertEqual(data["ddd"], 0)
                self.assertEqual(data["assets"], [])
                self.assertIn("nm", data)
                self.assertIn("markers", data)
                self.assertIsInstance(data["markers"], list)
                self.assertGreaterEqual(len(data["markers"]), 2)
                self.assertIn("reduced_motion_frame", data)
                self.assertGreaterEqual(data["reduced_motion_frame"], 0)
                self.assertLessEqual(data["reduced_motion_frame"], data["op"])

                layers = data["layers"]
                self.assertGreaterEqual(len(layers), 3)
                for layer in layers:
                    self.assertEqual(layer["ty"], 4)
                    self.assertIn("ks", layer)

                shape_types: set[str] = set()
                _collect_shape_types(layers, shape_types)
                for required_ty in ("gr", "el", "rc", "sh", "fl", "st"):
                    self.assertIn(required_ty, shape_types, f"missing shape type {required_ty!r} in {preset}")

                self.assertTrue(_has_cubic_easing(layers), f"missing cubic easing o/i keyframes in {preset}")

                # Static SVG validity
                svg_root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
                self.assertTrue(svg_root.tag.endswith("svg"))

                # Offline preview checks (zero CDN + ui_audit)
                html_text = preview_path.read_text(encoding="utf-8")
                self.assertNotIn("https://", html_text)
                self.assertNotIn("http://", html_text)
                self.assertIn("<main", html_text)
                self.assertIn("prefers-reduced-motion: reduce", html_text)
                self.assertIn(":focus-visible", html_text)
                self.assertIn("data-theme", html_text)

                audit_res = ui_audit.audit_paths([preview_path])
                self.assertEqual(
                    audit_res["error_count"],
                    0,
                    f"ui_audit errors for {preset}: {audit_res.get('findings')}",
                )

    def test_zero_poster_or_thesis_audit_imports(self) -> None:
        targets = [SCRIPTS_DIR / "brand_guide.py"]
        targets.extend(sorted((SCRIPTS_DIR / "_brand_guide").glob("*.py")))
        forbidden = {"poster", "thesis_audit"}

        for py_path in targets:
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden, f"{py_path} imports forbidden module {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden, f"{py_path} imports from forbidden module {node.module}")

    def test_cli_lottie_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "cli_out"
            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / "brand_guide.py"),
                "lottie",
                "--brand",
                "Studio Lumina",
                "--out-dir",
                str(out_dir),
                "--style",
                "hexagon",
                "--palette",
                "celadon-craft",
                "--preset",
                "orbit",
                "--fps",
                "24",
                "--duration-sec",
                "2.0",
                "--size-px",
                "384",
                "--json",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["lottie_version"], "5.7.4")
            self.assertEqual(payload["preset"], "orbit")
            self.assertEqual(payload["frame_count"], 48)
            self.assertEqual(payload["size_px"], 384)
            self.assertTrue(Path(payload["lottie_json"]).is_file())
            self.assertTrue(Path(payload["preview_html"]).is_file())
            self.assertTrue(Path(payload["static_svg"]).is_file())


if __name__ == "__main__":
    unittest.main()
