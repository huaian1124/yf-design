"""yf-design v5.55.0 Pillar 1: Stress Corpus & Record Correction CLI tests."""
from __future__ import annotations

import ast
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
CORPUS_PATH = ROOT / "tests" / "stress_corpus.json"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import record_correction


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = record_correction.main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestV5550RecordCorrection(unittest.TestCase):
    def test_corpus_exists_and_has_at_least_26_entries(self) -> None:
        self.assertTrue(CORPUS_PATH.is_file(), "tests/stress_corpus.json must exist")
        data = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data.get("schema_version"), "1.0.0")
        entries = data.get("entries")
        self.assertIsInstance(entries, list)
        self.assertGreaterEqual(len(entries), 26)
        required = set(record_correction.REQUIRED_FIELDS)
        for entry in entries:
            self.assertEqual(set(entry.keys()), required)

    def test_corpus_category_counts_and_unique_ids(self) -> None:
        data = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        entries = data["entries"]
        ids = [e["id"] for e in entries]
        test_ids = [e["test_id"] for e in entries]
        self.assertEqual(len(ids), len(set(ids)), "Correction IDs must be unique")
        self.assertEqual(len(test_ids), len(set(test_ids)), "test_ids must be unique")

        counts: dict[str, int] = {}
        for entry in entries:
            counts[entry["category"]] = counts.get(entry["category"], 0) + 1
        min_expected = {
            "academic_math": 6,
            "prereview_audit": 4,
            "ui_a11y": 6,
            "media_compliance": 5,
            "perf_arch_runtime": 5,
        }
        self.assertEqual(set(counts.keys()), set(min_expected.keys()))
        for cat, min_cnt in min_expected.items():
            self.assertGreaterEqual(counts[cat], min_cnt, f"Category {cat} count {counts[cat]} < {min_cnt}")

    def test_list_cli_json_and_category_filter(self) -> None:
        rc, out, _ = _run_cli(["list", "--corpus", str(CORPUS_PATH), "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertGreaterEqual(payload["total"], 26)

        rc_f, out_f, _ = _run_cli(
            ["list", "--corpus", str(CORPUS_PATH), "--category", "ui_a11y", "--json"]
        )
        self.assertEqual(rc_f, 0)
        filtered = json.loads(out_f)
        self.assertGreaterEqual(filtered["total"], 6)
        self.assertTrue(all(e["category"] == "ui_a11y" for e in filtered["entries"]))

        rc_t, out_t, _ = _run_cli(["list", "--corpus", str(CORPUS_PATH), "--category", "academic_math"])
        self.assertEqual(rc_t, 0)
        self.assertIn("COR-001", out_t)
        self.assertIn("COR-006", out_t)

    def test_validate_cli_passes_on_real_corpus(self) -> None:
        rc, out, err = _run_cli(["validate", "--corpus", str(CORPUS_PATH), "--json"])
        self.assertEqual(rc, 0, msg=err)
        report = json.loads(out)
        self.assertTrue(report["ok"])
        self.assertEqual(report["errors"], [])
        self.assertGreaterEqual(report["total"], 26)

    def test_validate_check_tests_ast_hit_and_miss(self) -> None:
        data = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            test_file = tmp / "test_mock_stress.py"
            methods = "\n".join(
                f"    def {e['test_id']}(self):\n        pass\n" for e in data["entries"]
            )
            test_file.write_text(
                f"import unittest\nclass T(unittest.TestCase):\n{methods}",
                encoding="utf-8",
            )
            rc_ok, out_ok, _ = _run_cli(
                [
                    "validate",
                    "--corpus",
                    str(CORPUS_PATH),
                    "--check-tests",
                    "--test-file",
                    str(test_file),
                    "--json",
                ]
            )
            self.assertEqual(rc_ok, 0)
            self.assertTrue(json.loads(out_ok)["ok"])

            # Drop the last method to confirm missing test_id detection
            lines = test_file.read_text(encoding="utf-8").splitlines()
            test_file.write_text("\n".join(lines[:-2]) + "\n", encoding="utf-8")
            rc_fail, out_fail, _ = _run_cli(
                [
                    "validate",
                    "--corpus",
                    str(CORPUS_PATH),
                    "--check-tests",
                    "--test-file",
                    str(test_file),
                    "--json",
                ]
            )
            self.assertEqual(rc_fail, 1)
            fail_report = json.loads(out_fail)
            self.assertFalse(fail_report["ok"])
            last_test_id = data["entries"][-1]["test_id"]
            self.assertIn(last_test_id, fail_report["missing_tests"])

    def test_validate_rejects_invalid_category_and_duplicate_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad = Path(tmpdir) / "bad_corpus.json"
            bad.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0.0",
                        "entries": [
                            {
                                "id": "COR-900",
                                "version": "5.55.0",
                                "category": "bogus_category",
                                "symptom": "s",
                                "root_cause": "r",
                                "fix_summary": "f",
                                "test_id": "test_cor_900_bad",
                                "severity": "P1",
                            },
                            {
                                "id": "COR-900",
                                "version": "5.55.0",
                                "category": "ui_a11y",
                                "symptom": "s",
                                "root_cause": "r",
                                "fix_summary": "f",
                                "test_id": "test_cor_900_dup",
                                "severity": "P1",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            rc, out, _ = _run_cli(["validate", "--corpus", str(bad), "--json"])
            self.assertEqual(rc, 1)
            report = json.loads(out)
            self.assertFalse(report["ok"])
            joined = " | ".join(report["errors"])
            self.assertIn("invalid category", joined)
            self.assertIn("Duplicate id: COR-900", joined)

    def test_add_appends_atomically_and_normalizes_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_corpus = Path(tmpdir) / "stress_corpus.json"
            tmp_corpus.write_text(CORPUS_PATH.read_text(encoding="utf-8"), encoding="utf-8")

            base_count = len(json.loads(CORPUS_PATH.read_text(encoding="utf-8"))["entries"])
            rc, out, err = _run_cli(
                [
                    "add",
                    "--corpus",
                    str(tmp_corpus),
                    "--id",
                    "COR-991",
                    "--version",
                    "v5.55.0",
                    "--category",
                    "perf_arch_runtime",
                    "--symptom",
                    "Sample regression symptom",
                    "--root-cause",
                    "Sample root cause",
                    "--fix",
                    "Sample fix summary",
                    "--test-id",
                    "test_cor_991_sample_regression",
                    "--severity",
                    "P2",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, msg=err)
            res = json.loads(out)
            self.assertTrue(res["ok"])
            self.assertEqual(res["total"], base_count + 1)
            self.assertEqual(res["entry"]["version"], "5.55.0")

            saved = json.loads(tmp_corpus.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["entries"]), base_count + 1)
            self.assertEqual(saved["entries"][-1]["id"], "COR-991")

    def test_add_rejects_duplicate_id_and_leaves_corpus_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_corpus = Path(tmpdir) / "stress_corpus.json"
            original = CORPUS_PATH.read_text(encoding="utf-8")
            tmp_corpus.write_text(original, encoding="utf-8")

            rc, out, _ = _run_cli(
                [
                    "add",
                    "--corpus",
                    str(tmp_corpus),
                    "--id",
                    "COR-001",
                    "--version",
                    "5.55.0",
                    "--category",
                    "academic_math",
                    "--symptom",
                    "Duplicate test",
                    "--root-cause",
                    "Duplicate root cause",
                    "--fix",
                    "Duplicate fix",
                    "--test-id",
                    "test_cor_001_duplicate",
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            res = json.loads(out)
            self.assertFalse(res["ok"])
            self.assertIn("COR-001", res["error"])
            self.assertEqual(tmp_corpus.read_text(encoding="utf-8"), original)

    def test_add_scaffold_test_emits_parseable_unittest_method(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_corpus = Path(tmpdir) / "stress_corpus.json"
            tmp_corpus.write_text(CORPUS_PATH.read_text(encoding="utf-8"), encoding="utf-8")

            rc, out, err = _run_cli(
                [
                    "add",
                    "--corpus",
                    str(tmp_corpus),
                    "--id",
                    "COR-992",
                    "--version",
                    "5.55.0",
                    "--category",
                    "ui_a11y",
                    "--symptom",
                    "Button focus ring clipped by overflow container",
                    "--root-cause",
                    "Card wrapper used overflow: hidden",
                    "--fix",
                    "Added focus-visible inner outline inset",
                    "--test-id",
                    "test_cor_992_focus_ring_unclipped",
                    "--severity",
                    "P0",
                    "--scaffold-test",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, msg=err)
            res = json.loads(out)
            scaffold = res["scaffold_test"]
            self.assertIn("def test_cor_992_focus_ring_unclipped(self) -> None:", scaffold)
            self.assertIn("COR-992", scaffold)
            module_src = "import unittest\nclass Dummy(unittest.TestCase):\n" + scaffold
            ast.parse(module_src)


if __name__ == "__main__":
    unittest.main()
