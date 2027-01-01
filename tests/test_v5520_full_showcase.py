"""Tests for yf-design v5.52.0 Pillar 3: Offline Interactive Flagship Full-Capability Showcase Portal."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _ui_kit.full_showcase import (
    DOMAIN_META,
    FLAGSHIP_CAPABILITIES,
    FLAGSHIP_KPIS,
    build_full_showcase_portal,
)
import ui_audit
import yf_design


def _playwright_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401

        return True
    except Exception:
        return False


class TestFullShowcasePortal(unittest.TestCase):
    def test_01_generates_html_and_manifest_with_four_domains_and_16_caps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(Path(td) / "portal")
            self.assertTrue(res["ok"])
            portal_html = Path(res["portal_html"])
            manifest_json = Path(res["manifest_json"])
            self.assertEqual(portal_html.name, "flagship_showcase.html")
            self.assertEqual(manifest_json.name, "showcase_manifest.json")
            self.assertTrue(portal_html.is_file())
            self.assertTrue(manifest_json.is_file())

            manifest = json.loads(manifest_json.read_text(encoding="utf-8"))
            self.assertEqual(manifest["domain_count"], 4)
            self.assertGreaterEqual(manifest["capability_count"], 16)
            self.assertEqual(len(manifest["domains"]), 4)
            self.assertEqual(len(manifest["capabilities"]), len(FLAGSHIP_CAPABILITIES))
            domain_ids = {d["id"] for d in manifest["domains"]}
            self.assertEqual(domain_ids, {"ui", "poster", "brand", "academic"})

    def test_02_zero_external_cdn_links_or_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(td)
            text = Path(res["portal_html"]).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"<script[^>]+src=[\"']https?://", text, re.IGNORECASE))
            self.assertIsNone(re.search(r"<link[^>]+href=[\"']https?://", text, re.IGNORECASE))
            self.assertIsNone(re.search(r"https?://", text, re.IGNORECASE))

    def test_03_ui_audit_passes_with_zero_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(td)
            portal_html = Path(res["portal_html"])
            audit_res = ui_audit.audit_paths([portal_html])
            self.assertEqual(audit_res["error_count"], 0, audit_res["findings"])

    def test_04_semantic_landmarks_and_heading_hierarchy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(td)
            text = Path(res["portal_html"]).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r"<header\b", text)), 1)
            self.assertEqual(len(re.findall(r"<main\b", text)), 1)
            self.assertEqual(len(re.findall(r"<footer\b", text)), 1)
            self.assertIn('<nav class="domain-nav" aria-label="Domain filter">', text)
            self.assertIn('<label class="search-label" for="capabilitySearch">', text)
            self.assertIn('id="themeToggleBtn"', text)
            self.assertIn("td, th {\n  color: var(--fg);\n}", text)

            # Verify no skipped heading levels
            levels = [int(m.group(1)) for m in re.finditer(r"<h([1-6])\b", text)]
            self.assertTrue(levels)
            self.assertEqual(levels[0], 1)
            self.assertEqual(levels.count(1), 1)
            for prev, curr in zip(levels, levels[1:]):
                self.assertLessEqual(curr - prev, 1, f"Skipped heading level: h{prev} -> h{curr}")

    def test_05_kpi_strip_contains_verified_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(td)
            text = Path(res["portal_html"]).read_text(encoding="utf-8")
            expected = (
                "4 Domains",
                "39 CLI Commands",
                "16 Spec Targets",
                "28 A11y Gates",
                "44 Scientific Charts",
                "1,000+ Tests",
            )
            self.assertEqual(tuple(k["value"] for k in FLAGSHIP_KPIS), expected)
            for metric in expected:
                self.assertIn(metric, text)
            self.assertIn("font-variant-numeric: tabular-nums", text)

    def test_06_inline_svg_architecture_and_table_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(td)
            text = Path(res["portal_html"]).read_text(encoding="utf-8")
            self.assertIn('role="img"', text)
            self.assertIn("aria-label=\"yf-design v5.52.0 4-domain architecture diagram", text)
            self.assertIn('width="960" height="320"', text)
            self.assertIn("aspect-ratio: 960 / 320", text)
            self.assertIn("<thead>", text)
            self.assertIn('<th scope="col">Domain</th>', text)
            for dom in DOMAIN_META:
                self.assertIn(f'data-domain="{dom["id"]}"', text)

    def test_07_playwright_interactive_filter_search_and_theme_toggle(self) -> None:
        if not _playwright_available():
            self.skipTest("playwright is not installed in this environment")
        import _common

        with tempfile.TemporaryDirectory() as td:
            res = build_full_showcase_portal(td)
            url = Path(res["portal_html"]).resolve().as_uri()

            with _common.open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 900})
                page.goto(url, wait_until="load")

                # Initial Light mode
                self.assertEqual(page.locator("html").get_attribute("data-theme"), "light")
                light_colors = page.evaluate(
                    "() => ({ bg: getComputedStyle(document.body).backgroundColor, fg: getComputedStyle(document.body).color })"
                )
                self.assertNotEqual(light_colors["bg"], light_colors["fg"])

                # All cards visible initially
                visible_all = page.locator("[data-capability-card]:visible").count()
                self.assertGreaterEqual(visible_all, 16)

                # Click Academic & Charts domain filter tab
                academic_btn = page.locator('button[data-domain="academic"]')
                academic_btn.click()
                self.assertEqual(academic_btn.get_attribute("aria-pressed"), "true")
                self.assertEqual(page.locator('button[data-domain="all"]').get_attribute("aria-pressed"), "false")
                visible_academic = page.locator("[data-capability-card]:visible").count()
                self.assertEqual(visible_academic, 6)

                # Search input filters further
                page.fill("#capabilitySearch", "statcheck")
                visible_search = page.locator("[data-capability-card]:visible").count()
                self.assertEqual(visible_search, 1)

                # Toggle Dark mode
                page.click("#themeToggleBtn")
                self.assertEqual(page.locator("html").get_attribute("data-theme"), "dark")
                dark_colors = page.evaluate(
                    "() => ({ bg: getComputedStyle(document.body).backgroundColor, fg: getComputedStyle(document.body).color })"
                )
                self.assertNotEqual(dark_colors["bg"], light_colors["bg"])
                self.assertNotEqual(dark_colors["bg"], dark_colors["fg"])

    def test_08_cli_showcase_full_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "cli_portal"
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "yf_design.py"), "showcase", str(out_dir), "--full", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr}")
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["domain_count"], 4)
            self.assertGreaterEqual(payload["capability_count"], 16)
            self.assertTrue(Path(payload["portal_html"]).is_file())
            self.assertTrue(Path(payload["manifest_json"]).is_file())

    def test_09_yf_design_command_groups_regression_39(self) -> None:
        all_cmds = [cmd for _, items in yf_design.COMMAND_GROUPS for cmd, _, _ in items]
        self.assertEqual(len(all_cmds), 39)

    def test_10_yf_design_help_and_line_budget(self) -> None:
        cli_path = SCRIPTS_DIR / "yf_design.py"
        lines = cli_path.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 650, f"yf_design.py exceeded 650 lines: {len(lines)}")
        help_text = yf_design.format_help()
        self.assertIn("28 条门禁", help_text)
        self.assertIn("--focus-audit", help_text)


if __name__ == "__main__":
    unittest.main()
