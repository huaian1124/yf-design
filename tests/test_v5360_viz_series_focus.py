"""yf-design v5.36.0 W4 验收测试：7 类多系列商业图表 data-series 交互聚焦贯通与字段别名容错。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ui_audit
import viz_editorial


class V5360VizSeriesFocusTests(unittest.TestCase):
    """验证 7 类多系列商图在 SVG 本体标注 data-series、通过 ui_audit 0/0，且兼容 x_labels 别名。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="yf-v5360-viz-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _assert_chart_focus_and_audit(
        self,
        name: str,
        spec: dict,
        expected_series: list[str],
    ) -> str:
        out_base = self.root / name
        res = viz_editorial.render_editorial_chart(
            spec,
            out_base,
            style="ft",
            formats=("svg", "html"),
        )
        svg_path = Path(res["outputs"]["svg"])
        html_path = Path(res["outputs"]["html"])
        self.assertTrue(svg_path.is_file(), f"{name} 缺少 SVG 输出")
        self.assertTrue(html_path.is_file(), f"{name} 缺少 HTML 输出")

        # 严格检查独立 SVG 文件本体（绝不只匹配 HTML 中的 JS 字符串）
        svg_text = svg_path.read_text(encoding="utf-8")
        self.assertIn("<svg", svg_text)
        for ser in expected_series:
            self.assertIn(
                f'data-series="{ser}"',
                svg_text,
                f"{name} SVG 缺少 data-series=\"{ser}\"",
            )

        # 交互 HTML 必须通过 ui_audit 0 Error / 0 Warning
        audit = ui_audit.audit_paths([html_path])
        self.assertEqual(
            audit["error_count"],
            0,
            f"{name} HTML ui_audit errors: {audit.get('findings')}",
        )
        self.assertEqual(
            audit["warning_count"],
            0,
            f"{name} HTML ui_audit warnings: {audit.get('findings')}",
        )
        return svg_text

    def test_all_seven_multi_series_charts_emit_data_series_and_pass_audit(self) -> None:
        cases = [
            (
                "bump",
                {
                    "type": "bump",
                    "title": "云厂商份额排名演变",
                    "periods": ["2022", "2023", "2024", "2025"],
                    "series": [
                        {"name": "云启", "ranks": [3, 2, 1, 1], "highlight": True},
                        {"name": "星海", "ranks": [1, 1, 2, 2]},
                        {"name": "蓝鲸", "ranks": [2, 3, 3, 3]},
                    ],
                },
                ["云启", "星海", "蓝鲸"],
            ),
            (
                "slope_story",
                {
                    "type": "slope_story",
                    "title": "留存率年度跃升",
                    "left_period": "2024",
                    "right_period": "2025",
                    "unit": "%",
                    "items": [
                        {"label": "品牌甲", "left": 52.0, "right": 68.5, "highlight": True},
                        {"label": "品牌乙", "left": 48.0, "right": 54.0},
                        {"label": "品牌丙", "left": 41.0, "right": 44.5},
                    ],
                },
                ["品牌甲", "品牌乙", "品牌丙"],
            ),
            (
                "small_multiples",
                {
                    "type": "small_multiples",
                    "title": "四大区域活跃度走势",
                    "x": ["Q1", "Q2", "Q3", "Q4"],
                    "unit": "%",
                    "series": [
                        {"name": "华东", "values": [61, 64, 68, 72], "highlight": True},
                        {"name": "华南", "values": [55, 57, 60, 63]},
                        {"name": "华北", "values": [49, 50, 52, 54]},
                        {"name": "西南", "values": [42, 46, 51, 56]},
                    ],
                },
                ["华东", "华南", "华北", "西南"],
            ),
            (
                "marimekko",
                {
                    "type": "marimekko",
                    "title": "区域营收与渠道结构",
                    "size_unit": "亿元",
                    "columns": [
                        {
                            "label": "华东",
                            "total": 120,
                            "segments": [
                                {"name": "直销", "value": 72},
                                {"name": "渠道", "value": 48},
                            ],
                        },
                        {
                            "label": "华南",
                            "total": 80,
                            "segments": [
                                {"name": "直销", "value": 32},
                                {"name": "渠道", "value": 48},
                            ],
                        },
                    ],
                },
                ["直销", "渠道"],
            ),
            (
                "fan_forecast",
                {
                    "type": "fan_forecast",
                    "title": "营收预测与置信区间",
                    "x": ["Q1", "Q2", "Q3", "Q4", "Q1+"],
                    "unit": "亿元",
                    "actual": [10.0, 12.0, 13.5, None, None],
                    "forecast": [None, None, 13.5, 15.2, 17.0],
                    "bands": [
                        {"label": "90%", "low": [None, None, 13.5, 13.0, 14.0], "high": [None, None, 13.5, 17.4, 20.2]},
                        {"label": "50%", "low": [None, None, 13.5, 14.2, 15.6], "high": [None, None, 13.5, 16.2, 18.4]},
                    ],
                },
                ["历史实测", "基准预测", "90%", "50%"],
            ),
            (
                "stacked_bar_100",
                {
                    "type": "stacked_bar_100",
                    "title": "终端占比构成",
                    "categories": ["2023", "2024", "2025"],
                    "series": [
                        {"name": "移动端", "values": [55, 62, 68]},
                        {"name": "桌面端", "values": [35, 28, 22]},
                        {"name": "平板端", "values": [10, 10, 10]},
                    ],
                },
                ["移动端", "桌面端", "平板端"],
            ),
            (
                "ridgeline",
                {
                    "type": "ridgeline",
                    "title": "不同队列响应耗时分布",
                    "unit": "ms",
                    "groups": [
                        {"name": "标准版", "values": [120, 135, 142, 155, 168, 175]},
                        {"name": "专业版", "values": [80, 92, 98, 104, 115, 120], "highlight": True},
                        {"name": "旗舰版", "values": [55, 60, 65, 68, 72, 79]},
                    ],
                },
                ["标准版", "专业版", "旗舰版"],
            ),
        ]
        for name, spec, expected in cases:
            with self.subTest(chart=name):
                self._assert_chart_focus_and_audit(name, spec, expected)

    def test_x_labels_alias_compatibility(self) -> None:
        story_spec = {
            "type": "story_line",
            "title": "x_labels 别名兼容测试",
            "x_labels": ["1月", "2月", "3月"],
            "unit": "万",
            "series": [
                {"name": "核心线", "values": [12, 18, 25], "highlight": True},
                {"name": "对照线", "values": [10, 14, 19]},
            ],
        }
        story_svg = viz_editorial.render_editorial_svg(story_spec, style="ft")["svg"]
        self.assertIn('data-series="核心线"', story_svg)
        self.assertIn("3月", story_svg)

        bump_spec = {
            "type": "bump",
            "title": "bump x_labels 别名兼容测试",
            "x_labels": ["2023", "2024", "2025"],
            "series": [
                {"name": "甲", "ranks": [2, 1, 1], "highlight": True},
                {"name": "乙", "ranks": [1, 2, 2]},
            ],
        }
        bump_svg = viz_editorial.render_editorial_svg(bump_spec, style="ft")["svg"]
        self.assertIn('data-series="甲"', bump_svg)
        self.assertIn("2025", bump_svg)

        fan_spec = {
            "type": "fan_forecast",
            "title": "fan_forecast x_labels 别名兼容测试",
            "x_labels": ["Q1", "Q2", "Q3"],
            "actual": [10, 12, None],
            "forecast": [None, 12, 15],
        }
        fan_svg = viz_editorial.render_editorial_svg(fan_spec, style="ft")["svg"]
        self.assertIn('data-series="历史实测"', fan_svg)
        self.assertIn('data-series="基准预测"', fan_svg)


if __name__ == "__main__":
    unittest.main()
