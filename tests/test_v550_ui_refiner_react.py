"""yf-design v5.5.0 M1-M2 验收测试：ui_refiner.py (ui-fix) + ui_kit.py React 无障碍组件套件。"""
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

import ui_audit
import ui_kit
import ui_refiner
import yf_design


AI_SLOP_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>AI 味重灾区测试页</title>
  <style>
    body { font-size: 13px; color: #64748B; background: #F8FAFC; margin: 0; font-family: 'Bahnschrift', sans-serif; }
    .container { width: 960px; margin: 0 auto; }
    .hero { width: 960px; background: linear-gradient(135deg, #3B82F6, #8B5CF6); color: #94A3B8; padding: 24px; }
    .card { background: #FFFFFF; border: 1px solid #E2E8F0; color: #475569; padding: 16px; }
    button { outline: none; height: 18px; background: #3B82F6; color: #60A5FA; border: none; transition: all 0.2s; }
    .metric { font-family: 'Bahnschrift', sans-serif; color: #3B82F6; }
  </style>
</head>
<body>
  <div class="container">
    <section class="hero">
      <h1>🚀✨ 智能数据云平台 🔥💡</h1>
      <p>实时聚合多源指标与自动化告警分析。</p>
      <button type="button">🚀 立即开始</button>
    </section>
    <section class="card">
      <h2>核心性能对比 ⚡🎯</h2>
      <p class="metric">P99 延迟：12.4 ms</p>
      <table>
        <thead>
          <tr>
            <th>服务节点</th>
            <th>可用率</th>
            <th>吞吐量 (QPS)</th>
            <th>平均延迟 (ms)</th>
            <th>当前状态</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>华东主集群</td>
            <td>99.98%</td>
            <td>48,200</td>
            <td>6.4</td>
            <td>运行正常</td>
          </tr>
          <tr>
            <td>华南备集群</td>
            <td>99.95%</td>
            <td>31,900</td>
            <td>8.1</td>
            <td>运行正常</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</body>
</html>
"""


class V550UiRefinerAndReactKitTests(unittest.TestCase):
    def test_ui_refiner_turns_ai_slop_html_into_zero_error_dual_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "slop.html"
            out = root / "refined.html"
            src.write_text(AI_SLOP_HTML, encoding="utf-8")
            src_bytes_before = src.read_bytes()

            res = ui_refiner.refine_ui_file(src, out, palette_name="warm-editorial", render_audit=True)
            self.assertTrue(res["ok"])
            self.assertGreater(res["before_static"]["error_count"], 0)
            self.assertEqual(res["after_static"]["error_count"], 0, res["after_static"]["findings"])
            self.assertEqual(res["after_static"]["warning_count"], 0, res["after_static"]["findings"])
            self.assertIsNotNone(res["after_render"])
            self.assertEqual(res["after_render"]["error_count"], 0, res["after_render"]["findings"])
            self.assertEqual(res["after_render"]["warning_count"], 0, res["after_render"]["findings"])
            self.assertTrue(res["after_render"]["metrics"].get("dark_mode_responded"))
            self.assertEqual(src.read_bytes(), src_bytes_before, "源文件必须保持字节原封不动")
            out_text = out.read_text(encoding="utf-8")
            self.assertIn("yf-table-wrap", out_text)
            self.assertNotIn("Bahnschrift", out_text)
            self.assertNotIn("🚀", out_text)

    def test_ui_refiner_rejects_in_place_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "same.html"
            src.write_text(AI_SLOP_HTML, encoding="utf-8")
            with self.assertRaises(ValueError):
                ui_refiner.refine_ui_file(src, src)

    def test_ui_refiner_standalone_css_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_css = root / "legacy.css"
            out_css = root / "refined.css"
            src_css.write_text(
                """body { font-size: 12px; color: #64748B; background: #F8FAFC; }
.banner { background: linear-gradient(90deg, #3B82F6, #8B5CF6); color: #94A3B8; width: 1200px; }
button { outline: none; height: 20px; background: #2563EB; color: #60A5FA; transition: opacity 0.2s; }
.code { font-family: 'Bahnschrift', monospace; }
""",
                encoding="utf-8",
            )
            res = ui_refiner.refine_ui_file(src_css, out_css, palette_name="celadon-craft")
            self.assertTrue(res["ok"])
            self.assertGreater(res["before_static"]["error_count"], 0)
            self.assertEqual(res["after_static"]["error_count"], 0, res["after_static"]["findings"])
            self.assertEqual(res["after_static"]["warning_count"], 0, res["after_static"]["findings"])
            refined = out_css.read_text(encoding="utf-8")
            self.assertIn("var(--yf-", refined)
            self.assertNotIn("#3B82F6", refined.upper())
            self.assertNotIn("#8B5CF6", refined.upper())
            self.assertNotIn("Bahnschrift", refined)

    def test_ui_refiner_generates_compare_board_passing_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "before.html"
            out = root / "after.html"
            cmp_dir = root / "compare"
            src.write_text(AI_SLOP_HTML, encoding="utf-8")

            res = ui_refiner.refine_ui_file(src, out, compare_dir=cmp_dir, palette_name="cobalt-press")
            self.assertTrue(res["ok"])
            self.assertIsNotNone(res["compare"])
            cmp_html = Path(res["compare"]["files"]["compare_html"])
            self.assertTrue(cmp_html.is_file())
            self.assertTrue((cmp_dir / "shots_before" / "desktop-1440.png").is_file())
            self.assertTrue((cmp_dir / "shots_after" / "desktop-1440.png").is_file())
            cmp_audit = ui_audit.audit_paths([cmp_html])
            self.assertEqual(cmp_audit["error_count"], 0, cmp_audit["findings"])
            self.assertEqual(cmp_audit["warning_count"], 0, cmp_audit["findings"])

    def test_ui_refiner_reports_manual_placeholders_without_fabricating(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "draft.html"
            out = root / "draft_out.html"
            src.write_text(
                """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"></head>
                <body><h1>产品简介</h1><p>Lorem ipsum dolor sit amet.</p><p>TODO: 补充真实客户案例与 DEMO 数据。</p></body></html>""",
                encoding="utf-8",
            )
            res = ui_refiner.refine_ui_file(src, out)
            self.assertTrue(res["ok"])
            joined = "\n".join(res["manual_review_items"])
            self.assertIn("Lorem ipsum", joined)
            self.assertIn("TODO", joined)
            self.assertIn("DEMO", joined)

    def test_export_react_kit_files_and_aria_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "react_kit"
            res = ui_kit.export_react_kit(out_dir, palette_name="warm-editorial", brand_name="清禾组件套件")
            self.assertTrue(res["ok"])

            expected_tsx = (
                "Button.tsx",
                "Card.tsx",
                "Input.tsx",
                "Switch.tsx",
                "Badge.tsx",
                "Tabs.tsx",
                "Dialog.tsx",
                "DataTable.tsx",
            )
            comp_dir = out_dir / "components"
            for fname in expected_tsx:
                self.assertTrue((comp_dir / fname).is_file(), f"缺少组件：{fname}")
            for extra in (
                comp_dir / "index.ts",
                comp_dir / "components.css",
                out_dir / "tokens.css",
                out_dir / "tokens.dtcg.json",
                out_dir / "preview.html",
            ):
                self.assertTrue(extra.is_file(), f"缺少文件：{extra}")

            switch_txt = (comp_dir / "Switch.tsx").read_text(encoding="utf-8")
            tabs_txt = (comp_dir / "Tabs.tsx").read_text(encoding="utf-8")
            dialog_txt = (comp_dir / "Dialog.tsx").read_text(encoding="utf-8")
            input_txt = (comp_dir / "Input.tsx").read_text(encoding="utf-8")
            table_txt = (comp_dir / "DataTable.tsx").read_text(encoding="utf-8")

            self.assertIn('role="switch"', switch_txt)
            self.assertIn('role="tablist"', tabs_txt)
            self.assertIn("ArrowRight", tabs_txt)
            self.assertIn('role="dialog"', dialog_txt)
            self.assertIn('aria-modal="true"', dialog_txt)
            self.assertIn("Escape", dialog_txt)
            self.assertIn("aria-invalid", input_txt)
            self.assertIn("aria-describedby", input_txt)
            self.assertIn("yf-table-wrap", table_txt)

    def test_react_kit_all_assets_pass_ui_audit_static_and_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "react_kit"
            res = ui_kit.export_react_kit(out_dir, palette_name="celadon-craft", brand_name="青瓷组件系统")
            self.assertTrue(res["ok"])

            st = ui_audit.audit_paths([out_dir])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            preview = Path(res["files"]["preview_html"])
            ren = ui_audit.audit_rendered_html(preview, out_dir=out_dir / "audit_preview", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            self.assertTrue(ren["metrics"].get("dark_mode_responded"))

    def test_ui_kit_tokens_with_react_flag_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p1 = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_kit.py"), "react-kit", "--out-dir", str(root / "rk"), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            d1 = json.loads(p1.stdout)
            self.assertTrue(d1["ok"])
            self.assertTrue(Path(d1["files"]["preview_html"]).is_file())
            self.assertTrue(Path(d1["components"]["Dialog.tsx"]).is_file())

            p2 = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_kit.py"), "tokens", "--out-dir", str(root / "tok_r"), "--react", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            d2 = json.loads(p2.stdout)
            self.assertTrue(d2["ok"])
            self.assertTrue(Path(d2["files"]["dtcg_json"]).is_file())
            self.assertTrue(Path(d2["files"]["preview_html"]).is_file())
            self.assertTrue(Path(d2["components"]["Tabs.tsx"]).is_file())

    def test_ui_refiner_cli_fix_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "in.html"
            out = root / "out.html"
            src.write_text(AI_SLOP_HTML, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_refiner.py"), "fix", str(src), "--out", str(out), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["after_static"]["error_count"], 0)
            self.assertTrue(out.is_file())

    def test_yf_design_ui_fix_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES.get("ui-fix"), "ui_refiner.py")
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "yf_design.py"), "ui-fix", "-h"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("fix", proc.stdout)


if __name__ == "__main__":
    unittest.main()
