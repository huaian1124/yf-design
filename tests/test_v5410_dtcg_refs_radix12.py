"""Tests for yf-design v5.41.0: solve_oklch_contrast, generate_radix_12_scale, and W3C DTCG reference DAG."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import palette  # noqa: E402
from _ui_kit.dtcg_compiler import compile_dtcg_tokens, resolve_dtcg_references  # noqa: E402


class TestV5410OklchAndRadix12(unittest.TestCase):
    def test_solve_oklch_contrast_wcag_and_apca(self) -> None:
        r45 = palette.solve_oklch_contrast("#D4957F", "#FFFFFF", target_wcag=4.5)
        self.assertTrue(r45["target_met"])
        self.assertGreaterEqual(r45["wcag"], 4.5)
        self.assertEqual(r45["bg"], "#FFFFFF")
        self.assertEqual(len(r45["oklch"]), 3)

        r70 = palette.solve_oklch_contrast("#D4957F", "#FFFFFF", target_wcag=7.0)
        self.assertTrue(r70["target_met"])
        self.assertGreaterEqual(r70["wcag"], 7.0)

        rlc = palette.solve_oklch_contrast("#B84A27", "#FFFFFF", target_wcag=4.5, target_lc=75.0)
        self.assertTrue(rlc["target_met"])
        self.assertGreaterEqual(rlc["wcag"], 4.5)
        self.assertGreaterEqual(abs(rlc["apca_lc"]), 75.0)

        rdark = palette.solve_oklch_contrast("#2B5B4E", "#13161B", target_wcag=4.5)
        self.assertTrue(rdark["target_met"])
        self.assertGreaterEqual(rdark["wcag"], 4.5)

    def test_generate_radix_12_scale_light_and_dark(self) -> None:
        expected_keys = {str(i) for i in range(1, 13)}
        for pol in ("light", "dark"):
            res = palette.generate_radix_12_scale("#1F5E51", polarity=pol)
            self.assertEqual(res["polarity"], pol)
            self.assertEqual(set(res["steps"].keys()), expected_keys)
            self.assertEqual(set(res["roles"].keys()), expected_keys)
            checks = res["contrast_checks"]
            self.assertGreaterEqual(checks["step11_vs_1"], 4.5)
            self.assertGreaterEqual(checks["step11_vs_2"], 4.5)
            self.assertGreaterEqual(checks["step12_vs_1"], 7.0)
            self.assertGreaterEqual(checks["step12_vs_2"], 7.0)


class TestV5410DtcgReferences(unittest.TestCase):
    def test_multihop_resolution_and_output_references(self) -> None:
        doc = {
            "brand": {
                "9": {"$value": "#B84A27", "$type": "color"},
            },
            "semantic": {
                "accent": {"$value": "{brand.9}", "$type": "color"},
                "primary": {"$value": "{semantic.accent}", "$type": "color"},
            },
            "surface": {
                "bg": {"$value": "#F6F2EA", "$type": "color"},
                "missing": {"$value": "{does.not.exist}", "$type": "color"},
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            in_file = tmp_path / "tokens.json"
            in_file.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

            out_flat = tmp_path / "out_flat"
            m_flat = compile_dtcg_tokens(in_file, out_flat, formats=("css", "scss"), output_references=False)
            self.assertGreaterEqual(m_flat["references_resolved"], 2)
            self.assertTrue(len(m_flat["unresolved_references"]) >= 1)
            css_flat = (out_flat / "tokens.css").read_text(encoding="utf-8")
            self.assertIn("--semantic-primary: #B84A27;", css_flat)

            out_ref = tmp_path / "out_ref"
            m_ref = compile_dtcg_tokens(in_file, out_ref, formats=("css", "scss"), output_references=True)
            self.assertTrue(m_ref["output_references"])
            css_ref = (out_ref / "tokens.css").read_text(encoding="utf-8")
            scss_ref = (out_ref / "tokens.scss").read_text(encoding="utf-8")
            self.assertIn("--semantic-primary: var(--semantic-accent);", css_ref)
            self.assertIn("--semantic-accent: var(--brand-9);", css_ref)
            self.assertIn("$semantic-primary: $semantic-accent;", scss_ref)
            self.assertIn("$semantic-accent: $brand-9;", scss_ref)

    def test_cycle_detection_raises_value_error(self) -> None:
        flat_cycle = {
            "a.x": {"path": "a.x", "raw_value": "{a.y}", "type": "color", "description": ""},
            "a.y": {"path": "a.y", "raw_value": "{a.x}", "type": "color", "description": ""},
        }
        with self.assertRaises(ValueError) as ctx:
            resolve_dtcg_references(flat_cycle)
        msg = str(ctx.exception)
        self.assertIn("a.x", msg)
        self.assertIn("a.y", msg)

        with tempfile.TemporaryDirectory() as tmp:
            in_file = Path(tmp) / "cycle.json"
            in_file.write_text(
                json.dumps({"a": {"x": {"$value": "{a.y}"}, "y": {"$value": "{a.x}"}}}),
                encoding="utf-8",
            )
            res_non_strict = compile_dtcg_tokens(in_file, Path(tmp) / "out_ns", formats=("css",))
            self.assertFalse(res_non_strict["ok"])
            self.assertGreaterEqual(len(res_non_strict["cycle_refs"]), 1)
            with self.assertRaises(ValueError):
                compile_dtcg_tokens(in_file, Path(tmp) / "out", formats=("css",), strict_cycles=True)


if __name__ == "__main__":
    unittest.main()
