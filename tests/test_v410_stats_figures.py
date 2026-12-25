"""v4.1.0 M2 综合验收测试：科研统计自动检验引擎 + 防重叠显著性括号标注 + CLI 与回归校验。"""
from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy import stats

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_chart  # noqa: E402
import stats_engine  # noqa: E402


class StatsEngineAndFiguresTests(unittest.TestCase):
    def test_1_numerical_accuracy_against_scipy(self) -> None:
        """与 scipy.stats 直接比对 7 类假设检验的统计量与 p 值（误差 < 1e-9），并核验效应量与 95% CI。"""
        a = [10.2, 11.4, 9.8, 12.1, 10.9, 11.7, 10.5, 11.0]
        b = [13.5, 14.2, 12.9, 15.1, 13.8, 14.6, 13.2, 14.0]
        c = [16.8, 17.5, 16.1, 18.2, 17.0, 17.9, 16.4, 17.3]

        # summarize_group & 95% CI
        s_a = stats_engine.summarize_group(a + [float("nan"), float("inf")], name="A")
        self.assertEqual(s_a["n"], 8)
        expected_sd = float(np.std(a, ddof=1))
        expected_sem = expected_sd / math.sqrt(8)
        expected_ci = float(stats.t.ppf(0.975, df=7) * expected_sem)
        self.assertAlmostEqual(s_a["sd"], expected_sd, places=12)
        self.assertAlmostEqual(s_a["sem"], expected_sem, places=12)
        self.assertAlmostEqual(s_a["ci95"], expected_ci, places=12)
        self.assertGreater(s_a["ci95"], 0.0)

        # Welch t
        r_welch = stats_engine.compare_two_groups(a, b, method="welch")
        ref_welch = stats.ttest_ind(a, b, equal_var=False)
        self.assertLess(abs(r_welch["statistic"] - float(ref_welch.statistic)), 1e-9)
        self.assertLess(abs(r_welch["p_value"] - float(ref_welch.pvalue)), 1e-9)
        self.assertEqual(r_welch["effect_name"], "hedges_g")
        self.assertLess(r_welch["effect_size"], -2.0)

        # Student t
        r_ttest = stats_engine.compare_two_groups(a, b, method="ttest")
        ref_ttest = stats.ttest_ind(a, b, equal_var=True)
        self.assertLess(abs(r_ttest["statistic"] - float(ref_ttest.statistic)), 1e-9)
        self.assertLess(abs(r_ttest["p_value"] - float(ref_ttest.pvalue)), 1e-9)
        self.assertEqual(r_ttest["effect_name"], "cohens_d")

        # Paired t
        r_paired = stats_engine.compare_two_groups(a, b, method="paired_t")
        ref_paired = stats.ttest_rel(a, b)
        self.assertLess(abs(r_paired["statistic"] - float(ref_paired.statistic)), 1e-9)
        self.assertLess(abs(r_paired["p_value"] - float(ref_paired.pvalue)), 1e-9)
        self.assertEqual(r_paired["effect_name"], "cohens_dz")

        # Mann-Whitney U
        r_mwu = stats_engine.compare_two_groups(a, b, method="mannwhitney")
        ref_mwu = stats.mannwhitneyu(a, b, alternative="two-sided")
        self.assertLess(abs(r_mwu["statistic"] - float(ref_mwu.statistic)), 1e-9)
        self.assertLess(abs(r_mwu["p_value"] - float(ref_mwu.pvalue)), 1e-9)
        self.assertEqual(r_mwu["effect_name"], "rank_biserial_r")
        self.assertGreaterEqual(r_mwu["effect_size"], -1.0)
        self.assertLessEqual(r_mwu["effect_size"], 1.0)

        # Wilcoxon
        r_wil = stats_engine.compare_two_groups(a, b, method="wilcoxon")
        ref_wil = stats.wilcoxon(a, b, alternative="two-sided")
        self.assertLess(abs(r_wil["statistic"] - float(ref_wil.statistic)), 1e-9)
        self.assertLess(abs(r_wil["p_value"] - float(ref_wil.pvalue)), 1e-9)
        # 全相等零差值边界不报错
        r_wil_eq = stats_engine.compare_two_groups(a, a, method="wilcoxon")
        self.assertEqual(r_wil_eq["p_value"], 1.0)
        self.assertTrue(r_wil_eq["warnings"])

        # ANOVA omnibus
        r_anova = stats_engine.compare_multiple_groups({"A": a, "B": b, "C": c}, method="anova")
        ref_f = stats.f_oneway(a, b, c)
        self.assertIsNotNone(r_anova["omnibus"])
        self.assertLess(abs(r_anova["omnibus"]["statistic"] - float(ref_f.statistic)), 1e-9)
        self.assertLess(abs(r_anova["omnibus"]["p_value"] - float(ref_f.pvalue)), 1e-9)
        self.assertGreater(r_anova["omnibus"]["effect_size"], 0.8)

        # Kruskal-Wallis omnibus
        r_kw = stats_engine.compare_multiple_groups({"A": a, "B": b, "C": c}, method="kruskal")
        ref_kw = stats.kruskal(a, b, c)
        self.assertIsNotNone(r_kw["omnibus"])
        self.assertLess(abs(r_kw["omnibus"]["statistic"] - float(ref_kw.statistic)), 1e-9)
        self.assertLess(abs(r_kw["omnibus"]["p_value"] - float(ref_kw.pvalue)), 1e-9)
        self.assertGreater(r_kw["omnibus"]["effect_size"], 0.5)

    def test_2_multiple_comparison_corrections_and_labels(self) -> None:
        """核验 Holm / Bonferroni / FDR-BH / none 校正数值、边界 [0, 1] 与星号格式。"""
        raw = [0.001, 0.012, 0.04, 0.25, 0.8]
        holm = stats_engine.adjust_pvalues(raw, method="holm")
        bonf = stats_engine.adjust_pvalues(raw, method="bonferroni")
        bh = stats_engine.adjust_pvalues(raw, method="fdr_bh")
        none = stats_engine.adjust_pvalues(raw, method="none")

        for arr in (holm, bonf, bh, none):
            self.assertEqual(len(arr), len(raw))
            for v in arr:
                self.assertGreaterEqual(v, 0.0)
                self.assertLessEqual(v, 1.0)

        for r_v, h_v, b_v in zip(raw, holm, bonf):
            self.assertGreaterEqual(h_v, r_v - 1e-12)
            self.assertLessEqual(h_v, b_v + 1e-12)

        # 精确手算校验
        self.assertAlmostEqual(holm[0], 0.005, places=12)
        self.assertAlmostEqual(holm[1], 0.048, places=12)
        self.assertAlmostEqual(bonf[0], 0.005, places=12)
        self.assertAlmostEqual(bonf[3], 1.0, places=12)
        self.assertAlmostEqual(bh[0], 0.005, places=12)

        # 星号与标签格式
        self.assertEqual(stats_engine.p_to_stars(0.00005, four_star=True), "****")
        self.assertEqual(stats_engine.p_to_stars(0.00005, four_star=False), "***")
        self.assertEqual(stats_engine.p_to_stars(0.0005), "***")
        self.assertEqual(stats_engine.p_to_stars(0.005), "**")
        self.assertEqual(stats_engine.p_to_stars(0.03), "*")
        self.assertEqual(stats_engine.p_to_stars(0.2), "ns")
        self.assertEqual(stats_engine.format_p_label(0.00001, label_format="p"), "p < 0.0001")
        self.assertEqual(stats_engine.format_p_label(0.0032, label_format="stars+p"), "** (p=0.0032)")
        self.assertEqual(stats_engine.format_p_label(0.412, label_format="stars+p"), "ns (p=0.412)")

    def test_3_auto_method_selection_and_assumptions(self) -> None:
        """核验 method='auto' 对正态齐性、正态异方差、强右偏非正态三类样本的自动择法。"""
        z = stats.norm.ppf(np.linspace(0.04, 0.96, 25))

        # 1) 正态且方差齐性（2 组 -> ttest；3 组 -> anova+ttest）
        g1 = (10.0 + 1.0 * z).tolist()
        g2 = (12.5 + 1.0 * z).tolist()
        g3 = (15.0 + 1.0 * z).tolist()
        res_eq2 = stats_engine.compare_multiple_groups({"G1": g1, "G2": g2}, method="auto")
        self.assertTrue(res_eq2["assumptions"]["normal_all"])
        self.assertTrue(res_eq2["assumptions"]["equal_var"])
        self.assertEqual(res_eq2["method_used"], "ttest")
        res_eq3 = stats_engine.compare_multiple_groups({"G1": g1, "G2": g2, "G3": g3}, method="auto")
        self.assertTrue(res_eq3["assumptions"]["normal_all"])
        self.assertTrue(res_eq3["assumptions"]["equal_var"])
        self.assertEqual(res_eq3["method_used"], "anova+ttest")
        self.assertEqual(res_eq3["omnibus"]["method"], "anova")

        # 2) 正态但异方差（2 组 -> welch；3 组 -> anova+welch）
        h1 = (10.0 + 0.4 * z).tolist()
        h2 = (13.0 + 4.5 * z).tolist()
        h3 = (16.0 + 1.0 * z).tolist()
        res_het2 = stats_engine.compare_multiple_groups({"H1": h1, "H2": h2}, method="auto")
        self.assertTrue(res_het2["assumptions"]["normal_all"])
        self.assertFalse(res_het2["assumptions"]["equal_var"])
        self.assertEqual(res_het2["method_used"], "welch")
        res_het3 = stats_engine.compare_multiple_groups({"H1": h1, "H2": h2, "H3": h3}, method="auto")
        self.assertTrue(res_het3["assumptions"]["normal_all"])
        self.assertFalse(res_het3["assumptions"]["equal_var"])
        self.assertEqual(res_het3["method_used"], "anova+welch")

        # 3) 强右偏非正态（2 组 -> mannwhitney；3 组 -> kruskal+mannwhitney）
        base_skew = np.array([0.1] * 14 + [0.2, 0.3, 0.5, 1.0, 2.2, 4.8, 10.5, 22.0, 48.0, 95.0, 180.0])
        s1 = base_skew.tolist()
        s2 = (base_skew * 1.5 + 2.0).tolist()
        s3 = (base_skew * 2.2 + 5.0).tolist()
        res_skew2 = stats_engine.compare_multiple_groups({"S1": s1, "S2": s2}, method="auto")
        self.assertFalse(res_skew2["assumptions"]["normal_all"])
        self.assertEqual(res_skew2["method_used"], "mannwhitney")
        res_skew3 = stats_engine.compare_multiple_groups({"S1": s1, "S2": s2, "S3": s3}, method="auto")
        self.assertFalse(res_skew3["assumptions"]["normal_all"])
        self.assertEqual(res_skew3["method_used"], "kruskal+mannwhitney")
        self.assertEqual(res_skew3["omnibus"]["method"], "kruskal")

    def _assert_brackets_collision_free(self, res: dict) -> None:
        brackets = res["brackets"]
        self.assertEqual(len(brackets), 6)
        for i in range(len(brackets)):
            for j in range(i + 1, len(brackets)):
                a, b = brackets[i], brackets[j]
                if min(a["x2"], b["x2"]) >= max(a["x1"], b["x1"]):
                    self.assertGreater(abs(a["y_base"] - b["y_base"]), 0.0)
                    # 不相互穿透：较高者的 y_base 严格大于较低者的 y_top
                    low, high = (a, b) if a["y_base"] < b["y_base"] else (b, a)
                    self.assertGreater(high["y_base"], low["y_top"])
        max_y_top = max(br["y_top"] for br in brackets)
        ylim_hi = res["panel_ylims"][0][1]
        self.assertLess(max_y_top, ylim_hi)

    def test_4_four_group_six_brackets_end_to_end_and_no_collision(self) -> None:
        """4 组全两两比较（6 条重叠括号）在 bar/box/violin 下端到端导出 PNG/SVG/PDF 并验证几何无碰撞。"""
        rng = np.random.default_rng(2026)
        groups = [
            {"label": "Ctrl", "values": rng.normal(10.0, 1.1, size=12).tolist()},
            {"label": "Low", "values": rng.normal(12.2, 1.2, size=12).tolist()},
            {"label": "Mid", "values": rng.normal(15.0, 1.0, size=12).tolist()},
            {"label": "High", "values": rng.normal(18.5, 1.3, size=12).tolist()},
        ]
        stats_cfg = {
            "method": "auto",
            "pairs": "all",
            "correction": "holm",
            "label_format": "stars",
            "hide_ns": False,
            "show_omnibus": True,
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            specs = [
                (
                    "bar",
                    {
                        "type": "bar",
                        "title": "柱状图 + CI95 + 散点 + 自动显著性",
                        "ylabel": "响应值",
                        "raw_groups": groups,
                        "error_bar": "ci95",
                        "show_points": True,
                        "stats": stats_cfg,
                    },
                ),
                (
                    "box",
                    {
                        "type": "box",
                        "title": "箱线图 + 散点 + 自动显著性",
                        "ylabel": "响应值",
                        "groups": groups,
                        "show_points": True,
                        "stats": stats_cfg,
                    },
                ),
                (
                    "violin",
                    {
                        "type": "violin",
                        "title": "小提琴图 + 散点 + 自动显著性",
                        "ylabel": "响应值",
                        "groups": groups,
                        "show_points": True,
                        "stats": stats_cfg,
                    },
                ),
            ]
            for name, spec in specs:
                res = figure_chart.render_figure(spec, root / f"fig_{name}", formats=("png", "svg", "pdf"), dpi=300)
                self.assertTrue(res["ok"])
                self.assertEqual(len(res["stats_results"]), 1)
                self._assert_brackets_collision_free(res)
                for fmt in ("png", "svg", "pdf"):
                    p = Path(res["outputs"][fmt])
                    self.assertTrue(p.is_file() and p.stat().st_size > 1000, f"{name}.{fmt} 生成失败")

    def test_5_cli_end_to_end_stats_and_figure(self) -> None:
        """验证 stats_engine.py CLI（CSV -> JSON/Markdown）与 figure_chart.py --csv --stats-out 端到端链路。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            csv_path = root / "exp.csv"
            rows = [("group", "score")]
            rng = np.random.default_rng(77)
            for g, mu in [("Ctrl", 20.0), ("DrugA", 25.0), ("DrugB", 31.0)]:
                for v in rng.normal(mu, 1.5, size=10):
                    rows.append((g, f"{v:.4f}"))
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows(rows)

            json_out = root / "stats.json"
            md_out = root / "stats.md"
            p1 = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(SCRIPTS / "stats_engine.py"),
                    "--csv", str(csv_path), "--group-col", "group", "--value-col", "score",
                    "--method", "auto", "--correction", "holm", "--format", "json", "--out", str(json_out),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            st_data = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertTrue(st_data["ok"])
            self.assertEqual(len(st_data["comparisons"]), 3)

            p2 = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(SCRIPTS / "stats_engine.py"),
                    "--csv", str(csv_path), "--group-col", "group", "--value-col", "score",
                    "--format", "markdown", "--out", str(md_out),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("统计假设检验报告", md_text)
            self.assertIn("Ctrl vs DrugB", md_text)

            fig_out = root / "cli_fig"
            fig_stats_out = root / "cli_fig_stats.json"
            p3 = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(SCRIPTS / "figure_chart.py"),
                    "--csv", str(csv_path), "--group-col", "group", "--value-col", "score",
                    "--chart-type", "bar", "--error-bar", "ci95", "--show-points",
                    "--title", "CLI 自动统计柱状图", "--ylabel", "得分",
                    "--formats", "png,svg", "--out", str(fig_out), "--stats-out", str(fig_stats_out),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr)
            self.assertTrue(fig_out.with_suffix(".png").is_file())
            self.assertTrue(fig_out.with_suffix(".svg").is_file())
            cli_stats = json.loads(fig_stats_out.read_text(encoding="utf-8"))
            self.assertTrue(cli_stats["ok"])
            self.assertEqual(len(cli_stats["comparisons"]), 3)

    def test_6_legacy_chart_types_regression(self) -> None:
        """回归验证原有 line/bar/scatter/radar/heatmap/stacked_bar/diagram 旧 spec 100% 正常渲染。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy_specs = {
                "line": {
                    "type": "line", "title": "Line", "x": [1, 2, 3],
                    "series": [{"label": "S1", "y": [1.0, 2.0, 3.0], "yerr": [0.1, 0.1, 0.1]}],
                },
                "bar": {
                    "type": "bar", "title": "Bar", "categories": ["A", "B"],
                    "series": [{"label": "S1", "values": [10, 20]}],
                    "significance": [{"x1": 0, "x2": 1, "y": 23, "label": "**"}],
                },
                "scatter": {
                    "type": "scatter", "title": "Scatter", "regression": True,
                    "series": [{"label": "Pts", "x": [1, 2, 3, 4], "y": [2.1, 3.9, 6.2, 8.1]}],
                },
                "radar": {
                    "type": "radar", "title": "Radar", "categories": ["A", "B", "C", "D"],
                    "series": [{"label": "M1", "values": [80, 90, 70, 85]}],
                },
                "heatmap": {
                    "type": "heatmap", "title": "Heatmap",
                    "matrix": [[1.0, 0.5], [0.5, 1.0]], "row_labels": ["R1", "R2"], "col_labels": ["C1", "C2"],
                },
                "stacked_bar": {
                    "type": "stacked_bar", "title": "Stacked", "categories": ["X", "Y"],
                    "series": [{"label": "P1", "values": [30, 40]}, {"label": "P2", "values": [70, 60]}],
                },
                "diagram": {
                    "type": "diagram", "title": "Diagram",
                    "nodes": [{"id": "a", "label": "Input", "accent": True}, {"id": "b", "label": "Output"}],
                    "edges": [{"from": "a", "to": "b", "label": "flow"}],
                },
            }
            for kind, spec in legacy_specs.items():
                res = figure_chart.render_figure(spec, root / f"legacy_{kind}", formats=("png",), dpi=150)
                self.assertTrue(res["ok"])
                self.assertTrue(Path(res["outputs"]["png"]).is_file(), f"legacy {kind} failed")

    def test_7_v410_cross_review_edge_cases(self) -> None:
        """回归验证：配对 NaN 同步过滤、零方差异均值不假阴性、全 NaN 空组 ANOVA 兜底、含 NaN 的 box/violin 稳定渲染。"""
        # 1. paired_t / wilcoxon 含错位 NaN/Inf 成对同步过滤
        raw_a = [10.0, float("nan"), 12.0, 14.0, 16.0, float("inf"), 18.0]
        raw_b = [13.0, 99.0, float("nan"), 17.5, 19.2, 88.0, 21.8]
        # 同步过滤后仅保留索引 0, 3, 4, 6 -> (10,14,16,18) vs (13,17.5,19.2,21.8)
        for meth in ("paired_t", "wilcoxon"):
            multi = stats_engine.compare_multiple_groups({"Pre": raw_a, "Post": raw_b}, method=meth, correction="none")
            direct = stats_engine.compare_two_groups(raw_a, raw_b, method=meth)
            self.assertEqual(len(multi["comparisons"]), 1)
            self.assertAlmostEqual(multi["comparisons"][0]["p_raw"], direct["p_value"], places=12)
            self.assertAlmostEqual(multi["comparisons"][0]["statistic"], direct["statistic"], places=12)

        # 2. 零方差异均值 [1,1,1] vs [2,2,2] 不假阴性为 p=1.0；等均值 [1,1,1] vs [1,1,1] 返回 p=1.0
        for meth in ("welch", "ttest", "paired_t"):
            res_diff = stats_engine.compare_two_groups([1.0, 1.0, 1.0], [2.0, 2.0, 2.0], method=meth)
            self.assertEqual(res_diff["p_value"], 0.0, f"{meth} false negative: {res_diff}")
            self.assertTrue(res_diff["warnings"], f"{meth} missing degenerate warning")
            res_same = stats_engine.compare_two_groups([1.0, 1.0, 1.0], [1.0, 1.0, 1.0], method=meth)
            self.assertEqual(res_same["p_value"], 1.0)

        res_anova_deg = stats_engine.compare_multiple_groups(
            {"A": [1.0, 1.0, 1.0], "B": [2.0, 2.0, 2.0], "C": [3.0, 3.0, 3.0]},
            method="anova",
        )
        self.assertEqual(res_anova_deg["omnibus"]["p_value"], 0.0)
        self.assertIn("F=inf", res_anova_deg["omnibus"]["label"])
        self.assertNotIn("F = 0.00", res_anova_deg["omnibus"]["label"])

        # 3. 全 NaN 空组 ANOVA 不抛未捕获异常
        res_empty = stats_engine.compare_multiple_groups(
            {"A": [1.0, 2.0, 3.0], "B": [float("nan"), float("inf")], "C": [4.0, 5.0, 6.0]},
            method="anova",
        )
        self.assertTrue(res_empty["ok"])
        self.assertIsNotNone(res_empty["omnibus"])
        self.assertEqual(res_empty["omnibus"]["p_value"], 1.0)
        self.assertTrue(res_empty["warnings"])

        # 4. 含 NaN/Inf 及常量/全 NaN 组的 box 与 violin 稳定渲染
        dirty_groups = [
            {"label": "G1", "values": [10.0, float("nan"), 11.5, 12.2, float("inf"), 10.8]},
            {"label": "G2", "values": [15.0, 15.0, 15.0]},
            {"label": "G3", "values": [float("nan"), float("-inf")]},
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for kind in ("box", "violin"):
                spec = {
                    "type": kind,
                    "title": f"{kind} NaN 清洗回归",
                    "groups": dirty_groups,
                    "show_points": True,
                }
                out_res = figure_chart.render_figure(spec, root / f"dirty_{kind}", formats=("png",), dpi=150)
                self.assertTrue(out_res["ok"])
                p = Path(out_res["outputs"]["png"])
                self.assertTrue(p.is_file() and p.stat().st_size > 1000)

    def test_8_v411_diagram_normalized_and_absolute_coords(self) -> None:
        """回归验证：diagram 归一化 [0, 1] 与绝对 (0..10, 0..6) 坐标均不重叠且中心间距合理。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            norm_spec = {
                "type": "diagram",
                "title": "归一化坐标架构图",
                "nodes": [
                    {"id": "n1", "label": "数据采集", "x": 0.05, "y": 0.35, "w": 0.22, "h": 0.28, "accent": True},
                    {"id": "n2", "label": "特征提取", "x": 0.38, "y": 0.35, "w": 0.22, "h": 0.28},
                    {"id": "n3", "label": "决策输出", "x": 0.72, "y": 0.35, "w": 0.22, "h": 0.28},
                ],
                "edges": [
                    {"from": "n1", "to": "n2", "label": "清洗"},
                    {"from": "n2", "to": "n3", "label": "推理"},
                ],
            }
            abs_spec = {
                "type": "diagram",
                "title": "绝对坐标架构图",
                "nodes": [
                    {"id": "a1", "label": "Input", "x": 0.5, "y": 2.2, "w": 2.2, "h": 1.4, "accent": True},
                    {"id": "a2", "label": "Encoder", "x": 3.8, "y": 2.2, "w": 2.2, "h": 1.4},
                    {"id": "a3", "label": "Decoder", "x": 7.1, "y": 2.2, "w": 2.2, "h": 1.4},
                ],
                "edges": [
                    {"from": "a1", "to": "a2", "label": "embed"},
                    {"from": "a2", "to": "a3", "label": "decode"},
                ],
            }
            for tag, spec in (("norm", norm_spec), ("abs", abs_spec)):
                res = figure_chart.render_figure(spec, root / f"diag_{tag}", formats=("png", "svg"), dpi=150)
                self.assertTrue(res["ok"])
                self.assertEqual(len(res["diagram_nodes"]), 1)
                nodes_map = res["diagram_nodes"][0]
                node_list = list(nodes_map.values())
                self.assertEqual(len(node_list), 3)
                for i in range(len(node_list)):
                    for j in range(i + 1, len(node_list)):
                        a, b = node_list[i], node_list[j]
                        # 中心间距合理（画布宽 10，节点间中心距离应大于 2.0）
                        dist = math.hypot(a["cx"] - b["cx"], a["cy"] - b["cy"])
                        self.assertGreater(dist, 2.0, f"{tag} 节点间距过小：{dist}")
                        # 矩形互不重叠
                        overlap_x = (a["x"] < b["x"] + b["w"]) and (b["x"] < a["x"] + a["w"])
                        overlap_y = (a["y"] < b["y"] + b["h"]) and (b["y"] < a["y"] + a["h"])
                        self.assertFalse(overlap_x and overlap_y, f"{tag} 节点重叠：{a} vs {b}")

    def test_9_v411_bar_show_values_six_brackets_no_overlap_and_compact_ylim(self) -> None:
        """回归验证：bar 开启 show_values + show_points + 6 对括号时，底层括号严格高于柱顶/散点/标签且 ylim < 155。"""
        rng = np.random.default_rng(1234)
        groups = [
            {"label": "Baseline", "values": np.clip(rng.normal(74.0, 2.5, size=10), 70.0, 80.0).tolist()},
            {"label": "Method A", "values": np.clip(rng.normal(81.5, 2.2, size=10), 76.0, 87.0).tolist()},
            {"label": "Method B", "values": np.clip(rng.normal(88.0, 2.0, size=10), 83.0, 93.0).tolist()},
            {"label": "Ours", "values": np.clip(rng.normal(95.0, 1.8, size=10), 91.0, 99.5).tolist()},
        ]
        max_raw = max(max(g["values"]) for g in groups)
        spec = {
            "type": "bar",
            "title": "四组模型准确率对比（含数值标签与散点）",
            "ylabel": "准确率 (%)",
            "raw_groups": groups,
            "error_bar": "sd",
            "show_points": True,
            "show_values": True,
            "stats": {
                "method": "auto",
                "pairs": "all",
                "correction": "holm",
                "label_format": "stars",
                "hide_ns": False,
                "show_omnibus": True,
            },
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "bar_compact", formats=("png", "svg"), dpi=150)
            self.assertTrue(res["ok"])
            self._assert_brackets_collision_free(res)
            # 最底层括号 y_base 严格高于所跨各柱顶最大值（含散点与标签留白）
            group_maxes = [max(g["values"]) for g in groups]
            for br in res["brackets"]:
                x1, x2 = int(round(br["x1"])), int(round(br["x2"]))
                covered_max = max(group_maxes[x1 : x2 + 1])
                self.assertGreater(br["y_base"], covered_max + 2.0, f"括号 {br} 过低，可能穿透柱顶标签")
            ylim_hi = res["panel_ylims"][0][1]
            self.assertLess(ylim_hi, 155.0, f"ylim 上界膨胀过高：{ylim_hi}（max_raw={max_raw}）")

    def test_10_v411_line_publication_enhancements(self) -> None:
        """验证 line 顶刊增强：smooth=True、direct_labels=True、area_fill=True、ci_low/ci_high、hlines 导出 PNG/SVG/PDF。"""
        x = [1, 2, 3, 4, 5, 6]
        y1 = [72.0, 78.5, 83.2, 87.4, 90.1, 92.3]
        y2 = [68.0, 73.0, 76.8, 80.2, 83.0, 85.1]
        spec = {
            "type": "line",
            "title": "训练收敛与置信带（顶刊增强）",
            "xlabel": "Epoch",
            "ylabel": "F1 Score (%)",
            "x": x,
            "smooth": True,
            "direct_labels": True,
            "area_fill": True,
            "hlines": [{"y": 90.0, "label": "目标线 90%"}],
            "vlines": [{"x": 4.0, "label": "微调起点"}],
            "annotations": [{"x": 6, "y": 92.3, "text": "峰值 92.3", "dx": -42, "dy": -16}],
            "series": [
                {
                    "label": "本文方法",
                    "y": y1,
                    "ci_low": [v - 1.8 for v in y1],
                    "ci_high": [v + 1.8 for v in y1],
                },
                {
                    "label": "强基线",
                    "y": y2,
                    "ci_low": [v - 2.1 for v in y2],
                    "ci_high": [v + 2.1 for v in y2],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(spec, Path(td) / "line_pub", formats=("png", "svg", "pdf"), dpi=200)
            self.assertTrue(res["ok"])
            for fmt in ("png", "svg", "pdf"):
                p = Path(res["outputs"][fmt])
                self.assertTrue(p.is_file() and p.stat().st_size > 1000, f"line.{fmt} 生成失败")
            svg_text = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
            self.assertIn("本文方法", svg_text)
            self.assertIn("目标线 90%", svg_text)

    def test_11_v411_raincloud_and_cli_no_raw_xlabel(self) -> None:
        """验证 raincloud 云雨图 + stats='auto' + 防重叠括号，以及 CLI --csv --chart-type raincloud 不裸贴英文列名。"""
        rng = np.random.default_rng(2027)
        groups = [
            {"label": "对照组", "values": rng.normal(62.0, 3.0, size=14).tolist()},
            {"label": "低剂量", "values": rng.normal(70.5, 3.2, size=14).tolist()},
            {"label": "中剂量", "values": rng.normal(79.0, 2.8, size=14).tolist()},
            {"label": "高剂量", "values": rng.normal(88.5, 3.1, size=14).tolist()},
        ]
        spec = {
            "type": "raincloud",
            "title": "四组云雨图分布对比",
            "ylabel": "评分",
            "groups": groups,
            "stats": "auto",
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res = figure_chart.render_figure(spec, root / "raincloud_fig", formats=("png", "svg", "pdf"), dpi=200)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["stats_results"]), 1)
            self._assert_brackets_collision_free(res)
            for fmt in ("png", "svg", "pdf"):
                p = Path(res["outputs"][fmt])
                self.assertTrue(p.is_file() and p.stat().st_size > 1000, f"raincloud.{fmt} 生成失败")

            # CLI --csv --chart-type raincloud 默认不把英文列名印成 X 轴标签
            csv_path = root / "rain.csv"
            rows = [("method_col_raw", "metric_val")]
            for g in groups[:3]:
                for v in g["values"]:
                    rows.append((g["label"], f"{v:.3f}"))
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows(rows)

            cli_out = root / "cli_rain"
            proc = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(SCRIPTS / "figure_chart.py"),
                    "--csv", str(csv_path), "--group-col", "method_col_raw", "--value-col", "metric_val",
                    "--chart-type", "raincloud", "--title", "CLI 云雨图", "--ylabel", "得分",
                    "--formats", "png,svg", "--out", str(cli_out),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            svg_text = cli_out.with_suffix(".svg").read_text(encoding="utf-8")
            self.assertNotIn("method_col_raw", svg_text)
            self.assertIn("对照组", svg_text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
