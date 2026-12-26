"""yf-design v5.3.0 M1 验收测试：FT / The Economist / McKinsey / Editorial 零 CDN 商业 SVG 图表引擎。"""
from __future__ import annotations

import json
from pathlib import Path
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
import yf_design


class V530EditorialChartsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. FT 风格多系列带事件注释的 story_line 四件套导出验收
    def test_story_line_four_artifacts_and_annotations(self) -> None:
        spec = {
            "type": "story_line",
            "kicker": "宏观观察",
            "title": "亚太主要经济体研发投入占 GDP 比重持续领跑",
            "subtitle": "2019—2025 年重点区域研发强度变化，**中国大陆**与**韩国**保持上行趋势",
            "source": "国家统计局与 OECD 公开统计年鉴",
            "unit": "%",
            "x": ["2019", "2020", "2021", "2022", "2023", "2024", "2025"],
            "series": [
                {"name": "中国大陆", "values": [2.23, 2.40, 2.44, 2.55, 2.64, 2.71, 2.79], "highlight": True},
                {"name": "欧盟均值", "values": [2.20, 2.31, 2.27, 2.24, 2.26, 2.29, 2.32]},
                {"name": "日本", "values": [3.22, 3.27, 3.30, 3.41, 3.44, 3.46, 3.49]},
            ],
            "annotations": [{"x": "2022", "label": "十四五攻坚节点"}],
        }
        out_base = self.root / "ft_story_line"
        res = viz_editorial.render_editorial_chart(
            spec,
            out_base,
            style="ft",
            width=920,
            scale=3,
            formats=("svg", "png", "pdf", "html"),
        )
        self.assertTrue(res["ok"])
        for fmt in ("svg", "png", "pdf", "html"):
            p = Path(res["outputs"][fmt])
            self.assertTrue(p.is_file(), f"缺少产物 {fmt}")
            self.assertGreater(p.stat().st_size, 200)

        svg_text = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
        self.assertIn("<linearGradient", svg_text)
        self.assertIn("十四五攻坚节点", svg_text)
        self.assertIn("#FFF1E5", svg_text)

        with Image.open(res["outputs"]["png"]) as im:
            self.assertEqual(im.width, 920 * 3)
            self.assertEqual(im.height, res["height"] * 3)

        self.assertEqual(count_pdf_pages(Path(res["outputs"]["pdf"])), 1)

    # 2. Economist 风格 bar_ranked（含参考基准线）与 lollipop 验收
    def test_bar_ranked_and_lollipop_economist_style(self) -> None:
        bar_spec = {
            "type": "bar_ranked",
            "title": "各业务线年度净留存率对比",
            "subtitle": "企业云服务显著高于行业 110% 标杆线",
            "source": "内部经营分析部",
            "unit": "%",
            "labels": ["企业云服务", "数据中台", "安全合规", "基础存储", "传统运维"],
            "values": [128.4, 117.2, 112.6, 104.5, 96.8],
            "reference_line": {"value": 110.0, "label": "行业标杆 110%"},
        }
        bar_res = viz_editorial.render_editorial_chart(
            bar_spec,
            self.root / "econ_bar",
            style="economist",
            formats=("svg", "png"),
            scale=2,
        )
        bar_svg = Path(bar_res["outputs"]["svg"]).read_text(encoding="utf-8")
        self.assertIn("#E3120B", bar_svg)
        self.assertIn("行业标杆 110%", bar_svg)
        self.assertTrue(Path(bar_res["outputs"]["png"]).is_file())

        lol_spec = {
            "type": "lollipop",
            "title": "核心城市新能源汽车渗透率",
            "subtitle": "一线及新一线城市率先突破 50%",
            "unit": "%",
            "labels": ["深圳", "上海", "杭州", "成都", "武汉"],
            "values": [64.2, 57.8, 53.1, 46.9, 42.5],
        }
        lol_res = viz_editorial.render_editorial_chart(
            lol_spec,
            self.root / "econ_lollipop",
            style="economist",
            formats=("svg", "png"),
            scale=2,
        )
        lol_svg = Path(lol_res["outputs"]["svg"]).read_text(encoding="utf-8")
        self.assertIn("#E3120B", lol_svg)
        self.assertIn("<circle", lol_svg)
        self.assertTrue(Path(lol_res["outputs"]["png"]).is_file())

    # 3. McKinsey 风格 waterfall（起始、正增量、负减量、终值柱与连接虚线）
    def test_waterfall_mckinsey_positive_negative_bridges(self) -> None:
        spec = {
            "type": "waterfall",
            "title": "Q4 经营利润同比增长拆解（亿元）",
            "subtitle": "产品结构升级与规模效应抵消渠道促销让利",
            "source": "财务核算中心",
            "unit": "亿元",
            "steps": [
                {"label": "去年同期", "value": 120.0, "kind": "start"},
                {"label": "高端放量", "value": 28.6, "kind": "delta"},
                {"label": "供应链降本", "value": 11.4, "kind": "delta"},
                {"label": "渠道让利", "value": -9.8, "kind": "delta"},
                {"label": "研发增投", "value": -8.2, "kind": "delta"},
                {"label": "本期利润", "value": 142.0, "kind": "total"},
            ],
        }
        res = viz_editorial.render_editorial_svg(spec, style="mckinsey")
        svg = res["svg"]
        self.assertIn("#0B3954", svg)
        self.assertIn('stroke-dasharray="3 3"', svg)
        self.assertIn("+28.6", svg)
        self.assertIn("\u22129.8", svg)
        self.assertIn("142", svg)

    # 4. dumbbell_delta 与 slope_story 极近数值避碰验证
    def test_dumbbell_delta_and_slope_story_collision_avoidance(self) -> None:
        db_spec = {
            "type": "dumbbell_delta",
            "title": "改版前后各流程转化率对比",
            "before_label": "改版前",
            "after_label": "改版后",
            "unit": "%",
            "items": [
                {"label": "首页触达", "before": 42.1, "after": 42.4},
                {"label": "商详加购", "before": 18.5, "after": 29.3},
                {"label": "结算提交", "before": 61.0, "after": 54.2},
            ],
        }
        db_res = viz_editorial.render_editorial_svg(db_spec, style="ft")
        self.assertIn("Δ 变化", db_res["svg"])
        self.assertIn("+10.8pp", db_res["svg"])
        self.assertIn("\u22126.8pp", db_res["svg"])
        self.assertIn("61.0%", db_res["svg"])

        sl_spec = {
            "type": "slope_story",
            "title": "头部品牌市场份额两年斜率对比",
            "left_period": "2023",
            "right_period": "2025",
            "unit": "%",
            "items": [
                {"label": "品牌甲", "left": 21.0, "right": 26.8, "highlight": True},
                {"label": "品牌乙", "left": 20.8, "right": 26.6},
                {"label": "品牌丙", "left": 20.6, "right": 19.4},
                {"label": "品牌丁", "left": 14.2, "right": 14.5},
            ],
        }
        sl_res = viz_editorial.render_editorial_svg(sl_spec, style="mckinsey")
        self.assertIn("品牌甲", sl_res["svg"])
        self.assertIn("2025", sl_res["svg"])

    # 5. 4 实体 × 5 周期 bump 排名变迁图（三次贝塞尔曲线 + 排名徽章）
    def test_bump_chart_multi_period_ranks(self) -> None:
        spec = {
            "type": "bump",
            "title": "全球云厂商亚太区营收排名演变",
            "periods": ["2021", "2022", "2023", "2024", "2025"],
            "series": [
                {"name": "星河云", "ranks": [3, 2, 2, 1, 1], "highlight": True},
                {"name": "北极云", "ranks": [1, 1, 1, 2, 2]},
                {"name": "沧海云", "ranks": [2, 3, 3, 3, 4]},
                {"name": "晨光云", "ranks": [4, 4, 4, 4, 3]},
            ],
        }
        res = viz_editorial.render_editorial_svg(spec, style="economist")
        svg = res["svg"]
        self.assertIn(" C ", svg)
        self.assertIn("星河云", svg)
        self.assertGreaterEqual(svg.count("<circle"), 20)

    # 6. editorial 风格深色模式 4 卡 kpi_sparkgrid 验收
    def test_kpi_sparkgrid_editorial_dark_mode(self) -> None:
        spec = {
            "type": "kpi_sparkgrid",
            "title": "核心经营驾驶舱季度脉冲",
            "subtitle": "四大关键北极星指标近 6 期走势",
            "cols": 2,
            "cards": [
                {"title": "年度经常性收入", "value": "¥4.82亿", "delta": "+24.6%", "positive": True, "trend": [3.1, 3.4, 3.7, 4.1, 4.4, 4.82]},
                {"title": "毛利率", "value": "71.4%", "delta": "+3.2pp", "positive": True, "trend": [66.8, 67.5, 68.4, 69.2, 70.5, 71.4]},
                {"title": "获客成本回收期", "value": "11.2月", "delta": "−1.8月", "positive": True, "trend": [14.5, 13.8, 13.0, 12.4, 11.9, 11.2]},
                {"title": "季度客户流失率", "value": "2.4%", "delta": "+0.4pp", "positive": False, "trend": [1.8, 1.9, 2.0, 2.1, 2.2, 2.4]},
            ],
        }
        res = viz_editorial.render_editorial_chart(
            spec,
            self.root / "dark_kpi",
            style="editorial",
            palette_name="obsidian-brass",
            theme_mode="dark",
            formats=("svg", "png"),
            scale=2,
        )
        self.assertEqual(res["meta"]["theme_mode"], "dark")
        self.assertGreaterEqual(res["meta"]["contrast_ratio"], 7.0)
        self.assertTrue(Path(res["outputs"]["png"]).is_file())
        svg = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
        self.assertIn("<linearGradient", svg)

    # 7. 交互式 HTML 通过 ui_audit.audit_paths 0 Error / 0 Warning 且无外部 CDN
    def test_interactive_html_passes_ui_audit_static(self) -> None:
        spec = {
            "type": "bar_ranked",
            "title": "各区域季度营收达成率",
            "subtitle": "华东与华南大区超额完成年度阶段目标",
            "source": "经营分析平台",
            "unit": "%",
            "labels": ["华东大区", "华南大区", "华北大区", "西南大区"],
            "values": [116.5, 109.2, 102.4, 95.8],
        }
        res = viz_editorial.render_editorial_chart(
            spec,
            self.root / "audit_chart",
            style="editorial",
            palette_name="celadon-craft",
            theme_mode="light",
            formats=("html",),
        )
        html_path = Path(res["outputs"]["html"])
        html_text = html_path.read_text(encoding="utf-8")
        # 仅允许标准 SVG 命名空间 URI，严禁任何外部 CDN/网络资源链接
        cleaned_html = html_text.replace("http://www.w3.org/2000/svg", "")
        self.assertNotIn("http://", cleaned_html)
        self.assertNotIn("https://", cleaned_html)
        self.assertIn("data-tip", html_text)

        report = ui_audit.audit_paths([html_path])
        self.assertEqual(report["error_count"], 0, f"ui_audit 错误：{report['findings']}")
        self.assertEqual(report["warning_count"], 0, f"ui_audit 预警：{report['findings']}")

    # 8. 垂直标签防碰撞求解器单元测试
    def test_label_collision_solver_maintains_min_gap(self) -> None:
        raw = [100.0, 101.0, 101.5, 102.0, 105.0, 298.0, 299.0]
        solved = viz_editorial.solve_label_collisions(raw, min_gap=22.0, y_min=20.0, y_max=300.0)
        self.assertEqual(len(solved), len(raw))
        for y in solved:
            self.assertGreaterEqual(y, 20.0 - 1e-6)
            self.assertLessEqual(y, 300.0 + 1e-6)
        ordered = sorted(solved)
        for a, b in zip(ordered, ordered[1:]):
            self.assertGreaterEqual(b - a, 22.0 - 1e-3)

    # 9. CLI list --json 与 render --formats svg,html --json 子进程实测
    def test_viz_editorial_cli_list_and_render_json(self) -> None:
        list_proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "viz_editorial.py"), "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        cat = json.loads(list_proc.stdout)
        self.assertGreaterEqual(len(cat["chart_types"]), 8)
        self.assertEqual(len(cat["styles"]), 4)

        spec_path = self.root / "cli_spec.json"
        spec_path.write_text(
            json.dumps(
                {
                    "type": "lollipop",
                    "title": "研发团队交付周期对比（天）",
                    "unit": "天",
                    "labels": ["核心引擎组", "平台架构组", "数据智能组"],
                    "values": [4.2, 5.8, 7.1],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        out_base = self.root / "cli_out"
        render_proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "viz_editorial.py"),
                "render",
                str(spec_path),
                "--out",
                str(out_base),
                "--style",
                "mckinsey",
                "--formats",
                "svg,html",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        payload = json.loads(render_proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(Path(payload["outputs"]["svg"]).is_file())
        self.assertTrue(Path(payload["outputs"]["html"]).is_file())

    # 10. yf_design.py 路由注册与透明透传验收
    def test_yf_design_editorial_chart_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES.get("editorial-chart"), "viz_editorial.py")
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "yf_design.py"), "editorial-chart", "list", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(proc.stdout)
        ids = [item["id"] for item in data["chart_types"]]
        self.assertEqual(tuple(ids), viz_editorial.EDITORIAL_CHART_TYPES)


if __name__ == "__main__":
    unittest.main()
