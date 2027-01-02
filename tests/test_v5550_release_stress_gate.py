"""yf-design v5.55.0 Pillar 3 tests: permanent stress gate & performance budgets in tools/release.py."""
from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import release  # noqa: E402


class TestV5550ReleaseStressGate(unittest.TestCase):
    def test_help_exposes_stress_flags(self) -> None:
        script = TOOLS_DIR / "release.py"
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(script), "--help"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--stress-only", proc.stdout)
        self.assertIn("--skip-stress", proc.stdout)

    def test_run_stress_and_perf_gate_returns_structured_dict(self) -> None:
        def _fake_run(cmd, **kwargs):
            m = mock.Mock()
            m.returncode = 0
            cmd_str = " ".join(str(x) for x in cmd)
            if "bench_perf.py" in cmd_str:
                m.stdout = json.dumps(
                    {
                        "invocation": {"total_import_ms": 120.5},
                        "memory": {"max_py_peak_mb": 14.2},
                        "tokens": {"total_est_tokens": 3500},
                        "budget_check": {"ok": True, "violations": []},
                    }
                )
            elif "record_correction.py" in cmd_str:
                m.stdout = json.dumps({"ok": True, "count": 42})
            else:
                m.stdout = ""
            m.stderr = ""
            return m

        with mock.patch.object(release.subprocess, "run", side_effect=_fake_run):
            res = release.run_stress_and_perf_gate(python_exe=sys.executable)

        for key in (
            "ok",
            "stress_tests_ok",
            "perf_budgets_ok",
            "corpus_valid",
            "corpus_count",
            "elapsed_ms",
            "errors",
        ):
            self.assertIn(key, res)
        self.assertTrue(res["ok"])
        self.assertTrue(res["stress_tests_ok"])
        self.assertTrue(res["perf_budgets_ok"])
        self.assertTrue(res["corpus_valid"])
        self.assertEqual(res["errors"], [])
        self.assertIsInstance(res["elapsed_ms"], (int, float))

    def test_run_stress_and_perf_gate_propagates_subprocess_failure(self) -> None:
        def _fake_fail(cmd, **kwargs):
            m = mock.Mock()
            cmd_str = " ".join(str(x) for x in cmd)
            if "bench_perf.py" in cmd_str:
                m.returncode = 1
                m.stdout = json.dumps(
                    {
                        "budget_check": {
                            "ok": False,
                            "violations": [{"metric": "skill_md_lines", "actual": 99, "budget": 50}],
                        }
                    }
                )
                m.stderr = "budget exceeded"
            else:
                m.returncode = 0
                m.stdout = json.dumps({"ok": True, "count": 5}) if "record_correction.py" in cmd_str else ""
                m.stderr = ""
            return m

        with mock.patch.object(release.subprocess, "run", side_effect=_fake_fail):
            res = release.run_stress_and_perf_gate(python_exe=sys.executable)

        self.assertFalse(res["ok"])
        self.assertFalse(res["perf_budgets_ok"])
        self.assertGreaterEqual(len(res["errors"]), 1)

    def test_run_stress_and_perf_gate_gracefully_skips_missing_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-stress-empty-") as td:
            fake_repo = Path(td)
            with mock.patch.object(release, "REPO", fake_repo):
                with mock.patch.object(release.subprocess, "run") as mock_run:
                    res = release.run_stress_and_perf_gate(python_exe=sys.executable)
                    mock_run.assert_not_called()

        self.assertTrue(res["ok"])
        self.assertTrue(res["stress_tests_ok"])
        self.assertTrue(res["perf_budgets_ok"])
        self.assertTrue(res["corpus_valid"])
        self.assertEqual(res["corpus_count"], 0)
        self.assertEqual(res["errors"], [])

    def test_stress_only_compact_and_failure_exit_code(self) -> None:
        ok_payload = {
            "ok": True,
            "stress_tests_ok": True,
            "stress_ms": 10.0,
            "perf_budgets_ok": True,
            "perf_ms": 20.0,
            "perf_summary": {"ok": True, "violations": []},
            "corpus_valid": True,
            "corpus_count": 12,
            "elapsed_ms": 30.0,
            "errors": [],
        }
        buf_ok = io.StringIO()
        with mock.patch.object(release, "run_stress_and_perf_gate", return_value=ok_payload):
            with mock.patch.object(sys, "stdout", buf_ok):
                rc_ok = release.main(["--stress-only", "--compact"])
        self.assertEqual(rc_ok, 0)
        line = buf_ok.getvalue().strip()
        self.assertEqual(len(line.splitlines()), 1)
        data = json.loads(line)
        self.assertTrue(data["ok"])
        self.assertEqual(data["corpus_count"], 12)

        fail_payload = dict(ok_payload, ok=False, stress_tests_ok=False, errors=["boom"])
        buf_fail = io.StringIO()
        with mock.patch.object(release, "run_stress_and_perf_gate", return_value=fail_payload):
            with mock.patch.object(sys, "stdout", buf_fail):
                rc_fail = release.main(["--stress-only"])
        self.assertEqual(rc_fail, 1)
        self.assertFalse(json.loads(buf_fail.getvalue())["ok"])

    def test_main_fails_fast_before_run_all_when_stress_gate_fails(self) -> None:
        fail_payload = {
            "ok": False,
            "stress_tests_ok": False,
            "perf_budgets_ok": True,
            "corpus_valid": True,
            "corpus_count": 0,
            "elapsed_ms": 5.0,
            "errors": ["regression"],
        }
        fake_budget = {"ok": True, "version": "5.55.0"}
        with mock.patch.object(release, "audit_skill_hygiene", return_value=fake_budget):
            with mock.patch.object(release, "run_stress_and_perf_gate", return_value=fail_payload) as mock_gate:
                with mock.patch.object(release.subprocess, "run") as mock_sub:
                    with self.assertRaises(SystemExit) as ctx:
                        release.main([])
                    mock_gate.assert_called_once()
                    mock_sub.assert_not_called()
        self.assertIn("regression", str(ctx.exception))

    def test_hygiene_only_compact_still_passes(self) -> None:
        script = TOOLS_DIR / "release.py"
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(script), "--hygiene-only", "--compact"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout.strip())
        self.assertTrue(data["ok"])


if __name__ == "__main__":
    unittest.main()
