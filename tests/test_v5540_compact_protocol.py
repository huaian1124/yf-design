"""yf-design v5.54.0 Pillar 1: Agent Compact Output Protocol & Compact Spec Schema tests."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _compact_output
import _spec_schema


def _build_verbose_audit_report(num_findings: int = 120) -> dict:
    findings = []
    for i in range(num_findings):
        if i % 15 == 0:
            sev = "error"
        elif i % 3 == 0:
            sev = "warning"
        else:
            sev = "info"
        findings.append(
            {
                "code": f"YF{i:03d}",
                "severity": sev,
                "line": i + 1,
                "column": (i % 40) + 1,
                "file": f"section_{i % 6}.tex",
                "message": (
                    f"Detailed diagnostic message #{i}: detected style or structural "
                    "mismatch against publication guidelines requiring review and fix. "
                    + ("extra context detail " * 5)
                ),
                "suggestion": "Apply recommended layout normalization rule.",
            }
        )
    return {
        "ok": False,
        "version": "5.54.0",
        "target": "pdf",
        "score": 78.5,
        "readiness_score": 82.0,
        "desk_reject_risk": "medium",
        "grade": "B",
        "total": num_findings,
        "succeeded": 10,
        "failed": 2,
        "cross_ref_ok": True,
        "passed": False,
        "rc": 1,
        "outputs": ["out/paper.pdf", "out/report.html"],
        "files": ["out/paper.pdf"],
        "html_out": "out/report.html",
        "sarif_out": "out/audit.sarif",
        "pdf_path": "out/paper.pdf",
        "docx_path": "out/paper.docx",
        "tex_path": "out/paper.tex",
        "portal_html": "out/portal.html",
        "findings": findings,
        "html": "<html><body>" + ("<div class='row'>audit detail</div>" * 250) + "</body></html>",
        "svg": "<svg>" + ("<path d='M0 0 L10 10 Z'/>" * 300) + "</svg>",
        "css": "body{margin:0}" * 200,
        "tex_source": "\\section{Intro}\n" * 200,
        "raw_text": "Extracted paper content paragraph. " * 250,
        "symbols": [{"name": f"sym_{i}", "meaning": "variable"} for i in range(80)],
        "acronyms": [{"abbr": f"AC{i}", "full": f"Acronym Full {i}"} for i in range(60)],
        "pages": [{"page": i + 1, "text": "page body " * 20} for i in range(12)],
        "elements": [{"id": f"el_{i}", "type": "box"} for i in range(100)],
    }


class TestV5540CompactProtocol(unittest.TestCase):
    def test_01_is_compact_env_truthy_and_falsy(self) -> None:
        for val in ("1", "true", "TRUE", "yes", "Yes", "on", "  on  "):
            with mock.patch.dict(os.environ, {"YF_COMPACT_OUTPUT": val}, clear=False):
                self.assertTrue(_compact_output.is_compact_env(), msg=f"val={val!r}")
        for val in ("", "0", "false", "no", "off", "random"):
            with mock.patch.dict(os.environ, {"YF_COMPACT_OUTPUT": val}, clear=False):
                self.assertFalse(_compact_output.is_compact_env(), msg=f"val={val!r}")
        env_without = {k: v for k, v in os.environ.items() if k != "YF_COMPACT_OUTPUT"}
        with mock.patch.dict(os.environ, env_without, clear=True):
            self.assertFalse(_compact_output.is_compact_env())

    def test_02_compact_payload_achieves_10x_byte_reduction(self) -> None:
        verbose = _build_verbose_audit_report(120)
        compact = _compact_output.compact_payload(verbose, max_findings=5, max_str_len=160)
        verbose_bytes = len(json.dumps(verbose, ensure_ascii=False, indent=2).encode("utf-8"))
        compact_bytes = len(
            json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        ratio = verbose_bytes / compact_bytes
        self.assertGreaterEqual(ratio, 10.0, f"Expected >= 10x reduction, got {ratio:.2f}x")

    def test_03_compact_payload_preserves_status_scalars(self) -> None:
        verbose = _build_verbose_audit_report(10)
        compact = _compact_output.compact_payload(verbose)
        for key in (
            "ok",
            "version",
            "target",
            "score",
            "readiness_score",
            "desk_reject_risk",
            "grade",
            "total",
            "succeeded",
            "failed",
            "cross_ref_ok",
            "passed",
            "rc",
        ):
            self.assertIn(key, compact)
            self.assertEqual(compact[key], verbose[key])

    def test_04_compact_payload_preserves_file_paths(self) -> None:
        verbose = _build_verbose_audit_report(5)
        compact = _compact_output.compact_payload(verbose)
        for key in (
            "outputs",
            "files",
            "html_out",
            "sarif_out",
            "pdf_path",
            "docx_path",
            "tex_path",
            "portal_html",
        ):
            self.assertIn(key, compact)
            self.assertEqual(compact[key], verbose[key])

    def test_05_error_findings_prioritized_and_capped(self) -> None:
        payload = {
            "ok": False,
            "findings": [
                {"code": "I1", "severity": "info", "line": 1, "message": "info msg"},
                {"code": "W1", "severity": "warning", "line": 2, "message": "warn msg"},
                {"code": "E1", "severity": "error", "line": 3, "message": "E" * 250},
                {"code": "I2", "severity": "info", "line": 4, "message": "info msg 2"},
                {"code": "E2", "severity": "P0", "line": 5, "message": "critical error"},
                {"code": "W2", "severity": "P1", "line": 6, "message": "major warning"},
            ],
        }
        compact = _compact_output.compact_payload(payload, max_findings=4, max_str_len=120)
        self.assertEqual(compact["counts"], {"error": 2, "warning": 2, "info": 2, "total": 6})
        top = compact["top_findings"]
        self.assertEqual(len(top), 4)
        self.assertEqual([f["severity"] for f in top], ["error", "error", "warning", "warning"])
        self.assertEqual(set(top[0].keys()), {"code", "severity", "line", "message"})
        self.assertLessEqual(len(top[0]["message"]), 120)

    def test_06_strips_bulky_blobs_and_adds_telemetry(self) -> None:
        verbose = _build_verbose_audit_report(6)
        verbose["raw_html"] = "<div>raw</div>" * 50
        compact = _compact_output.compact_payload(verbose)
        for blob_key in (
            "svg",
            "html",
            "raw_html",
            "css",
            "tex_source",
            "raw_text",
            "symbols",
            "acronyms",
            "pages",
            "elements",
        ):
            self.assertNotIn(blob_key, compact)
        for chars_key in ("svg", "html", "raw_html", "css", "tex_source", "raw_text"):
            self.assertEqual(compact[f"{chars_key}_chars"], len(verbose[chars_key]))
        for count_key in ("symbols", "acronyms", "pages", "elements"):
            self.assertEqual(compact[f"{count_key}_count"], len(verbose[count_key]))

    def test_07_combines_multiple_finding_list_keys(self) -> None:
        payload = {
            "findings": [{"code": "F1", "severity": "info", "line": 1, "message": "f"}],
            "issues": [{"code": "I1", "severity": "warning", "line": 2, "message": "i"}],
            "violations": [{"code": "V1", "severity": "error", "line": 3, "message": "v"}],
            "action_items": [{"code": "A1", "severity": "warn", "line": 4, "message": "a"}],
        }
        compact = _compact_output.compact_payload(payload, max_findings=3)
        self.assertEqual(compact["counts"], {"error": 1, "warning": 2, "info": 1, "total": 4})
        self.assertEqual(len(compact["top_findings"]), 3)
        self.assertEqual(compact["top_findings"][0]["code"], "V1")

    def test_08_format_agent_json_compact_writes_full_out(self) -> None:
        verbose = _build_verbose_audit_report(30)
        with tempfile.TemporaryDirectory() as tmp:
            full_path = Path(tmp) / "nested" / "full_report.json"
            out_str = _compact_output.format_agent_json(
                verbose, compact=True, full_out=full_path, max_findings=3
            )
            # Single-line minified JSON
            self.assertNotIn("\n", out_str)
            parsed_summary = json.loads(out_str)
            self.assertEqual(parsed_summary["full_report"], str(full_path))
            self.assertEqual(len(parsed_summary["top_findings"]), 3)
            # Lossless full report on disk
            self.assertTrue(full_path.exists())
            parsed_full = json.loads(full_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed_full, verbose)

    def test_09_format_agent_json_respects_env_var_when_compact_none(self) -> None:
        payload = {"ok": True, "score": 95, "html": "<p>hi</p>" * 20}
        with mock.patch.dict(os.environ, {"YF_COMPACT_OUTPUT": "1"}, clear=False):
            compact_str = _compact_output.format_agent_json(payload, compact=None)
        self.assertNotIn("\n", compact_str)
        parsed = json.loads(compact_str)
        self.assertNotIn("html", parsed)
        self.assertIn("html_chars", parsed)

        env_without = {k: v for k, v in os.environ.items() if k != "YF_COMPACT_OUTPUT"}
        with mock.patch.dict(os.environ, env_without, clear=True):
            pretty_str = _compact_output.format_agent_json(payload, compact=None)
        self.assertIn("\n", pretty_str)
        self.assertEqual(json.loads(pretty_str), payload)

    def test_10_get_spec_schema_compact_all_16_targets_and_size_reduction(self) -> None:
        self.assertEqual(len(_spec_schema.SUPPORTED_TARGETS), 16)
        for target in _spec_schema.SUPPORTED_TARGETS:
            with self.subTest(target=target):
                full = _spec_schema.get_spec_schema(target)
                compact = _spec_schema.get_spec_schema_compact(target)
                self.assertEqual(set(compact.keys()), {"target", "required", "optional", "aliases"})
                self.assertEqual(compact["target"], target)
                self.assertEqual(compact["required"], list(full["required_fields"].keys()))
                self.assertEqual(compact["optional"], list(full["optional_fields"].keys()))
                self.assertEqual(compact["aliases"], full["aliases"])
                full_len = len(json.dumps(full, ensure_ascii=False, indent=2).encode("utf-8"))
                compact_len = len(
                    json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                )
                ratio = full_len / compact_len
                self.assertGreaterEqual(
                    ratio, 3.0, f"{target}: expected >= 3x reduction, got {ratio:.2f}x"
                )

    def test_11_get_spec_schema_compact_unknown_target_raises(self) -> None:
        with self.assertRaises(ValueError):
            _spec_schema.get_spec_schema_compact("does-not-exist")


if __name__ == "__main__":
    unittest.main()
