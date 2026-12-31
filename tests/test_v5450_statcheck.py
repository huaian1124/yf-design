"""Tests for yf-design v5.45.0 Pillar 1: Pure-Python `statcheck` auditor."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from scipy import stats

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _statcheck
import ui_audit


class TestStatcheck(unittest.TestCase):
    def test_consistent_all_stat_types_and_formats(self) -> None:
        text = "\n".join([
            "t(28) = 2.05, p = .050",
            "t(28) = \u22122.76, p = 0.010",
            "F(2, 45) = 3.20, p = 0.050",
            "chi2(1) = 3.84, p = .050",
            "χ²(1, N = 120) = 6.63, p ≤ 0.010",
            r"$\chi^2(2) = 9.21, p < .02$",
            "X^2(1) = 10.83, p < .001",
            "r(28) = .45, p = .013",
            "z = 1.96, p = 0.050",
            "z = 2.58, p < .01",
            "z = 0.50, p > .05",
            "z = 0.50, p ≥ .50",
        ])
        report = _statcheck.audit_statistical_reporting(text, alpha=0.05)
        self.assertEqual(report["total_extracted"], 12)
        self.assertTrue(report["ok"], f"Unexpected errors: {report['findings']}")
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(report["consistent_count"], 12)

    def test_rounding_interval_avoids_false_positives(self) -> None:
        # t(10) = 2.2281 -> p = 0.0500; rounded to 2.23 gives exact p ~ 0.0498
        # Rounding to 2.22 gives exact p ~ 0.0507. Reporting p = .050 is consistent with 2.23.
        text = "t(10) = 2.23, p = .050\nt(10) = 2.2, p = .05"
        report = _statcheck.audit_statistical_reporting(text)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_recompute_p_value_matches_scipy(self) -> None:
        self.assertAlmostEqual(
            _statcheck.recompute_p_value("t", 2.1, 20),
            2.0 * float(stats.t.sf(2.1, 20)),
            places=12,
        )
        self.assertAlmostEqual(
            _statcheck.recompute_p_value("t", 2.1, 20, one_tailed=True),
            float(stats.t.sf(2.1, 20)),
            places=12,
        )
        self.assertAlmostEqual(
            _statcheck.recompute_p_value("F", 4.5, 2, 30),
            float(stats.f.sf(4.5, 2, 30)),
            places=12,
        )
        self.assertAlmostEqual(
            _statcheck.recompute_p_value("chi2", 5.99, 2),
            float(stats.chi2.sf(5.99, 2)),
            places=12,
        )
        self.assertAlmostEqual(
            _statcheck.recompute_p_value("z", -1.96, None),
            2.0 * float(stats.norm.sf(1.96)),
            places=12,
        )
        self.assertAlmostEqual(
            _statcheck.recompute_p_value("r", 1.0, 20),
            0.0,
            places=12,
        )

    def test_stat001_inconsistent_warning(self) -> None:
        # Both reported (p = .001) and recomputed (t(20)=2.50 -> p ~ 0.021) are < 0.05
        report = _statcheck.audit_statistical_reporting("t(20) = 2.50, p = .001", alpha=0.05)
        self.assertTrue(report["ok"])
        self.assertEqual(report["warning_count"], 1)
        self.assertEqual(report["inconsistent_count"], 1)
        self.assertEqual(report["findings"][0]["code"], "STAT001-INCONSISTENT")
        self.assertEqual(report["findings"][0]["severity"], "warning")

    def test_stat002_decision_error(self) -> None:
        # Reported p = .01 (sig), recomputed t(20) = 1.00 -> p ~ 0.329 (non-sig)
        report = _statcheck.audit_statistical_reporting("t(20) = 1.00, p = .01", alpha=0.05)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error_count"], 1)
        self.assertEqual(report["decision_error_count"], 1)
        self.assertEqual(report["findings"][0]["code"], "STAT002-DECISION-ERROR")
        self.assertEqual(report["findings"][0]["severity"], "error")

    def test_stat003_impossible_values(self) -> None:
        cases = [
            "t(20) = 2.00, p = 1.20",
            "t(20) = 2.00, p = -0.05",
            "t(20) = 4.50, p = 0.000",
            "r(20) = 1.25, p = .01",
            "t(0) = 2.00, p = .05",
            "F(2, -1) = 3.00, p = .05",
            "F(2, 20) = -1.50, p = .05",
            "chi2(1) = -2.00, p = .05",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = _statcheck.audit_statistical_reporting(snippet)
                self.assertFalse(report["ok"])
                self.assertEqual(report["impossible_count"], 1)
                self.assertEqual(report["findings"][0]["code"], "STAT003-IMPOSSIBLE-VALUE")
                self.assertEqual(report["findings"][0]["severity"], "error")

    def test_extract_missing_and_unsupported_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.txt"
            with self.assertRaises(ValueError):
                _statcheck.extract_text_from_file(missing)

            unsupported = Path(td) / "data.csv"
            unsupported.write_text("a,b\n1,2\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                _statcheck.extract_text_from_file(unsupported)

    def test_pdf_docx_tex_inputs_and_outputs(self) -> None:
        import pymupdf
        from docx import Document

        sample_text = (
            "We observed a significant effect, t(28) = 2.76, p = .010.\n"
            "An error occurred in F(2, 20) = 0.50, p = .01.\n"
            "Also note r(18) = 0.55, p = .012.\n"
        )

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # TeX file
            tex_path = td_path / "paper.tex"
            tex_path.write_text(sample_text, encoding="utf-8")

            # PDF file
            pdf_path = td_path / "paper.pdf"
            pdf = pymupdf.open()
            page = pdf.new_page()
            page.insert_text((72, 72), sample_text)
            pdf.save(str(pdf_path))
            pdf.close()

            # DOCX file
            docx_path = td_path / "paper.docx"
            doc = Document()
            doc.add_paragraph(sample_text)
            doc.save(str(docx_path))

            html_path = td_path / "statcheck.html"
            sarif_path = td_path / "statcheck.sarif"

            for src in (tex_path, pdf_path, docx_path):
                with self.subTest(ext=src.suffix):
                    res = _statcheck.audit_statistical_reporting(
                        src,
                        html_out=html_path if src.suffix == ".tex" else None,
                        sarif_out=sarif_path if src.suffix == ".tex" else None,
                    )
                    self.assertEqual(res["total_extracted"], 3)
                    self.assertEqual(res["decision_error_count"], 1)
                    self.assertEqual(res["consistent_count"], 2)

            # Verify HTML report passes ui_audit.audit_file with 0 errors
            self.assertTrue(html_path.is_file())
            ui_findings = ui_audit.audit_file(html_path)
            ui_errors = [f for f in ui_findings if str(f.get("severity", "")).lower() in ("error", "p0", "fatal")]
            self.assertEqual(ui_errors, [], f"ui_audit errors in HTML report: {ui_errors}")

            # Verify SARIF 2.1.0 output
            self.assertTrue(sarif_path.is_file())
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertIn("$schema", sarif)
            self.assertEqual(len(sarif.get("runs", [])), 1)
            results = sarif["runs"][0].get("results", [])
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["ruleId"], "STAT002-DECISION-ERROR")

    def test_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "warn_only.md"
            md_path.write_text("t(20) = 2.50, p = .001\n", encoding="utf-8")
            self.assertEqual(_statcheck.main([str(md_path)]), 0)
            self.assertEqual(_statcheck.main([str(md_path), "--strict"]), 1)

            err_path = Path(td) / "error.txt"
            err_path.write_text("t(20) = 1.00, p = .01\n", encoding="utf-8")
            self.assertEqual(_statcheck.main([str(err_path)]), 1)


if __name__ == "__main__":
    unittest.main()
