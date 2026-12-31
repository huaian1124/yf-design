"""v5.43.0 Pillar 2 单元测试：CONSORT 2025 流程图 + 样本量守恒校验 + Table 1 RCT-SMD 模式。"""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS_DIR = _REPO_ROOT / "yf-design" / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _figure_audit  # noqa: E402
import stats_engine  # noqa: E402
from _clinical_omics import consort_flow  # noqa: E402


def _make_two_arm_consort() -> dict:
    return {
        "title": "CONSORT 2025 Two-Arm RCT Flow Diagram",
        "assessed": 420,
        "excluded_total": 120,
        "excluded_reasons": [
            {"label": "Did not meet inclusion criteria", "n": 75},
            {"label": "Declined to participate", "n": 30},
            {"label": "Other reasons", "n": 15},
        ],
        "randomized": 300,
        "arms": [
            {
                "name": "Intervention",
                "allocated": 150,
                "received": 146,
                "not_received": 4,
                "not_received_reasons": [{"label": "Withdrew prior to dosing", "n": 4}],
                "discontinued": 12,
                "discontinued_reasons": [{"label": "Adverse event", "n": 7}, {"label": "Patient request", "n": 5}],
                "lost_to_followup_primary": 6,
                "analyzed": 142,
                "excluded_analysis": 2,
                "excluded_analysis_reasons": [{"label": "Missing baseline ECG", "n": 2}],
            },
            {
                "name": "Control",
                "allocated": 150,
                "received": 148,
                "not_received": 2,
                "not_received_reasons": [{"label": "Protocol deviation", "n": 2}],
                "discontinued": 8,
                "discontinued_reasons": [{"label": "Switch to standard therapy", "n": 8}],
                "lost_to_followup_primary": 5,
                "analyzed": 144,
                "excluded_analysis": 1,
                "excluded_analysis_reasons": [{"label": "Ineligible after review", "n": 1}],
            },
        ],
    }


def _make_three_arm_consort() -> dict:
    return {
        "title": "CONSORT 2025 Three-Arm Dose-Ranging Trial",
        "assessed": 500,
        "excluded_total": 140,
        "excluded_reasons": [
            ("Screen failure", 95),
            ("Withdrew consent", 45),
        ],
        "randomized": 360,
        "arms": [
            {
                "name": "Low Dose",
                "allocated": 120,
                "received": 118,
                "not_received": 2,
                "discontinued": 5,
                "lost_to_followup_primary": 3,
                "analyzed": 116,
                "excluded_analysis": 1,
            },
            {
                "name": "High Dose",
                "allocated": 120,
                "received": 115,
                "not_received": 5,
                "discontinued": 11,
                "lost_to_followup_primary": 4,
                "analyzed": 114,
                "excluded_analysis": 2,
            },
            {
                "name": "Placebo",
                "allocated": 120,
                "received": 119,
                "not_received": 1,
                "discontinued": 4,
                "lost_to_followup_primary": 2,
                "analyzed": 117,
                "excluded_analysis": 1,
            },
        ],
    }


def _make_rct_rows() -> list[dict]:
    rng = np.random.default_rng(42)
    rows: list[dict] = []
    for arm, age_mu, bmi_mu, male_p in (("Treatment", 62.0, 27.5, 0.72), ("Control", 54.0, 27.3, 0.48)):
        for i in range(60):
            rows.append({
                "PatientID": f"{arm[0]}{i:03d}",
                "Arm": arm,
                "Age": round(float(rng.normal(age_mu, 8.0)), 1),
                "BMI": round(float(rng.normal(bmi_mu, 3.0)), 1),
                "Sex": "Male" if float(rng.random()) < male_p else "Female",
                "Stage": str(rng.choice(["I", "II", "III"], p=[0.3, 0.4, 0.3])),
            })
    return rows


