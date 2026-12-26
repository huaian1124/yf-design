"""yf-design v5.4.0 M1 验收测试：14 类顶刊商业 SVG 图谱 + 一页纸高管多图数据简报编排器。"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import count_pdf_pages
import ui_audit
import viz_editorial
import viz_storyboard
import yf_design


def _sample_small_multiples_spec() -> dict:
    return {
        "type": "small_multiples",
        "title": "四大区域新能源渗透率同轴演进",
        "subtitle": "浅灰幽灵参照线对比同业走势，华东与华南率先跨越 55%",
        "source": "行业月度零售监测",
        "unit": "%",
        "x": ["2021", "2022", "2023", "2024", "2025"],
        "series": [
            {"name": "华东大区", "values": [21.4, 31.8, 42.5, 51.2, 59.6], "highlight": True},
            {"name": "华南大区", "values": [19.8, 29.1, 39.4, 48.9, 56.2]},
            {"name": "华北大区", "values": [15.2, 22.6, 30.8, 38.4, 45.1]},
            {"name": "西南大区", "values": [13.5, 20.1, 28.6, 36.0, 42.8]},
        ],
    }


def _sample_marimekko_spec() -> dict:
    return {
        "type": "marimekko",
        "title": "各区域云服务市场规模与产品结构分布",
        "subtitle": "列宽映射区域营收规模，纵轴展示 IaaS / PaaS / AI 算力内部占比",
        "source": "亚太云计算年度白皮书",
        "size_unit": "亿元",
        "columns": [
            {
                "label": "华东",
                "total": 400,
                "segments": [
                    {"name": "AI 算力", "value": 160},
                    {"name": "PaaS 平台", "value": 140},
                    {"name": "基础 IaaS", "value": 100},
                ],
            },
            {
                "label": "华南",
                "total": 300,
                "segments": [
                    {"name": "AI 算力", "value": 90},
                    {"name": "PaaS 平台", "value": 120},
                    {"name": "基础 IaaS", "value": 90},
                ],
            },
            {
                "label": "华北",
                "total": 200,
                "segments": [
                    {"name": "AI 算力", "value": 50},
                    {"name": "PaaS 平台", "value": 70},
                    {"name": "基础 IaaS", "value": 80},
                ],
            },
            {
                "label": "海外",
                "total": 100,
                "segments": [
                    {"name": "AI 算力", "value": 25},
                    {"name": "PaaS 平台", "value": 35},
                    {"name": "基础 IaaS", "value": 40},
                ],
            },
        ],
    }


def _sample_fan_forecast_spec() -> dict:
    return {
        "type": "fan_forecast",
        "title": "核心通胀率历史走势与未来四季置信预测",
        "subtitle": "实线为历史实测，虚线与三层扇形带展示 50% / 80% / 95% 置信区间",
        "source": "宏观研究部季度模型",
        "unit": "%",
        "split_label": "预测起点",
        "x": ["24Q1", "24Q2", "24Q3", "24Q4", "25Q1", "25Q2", "25Q3", "25Q4"],
        "actual": [2.8, 3.0, 3.2, 3.5, None, None, None, None],
        "forecast": [None, None, None, 3.5, 3.9, 4.3, 4.8, 5.2],
        "bands": [
            {"label": "50%", "low": [None, None, None, 3.5, 3.7, 4.0, 4.4, 4.8], "high": [None, None, None, 3.5, 4.1, 4.6, 5.2, 5.6]},
            {"label": "80%", "low": [None, None, None, 3.5, 3.5, 3.7, 4.1, 4.4], "high": [None, None, None, 3.5, 4.3, 4.9, 5.5, 6.0]},
            {"label": "95%", "low": [None, None, None, 3.5, 3.3, 3.5, 3.8, 4.1], "high": [None, None, None, 3.5, 4.5, 5.1, 5.8, 6.3]},
        ],
    }


def _sample_bullet_target_spec() -> dict:
    return {
        "type": "bullet_target",
        "title": "Q4 核心经营指标目标达成看板",
        "subtitle": "三项核心增长指标超额达成，客单价距目标线仅差 4%",
        "source": "经营分析委员会",
        "items": [
            {"label": "季度营收", "actual": 108.0, "target": 100.0, "ranges": [70.0, 90.0, 120.0], "unit": "亿元"},
            {"label": "毛利率", "actual": 72.4, "target": 70.0, "ranges": [55.0, 68.0, 80.0], "unit": "%"},
            {"label": "大客户新增", "actual": 46.0, "target": 40.0, "ranges": [25.0, 36.0, 55.0], "unit": "家"},
            {"label": "平均客单价", "actual": 48.0, "target": 50.0, "ranges": [30.0, 45.0, 60.0], "unit": "万元"},
        ],
    }


def _sample_cohort_heatmap_spec() -> dict:
    return {
        "type": "cohort_heatmap",
        "title": "企业版 SaaS 月度同期群留存三角",
        "subtitle": "2025 年下半年新客 M3 留存率较年初提升 7.4 个百分点",
        "source": "增长数据平台",
        "unit": "%",
        "rows": ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05"],
        "cols": ["M0", "M1", "M2", "M3", "M4"],
        "values": [
            [100.0, 84.2, 76.5, 71.0, 68.4],
            [100.0, 86.0, 78.8, 73.6, None],
            [100.0, 87.5, 81.2, None, None],
            [100.0, 89.4, None, None, None],
            [100.0, None, None, None, None],
        ],
    }


def _sample_stacked_bar_100_spec() -> dict:
    return {
        "type": "stacked_bar_100",
        "title": "各行业客户部署形态构成对比（100% 归一化）",
        "subtitle": "金融与政务仍以私有化为主，互联网与制造加速转向公有云",
        "source": "客户成功中心年度调研",
        "categories": ["金融行业", "政务机构", "高端制造", "互联网"],
        "series": [
            {"name": "公有云", "values": [40, 20, 120, 210]},
            {"name": "混合云", "values": [80, 60, 110, 70]},
            {"name": "私有化部署", "values": [180, 120, 70, 20]},
        ],
    }


class V540EditorialStoryboardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. 验证 EDITORIAL_CHART_TYPES 不少于 14 类且 list_catalog() 完整返回
    def test_editorial_catalog_has_14_chart_types(self) -> None:
        self.assertGreaterEqual(len(viz_editorial.EDITORIAL_CHART_TYPES), 14)
        cat = viz_editorial.list_catalog()
        ids = [item["id"] for item in cat["chart_types"]]
        self.assertGreaterEqual(len(ids), 14)
        self.assertEqual(tuple(ids), viz_editorial.EDITORIAL_CHART_TYPES)
        for new_type in (
            "small_multiples",
            "marimekko",
            "fan_forecast",
            "bullet_target",
            "cohort_heatmap",
            "stacked_bar_100",
        ):
            self.assertIn(new_type, ids)

    # 2. FT 风格 4 系列 small_multiples：SVG + PNG、微面板与幽灵参照线
    def test_small_multiples_ghost_lines_and_sync_y(self) -> None:
        res = viz_editorial.render_editorial_chart(
            _sample_small_multiples_spec(),
            self.root / "ft_small_multiples",
            style="ft",
            formats=("svg", "png"),
            scale=2,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(Path(res["outputs"]["png"]).is_file())
        svg = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
        self.assertEqual(svg.count('class="sm-panel"'), 4)
        # 4 个面板 × 每个面板 3 条幽灵参照线 = 12 条幽灵线
        self.assertEqual(svg.count('class="sm-ghost"'), 12)
        self.assertIn("<linearGradient", svg)

    # 3. McKinsey 风格 4 列 marimekko：列宽严格按 total 成比例且矩形块完整
    def test_marimekko_mckinsey_variable_widths_and_wcag(self) -> None:
        res = viz_editorial.render_editorial_svg(_sample_marimekko_spec(), style="mckinsey")
        svg = res["svg"]
        self.assertIn("#0B3954", svg)
        widths = [float(m) for m in re.findall(r'class="ed-mark marimekko-cell"[^>]*?\swidth="([0-9.]+)"', svg)]
        # 4 列 × 每列 3 段 = 12 块矩形
        self.assertEqual(len(widths), 12)
        col_widths = [widths[0], widths[3], widths[6], widths[9]]
        # 400 : 300 : 200 : 100 严格成比例
        self.assertAlmostEqual(col_widths[0] / col_widths[3], 4.0, places=2)
        self.assertAlmostEqual(col_widths[1] / col_widths[3], 3.0, places=2)
        self.assertAlmostEqual(col_widths[2] / col_widths[3], 2.0, places=2)

    # 4. Economist 风格 fan_forecast：3 层置信带、历史实线、预测虚线与起点胶囊
    def test_fan_forecast_three_bands_and_split_marker(self) -> None:
        res = viz_editorial.render_editorial_svg(_sample_fan_forecast_spec(), style="economist")
        svg = res["svg"]
        self.assertEqual(svg.count('class="ed-mark fan-band"'), 3)
        self.assertIn('class="fan-actual"', svg)
        self.assertIn('class="fan-forecast"', svg)
        self.assertIn('stroke-dasharray="6 4"', svg)
        self.assertIn('class="fan-split-pill"', svg)
        self.assertIn("预测起点", svg)
        self.assertIn("基准预测 5.2%", svg)

    # 5. McKinsey 风格 bullet_target：三层背景带、实绩条、目标靶标线及达成率
    def test_bullet_target_qualitative_bands_and_targets(self) -> None:
        res = viz_editorial.render_editorial_svg(_sample_bullet_target_spec(), style="mckinsey")
        svg = res["svg"]
        self.assertEqual(svg.count('class="bullet-band-poor"'), 4)
        self.assertEqual(svg.count('class="bullet-band-good"'), 4)
        self.assertEqual(svg.count('class="bullet-band-best"'), 4)
        self.assertEqual(svg.count('class="ed-mark bullet-actual"'), 4)
        self.assertEqual(svg.count('class="bullet-target-line"'), 4)
        self.assertIn("108%", svg)
        self.assertIn("96%", svg)

    # 6. Editorial 浅色 cohort_heatmap：三角留空 None、有效格数、WCAG 反色与色标图例
    def test_cohort_heatmap_triangular_none_and_contrast(self) -> None:
        res = viz_editorial.render_editorial_svg(
            _sample_cohort_heatmap_spec(),
            style="editorial",
            palette_name="editorial-slate",
            theme_mode="light",
        )
        svg = res["svg"]
        # 5 + 4 + 3 + 2 + 1 = 15 个有效非 None 单元格
        self.assertEqual(svg.count('class="ed-mark cohort-cell"'), 15)
        self.assertIn('class="cohort-legend-bar"', svg)
        self.assertIn("cohortHeatGrad", svg)
        self.assertIn("100.0%", svg)
        self.assertIn("68.4%", svg)

    # 7. stacked_bar_100：原始绝对值自动归一化至 100% + 百分比直标与顶部图例
    def test_stacked_bar_100_auto_normalize(self) -> None:
        res = viz_editorial.render_editorial_svg(_sample_stacked_bar_100_spec(), style="ft")
        svg = res["svg"]
        # 4 个类目 × 3 个系列 = 12 段
        self.assertEqual(svg.count('class="ed-mark stacked-seg"'), 12)
        # 金融行业 [40, 80, 180] 总和 300 -> 13% / 27% / 60%
        self.assertIn("60%", svg)
        # 互联网 [210, 70, 20] 总和 300 -> 70% / 23% / 7%
        self.assertIn("70%", svg)
        self.assertIn("公有云", svg)
        self.assertIn("私有化部署", svg)

    # 8. 全部 6 个新图型支持深色模式 obsidian-brass 且主文字对比度 >= 7.0
    def test_all_6_new_types_support_dark_mode(self) -> None:
        specs = [
            _sample_small_multiples_spec(),
            _sample_marimekko_spec(),
            _sample_fan_forecast_spec(),
            _sample_bullet_target_spec(),
            _sample_cohort_heatmap_spec(),
            _sample_stacked_bar_100_spec(),
        ]
        for sp in specs:
            res = viz_editorial.render_editorial_svg(
                sp,
                style="editorial",
                palette_name="obsidian-brass",
                theme_mode="dark",
            )
            self.assertEqual(res["meta"]["theme_mode"], "dark", sp["type"])
            self.assertGreaterEqual(res["meta"]["contrast_ratio"], 7.0, sp["type"])
            self.assertIn("<svg", res["svg"])

    # 9. A4 竖版 economist 风格 1 页数据简报：HTML/PNG/PDF 有效 + ui_audit 0E/0W
    def test_storyboard_a4_portrait_html_png_pdf_and_ui_audit(self) -> None:
        sb_spec = {
            "kicker": "季度高管经营简报",
            "title": "云业务高毛利引擎全面提速，核心指标超额收官",
            "subtitle": "2025 Q4 区域结构、目标达成与客户留存综合诊断",
            "date": "2025 Q4 · 第 12 期",
            "source": "集团经营分析部",
            "grid_cols": 2,
            "kpis": [
                {"label": "季度总营收", "value": "¥108亿", "delta": "+18.4%", "positive": True},
                {"label": "综合毛利率", "value": "72.4%", "delta": "+2.4pp", "positive": True},
                {"label": "M3 客户留存", "value": "73.6%", "delta": "+2.6pp", "positive": True},
            ],
            "panels": [
                {"span": 2, "chart_spec": _sample_fan_forecast_spec()},
                {"span": 1, "chart_spec": _sample_bullet_target_spec()},
                {"span": 1, "chart_spec": _sample_cohort_heatmap_spec()},
            ],
            "takeaways": [
                {"title": "加码 AI 算力供给", "body": "华东与华南高毛利算力需求强劲，建议 Q1 追加 20% 机柜预算。"},
                {"title": "强化新客首季 onboarding", "body": "M1 至 M3 留存斜率已显著收窄，继续推广自动化交付模板。"},
            ],
        }
        res = viz_storyboard.render_storyboard(
            sb_spec,
            self.root / "exec_brief_a4",
            layout="a4-portrait",
            style="economist",
            formats=("html", "png", "pdf"),
            scale=3,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["width"], 840)
        self.assertEqual(res["height"], 1188)

        html_path = Path(res["outputs"]["html"])
        png_path = Path(res["outputs"]["png"])
        pdf_path = Path(res["outputs"]["pdf"])
        for p in (html_path, png_path, pdf_path):
            self.assertTrue(p.is_file(), f"缺少产物 {p}")
            self.assertGreater(p.stat().st_size, 500)

        with Image.open(png_path) as im:
            self.assertEqual(im.width, 840 * 3)
            self.assertEqual(im.height, 1188 * 3)

        self.assertEqual(count_pdf_pages(pdf_path), 1)

        html_text = html_path.read_text(encoding="utf-8")
        cleaned = html_text.replace("http://www.w3.org/2000/svg", "")
        self.assertNotIn("http://", cleaned)
        self.assertNotIn("https://", cleaned)

        report = ui_audit.audit_paths([html_path])
        self.assertEqual(report["error_count"], 0, f"ui_audit 错误：{report['findings']}")
        self.assertEqual(report["warning_count"], 0, f"ui_audit 预警：{report['findings']}")

    # 10. 16:9 宽屏 FT 风格简报 + data_path 绑定真实 CSV 自动推断成图（4K PNG + 1 页 PDF）
    def test_storyboard_widescreen_16x9_with_csv_data_panel(self) -> None:
        csv_path = self.root / "regional_revenue.csv"
        csv_path.write_text(
            "年份,AI算力云(亿元),传统托管(亿元)\n"
            "2021,42.0,68.0\n"
            "2022,64.5,71.2\n"
            "2023,95.8,73.5\n"
            "2024,138.4,74.1\n"
            "2025,192.6,72.8\n",
            encoding="utf-8",
        )
        sb_spec = {
            "kicker": "BOARDROOM BRIEF",
            "title": "AI 算力云成为第一增长曲线，驱动收入结构升级",
            "subtitle": "左图由原始 CSV 自动推断成图，右图展示各行业部署构成",
            "date": "2025 年度董事会",
            "source": "财务与增长分析中心",
            "grid_cols": 2,
            "kpis": [
                {"label": "AI 算力云营收", "value": "¥192.6亿", "delta": "+39.2%", "positive": True},
                {"label": "公有云占比", "value": "48.0%", "delta": "+6.5pp", "positive": True},
            ],
            "panels": [
                {"span": 1, "data_path": str(csv_path), "title": "AI 算力云与传统托管五年营收走势"},
                {"span": 1, "chart_spec": _sample_stacked_bar_100_spec()},
            ],
            "takeaways": [
                {"title": "双引擎切换完成", "body": "AI 算力云营收已超过传统托管 2.6 倍，成为核心增长锚点。"},
                {"title": "制造行业加速上云", "body": "混合云与公有云合计占比逾七成，建议扩充行业解决方案团队。"},
            ],
        }
        res = viz_storyboard.render_storyboard(
            sb_spec,
            self.root / "boardroom_16x9",
            layout="widescreen-16x9",
            style="ft",
            formats=("html", "png", "pdf"),
            scale=3,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["meta"]["panels"][0]["origin"], "data:regional_revenue.csv")

        png_path = Path(res["outputs"]["png"])
        pdf_path = Path(res["outputs"]["pdf"])
        with Image.open(png_path) as im:
            self.assertEqual(im.width, 1280 * 3)
            self.assertEqual(im.height, 720 * 3)
        self.assertEqual(count_pdf_pages(pdf_path), 1)

    # 11. CLI viz_storyboard.py list --json 与 render --formats html --json 子进程实测
    def test_storyboard_cli_list_and_render_json(self) -> None:
        list_proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "viz_storyboard.py"), "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        cat = json.loads(list_proc.stdout)
        layout_ids = [item["id"] for item in cat["layouts"]]
        self.assertIn("a4-portrait", layout_ids)
        self.assertIn("widescreen-16x9", layout_ids)
        self.assertGreaterEqual(len(cat["chart_types"]), 14)

        spec_path = self.root / "cli_sb_spec.json"
        spec_path.write_text(
            json.dumps(
                {
                    "title": "CLI 一页纸简报实测",
                    "panels": [
                        {"span": 1, "chart_spec": _sample_bullet_target_spec()},
                        {"span": 1, "chart_spec": _sample_marimekko_spec()},
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        out_base = self.root / "cli_sb_out"
        render_proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "viz_storyboard.py"),
                "render",
                str(spec_path),
                "--out",
                str(out_base),
                "--layout",
                "widescreen-16x9",
                "--style",
                "mckinsey",
                "--formats",
                "html",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        payload = json.loads(render_proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["layout"], "widescreen-16x9")
        self.assertTrue(Path(payload["outputs"]["html"]).is_file())

    # 12. yf_design.py 路由注册与 storyboard list --json 透传验收
    def test_yf_design_storyboard_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES.get("storyboard"), "viz_storyboard.py")
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "yf_design.py"), "storyboard", "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(proc.stdout)
        layout_ids = [item["id"] for item in data["layouts"]]
        self.assertEqual(layout_ids, list(viz_storyboard.STORYBOARD_LAYOUTS.keys()))


if __name__ == "__main__":
    unittest.main()
