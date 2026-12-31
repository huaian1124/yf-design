"""Tests for yf-design v5.49.0 Pillar 2: Swiss International Typographic Grid generator & auditor."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import poster  # noqa: E402
from _swiss_grid import (  # noqa: E402
    audit_swiss_grid_alignment,
    build_swiss_grid_poster,
    compute_swiss_grid_spec,
)


class TestSwissGridSpec(unittest.TestCase):
    def test_default_12_col_math(self) -> None:
        spec = compute_swiss_grid_spec()
        self.assertEqual(spec["width"], 1080)
        self.assertEqual(spec["height"], 1350)
        self.assertEqual(spec["columns"], 12)
        self.assertEqual(spec["baseline_px"], 12.0)
        expected_col_w = (1080 - 2 * 60 - 11 * 16) / 12
        self.assertAlmostEqual(spec["col_width"], expected_col_w, places=3)
        self.assertEqual(len(spec["col_starts"]), 12)
        self.assertEqual(len(spec["col_ends"]), 12)
        self.assertAlmostEqual(spec["col_starts"][0], 60.0, places=3)
        self.assertAlmostEqual(spec["col_ends"][-1], 1020.0, places=3)
        tracks = spec["baseline_tracks"]
        self.assertGreater(len(tracks), 50)
        for a, b in zip(tracks, tracks[1:]):
            self.assertAlmostEqual(b - a, 12.0, places=3)

    def test_focal_zones_are_perfectly_snapped(self) -> None:
        spec = compute_swiss_grid_spec(1080, 1350, columns=12, margin_px=60, gutter_px=16, baseline_px=12)
        zones = list(spec["focal_zones"].values())
        self.assertGreaterEqual(len(zones), 6)
        audit = audit_swiss_grid_alignment(zones, spec, tolerance_px=0.5)
        self.assertTrue(audit["passed"], msg=f"Unexpected misalignment: {audit['misaligned']}")
        self.assertEqual(audit["col_snap_rate"], 1.0)
        self.assertEqual(audit["baseline_snap_rate"], 1.0)
        self.assertEqual(audit["alignment_score"], 100.0)
        self.assertEqual(audit["misaligned"], [])

    def test_invalid_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            compute_swiss_grid_spec(0, 100)
        with self.assertRaises(ValueError):
            compute_swiss_grid_spec(100, 100, margin_px=60)
        with self.assertRaises(ValueError):
            compute_swiss_grid_spec(1080, 1350, columns=0)
        with self.assertRaises(ValueError):
            compute_swiss_grid_spec(1080, 1350, baseline_px=0)


class TestSwissGridPosterHtml(unittest.TestCase):
    def test_html_generation_and_overlay(self) -> None:
        spec = compute_swiss_grid_spec()
        with tempfile.TemporaryDirectory() as tmp:
            plain_path = Path(tmp) / "plain.html"
            res_plain = build_swiss_grid_poster(
                spec,
                plain_path,
                palette_name="cobalt-press",
                show_grid_overlay=False,
                title="Musica Viva",
                subtitle="Tonhalle Zürich 1958",
            )
            html_plain = plain_path.read_text(encoding="utf-8")
            self.assertEqual(res_plain["palette_name"], "cobalt-press")
            self.assertFalse(res_plain["show_grid_overlay"])
            self.assertIn("data-yf-poster", html_plain)
            self.assertIn("data-yf-edit", html_plain)
            self.assertIn("data-swiss-cell=", html_plain)
            self.assertIn("grid-template-columns:repeat(12,1fr)", html_plain)
            self.assertNotIn("data-swiss-overlay", html_plain)
            self.assertNotIn("https://", html_plain)
            self.assertNotIn("http://", html_plain)

            overlay_path = Path(tmp) / "overlay.html"
            res_ov = build_swiss_grid_poster(
                spec,
                overlay_path,
                palette_name="warm-editorial",
                show_grid_overlay=True,
                title="Konstruktive Grafik",
            )
            html_ov = overlay_path.read_text(encoding="utf-8")
            self.assertTrue(res_ov["show_grid_overlay"])
            self.assertIn('data-swiss-overlay="true"', html_ov)
            self.assertIn("rgba(220,38,38", html_ov)
            self.assertIn("rgba(0,180,216", html_ov)


class TestSwissGridAlignmentAudit(unittest.TestCase):
    def test_catches_misaligned_elements_vs_snapped(self) -> None:
        spec = compute_swiss_grid_spec()
        good = {
            "id": "snapped_box",
            "x": spec["col_starts"][0],
            "y": spec["margin_px"] + 4 * spec["baseline_px"],
            "w": spec["col_ends"][5] - spec["col_starts"][0],
            "h": 10 * spec["baseline_px"],
        }
        bad_col = {
            "id": "bad_col_box",
            "x": spec["col_starts"][0] + 7.5,
            "y": spec["margin_px"] + 2 * spec["baseline_px"],
            "w": spec["col_ends"][3] - spec["col_starts"][0],
            "h": 6 * spec["baseline_px"],
        }
        bad_base = {
            "id": "bad_base_box",
            "x": spec["col_starts"][6],
            "y": spec["margin_px"] + 3 * spec["baseline_px"] + 5.0,
            "w": spec["col_ends"][11] - spec["col_starts"][6],
            "h": 6 * spec["baseline_px"] + 4.0,
        }
        audit = audit_swiss_grid_alignment([good, bad_col, bad_base], spec, tolerance_px=2.0)
        self.assertFalse(audit["passed"])
        self.assertEqual(audit["total"], 3)
        self.assertEqual(audit["fully_snapped_count"], 1)
        self.assertLess(audit["alignment_score"], 100.0)
        flagged_ids = {item["id"] for item in audit["misaligned"]}
        self.assertEqual(flagged_ids, {"bad_col_box", "bad_base_box"})


class TestPosterSwissGridCli(unittest.TestCase):
    def test_cli_swiss_grid_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_html = Path(tmp) / "dist" / "swiss.html"
            buf = StringIO()
            with redirect_stdout(buf):
                poster.main(
                    [
                        "swiss-grid",
                        "--title",
                        "Form und Ordnung",
                        "--subtitle",
                        "Schweizer Grafik 2026",
                        "--out",
                        str(out_html),
                        "--columns",
                        "12",
                        "--baseline",
                        "12",
                        "--palette",
                        "burgundy-folio",
                        "--show-grid",
                        "--json",
                    ]
                )
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["palette_name"], "burgundy-folio")
            self.assertTrue(payload["show_grid_overlay"])
            self.assertEqual(payload["columns"], 12)
            self.assertTrue(out_html.is_file())
            self.assertIn("Form und Ordnung", out_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
