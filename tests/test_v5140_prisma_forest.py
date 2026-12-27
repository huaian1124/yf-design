"""v5.14.0 M1 验收测试：PRISMA 2020 系统综述流程图（prisma_flow）+ 出版级 Meta 分析森林图（forest_meta）与单 ax 复合组图兼容性。"""
from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import stats as sp_stats

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_chart  # noqa: E402
import figure_clinical_omics  # noqa: E402
import figure_composer  # noqa: E402


def _assert_non_blank_png(testcase: unittest.TestCase, png_path: Path) -> None:
    testcase.assertTrue(png_path.is_file(), f"缺少输出 PNG: {png_path}")
    testcase.assertGreater(png_path.stat().st_size, 5000, f"PNG 文件过小: {png_path}")
    with Image.open(png_path) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float32)
        testcase.assertGreater(float(np.std(arr)), 4.0, f"PNG 画面接近空白: {png_path}")


class V5140PrismaForestTests(unittest.TestCase):
    def test_01_prisma_single_track_exports_and_arithmetic_ok(self) -> None:
        """测试 1：prisma_flow 单轨系统综述图导出 PNG + SVG + PDF，验证 arithmetic_check.ok == True 与像素非空。"""
        self.assertIn("prisma_flow", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertIn("forest_meta", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES), 8)

        spec = {
            "type": "prisma_flow",
            "title": "PRISMA 2020 Flow Diagram — Randomized Trials",
            "figsize": [8.6, 7.2],
            "show_audit_badge": True,
            "databases": {
                "identified": {"databases": 1480, "registers": 120},
                "removed_before_screening": {
                    "duplicates": 380,
                    "automation": 65,
                    "other": 15,
                },
                "screened": 1140,
                "excluded_screening": 960,
                "sought": 180,
                "not_retrieved": 12,
                "assessed": 168,
                "excluded_reasons": [
                    {"reason": "Wrong study design", "n": 64},
                    {"reason": "No control arm", "n": 41},
                    {"reason": "Insufficient outcome data", "n": 27},
                    {"reason": "Duplicate cohort", "n": 14},
                ],
            },
            "included": {"studies": 22, "reports": 28},
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5140-prisma1-") as td:
            out_base = Path(td) / "prisma_single"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["svg"]).stat().st_size, 2000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)

            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "prisma_flow")
            self.assertEqual(st["tracks"], 1)
            self.assertTrue(st["arithmetic_check"]["ok"], st["arithmetic_check"])
            self.assertEqual(st["arithmetic_check"]["mismatches"], [])
            self.assertEqual(st["counts"]["included_studies"], 22)

    def test_02_prisma_dual_track_bilingual_multi_reasons(self) -> None:
        """测试 2：prisma_flow 双轨（数据库 + 其他来源）与中英文混排多条排除原因，验证布局完整且无报错。"""
        spec = {
            "type": "prisma_flow",
            "title": "PRISMA 2020 双轨系统综述筛选流程（中英文混排）",
            "main_track_title": "数据库与临床注册平台检索 (Databases & Registers)",
            "other_track_title": "其他来源检索 (Other Methods)",
            "figsize": [11.2, 8.0],
            "show_audit_badge": True,
            "databases": {
                "identified": {"databases": 2150, "registers": 150},
                "removed_before_screening": {
                    "duplicates": 540,
                    "automation": 90,
                    "other": 20,
                },
                "screened": 1650,
                "excluded_screening": 1410,
                "sought": 240,
                "not_retrieved": 18,
                "assessed": 222,
                "excluded_reasons": [
                    {"reason": "非随机对照试验 (Non-RCT)", "n": 78},
                    {"reason": "随访时间不足 6 个月", "n": 52},
                    {"reason": "缺少主要结局指标 (OS / PFS)", "n": 39},
                    {"reason": "样本量过小 (n < 20)", "n": 21},
                    {"reason": "会议摘要无完整全文", "n": 14},
                ],
            },
            "other_methods": {
                "identified": {"websites": 14, "organisations": 6, "citation_searching": 22},
                "sought": 42,
                "not_retrieved": 4,
                "assessed": 38,
                "excluded_reasons": [
                    {"reason": "重复队列 (Duplicate cohort)", "n": 19},
                    {"reason": "干预方案不符", "n": 13},
                ],
            },
            "included": {"studies": 24, "reports": 31},
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5140-prisma2-") as td:
            out_base = Path(td) / "prisma_dual"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["svg"]).stat().st_size, 3000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 3000)

            st = res["stats_results"][0]
            self.assertEqual(st["tracks"], 2)
            self.assertTrue(st["arithmetic_check"]["ok"], st["arithmetic_check"])
            self.assertEqual(st["counts"]["included_studies"], 24)
            self.assertEqual(st["counts"]["other_methods"]["assessed"], 38)

    def test_03_prisma_arithmetic_mismatch_detection(self) -> None:
        """测试 3：prisma_flow 算术不一致时精准检出 arithmetic_check.ok == False 并列出具体 mismatches。"""
        spec = {
            "type": "prisma_flow",
            "title": "PRISMA Audit Mismatch Detection",
            "show_audit_badge": True,
            "databases": {
                "identified": {"databases": 500, "registers": 50},
                "removed_before_screening": {"duplicates": 100},
                "screened": 440,  # 应为 450，差 -10
                "excluded_screening": 340,
                "sought": 100,
                "not_retrieved": 10,
                "assessed": 90,
                "excluded_reasons": [{"reason": "Wrong outcome", "n": 65}],
            },
            "included": {"studies": 20},  # 应为 25，差 -5
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5140-prisma3-") as td:
            out_base = Path(td) / "prisma_mismatch"
            res = figure_chart.render_figure(spec, out_base, formats=("png",), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))

            ac = res["stats_results"][0]["arithmetic_check"]
            self.assertFalse(ac["ok"])
            steps = {m["step"]: m for m in ac["mismatches"]}
            self.assertIn("main_identified_to_screened", steps)
            self.assertEqual(steps["main_identified_to_screened"]["expected"], 450)
            self.assertEqual(steps["main_identified_to_screened"]["actual"], 440)
            self.assertIn("main_assessed_to_included", steps)
            self.assertEqual(steps["main_assessed_to_included"]["expected"], 25)
            self.assertEqual(steps["main_assessed_to_included"]["actual"], 20)

    def test_04_meta_continuous_smd_analytical_accuracy(self) -> None:
        """测试 4：compute_meta_analysis 连续型 MD/SMD 的 FE、Q、I²、τ² 与 DL RE 与解析手算公式比对误差 < 1e-6。"""
        studies = [
            {"study": "Alpha 2020", "effect": -0.45, "se": 0.18},
            {"study": "Beta 2021", "effect": -0.12, "se": 0.22},
            {"study": "Gamma 2022", "effect": -0.82, "se": 0.15},
            {"study": "Delta 2023", "effect": -0.30, "se": 0.25},
            {"study": "Epsilon 2024", "effect": -0.95, "se": 0.20},
        ]
        res = figure_clinical_omics.compute_meta_analysis(studies, effect_measure="SMD", model="random")

        # 手算解析公式
        yi = np.array([-0.45, -0.12, -0.82, -0.30, -0.95], dtype=float)
        vi = np.array([0.18, 0.22, 0.15, 0.25, 0.20], dtype=float) ** 2
        w_fe = 1.0 / vi
        sw_fe = float(np.sum(w_fe))
        th_fe = float(np.sum(w_fe * yi) / sw_fe)
        se_fe = math.sqrt(1.0 / sw_fe)
        q = float(np.sum(w_fe * (yi - th_fe) ** 2))
        df = len(yi) - 1
        p_q = float(sp_stats.chi2.sf(q, df))
        i2 = max(0.0, (q - df) / q) * 100.0
        c_val = sw_fe - float(np.sum(w_fe ** 2) / sw_fe)
        tau2 = max(0.0, (q - df) / c_val)

        w_re = 1.0 / (vi + tau2)
        sw_re = float(np.sum(w_re))
        th_re = float(np.sum(w_re * yi) / sw_re)
        se_re = math.sqrt(1.0 / sw_re)
        z_crit = float(sp_stats.norm.ppf(0.975))
        t_crit = float(sp_stats.t.ppf(0.975, df=len(yi) - 2))
        pi_half = t_crit * math.sqrt(tau2 + se_re ** 2)

        self.assertEqual(res["scale"], "linear")
        self.assertEqual(res["null_value"], 0.0)
        self.assertLess(abs(res["fixed"]["effect"] - th_fe), 1e-6)
        self.assertLess(abs(res["fixed"]["se"] - se_fe), 1e-6)
        self.assertLess(abs(res["fixed"]["ci_low"] - (th_fe - z_crit * se_fe)), 1e-6)
        self.assertLess(abs(res["fixed"]["ci_high"] - (th_fe + z_crit * se_fe)), 1e-6)

        self.assertLess(abs(res["heterogeneity"]["Q"] - q), 1e-6)
        self.assertEqual(res["heterogeneity"]["df"], df)
        self.assertLess(abs(res["heterogeneity"]["p_Q"] - p_q), 1e-6)
        self.assertLess(abs(res["heterogeneity"]["I2"] - i2), 1e-6)
        self.assertLess(abs(res["heterogeneity"]["tau2"] - tau2), 1e-6)

        self.assertLess(abs(res["random"]["effect"] - th_re), 1e-6)
        self.assertLess(abs(res["random"]["se"] - se_re), 1e-6)
        self.assertLess(abs(res["random"]["ci_low"] - (th_re - z_crit * se_re)), 1e-6)
        self.assertLess(abs(res["random"]["ci_high"] - (th_re + z_crit * se_re)), 1e-6)
        self.assertIsNotNone(res["random"]["prediction_interval"])
        self.assertLess(abs(res["random"]["prediction_interval"]["low"] - (th_re - pi_half)), 1e-6)
        self.assertLess(abs(res["random"]["prediction_interval"]["high"] - (th_re + pi_half)), 1e-6)
        self.assertAlmostEqual(sum(s["weight_fixed_pct"] for s in res["studies"]), 100.0, places=6)
        self.assertAlmostEqual(sum(s["weight_random_pct"] for s in res["studies"]), 100.0, places=6)

    def test_05_meta_binary_or_2x2_haldane_and_precomputed_ci(self) -> None:
        """测试 5：compute_meta_analysis 二分类 OR 原始 2×2 计数（含 0 事件 Haldane-Anscombe +0.5 校正）与预计算 CI 均准确、权重和为 100%。"""
        studies_2x2 = [
            {"study": "Li et al. (2021)", "events_t": 18, "total_t": 120, "events_c": 31, "total_c": 118},
            {"study": "ZeroEvent (2022)", "events_t": 0, "total_t": 50, "events_c": 6, "total_c": 52},
            {"study": "Wang et al. (2023)", "events_t": 25, "total_t": 150, "events_c": 39, "total_c": 148},
        ]
        res_2x2 = figure_clinical_omics.compute_meta_analysis(studies_2x2, effect_measure="OR", model="random")
        self.assertEqual(res_2x2["scale"], "log")
        self.assertEqual(res_2x2["null_value"], 1.0)
        self.assertFalse(res_2x2["studies"][0]["continuity_corrected"])
        self.assertTrue(res_2x2["studies"][1]["continuity_corrected"])

        # 验证 Haldane-Anscombe +0.5 精确值：a=0.5, b=50.5, c=6.5, d=46.5
        expected_log_or = math.log((0.5 * 46.5) / (50.5 * 6.5))
        expected_var = (1 / 0.5) + (1 / 50.5) + (1 / 6.5) + (1 / 46.5)
        self.assertAlmostEqual(res_2x2["studies"][1]["yi"], expected_log_or, places=6)
        self.assertAlmostEqual(res_2x2["studies"][1]["vi"], expected_var, places=6)
        self.assertAlmostEqual(sum(s["weight_fixed_pct"] for s in res_2x2["studies"]), 100.0, places=6)
        self.assertAlmostEqual(sum(s["weight_random_pct"] for s in res_2x2["studies"]), 100.0, places=6)

        # 预计算 OR + 95% CI 路径
        studies_ci = [
            {"study": "Chen et al. (2022)", "effect": 0.72, "ci_low": 0.54, "ci_high": 0.96},
            {"study": "Smith et al. (2023)", "effect": 0.65, "ci_low": 0.48, "ci_high": 0.88},
            {"study": "Patel et al. (2024)", "effect": 0.84, "ci_low": 0.61, "ci_high": 1.16},
        ]
        res_ci = figure_clinical_omics.compute_meta_analysis(studies_ci, effect_measure="OR", model="fixed")
        self.assertLess(res_ci["fixed"]["effect"], 1.0)
        self.assertLess(res_ci["fixed"]["p_value"], 0.01)
        self.assertAlmostEqual(sum(s["weight_pct"] for s in res_ci["studies"]), 100.0, places=6)

    def test_06_forest_meta_subgroups_model_both_exports(self) -> None:
        """测试 6：forest_meta 带亚组 + model='both' 端到端渲染为 PNG + SVG + PDF，验证亚组统计与组间异质性检验。"""
        spec = {
            "type": "forest_meta",
            "title": "Meta-Analysis of Targeted Therapy vs Standard Care (Overall Mortality)",
            "figsize": [10.8, 6.8],
            "effect_measure": "OR",
            "model": "both",
            "show_prediction_interval": True,
            "favours_left": "Favours Targeted",
            "favours_right": "Favours Standard",
            "studies": [
                {"study": "Chen 2021", "subgroup": "Phase III", "events_t": 18, "total_t": 120, "events_c": 34, "total_c": 118},
                {"study": "Miller 2022", "subgroup": "Phase III", "events_t": 24, "total_t": 160, "events_c": 41, "total_c": 158},
                {"study": "Tanaka 2023", "subgroup": "Phase III", "events_t": 12, "total_t": 95, "events_c": 23, "total_c": 96},
                {"study": "Gomez 2022", "subgroup": "Phase II", "events_t": 9, "total_t": 62, "events_c": 11, "total_c": 60},
                {"study": "Okafor 2024", "subgroup": "Phase II", "events_t": 11, "total_t": 70, "events_c": 13, "total_c": 68},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5140-forest-") as td:
            out_base = Path(td) / "forest_subgroup"
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["svg"]).stat().st_size, 3000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 3000)

            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "forest_meta")
            self.assertEqual(len(st["subgroups"]), 2)
            self.assertIsNotNone(st["subgroup_differences"])
            self.assertEqual(st["subgroup_differences"]["df"], 1)
            self.assertGreaterEqual(st["subgroup_differences"]["Q_between"], 0.0)
            self.assertGreaterEqual(st["subgroup_differences"]["p_between"], 0.0)
            self.assertLessEqual(st["subgroup_differences"]["p_between"], 1.0)

    def test_07_composer_embeds_prisma_and_forest_composite(self) -> None:
        """测试 7：figure_composer.py 同时内嵌 prisma_flow（Panel A）与 forest_meta（Panel B）输出出版级复合图。"""
        comp_spec = {
            "journal": "nature-double",
            "dpi": 150,
            "rows": 1,
            "cols": 2,
            "gap_mm": 6.0,
            "panels": [
                {
                    "label": "a",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "prisma_flow",
                            "title": "Study Selection (PRISMA 2020)",
                            "databases": {
                                "identified": {"databases": 620, "registers": 30},
                                "removed_before_screening": {"duplicates": 150},
                                "screened": 500,
                                "excluded_screening": 430,
                                "sought": 70,
                                "not_retrieved": 5,
                                "assessed": 65,
                                "excluded_reasons": [
                                    {"reason": "Wrong intervention", "n": 32},
                                    {"reason": "No comparator", "n": 21},
                                ],
                            },
                            "included": {"studies": 12},
                        }],
                    },
                },
                {
                    "label": "b",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "forest_meta",
                            "title": "Pooled Hazard Ratio (Random-Effects)",
                            "effect_measure": "HR",
                            "model": "random",
                            "studies": [
                                {"study": "Trial A (2021)", "effect": 0.74, "ci_low": 0.56, "ci_high": 0.98},
                                {"study": "Trial B (2022)", "effect": 0.68, "ci_low": 0.50, "ci_high": 0.92},
                                {"study": "Trial C (2023)", "effect": 0.81, "ci_low": 0.62, "ci_high": 1.06},
                                {"study": "Trial D (2024)", "effect": 0.62, "ci_low": 0.44, "ci_high": 0.87},
                            ],
                        }],
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5140-comp-") as td:
            out_base = Path(td) / "prisma_forest_composite"
            res = figure_composer.compose_figure(comp_spec, out_base, formats=("png", "pdf"))
            self.assertTrue(res["ok"], res)
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 3000)

    def test_08_invalid_input_guards_and_existing_six_panel_types_intact(self) -> None:
        """测试 8：非法/空输入防崩溃校验与全量既有 6 类临床/生信图注册与路由零回归。"""
        # prisma_flow 空/负值拦截
        with tempfile.TemporaryDirectory(prefix="yf-v5140-err-") as td:
            with self.assertRaises(ValueError):
                figure_chart.render_figure({"type": "prisma_flow"}, Path(td) / "bad1", formats=("png",), dpi=100)
            with self.assertRaises(ValueError):
                figure_chart.render_figure(
                    {"type": "prisma_flow", "databases": {"identified": {"databases": -5}, "screened": 10}},
                    Path(td) / "bad2",
                    formats=("png",),
                    dpi=100,
                )

        # forest_meta 空/非法输入拦截
        with self.assertRaises(ValueError):
            figure_clinical_omics.compute_meta_analysis([])
        with self.assertRaises(ValueError):
            figure_clinical_omics.compute_meta_analysis([{"study": "Bad", "effect": -0.5, "se": 0.2}], effect_measure="OR")
        with self.assertRaises(ValueError):
            figure_clinical_omics.compute_meta_analysis([{"study": "Bad", "effect": 1.2, "se": -0.1}], effect_measure="OR")
        with self.assertRaises(ValueError):
            figure_clinical_omics.compute_meta_analysis([{"study": "Bad", "effect": 0.5, "se": 0.2}], effect_measure="XYZ")

        # 确认既有 6 类全部保留
        expected_legacy = frozenset({"kaplan_meier", "clustermap", "pca_ellipse", "bland_altman", "sankey", "upset"})
        self.assertTrue(expected_legacy.issubset(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES))


if __name__ == "__main__":
    unittest.main()
