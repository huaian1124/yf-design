"""Unit tests for yf-design v5.43.0 Pillar 1: SuperPlots, DABEST Estimation Plots & Source Data .xlsx."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import openpyxl
from scipy import stats as sp_stats

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import figure_chart
import figure_clinical_omics


def _make_superplot_spec() -> dict:
    """构造 3 组 × 3 生物重复（每重复 25 观测点，共 225 行）的 SuperPlot 规范。"""
    rng = np.random.default_rng(1234)
    group_defs = [
        ("Control", [10.0, 11.4, 10.7]),
        ("Dose Low", [11.8, 13.0, 12.2]),
        ("Dose High", [14.0, 15.6, 14.8]),
    ]
    groups = []
    for g_label, rep_centers in group_defs:
        reps = []
        for ri, center in enumerate(rep_centers, start=1):
            vals = rng.normal(loc=center, scale=0.8, size=25).round(4).tolist()
            reps.append({"label": f"Exp {ri}", "values": vals})
        groups.append({"label": g_label, "replicates": reps})
    return {
        "type": "superplot",
        "title": "Tumor Marker Expression (SuperPlot)",
        "ylabel": "Relative Intensity (a.u.)",
        "groups": groups,
    }


def _make_estimation_two_group_spec() -> dict:
    rng = np.random.default_rng(2026)
    return {
        "type": "estimation_plot",
        "title": "Gardner-Altman Estimation Plot",
        "ylabel": "Response Score",
        "n_bootstrap": 2000,
        "groups": [
            {"label": "Control", "values": rng.normal(10.0, 1.5, size=20).round(4).tolist()},
            {"label": "Treatment", "values": rng.normal(12.6, 1.6, size=20).round(4).tolist()},
        ],
    }


def _make_estimation_three_group_spec() -> dict:
    rng = np.random.default_rng(2027)
    return {
        "type": "estimation_plot",
        "title": "Cumming Multi-group Estimation Plot",
        "ylabel": "Signal (a.u.)",
        "n_bootstrap": 2000,
        "groups": [
            {"label": "Vehicle", "values": rng.normal(5.0, 1.0, size=18).round(4).tolist()},
            {"label": "Drug A", "values": rng.normal(6.5, 1.1, size=18).round(4).tolist()},
            {"label": "Drug B", "values": rng.normal(8.2, 1.2, size=18).round(4).tolist()},
        ],
    }


class TestV5430SuperPlotDabestSourceData(unittest.TestCase):
    def test_panel_types_registered_including_consort_lazy(self) -> None:
        for kind in ("superplot", "estimation_plot", "consort_flow"):
            self.assertIn(kind, figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)

    def test_superplot_renders_and_avoids_pseudoreplication(self) -> None:
        spec = _make_superplot_spec()
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "superplot_fig"
            res = figure_chart.render_figure(spec, out_base, formats=("png",), dpi=150)
            self.assertTrue(res["ok"])
            png_path = Path(res["outputs"]["png"])
            self.assertTrue(png_path.is_file())
            self.assertGreater(png_path.stat().st_size, 1024)

            self.assertEqual(len(res["stats_results"]), 1)
            stats = res["stats_results"][0]
            self.assertEqual(stats["type"], "superplot")
            self.assertEqual(stats["n_replicates"], 9)
            self.assertEqual(stats["n_observations"], 225)

            rep_means = [
                np.array(stats["replicate_means"][g["label"]], dtype=float)
                for g in spec["groups"]
            ]
            expected_anova_p = float(sp_stats.f_oneway(*rep_means).pvalue)
            self.assertAlmostEqual(stats["anova_p"], expected_anova_p, places=8)

            raw_pooled = [
                np.concatenate([np.array(r["values"], dtype=float) for r in g["replicates"]])
                for g in spec["groups"]
            ]
            pseudorep_p = float(sp_stats.f_oneway(*raw_pooled).pvalue)
            self.assertLess(pseudorep_p, stats["anova_p"])

            pair_ctrl_low = next(
                p for p in stats["p_values"]
                if p["group1"] == "Control" and p["group2"] == "Dose Low"
            )
            expected_welch = float(
                sp_stats.ttest_ind(rep_means[0], rep_means[1], equal_var=False).pvalue
            )
            self.assertAlmostEqual(pair_ctrl_low["p_raw"], expected_welch, places=8)
            self.assertEqual(pair_ctrl_low["n_replicates"], [3, 3])
            self.assertEqual(pair_ctrl_low["n_observations"], [75, 75])

    def test_estimation_plot_gardner_altman_and_cumming(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ga_spec = _make_estimation_two_group_spec()
            ga_res = figure_chart.render_figure(
                ga_spec, Path(td) / "ga_fig", formats=("png",), dpi=150
            )
            self.assertTrue(ga_res["ok"])
            self.assertTrue(Path(ga_res["outputs"]["png"]).is_file())
            ga_stats = ga_res["stats_results"][0]
            self.assertEqual(ga_stats["type"], "estimation_plot")
            self.assertEqual(ga_stats["mode"], "gardner_altman")
            self.assertEqual(len(ga_stats["comparisons"]), 1)
            comp = ga_stats["comparisons"][0]
            self.assertEqual(comp["n_bootstrap"], 2000)
            self.assertLess(comp["ci_low"], comp["mean_diff"])
            self.assertGreater(comp["ci_high"], comp["mean_diff"])
            raw_diff = float(np.mean(ga_spec["groups"][1]["values"]) - np.mean(ga_spec["groups"][0]["values"]))
            self.assertAlmostEqual(comp["mean_diff"], raw_diff, places=6)

            cm_spec = _make_estimation_three_group_spec()
            cm_res = figure_chart.render_figure(
                cm_spec, Path(td) / "cm_fig", formats=("png",), dpi=150
            )
            self.assertTrue(cm_res["ok"])
            self.assertTrue(Path(cm_res["outputs"]["png"]).is_file())
            cm_stats = cm_res["stats_results"][0]
            self.assertEqual(cm_stats["type"], "estimation_plot")
            self.assertEqual(cm_stats["mode"], "cumming")
            self.assertEqual(len(cm_stats["comparisons"]), 2)
            for c in cm_stats["comparisons"]:
                self.assertEqual(c["control"], "Vehicle")
                self.assertLess(c["ci_low"], c["mean_diff"])
                self.assertGreater(c["ci_high"], c["mean_diff"])

    def test_source_data_xlsx_api_and_cli(self) -> None:
        multi_spec = {
            "suptitle": "Figure 1 Modern Statistical Plots",
            "ncols": 2,
            "panels": [
                _make_superplot_spec(),
                _make_estimation_two_group_spec(),
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            xlsx_api = td_path / "source_api.xlsx"
            res = figure_chart.render_figure(
                multi_spec,
                td_path / "multi_api",
                formats=("png",),
                dpi=120,
                source_data_out=xlsx_api,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res.get("source_data"), str(xlsx_api))
            self.assertTrue(xlsx_api.is_file())

            wb = openpyxl.load_workbook(xlsx_api)
            self.assertIn("README", wb.sheetnames)
            self.assertIn("Panel_a", wb.sheetnames)
            self.assertIn("Panel_b", wb.sheetnames)

            ws_a = wb["Panel_a"]
            headers_a = [ws_a.cell(row=1, column=i).value for i in range(1, 4)]
            self.assertEqual(headers_a, ["Group", "Replicate", "Value"])
            self.assertEqual(ws_a.max_row, 226)

            ws_b = wb["Panel_b"]
            self.assertEqual(ws_b.max_row, 41)

            spec_file = td_path / "spec.json"
            spec_file.write_text(json.dumps(multi_spec, ensure_ascii=False), encoding="utf-8")
            xlsx_cli = td_path / "source_cli.xlsx"
            exit_code = figure_chart.main([
                str(spec_file),
                "--out", str(td_path / "multi_cli"),
                "--formats", "png",
                "--dpi", "120",
                "--source-data", str(xlsx_cli),
            ])
            self.assertEqual(exit_code, 0)
            self.assertTrue(xlsx_cli.is_file())
            wb_cli = openpyxl.load_workbook(xlsx_cli)
            self.assertEqual(wb_cli.sheetnames, ["README", "Panel_a", "Panel_b"])


if __name__ == "__main__":
    unittest.main()
