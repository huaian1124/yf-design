"""Tests for yf-design v5.52.0 Pillar 2: AST architecture guardrails & cold-start auditor."""
from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _perf_audit
import setup_runtime


class ArchitecturePerfGuardsTests(unittest.TestCase):
    def test_real_repo_audit_ok_and_script_count(self) -> None:
        report = _perf_audit.audit_architecture(SCRIPTS_DIR)
        self.assertTrue(report["ok"], msg=f"Unexpected findings: {report['findings']}")
        self.assertGreaterEqual(report["script_count"], 120)
        self.assertGreaterEqual(report["package_count"], 6)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertIsNone(report["cold_start"])
        self.assertIsNone(report["sarif_out"])

    def test_real_repo_zero_syntax_errors(self) -> None:
        report = _perf_audit.audit_architecture(SCRIPTS_DIR)
        syntax_errors = [f for f in report["findings"] if f["code"] == "ARCH001-SYNTAX-ERROR"]
        self.assertEqual(syntax_errors, [])

    def test_synthetic_syntax_error_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")
            report = _perf_audit.audit_architecture(root)
            self.assertFalse(report["ok"])
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("ARCH001-SYNTAX-ERROR", codes)

    def test_real_repo_entry_no_heavy_toplevel_imports(self) -> None:
        report = _perf_audit.audit_architecture(SCRIPTS_DIR)
        self.assertEqual(report["heavy_imports_in_entry"], [])
        heavy_findings = [
            f for f in report["findings"] if f["code"] == "ARCH002-HEAVY-TOPLEVEL-IMPORT"
        ]
        self.assertEqual(heavy_findings, [])

    def test_synthetic_heavy_toplevel_import_caught(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "yf_design.py").write_text(
                "import matplotlib.pyplot as plt\n\ndef main():\n    return 0\n",
                encoding="utf-8",
            )
            report = _perf_audit.audit_architecture(root)
            self.assertFalse(report["ok"])
            self.assertIn("matplotlib", report["heavy_imports_in_entry"])
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("ARCH002-HEAVY-TOPLEVEL-IMPORT", codes)

    def test_synthetic_heavy_import_inside_function_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "yf_design.py").write_text(
                "def lazy_helper():\n    import matplotlib\n    return matplotlib\n",
                encoding="utf-8",
            )
            report = _perf_audit.audit_architecture(root)
            self.assertTrue(report["ok"], msg=report["findings"])
            self.assertEqual(report["heavy_imports_in_entry"], [])

    def test_real_repo_brand_isolation_ok(self) -> None:
        report = _perf_audit.audit_architecture(SCRIPTS_DIR)
        self.assertTrue(report["brand_isolation_ok"])
        brand_findings = [
            f for f in report["findings"] if f["code"] == "ARCH003-BRAND-ISOLATION-VIOLATION"
        ]
        self.assertEqual(brand_findings, [])

    def test_synthetic_brand_isolation_violation_caught(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "_brand_guide"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "bad.py").write_text(
                "def leak():\n    import poster\n    return poster\n",
                encoding="utf-8",
            )
            report = _perf_audit.audit_architecture(root)
            self.assertFalse(report["ok"])
            self.assertFalse(report["brand_isolation_ok"])
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("ARCH003-BRAND-ISOLATION-VIOLATION", codes)

    def test_real_repo_facade_line_budgets_ok(self) -> None:
        report = _perf_audit.audit_architecture(SCRIPTS_DIR)
        for facade, budget in _perf_audit.FACADE_LINE_BUDGETS.items():
            self.assertIn(facade, report["facade_lines"])
            self.assertLessEqual(report["facade_lines"][facade], budget)

    def test_synthetic_oversized_facade_caught(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            budget = _perf_audit.FACADE_LINE_BUDGETS["visual_diff.py"]
            (root / "visual_diff.py").write_text("x = 1\n" * (budget + 5), encoding="utf-8")
            report = _perf_audit.audit_architecture(root)
            self.assertFalse(report["ok"])
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("ARCH004-FACADE-LINE-BUDGET", codes)

    def test_synthetic_broken_relative_import_caught(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "_demo_pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "mod.py").write_text("from . import nonexistent_sibling\n", encoding="utf-8")
            report = _perf_audit.audit_architecture(root)
            self.assertFalse(report["ok"])
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("ARCH005-BROKEN-INTERNAL-IMPORT", codes)

    def test_measure_cold_start_within_budget(self) -> None:
        perf = _perf_audit.measure_cold_start(SCRIPTS_DIR)
        self.assertTrue(perf["version_ok"])
        self.assertTrue(perf["help_ok"])
        self.assertGreater(perf["version_ms"], 0)
        self.assertGreater(perf["help_ms"], 0)
        self.assertLess(perf["version_ms"], 5000)
        self.assertLess(perf["help_ms"], 5000)

    def test_sarif_export_valid_2_1_0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "arch.sarif.json"
            report = _perf_audit.audit_architecture(SCRIPTS_DIR, sarif_out=out_path)
            self.assertTrue(out_path.is_file())
            self.assertEqual(report["sarif_out"], str(out_path.resolve()))
            payload = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["version"], "2.1.0")
            self.assertIn("runs", payload)
            self.assertEqual(len(payload["runs"]), 1)

    def test_setup_runtime_doctor_json_preserves_contract_without_audit_arch(self) -> None:
        stdout = StringIO()
        with patch.object(sys, "argv", ["setup_runtime.py", "--doctor", "--json"]), redirect_stdout(
            stdout
        ):
            code = setup_runtime.main()
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertNotIn("architecture_audit", payload)
        self.assertIn("capabilities", payload)
        self.assertIn("python", payload)

    def test_setup_runtime_doctor_with_audit_arch_includes_report(self) -> None:
        stdout = StringIO()
        with patch.object(
            sys, "argv", ["setup_runtime.py", "--doctor", "--audit-arch", "--json"]
        ), redirect_stdout(stdout):
            code = setup_runtime.main()
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertIn("architecture_audit", payload)
        arch = payload["architecture_audit"]
        self.assertTrue(arch["ok"])
        self.assertGreaterEqual(arch["script_count"], 120)
        self.assertIsNotNone(arch["cold_start"])


if __name__ == "__main__":
    unittest.main()
