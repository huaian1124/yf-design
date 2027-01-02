"""yf-design v5.54.0 Pillar 4 tests: _html_shell deduplication & deterministic release packaging."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
TOOLS_DIR = REPO_ROOT / "tools"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import _html_shell
import _math_consistency
import _prereview_radar
import _supplementary_builder
import release
import ui_audit


class TestV5540CodeDedupAndZip(unittest.TestCase):
    def test_escape_tex_single_pass_no_double_escape(self) -> None:
        self.assertEqual(_html_shell.escape_tex(r"\lambda"), r"\textbackslash{}lambda")
        self.assertEqual(_html_shell.escape_tex("a_b & c%"), r"a\_b \& c\%")
        self.assertNotIn(r"\{\}", _html_shell.escape_tex(r"\lambda"))
        self.assertNotIn(r"\{\}", _html_shell.escape_tex("a_b"))

    def test_escape_tex_preserving_math(self) -> None:
        out = _html_shell.escape_tex_preserving_math(r"Use $p_i$ with \lambda and 50% rate")
        self.assertIn("$p_i$", out)
        self.assertIn(r"$\lambda$", out)
        self.assertIn(r"50\%", out)

    def test_clean_source_display_strips_paths(self) -> None:
        self.assertEqual(
            _html_shell.clean_source_display(r"C:\Users\dev\AppData\Local\Temp\paper.tex"),
            "paper.tex",
        )
        self.assertEqual(
            _html_shell.clean_source_display("/tmp/pytest-123/manuscript.md"),
            "manuscript.md",
        )
        self.assertEqual(_html_shell.clean_source_display("plain.md"), "plain.md")
        self.assertEqual(_html_shell.clean_source_display(""), "input")

    def test_render_metric_cards_and_header_html(self) -> None:
        cards_html = _html_shell.render_metric_cards_html(
            [{"label": "Score", "value": "92.5", "sub": "Out of 100"}]
        )
        self.assertIn('class="kpi-grid"', cards_html)
        self.assertIn("92.5", cards_html)
        hdr_html = _html_shell.render_report_header_html(
            "Audit Title",
            "Subtitle",
            badge='<span class="badge badge-pass">PASS</span>',
        )
        self.assertIn("Audit Title", hdr_html)
        self.assertIn("yfThemeToggle", hdr_html)
        self.assertIn("td, th { color: var(--fg); }", _html_shell.SHARED_REPORT_CSS)

    def test_modules_import_html_shell_and_audit_html_zero_errors(self) -> None:
        self.assertIs(_math_consistency.SHARED_REPORT_CSS, _html_shell.SHARED_REPORT_CSS)
        self.assertIs(_prereview_radar.SHARED_REPORT_CSS, _html_shell.SHARED_REPORT_CSS)
        self.assertIs(_supplementary_builder._BARE_TEX_MACRO_RE, _html_shell.BARE_TEX_MACRO_RE)
        self.assertIs(_supplementary_builder._INLINE_MATH_SPLIT_RE, _html_shell.INLINE_MATH_SPLIT_RE)

        sample = (
            "# Introduction\n"
            "We define learning rate $\\eta$ as the step size in this study (n = 120).\n"
            "# Methods\n"
            "Statistical analysis used Artificial Intelligence (AI) models.\n"
            "# Results\n"
            "AI achieved Cohen's d = 0.85 (95% CI [0.42, 1.28], p = 0.002) using $\\eta$.\n"
            "# Discussion\n"
            "Data availability: deposited on Zenodo.\n"
            "Code availability: https://github.com/example/repo.\n"
            "Ethics approval: IRB #2026-01. Competing interests: none.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            md_path = tmp_dir / "paper.md"
            md_path.write_text(sample, encoding="utf-8")

            math_html = tmp_dir / "math.html"
            _math_consistency.audit_math_and_acronyms(md_path, out_html=math_html)
            math_audit = ui_audit.audit_paths([math_html])
            math_errors = [i for i in math_audit.get("issues", []) if i.get("severity") == "error"]
            self.assertEqual(math_errors, [], f"math_audit errors: {math_errors}")

            radar_dir = tmp_dir / "radar"
            _prereview_radar.run_prereview_audit(md_path, out_dir=radar_dir)
            radar_html = radar_dir / "prereview_radar.html"
            radar_audit = ui_audit.audit_paths([radar_html])
            radar_errors = [i for i in radar_audit.get("issues", []) if i.get("severity") == "error"]
            self.assertEqual(radar_errors, [], f"radar_audit errors: {radar_errors}")

    def test_supplementary_builder_tex_and_docx(self) -> None:
        self.assertEqual(_supplementary_builder._escape_tex(r"\lambda"), r"\textbackslash{}lambda")
        self.assertIn(
            r"$\lambda$",
            _supplementary_builder._escape_tex_preserving_math(r"where \lambda controls decay"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            spec = {
                "title": "Demo SI",
                "authors": "A. Author",
                "venue": "Nature",
                "notes": [{"id": "S1", "title": "Note S1", "body": "Details with 50% rate."}],
                "tables": [
                    {
                        "id": "S1",
                        "caption": "Metrics",
                        "headers": ["Model", "AUROC"],
                        "rows": [["Baseline", "0.81"]],
                    }
                ],
                "equations": [{"id": "S1", "latex": r"y = \lambda x", "where": r"\lambda is weight"}],
            }
            res = _supplementary_builder.build_supplementary_pack(spec, out_dir=out_dir)
            self.assertTrue(Path(res["tex_path"]).is_file())
            self.assertTrue(Path(res["docx_path"]).is_file())
            tex_text = Path(res["tex_path"]).read_text(encoding="utf-8")
            self.assertNotIn(r"\{\}", tex_text)

    def test_release_build_zip_deterministic_and_max_compressed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            zip1, sha1 = release.build_zip(tmp_dir / "a" / "yf-design.zip")
            zip2, sha2 = release.build_zip(tmp_dir / "b" / "yf-design.zip")
            self.assertEqual(sha1, sha2)
            self.assertTrue(zip1.is_file() and zip2.is_file())
            with zipfile.ZipFile(zip1, "r") as zf:
                infos = zf.infolist()
                self.assertGreater(len(infos), 0)
                self.assertTrue(all(info.date_time == (2026, 1, 1, 0, 0, 0) for info in infos))

    def test_release_hygiene_only_compact_output(self) -> None:
        script = TOOLS_DIR / "release.py"
        full_proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(script), "--hygiene-only"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        compact_proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(script), "--hygiene-only", "--compact"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(full_proc.returncode, 0, full_proc.stderr)
        self.assertEqual(compact_proc.returncode, 0, compact_proc.stderr)
        compact_out = compact_proc.stdout.strip()
        self.assertEqual(len(compact_out.splitlines()), 1)
        self.assertLess(len(compact_out), 400)
        self.assertGreaterEqual(len(full_proc.stdout) / max(len(compact_out), 1), 5.0)
        data = json.loads(compact_out)
        for key in (
            "ok",
            "version",
            "skill_md_lines",
            "skill_md_chars",
            "est_total_tokens",
            "broken_links_count",
            "missing_scripts_count",
        ):
            self.assertIn(key, data)


if __name__ == "__main__":
    unittest.main()
