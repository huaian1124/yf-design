"""Unit tests for yf-design v5.51.0 Pillar 1: _math_consistency.py."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _math_consistency
import ui_audit


class TestMathConsistencyAuditor(unittest.TestCase):
    """Tests covering MATH001-MATH004, HTML/SARIF exports, and CLI dispatch."""

    def test_undefined_symbols_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "paper.tex"
            doc.write_text(
                r"""
\section{Method}
We optimize $L(\theta) = \theta + \lambda$ with regularizer $\lambda$.
Later we compute $\theta_t$ and $\theta_t$ again.
Here we sum $\sum_{i=1}^{n} \sin(i) + \log(k) + \exp(d) + \int dx$ in $\mathbb{R}$.
""",
                encoding="utf-8",
            )
            report = _math_consistency.audit_math_and_acronyms(doc)
            codes = {f["code"] for f in report["findings"]}
            self.assertIn("MATH001-UNDEFINED-SYMBOL", codes)
            undef_syms = {
                f["title"]
                for f in report["findings"]
                if f["code"] == "MATH001-UNDEFINED-SYMBOL"
            }
            self.assertTrue(any("\\lambda" in t for t in undef_syms), undef_syms)
            self.assertFalse(any("'i'" in t or "'k'" in t or "'d'" in t for t in undef_syms), undef_syms)

    def test_conflicting_alpha_definition_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "conflict.md"
            doc.write_text(
                "We update weights via $\\alpha$ where $\\alpha$ denotes the learning rate.\n"
                "For hypothesis testing, let $\\alpha$ be the significance level.\n",
                encoding="utf-8",
            )
            report = _math_consistency.audit_math_and_acronyms(doc)
            self.assertFalse(report["ok"])
            conflicts = [f for f in report["findings"] if f["code"] == "MATH002-CONFLICTING-SYMBOL"]
            self.assertGreaterEqual(len(conflicts), 1, report["findings"])
            self.assertIn("\\alpha", conflicts[0]["message"])

    def test_undefined_and_drifted_acronyms_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "acronyms.md"
            doc.write_text(
                "We evaluate GPU throughput and GPU latency using PDF and API metrics.\n"
                "The GNN outperforms baselines.\n"
                "We introduce a Graph Neural Network (GNN) architecture.\n"
                "Later we compare against a Convolutional Neural Network (CNN).\n"
                "Finally we test a Central Neural Network (CNN) variant.\n",
                encoding="utf-8",
            )
            report = _math_consistency.audit_math_and_acronyms(doc)
            undef = [f for f in report["findings"] if f["code"] == "MATH003-ACRONYM-UNDEFINED"]
            drift = [f for f in report["findings"] if f["code"] == "MATH004-ACRONYM-DRIFT"]
            self.assertTrue(any("GPU" in f["message"] for f in undef), undef)
            self.assertFalse(any("PDF" in f["message"] or "API" in f["message"] for f in undef), undef)
            self.assertTrue(any("GNN" in f["message"] for f in drift), drift)
            self.assertTrue(any("CNN" in f["message"] for f in drift), drift)

    def test_clean_manuscript_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "clean.tex"
            doc.write_text(
                r"""
We use a Vision Transformer (ViT) backbone trained with standard PDF and CSV logs.
The loss is $\mathcal{L} = \alpha + \beta$, where $\alpha$ denotes the learning rate,
$\beta$ is the momentum coefficient, and $\mu$ represents the batch mean.
We evaluate the ViT model with updated $\alpha$ and $\beta$ values and report $\mu$.
其中 $\theta$ 表示模型参数，后续再次使用 $\theta$。
""",
                encoding="utf-8",
            )
            report = _math_consistency.audit_math_and_acronyms(doc)
            self.assertTrue(report["ok"], report["findings"])
            self.assertEqual(report["error_count"], 0, report["findings"])
            self.assertEqual(report["warning_count"], 0, report["findings"])

    def test_html_report_zero_ui_audit_errors_and_sarif_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / "sample.md"
            doc.write_text(
                "We define $\\alpha$ as learning rate and later let $\\alpha$ be dropout rate.\n"
                "We test $\\omega$ and $\\omega$ with MLP and MLP.\n",
                encoding="utf-8",
            )
            html_out = root / "math_report.html"
            sarif_out = root / "math_report.sarif.json"
            report = _math_consistency.audit_math_and_acronyms(
                doc,
                out_html=html_out,
                sarif_out=sarif_out,
            )
            self.assertTrue(html_out.is_file())
            self.assertTrue(sarif_out.is_file())
            self.assertEqual(report["html_out"], str(html_out.resolve()))
            self.assertEqual(report["sarif_out"], str(sarif_out.resolve()))

            ui_res = ui_audit.audit_paths([html_out])
            self.assertEqual(ui_res["error_count"], 0, ui_res["findings"])

            sarif = json.loads(sarif_out.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertIn("runs", sarif)
            self.assertGreaterEqual(len(sarif["runs"][0]["results"]), 2)

    def test_cli_thesis_audit_math_check_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / "cli_test.md"
            doc.write_text(
                "Let $\\beta$ be the slope coefficient.\n"
                "We report $\\beta$ and evaluate a Support Vector Machine (SVM).\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "thesis_audit.py"),
                    "math-check",
                    str(doc),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["error_count"], 0)
            self.assertGreaterEqual(payload["symbol_count"], 1)
            self.assertGreaterEqual(payload["acronym_count"], 1)


if __name__ == "__main__":
    unittest.main()
