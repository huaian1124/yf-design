"""Tests for yf-design v5.54.0 Pillar 2: Single-Process Warm Batch Runner + --help --brief + --schema --compact."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _batch_runner
import yf_design


def _run_cli(*args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPTS / "yf_design.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )


class TestV5540BatchRunner(unittest.TestCase):
    def test_01_warm_batch_multi_real_commands(self) -> None:
        """真实单进程预热批处理串联 palette / qr / editorial-chart / ui-audit 并验证产物落盘。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            qr_path = root / "qr.svg"
            chart_spec = root / "chart.json"
            chart_out = root / "chart_out"
            chart_spec.write_text(
                json.dumps(
                    {
                        "type": "bar_ranked",
                        "title": "Warm Batch Metric",
                        "labels": ["A", "B", "C"],
                        "values": [12, 24, 18],
                    }
                ),
                encoding="utf-8",
            )
            html_page = root / "page.html"
            html_page.write_text(
                "<!doctype html><html lang='en'><head><title>Demo</title></head>"
                "<body><main><h1>Hello</h1><p>Accessible page body.</p></main></body></html>",
                encoding="utf-8",
            )

            manifest = {
                "jobs": [
                    {"id": "j_pal", "cmd": "palette", "args": ["--palette", "warm-editorial", "--json"]},
                    {"id": "j_qr", "cmd": "qr", "args": ["https://example.com", "--out", str(qr_path), "--json"], "depends_on": ["j_pal"]},
                    {"id": "j_chart", "cmd": "editorial-chart", "args": ["render", str(chart_spec), "--out", str(chart_out), "--formats", "svg,html", "--json"]},
                    {"id": "j_audit", "cmd": "ui-audit", "args": [str(html_page), "--json"], "depends_on": ["j_chart"]},
                ]
            }
            rep = _batch_runner.run_batch_manifest(manifest, compact=True)
            self.assertEqual(rep["mode"], "in_process_warm")
            self.assertTrue(rep["ok"], msg=json.dumps(rep, ensure_ascii=False))
            self.assertEqual(rep["total"], 4)
            self.assertEqual(rep["succeeded"], 4)
            self.assertEqual(rep["failed"], 0)
            self.assertEqual(rep["skipped"], 0)
            self.assertTrue(qr_path.is_file(), "qr.svg should exist")
            self.assertTrue(Path(f"{chart_out}.svg").is_file(), "chart_out.svg should exist")
            self.assertTrue(Path(f"{chart_out}.html").is_file(), "chart_out.html should exist")
            for item in rep["results"]:
                self.assertEqual(item["dispatch"], "in_process")

    def test_02_stop_on_error_true_skips_remaining(self) -> None:
        """stop_on_error=True 时首错即停并标记后续任务为 skipped。"""
        with tempfile.TemporaryDirectory() as tmp:
            qr_path = Path(tmp) / "should_not_exist.svg"
            manifest = {
                "stop_on_error": True,
                "jobs": [
                    {"id": "bad", "cmd": "unknown-cmd-xyz", "args": []},
                    {"id": "after", "cmd": "qr", "args": ["https://example.com", "--out", str(qr_path)]},
                ],
            }
            rep = _batch_runner.run_batch_manifest(manifest, compact=True)
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["failed"], 1)
            self.assertEqual(rep["skipped"], 1)
            self.assertEqual(rep["succeeded"], 0)
            self.assertEqual(rep["results"][1]["status"], "skipped")
            self.assertFalse(qr_path.exists())

    def test_03_stop_on_error_false_runs_independent_jobs(self) -> None:
        """stop_on_error=False 时失败任务仅阻塞其下游依赖，独立任务继续执行。"""
        with tempfile.TemporaryDirectory() as tmp:
            ok_qr = Path(tmp) / "ok.svg"
            dep_qr = Path(tmp) / "dep.svg"
            manifest = {
                "stop_on_error": False,
                "jobs": [
                    {"id": "bad", "cmd": "unknown-cmd-xyz", "args": []},
                    {"id": "dep", "cmd": "qr", "args": ["https://a.example", "--out", str(dep_qr)], "depends_on": ["bad"]},
                    {"id": "indep", "cmd": "qr", "args": ["https://b.example", "--out", str(ok_qr)], "depends_on": []},
                ],
            }
            rep = _batch_runner.run_batch_manifest(manifest, compact=True)
            self.assertFalse(rep["ok"])
            self.assertEqual(rep["failed"], 1)
            self.assertEqual(rep["skipped"], 1)
            self.assertEqual(rep["succeeded"], 1)
            self.assertFalse(dep_qr.exists())
            self.assertTrue(ok_qr.is_file())

    def test_04_dependency_cycle_detection(self) -> None:
        """存在依赖环时返回 ok=False 且附带清晰错误信息。"""
        manifest = {
            "jobs": [
                {"id": "a", "cmd": "palette", "args": [], "depends_on": ["b"]},
                {"id": "b", "cmd": "palette", "args": [], "depends_on": ["a"]},
            ]
        }
        rep = _batch_runner.run_batch_manifest(manifest, compact=True)
        self.assertFalse(rep["ok"])
        self.assertIn("error", rep)
        self.assertEqual(rep["skipped"], 2)

    def test_05_missing_dependency_detection(self) -> None:
        """引用不存在的 depends_on 时返回 ok=False 且不抛未捕获异常。"""
        manifest = {
            "jobs": [
                {"id": "a", "cmd": "palette", "args": [], "depends_on": ["nonexistent"]},
            ]
        }
        rep = _batch_runner.run_batch_manifest(manifest, compact=True)
        self.assertFalse(rep["ok"])
        self.assertIn("nonexistent", rep["error"])

    def test_06_topological_ordering(self) -> None:
        """倒序书写的依赖链应按拓扑顺序先执行上游再执行下游。"""
        with tempfile.TemporaryDirectory() as tmp:
            qr_path = Path(tmp) / "topo.svg"
            manifest = {
                "jobs": [
                    {"id": "second", "cmd": "qr", "args": ["https://topo.example", "--out", str(qr_path), "--json"], "depends_on": ["first"]},
                    {"id": "first", "cmd": "palette", "args": ["--palette", "academic-paper", "--json"]},
                ]
            }
            rep = _batch_runner.run_batch_manifest(manifest, compact=True)
            self.assertTrue(rep["ok"])
            self.assertEqual([r["id"] for r in rep["results"]], ["first", "second"])

    def test_07_compact_stdout_summarization(self) -> None:
        """compact=True 时纯文本 stdout 截断到 <=240 字符，JSON stdout 压缩为摘要字典。"""
        long_text = "x" * 500
        plain_sum = _batch_runner._summarize_stdout(long_text, compact=True)
        self.assertIsInstance(plain_sum, str)
        self.assertLessEqual(len(plain_sum), 240)

        json_payload = json.dumps({"ok": True, "output": "a.svg", "huge": "z" * 1000})
        json_sum = _batch_runner._summarize_stdout(json_payload, compact=True)
        self.assertIsInstance(json_sum, dict)
        self.assertEqual(json_sum["ok"], True)
        self.assertEqual(json_sum["output"], "a.svg")
        self.assertNotIn("huge", json_sum)

    def test_08_cli_batch_compact_mode(self) -> None:
        """CLI --batch <jobs.json> --compact --out <report.json> 返回 0 且输出单行紧凑 JSON。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            qr_path = root / "cli.svg"
            jobs_file = root / "jobs.json"
            report_file = root / "report.json"
            jobs_file.write_text(
                json.dumps(
                    {
                        "jobs": [
                            {"id": "p1", "cmd": "palette", "args": ["--palette", "warm-editorial", "--json"]},
                            {"id": "q1", "cmd": "qr", "args": ["https://cli.example", "--out", str(qr_path), "--json"]},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            proc = _run_cli("--batch", str(jobs_file), "--compact", "--out", str(report_file))
            self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
            out_line = proc.stdout.strip()
            self.assertEqual(len(out_line.splitlines()), 1, "compact output must be single-line")
            parsed = json.loads(out_line)
            self.assertTrue(parsed["ok"])
            self.assertEqual(parsed["succeeded"], 2)
            self.assertTrue(report_file.is_file())
            self.assertTrue(qr_path.is_file())

    def test_09_cli_help_brief(self) -> None:
        """CLI --help --brief 返回 0、长度 < 1200 且至少比 --help 小 3.5x。"""
        full_proc = _run_cli("--help")
        brief_proc = _run_cli("--help", "--brief")
        self.assertEqual(full_proc.returncode, 0)
        self.assertEqual(brief_proc.returncode, 0)
        self.assertIn("28 条门禁", full_proc.stdout)
        self.assertIn("--focus-audit", full_proc.stdout)
        self.assertLess(len(brief_proc.stdout), 1200)
        ratio = len(full_proc.stdout) / max(1, len(brief_proc.stdout))
        self.assertGreaterEqual(ratio, 3.5, f"expected >= 3.5x reduction, got {ratio:.2f}x")

    def test_10_cli_schema_compact(self) -> None:
        """CLI --schema docx --compact 返回 0 且输出单行紧凑 JSON。"""
        proc = _run_cli("--schema", "docx", "--compact")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        out = proc.stdout.strip()
        self.assertEqual(len(out.splitlines()), 1)
        data = json.loads(out)
        self.assertIsInstance(data, dict)

    def test_11_regression_command_count_and_line_budget(self) -> None:
        """硬性回归约束：COMMAND_GROUPS 子命令数恒为 39 且 yf_design.py 行数 <= 700。"""
        all_cmds = [cmd for _, items in yf_design.COMMAND_GROUPS for cmd, _, _ in items]
        self.assertEqual(len(all_cmds), 39)
        line_count = len((SCRIPTS / "yf_design.py").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(line_count, 700, f"yf_design.py exceeded 700 lines: {line_count}")


if __name__ == "__main__":
    unittest.main()
