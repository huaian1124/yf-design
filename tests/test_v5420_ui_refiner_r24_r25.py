"""yf-design v5.42.0 Pillar 4: ui_refiner R24–R25 semantic a11y auto-heal & doc hygiene tests."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ui_audit
import ui_refiner

_DIRTY_R24_R25_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>R24 R25 脏页面测试</title>
  <style>
    body {
      margin: 0;
      font-family: sans-serif;
      background: linear-gradient(135deg, #6366F1, #A855F7);
      color: #F8FAFC;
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
  </style>
</head>
<body>
  <nav><a href="#home">首页</a></nav>
  <nav><a href="#about">关于</a></nav>
  <main>
    <h1>主标题</h1>
    <h3>   </h3>
    <h4 class="sub" id="sec-jump">跳级小节</h4>
    <p id="hint-real">请核对提交内容。</p>
    <div aria-live="high" role="status">同步状态提示</div>
    <span aria-hidden="yes">纯装饰图标</span>
    <button id="submit-btn" class="cta" aria-lable="提交" aria-descibedby="hint-real" tabindex="3">提交表单</button>
    <button id="ghost-btn" class="cta" aria-labelledby="ghost-id" title="幽灵标签按钮"></button>
  </main>
  <main>
    <p>第二个主内容区域。</p>
  </main>
</body>
</html>
"""


class TestV5420UiRefinerR24R25(unittest.TestCase):
    def test_dirty_page_healed_to_zero_errors_r01_to_r25(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5420-r24-r25-") as td:
            root = Path(td)
            src = root / "dirty.html"
            out = root / "fixed.html"
            src.write_text(_DIRTY_R24_R25_HTML, encoding="utf-8")

            before_static = ui_audit.audit_paths([src])
            before_codes = {f["code"] for f in before_static["findings"]}
            self.assertGreater(before_static["error_count"], 0)
            self.assertIn("R24-EMPTY-HEADING", before_codes)
            self.assertIn("R24-HEADING-ORDER", before_codes)
            self.assertIn("R25-ARIA-INVALID-ATTR", before_codes)
            self.assertIn("R25-ARIA-INVALID-VALUE", before_codes)
            self.assertIn("R25-LANDMARK-UNIQUE", before_codes)

            res = ui_refiner.refine_ui_file(src, out, render_audit=True)
            self.assertTrue(out.is_file())
            self.assertTrue(res["ok"], f"after_static={res['after_static']['findings']} after_render={res.get('after_render')}")

            stats = res["stats"]
            self.assertGreaterEqual(stats["aria_attrs_fixed"], 2)
            self.assertGreaterEqual(stats["aria_values_fixed"], 2)
            self.assertGreaterEqual(stats["aria_idrefs_cleaned"], 1)
            self.assertGreaterEqual(stats["empty_headings_fixed"], 1)
            self.assertGreaterEqual(stats["headings_normalized"], 1)
            self.assertGreaterEqual(stats["landmarks_disambiguated"], 3)

            fixed = out.read_text(encoding="utf-8")
            self.assertIn('aria-label="提交"', fixed)
            self.assertIn('aria-describedby="hint-real"', fixed)
            self.assertIn('aria-hidden="true"', fixed)
            self.assertIn('aria-live="assertive"', fixed)
            self.assertNotIn("ghost-id", fixed)
            self.assertIn('aria-label="幽灵标签按钮"', fixed)
            self.assertIn('<h2 class="sub" id="sec-jump">跳级小节</h2>', fixed)
            self.assertNotIn("<h3>   </h3>", fixed)
            self.assertEqual(len(re.findall(r"<main\b", fixed, re.IGNORECASE)), 1)
            self.assertIn('role="region"', fixed)
            self.assertIn('aria-label="次要内容区 2"', fixed)
            self.assertIn('aria-label="主导航"', fixed)
            self.assertIn('aria-label="辅助导航 2"', fixed)

            after_r24_r25 = [
                f for f in res["after_static"]["findings"]
                if f["rule"] in {"24", "25"}
            ]
            self.assertEqual(after_r24_r25, [], after_r24_r25)
            self.assertEqual(res["after_static"]["error_count"], 0, res["after_static"]["findings"])
            if res["after_render"] is not None:
                self.assertEqual(res["after_render"]["error_count"], 0, res["after_render"]["findings"])

    def test_edge_cases_template_expr_dedup_and_unknown_attr(self) -> None:
        html_doc = (
            '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>Edge</title></head>'
            '<body><main><h1>标题</h1>'
            '<button aria-expanded="{{ isOpen }}" aria-labelledby="${labelId}">动态</button>'
            '<button aria-label="正确标签" aria-lable="重复错拼">去重</button>'
            '<div aria-foobar-xyz="1">未知属性</div>'
            '</main></body></html>'
        )
        stats: dict[str, int] = {}
        healed = ui_refiner._fix_r24_r25_semantics(html_doc, stats)
        self.assertIn('aria-expanded="{{ isOpen }}"', healed)
        self.assertIn('aria-labelledby="${labelId}"', healed)
        self.assertIn('aria-label="正确标签"', healed)
        self.assertNotIn("aria-lable", healed)
        self.assertNotIn("aria-foobar-xyz", healed)
        self.assertEqual(stats.get("aria_attrs_fixed"), 2)

    def test_doc_hygiene_line_and_frontmatter_limits(self) -> None:
        skill_text = (ROOT / "yf-design" / "SKILL.md").read_text(encoding="utf-8")
        skill_lines = skill_text.splitlines()
        self.assertLessEqual(len(skill_lines), 50, f"SKILL.md line count {len(skill_lines)} > 50")
        self.assertRegex(skill_text, r'version:\s*"\d+\.\d+\.\d+"')
        m_desc = re.search(r"^description:\s*(.+)$", skill_text, re.MULTILINE)
        self.assertIsNotNone(m_desc)
        self.assertLessEqual(len(m_desc.group(1)), 1024)

        for rel in (
            "yf-design/references/docx-paper.md",
            "yf-design/references/image-and-figures.md",
            "yf-design/references/poster-build.md",
            "yf-design/references/ui-aesthetic.md",
        ):
            lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 90, f"{rel} line count {len(lines)} > 90")


if __name__ == "__main__":
    unittest.main()
