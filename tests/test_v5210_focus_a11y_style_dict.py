"""yf-design v5.21.0 验收测试：WCAG 2.2 焦点/强制高对比度审计（R21–R23）+ Style Dictionary 六端编译器 + 企业 6 状态交互矩阵套件。"""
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

from _common import open_browser
import ui_audit
import ui_kit


class V5210FocusA11yStyleDictTests(unittest.TestCase):
    def test_01_r21_missing_focus_ring_and_low_contrast_ring(self) -> None:
        """测试 1：R21 拦截聚焦无可见焦点环（outline: none 无替代）与低对比度焦点环（< 3.0:1）。"""
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>R21 Focus Ring Fail</title>
  <style>
    body { margin: 24px; background: #FAF8F5; color: #1E1D1B; font-size: 16px; }
    button { min-height: 40px; padding: 8px 16px; border: 1.5px solid #3D3A35; background: #FAF8F5; color: #1E1D1B; }
    #btn-none:focus, #btn-none:focus-visible { outline: none; box-shadow: none; }
    #btn-low:focus, #btn-low:focus-visible { outline: 3px solid #ECEAE4; outline-offset: 2px; }
  </style>
</head>
<body>
  <main>
    <h1>R21 焦点环测试</h1>
    <button id="btn-none" type="button">无焦点环按钮</button>
    <button id="btn-low" type="button">低对比度焦点环按钮</button>
  </main>
</body>
</html>"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "r21_fail.html"
            p.write_text(html_doc, encoding="utf-8")
            res = ui_audit.audit_rendered_html(p, out_dir=Path(td) / "out", check_dark=False, check_focus=True)
            fa = res["metrics"]["focus_audit"]
            self.assertGreaterEqual(fa["missing_ring_count"], 1)
            self.assertGreaterEqual(fa["low_contrast_ring_count"], 1)
            self.assertFalse(fa["passed"])
            r21_errors = [f for f in res["findings"] if f["rule"] == "21" and f["code"] == "R21-FOCUS-RING" and f["severity"] == "error"]
            self.assertGreaterEqual(len(r21_errors), 2)

    def test_02_r22_positive_tabindex_and_fixed_header_obscured(self) -> None:
        """测试 2：R22 拦截正数 tabindex > 0 预警与 position: fixed 顶栏遮挡聚焦元素报错。"""
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>R22 Focus Obscured</title>
  <style>
    body { margin: 0; background: #FAF8F5; color: #1E1D1B; font-size: 16px; }
    .fixed-bar {
      position: fixed; top: 0; left: 0; right: 0; height: 120px;
      background: #24211E; color: #FAF8F5; z-index: 99; padding: 16px;
    }
    .covered-wrap { padding-top: 24px; padding-left: 24px; }
    button { min-height: 40px; padding: 8px 16px; border: 1.5px solid #24211E; background: #FAF8F5; color: #1E1D1B; }
    button:focus-visible { outline: 3px solid #1F4E46; outline-offset: 2px; }
  </style>
</head>
<body>
  <div id="top-overlay" class="fixed-bar">固定顶栏</div>
  <main class="covered-wrap">
    <h1>R22 焦点遮挡测试</h1>
    <button id="covered-btn" type="button" tabindex="3">被遮挡按钮</button>
  </main>
</body>
</html>"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "r22_fail.html"
            p.write_text(html_doc, encoding="utf-8")
            res = ui_audit.audit_rendered_html(p, out_dir=Path(td) / "out", check_dark=False, check_focus=True)
            fa = res["metrics"]["focus_audit"]
            self.assertGreaterEqual(fa["positive_tabindex_count"], 1)
            self.assertGreaterEqual(fa["obscured_count"], 1)
            self.assertFalse(fa["passed"])
            r22_warns = [f for f in res["findings"] if f["rule"] == "22" and f["code"] == "R22-FOCUS-ORDER-OBSCURED" and f["severity"] == "warn"]
            r22_errors = [f for f in res["findings"] if f["rule"] == "22" and f["code"] == "R22-FOCUS-ORDER-OBSCURED" and f["severity"] == "error"]
            self.assertGreaterEqual(len(r22_warns), 1)
            self.assertGreaterEqual(len(r22_errors), 1)

    def test_03_r23_forced_colors_invisible_custom_button(self) -> None:
        """测试 3：R23 拦截 forced-colors: active 下依赖纯背景色且 border-width==0 的隐身按钮。"""
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>R23 Forced Colors</title>
  <style>
    body { margin: 24px; background: #FAF8F5; color: #1E1D1B; font-size: 16px; }
    .ghost-btn {
      min-height: 40px; padding: 8px 18px;
      background: #1F4E46; color: #FAF8F5;
      border: 0; outline: none; border-radius: 8px;
    }
    .ghost-btn:focus-visible { outline: 3px solid #1F4E46; outline-offset: 2px; }
  </style>
</head>
<body>
  <main>
    <h1>R23 强制高对比度测试</h1>
    <button id="borderless-btn" type="button" class="ghost-btn">无边框纯色按钮</button>
  </main>
</body>
</html>"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "r23_warn.html"
            p.write_text(html_doc, encoding="utf-8")
            res = ui_audit.audit_rendered_html(p, out_dir=Path(td) / "out", check_dark=False, check_focus=True)
            fa = res["metrics"]["focus_audit"]
            self.assertGreaterEqual(fa["forced_colors_invisible_count"], 1)
            self.assertFalse(fa["passed"])
            r23_warns = [f for f in res["findings"] if f["rule"] == "23" and f["code"] == "R23-FORCED-COLORS" and f["severity"] == "warn"]
            self.assertGreaterEqual(len(r23_warns), 1)

    def test_04_healthy_page_r21_r23_all_green(self) -> None:
        """测试 4：健康双模式无障碍页面在 R21–R23 焦点与强制高对比度审计下全绿通过。"""
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Healthy Focus Page</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #FAF8F4; --surface: #F3EFE7; --fg: #1E1C19;
      --accent: #1F4E46; --accent-fg: #FAF8F4; --border: #555049;
      --pass-fg: #0E6068; --fail-fg: #9E2622;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #171614; --surface: #22201D; --fg: #F4F1EA;
        --accent: #7BC2B3; --accent-fg: #121C1A; --border: #A8A095;
        --pass-fg: #6CD09B; --fail-fg: #F28B82;
      }
    }
    body { margin: 0; padding: 24px; background: var(--bg); color: var(--fg); font-size: 16px; }
    header, main { max-width: 720px; margin: 0 auto 20px; }
    a, button, input {
      min-height: 40px; padding: 8px 14px; border-radius: 8px;
      border: 1.5px solid var(--border); background: var(--surface); color: var(--fg);
      font-size: 16px; display: inline-flex; align-items: center;
    }
    button.primary { background: var(--accent); color: var(--accent-fg); border-color: var(--accent); }
    a:focus-visible, button:focus-visible, input:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
  </style>
</head>
<body>
  <header>
    <nav aria-label="主导航"><a href="#main-content">跳至正文</a></nav>
  </header>
  <main id="main-content">
    <h1>健康焦点示例页</h1>
    <label for="q-input">搜索词</label>
    <input id="q-input" type="text" value="示例" />
    <button type="button" class="primary">确认提交</button>
  </main>
</body>
</html>"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "healthy.html"
            p.write_text(html_doc, encoding="utf-8")
            res = ui_audit.audit_rendered_html(p, out_dir=Path(td) / "out", check_dark=True, check_focus=True)
            fa = res["metrics"]["focus_audit"]
            self.assertTrue(fa["passed"], f"focus_audit 未通过：{fa} findings={res['findings']}")
            self.assertGreaterEqual(fa["tab_count"], 3)
            self.assertEqual(res["error_count"], 0, f"意外错误：{res['findings']}")
            self.assertEqual(res["warning_count"], 0, f"意外预警：{res['findings']}")

    def test_05_cli_ui_audit_focus_audit_flag(self) -> None:
        """测试 5：ui_audit.py --focus-audit CLI 不传 --render 亦自动执行真浏览器焦点审计。"""
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>CLI Focus Audit</title>
  <style>
    body { margin: 20px; background: #FAF8F4; color: #1E1C19; font-size: 16px; }
    button { min-height: 40px; padding: 8px 14px; border: 1.5px solid #4A4640; background: #FAF8F4; color: #1E1C19; }
    button:focus-visible { outline: 3px solid #1F4E46; outline-offset: 2px; }
  </style>
</head>
<body><main><h1>CLI 验证</h1><button type="button">执行</button></main></body>
</html>"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cli_focus.html"
            p.write_text(html_doc, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(SCRIPTS / "ui_audit.py"), str(p), "--focus-audit", "--no-dark", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertIn("rendered", payload)
            self.assertEqual(len(payload["rendered"]), 1)
            fa = payload["rendered"][0]["metrics"]["focus_audit"]
            self.assertTrue(fa["passed"])
            self.assertGreaterEqual(fa["tab_count"], 1)

    def test_06_compile_dtcg_tokens_aliases_cycles_and_six_platforms(self) -> None:
        """测试 6：compile_dtcg_tokens 支持多层 {a.b.c} 别名递归解析、环路/缺失检测与 6 端产物生成。"""
        valid_dtcg = {
            "color": {
                "$type": "color",
                "primitive": {
                    "paper": {"$value": "#F7F4EE"},
                    "ink": {"$value": "#1D1B18"},
                    "pine": {"$value": "#1F4E46"},
                    "night": {"$value": "#161513"},
                    "chalk": {"$value": "#F2EFE8"},
                },
                "light": {
                    "bg": {"$value": "{color.primitive.paper}", "$description": "浅色背景"},
                    "fg": {"$value": "{color.primitive.ink}"},
                    "accent": {"$value": "{color.primitive.pine}"},
                },
                "dark": {
                    "bg": {"$value": "{color.primitive.night}"},
                    "fg": {"$value": "{color.primitive.chalk}"},
                    "accent": {"$value": "{color.primitive.pine}"},
                },
            },
            "spacing": {
                "$type": "dimension",
                "md": {"$value": "16px"},
            },
        }
        broken_dtcg = {
            "color": {
                "$type": "color",
                "a": {"$value": "{color.b}"},
                "b": {"$value": "{color.a}"},
                "broken": {"$value": "{color.does_not_exist}"},
            }
        }
        with tempfile.TemporaryDirectory() as td:
            in_valid = Path(td) / "valid.dtcg.json"
            in_valid.write_text(json.dumps(valid_dtcg, ensure_ascii=False, indent=2), encoding="utf-8")
            out_valid = Path(td) / "compiled"
            res = ui_kit.compile_dtcg_tokens(in_valid, out_valid, brand_name="星屿")
            self.assertTrue(res["ok"])
            self.assertEqual(res["alias_count"], 6)
            self.assertEqual(res["resolved_count"], 6)
            self.assertEqual(res["unresolved_refs"], [])
            self.assertEqual(res["cycle_refs"], [])
            self.assertIn("light_fg_bg", res["contrast_checks"])
            self.assertIn("dark_fg_bg", res["contrast_checks"])
            for fname in (
                "tokens.css",
                "tailwind-v4.css",
                "tokens.scss",
                "figma-variables.json",
                "DesignTokens.swift",
                "colors.xml",
                "compile_manifest.json",
            ):
                fp = out_valid / fname
                self.assertTrue(fp.is_file(), f"缺少编译产物：{fname}")
            css_text = (out_valid / "tokens.css").read_text(encoding="utf-8")
            self.assertIn("#F7F4EE", css_text)
            self.assertIn("prefers-color-scheme: dark", css_text)
            self.assertNotIn("{color.", css_text)
            tw_text = (out_valid / "tailwind-v4.css").read_text(encoding="utf-8")
            self.assertIn("@theme", tw_text)
            swift_text = (out_valid / "DesignTokens.swift").read_text(encoding="utf-8")
            self.assertIn("enum DesignTokens", swift_text)
            xml_text = (out_valid / "colors.xml").read_text(encoding="utf-8")
            self.assertIn("<resources>", xml_text)
            self.assertIn("#F7F4EE", xml_text)
            figma_obj = json.loads((out_valid / "figma-variables.json").read_text(encoding="utf-8"))
            self.assertEqual(len(figma_obj["collections"][0]["modes"]), 2)

            in_broken = Path(td) / "broken.dtcg.json"
            in_broken.write_text(json.dumps(broken_dtcg, ensure_ascii=False, indent=2), encoding="utf-8")
            res_broken = ui_kit.compile_dtcg_tokens(in_broken, Path(td) / "broken_out")
            self.assertFalse(res_broken["ok"])
            self.assertGreaterEqual(len(res_broken["cycle_refs"]), 1)
            self.assertGreaterEqual(len(res_broken["unresolved_refs"]), 1)

    def test_07_extract_tokens_to_compile_dtcg_roundtrip(self) -> None:
        """测试 7：ui_audit --css-health 反向抽取 DTCG 令牌 -> compile_dtcg_tokens 六端编译闭环。"""
        sample_css = """
        :root {
          --bg: #F6F3EC;
          --fg: #1C1B18;
          --accent: #24584E;
          --space-md: 16px;
          --radius-md: 10px;
        }
        body { background: var(--bg); color: var(--fg); font-size: 16px; padding: var(--space-md); }
        .card { border-radius: var(--radius-md); border: 1px solid var(--accent); }
        """
        with tempfile.TemporaryDirectory() as td:
            css_p = Path(td) / "sample.css"
            css_p.write_text(sample_css, encoding="utf-8")
            dtcg_p = Path(td) / "extracted.dtcg.json"
            health = ui_audit.audit_css_health([css_p], extract_tokens_out=dtcg_p)
            self.assertTrue(dtcg_p.is_file())
            self.assertIsNotNone(health["extracted_tokens_path"])

            compiled = ui_kit.compile_dtcg_tokens(dtcg_p, Path(td) / "dist", brand_name="ReverseFlow")
            self.assertTrue(compiled["ok"])
            self.assertGreater(compiled["token_count"], 0)
            for key in ("css", "tailwind", "scss", "figma", "swift", "android", "manifest"):
                self.assertTrue(Path(compiled["files"][key]).is_file(), f"闭环缺少 {key}")

    def test_08_export_state_matrix_five_files_and_playwright_r01_r23_zero_issues(self) -> None:
        """测试 8：export_state_matrix 产出 5 文件且 state-matrix.html 通过 Playwright R01–R23 0 Error / 0 Warning。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "states_kit"
            res = ui_kit.export_state_matrix(out_dir, palette_name="warm-editorial", brand_name="星屿设计系统")
            self.assertTrue(res["ok"])
            for fname in (
                "state-matrix.html",
                "EnterpriseStates.tsx",
                "EnterpriseStates.vue",
                "yf-enterprise-states.js",
                "states_manifest.json",
            ):
                self.assertTrue((out_dir / fname).is_file(), f"缺少状态矩阵产物：{fname}")

            html_path = out_dir / "state-matrix.html"
            static_findings = ui_audit.audit_file(html_path)
            self.assertEqual(static_findings, [], f"静态审计发现问题：{static_findings}")

            rendered = ui_audit.audit_rendered_html(
                html_path,
                out_dir=Path(td) / "audit_out",
                check_dark=True,
                check_focus=True,
            )
            self.assertEqual(rendered["error_count"], 0, f"渲染态存在 Error：{rendered['findings']}")
            self.assertEqual(rendered["warning_count"], 0, f"渲染态存在 Warning：{rendered['findings']}")
            self.assertTrue(rendered["metrics"]["apca_body_ok"])
            self.assertTrue(rendered["metrics"]["focus_audit"]["passed"])
            self.assertGreaterEqual(rendered["metrics"]["focus_audit"]["tab_count"], 10)

    def test_09_state_matrix_datatable_sort_filter_and_dialog_interaction(self) -> None:
        """测试 9：验证 state-matrix.html 的 DataTable 排序/筛选、表单校验 Toast 与 Dialog ESC 焦点返还。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "states_live"
            ui_kit.export_state_matrix(out_dir, palette_name="warm-editorial", brand_name="星屿交互")
            html_path = out_dir / "state-matrix.html"

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900}, offline=True)
                try:
                    page.goto(html_path.resolve().as_uri(), wait_until="load")

                    # 1. DataTable 列排序（按对比度分值升序 -> 降序）
                    score_btn = page.locator("button.sort-btn[data-col='2']")
                    score_btn.click()
                    sort_attr = page.locator("#enterprise-table thead th").nth(2).get_attribute("aria-sort")
                    self.assertEqual(sort_attr, "ascending")
                    first_score_asc = page.locator("#enterprise-tbody tr").first.locator("td").nth(2).inner_text().strip()
                    self.assertEqual(first_score_asc, "62")

                    score_btn.click()
                    sort_attr_desc = page.locator("#enterprise-table thead th").nth(2).get_attribute("aria-sort")
                    self.assertEqual(sort_attr_desc, "descending")
                    first_score_desc = page.locator("#enterprise-tbody tr").first.locator("td").nth(2).inner_text().strip()
                    self.assertEqual(first_score_desc, "98")

                    # 2. DataTable 关键字实时筛选
                    page.fill("#table-filter", "林知行")
                    visible_rows = page.evaluate(
                        "Array.from(document.querySelectorAll('#enterprise-tbody tr')).filter(r => !r.hidden).length"
                    )
                    self.assertEqual(visible_rows, 1)
                    self.assertIn("1", page.locator("#table-count").inner_text())

                    # 3. 表单校验与实时 Toast
                    page.fill("#project-name", "星屿设计系统")
                    page.fill("#owner-email", "ops@xingyu.example")
                    page.locator("#release-form button[type='submit']").click()
                    self.assertFalse(page.locator("#live-toast").is_hidden())
                    self.assertIn("星屿设计系统", page.locator("#live-toast").inner_text())

                    # 4. Dialog 打开、ESC 关闭与焦点返还触发按钮
                    page.locator("#open-dialog-btn").click()
                    is_open = page.evaluate("document.getElementById('review-dialog').open")
                    self.assertTrue(is_open)
                    page.keyboard.press("Escape")
                    is_open_after = page.evaluate("document.getElementById('review-dialog').open")
                    self.assertFalse(is_open_after)
                    active_id = page.evaluate("document.activeElement ? document.activeElement.id : ''")
                    self.assertEqual(active_id, "open-dialog-btn")
                finally:
                    page.close()

    def test_10_cli_compile_tokens_and_states_subcommands(self) -> None:
        """测试 10：ui_kit.py compile-tokens 与 states CLI 子命令端到端透传验证。"""
        with tempfile.TemporaryDirectory() as td:
            tok_dir = Path(td) / "tok_src"
            compiled_dir = Path(td) / "tok_compiled"
            states_dir = Path(td) / "states_out"

            # 先用 ui_kit.py tokens 生成标准 DTCG JSON
            p1 = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_kit.py"), "tokens", "--out-dir", str(tok_dir), "--seed", "#2B5B4E", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr or p1.stdout)
            t_res = json.loads(p1.stdout)
            dtcg_json = Path(t_res["files"]["dtcg_json"])
            self.assertTrue(dtcg_json.is_file())

            # 再调用 ui_kit.py compile-tokens 编译为 6 端产物
            p2 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "compile-tokens",
                    str(dtcg_json),
                    "--out-dir",
                    str(compiled_dir),
                    "--brand",
                    "青禾令牌",
                    "--formats",
                    "css,tailwind,scss,figma,swift,android",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr or p2.stdout)
            c_res = json.loads(p2.stdout)
            self.assertTrue(c_res["ok"])
            self.assertEqual(len(c_res["formats"]), 6)

            # 再调用 ui_kit.py states 导出 6 状态矩阵套件
            p3 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "states",
                    "--out-dir",
                    str(states_dir),
                    "--seed",
                    "#2B5B4E",
                    "--seed-scheme",
                    "tonal",
                    "--brand",
                    "青禾矩阵",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr or p3.stdout)
            s_res = json.loads(p3.stdout)
            self.assertTrue(s_res["ok"])
            self.assertEqual(s_res["seed_hex"], "#2B5B4E")
            self.assertTrue((states_dir / "state-matrix.html").is_file())
            self.assertTrue((states_dir / "EnterpriseStates.tsx").is_file())
            self.assertTrue((states_dir / "EnterpriseStates.vue").is_file())
            self.assertTrue((states_dir / "yf-enterprise-states.js").is_file())
            self.assertTrue((states_dir / "states_manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
