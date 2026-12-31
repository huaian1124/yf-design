"""Tests for yf-design v5.48.0 Pillar 2: Shadcn Registry JSON & @container exporter."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _ui_kit.registry import (
    DEFAULT_REGISTRY_COMPONENTS,
    REGISTRY_ITEM_SCHEMA_URL,
    REGISTRY_SCHEMA_URL,
    build_shadcn_registry,
)
import ui_audit
import ui_kit


class TestShadcnRegistryExporter(unittest.TestCase):
    def test_01_registry_and_all_six_item_schemas(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "reg"
            res = build_shadcn_registry(out_dir, palette_name="celadon-craft", brand="yf-design")
            self.assertTrue(res["ok"])
            self.assertEqual(
                tuple(res["components"]),
                ("button", "card", "badge", "input", "dialog", "metric-card"),
            )

            reg_path = Path(res["files"]["registry_json"])
            self.assertTrue(reg_path.is_file())
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            self.assertEqual(reg["$schema"], REGISTRY_SCHEMA_URL)
            self.assertEqual(reg["name"], "yf-design")
            self.assertEqual(len(reg["items"]), 6)

            for name in DEFAULT_REGISTRY_COMPONENTS:
                item_path = out_dir / "items" / f"{name}.json"
                self.assertTrue(item_path.is_file(), f"Missing {item_path}")
                item = json.loads(item_path.read_text(encoding="utf-8"))
                self.assertEqual(item["$schema"], REGISTRY_ITEM_SCHEMA_URL)
                self.assertEqual(item["name"], name)
                self.assertEqual(item["type"], "registry:ui")
                self.assertIn("files", item)
                self.assertGreaterEqual(len(item["files"]), 2)

                css_vars = item["cssVars"]
                self.assertEqual(set(css_vars.keys()), {"theme", "light", "dark"})
                for mode in ("light", "dark"):
                    self.assertIn("background", css_vars[mode])
                    self.assertIn("foreground", css_vars[mode])
                    for tok, val in css_vars[mode].items():
                        self.assertRegex(
                            val,
                            r"^oklch\(\d+\.\d+\s+\d+\.\d+\s+\d+\.\d+\)$",
                            f"{name}.{mode}.{tok} must use oklch(): {val}",
                        )

    def test_02_container_queries_in_adaptive_components(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "reg_cq"
            build_shadcn_registry(out_dir)
            for name in ("card", "metric-card", "dialog"):
                item = json.loads((out_dir / "items" / f"{name}.json").read_text(encoding="utf-8"))
                css_entry = next(f for f in item["files"] if f["path"].endswith(".css"))
                css_text = css_entry["content"]
                self.assertIn("container-type: inline-size", css_text, name)
                self.assertRegex(css_text, r"@container\s*\(\s*min-width:\s*\d+px\s*\)", name)

    def test_03_preview_html_offline_and_static_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "reg_preview"
            res = build_shadcn_registry(out_dir, seed="#2B5B4E", seed_scheme="tonal", brand="Celadon UI")
            preview_path = Path(res["files"]["preview_html"])
            self.assertTrue(preview_path.is_file())
            text = preview_path.read_text(encoding="utf-8")

            self.assertIsNone(re.search(r"https?://", text), "Found external URL in registry-preview.html")
            self.assertIn("260px", text)
            self.assertIn("640px", text)
            self.assertIn("container-type: inline-size", text)
            self.assertIn("@container", text)
            self.assertIn("<main", text)
            self.assertIn("<nav", text)
            self.assertIn(":focus-visible", text)
            self.assertIn("yfThemeToggle", text)

            audit_res = ui_audit.audit_paths([preview_path])
            self.assertEqual(audit_res["error_count"], 0, audit_res["findings"])

    def test_04_cli_registry_subcommand_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "reg_cli"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_kit.main([
                    "registry",
                    "--out-dir",
                    str(out_dir),
                    "--palette",
                    "celadon-craft",
                    "--seed",
                    "#234B8E",
                    "--brand",
                    "StudioKit",
                    "--components",
                    "button,card,metric-card",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["brand"], "StudioKit")
            self.assertEqual(payload["seed"], "#234B8E")
            self.assertEqual(payload["components"], ["button", "card", "metric-card"])
            self.assertTrue((out_dir / "registry.json").is_file())
            self.assertTrue((out_dir / "registry-preview.html").is_file())
            self.assertTrue((out_dir / "items" / "metric-card.json").is_file())


if __name__ == "__main__":
    unittest.main()
