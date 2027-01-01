"""Negative-gate & fail-closed regression tests for yf-design v5.52.0 Pillar 4.

Verifies invalid inputs and quality violations are caught deterministically using stdlib unittest.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _brand_guide.lottie_motion import build_brand_lottie
import _math_consistency
from _poster_factory import spot_prepress
import _prereview_radar
import _reporting_checklists
import _spec_schema
import _statcheck
import _submission_extras
import _supplementary_builder as si
from _svg_opt import optimize_svg_string
from _ui_audit.wcag22 import audit_wcag22
from _ui_kit.multi_brand import build_multi_brand_matrix, parse_brands_arg


class TestV5520NegativeGatesV2(unittest.TestCase):
    """18 fail-closed / negative-gate checks across yf-design v5.45.0-v5.51.0."""

    def test_01_math001_undefined_symbol(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "undef.tex"
            doc.write_text(r"We compute $L(\theta) = \theta + \lambda$ and use $\lambda$ again.", encoding="utf-8")
            report = _math_consistency.audit_math_and_acronyms(doc)
            codes = {f["code"] for f in report["findings"]}
            self.assertIn("MATH001-UNDEFINED-SYMBOL", codes)

    def test_02_math002_conflicting_symbol(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "conflict.md"
            doc.write_text(
                "We set $\\alpha$ where $\\alpha$ denotes learning rate.\n"
                "For tests, let $\\alpha$ be the significance level.\n",
                encoding="utf-8",
            )
            report = _math_consistency.audit_math_and_acronyms(doc)
            self.assertFalse(report["ok"])
            codes = {f["code"] for f in report["findings"]}
            self.assertIn("MATH002-CONFLICTING-SYMBOL", codes)

    def test_03_math004_acronym_drift(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "drift.md"
            doc.write_text(
                "We compare a Convolutional Neural Network (CNN) against a Central Neural Network (CNN).\n",
                encoding="utf-8",
            )
            report = _math_consistency.audit_math_and_acronyms(doc)
            codes = {f["code"] for f in report["findings"]}
            self.assertIn("MATH004-ACRONYM-DRIFT", codes)

    def test_04_si_missing_and_uncited_cross_refs(self) -> None:
        si_spec = {
            "title": "SI Audit Neg",
            "figures": [
                {"id": "S1", "caption": "Fig 1", "path": "f1.png"},
                {"id": "S2", "caption": "Fig 2", "path": "f2.png"},
            ],
            "tables": [{"id": "S1", "caption": "Tab 1", "headers": ["A"], "rows": [["1"]]}],
        }
        with tempfile.TemporaryDirectory() as td:
            res = si.build_supplementary_pack(
                si_spec,
                Path(td) / "out",
                main_manuscript="As shown in Fig. S1 and Table S9.",
                build_docx=False,
            )
            self.assertFalse(res["cross_ref_ok"])
            self.assertIn("Table S9", res["missing_in_si"])
            self.assertIn("Fig. S2", res["uncited_in_main"])
            self.assertIn("Table S1", res["uncited_in_main"])

    def test_05_star_methods_krt_missing_rrid_and_doi_warnings(self) -> None:
        krt_spec = {
            "resources": [
                {"category": "Antibodies", "reagent": "Mystery Ab", "source": "VendorX", "identifier": "UNSPECIFIED"},
                {"category": "Deposited data", "reagent": "Raw counts", "source": "Internal", "identifier": "pending"},
                {"category": "Experimental models: Cell lines", "reagent": "LineX", "source": "", "identifier": "RRID:BADFORMAT"},
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            res = _submission_extras.build_star_methods_krt(krt_spec, Path(td) / "krt")
            joined = "\n".join(res["warnings"])
            self.assertIn("Mystery Ab", joined)
            self.assertIn("Raw counts", joined)
            self.assertIn("missing SOURCE", joined)
            self.assertIn("malformed RRID", joined)

    def test_06_cover_letter_rejects_unknown_venue(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                _submission_extras.build_cover_letter(
                    {"venue": "nonexistent-journal", "title": "T"}, Path(td)
                )

    def test_07_prereview_radar_high_desk_reject_risk(self) -> None:
        weak_text = (
            "# Draft Notes\n"
            "We got t(20) = 1.00, p = 0.010 proving it works.\n"
            "TODO: finish methods. TBD: ethics approval.\n"
            "Lorem ipsum dolor sit amet.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "weak.md"
            doc.write_text(weak_text, encoding="utf-8")
            res = _prereview_radar.run_prereview_audit(doc, out_dir=Path(td) / "out", guideline="tripod-ai", venue="nature")
            self.assertEqual(res["desk_reject_risk"], "HIGH")
            self.assertLess(res["readiness_score"], 60.0)
            codes = {f["code"] for f in res["findings"]}
            self.assertIn("STAT002-DECISION-ERROR", codes)
            self.assertIn("PRV003-PLACEHOLDER-LEAK", codes)

    def test_08_statcheck_decision_error_flip_stat002(self) -> None:
        report = _statcheck.audit_statistical_reporting("t(20) = 1.00, p = .01", alpha=0.05)
        self.assertFalse(report["ok"])
        self.assertEqual(report["decision_error_count"], 1)
        self.assertEqual(report["findings"][0]["code"], "STAT002-DECISION-ERROR")

    def test_09_statcheck_impossible_value_stat003(self) -> None:
        report = _statcheck.audit_statistical_reporting("r(20) = 1.25, p = .01", alpha=0.05)
        self.assertFalse(report["ok"])
        self.assertEqual(report["impossible_count"], 1)
        self.assertEqual(report["findings"][0]["code"], "STAT003-IMPOSSIBLE-VALUE")

    def test_10_reporting_checklist_sparse_missing_required_items(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "sparse.md"
            doc.write_text("# Short Draft\nPreliminary note without required items.\n", encoding="utf-8")
            res = _reporting_checklists.audit_reporting_checklist(doc, guideline="tripod-ai")
            self.assertLess(res["coverage_pct"], 25.0)
            missing = [it for it in res["items"] if it["status"] != "present"]
            self.assertGreater(len(missing), 5)

    def test_11_wcag22_r26_small_target(self) -> None:
        html = '<main><button type="button" style="width: 14px; height: 14px;">X</button></main>'
        findings = audit_wcag22(html, "r26.html", is_html=True)
        r26 = [f for f in findings if f["code"] == "R26-TARGET-SIZE"]
        self.assertEqual(len(r26), 1)
        self.assertEqual(r26[0]["severity"], "error")

    def test_12_wcag22_r27_focus_suppression(self) -> None:
        css = "button:focus { outline: none; }\n.lnk:focus-visible { outline: 0; }\n"
        findings = audit_wcag22(css, "r27.css", is_html=False)
        r27 = [f for f in findings if f["code"] == "R27-FOCUS-APPEARANCE" and f["severity"] == "error"]
        self.assertGreaterEqual(len(r27), 2)

    def test_13_wcag22_r28_missing_img_dimensions(self) -> None:
        html = '<main><img src="hero.png" alt="Hero banner"></main>'
        findings = audit_wcag22(html, "r28.html", is_html=True)
        r28 = [f for f in findings if f["code"] == "R28-CLS-RISK"]
        self.assertGreaterEqual(len(r28), 1)

    def test_14_multi_brand_invalid_entries_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_brands_arg("solo:#1F5E51")
        with self.assertRaises(ValueError):
            parse_brands_arg("bad-entry-without-colon,other:#123456")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                build_multi_brand_matrix(
                    [{"id": "dup", "seed": "#1F5E51"}, {"id": "dup", "seed": "#B45309"}],
                    Path(td) / "dup",
                )
            with self.assertRaises(ValueError):
                build_multi_brand_matrix(
                    [{"id": "a", "seed": "not-a-hex"}, {"id": "b", "seed": "#1F5E51"}],
                    Path(td) / "bad_hex",
                )

    def test_15_lottie_motion_invalid_preset_raises(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                build_brand_lottie("Test", Path(td) / "out", preset="no-such-preset")

    def test_16_spot_prepress_missing_src_and_bad_regions_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.png"
            with self.assertRaises(FileNotFoundError):
                spot_prepress.build_spot_overprint_pdf(missing, [], Path(td) / "out.pdf")
            bad_json = Path(td) / "bad_regions.json"
            bad_json.write_text('{"wrong_key": 123}', encoding="utf-8")
            with self.assertRaises(ValueError):
                spot_prepress.load_spot_regions_json(bad_json)

    def test_17_svg_opt_malformed_xml_and_empty_raise(self) -> None:
        with self.assertRaises(ValueError):
            optimize_svg_string("   ")
        with self.assertRaises(ET.ParseError):
            optimize_svg_string("<svg><unclosed></svg>")

    def test_18_spec_schema_unknown_target_raises(self) -> None:
        with self.assertRaises(ValueError):
            _spec_schema.get_spec_schema("unknown-target-xyz")


if __name__ == "__main__":
    unittest.main()
