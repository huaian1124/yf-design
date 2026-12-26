"""v4.7.0 M1 & M2 验收测试：临床/生信纯 NumPy/SciPy 统计内核 + 顶刊 5 大专业科研图独立模块。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_chart  # noqa: E402
import figure_clinical_omics  # noqa: E402
import figure_composer  # noqa: E402
import stats_engine  # noqa: E402
import yf_design  # noqa: E402


class ClinicalOmicsStatsAndFiguresTests(unittest.TestCase):
    def test_stats_kaplan_meier_and_logrank_accuracy(self) -> None:
        """验证 KM 生存率单调非增、置信带严格落在 [0,1]、中位生存与在险人数精度，以及双组/三组 Log-Rank 检验。"""
        times = [2.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 15.0, 18.0, 24.0]
        events = [1, 1, 0, 1, 1, 0, 1, 1, 0, 0]
        km = stats_engine.compute_kaplan_meier(times, events, at_risk_times=[0, 6, 12, 18, 24])
        self.assertEqual(km["timeline"][0], 0.0)
        self.assertEqual(km["survival"][0], 1.0)
        self.assertEqual(km["n_total"], 10)
        self.assertEqual(km["n_events"], 6)
        self.assertEqual(km["n_censored"], 4)
        self.assertEqual(km["at_risk"], [10, 7, 4, 2, 1])

        # 单调非增 & 置信带严格夹在 [0, 1]
        for i in range(1, len(km["survival"])):
            self.assertLessEqual(km["survival"][i], km["survival"][i - 1] + 1e-12)
        for lo, sv, hi in zip(km["ci_low"], km["survival"], km["ci_high"]):
            self.assertGreaterEqual(lo, 0.0)
            self.assertLessEqual(hi, 1.0)
            self.assertLessEqual(lo, sv + 1e-12)
            self.assertGreaterEqual(hi, sv - 1e-12)

        # 第 4 个事件（t=8）后生存率 = 0.9 * (8/9) * (6/7) * (5/6) = 0.5714...；t=12 后 = 0.5714 * (3/4) = 0.4286 <= 0.5
        self.assertAlmostEqual(km["median_survival"], 12.0, places=6)

        # 异常校验
        with self.assertRaises(ValueError):
            stats_engine.compute_kaplan_meier([], [])
        with self.assertRaises(ValueError):
            stats_engine.compute_kaplan_meier([1.0, 2.0], [1])

        # 显著差异双组 & 三组 Log-Rank 检验
        rng = np.random.default_rng(42)
        t_ctrl = rng.exponential(scale=8.0, size=45).tolist()
        e_ctrl = [1] * 40 + [0] * 5
        t_trt = rng.exponential(scale=22.0, size=45).tolist()
        e_trt = [1] * 28 + [0] * 17
        t_mid = rng.exponential(scale=13.0, size=45).tolist()
        e_mid = [1] * 34 + [0] * 11

        lr2 = stats_engine.compute_logrank_test([
            {"name": "Control", "times": t_ctrl, "events": e_ctrl},
            {"name": "Treatment", "times": t_trt, "events": e_trt},
        ])
        self.assertEqual(lr2["df"], 1)
        self.assertLess(lr2["p_value"], 0.01)
        self.assertIsNotNone(lr2.get("hr"))
        self.assertLess(lr2["hr"], 1.0)

        lr3 = stats_engine.compute_logrank_test([
            {"name": "Control", "times": t_ctrl, "events": e_ctrl},
            {"name": "MidDose", "times": t_mid, "events": e_mid},
            {"name": "HighDose", "times": t_trt, "events": e_trt},
        ])
        self.assertEqual(lr3["df"], 2)
        self.assertLess(lr3["p_value"], 0.01)

        # 相同分布组 p > 0.2
        t_same_a = [3, 5, 7, 9, 11, 13, 15, 17, 19, 21]
        t_same_b = [3.2, 4.9, 7.1, 8.8, 11.2, 12.9, 15.1, 17.2, 18.8, 21.1]
        e_same = [1, 1, 1, 0, 1, 1, 0, 1, 1, 0]
        lr_same = stats_engine.compute_logrank_test([
            {"name": "A", "times": t_same_a, "events": e_same},
            {"name": "B", "times": t_same_b, "events": e_same},
        ])
        self.assertGreater(lr_same["p_value"], 0.2)

    def test_stats_bland_altman_and_pca_ellipse(self) -> None:
        """验证 Bland-Altman Bias/LoA/95% CI/达标率精度，以及高维矩阵 PCA 方差解释率与椭圆参数。"""
        rng = np.random.default_rng(2026)
        base = rng.uniform(50.0, 150.0, size=60)
        diffs_true = rng.normal(loc=0.5, scale=1.4, size=60)
        method_a = base + diffs_true * 0.5
        method_b = base - diffs_true * 0.5

        ba = stats_engine.compute_bland_altman(method_a, method_b)
        self.assertEqual(ba["n"], 60)
        self.assertAlmostEqual(ba["bias"], float(np.mean(method_a - method_b)), places=9)
        self.assertAlmostEqual(ba["loa_upper"] - ba["bias"], ba["z_score"] * ba["sd_diff"], places=9)
        self.assertLess(ba["bias_ci"][0], ba["bias"])
        self.assertGreater(ba["bias_ci"][1], ba["bias"])
        self.assertLess(ba["loa_upper_ci"][0], ba["loa_upper"])
        self.assertGreater(ba["loa_upper_ci"][1], ba["loa_upper"])
        self.assertGreaterEqual(ba["within_loa_pct"], 85.0)
        self.assertLessEqual(ba["within_loa_pct"], 100.0)

        with self.assertRaises(ValueError):
            stats_engine.compute_bland_altman([1.0, 2.0], [1.1, 2.1])

        # 高维 PCA + 3 组 95% 置信椭圆
        g1 = rng.normal(loc=[2.0, 1.5, -1.0, 0.5, 1.2], scale=0.6, size=(20, 5))
        g2 = rng.normal(loc=[-1.8, 0.5, 2.0, -1.2, -0.5], scale=0.7, size=(20, 5))
        g3 = rng.normal(loc=[0.2, -2.2, -0.5, 1.8, -1.5], scale=0.65, size=(20, 5))
        mat = np.vstack([g1, g2, g3])
        grps = ["Subtype A"] * 20 + ["Subtype B"] * 20 + ["Subtype C"] * 20
        pca_res = stats_engine.compute_pca_ellipse(
            mat, grps, feature_names=["Gene1", "Gene2", "Gene3", "Gene4", "Gene5"]
        )
        evr = pca_res["explained_variance_ratio"]
        self.assertIsNotNone(evr)
        self.assertEqual(len(evr), 2)
        self.assertGreater(evr[0], 0.0)
        self.assertLessEqual(sum(evr), 1.0 + 1e-9)
        self.assertEqual(len(pca_res["ellipses"]), 3)
        for el in pca_res["ellipses"]:
            self.assertGreater(el["major_radius"], 0.0)
            self.assertGreater(el["minor_radius"], 0.0)
            self.assertGreaterEqual(el["major_radius"], el["minor_radius"])

    def test_render_kaplan_meier_with_risk_table(self) -> None:
        """渲染 3 组临床 KM 生存曲线 + 底部 Risk Table（PNG + PDF），断言文件与统计元数据合法。"""
        rng = np.random.default_rng(7)
        spec = {
            "type": "kaplan_meier",
            "title": "Overall Survival by Treatment Arm",
            "xlabel": "Time (Months)",
            "ylabel": "Survival Probability",
            "figsize": [6.4, 5.0],
            "groups": [
                {"label": "Standard Care", "times": rng.exponential(10.0, 40).tolist(), "events": [1] * 32 + [0] * 8},
                {"label": "Monotherapy", "times": rng.exponential(16.0, 40).tolist(), "events": [1] * 26 + [0] * 14},
                {"label": "Combination", "times": rng.exponential(26.0, 40).tolist(), "events": [1] * 18 + [0] * 22},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "km_clinical"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertIsNotNone(st["logrank"])
            self.assertGreaterEqual(st["logrank"]["p_value"], 0.0)
            self.assertLessEqual(st["logrank"]["p_value"], 1.0)
            self.assertEqual(len(st["groups"]), 3)

    def test_render_clustermap_with_col_and_row_annotations(self) -> None:
        """渲染 12×8 带行列树状图与样本分组注释色条的 Clustermap（PNG + PDF）。"""
        rng = np.random.default_rng(11)
        mat = rng.normal(0.0, 0.8, size=(12, 8))
        mat[:6, :4] += 2.2
        mat[6:, 4:] += 2.0
        spec = {
            "type": "clustermap",
            "title": "Differential Gene Expression Clustermap",
            "figsize": [6.8, 5.6],
            "matrix": mat.tolist(),
            "row_labels": [f"Gene_{i + 1}" for i in range(12)],
            "col_labels": [f"Sample_{j + 1}" for j in range(8)],
            "row_groups": ["Pathway A"] * 6 + ["Pathway B"] * 6,
            "col_groups": ["Control"] * 4 + ["Treated"] * 4,
            "zscore": "row",
            "linkage_method": "ward",
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "clustermap_omics"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(st["shape"], [12, 8])
            self.assertEqual(sorted(st["row_order"]), list(range(12)))
            self.assertEqual(sorted(st["col_order"]), list(range(8)))

    def test_render_pca_ellipse_with_biplot_loadings(self) -> None:
        """渲染 3 组高维矩阵 PCA 95% 置信椭圆 + 双标载荷箭头（PNG + PDF）。"""
        rng = np.random.default_rng(19)
        mat = np.vstack([
            rng.normal([2.2, 1.0, -1.2, 0.4, 0.8, -0.5], 0.65, size=(18, 6)),
            rng.normal([-1.8, 0.8, 1.8, -1.0, -0.4, 1.1], 0.70, size=(18, 6)),
            rng.normal([0.0, -2.1, -0.4, 1.6, -1.4, -0.8], 0.60, size=(18, 6)),
        ])
        spec = {
            "type": "pca_ellipse",
            "title": "Transcriptomic PCA Biplot (95% CI)",
            "figsize": [6.2, 5.0],
            "matrix": mat.tolist(),
            "groups": ["Healthy"] * 18 + ["Early Stage"] * 18 + ["Advanced"] * 18,
            "feature_names": ["IL6", "TNF", "VEGFA", "CXCL8", "MMP9", "TGFB1"],
            "show_loadings": True,
            "top_loadings": 5,
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "pca_biplot"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(len(st["explained_variance_ratio"]), 2)
            self.assertEqual(len(st["ellipses"]), 3)

    def test_render_bland_altman_with_outliers(self) -> None:
        """渲染 50 对含离群点的 Bland-Altman 一致性图（PNG + PDF），校验 Bias / LoA 元数据。"""
        rng = np.random.default_rng(31)
        ref = rng.uniform(80.0, 200.0, size=50)
        noise = rng.normal(0.4, 1.8, size=50)
        noise[0] = 8.5
        noise[1] = -7.8
        test_m = ref + noise
        spec = {
            "type": "bland_altman",
            "title": "Agreement Between Portable & Lab Glucometer",
            "figsize": [6.2, 4.6],
            "method_a": test_m.tolist(),
            "method_b": ref.tolist(),
            "method_names": ["Portable", "Lab Reference"],
            "show_ci_bands": True,
            "show_prop_bias": True,
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "bland_altman"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(st["n"], 50)
            self.assertGreater(len(st["outlier_indices"]), 0)
            self.assertLess(st["loa_lower"], st["bias"])
            self.assertGreater(st["loa_upper"], st["bias"])

    def test_render_sankey_three_stage_clinical_flow(self) -> None:
        """渲染 3 阶临床诊疗路径桑基流向图（PNG + PDF），校验流量守恒与输出文件。"""
        spec = {
            "type": "sankey",
            "title": "Clinical Treatment Pathway & 12-Month Outcomes",
            "figsize": [7.6, 4.8],
            "stages": ["Baseline Stage", "First-Line Regimen", "12-Month Outcome"],
            "flows": [
                {"source": "Stage II", "target": "Surgery", "value": 45},
                {"source": "Stage II", "target": "Chemo+IO", "value": 15},
                {"source": "Stage III", "target": "Surgery", "value": 20},
                {"source": "Stage III", "target": "Chemo+IO", "value": 40},
                {"source": "Stage III", "target": "Targeted", "value": 20},
                {"source": "Surgery", "target": "Remission", "value": 52},
                {"source": "Surgery", "target": "Stable", "value": 13},
                {"source": "Chemo+IO", "target": "Remission", "value": 30},
                {"source": "Chemo+IO", "target": "Stable", "value": 18},
                {"source": "Chemo+IO", "target": "Progression", "value": 7},
                {"source": "Targeted", "target": "Remission", "value": 12},
                {"source": "Targeted", "target": "Progression", "value": 8},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "sankey_pathway"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
            st = res["stats_results"][0]
            self.assertEqual(st["n_stages"], 3)
            self.assertAlmostEqual(st["total_flow"], 140.0, places=6)
            self.assertEqual(st["stage_totals"], [140.0, 140.0, 140.0])

    def test_multipanel_mixing_clinical_omics_charts(self) -> None:
        """验证单 ax 内嵌架构在 1×2 多面板混排（kaplan_meier + bland_altman）下无 Figure 冲突。"""
        rng = np.random.default_rng(99)
        ref = rng.uniform(20.0, 90.0, size=40)
        meas = ref + rng.normal(0.2, 1.5, size=40)
        spec = {
            "suptitle": "Clinical Validation Cohort Summary",
            "ncols": 2,
            "figsize": [12.0, 5.0],
            "panels": [
                {
                    "type": "kaplan_meier",
                    "title": "Progression-Free Survival",
                    "groups": [
                        {"label": "Placebo", "times": rng.exponential(9.0, 35).tolist(), "events": [1] * 28 + [0] * 7},
                        {"label": "Drug X", "times": rng.exponential(20.0, 35).tolist(), "events": [1] * 18 + [0] * 17},
                    ],
                },
                {
                    "type": "bland_altman",
                    "title": "Biomarker Assay Concordance",
                    "method_a": meas.tolist(),
                    "method_b": ref.tolist(),
                    "method_names": ["Assay B", "Assay A"],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "multipanel_clinical"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            self.assertEqual(res["panels"], 2)
            self.assertEqual(len(res["stats_results"]), 2)
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 8000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 3000)
            self.assertTrue(
                frozenset({"kaplan_meier", "clustermap", "pca_ellipse", "bland_altman", "sankey"}).issubset(
                    figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES
                )
            )

    def test_composer_inline_clinical_omics_and_stats_summary_tables(self) -> None:
        """验证 figure_composer 内联渲染临床/生信专业图并自动导出 Markdown + LaTeX 统计摘要附表。"""
        ver_tuple = tuple(int(p) for p in yf_design.VERSION.split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (4, 7, 0))

        rng = np.random.default_rng(123)
        ref = rng.uniform(40.0, 120.0, size=36)
        meas = ref + rng.normal(0.5, 2.2, size=36)
        x_a = rng.normal([1.2, 0.8, 0.5, -0.4], 0.45, size=(12, 4))
        x_b = rng.normal([-1.1, -0.7, -0.6, 0.5], 0.45, size=(12, 4))
        X_pca = np.vstack([x_a, x_b]).tolist()
        y_pca = ["Responder"] * 12 + ["Non-Responder"] * 12

        comp_spec = {
            "journal": "nature-double",
            "dpi": 150,
            "rows": 2,
            "cols": 2,
            "gap_mm": 7.0,
            "panels": [
                {
                    "label": "a",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "kaplan_meier",
                            "title": "Overall Survival",
                            "groups": [
                                {"label": "Standard", "times": rng.exponential(7.0, 45).tolist(), "events": [1] * 40 + [0] * 5},
                                {"label": "Combined", "times": rng.exponential(28.0, 45).tolist(), "events": [1] * 18 + [0] * 27},
                            ],
                        }],
                    },
                },
                {
                    "label": "b",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "bland_altman",
                            "title": "Method Agreement",
                            "method_a": meas.tolist(),
                            "method_b": ref.tolist(),
                            "method_names": ["New Assay", "Gold Std"],
                        }],
                    },
                },
                {
                    "label": "c",
                    "row": 1,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "pca_ellipse",
                            "title": "Proteomic PCA",
                            "matrix": X_pca,
                            "groups": y_pca,
                            "feature_names": ["IL6", "TNF", "IFNG", "CRP"],
                            "show_loadings": True,
                        }],
                    },
                },
                {
                    "label": "d",
                    "row": 1,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "sankey",
                            "title": "Cohort Trajectory",
                            "stages": ["Baseline", "Outcome"],
                            "flows": [
                                {"source": "Stage II", "target": "Remission", "value": 42},
                                {"source": "Stage II", "target": "Relapse", "value": 8},
                                {"source": "Stage III", "target": "Remission", "value": 20},
                                {"source": "Stage III", "target": "Relapse", "value": 30},
                            ],
                        }],
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v470-comp-") as td:
            out_base = Path(td) / "clinical_composite"
            md_path = Path(td) / "clinical_stats.md"
            tex_path = Path(td) / "clinical_stats.tex"
            res = figure_composer.compose_figure(
                comp_spec,
                out_base,
                formats=("png", "pdf"),
                stats_table_md=md_path,
                stats_table_tex=tex_path,
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["outputs"]["png"]).is_file())
            self.assertTrue(Path(res["outputs"]["pdf"]).is_file())
            self.assertTrue(md_path.is_file())
            self.assertTrue(tex_path.is_file())

            md_text = md_path.read_text(encoding="utf-8")
            tex_text = tex_path.read_text(encoding="utf-8")
            for kw in ("Log-Rank", "Bland-Altman", "PCA", "Sankey"):
                self.assertIn(kw, md_text, f"Markdown 附表缺少 {kw}:\n{md_text}")
                self.assertIn(kw, tex_text, f"LaTeX 附表缺少 {kw}:\n{tex_text}")
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\begin{tabularx}", tex_text)
            self.assertIn(r"\end{tabularx}", tex_text)
            self.assertIn(r"\chi^2", tex_text)
            self.assertNotIn("χ²", tex_text)
            self.assertTrue("$p <" in tex_text or "$<$" in tex_text, f"LaTeX 附表缺少数学模式小于号:\n{tex_text}")
            self.assertNotIn("P < ", tex_text)


if __name__ == "__main__":
    unittest.main()
