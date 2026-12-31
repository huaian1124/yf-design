"""v5.48.0 Pillar 3 tests: R26 target size, R27 focus appearance, R28 CLS risk."""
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

from _ui_audit.wcag22 import WCAG22_DOM_PROBE_JS, audit_wcag22, evaluate_wcag22_dom_probe


class TestV5480Wcag22R26R28(unittest.TestCase):
    def test_ui_audit_line_count_guard(self) -> None:
        line_count = len(UI_AUDIT_PATH.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(line_count, 1650, f"ui_audit.py line count {line_count} exceeds 1650")
        self.assertIn("smallTargets", WCAG22_DOM_PROBE_JS)
        self.assertIn("clsMedia", WCAG22_DOM_PROBE_JS)

    def test_r26_catches_small_controls_and_exempts_inline_links(self) -> None:
        html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>R26 Test</title>
  <style>
    .tiny-btn { }
    button.icon-btn { width: 18px; height: 18px; }
    input[type="checkbox"] { width: 16px; height: 16px; }
    [role="button"] { height: 20px; }
    a.btn { width: 22px; height: 22px; }
    p a { width: 12px; height: 12px; }
    li a { width: 12px; height: 12px; }
    td a { width: 12px; height: 12px; }
  </style>
</head>
<body>
  <main>
    <h1>Controls</h1>
    <button type="button" style="width: 16px; height: 16px;">X</button>
    <p>Read the <a href="#more" style="width: 10px; height: 10px;">inline prose link</a> here.</p>
    <ul><li><a href="#item">List link</a></li></ul>
    <table><tr><td><a href="#cell">Cell link</a></td></tr></table>
    <button type="button" style="width: 32px; height: 32px;">OK</button>
  </main>
</body>
</html>
"""
        findings = audit_wcag22(html, "r26.html", is_html=True)
        r26 = [f for f in findings if f["code"] == "R26-TARGET-SIZE"]
        # 4 CSS rules + 1 inline button = 5 errors; prose links exempt
        self.assertEqual(len(r26), 5)
        for item in r26:
            self.assertEqual(item["rule"], "26")
            self.assertEqual(item["severity"], "error")
            self.assertNotIn("p a", item["evidence"])
            self.assertNotIn("li a", item["evidence"])
            self.assertNotIn("td a", item["evidence"])

    def test_r27_focus_appearance_error_warning_and_exemptions(self) -> None:
        css = """
button:focus { outline: none; }
.link:focus-visible { outline: 0; }
.thin:focus-visible { outline: 1px solid #123456; }
.shadow-ok:focus-visible { outline: none; box-shadow: 0 0 0 3px #123456; }
.thick-ok:focus-visible { outline: 2px solid #123456; }
button:focus:not(:focus-visible) { outline: none; }
"""
        findings = audit_wcag22(css, "focus.css", is_html=False)
        r27 = [f for f in findings if f["code"] == "R27-FOCUS-APPEARANCE"]
        errs = [f for f in r27 if f["severity"] == "error"]
        warns = [f for f in r27 if f["severity"] == "warning"]
        self.assertEqual(len(errs), 2)
        self.assertEqual(len(warns), 1)
        for item in r27:
            self.assertEqual(item["rule"], "27")

    def test_r28_cls_media_and_font_face(self) -> None:
        html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>R28 Test</title>
  <style>
    @font-face { font-family: "NoDisplay"; src: url("a.woff2") format("woff2"); }
    @font-face { font-family: "BlockDisplay"; src: url("b.woff2") format("woff2"); font-display: block; }
    @font-face { font-family: "SwapDisplay"; src: url("c.woff2") format("woff2"); font-display: swap; }
    .hero-img { aspect-ratio: 16 / 9; }
  </style>
</head>
<body>
  <main>
    <img src="bad.jpg" alt="Missing dims">
    <video src="bad.mp4"></video>
    <iframe src="https://example.com" title="embed"></iframe>
    <img src="good-wh.jpg" width="640" height="360" alt="Good WH">
    <img src="good-ar.jpg" class="hero-img" alt="Good AR">
    <img src="good-inline-ar.jpg" style="aspect-ratio: 4 / 3;" alt="Good inline AR">
    <img src="hidden.jpg" hidden alt="Hidden">
    <img src="aria-hidden.jpg" aria-hidden="true" alt="">
    <svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6"/></svg>
  </main>
</body>
</html>
"""
        findings = audit_wcag22(html, "r28.html", is_html=True)
        r28_err = [f for f in findings if f["code"] == "R28-CLS-RISK" and f["severity"] == "error"]
        r28_warn = [f for f in findings if f["code"] == "R28-CLS-RISK" and f["severity"] == "warning"]
        self.assertEqual(len(r28_err), 3)
        self.assertEqual(len(r28_warn), 2)
        for item in r28_err + r28_warn:
            self.assertEqual(item["rule"], "28")

    def test_clean_html_passes_zero_wcag22_findings(self) -> None:
        clean = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Clean Page</title>
  <style>
    @font-face { font-family: "BodyFont"; src: url("body.woff2"); font-display: swap; }
    button { min-width: 32px; min-height: 32px; }
    :focus-visible { outline: 3px solid #1a56db; outline-offset: 2px; }
    .card-img { aspect-ratio: 16 / 9; }
  </style>
</head>
<body>
  <main>
    <h1>Clean Page</h1>
    <p>See <a href="#docs">documentation</a> for details.</p>
    <img src="card.jpg" class="card-img" alt="Card preview">
    <img src="thumb.jpg" width="120" height="80" alt="Thumbnail">
    <button type="button">Continue</button>
  </main>
</body>
</html>
"""
        self.assertEqual(audit_wcag22(clean, "clean.html", is_html=True), [])

    def test_dom_probe_evaluator(self) -> None:
        probe = {
            "smallTargets": [{"tag": "button", "text": "x", "w": 16, "h": 16}],
            "clsMedia": [{"tag": "img", "src": "pic.png"}],
        }
        focus_steps = [
            {"tag": "button", "text": "Go", "outlineStyle": "none", "outlineWidth": "0px", "boxShadow": "none"},
            {"tag": "a", "text": "Thin", "outlineStyle": "solid", "outlineWidth": "1px", "boxShadow": "none"},
            {"tag": "button", "text": "Ok", "outlineStyle": "solid", "outlineWidth": "3px", "boxShadow": "none"},
        ]
        findings = evaluate_wcag22_dom_probe(probe, "page.html", focus_steps=focus_steps)
        codes = [(f["code"], f["severity"]) for f in findings]
        self.assertIn(("R26-TARGET-SIZE", "error"), codes)
        self.assertIn(("R28-CLS-RISK", "error"), codes)
        self.assertIn(("R27-FOCUS-APPEARANCE", "error"), codes)
        self.assertIn(("R27-FOCUS-APPEARANCE", "warning"), codes)
        self.assertEqual(len(findings), 4)

    def test_sarif_export_includes_r26_r27_r28(self) -> None:
        html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>SARIF WCAG 2.2</title>
  <style>
    @font-face { font-family: "NoDisp"; src: url("f.woff2"); }
    button:focus { outline: none; }
    button { width: 16px; height: 16px; }
  </style>
</head>
<body>
  <main>
    <h1>Audit Me</h1>
    <img src="missing.jpg" alt="Missing dimensions">
    <button type="button">x</button>
  </main>
</body>
</html>
"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            html_file = tmp / "wcag22.html"
            sarif_file = tmp / "wcag22.sarif.json"
            html_file.write_text(html, encoding="utf-8")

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
            self.assertIn("R26-TARGET-SIZE", codes)
            self.assertIn("R27-FOCUS-APPEARANCE", codes)
            self.assertIn("R28-CLS-RISK", codes)

            sarif = json.loads(sarif_file.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertIn("sarif-2.1.0", str(sarif.get("$schema", "")))
            rule_ids = {r["ruleId"] for r in sarif["runs"][0]["results"]}
            self.assertIn("R26-TARGET-SIZE", rule_ids)
            self.assertIn("R27-FOCUS-APPEARANCE", rule_ids)
            self.assertIn("R28-CLS-RISK", rule_ids)


if __name__ == "__main__":
    unittest.main()