class TestV5430Consort2025Table1Smd(unittest.TestCase):
    def test_01_consort_count_validation_conserved_and_errors(self) -> None:
        """测试 1：守恒数据返回 []，故意写错人数触发对应守恒告警。"""
        ok_panel = _make_two_arm_consort()
        self.assertEqual(consort_flow.validate_consort_counts(ok_panel), [])

        bad = _make_two_arm_consort()
        bad["excluded_total"] = 110
        bad["arms"][0]["allocated"] = 160
        bad["arms"][0]["received"] = 150
        bad["arms"][0]["not_received"] = 12
        bad["arms"][1]["analyzed"] = 149
        bad["arms"][1]["lost_to_followup_primary"] = 5
        bad["arms"][1]["excluded_analysis"] = 1
        warnings = consort_flow.validate_consort_counts(bad)
        codes = {w["code"] for w in warnings}
        self.assertIn("CONSORT-ENROLLMENT-MISMATCH", codes)
        self.assertIn("CONSORT-EXCLUDED-REASONS-MISMATCH", codes)
        self.assertIn("CONSORT-ALLOCATION-SUM-MISMATCH", codes)
        self.assertIn("CONSORT-RECEIVED-MISMATCH", codes)
        self.assertIn("CONSORT-ANALYSIS-EXCEEDS-ALLOCATED", codes)
        for w in warnings:
            self.assertIn("severity", w)
            self.assertIn("stage", w)
            self.assertIn("message", w)

        neg = _make_two_arm_consort()
        neg["arms"][0]["lost_to_followup_primary"] = -1
        neg_codes = {w["code"] for w in consort_flow.validate_consort_counts(neg)}
        self.assertIn("CONSORT-NEG-COUNT", neg_codes)

    def test_02_consort_two_and_three_arm_render_and_audit(self) -> None:
        """测试 2：双臂与三臂 CONSORT 2025 流程图渲染 PNG 并通过布局审计（无重叠）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5430-consort-") as td:
            for name, panel in (("two_arm", _make_two_arm_consort()), ("three_arm", _make_three_arm_consort())):
                fig, ax = plt.subplots(figsize=(10.5, 7.2), dpi=150)
                try:
                    meta = consort_flow.draw_consort_flow_panel(ax, panel, style="academic-paper")
                    self.assertEqual(meta["type"], "consort_flow")
                    self.assertEqual(meta["randomized"], panel["randomized"])
                    self.assertEqual(meta["arms_count"], len(panel["arms"]))
                    self.assertEqual(meta["count_warnings"], [])

                    out_png = Path(td) / f"consort_{name}.png"
                    fig.savefig(str(out_png), dpi=150, bbox_inches="tight")
                    self.assertTrue(out_png.is_file())
                    self.assertGreater(out_png.stat().st_size, 5000)

                    audit = _figure_audit.audit_figure_layout(fig)
                    self.assertEqual(audit.get("overlap_pairs", 0), 0, audit.get("issues"))
                finally:
                    plt.close(fig)

    def test_03_smd_math_accuracy(self) -> None:
        """测试 3：compute_smd_continuous 与 compute_smd_categorical 数学精度与 0 方差边界。"""
        a = [10.0, 12.0, 14.0]
        b = [14.0, 16.0, 18.0]
        smd_c = stats_engine.compute_smd_continuous(a, b)
        self.assertIsNotNone(smd_c)
        self.assertAlmostEqual(float(smd_c), 2.0, places=9)

        self.assertEqual(stats_engine.compute_smd_continuous([5.0, 5.0], [5.0, 5.0]), 0.0)
        self.assertEqual(stats_engine.compute_smd_continuous([5.0, 5.0], [7.0, 7.0]), 0.0)
        self.assertIsNone(stats_engine.compute_smd_continuous([], [1.0, 2.0]))

        p1, p2 = 0.6, 0.4
        expected_bin = abs(p1 - p2) / math.sqrt((p1 * (1.0 - p1) + p2 * (1.0 - p2)) / 2.0)
        smd_bin = stats_engine.compute_smd_categorical([60, 40], [40, 60])
        self.assertIsNotNone(smd_bin)
        self.assertAlmostEqual(float(smd_bin), expected_bin, places=9)

        smd_multi = stats_engine.compute_smd_categorical([50, 30, 20], [20, 40, 40])
        self.assertIsNotNone(smd_multi)
        self.assertGreater(float(smd_multi), 0.1)

        self.assertEqual(stats_engine.compute_smd_categorical([10, 0], [10, 0]), 0.0)

    def test_04_table1_rct_mode_exports_cli_and_backward_compat(self) -> None:
        """测试 4：rct_mode=True 隐藏 P 值、显示 SMD 并导出全部格式；CLI --rct-mode 退出 0；默认向后兼容。"""
        rows = _make_rct_rows()

        default_res = stats_engine.build_table1(rows, group_col="Arm")
        self.assertFalse(default_res["rct_mode"])
        self.assertIn("p-value", default_res["columns"])
        self.assertIn("Test", default_res["columns"])

        both_res = stats_engine.build_table1(rows, group_col="Arm", include_smd=True, rct_mode=False)
        self.assertIn("p-value", both_res["columns"])
        self.assertIn("SMD", both_res["columns"])

        with tempfile.TemporaryDirectory(prefix="yf-v5430-t1-") as td:
            td_path = Path(td)
            out_dir = td_path / "rct_out"
            rct_res = stats_engine.build_table1(rows, group_col="Arm", rct_mode=True, smd_threshold=0.10, out_dir=out_dir)
            self.assertTrue(rct_res["rct_mode"])
            self.assertTrue(rct_res["include_smd"])
            self.assertNotIn("p-value", rct_res["columns"])
            self.assertNotIn("Test", rct_res["columns"])
            self.assertIn("SMD", rct_res["columns"])
            self.assertIn("Age", rct_res["smd_imbalanced_vars"])
            self.assertTrue(rct_res["variables"]["Age"]["smd_formatted"].endswith(" *"))
            self.assertIn("NEJM/JAMA CONSORT RCT guidelines", rct_res["footnote"])

            for ext in ("md", "tex", "html", "docx", "xlsx"):
                f_path = out_dir / f"table1.{ext}"
                self.assertTrue(f_path.is_file(), f"Missing {f_path}")
                self.assertGreater(f_path.stat().st_size, 50)

            csv_path = td_path / "rct.csv"
            with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = stats_engine.main(["table1", str(csv_path), "--group-col", "Arm", "--rct-mode", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["rct_mode"])
            self.assertNotIn("p-value", payload["columns"])
            self.assertIn("SMD", payload["columns"])


if __name__ == "__main__":
    unittest.main()
