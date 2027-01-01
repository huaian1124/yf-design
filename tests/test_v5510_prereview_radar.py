"""Tests for yf-design v5.51.0 Pillar 3: Unified Pre-Review 5-Axis Readiness Radar."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _prereview_radar
import ui_audit

RIGOROUS_MANUSCRIPT = """# Prediction Model for Early Sepsis Risk: A Multicenter Cohort Study

## Abstract
We developed and validated a machine learning prediction model for early sepsis
detection using a structured abstract covering objectives, data sources, methods,
performance, and limitations.

## Introduction
Background: Sepsis carries high mortality. The intended use and clinical rationale
is timely risk stratification in the intensive care unit (ICU).
Our area under the receiver operating characteristic curve (AUROC) model uses
electronic health record (EHR) features.

## Methods
Study design and data source: This multicenter cohort study included n = 1,240
patients recruited between 2020 and 2024. Eligibility criteria required adult
admission; exclusion criteria removed incomplete baseline records.
Data preparation addressed missing data using multiple imputation and feature
selection. The primary outcome definition was 48-hour sepsis onset assessed by
blinded clinicians. Sample size justification was based on events per variable
and a formal power calculation. Model development used penalized logistic
regression with nested cross-validation, calibration plots, and decision curve
analysis. Fairness and subgroup evaluation were reported across age and sex.

## Results
Model discrimination showed AUROC = 0.89 (95% CI [0.86, 0.92]), OR = 2.45
(95% CI [1.80, 3.34]), t(28) = 2.76, p = 0.010, Cohen's d = 0.72 (95% CI [0.21, 1.23]).
External validation confirmed consistent performance across sites (R^2 = 0.41,
95% CI [0.33, 0.49], F(2, 45) = 3.20, p = 0.050).

## Discussion
We summarize limitations, clinical implications, and generalizability.

## Data Availability
De-identified data availability is hosted on Zenodo (https://zenodo.org).

## Code Availability
Analysis source code availability is on GitHub (https://github.com/example/sepsis).

## Ethics and Competing Interests
Ethical approval was granted by the IRB. The authors declare no conflict of interest.
Funding was provided by a public research grant.
"""

WEAK_MANUSCRIPT = """# Draft Notes

We ran a test and got t(20) = 1.00, p = 0.010 which proves our method works.
Another comparison gave p = 0.03 without effect size or confidence interval.

TODO: finish writing the methods section.
TBD: add sample size and ethics approval.
Lorem ipsum dolor sit amet, consectetur adipiscing elit.
"""


class TestPrereviewRadar(unittest.TestCase):
    def test_rigorous_vs_weak_manuscript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rig_path = tmp_path / "rigorous.md"
            weak_path = tmp_path / "weak.md"
            rig_path.write_text(RIGOROUS_MANUSCRIPT, encoding="utf-8")
            weak_path.write_text(WEAK_MANUSCRIPT, encoding="utf-8")

            rig_out = tmp_path / "rig_out"
            weak_out = tmp_path / "weak_out"
            sarif_path = tmp_path / "weak.sarif.json"

            rig_report = _prereview_radar.run_prereview_audit(
                rig_path,
                out_dir=rig_out,
                guideline="tripod-ai",
                venue="nature",
            )
            weak_report = _prereview_radar.run_prereview_audit(
                weak_path,
                out_dir=weak_out,
                guideline="tripod-ai",
                venue="nature",
                sarif_out=sarif_path,
            )

            self.assertGreaterEqual(rig_report["readiness_score"], 80.0)
            self.assertEqual(rig_report["desk_reject_risk"], "LOW")

            self.assertLess(weak_report["readiness_score"], 60.0)
            self.assertEqual(weak_report["desk_reject_risk"], "HIGH")
            self.assertGreater(rig_report["readiness_score"], weak_report["readiness_score"])

            weak_codes = {f["code"] for f in weak_report["findings"]}
            self.assertIn("STAT002-DECISION-ERROR", weak_codes)
            self.assertIn("PRV001-MISSING-EFFECT-OR-CI", weak_codes)
            self.assertIn("PRV002-MISSING-SAMPLE-SIZE", weak_codes)
            self.assertIn("PRV003-PLACEHOLDER-LEAK", weak_codes)
            self.assertIn("PRV004-MISSING-AVAILABILITY", weak_codes)

            # Verify JSON and HTML outputs exist.
            rig_json = rig_out / "prereview_radar.json"
            rig_html = rig_out / "prereview_radar.html"
            self.assertTrue(rig_json.is_file())
            self.assertTrue(rig_html.is_file())
            loaded = json.loads(rig_json.read_text(encoding="utf-8"))
            self.assertEqual(len(loaded["axes"]), 5)
            self.assertAlmostEqual(sum(loaded["weights"].values()), 1.0, places=6)

            # Verify pure-SVG 5-axis radar chart is embedded.
            html_text = rig_html.read_text(encoding="utf-8")
            self.assertIn("<svg", html_text)
            self.assertIn("radar-svg", html_text)
            self.assertNotIn("https://cdn.", html_text)

            # Verify HTML passes ui_audit.audit_paths with 0 errors.
            audit = ui_audit.audit_paths([rig_html])
            errors = [f for f in audit.get("findings", []) if f.get("severity") == "error"]
            self.assertEqual(errors, [], f"ui_audit errors: {errors}")

            # Verify SARIF 2.1.0 validity.
            self.assertTrue(sarif_path.is_file())
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")
            self.assertIn("sarif-2.1.0.json", sarif["$schema"])
            self.assertEqual(len(sarif["runs"]), 1)
            self.assertGreater(len(sarif["runs"][0]["results"]), 0)

    def test_cli_exit_codes_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rig_path = tmp_path / "rig.md"
            weak_path = tmp_path / "weak.md"
            rig_path.write_text(RIGOROUS_MANUSCRIPT, encoding="utf-8")
            weak_path.write_text(WEAK_MANUSCRIPT, encoding="utf-8")

            rc_ok = _prereview_radar.main([
                str(rig_path),
                "--out-dir", str(tmp_path / "out_ok"),
                "--min-score", "75",
            ])
            rc_fail = _prereview_radar.main([
                str(weak_path),
                "--out-dir", str(tmp_path / "out_fail"),
                "--min-score", "75",
                "--json",
            ])
            self.assertEqual(rc_ok, 0)
            self.assertEqual(rc_fail, 1)


if __name__ == "__main__":
    unittest.main()
