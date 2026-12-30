"""v5.39.0 Pillar 3 回归测试：ui_audit 子包拆分与 OASIS SARIF 2.1.0 导出。"""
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

import ui_audit
from _ui_audit import css_health, token_drift


CSS_HEALTH_SYMBOLS = [
    "_CSS_HEALTH_EXTS",
    "_STYLE_BLOCK_RE",
    "_CSS_COMMENT_RE",
    "_SCSS_LINE_COMMENT_RE",
    "_COLOR_HEX_RE",
    "_COLOR_RGB_RE",
    "_COLOR_HSL_RE",
    "_COLOR_OKLCH_RE",
    "_VAR_REF_RE",
    "_PX_LITERAL_RE",
    "_IMPORTANT_RE",
    "_Z_INDEX_INT_RE",
    "_PSEUDO_ELEMS_SINGLE",
    "_collect_css_health_sources",
    "_extract_css_rules",
    "_split_selectors",
    "_compute_selector_specificity",
    "_extract_colors_from_value",
    "_cluster_near_duplicate_colors",
    "_infer_dtcg_type",
    "audit_css_health",
]

TOKEN_DRIFT_SYMBOLS = [
    "_DRIFT_SCAN_EXTS",
    "_DRIFT_SKIP_DIRS",
    "_DTCG_REF_RE",
    "_TOKEN_DEF_SELECTOR_RE",
    "_CSS_CUSTOM_PROP_DEF_RE",
    "_DRIFT_SPACING_TYPE_PROP_RE",
    "_DRIFT_COLOR_TOKEN_RE",
    "_flatten_dtcg_tokens",
    "_resolve_dtcg_aliases",
    "_dtcg_path_to_css_var",
    "_load_baseline_color_tokens",
    "_collect_drift_targets",
    "_nearest_baseline_token",
    "_compute_dtcg_diff",
    "_hex_to_rgb_css",
    "_escape_hex_display",
    "_render_token_drift_html",
    "audit_token_drift",
]


def _assert_valid_sarif_210(testcase: unittest.TestCase, sarif_path: Path, *, require_results: bool = True) -> dict:
    testcase.assertTrue(sarif_path.is_file(), f"SARIF file not created: {sarif_path}")
    data = json.loads(sarif_path.read_text(encoding="utf-8"))
    testcase.assertEqual(data.get("version"), "2.1.0")
    testcase.assertIn("sarif-2.1.0", str(data.get("$schema", "")))
    runs = data.get("runs")
    testcase.assertIsInstance(runs, list)
    testcase.assertGreaterEqual(len(runs), 1)
    run = runs[0]
    testcase.assertIn("tool", run)
    results = run.get("results")
    testcase.assertIsInstance(results, list)
    if require_results:
        testcase.assertGreater(len(results), 0, "Expected at least one SARIF result")
    for idx, res in enumerate(results):
        rule_id = res.get("ruleId")
        level = res.get("level")
        msg_text = (res.get("message") or {}).get("text")
        testcase.assertTrue(isinstance(rule_id, str) and rule_id.strip(), f"result[{idx}] missing ruleId")
        testcase.assertIn(level, {"error", "warning", "note"}, f"result[{idx}] invalid level: {level!r}")
        testcase.assertTrue(isinstance(msg_text, str) and msg_text.strip(), f"result[{idx}] missing message.text")
    return data


class TestV5390UiAuditModularSarif(unittest.TestCase):
    def test_ui_audit_line_count_and_reexports(self) -> None:
        line_count = len(UI_AUDIT_PATH.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(line_count, 1650, f"ui_audit.py line count {line_count} exceeds 1650")

        for sym in CSS_HEALTH_SYMBOLS:
            self.assertTrue(hasattr(ui_audit, sym), f"ui_audit missing css_health symbol: {sym}")
            self.assertIs(getattr(ui_audit, sym), getattr(css_health, sym), f"Mismatch for {sym}")

        for sym in TOKEN_DRIFT_SYMBOLS:
            self.assertTrue(hasattr(ui_audit, sym), f"ui_audit missing token_drift symbol: {sym}")
            self.assertIs(getattr(ui_audit, sym), getattr(token_drift, sym), f"Mismatch for {sym}")

        for core_sym in (
            "audit_paths",
            "audit_file",
            "audit_rendered_html",
            "audit_dtcg_tokens",
            "collect_targets",
            "_finding_to_diagnostic",
            "main",
        ):
            self.assertTrue(hasattr(ui_audit, core_sym), f"ui_audit missing core symbol: {core_sym}")

    def test_cli_sarif_export_on_ai_slop_html(self) -> None:
        slop_html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>AI Slop Demo</title>
  <style>
    body { font-size: 11px; background: linear-gradient(135deg, #6366f1, #a855f7); color: #334155; }
    .btn:focus { outline: none; }
    .card { color: #3b82f6; border-color: #64748b; }
  </style>
</head>
<body>
  <main>
    <h1>Welcome Sarah Chen</h1>
    <img src="hero.png">
    <button class="btn">Click</button>
  </main>
</body>
</html>
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            html_file = tmp_dir / "slop.html"
            sarif_file = tmp_dir / "ui_audit.sarif.json"
            html_file.write_text(slop_html, encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(UI_AUDIT_PATH), str(html_file), "--sarif", str(sarif_file), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertIn(proc.returncode, (0, 1), proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report.get("sarif_out"), str(sarif_file))
            self.assertGreater(len(report.get("findings", [])), 0)

            sarif = _assert_valid_sarif_210(self, sarif_file, require_results=True)
            self.assertEqual(len(sarif["runs"][0]["results"]), len(report["findings"]))

    def test_token_drift_api_and_cli_sarif_export(self) -> None:
        drift_css = """
.card {
  color: #3b82f6;
  background-color: #f8fafc;
  padding: 13px;
  margin-top: 17px;
}
"""
        prev_tokens = {
            "color": {
                "brand": {"$value": "#1f4e79", "$type": "color"},
                "deprecated": {"$value": "#cc3300", "$type": "color"},
            }
        }
        curr_tokens = {
            "color": {
                "brand": {"$value": "#1f4e79", "$type": "color"},
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            css_file = tmp_dir / "drift.css"
            prev_file = tmp_dir / "prev.tokens.json"
            curr_file = tmp_dir / "curr.tokens.json"
            api_sarif = tmp_dir / "drift_api.sarif.json"
            cli_sarif = tmp_dir / "drift_cli.sarif.json"

            css_file.write_text(drift_css, encoding="utf-8")
            prev_file.write_text(json.dumps(prev_tokens), encoding="utf-8")
            curr_file.write_text(json.dumps(curr_tokens), encoding="utf-8")

            api_res = ui_audit.audit_token_drift(
                [css_file],
                tokens_path=curr_file,
                prev_tokens_path=prev_file,
                sarif_out=api_sarif,
            )
            self.assertEqual(api_res.get("sarif_out"), str(api_sarif))
            _assert_valid_sarif_210(self, api_sarif, require_results=True)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(UI_AUDIT_PATH),
                    "token-drift",
                    str(css_file),
                    "--tokens",
                    str(curr_file),
                    "--prev-tokens",
                    str(prev_file),
                    "--sarif",
                    str(cli_sarif),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertIn(proc.returncode, (0, 1), proc.stderr)
            cli_res = json.loads(proc.stdout)
            self.assertEqual(cli_res.get("sarif_out"), str(cli_sarif))
            _assert_valid_sarif_210(self, cli_sarif, require_results=True)


if __name__ == "__main__":
    unittest.main()
