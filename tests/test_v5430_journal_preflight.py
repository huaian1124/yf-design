"""Tests for journal-preflight checker, figure_composer integration, and doc hygiene."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _figure_audit
import figure_composer


class TestJournalPreflight(unittest.TestCase):
    def test_journal_rules_complete(self) -> None:
        expected = {"nature", "science", "cell", "nejm", "lancet", "cvpr", "neurips"}
        self.assertEqual(set(_figure_audit.JOURNAL_RULES.keys()), expected)
        for key in expected:
            rule = _figure_audit.JOURNAL_RULES[key]
            self.assertIn("single_mm", rule)
            self.assertIn("double_mm", rule)
            self.assertIn("max_height_mm", rule)
            self.assertIn("min_font_pt", rule)
            self.assertIn("min_line_pt", rule)
            self.assertIn("panel_case", rule)
            self.assertIn("min_dpi", rule)

    def test_unknown_journal_raises_value_error(self) -> None:
        fig = plt.figure(figsize=(3.0, 2.0))
        try:
            with self.assertRaises(ValueError):
                _figure_audit.preflight_journal_figure(fig, journal="unknown-journal")
        finally:
            plt.close(fig)

    def test_noncompliant_figure_flags_all_rules_and_sarif(self) -> None:
        fig, ax = plt.subplots(figsize=(220.0 / 25.4, 120.0 / 25.4), dpi=150)
        try:
            ax.plot([0, 1, 2], [0, 1, 4], linewidth=0.1)
            ax.set_xlabel("X", fontsize=3.5)
            ax.set_ylabel("Y", fontsize=3.5)
            ax.text(0.02, 0.96, "A", transform=ax.transAxes, fontsize=8.0, fontweight="bold")
            fig.text(0.02, 0.96, "B", fontsize=8.0, fontweight="bold")

            with tempfile.TemporaryDirectory() as td:
                sarif_path = Path(td) / "preflight.sarif"
                res = _figure_audit.preflight_journal_figure(
                    fig,
                    journal="nature",
                    palette_colors=["#FF0000", "#00AA00"],
                    sarif_out=sarif_path,
                )

                codes = {item.get("code") for item in res["issues"]}
                self.assertFalse(res["ok"])
                self.assertIn("JRN001-WIDTH", codes)
                self.assertIn("JRN002-FONT-SIZE", codes)
                self.assertIn("JRN003-LINE-WIDTH", codes)
                self.assertIn("JRN004-PANEL-LABEL-CASE", codes)
                self.assertIn("JRN007-CVD-SAFETY", codes)
                self.assertGreater(res["error_count"], 0)
                self.assertGreater(res["warning_count"], 0)

                self.assertTrue(sarif_path.is_file())
                sarif_data = json.loads(sarif_path.read_text(encoding="utf-8"))
                self.assertEqual(sarif_data.get("version"), "2.1.0")
                self.assertIn("$schema", sarif_data)
                self.assertEqual(len(sarif_data.get("runs", [])), 1)
                self.assertGreater(len(sarif_data["runs"][0].get("results", [])), 0)
        finally:
            plt.close(fig)

    def test_compliant_nature_cell_cvpr_pass_zero_errors(self) -> None:
        cases = [
            ("nature-double", 180.0, 100.0, 6.5, 0.75, "a"),
            ("cell", 170.0, 100.0, 7.0, 0.75, "A"),
            ("cvpr", 172.0, 100.0, 7.5, 0.75, "a"),
        ]
        for journal, w_mm, h_mm, font_pt, lw, label in cases:
            fig, ax = plt.subplots(figsize=(w_mm / 25.4, h_mm / 25.4), dpi=300)
            try:
                ax.plot([0, 1, 2], [1, 2, 3], linewidth=lw)
                ax.set_xlabel("Time", fontsize=font_pt)
                ax.set_ylabel("Signal", fontsize=font_pt)
                ax.tick_params(labelsize=font_pt)
                ax.text(0.02, 0.95, label, transform=ax.transAxes, fontsize=font_pt + 1.0, fontweight="bold")

                res = _figure_audit.preflight_journal_figure(
                    fig,
                    journal=journal,
                    palette_colors=["#0072B2", "#E69F00"],
                )
                self.assertTrue(res["ok"], f"{journal} failed: {res['issues']}")
                self.assertEqual(res["error_count"], 0)
            finally:
                plt.close(fig)

    def test_pdf_file_preflight_passes_dimensions_and_fonts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdf_path = Path(td) / "clean_nature.pdf"
            fig, ax = plt.subplots(figsize=(180.0 / 25.4, 90.0 / 25.4), dpi=300)
            try:
                with plt.rc_context({"pdf.fonttype": 42}):
                    ax.plot([0, 1, 2], [0, 2, 1], linewidth=1.0)
                    ax.set_title("Clean Vector PDF", fontsize=8.0)
                    fig.savefig(pdf_path, format="pdf")
            finally:
                plt.close(fig)

            res = _figure_audit.preflight_journal_figure(pdf_path, journal="nature", column="double")
            self.assertTrue(res["ok"], f"PDF preflight failed: {res['issues']}")
            self.assertEqual(res["error_count"], 0)
            self.assertEqual(res["measured"]["input_type"], "pdf")
            self.assertEqual(res["measured"]["type3_fonts"], [])
            self.assertAlmostEqual(res["measured"]["width_mm"], 180.0, delta=1.5)

    def test_figure_composer_integration_returns_journal_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            img_path = td_path / "panel_a.png"
            arr = np.full((300, 400, 3), 240, dtype=np.uint8)
            Image.fromarray(arr).save(img_path, dpi=(300, 300))

            out_base = td_path / "composed"
            sarif_path = td_path / "composed.sarif"
            spec = {
                "panels": [{"path": str(img_path), "label": "a"}],
                "cols": 1,
                "label_style": "lowercase-bold",
            }
            result = figure_composer.compose_figure(
                spec,
                out_base,
                journal="nature-single",
                dpi=300,
                formats=("png",),
                journal_preflight="nature-single",
                sarif_out=sarif_path,
            )
            self.assertIn("journal_preflight", result)
            self.assertIsInstance(result["journal_preflight"], dict)
            self.assertEqual(result["journal_preflight"]["journal"], "nature")
            self.assertEqual(result["journal_preflight"]["column"], "single")
            self.assertTrue(sarif_path.is_file())

    def test_docs_hygiene_line_limits(self) -> None:
        skill_md = REPO_ROOT / "yf-design" / "SKILL.md"
        fig_ref = REPO_ROOT / "yf-design" / "references" / "image-and-figures.md"
        tbl_ref = REPO_ROOT / "yf-design" / "references" / "tables-xlsx.md"

        skill_lines = skill_md.read_text(encoding="utf-8").splitlines()
        fig_lines = fig_ref.read_text(encoding="utf-8").splitlines()
        tbl_lines = tbl_ref.read_text(encoding="utf-8").splitlines()

        self.assertLessEqual(len(skill_lines), 50, f"SKILL.md has {len(skill_lines)} lines (>50)")
        self.assertLessEqual(len(fig_lines), 90, f"image-and-figures.md has {len(fig_lines)} lines (>90)")
        self.assertLessEqual(len(tbl_lines), 90, f"tables-xlsx.md has {len(tbl_lines)} lines (>90)")


if __name__ == "__main__":
    unittest.main()
