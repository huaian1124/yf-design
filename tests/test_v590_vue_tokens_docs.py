"""yf-design v5.9.0 M2 验收测试：Style Dictionary 多端令牌 + Vue 3 无障碍组件库 + 离线交互式 Design System 文档站。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import palette
import ui_audit
import ui_kit


class V590VueTokensDocsTests(unittest.TestCase):
    def test_01_export_design_tokens_default_backward_compatible(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "default_tokens"
            res = ui_kit.export_design_tokens(out_dir, palette_name="warm-editorial")
            self.assertTrue(res["ok"])
            self.assertEqual(
                set(res["files"].keys()),
                {"dtcg_json", "tokens_css", "tailwind_css", "design_system_html"},
            )
            self.assertFalse((out_dir / "tokens.scss").exists())
            self.assertFalse((out_dir / "figma-tokens.json").exists())
            self.assertFalse((out_dir / "DesignTokens.swift").exists())
            self.assertFalse((out_dir / "colors.xml").exists())

    def test_02_export_design_tokens_all_eight_files_and_formats_valid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "all_tokens"
            res = ui_kit.export_design_tokens(
                out_dir,
                palette_name="warm-editorial",
                brand_name="清禾设计系统",
                formats=("all",),
            )
            self.assertTrue(res["ok"])
            expected_keys = {
                "dtcg_json",
                "tokens_css",
                "tailwind_css",
                "design_system_html",
                "tokens_scss",
                "figma_tokens_json",
                "design_tokens_swift",
                "android_colors_xml",
            }
            self.assertEqual(set(res["files"].keys()), expected_keys)
            for key in expected_keys:
                p = Path(res["files"][key])
                self.assertTrue(p.is_file(), f"缺少多端令牌产出：{key} -> {p}")
                content = p.read_text(encoding="utf-8")
                self.assertEqual(
                    palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(content)),
                    [],
                    f"检测到 Tailwind 禁止色于 {p.name}",
                )

            # SCSS 校验
            scss_text = Path(res["files"]["tokens_scss"]).read_text(encoding="utf-8")
            self.assertIn("$yf-accent-500:", scss_text)
            self.assertIn("$yf-light: (", scss_text)
            self.assertIn("$yf-dark: (", scss_text)
            self.assertIn("@mixin yf-theme-vars($theme)", scss_text)

            # Figma Tokens Studio JSON 校验
            figma_data = json.loads(Path(res["files"]["figma_tokens_json"]).read_text(encoding="utf-8"))
            self.assertIn("global", figma_data)
            self.assertIn("light", figma_data)
            self.assertIn("dark", figma_data)
            self.assertIn("$themes", figma_data)
            self.assertEqual(figma_data["$metadata"]["tokenSetOrder"], ["global", "light", "dark"])
            self.assertEqual(figma_data["light"]["color"]["bg"]["$type"], "color")
            self.assertTrue(str(figma_data["light"]["color"]["bg"]["$value"]).startswith("#"))

            # SwiftUI 校验
            swift_text = Path(res["files"]["design_tokens_swift"]).read_text(encoding="utf-8")
            self.assertIn("import SwiftUI", swift_text)
            self.assertIn("public enum YfDesignTokens", swift_text)
            self.assertIn("public enum Colors", swift_text)
            self.assertIn("public enum Spacing", swift_text)
            self.assertIn("public enum Radius", swift_text)
            self.assertIn("public enum Typography", swift_text)
            self.assertIn("init(hex:", swift_text)

            # Android colors.xml 校验
            xml_text = Path(res["files"]["android_colors_xml"]).read_text(encoding="utf-8")
            root = ET.fromstring(xml_text)
            self.assertEqual(root.tag, "resources")
            names = {el.attrib.get("name") for el in root.findall("color")}
            for req in ("yf_light_bg", "yf_light_fg", "yf_dark_bg", "yf_dark_fg", "yf_accent_50", "yf_accent_500", "yf_accent_900"):
                self.assertIn(req, names)

            st = ui_audit.audit_paths([out_dir])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

    def test_03_export_design_tokens_subset_and_invalid_format(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "sub_tokens"
            res = ui_kit.export_design_tokens(out_dir, formats=["scss", "android"])
            self.assertIn("tokens_scss", res["files"])
            self.assertIn("android_colors_xml", res["files"])
            self.assertNotIn("figma_tokens_json", res["files"])
            self.assertNotIn("design_tokens_swift", res["files"])
            with self.assertRaises(ValueError):
                ui_kit.export_design_tokens(out_dir, formats=["unknown-platform"])

    def test_04_export_vue_kit_files_and_aria_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "vue_kit"
            res = ui_kit.export_vue_kit(out_dir, palette_name="warm-editorial", brand_name="清禾 Vue 组件库")
            self.assertTrue(res["ok"])

            expected_vue = (
                "YfButton.vue",
                "YfCard.vue",
                "YfInput.vue",
                "YfSwitch.vue",
                "YfBadge.vue",
                "YfTabs.vue",
                "YfDialog.vue",
                "YfDataTable.vue",
            )
            comp_dir = out_dir / "components"
            for fname in expected_vue:
                fpath = comp_dir / fname
                self.assertTrue(fpath.is_file(), f"缺少 Vue 组件：{fname}")
                txt = fpath.read_text(encoding="utf-8")
                self.assertIn('<script setup lang="ts">', txt, f"{fname} 缺少 <script setup lang=\"ts\">")

            index_txt = (comp_dir / "index.ts").read_text(encoding="utf-8")
            for comp_name in ("YfButton", "YfCard", "YfInput", "YfSwitch", "YfBadge", "YfTabs", "YfDialog", "YfDataTable"):
                self.assertIn(comp_name, index_txt)

            self.assertTrue((comp_dir / "components.css").is_file())
            self.assertTrue((out_dir / "vue-preview.html").is_file())

            input_txt = (comp_dir / "YfInput.vue").read_text(encoding="utf-8")
            switch_txt = (comp_dir / "YfSwitch.vue").read_text(encoding="utf-8")
            tabs_txt = (comp_dir / "YfTabs.vue").read_text(encoding="utf-8")
            dialog_txt = (comp_dir / "YfDialog.vue").read_text(encoding="utf-8")
            table_txt = (comp_dir / "YfDataTable.vue").read_text(encoding="utf-8")

            self.assertIn("defineModel", input_txt)
            self.assertIn("aria-invalid", input_txt)
            self.assertIn("aria-describedby", input_txt)
            self.assertIn('role="switch"', switch_txt)
            self.assertIn("aria-checked", switch_txt)
            self.assertIn('role="tablist"', tabs_txt)
            self.assertIn("ArrowRight", tabs_txt)
            self.assertIn("Home", tabs_txt)
            self.assertIn("End", tabs_txt)
            self.assertIn("<dialog", dialog_txt)
            self.assertIn("showModal", dialog_txt)
            self.assertIn("yf-table-wrap", table_txt)

    def test_05_vue_kit_passes_ui_audit_static_and_dual_mode_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "vue_audit"
            res = ui_kit.export_vue_kit(out_dir, palette_name="celadon-craft", brand_name="青瓷 Vue 套件")
            self.assertTrue(res["ok"])

            st = ui_audit.audit_paths([out_dir])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            preview = Path(res["files"]["vue_preview_html"])
            ren = ui_audit.audit_rendered_html(preview, out_dir=out_dir / "audit_vue", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            self.assertTrue(ren["metrics"].get("apca_body_ok"))
            self.assertTrue(ren["metrics"].get("dark_mode_responded"))
            self.assertTrue(ren["metrics"].get("reduced_motion_guarded"))

    def test_06_export_design_system_docs_content_and_real_apca_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "docs_site"
            res = ui_kit.export_design_system_docs(out_dir, palette_name="warm-editorial", brand_name="清禾设计系统")
            self.assertTrue(res["ok"])
            docs_html = Path(res["files"]["design_system_docs_html"])
            self.assertTrue(docs_html.is_file())
            self.assertTrue((out_dir / "tokens.scss").is_file())
            self.assertTrue((out_dir / "figma-tokens.json").is_file())
            self.assertTrue((out_dir / "DesignTokens.swift").is_file())
            self.assertTrue((out_dir / "colors.xml").is_file())

            text = docs_html.read_text(encoding="utf-8")
            self.assertIn("APCA Lc", text)
            self.assertIn("WCAG", text)
            self.assertIn("data-contrast", text)
            self.assertIn("prefers-reduced-motion: reduce", text)
            for platform_marker in ("tokens.css", "tokens.tailwind.css", "tokens.scss", "figma-tokens.json", "DesignTokens.swift", "colors.xml"):
                self.assertIn(platform_marker, text)
            self.assertIn("public enum YfDesignTokens", text)
            self.assertIn("$yf-light:", text)
            self.assertIn("yf_light_bg", text)
            self.assertEqual(palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(text)), [])

            # 验证矩阵数值与 palette 引擎实算一致
            self.assertGreaterEqual(len(res["contrast_matrix"]), 6)
            first_row = res["contrast_matrix"][0]
            real_apca = palette.check_apca_contrast(first_row["light"]["fg"], first_row["light"]["bg"])
            self.assertAlmostEqual(first_row["light"]["apca_lc"], real_apca["lc"], places=1)

    def test_07_design_system_docs_passes_static_and_rendered_dual_mode_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "docs_audit"
            res = ui_kit.export_design_system_docs(out_dir, palette_name="cobalt-press", brand_name="钴蓝出版系统")
            docs_html = Path(res["files"]["design_system_docs_html"])

            st = ui_audit.audit_paths([out_dir])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            ren = ui_audit.audit_rendered_html(docs_html, out_dir=out_dir / "audit_docs", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            self.assertTrue(ren["metrics"].get("apca_body_ok"))
            self.assertTrue(ren["metrics"].get("dark_mode_responded"))
            self.assertTrue(ren["metrics"].get("reduced_motion_guarded"))
            self.assertEqual(ren["metrics"]["narrow-320"]["overflowX"], 0)

    def test_08_design_system_docs_playwright_interactions_zero_console_errors(self) -> None:
        from _common import open_browser

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "docs_pw"
            res = ui_kit.export_design_system_docs(out_dir, palette_name="warm-editorial", brand_name="清禾设计系统")
            docs_html = Path(res["files"]["design_system_docs_html"])
            console_errors: list[str] = []

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 840}, offline=True, color_scheme="light")
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                try:
                    page.goto(docs_html.resolve().as_uri(), wait_until="load")

                    # 1. 点击深色切换按钮
                    page.click("#yfThemeToggle")
                    self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark")
                    self.assertEqual(page.get_attribute("#yfThemeToggle", "aria-pressed"), "true")

                    # 2. 点击高对比度切换按钮
                    page.click("#yfContrastToggle")
                    self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-contrast')"), "high")
                    self.assertEqual(page.get_attribute("#yfContrastToggle", "aria-pressed"), "true")

                    # 3. 切换多端代码 Tab 至 SwiftUI
                    page.click("#code-tab-swift")
                    self.assertEqual(page.get_attribute("#code-tab-swift", "aria-selected"), "true")
                    self.assertFalse(page.evaluate("document.getElementById('code-panel-swift').hidden"))
                    self.assertTrue(page.evaluate("document.getElementById('code-panel-css').hidden"))
                    self.assertEqual(page.text_content("#activeTokenFileLabel"), "DesignTokens.swift")

                    # 4. 点击一键复制并检查状态播报
                    page.click("#copyTokenCode")
                    self.assertIn("DesignTokens.swift", page.text_content("#codeCopyStatus") or "")

                    # 5. 打开原生 <dialog> 模态框并关闭
                    page.click("#openDocsDialog")
                    self.assertTrue(page.evaluate("document.getElementById('docsDemoDialog').open"))
                    page.click("#closeDocsDialog")
                    self.assertFalse(page.evaluate("document.getElementById('docsDemoDialog').open"))
                finally:
                    page.close()

            self.assertEqual(console_errors, [], f"Playwright 控制台报错：{console_errors}")

    def test_09_cli_tokens_formats_all_and_flags(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "tokens",
                    "--out-dir",
                    str(root / "tok_all"),
                    "--formats",
                    "all",
                    "--vue",
                    "--docs",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertTrue(Path(data["files"]["tokens_scss"]).is_file())
            self.assertTrue(Path(data["files"]["figma_tokens_json"]).is_file())
            self.assertTrue(Path(data["files"]["design_tokens_swift"]).is_file())
            self.assertTrue(Path(data["files"]["android_colors_xml"]).is_file())
            self.assertTrue(Path(data["files"]["vue_preview_html"]).is_file())
            self.assertTrue(Path(data["files"]["design_system_docs_html"]).is_file())

    def test_10_cli_vue_kit_and_docs_subcommands_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p_vue = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_kit.py"), "vue-kit", "--out-dir", str(root / "vk"), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p_vue.returncode, 0, p_vue.stderr)
            d_vue = json.loads(p_vue.stdout)
            self.assertTrue(d_vue["ok"])
            self.assertTrue(Path(d_vue["files"]["vue_preview_html"]).is_file())
            self.assertTrue(Path(d_vue["components"]["YfDialog.vue"]).is_file())

            p_docs = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_kit.py"), "docs", "--out-dir", str(root / "ds"), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p_docs.returncode, 0, p_docs.stderr)
            d_docs = json.loads(p_docs.stdout)
            self.assertTrue(d_docs["ok"])
            self.assertTrue(Path(d_docs["files"]["design_system_docs_html"]).is_file())
            self.assertTrue(Path(d_docs["files"]["design_tokens_swift"]).is_file())


if __name__ == "__main__":
    unittest.main()
