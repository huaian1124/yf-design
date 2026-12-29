"""yf-design v5.25.0 验收测试：设计令牌漂移审计（token-drift）+ Storybook-lite 离线交互式组件演练场（playground）。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import open_browser
import ui_audit
import ui_kit


class V5250TokenDriftPlaygroundTests(unittest.TestCase):
    def test_01_token_drift_detects_hardcoded_and_tailwind_leaks(self) -> None:
        """测试 1：准确排除 :root 令牌定义，检出硬编码 HEX 与 Tailwind 默认蓝 #3B82F6，并给出 ΔE76 最近令牌建议。"""
        sample_css = """
:root {
  --bg: #F6F2EA;
  --fg: #1D1916;
  --accent: #B84A27;
}
[data-theme="dark"] {
  --bg: #151311;
  --fg: #F3EFE7;
}
.card {
  background: var(--bg);
  color: var(--fg);
  border: 1px solid #B64926;
  padding: 16px;
}
.legacy-btn {
  background: #3B82F6;
  color: var(--bg);
  font-size: 14px;
}
"""
        with tempfile.TemporaryDirectory() as td:
            src_dir = Path(td) / "src"
            src_dir.mkdir()
            (src_dir / "app.css").write_text(sample_css, encoding="utf-8")

            res = ui_audit.audit_token_drift([src_dir], palette_name="warm-editorial")
            self.assertTrue(res["ok"])
            self.assertEqual(res["files_scanned"], 1)
            self.assertEqual(res["token_usages"], 3)
            # :root 与 [data-theme="dark"] 中的定义均被排除，仅检出 #B64926 与 #3B82F6
            self.assertEqual(len(res["color_drifts"]), 2)
            self.assertEqual(res["tailwind_leaks"], 1)
            self.assertAlmostEqual(res["token_coverage_pct"], 60.0, places=2)
            self.assertGreaterEqual(len(res["spacing_type_drifts"]), 2)

            tw_items = [d for d in res["color_drifts"] if d["is_tailwind_default"]]
            self.assertEqual(len(tw_items), 1)
            self.assertEqual(tw_items[0]["hex"], "#3B82F6")

            near_accent = [d for d in res["color_drifts"] if d["hex"] == "#B64926"][0]
            self.assertTrue(near_accent["suggested_replacement"].startswith("var(--"))
            self.assertLess(near_accent["delta_e"], 5.0)

    def test_02_token_drift_dtcg_breaking_change_diff(self) -> None:
        """测试 2：比对新旧 W3C DTCG 令牌，检出 added/removed/changed 并在 fail_on_breaking=True 时置 ok=False。"""
        old_dtcg = {
            "color": {
                "semantic": {
                    "light": {
                        "bg": {"$type": "color", "$value": "#F6F2EA"},
                        "accent": {"$type": "color", "$value": "#B84A27"},
                        "deprecated": {"$type": "color", "$value": "#6B5E54"},
                    }
                }
            }
        }
        new_dtcg = {
            "color": {
                "semantic": {
                    "light": {
                        "bg": {"$type": "color", "$value": "#F6F2EA"},
                        "accent": {"$type": "color", "$value": "#A43D1E"},
                        "surface": {"$type": "color", "$value": "#FFFFFF"},
                    }
                }
            }
        }
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            old_p = td_p / "old.tokens.json"
            new_p = td_p / "new.tokens.json"
            css_p = td_p / "clean.css"
            old_p.write_text(json.dumps(old_dtcg), encoding="utf-8")
            new_p.write_text(json.dumps(new_dtcg), encoding="utf-8")
            css_p.write_text(".box { color: var(--accent); background: var(--bg); }\n", encoding="utf-8")

            res = ui_audit.audit_token_drift(
                [css_p],
                tokens_path=new_p,
                prev_tokens_path=old_p,
                fail_on_breaking=True,
            )
            diff = res["token_diff"]
            self.assertIn("color.semantic.light.surface", diff["added"])
            self.assertIn("color.semantic.light.deprecated", diff["removed"])
            self.assertEqual(len(diff["changed"]), 1)
            self.assertEqual(diff["changed"][0]["path"], "color.semantic.light.accent")
            self.assertEqual(diff["breaking_count"], 1)
            self.assertTrue(diff["has_breaking"])
            self.assertFalse(res["ok"])

    def test_03_token_drift_html_dual_mode_focus_ui_audit(self) -> None:
        """测试 3：token_drift_report.html 通过静态 + 真浏览器浅/深双模式 + check_focus=True（0E/0W + 320px 零溢出）。"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src_css = td_p / "sample.css"
            src_css.write_text(
                ".btn { background: #3B82F6; color: #FFFFFF; padding: 12px; }\n"
                ".card { background: var(--surface); color: var(--fg); }\n",
                encoding="utf-8",
            )
            out_dir = td_p / "report_out"
            res = ui_audit.audit_token_drift([src_css], palette_name="warm-editorial", out_dir=out_dir)
            html_path = Path(res["files"]["html_report"])
            self.assertTrue(html_path.is_file())
            self.assertTrue(Path(res["files"]["json_report"]).is_file())

            static_res = ui_audit.audit_paths([html_path])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(
                html_path,
                out_dir=td_p / "audit_out",
                check_dark=True,
                check_focus=True,
            )
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertEqual(render_res["metrics"].get("overflow_320_px", 0), 0)

    def test_04_playground_outputs_and_manifest(self) -> None:
        """测试 4：build_component_playground（含 seed 模式）产出 playground.html 与 manifest，覆盖 6 组件且无占位词。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "pg_out"
            res = ui_kit.build_component_playground(
                out_dir,
                brand_name="清禾演练场",
                seed="#2B5B4E",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["seed"], "#2B5B4E")
            self.assertEqual(res["components"], ["button", "badge", "card", "input", "alert", "tabs"])

            html_path = Path(res["files"]["playground_html"])
            manifest_path = Path(res["files"]["manifest"])
            self.assertTrue(html_path.is_file())
            self.assertTrue(manifest_path.is_file())

            html_text = html_path.read_text(encoding="utf-8")
            lower_text = html_text.lower()
            for forbidden in ("todo", "lorem ipsum"):
                self.assertNotIn(forbidden, lower_text)
            self.assertNotIn("DEMO", html_text)

    def test_05_playground_dual_mode_focus_ui_audit(self) -> None:
        """测试 5：playground.html 通过静态 + 真浏览器浅/深双模式 + check_focus=True（0E/0W + 320px 零溢出）。"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out_dir = td_p / "pg_audit"
            res = ui_kit.build_component_playground(out_dir, palette_name="warm-editorial", brand_name="yf-design")
            html_path = Path(res["files"]["playground_html"])

            static_res = ui_audit.audit_paths([html_path])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(
                html_path,
                out_dir=td_p / "render_audit",
                check_dark=True,
                check_focus=True,
            )
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertEqual(render_res["metrics"].get("overflow_320_px", 0), 0)

    def test_06_playground_interactive_controls_and_codegen(self) -> None:
        """测试 6：Playwright 真浏览器交互验证组件切换、Variant/Size/文案/Vue 3 SFC/RTL 与实时对比度更新。"""
        with tempfile.TemporaryDirectory() as td:
            res = ui_kit.build_component_playground(Path(td) / "pg", palette_name="celadon-craft")
            html_path = Path(res["files"]["playground_html"])

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900}, offline=True)
                try:
                    page.goto(html_path.resolve().as_uri(), wait_until="load")

                    # 切换组件至 alert
                    page.locator("button[data-component='alert']").click()
                    self.assertEqual(
                        page.locator("button[data-component='alert']").get_attribute("aria-current"),
                        "true",
                    )
                    self.assertEqual(page.locator("#pgLiveAlert").count(), 1)

                    # 修改 Variant=danger, Size=lg, 文案
                    page.select_option("#ctrlVariant", "danger")
                    page.select_option("#ctrlSize", "lg")
                    page.fill("#ctrlLabel", "核心令牌发生破坏性删除")

                    alert_cls = page.locator("#pgLiveAlert").get_attribute("class") or ""
                    self.assertIn("yfc-v-danger", alert_cls)
                    self.assertIn("yfc-sz-lg", alert_cls)
                    self.assertIn("核心令牌发生破坏性删除", page.locator("#pgLiveAlert").inner_text())

                    # 切换 Vue 3 SFC 与 RTL
                    page.locator("button[data-fw-btn='vue']").click()
                    page.locator("button[data-dir-btn='rtl']").click()
                    self.assertEqual(page.locator("#pgStageFrame").get_attribute("dir"), "rtl")

                    code_text = page.locator("#pgCodeOutput").inner_text()
                    self.assertIn("<template>", code_text)
                    self.assertIn('variant="danger"', code_text)
                    self.assertIn('size="lg"', code_text)
                    self.assertIn('dir="rtl"', code_text)
                    self.assertIn("核心令牌发生破坏性删除", code_text)

                    # 实时对比度读数非空且格式合法
                    ratio_txt = page.locator("#pgWcagRatio").inner_text().strip()
                    lc_txt = page.locator("#pgApcaLc").inner_text().strip()
                    self.assertTrue(ratio_txt.endswith(":1"), ratio_txt)
                    self.assertTrue(lc_txt.startswith("Lc "), lc_txt)

                    # 再切换至 tabs 并点击第二个 tab
                    page.locator("button[data-component='tabs']").click()
                    page.locator("[data-tab-idx='1']").click()
                    self.assertEqual(page.locator("[data-tab-idx='1']").get_attribute("aria-selected"), "true")
                finally:
                    page.close()

    def test_07_playground_viewport_and_theme_switches(self) -> None:
        """测试 7：Playwright 验证 320px/768px/1280px 视口按钮与 dark/high-contrast 主题切换真实生效。"""
        with tempfile.TemporaryDirectory() as td:
            res = ui_kit.build_component_playground(Path(td) / "pg", palette_name="warm-editorial")
            html_path = Path(res["files"]["playground_html"])

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900}, offline=True)
                try:
                    page.goto(html_path.resolve().as_uri(), wait_until="load")

                    for vp in ("320", "768", "1280"):
                        page.locator(f"button[data-viewport-btn='{vp}']").click()
                        self.assertEqual(page.locator("#pgStageFrame").get_attribute("data-viewport"), vp)
                        self.assertIn(f"{vp}px", page.locator("#pgStageRuler").inner_text())

                    for theme_mode in ("dark", "high-contrast", "light"):
                        page.locator(f"button[data-theme-btn='{theme_mode}']").click()
                        root_theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
                        self.assertEqual(root_theme, theme_mode)
                finally:
                    page.close()

    def test_08_cli_ui_audit_token_drift_end_to_end(self) -> None:
        """测试 8：端到端调用 ui_audit.main(['token-drift', ..., '--fail-on-breaking', '--json']) 验证退出码与 JSON。"""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            old_p = td_p / "old.json"
            new_p = td_p / "new.json"
            css_p = td_p / "view.css"
            out_dir = td_p / "out"
            old_p.write_text(
                json.dumps({"color": {"brand": {"$type": "color", "$value": "#B84A27"}, "old": {"$type": "color", "$value": "#1D1916"}}}),
                encoding="utf-8",
            )
            new_p.write_text(
                json.dumps({"color": {"brand": {"$type": "color", "$value": "#B84A27"}}}),
                encoding="utf-8",
            )
            css_p.write_text(".hero { color: #3B82F6; background: var(--brand); }\n", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_audit.main([
                    "token-drift",
                    str(css_p),
                    "--tokens",
                    str(new_p),
                    "--prev-tokens",
                    str(old_p),
                    "--out-dir",
                    str(out_dir),
                    "--fail-on-breaking",
                    "--json",
                ])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["token_diff"]["breaking_count"], 1)
            self.assertTrue((out_dir / "token_drift_report.html").is_file())

    def test_09_cli_ui_kit_playground_end_to_end(self) -> None:
        """测试 9：端到端调用 ui_kit.main(['playground', '--out-dir', ..., '--json']) 验证退出码与产物。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "pg_cli"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_kit.main([
                    "playground",
                    "--out-dir",
                    str(out_dir),
                    "--seed",
                    "#234B8E",
                    "--brand",
                    "星屿组件台",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["seed"], "#234B8E")
            self.assertTrue((out_dir / "playground.html").is_file())
            self.assertTrue((out_dir / "playground_manifest.json").is_file())

    def test_10_existing_ui_audit_cli_backward_compat(self) -> None:
        """测试 10：回归确认 ui_audit.main([html_file, '--json']) 原有位置参数用法 100% 兼容。"""
        with tempfile.TemporaryDirectory() as td:
            pg = ui_kit.build_component_playground(Path(td) / "pg", palette_name="warm-editorial")
            html_file = pg["files"]["playground_html"]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_audit.main([html_file, "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["files_scanned"], 1)
            self.assertEqual(payload["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
