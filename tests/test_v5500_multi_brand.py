"""Tests for yf-design v5.50.0 Pillar 1: 3-Tier Multi-Brand Theme Matrix Generator."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _ui_kit.multi_brand import (
    CORE_SEMANTIC_REQUIRED,
    build_multi_brand_matrix,
    parse_brands_arg,
)
import ui_audit
import ui_kit


class TestMultiBrandMatrix(unittest.TestCase):
    def _sample_brands(self) -> list[dict[str, str]]:
        return [
            {"id": "celadon", "name": "Celadon Studio", "seed": "#1F5E51", "palette": "celadon-craft"},
            {"id": "amber", "name": "Amber Press", "seed": "#B45309"},
            {"id": "indigo", "name": "Indigo Labs", "palette": "warm-editorial"},
        ]

    def test_01_three_tier_css_and_oklch_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mb"
            res = build_multi_brand_matrix(self._sample_brands(), out_dir)
            self.assertTrue(res["ok"])
            self.assertEqual(res["brand_count"], 3)
            self.assertEqual(res["brands"], ["celadon", "amber", "indigo"])

            css_path = Path(res["files"]["tokens_css"])
            self.assertTrue(css_path.is_file())
            css_text = css_path.read_text(encoding="utf-8")

            self.assertIn("Tier 1: Core", css_text)
            self.assertIn("Tier 2: Semantic", css_text)
            self.assertIn("Tier 3: Brand Overrides", css_text)
            self.assertIn("--core-space-md:", css_text)
            self.assertIn("--core-radius-md:", css_text)
            self.assertIn("--core-text-base:", css_text)

            for var_name in CORE_SEMANTIC_REQUIRED:
                self.assertIn(f"{var_name}:", css_text)

            for bid in ("celadon", "amber", "indigo"):
                self.assertIn(f'[data-brand="{bid}"] {{', css_text)
                self.assertIn(f'[data-brand="{bid}"][data-theme="dark"] {{', css_text)

            self.assertRegex(css_text, r"oklch\(\d+\.\d{4}\s+\d+\.\d{4}\s+\d+\.\d{2}\)")

    def test_02_dtcg_json_per_brand(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mb_dtcg"
            res = build_multi_brand_matrix(self._sample_brands(), out_dir)
            for bid in ("celadon", "amber", "indigo"):
                dtcg_path = out_dir / "brands" / f"{bid}.dtcg.json"
                self.assertTrue(dtcg_path.is_file(), f"Missing {dtcg_path}")
                self.assertEqual(res["files"]["brand_dtcg_json"][bid], str(dtcg_path))
                data = json.loads(dtcg_path.read_text(encoding="utf-8"))
                self.assertIn("core", data)
                self.assertIn("semantic", data)
                self.assertIn("brand", data)
                self.assertEqual(data["brand"]["id"], bid)
                self.assertIn("light", data["semantic"])
                self.assertIn("dark", data["semantic"])
                self.assertIn("override", data["brand"])

    def test_03_contrast_matrix_unrounded_wcag_and_apca(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mb_contrast"
            res = build_multi_brand_matrix(self._sample_brands(), out_dir)
            self.assertTrue(res["all_wcag_aa_pass"])

            matrix_path = Path(res["files"]["contrast_matrix_json"])
            self.assertTrue(matrix_path.is_file())
            matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
            self.assertEqual(matrix["rounding"], "unrounded")
            self.assertEqual(matrix["brand_count"], 3)

            for bid in ("celadon", "amber", "indigo"):
                b_entry = matrix["brands"][bid]
                for mode in ("light", "dark"):
                    pairs = b_entry["modes"][mode]
                    for pair_id in ("body", "button", "muted"):
                        self.assertIn(pair_id, pairs)
                        row = pairs[pair_id]
                        self.assertIsInstance(row["wcag_ratio"], float)
                        self.assertIsInstance(row["apca_lc"], float)
                        self.assertGreaterEqual(row["wcag_ratio"], 4.5, f"{bid}.{mode}.{pair_id}")
                        self.assertTrue(row["wcag_aa_pass"], f"{bid}.{mode}.{pair_id}")
                        ratio_str = f"{row['wcag_ratio']:.10f}".rstrip("0")
                        if "." in ratio_str:
                            self.assertGreaterEqual(len(ratio_str.split(".")[1]), 4)

    def test_04_preview_html_offline_and_ui_audit_zero_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mb_preview"
            res = build_multi_brand_matrix(self._sample_brands(), out_dir)
            preview_path = Path(res["files"]["preview_html"])
            self.assertTrue(preview_path.is_file())
            text = preview_path.read_text(encoding="utf-8")

            self.assertIsNone(re.search(r"https?://", text), "Found external URL in preview HTML")
            self.assertIn("<main", text)
            self.assertIn("<nav", text)
            self.assertIn(":focus-visible", text)
            self.assertIn('data-select-brand="celadon"', text)
            self.assertIn('data-select-brand="amber"', text)
            self.assertIn('data-select-brand="indigo"', text)
            self.assertNotIn("<img", text.lower())

            audit_res = ui_audit.audit_paths([preview_path])
            self.assertEqual(audit_res["error_count"], 0, audit_res["findings"])

    def test_05_validation_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                build_multi_brand_matrix([{"id": "only", "seed": "#1F5E51"}], Path(td) / "err1")
            with self.assertRaises(ValueError):
                build_multi_brand_matrix(
                    [
                        {"id": "dup", "seed": "#1F5E51"},
                        {"id": "dup", "seed": "#B45309"},
                    ],
                    Path(td) / "err2",
                )
            with self.assertRaises(ValueError):
                parse_brands_arg("solo:#1F5E51")

    def test_06_cli_multi_brand_json_and_spec(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mb_cli"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_kit.main([
                    "multi-brand",
                    "--brands",
                    "celadon:#1F5E51,amber:#B45309,indigo:#1E3A8A",
                    "--out-dir",
                    str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["brands"], ["celadon", "amber", "indigo"])
            self.assertTrue(Path(payload["files"]["tokens_css"]).is_file())
            self.assertTrue(Path(payload["files"]["preview_html"]).is_file())

            spec_path = Path(td) / "brands.json"
            spec_path.write_text(
                json.dumps({"brands": self._sample_brands()}),
                encoding="utf-8",
            )
            out_spec = Path(td) / "mb_spec"
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = ui_kit.main([
                    "multi-brand",
                    "--spec",
                    str(spec_path),
                    "--out-dir",
                    str(out_spec),
                    "--json",
                ])
            self.assertEqual(rc2, 0)
            payload2 = json.loads(buf2.getvalue())
            self.assertTrue(payload2["ok"])
            self.assertEqual(payload2["brand_count"], 3)


if __name__ == "__main__":
    unittest.main()
