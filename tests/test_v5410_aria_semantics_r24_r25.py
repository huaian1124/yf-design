"""v5.41.0 Pillar 3 回归测试：R24 标题大纲与 R25 ARIA/地标语义审计。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
UI_AUDIT_PATH = SCRIPTS_DIR / "ui_audit.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _ui_audit
from _ui_audit.aria_semantics import VALID_ARIA_ATTRS, audit_aria_and_headings
import ui_audit


class TestV5410AriaSemanticsR24R25(unittest.TestCase):
    def test_exports_and_line_count_guard(self) -> None:
        self.assertTrue(hasattr(_ui_audit, "audit_aria_and_headings"))
        self.assertIs(_ui_audit.audit_aria_and_headings, audit_aria_and_headings)
        self.assertGreaterEqual(len(VALID_ARIA_ATTRS), 50)
        line_count = len(UI_AUDIT_PATH.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(line_count, 1650, f"ui_audit.py line count {line_count} exceeds 1650")

    def test_r24_empty_heading_and_order_skip(self) -> None:
        bad_html = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>R24 Test</title></head>
<body>
  <main>
    <h1>主标题</h1>
    <h2></h2>
    <h4>跳级标题</h4>
  </main>
</body>
</html>
"""
        findings = audit_aria_and_headings(bad_html, "r24.html")
        by_code = {f["code"]: f for f in findings}
        self.assertIn("R24-EMPTY-HEADING", by_code)
        self.assertEqual(by_code["R24-EMPTY-HEADING"]["rule"], "24")
        self.assertEqual(by_code["R24-EMPTY-HEADING"]["severity"], "error")
        self.assertIn("R24-HEADING-ORDER", by_code)
        self.assertEqual(by_code["R24-HEADING-ORDER"]["rule"], "24")
        self.assertEqual(by_code["R24-HEADING-ORDER"]["severity"], "warn")

    def test_r24_compliant_and_accessible_icon_headings(self) -> None:
        good_html = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>R24 OK</title></head>
<body>
  <main>
    <h1>主标题</h1>
    <h2><span class="icon" aria-hidden="true">*</span>二级标题</h2>
    <h3 aria-label="图标标题"></h3>
    <h4><img src="logo.png" alt="品牌徽标"></h4>
    <h5><svg viewBox="0 0 16 16"><title>状态图标</title><circle cx="8" cy="8" r="6"/></svg></h5>
  </main>
  <template><h1>模板内不计入</h1><h5>跳过</h5></template>
</body>
</html>
"""
        findings = audit_aria_and_headings(good_html, "ok.html")
        self.assertEqual(findings, [])

    def test_r25_invalid_attr_value_idref_and_landmarks(self) -> None:
        bad_html = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>R25 Test</title></head>
<body>
  <nav><a href="#a">导航一</a></nav>
  <nav><a href="#b">导航二</a></nav>
  <main>
    <h1>标题</h1>
    <button type="button" aria-lable="Submit" aria-hidden="yes" aria-live="loud" aria-labelledby="no-such-id">提交</button>
    <input type="text" aria-label="{{dynamicLabel}}" aria-describedby="missing-desc">
  </main>
  <main>
    <h2>第二个 main</h2>
  </main>
</body>
</html>
"""
        findings = audit_aria_and_headings(bad_html, "r25.html")

        invalid_attrs = [f for f in findings if f["code"] == "R25-ARIA-INVALID-ATTR"]
        self.assertEqual(len(invalid_attrs), 1)
        self.assertEqual(invalid_attrs[0]["severity"], "error")
        self.assertIn("aria-label", invalid_attrs[0]["evidence"])

        invalid_vals_err = [
            f for f in findings
            if f["code"] == "R25-ARIA-INVALID-VALUE" and f["severity"] == "error"
        ]
        self.assertEqual(len(invalid_vals_err), 2)
        combined_err = " ".join(f["evidence"] for f in invalid_vals_err)
        self.assertIn("aria-hidden", combined_err)
        self.assertIn("aria-live", combined_err)

        invalid_vals_warn = [
            f for f in findings
            if f["code"] == "R25-ARIA-INVALID-VALUE" and f["severity"] == "warn"
        ]
        self.assertGreaterEqual(len(invalid_vals_warn), 2)
        combined_warn = " ".join(f["evidence"] for f in invalid_vals_warn)
        self.assertIn("no-such-id", combined_warn)
        self.assertIn("missing-desc", combined_warn)

        landmark_warns = [f for f in findings if f["code"] == "R25-LANDMARK-UNIQUE"]
        self.assertGreaterEqual(len(landmark_warns), 3)

    def test_sarif_export_includes_r24_r25(self) -> None:
        sample_html = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>SARIF R24 R25</title></head>
<body>
  <main>
    <h1>标题</h1>
    <h2></h2>
    <button type="button" aria-lable="Close">关闭</button>
  </main>
</body>
</html>
"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            html_file = tmp / "sample.html"
            sarif_file = tmp / "out.sarif.json"
            html_file.write_text(sample_html, encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(UI_AUDIT_PATH), str(html_file), "--sarif", str(sarif_file), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertIn(proc.returncode, (0, 1), proc.stderr)
            report = json.loads(proc.stdout)
            codes = {f["code"] for f in report["findings"]}
            self.assertIn("R24-EMPTY-HEADING", codes)
            self.assertIn("R25-ARIA-INVALID-ATTR", codes)

            sarif = json.loads(sarif_file.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertIn("sarif-2.1.0", str(sarif.get("$schema", "")))
            rule_ids = {r["ruleId"] for r in sarif["runs"][0]["results"]}
            self.assertIn("R24-EMPTY-HEADING", rule_ids)
            self.assertIn("R25-ARIA-INVALID-ATTR", rule_ids)

    def test_compliant_page_zero_findings(self) -> None:
        clean_html = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>Clean Page</title>
</head>
<body>
  <nav aria-label="主导航"><a href="#sec">章节</a></nav>
  <main id="content">
    <h1 id="page-title">合规示例页面</h1>
    <section aria-labelledby="page-title">
      <h2>内容区块</h2>
      <p>正文内容。</p>
      <button type="button" aria-expanded="false" aria-controls="panel">展开详情</button>
      <div id="panel" hidden>详情面板</div>
    </section>
  </main>
  <nav aria-label="页脚导航"><a href="#top">返回顶部</a></nav>
</body>
</html>
"""
        with tempfile.TemporaryDirectory() as td:
            html_file = Path(td) / "clean.html"
            html_file.write_text(clean_html, encoding="utf-8")
            rep = ui_audit.audit_paths([html_file])
            self.assertTrue(rep["ok"], rep["findings"])
            self.assertEqual(rep["error_count"], 0, rep["findings"])
            self.assertEqual(rep["warning_count"], 0, rep["findings"])


if __name__ == "__main__":
    unittest.main()
