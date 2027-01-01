"""yf-design v5.50.0 Pillar 3: Playwright 元素级 DOM 视觉回归引擎单元测试。"""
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
import visual_diff
from _visual_diff.dom_diff import compare_dom_pages


def _write_page(path: Path, *, h1_color: str = "#1C1E24", btn_ml: int = 0) -> None:
    path.write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DOM VRT Fixture</title>
<style>
  body {{ margin: 0; font-family: Arial, sans-serif; background: #FAF9F6; }}
  header {{ padding: 20px 32px; background: #FFFFFF; }}
  h1 {{ margin: 0 0 12px; font-size: 32px; color: {h1_color}; }}
  button {{ margin-left: {btn_ml}px; padding: 10px 20px; font-size: 16px; background: #1F4E79; color: #FFFFFF; border: 0; border-radius: 6px; }}
</style>
</head>
<body>
  <header>
    <h1 data-testid="hero-title">Welcome Report</h1>
    <button data-testid="cta-btn" type="button">Continue</button>
  </header>
</body>
</html>
""",
        encoding="utf-8",
    )


class DomVrtTests(unittest.TestCase):
    def test_identical_pages_pass_and_report_audits_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base_html = tmp / "base.html"
            curr_html = tmp / "curr.html"
            _write_page(base_html)
            _write_page(curr_html)

            res = compare_dom_pages(base_html, curr_html, tmp / "out")
            self.assertTrue(res["ok"], res["summary"])
            self.assertEqual(res["summary"]["changed"], 0)
            self.assertTrue(Path(res["annotated_png"]).is_file())
            self.assertTrue(Path(res["report_json"]).is_file())
            html_report = Path(res["report_html"])
            self.assertTrue(html_report.is_file())

            audit = ui_audit.audit_paths([html_report])
            self.assertEqual(audit["error_count"], 0, audit["findings"])

    def test_shifted_button_recolored_heading_and_sarif(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base_html = tmp / "base.html"
            curr_html = tmp / "curr.html"
            sarif_path = tmp / "dom_diff.sarif"
            _write_page(base_html, h1_color="#1C1E24", btn_ml=0)
            _write_page(curr_html, h1_color="#B81D24", btn_ml=48)

            res = compare_dom_pages(base_html, curr_html, tmp / "out", sarif_out=sarif_path)
            self.assertFalse(res["ok"])
            by_key = {e["key"]: e for e in res["elements"]}
            self.assertEqual(by_key["testid:cta-btn"]["status"], "layout-shift")
            self.assertGreater(by_key["testid:cta-btn"]["dx"], 40.0)
            self.assertEqual(by_key["testid:hero-title"]["status"], "style-changed")
            self.assertGreater(by_key["testid:hero-title"]["mean_de"], 3.0)

            self.assertTrue(sarif_path.is_file())
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")
            self.assertGreaterEqual(len(sarif["runs"][0]["results"]), 2)

            audit = ui_audit.audit_paths([Path(res["report_html"])])
            self.assertEqual(audit["error_count"], 0, audit["findings"])

    def test_cli_dom_diff_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base_html = tmp / "base.html"
            curr_html = tmp / "curr.html"
            out_dir = tmp / "cli_out"
            _write_page(base_html)
            _write_page(curr_html)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "visual_diff.py"),
                    "dom-diff",
                    str(base_html),
                    str(curr_html),
                    "--out-dir",
                    str(out_dir),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertTrue(hasattr(visual_diff, "compare_dom_pages"))


if __name__ == "__main__":
    unittest.main()
