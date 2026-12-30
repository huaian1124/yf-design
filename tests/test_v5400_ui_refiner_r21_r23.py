"""yf-design v5.40.0 Pillar 3: ui_refiner WCAG 2.2 R21–R23 闭环与 SARIF 2.1.0 导出回归测试。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent.parent / "yf-design" / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import _diagnostics
import ui_audit
import ui_refiner


_SICK_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>重病存量页面测试</title>
  <style>
    body {
      margin: 0;
      font-family: sans-serif;
      background: linear-gradient(135deg, #6366F1, #A855F7);
      color: #F8FAFC;
    }
    header {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      height: 72px;
      background: #4F46E5;
      color: #FFFFFF;
      z-index: 100;
    }
    main {
      margin-top: 0;
      padding: 0 16px;
    }
    button.cta {
      background: #6366F1;
      color: #FFFFFF;
      border: none;
      outline: none;
      padding: 10px 18px;
      font-size: 14px;
    }
    button.cta:focus,
    button.cta:focus-visible {
      outline: none !important;
      box-shadow: none !important;
    }
    input.field {
      border: none;
      outline: none;
      padding: 8px 12px;
    }
    input.field:focus,
    input.field:focus-visible {
      outline: none !important;
    }
  </style>
</head>
<body>
  <header>
    <nav aria-label="顶部导航">顶部固定遮挡导航栏</nav>
  </header>
  <main>
    <button id="first-cta" class="cta" tabindex="5">立即开始</button>
    <input id="search-box" class="field" type="text" placeholder="搜索内容" tabindex="0">
    <button id="hidden-focus" class="cta" tabindex="-1">辅助操作</button>
  </main>
</body>
</html>
"""


class V5400UiRefinerR21R23Tests(unittest.TestCase):
    def test_heavy_sick_page_closed_loop_r21_r22_r23_and_sarif(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5400-r21-r23-") as td:
            root = Path(td)
            src = root / "sick.html"
            out = root / "fixed.html"
            sarif_path = root / "residual.sarif.json"
            src.write_text(_SICK_HTML, encoding="utf-8")

            # 1. 修复前实测必然检出 R21 / R22 / R23
            before_audit = ui_audit.audit_rendered_html(
                src,
                out_dir=root / "before_audit",
                check_dark=True,
                check_focus=True,
            )
            before_codes = {f["code"] for f in before_audit["findings"]}
            self.assertIn("R21-FOCUS-RING", before_codes, before_audit["findings"])
            self.assertIn("R22-FOCUS-ORDER-OBSCURED", before_codes, before_audit["findings"])
            self.assertIn("R23-FORCED-COLORS", before_codes, before_audit["findings"])
            self.assertFalse(before_audit["metrics"]["focus_audit"]["passed"])

            # 2. 调用 ui_refiner 一键修复（开启 render_audit 与 SARIF 导出）
            res = ui_refiner.refine_ui_file(
                src,
                out,
                render_audit=True,
                sarif_out=sarif_path,
            )
            self.assertTrue(out.is_file())
            self.assertTrue(sarif_path.is_file())
            self.assertGreaterEqual(res["stats"]["positive_tabindex_fixed"], 1)
            self.assertGreaterEqual(res["stats"]["sticky_focus_guard_added"], 1)
            self.assertGreaterEqual(res["stats"]["focus_restored"], 1)

            # 绝不误改 tabindex="0" 或 tabindex="-1"
            fixed_html = out.read_text(encoding="utf-8")
            self.assertIn('id="first-cta" class="cta" tabindex="0"', fixed_html)
            self.assertIn('id="search-box" class="field" type="text" placeholder="搜索内容" tabindex="0"', fixed_html)
            self.assertIn('id="hidden-focus" class="cta" tabindex="-1"', fixed_html)

            # 3. 再次真机实测修复后页面
            after_audit = ui_audit.audit_rendered_html(
                out,
                out_dir=root / "after_audit_verify",
                check_dark=True,
                check_focus=True,
            )
            fa = after_audit["metrics"]["focus_audit"]
            self.assertEqual(fa["missing_ring_count"], 0, after_audit["findings"])
            self.assertEqual(fa["low_contrast_ring_count"], 0, after_audit["findings"])
            self.assertEqual(fa["positive_tabindex_count"], 0, after_audit["findings"])
            self.assertEqual(fa["obscured_count"], 0, after_audit["findings"])
            self.assertEqual(fa["forced_colors_invisible_count"], 0, after_audit["findings"])
            self.assertTrue(fa["passed"], after_audit["findings"])

            # 4. 校验 refine_ui_file 返回的 focus_audit 汇总字段
            self.assertTrue(res["focus_audit"]["passed"])
            self.assertIsNotNone(res["focus_audit"]["before"])
            self.assertIsNotNone(res["focus_audit"]["after"])

            # 5. 校验 SARIF 2.1.0 文件合法性
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), _diagnostics.SARIF_VERSION)
            self.assertEqual(sarif.get("$schema"), _diagnostics.SARIF_SCHEMA_URL)
            self.assertIsInstance(sarif.get("runs"), list)
            self.assertEqual(len(sarif["runs"]), 1)
            run = sarif["runs"][0]
            self.assertIn("tool", run)
            self.assertIn("driver", run["tool"])
            self.assertIn("results", run)

    def test_fixed_dialog_modal_not_downgraded(self) -> None:
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
  dialog.modal { position: fixed; top: 0; left: 0; right: 0; }
  .modal-overlay { position: fixed; top: 0; left: 0; right: 0; }
  header.topbar { position: fixed; top: 0; left: 0; right: 0; height: 64px; }
</style></head><body><header class="topbar">Nav</header><dialog class="modal">D</dialog></body></html>
"""
        with tempfile.TemporaryDirectory(prefix="yf-v5400-modal-") as td:
            src = Path(td) / "modal.html"
            out = Path(td) / "modal_fixed.html"
            src.write_text(html_doc, encoding="utf-8")
            res = ui_refiner.refine_ui_file(src, out)
            fixed = out.read_text(encoding="utf-8")
            self.assertEqual(res["stats"]["sticky_focus_guard_added"], 1)
            self.assertIn("dialog.modal", fixed)
            self.assertIn("position: fixed", fixed)
            self.assertIn("position: sticky", fixed)


if __name__ == "__main__":
    unittest.main()
