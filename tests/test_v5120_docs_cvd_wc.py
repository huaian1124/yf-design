"""yf-design v5.12.0 M2 验收测试：文档站实时 Brettel-Viénot 色觉仿真器 + 零框架原生 Web Components 组件库。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import palette
import ui_audit
import ui_kit


class V5120DocsCvdAndWebComponentsTests(unittest.TestCase):
    def test_01_docs_contains_cvd_filters_selector_cards_and_passes_audit(self) -> None:
        """测试 1：文档站包含 #yfCvdSelect、4 组 SVG 滤镜与 CVD 实测卡片，且静态+双模式真渲染 0 Error/0 Warning。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "docs_cvd"
            res = ui_kit.export_design_system_docs(
                out_dir,
                palette_name="celadon-craft",
                brand_name="青瓷设计系统",
            )
            self.assertTrue(res["ok"])
            self.assertIn("cvd_audit", res)
            docs_html = Path(res["files"]["design_system_docs_html"])
            text = docs_html.read_text(encoding="utf-8")

            self.assertIn('id="yfCvdSelect"', text)
            for mode in palette.CVD_MODES:
                self.assertIn(f'id="yf-cvd-{mode}"', text)
                self.assertIn(f'data-cvd-mode="{mode}"', text)
            self.assertIn('color-interpolation-filters="linearRGB"', text)
            self.assertIn("色觉缺陷（Brettel-Viénot CVD）语义色可分性实测", text)

            st = ui_audit.audit_paths([out_dir])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            ren = ui_audit.audit_rendered_html(docs_html, out_dir=out_dir / "audit_docs", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            m = ren["metrics"]
            self.assertTrue(m.get("apca_body_ok"))
            self.assertTrue(m.get("a11y_heading_ok"))
            self.assertTrue(m.get("a11y_landmark_ok"))
            self.assertTrue(m.get("a11y_form_img_ok"))

    def test_02_docs_playwright_cvd_switching_preserves_sticky_topbar(self) -> None:
        """测试 2：Playwright 实时切换 5 种 CVD 模式，校验 dataset.cvd、<main> filter、.topbar 吸顶与零溢出。"""
        from _common import open_browser

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "docs_pw_cvd"
            res = ui_kit.export_design_system_docs(
                out_dir,
                palette_name="warm-editorial",
                brand_name="清禾设计系统",
            )
            docs_html = Path(res["files"]["design_system_docs_html"])
            console_errors: list[str] = []

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 840}, offline=True, color_scheme="light")
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                try:
                    page.goto(docs_html.resolve().as_uri(), wait_until="load")

                    for mode in ("protanopia", "deuteranopia", "tritanopia", "achromatopsia", "normal"):
                        page.select_option("#yfCvdSelect", mode)
                        state = page.evaluate(
                            """() => {
                                const main = document.querySelector('main');
                                const footer = document.querySelector('footer.site-footer');
                                const topbar = document.querySelector('.topbar');
                                return {
                                    datasetCvd: document.documentElement.dataset.cvd,
                                    htmlFilter: getComputedStyle(document.documentElement).filter,
                                    bodyFilter: getComputedStyle(document.body).filter,
                                    mainFilter: getComputedStyle(main).filter,
                                    footerFilter: getComputedStyle(footer).filter,
                                    topbarPosition: getComputedStyle(topbar).position,
                                    overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
                                };
                            }"""
                        )
                        self.assertEqual(state["datasetCvd"], mode)
                        self.assertEqual(state["htmlFilter"], "none")
                        self.assertEqual(state["bodyFilter"], "none")
                        self.assertEqual(state["topbarPosition"], "sticky")
                        self.assertEqual(state["overflowX"], 0)
                        if mode == "normal":
                            self.assertEqual(state["mainFilter"], "none")
                            self.assertEqual(state["footerFilter"], "none")
                        else:
                            self.assertIn(f"#yf-cvd-{mode}", state["mainFilter"])
                            self.assertIn(f"#yf-cvd-{mode}", state["footerFilter"])

                    self.assertEqual(console_errors, [])
                finally:
                    page.close()

    def test_03_export_web_components_files_zero_cdn_and_zero_tailwind_hex(self) -> None:
        """测试 3：export_web_components 产出 4 个文件，零外链 CDN、零 Tailwind 禁用色，manifest 完整。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "wc_kit"
            res = ui_kit.export_web_components(
                out_dir,
                palette_name="warm-editorial",
                brand_name="清禾原生组件库",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["brand"], "清禾原生组件库")
            self.assertEqual(
                res["components"],
                ["yf-button", "yf-badge", "yf-card", "yf-alert", "yf-tabs", "yf-dialog"],
            )
            expected_keys = {"tokens_css", "yf_components_js", "wc_preview_html", "wc_manifest_json"}
            self.assertEqual(set(res["files"].keys()), expected_keys)

            for key in expected_keys:
                p = Path(res["files"][key])
                self.assertTrue(p.is_file(), f"缺少 Web Components 交付文件：{key} -> {p}")
                content = p.read_text(encoding="utf-8")
                self.assertNotIn("https://cdn", content)
                self.assertNotIn("http://cdn", content)
                self.assertNotIn("unpkg.com", content)
                self.assertNotIn("jsdelivr.net", content)
                self.assertEqual(
                    palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(content)),
                    [],
                    f"检测到 Tailwind 禁用色于 {p.name}",
                )

            manifest = json.loads(Path(res["files"]["wc_manifest_json"]).read_text(encoding="utf-8"))
            self.assertTrue(manifest["ok"])
            self.assertEqual(manifest["components"], res["components"])

    def test_04_wc_preview_passes_static_and_rendered_dual_mode_audit(self) -> None:
        """测试 4：wc-preview.html 静态与 Playwright 双模式真渲染审计严格 0 Error/0 Warning 且 R17–R20 全通过。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "wc_audit"
            res = ui_kit.export_web_components(
                out_dir,
                palette_name="cobalt-press",
                brand_name="钴蓝原生组件库",
            )
            preview_html = Path(res["files"]["wc_preview_html"])

            st = ui_audit.audit_paths([out_dir])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            ren = ui_audit.audit_rendered_html(preview_html, out_dir=out_dir / "audit_wc", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            m = ren["metrics"]
            self.assertTrue(m.get("apca_body_ok"))
            self.assertTrue(m.get("dark_mode_responded"))
            self.assertTrue(m.get("reduced_motion_guarded"))
            self.assertTrue(m.get("a11y_heading_ok"))
            self.assertTrue(m.get("a11y_landmark_ok"))
            self.assertTrue(m.get("a11y_form_img_ok"))

    def test_05_wc_preview_playwright_custom_elements_tabs_and_dialog(self) -> None:
        """测试 5：Playwright 验证 6 个 Custom Elements 注册与 Shadow DOM、Tabs 点击切换、Dialog 开关与焦点归还。"""
        from _common import open_browser

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "wc_pw"
            res = ui_kit.export_web_components(
                out_dir,
                palette_name="celadon-craft",
                brand_name="青瓷组件库",
            )
            preview_html = Path(res["files"]["wc_preview_html"])
            console_errors: list[str] = []

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 840}, offline=True, color_scheme="light")
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                try:
                    page.goto(preview_html.resolve().as_uri(), wait_until="load")

                    # 1. 验证全部 6 个 Custom Elements 已注册且均挂载 shadowRoot
                    reg_info = page.evaluate(
                        """() => {
                            const tags = ['yf-button', 'yf-badge', 'yf-card', 'yf-alert', 'yf-tabs', 'yf-dialog'];
                            return tags.map(tag => {
                                const el = document.querySelector(tag);
                                return {
                                    tag,
                                    defined: Boolean(customElements.get(tag)),
                                    hasShadow: Boolean(el && el.shadowRoot),
                                };
                            });
                        }"""
                    )
                    for item in reg_info:
                        self.assertTrue(item["defined"], f"未注册自定义元素：{item['tag']}")
                        self.assertTrue(item["hasShadow"], f"未挂载 Shadow DOM：{item['tag']}")

                    # 2. 真实点击 <yf-tabs> 第 2 个标签并校验切换与自定义事件
                    second_tab = page.locator("#demoWcTabs").locator('[role="tab"]').nth(1)
                    second_tab.click()
                    tab_state = page.evaluate(
                        """() => {
                            const tabs = document.getElementById('demoWcTabs');
                            const btns = tabs.shadowRoot.querySelectorAll('[role="tab"]');
                            const panels = tabs.querySelectorAll('[slot="panel"]');
                            return {
                                activeIndex: tabs.activeIndex,
                                tab0Selected: btns[0].getAttribute('aria-selected'),
                                tab1Selected: btns[1].getAttribute('aria-selected'),
                                panel0Hidden: panels[0].hidden,
                                panel1Hidden: panels[1].hidden,
                                statusText: document.getElementById('wcInteractionStatus').textContent,
                            };
                        }"""
                    )
                    self.assertEqual(tab_state["activeIndex"], 1)
                    self.assertEqual(tab_state["tab0Selected"], "false")
                    self.assertEqual(tab_state["tab1Selected"], "true")
                    self.assertTrue(tab_state["panel0Hidden"])
                    self.assertFalse(tab_state["panel1Hidden"])
                    self.assertIn("键盘漫游", tab_state["statusText"])

                    # 3. 真实点击打开并关闭 <yf-dialog>，校验模态状态与焦点归还
                    page.locator("#openWcDialog").locator("button").click()
                    is_open = page.evaluate("() => document.getElementById('demoWcDialog').isOpen")
                    self.assertTrue(is_open)

                    page.locator("#demoWcDialog").locator(".close-btn").click()
                    after_close = page.evaluate(
                        """() => ({
                            isOpen: document.getElementById('demoWcDialog').isOpen,
                            activeId: document.activeElement ? document.activeElement.id : '',
                        })"""
                    )
                    self.assertFalse(after_close["isOpen"])
                    self.assertEqual(after_close["activeId"], "openWcDialog")

                    self.assertEqual(console_errors, [])
                finally:
                    page.close()

    def test_06_narrow_320px_zero_horizontal_overflow_both_pages(self) -> None:
        """测试 6：320px 移动端极窄视口下，wc-preview.html 与 design-system-docs.html 均零横向溢出。"""
        from _common import open_browser

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs_res = ui_kit.export_design_system_docs(root / "docs_320", palette_name="warm-editorial")
            wc_res = ui_kit.export_web_components(root / "wc_320", palette_name="warm-editorial")

            with open_browser() as browser:
                for label, html_path in (
                    ("design-system-docs.html", Path(docs_res["files"]["design_system_docs_html"])),
                    ("wc-preview.html", Path(wc_res["files"]["wc_preview_html"])),
                ):
                    page = browser.new_page(viewport={"width": 320, "height": 700}, offline=True, color_scheme="light")
                    try:
                        page.goto(html_path.resolve().as_uri(), wait_until="load")
                        overflow = page.evaluate(
                            "() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)"
                        )
                        self.assertEqual(overflow, 0, f"320px 窄屏发生横向溢出：{label} overflow={overflow}px")
                    finally:
                        page.close()

    def test_07_cli_web_components_subcommand_json(self) -> None:
        """测试 7：ui_kit.py web-components CLI 子命令 --json 端到端测试。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "cli_wc"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "web-components",
                    "--out-dir",
                    str(out_dir),
                    "--palette",
                    "celadon-craft",
                    "--brand",
                    "清瓷 CLI 套件",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["brand"], "清瓷 CLI 套件")
            self.assertEqual(len(payload["components"]), 6)
            for p_str in payload["files"].values():
                self.assertTrue(Path(p_str).is_file(), f"CLI 产出文件缺失：{p_str}")


if __name__ == "__main__":
    unittest.main()
