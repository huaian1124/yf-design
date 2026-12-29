"""yf-design v5.35.0 W1 (B1 + C1) 商业图表架构减脂与交互动效回归测试。"""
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


class TestVizEditorialV5350(unittest.TestCase):
    """覆盖 B1 子包拆分门面契约与 C1 交互动效/聚焦/离线工具栏。"""

    def _sample_spec(self) -> dict:
        return {
            "type": "story_line",
            "title": "营收增速在三季度回升",
            "subtitle": "2024 Q1–2025 Q2 同比增速（%）",
            "source": "内部测试数据",
            "unit": "%",
            "x": ["24Q1", "24Q2", "24Q3", "24Q4", "25Q1", "25Q2"],
            "series": [
                {"name": "核心业务", "values": [8.2, 7.6, 9.4, 11.1, 12.0, 13.4], "highlight": True},
                {"name": "创新业务", "values": [4.1, 5.0, 6.2, 7.5, 8.8, 9.6]},
            ],
        }

    def test_facade_line_count_and_subpackage_files(self) -> None:
        facade = SCRIPTS_DIR / "viz_editorial.py"
        lines = facade.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 450, f"viz_editorial.py 超出 450 行上限：{len(lines)}")

        pkg_dir = SCRIPTS_DIR / "_viz_editorial"
        for name in ("__init__.py", "tokens.py", "charts_core.py", "charts_advanced.py", "interactive.py"):
            self.assertTrue((pkg_dir / name).is_file(), f"缺少子包文件：{name}")

    def test_public_and_private_reexports(self) -> None:
        self.assertEqual(viz_editorial.CHART_TYPES, viz_editorial.EDITORIAL_CHART_TYPES)
        self.assertIs(viz_editorial.build_editorial_chart, viz_editorial.render_editorial_chart)
        self.assertEqual(len(viz_editorial.EDITORIAL_CHART_TYPES), 18)
        self.assertEqual(len(viz_editorial._CHINA_HEX_TILES), 34)
        self.assertEqual(len(viz_editorial._WORLD_HEX_TILES), 24)

        for ct in viz_editorial.EDITORIAL_CHART_TYPES:
            self.assertTrue(callable(getattr(viz_editorial, f"_draw_{ct}")))

        for sym in (
            "resolve_editorial_tokens",
            "solve_label_collisions",
            "render_editorial_svg",
            "render_editorial_chart",
            "build_editorial_chart",
            "list_catalog",
            "main",
            "_build_interactive_html",
            "_build_export_canvas_html",
        ):
            self.assertTrue(callable(getattr(viz_editorial, sym)))

    def test_interactive_animation_focus_and_toolbar(self) -> None:
        spec = self._sample_spec()
        with tempfile.TemporaryDirectory() as tmp:
            out_anim = Path(tmp) / "chart_anim"
            res_anim = viz_editorial.render_editorial_chart(
                spec,
                out_anim,
                style="ft",
                theme_mode="light",
                formats=("svg", "html"),
                animate=True,
            )
            svg_anim = Path(res_anim["outputs"]["svg"]).read_text(encoding="utf-8")
            html_anim = Path(res_anim["outputs"]["html"]).read_text(encoding="utf-8")
            self.assertIn('data-series="核心业务"', svg_anim)
            self.assertIn('data-series="创新业务"', svg_anim)
            self.assertIn("ed-animate", html_anim)
            self.assertIn("@media (prefers-reduced-motion: reduce)", html_anim)
            self.assertIn("data-series", html_anim)
            self.assertIn("Escape", html_anim)
            self.assertIn("Enter", html_anim)
            self.assertIn("data-tip", html_anim)
            self.assertIn("重置聚焦", html_anim)
            self.assertIn("下载 SVG", html_anim)
            self.assertIn("复制摘要", html_anim)

            out_static = Path(tmp) / "chart_static"
            res_static = viz_editorial.render_editorial_chart(
                spec,
                out_static,
                style="ft",
                theme_mode="light",
                formats=("html",),
                animate=False,
            )
            html_static = Path(res_static["outputs"]["html"]).read_text(encoding="utf-8")
            self.assertNotIn("chart-frame ed-animate", html_static)
            self.assertNotIn("ed-mark-in", html_static)
            self.assertIn("重置聚焦", html_static)

    def test_ui_audit_light_and_dark_clean(self) -> None:
        spec = self._sample_spec()
        with tempfile.TemporaryDirectory() as tmp:
            for style, mode in (("ft", "light"), ("editorial", "dark")):
                out = Path(tmp) / f"audit_{style}_{mode}"
                res = viz_editorial.render_editorial_chart(
                    spec,
                    out,
                    style=style,
                    theme_mode=mode,
                    formats=("html",),
                    animate=True,
                )
                issues = ui_audit.audit_file(Path(res["outputs"]["html"]))
                errs_or_warns = [i for i in issues if i.get("severity") in ("error", "warning")]
                self.assertEqual(errs_or_warns, [], f"{style}/{mode} 存在审计问题：{errs_or_warns}")


if __name__ == "__main__":
    unittest.main()
