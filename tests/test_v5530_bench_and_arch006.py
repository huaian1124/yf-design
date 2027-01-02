"""Tests for yf-design v5.53.0 Pillar 4: ARCH006 CLI heavy-import guardrail & 5-axis bench_perf.py."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
BENCH_SCRIPT = REPO_ROOT / "tools" / "bench_perf.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import _perf_audit
import bench_perf


class BenchAndArch006Tests(unittest.TestCase):
    def test_cli_entry_scripts_discovered_from_command_groups(self) -> None:
        self.assertIsInstance(_perf_audit.CLI_ENTRY_SCRIPTS, frozenset)
        self.assertIn("figure_chart.py", _perf_audit.CLI_ENTRY_SCRIPTS)
        self.assertIn("visual_diff.py", _perf_audit.CLI_ENTRY_SCRIPTS)
        self.assertNotIn("__builtin__", _perf_audit.CLI_ENTRY_SCRIPTS)

    def test_audit_cli_heavy_imports_detects_matplotlib_toplevel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "yf_design.py").write_text(
                'COMMAND_GROUPS = (("demo", (("fig", "bad_cli.py", "demo"),)),)\n',
                encoding="utf-8",
            )
            (root / "bad_cli.py").write_text(
                "import matplotlib.pyplot as plt\n\ndef main():\n    return 0\n",
                encoding="utf-8",
            )
            report = _perf_audit.audit_cli_heavy_imports(root)
            self.assertFalse(report["ok"])
            self.assertIn("bad_cli.py", report["cli_heavy_imports"])
            self.assertIn("matplotlib", report["cli_heavy_imports"]["bad_cli.py"])
            codes = [f["code"] for f in report["findings"]]
            self.assertIn("ARCH006-CLI-HEAVY-TOPLEVEL-IMPORT", codes)

    def test_audit_cli_heavy_imports_passes_clean_lazy_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "yf_design.py").write_text(
                'COMMAND_GROUPS = (("demo", (("fig", "clean_cli.py", "demo"),)),)\n',
                encoding="utf-8",
            )
            (root / "clean_cli.py").write_text(
                "def render():\n    import matplotlib.pyplot as plt\n    return plt\n",
                encoding="utf-8",
            )
            report = _perf_audit.audit_cli_heavy_imports(root)
            self.assertTrue(report["ok"], msg=report["findings"])
            self.assertEqual(report["cli_heavy_imports"], {})
            self.assertEqual(report["error_count"], 0)

    def test_audit_architecture_default_opt_in_false_and_includes_dict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "yf_design.py").write_text(
                'COMMAND_GROUPS = (("demo", (("fig", "bad_cli.py", "demo"),)),)\n',
                encoding="utf-8",
            )
            (root / "bad_cli.py").write_text(
                "import numpy as np\n\ndef main():\n    return np.zeros(1)\n",
                encoding="utf-8",
            )
            report_default = _perf_audit.audit_architecture(root)
            self.assertTrue(report_default["ok"])
            self.assertIn("cli_heavy_imports", report_default)
            self.assertIn("bad_cli.py", report_default["cli_heavy_imports"])
            self.assertEqual(
                [f for f in report_default["findings"] if f["code"] == "ARCH006-CLI-HEAVY-TOPLEVEL-IMPORT"],
                [],
            )

            report_strict = _perf_audit.audit_architecture(root, check_cli_heavy_imports=True)
            self.assertFalse(report_strict["ok"])
            codes = [f["code"] for f in report_strict["findings"]]
            self.assertIn("ARCH006-CLI-HEAVY-TOPLEVEL-IMPORT", codes)

    def test_bench_perf_quick_json_outputs_five_sections(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(BENCH_SCRIPT), "--quick", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        payload = json.loads(proc.stdout)
        for key in ("invocation", "memory", "generation", "tokens", "code_size"):
            self.assertIn(key, payload)
        self.assertTrue(payload["generation"]["skipped"])
        self.assertGreater(payload["code_size"]["scripts"]["file_count"], 0)
        self.assertGreater(payload["tokens"]["skill_md"]["chars"], 0)

    def test_bench_perf_baseline_comparison_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            baseline_path = Path(tmp) / "baseline.json"
            baseline = {
                "invocation": {
                    "total_import_ms": 10000.0,
                    "total_help_ms": 5000.0,
                    "entrypoints": {
                        "yf_design": {"import_ms": 1000.0, "help_ms": 1000.0},
                    },
                },
                "memory": {"max_py_peak_mb": 100.0, "max_rss_mb": 500.0},
                "generation": {"avg_ms": 4000.0},
                "tokens": {"total_est_tokens": 50000, "skill_md": {"chars": 8000}},
                "code_size": {
                    "scripts": {"total_kb": 10000.0},
                    "release_zip": {"kb": 5000.0},
                },
            }
            baseline_path.write_text(json.dumps(baseline), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(BENCH_SCRIPT),
                    "--baseline",
                    str(baseline_path),
                    "--quick",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertIn("comparison", payload)
            comp = payload["comparison"]
            for section in ("invocation", "memory", "generation", "tokens", "code_size"):
                self.assertIn(section, comp)
            self.assertIsNotNone(comp["invocation"]["speedup_x"])
            self.assertGreater(comp["invocation"]["speedup_x"], 0)
            self.assertIsNotNone(comp["tokens"]["reduction_x"])
            self.assertGreater(comp["tokens"]["reduction_x"], 0)

    def test_bench_perf_out_writes_valid_utf8_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "nested" / "bench_out.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(BENCH_SCRIPT),
                    "--out",
                    str(out_path),
                    "--quick",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_path.is_file())
            payload = json.loads(out_path.read_text(encoding="utf-8"))
            for key in ("invocation", "memory", "generation", "tokens", "code_size"):
                self.assertIn(key, payload)

    def test_compare_with_baseline_exact_ratios(self) -> None:
        baseline = {
            "invocation": {
                "total_import_ms": 1000.0,
                "total_help_ms": 800.0,
                "entrypoints": {"yf_design": {"import_ms": 200.0, "help_ms": 400.0}},
            },
            "memory": {"max_py_peak_mb": 20.0, "max_rss_mb": 100.0},
            "generation": {"avg_ms": 3000.0},
            "tokens": {"total_est_tokens": 1000, "skill_md": {"chars": 2000}},
            "code_size": {"scripts": {"total_kb": 500.0}, "release_zip": {"kb": 200.0}},
        }
        current = {
            "invocation": {
                "total_import_ms": 500.0,
                "total_help_ms": 400.0,
                "entrypoints": {"yf_design": {"import_ms": 100.0, "help_ms": 200.0}},
            },
            "memory": {"max_py_peak_mb": 10.0, "max_rss_mb": 50.0},
            "generation": {"avg_ms": 1500.0},
            "tokens": {"total_est_tokens": 500, "skill_md": {"chars": 1000}},
            "code_size": {"scripts": {"total_kb": 250.0}, "release_zip": {"kb": 100.0}},
        }
        comp = bench_perf.compare_with_baseline(current, baseline)
        self.assertEqual(comp["invocation"]["speedup_x"], 2.0)
        self.assertEqual(comp["invocation"]["entrypoints"]["yf_design"]["import_speedup_x"], 2.0)
        self.assertEqual(comp["memory"]["reduction_x"], 2.0)
        self.assertEqual(comp["generation"]["speedup_x"], 2.0)
        self.assertEqual(comp["tokens"]["reduction_x"], 2.0)
        self.assertEqual(comp["code_size"]["reduction_x"], 2.0)
        self.assertEqual(comp["code_size"]["zip_reduction_x"], 2.0)

    def test_check_budgets_pass_and_violation(self) -> None:
        good = {
            "invocation": {
                "entrypoints": {
                    "yf_design": {"import_ms": 200.0},
                    "figure_chart": {"import_ms": 500.0},
                    "visual_diff": {"import_ms": 300.0},
                }
            },
            "memory": {"modules": {"figure_chart": {"py_peak_mb": 4.0}}},
            "tokens": {"skill_md": {"lines": 40}},
        }
        res_ok = bench_perf.check_budgets(good)
        self.assertTrue(res_ok["ok"])
        self.assertEqual(res_ok["violations"], [])

        bad = {
            "invocation": {
                "entrypoints": {
                    "yf_design": {"import_ms": 999.0},
                    "figure_chart": {"import_ms": 1500.0},
                    "visual_diff": {"import_ms": 300.0},
                }
            },
            "memory": {"modules": {"figure_chart": {"py_peak_mb": 12.5}}},
            "tokens": {"skill_md": {"lines": 60}},
        }
        res_bad = bench_perf.check_budgets(bad)
        self.assertFalse(res_bad["ok"])
        violated_metrics = {v["metric"] for v in res_bad["violations"]}
        self.assertEqual(
            violated_metrics,
            {
                "yf_design_import_ms",
                "figure_chart_import_ms",
                "figure_chart_py_peak_mb",
                "skill_md_lines",
            },
        )


if __name__ == "__main__":
    unittest.main()
