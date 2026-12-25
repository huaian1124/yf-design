"""v4.3.0 M1 验收测试：统计内核增强（ROC/PR/混淆矩阵/配对检验）+ 顶刊 6 类专业科研图引擎。"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_advanced  # noqa: E402
import figure_chart  # noqa: E402
import stats_engine  # noqa: E402


class AdvancedStatsAndFiguresTests(unittest.TestCase):
    def test_stats_roc_pr_and_bootstrap_deterministic(self) -> None:
        """验证纯 NumPy ROC/PR 的 AUC/AP 精度、最优阈值、分层 Bootstrap 95% CI 确定性及异常边界校验。"""
        # 完美分离样本 -> AUC=1.0, AP=1.0, Youden-J=1.0, F1=1.0
        y_perf = [0, 0, 0, 0, 1, 1, 1, 1]
        s_perf = [0.1, 0.2, 0.25, 0.3, 0.7, 0.8, 0.9, 0.95]
        res_perf = stats_engine.compute_roc_pr(y_perf, s_perf, n_bootstrap=100, seed=7)
        self.assertAlmostEqual(res_perf["auc"], 1.0, places=9)
        self.assertAlmostEqual(res_perf["ap"], 1.0, places=9)
        self.assertAlmostEqual(res_perf["best_youden"]["youden_j"], 1.0, places=9)
        self.assertAlmostEqual(res_perf["best_f1"]["f1"], 1.0, places=9)
        self.assertEqual(res_perf["fpr"][0], 0.0)
        self.assertEqual(res_perf["fpr"][-1], 1.0)
        self.assertEqual(res_perf["tpr"][0], 0.0)
        self.assertEqual(res_perf["tpr"][-1], 1.0)

        # 含并列分数 tie 与 NaN 过滤的确定性 Bootstrap 验证
        rng = np.random.default_rng(123)
        y_true = np.r_[np.zeros(40, dtype=int), np.ones(40, dtype=int)].tolist()
        y_score = np.r_[rng.normal(0.35, 0.22, size=40), rng.normal(0.72, 0.22, size=40)].tolist()
        # 注入并列分数与非有限值
        y_score[0] = 0.5
        y_score[40] = 0.5
        y_true.extend([1, 0])
        y_score.extend([float("nan"), float("inf")])

        r1 = stats_engine.compute_roc_pr(y_true, y_score, n_bootstrap=200, ci=0.95, seed=42)
        r2 = stats_engine.compute_roc_pr(y_true, y_score, n_bootstrap=200, ci=0.95, seed=42)
        self.assertEqual(r1["n"], 80)
        self.assertEqual(r1["auc_ci"], r2["auc_ci"])
        self.assertEqual(r1["ap_ci"], r2["ap_ci"])
        self.assertEqual(r1["roc_band"], r2["roc_band"])
        self.assertEqual(r1["pr_band"], r2["pr_band"])
        self.assertGreater(r1["auc"], 0.75)
        self.assertLessEqual(r1["auc_ci"][0], r1["auc"])
        self.assertGreaterEqual(r1["auc_ci"][1], r1["auc"])
        self.assertAlmostEqual(r1["prevalence"], 0.5, places=6)

        # 异常边界校验：单类或长度不一致应抛 ValueError
        with self.assertRaises(ValueError):
            stats_engine.compute_roc_pr([1, 1, 1], [0.2, 0.5, 0.8])
        with self.assertRaises(ValueError):
            stats_engine.compute_roc_pr([0, 1], [0.2])

    def test_stats_confusion_and_paired(self) -> None:
        """验证混淆矩阵指标及 compare_paired_groups 正态/非正态自动切换与效应量正确性。"""
        mat = [
            [18, 2, 0],
            [1, 15, 4],
            [0, 3, 17],
        ]
        cm = stats_engine.compute_confusion_metrics(mat, labels=["ClassA", "ClassB", "ClassC"])
        self.assertEqual(cm["total"], 60)
        self.assertAlmostEqual(cm["accuracy"], 50.0 / 60.0, places=9)
        self.assertGreater(cm["macro_f1"], 0.82)
        self.assertGreater(cm["cohen_kappa"], 0.74)
        self.assertEqual(len(cm["per_class"]), 3)
        self.assertAlmostEqual(cm["normalized"][0][0], 18.0 / 20.0, places=9)

        # y_true / y_pred 路径一致性校验
        y_t = ["A", "A", "B", "B", "B", "C", "C"]
        y_p = ["A", "B", "B", "B", "C", "C", "C"]
        cm2 = stats_engine.compute_confusion_metrics(y_t, y_p, labels=["A", "B", "C"])
        self.assertEqual(cm2["total"], 7)
        self.assertAlmostEqual(cm2["accuracy"], 5.0 / 7.0, places=9)

        # 配对检验：正态差值 -> 自动选择 paired_ttest + cohens_dz
        before_norm = [10.0, 11.2, 9.8, 10.5, 11.0, 10.3, 9.9, 10.7, 10.1, 10.8]
        diffs_norm = [2.1, 2.5, 1.9, 2.3, 2.0, 2.4, 2.2, 1.8, 2.6, 2.2]
        after_norm = [b + d for b, d in zip(before_norm, diffs_norm)]
        rp_norm = stats_engine.compare_paired_groups(before_norm, after_norm, method="auto", names=("Pre", "Post"))
        self.assertEqual(rp_norm["method_used"], "paired_ttest")
        self.assertEqual(rp_norm["effect_name"], "cohens_dz")
        self.assertLess(rp_norm["p_value"], 0.001)
        self.assertGreater(rp_norm["effect_size"], 3.0)
        self.assertLess(rp_norm["ci_low"], rp_norm["mean_diff"])
        self.assertGreater(rp_norm["ci_high"], rp_norm["mean_diff"])

        # 配对检验：极端偏态差值 -> 自动切换 wilcoxon + rank_biserial_r
        before_skew = [10.0] * 12
        diffs_skew = [0.05, 0.06, 0.07, 0.08, 0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 25.0]
        after_skew = [b + d for b, d in zip(before_skew, diffs_skew)]
        rp_skew = stats_engine.compare_paired_groups(before_skew, after_skew, method="auto")
        self.assertEqual(rp_skew["method_used"], "wilcoxon")
        self.assertEqual(rp_skew["effect_name"], "rank_biserial_r")
        self.assertAlmostEqual(rp_skew["effect_size"], 1.0, places=6)
        self.assertLess(rp_skew["p_value"], 0.01)

        # 全零差值安全边界
        rp_zero = stats_engine.compare_paired_groups([1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0], method="wilcoxon")
        self.assertEqual(rp_zero["p_value"], 1.0)
        self.assertEqual(rp_zero["effect_size"], 0.0)

    def test_render_roc_and_pr_multipanel(self) -> None:
        """通过 render_figure 渲染多模型 ROC + PR 双面板图（PNG + PDF），校验文件与 AUC/CI 元数据。"""
        rng = np.random.default_rng(2026)
        y_true = np.r_[np.zeros(60, dtype=int), np.ones(40, dtype=int)].tolist()
        s_proposed = np.r_[rng.normal(0.28, 0.18, 60), rng.normal(0.76, 0.18, 40)].tolist()
        s_baseline = np.r_[rng.normal(0.40, 0.22, 60), rng.normal(0.64, 0.22, 40)].tolist()

        spec = {
            "suptitle": "Model Discrimination Performance",
            "ncols": 2,
            "figsize": [10.2, 4.6],
            "panels": [
                {
                    "type": "roc",
                    "title": "ROC Curves",
                    "n_bootstrap": 120,
                    "series": [
                        {"label": "Proposed", "y_true": y_true, "y_score": s_proposed},
                        {"label": "Baseline", "y_true": y_true, "y_score": s_baseline},
                    ],
                },
                {
                    "type": "pr",
                    "title": "Precision-Recall Curves",
                    "n_bootstrap": 120,
                    "series": [
                        {"label": "Proposed", "y_true": y_true, "y_score": s_proposed},
                        {"label": "Baseline", "y_true": y_true, "y_score": s_baseline},
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "roc_pr", formats=("png", "pdf"), dpi=180)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 15_000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 5_000)
            self.assertEqual(len(res["stats_results"]), 2)
            roc_models = res["stats_results"][0]["models"]
            pr_models = res["stats_results"][1]["models"]
            self.assertEqual(len(roc_models), 2)
            self.assertGreater(roc_models[0]["auc"], roc_models[1]["auc"])
            self.assertIsNotNone(roc_models[0]["auc_ci"])
            self.assertGreater(pr_models[0]["ap"], pr_models[1]["ap"])
            self.assertIsNotNone(pr_models[0]["ap_ci"])

    def test_render_confusion_matrix_with_marginals(self) -> None:
        """渲染带边际 Recall/Precision 的 4 类混淆矩阵，核验 PNG/PDF 与元数据 accuracy/cohen_kappa。"""
        spec = {
            "type": "confusion_matrix",
            "title": "4-Class Diagnostic Confusion Matrix",
            "labels": ["Normal", "Mild", "Moderate", "Severe"],
            "matrix": [
                [46, 3, 1, 0],
                [4, 39, 5, 2],
                [0, 4, 41, 5],
                [0, 1, 3, 46],
            ],
            "show_marginals": True,
            "show_metrics": True,
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "cm_4class", formats=("png", "pdf"), dpi=180)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 12_000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 5_000)
            cm_stats = res["stats_results"][0]
            self.assertAlmostEqual(cm_stats["accuracy"], 172.0 / 200.0, places=6)
            self.assertGreater(cm_stats["cohen_kappa"], 0.80)

    def test_render_forest_plot_with_subgroups_and_summary(self) -> None:
        """渲染 8 研究 2 亚组 + 合并菱形的 OR 对数森林图，核验输出完整与统计元数据。"""
        spec = {
            "type": "forest",
            "title": "Meta-Analysis of Treatment Efficacy (Odds Ratio)",
            "figsize": [8.6, 5.4],
            "measure": "OR",
            "log_scale": True,
            "favor_labels": ["Favors Control", "Favors Treatment"],
            "items": [
                {"label": "Chen 2021", "subgroup": "RCT Cohort", "estimate": 1.48, "ci_low": 1.12, "ci_high": 1.95, "weight": 14.2, "p_value": 0.006, "n": 240},
                {"label": "Miller 2022", "subgroup": "RCT Cohort", "estimate": 1.32, "ci_low": 0.96, "ci_high": 1.81, "weight": 12.8, "p_value": 0.088, "n": 198},
                {"label": "Sato 2023", "subgroup": "RCT Cohort", "estimate": 1.65, "ci_low": 1.24, "ci_high": 2.20, "weight": 15.5, "p_value": 0.0005, "n": 310},
                {"label": "Alvarez 2024", "subgroup": "RCT Cohort", "estimate": 1.21, "ci_low": 0.88, "ci_high": 1.67, "weight": 11.0, "p_value": 0.241, "n": 175},
                {"label": "Wang 2021", "subgroup": "Observational Cohort", "estimate": 1.72, "ci_low": 1.18, "ci_high": 2.51, "weight": 10.4, "p_value": 0.005, "n": 420},
                {"label": "Patel 2022", "subgroup": "Observational Cohort", "estimate": 1.39, "ci_low": 1.05, "ci_high": 1.84, "weight": 13.6, "p_value": 0.021, "n": 360},
                {"label": "Kovacs 2023", "subgroup": "Observational Cohort", "estimate": 1.15, "ci_low": 0.82, "ci_high": 1.61, "weight": 9.8, "p_value": 0.415, "n": 280},
                {"label": "Liu 2024", "subgroup": "Observational Cohort", "estimate": 1.54, "ci_low": 1.15, "ci_high": 2.06, "weight": 12.7, "p_value": 0.004, "n": 335},
            ],
            "summary": {"label": "Overall (Random-Effects)", "estimate": 1.44, "ci_low": 1.28, "ci_high": 1.62, "p_value": 0.00004},
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "forest_or", formats=("png", "pdf"), dpi=180)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 15_000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 5_000)
            f_stats = res["stats_results"][0]
            self.assertEqual(f_stats["measure"], "OR")
            self.assertEqual(f_stats["n_items"], 8)
            self.assertIsNotNone(f_stats["summary"])
            self.assertAlmostEqual(f_stats["summary"]["estimate"], 1.44, places=6)

    def test_render_volcano_plot_with_label_collision_avoidance(self) -> None:
        """渲染 200 基因火山图（含紧密聚集 Top-10 基因），核验上下调计数与标签避碰显著降低重叠。"""
        rng = np.random.default_rng(99)
        points = []
        # 180 个背景点
        for i in range(180):
            fc = float(rng.normal(0.0, 0.65))
            pv = float(10.0 ** (-rng.uniform(0.05, 1.4)))
            points.append({"label": f"BG{i}", "log2fc": fc, "pvalue": pv})
        # 10 个紧密聚集的高显著上调基因（测试避碰器）
        for i in range(10):
            points.append({
                "label": f"UPGENE{i + 1}",
                "log2fc": 2.4 + 0.03 * (i % 3),
                "pvalue": 10.0 ** (-(6.0 + 0.06 * i)),
            })
        # 10 个下调基因
        for i in range(10):
            points.append({
                "label": f"DNGENE{i + 1}",
                "log2fc": -2.1 - 0.12 * i,
                "pvalue": 10.0 ** (-(2.5 + 0.25 * i)),
            })

        spec = {
            "type": "volcano",
            "title": "Differential Expression Volcano Plot",
            "points": points,
            "fc_thresh": 1.0,
            "p_thresh": 0.05,
            "top_n": 10,
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "volcano_200", formats=("png", "pdf"), dpi=180)
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 12_000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 5_000)
            v_stats = res["stats_results"][0]
            self.assertEqual(v_stats["total"], 200)
            self.assertGreaterEqual(v_stats["up_count"], 10)
            self.assertGreaterEqual(v_stats["down_count"], 10)
            self.assertEqual(v_stats["up_count"] + v_stats["down_count"] + v_stats["ns_count"], 200)
            self.assertEqual(len(v_stats["labeled"]), 10)
            # 紧密聚集点初始必然高度重叠，避碰后重叠对数应显著下降
            self.assertGreater(v_stats["initial_overlaps"], v_stats["final_overlaps"])
            self.assertLessEqual(v_stats["final_overlaps"], 2)

    def test_render_paired_slope_and_dumbbell(self) -> None:
        """分别渲染 paired(style='slope') 与 paired(style='dumbbell')，核验配对检验 p 值与输出。"""
        before = [42.1, 45.3, 39.8, 48.0, 44.2, 41.5, 46.7, 43.0, 40.6, 47.2]
        after = [49.4, 51.8, 46.2, 54.5, 50.1, 48.0, 53.3, 49.7, 47.4, 53.9]
        pair_labels = [f"Subject {i + 1:02d}" for i in range(len(before))]

        with tempfile.TemporaryDirectory() as td:
            spec_slope = {
                "type": "paired",
                "style": "slope",
                "title": "Paired Slope Comparison",
                "before": before,
                "after": after,
                "group_names": ["Baseline", "Week 12"],
                "ylabel": "Clinical Score",
            }
            r_slope = figure_chart.render_figure(spec_slope, Path(td) / "paired_slope", formats=("png", "pdf"), dpi=180)
            self.assertTrue(r_slope["ok"])
            self.assertGreater(Path(r_slope["outputs"]["png"]).stat().st_size, 10_000)
            self.assertGreater(Path(r_slope["outputs"]["pdf"]).stat().st_size, 4_000)
            self.assertLess(r_slope["stats_results"][0]["p_value"], 0.001)

            spec_db = {
                "type": "paired",
                "style": "dumbbell",
                "title": "Paired Dumbbell Shift",
                "before": before,
                "after": after,
                "pair_labels": pair_labels,
                "group_names": ["Baseline", "Week 12"],
                "xlabel": "Clinical Score",
            }
            r_db = figure_chart.render_figure(spec_db, Path(td) / "paired_dumbbell", formats=("png", "pdf"), dpi=180)
            self.assertTrue(r_db["ok"])
            self.assertGreater(Path(r_db["outputs"]["png"]).stat().st_size, 10_000)
            self.assertGreater(Path(r_db["outputs"]["pdf"]).stat().st_size, 4_000)
            self.assertLess(r_db["stats_results"][0]["p_value"], 0.001)

    def test_cli_figure_advanced_end_to_end(self) -> None:
        """子进程调用 figure_chart.py CLI 渲染包含高级图型的 JSON 规格并校验退出码 0 与 JSON 回执。"""
        spec = {
            "ncols": 2,
            "figsize": [10.0, 4.4],
            "panels": [
                {
                    "type": "confusion_matrix",
                    "title": "CLI Confusion Matrix",
                    "labels": ["Neg", "Pos"],
                    "matrix": [[42, 8], [5, 45]],
                },
                {
                    "type": "paired",
                    "style": "slope",
                    "title": "CLI Paired Slope",
                    "before": [12.0, 14.5, 11.8, 13.2, 15.0, 12.6],
                    "after": [16.2, 18.1, 15.9, 17.4, 19.2, 16.8],
                    "group_names": ["Pre", "Post"],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            spec_path = Path(td) / "advanced_spec.json"
            out_base = Path(td) / "cli_adv"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "figure_chart.py"),
                    str(spec_path),
                    "--out",
                    str(out_base),
                    "--formats",
                    "png,pdf",
                    "--dpi",
                    "160",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"stderr:\n{proc.stderr}")
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["panels"], 2)
            self.assertTrue(Path(payload["outputs"]["png"]).exists())
            self.assertTrue(Path(payload["outputs"]["pdf"]).exists())
            self.assertEqual(len(payload["stats_results"]), 2)

    def test_sanitize_mpl_text_and_no_missing_glyph_warning(self) -> None:
        """校验 Unicode 下标自动转 mathtext，渲染含 log₂ 与 −log₁₀ 标签时零缺字形警告。"""
        s1 = figure_advanced.sanitize_mpl_text("log₂(FC)")
        s2 = figure_advanced.sanitize_mpl_text("−log₁₀(P)")
        self.assertIsNone(re.search(r"[\u2080-\u2089]", s1))
        self.assertIsNone(re.search(r"[\u2080-\u2089]", s2))
        self.assertEqual(s1, "log$_2$(FC)")
        self.assertEqual(s2, "−log$_{10}$(P)")
        # 已含 $ 的 mathtext 原样保留
        existing = r"$\log_2(\mathrm{FC})$"
        self.assertEqual(figure_advanced.sanitize_mpl_text(existing), existing)

        spec = {
            "type": "volcano",
            "title": "差异表达火山图",
            "xlabel": "log₂(Fold Change)",
            "ylabel": "−log₁₀(Adjusted P-value)",
            "points": [
                {"label": "TP53", "log2fc": -2.4, "pvalue": 1e-6},
                {"label": "EGFR", "log2fc": 2.8, "pvalue": 5e-7},
                {"label": "BG1", "log2fc": 0.2, "pvalue": 0.4},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                res = figure_chart.render_figure(spec, Path(td) / "volcano_sub", formats=("png",), dpi=140)
            self.assertTrue(res["ok"])
            glyph_warns = [
                str(w.message)
                for w in caught
                if "missing from font" in str(w.message).lower() or "glyph" in str(w.message).lower()
            ]
            self.assertEqual(glyph_warns, [], msg=f"不应出现缺字形告警：{glyph_warns}")

    def test_forest_ticks_human_readable_and_include_null(self) -> None:
        """校验左偏对数森林图返回人类可读刻度：必含 1.0 且每个刻度字符串长度 <= 5。"""
        spec = {
            "type": "forest",
            "title": "左偏保护效应森林图",
            "measure": "OR",
            "log_scale": True,
            "favor_labels": ["保护效应", "危险因素"],
            "items": [
                {"label": "研究 A", "subgroup": "临床队列", "estimate": 0.62, "ci_low": 0.44, "ci_high": 0.87, "weight": 20.0, "p_value": 0.006},
                {"label": "研究 B", "subgroup": "临床队列", "estimate": 0.74, "ci_low": 0.54, "ci_high": 1.01, "weight": 18.0, "p_value": 0.056},
                {"label": "研究 C", "subgroup": "真实世界", "estimate": 0.58, "ci_low": 0.41, "ci_high": 0.82, "weight": 22.0, "p_value": 0.0004},
            ],
            "summary": {"label": "总合并效应", "estimate": 0.65, "ci_low": 0.53, "ci_high": 0.80, "p_value": 0.0001},
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "forest_left", formats=("png",), dpi=150)
            self.assertTrue(res["ok"])
            f_stats = res["stats_results"][0]
            x_ticks = f_stats["x_ticks"]
            x_tick_labels = f_stats["x_tick_labels"]
            self.assertIn(1.0, x_ticks)
            self.assertGreaterEqual(len(x_ticks), 4)
            for lbl in x_tick_labels:
                self.assertLessEqual(len(lbl), 5, msg=f"刻度标签过长（疑似原始浮点）：{lbl}")

    def test_dumbbell_legend_outside_top_and_multipanel_no_duplicate_prefix(self) -> None:
        """校验哑铃图图例位于坐标系上方外侧，且多面板自带 (a) 前缀标题不产生 (a) (a) 重复。"""
        from palette import colorblind_safe_series, resolve_theme

        theme = resolve_theme(palette_name="academic-paper")
        assert theme is not None
        plt = figure_chart._configure_matplotlib(theme)
        colors = colorblind_safe_series(6, accent_hex=theme["accent"])
        fig, ax = plt.subplots(figsize=(5.5, 4.2))
        try:
            figure_advanced.draw_advanced_panel(
                ax,
                {
                    "type": "paired",
                    "style": "dumbbell",
                    "title": "哑铃图图例位置检验",
                    "before": [40.0, 42.0, 45.0, 48.0, 50.0, 52.0],
                    "after": [49.1, 51.4, 54.8, 57.2, 62.6, 61.1],
                    "group_names": ["干预前", "干预后"],
                },
                colors,
                theme,
            )
            leg = ax.get_legend()
            self.assertIsNotNone(leg)
            bbox_anchor = leg.get_bbox_to_anchor().transformed(ax.transAxes.inverted())
            self.assertGreater(bbox_anchor.y0, 1.0, msg=f"哑铃图图例应置于坐标系上方外侧，实得 y0={bbox_anchor.y0}")
        finally:
            plt.close(fig)

        # 多面板标题含 (a) / b. 前缀时应自动剥离，绝不出现 (a) (a)
        mp_spec = {
            "ncols": 2,
            "panels": [
                {
                    "type": "paired",
                    "style": "slope",
                    "title": "(a) 配对斜率图",
                    "before": [10.0, 12.0, 11.5, 13.0, 14.0, 12.5],
                    "after": [15.0, 16.5, 16.0, 17.5, 18.8, 17.2],
                    "group_names": ["基线", "随访"],
                },
                {
                    "type": "paired",
                    "style": "dumbbell",
                    "title": "b. 配对哑铃图",
                    "before": [10.0, 12.0, 11.5, 13.0, 14.0, 12.5],
                    "after": [15.0, 16.5, 16.0, 17.5, 18.8, 17.2],
                    "group_names": ["基线", "随访"],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            mp_res = figure_chart.render_figure(mp_spec, Path(td) / "paired_mp", formats=("png",), dpi=140)
            self.assertTrue(mp_res["ok"])
            self.assertEqual(mp_res["panel_titles"][0], "配对斜率图")
            self.assertEqual(mp_res["panel_titles"][1], "配对哑铃图")
            for t in mp_res["panel_titles"]:
                self.assertNotIn("(a) (a)", t)
                self.assertFalse(t.startswith("(a)"))


if __name__ == "__main__":
    unittest.main()
