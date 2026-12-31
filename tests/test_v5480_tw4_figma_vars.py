"""Unit tests for yf-design v5.48.0 Pillar 1: Tailwind CSS v4 @theme inline + OKLCH & Figma Variables round-trip."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _ui_kit.dtcg_compiler import (
    compile_dtcg_tokens,
    export_figma_variables,
    hex_to_oklch_css,
    import_figma_variables,
)


class TestTailwindV4AndFigmaVariables(unittest.TestCase):
    def test_hex_to_oklch_css_conversion(self) -> None:
        white = hex_to_oklch_css("#FFFFFF")
        black = hex_to_oklch_css("#000000")
        brand = hex_to_oklch_css("#1F5E51")
        alpha = hex_to_oklch_css("#1F5E5180")
        self.assertRegex(white, r"^oklch\(100\.00% 0\.0000 0\.00\)$")
        self.assertRegex(black, r"^oklch\(0\.00% 0\.0000 0\.00\)$")
        self.assertRegex(brand, r"^oklch\(\d+\.\d+% \d+\.\d+ \d+\.\d+\)$")
        self.assertIn(" / 0.502)", alpha)

    def test_tailwind_v4_theme_inline_oklch_and_zero_circular_refs(self) -> None:
        dtcg = {
            "color": {
                "brand": {
                    "primary": {
                        "$type": "color",
                        "$value": "#1F5E51",
                        "$description": "Primary brand green",
                        "$extensions": {"mode": {"dark": "#5EEAD4"}},
                    }
                },
                "surface": {
                    "canvas": {
                        "$type": "color",
                        "$value": "#F7F4EE",
                        "$extensions": {"mode": {"dark": "#0F172A"}},
                    }
                },
                "alias": {
                    "cta": {"$type": "color", "$value": "{color.brand.primary}"}
                },
            },
            "spacing": {"card": {"$type": "dimension", "$value": "24px"}},
            "radius": {"card": {"$type": "dimension", "$value": "12px"}},
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5480-tw4-") as td:
            in_p = Path(td) / "tokens.json"
            out_d = Path(td) / "out"
            in_p.write_text(json.dumps(dtcg, ensure_ascii=False, indent=2), encoding="utf-8")

            res = compile_dtcg_tokens(
                in_p,
                out_d,
                brand_name="Celadon",
                formats=("tailwind-v4", "figma"),
                output_references=True,
            )
            self.assertTrue(res["ok"])
            self.assertIn("tailwind-v4", res["files"])
            tw_css = Path(res["files"]["tailwind-v4"]).read_text(encoding="utf-8")
            self.assertIn('@import "tailwindcss";', tw_css)
            self.assertIn("@custom-variant dark", tw_css)
            self.assertIn("@theme inline {", tw_css)
            self.assertIn("oklch(", tw_css)
            self.assertIn('[data-theme="dark"]', tw_css)
            self.assertIn("--color-brand-primary:", tw_css)
            self.assertIn("--spacing-card: 24px;", tw_css)
            self.assertIn("--radius-card: 12px;", tw_css)

            # Assert zero circular self-references (--foo: var(--foo))
            for m in re.finditer(r"(--[a-z0-9-]+)\s*:\s*var\((--[a-z0-9-]+)\)", tw_css):
                self.assertNotEqual(m.group(1), m.group(2), f"Circular var ref: {m.group(0)}")

    def test_figma_variables_lossless_round_trip(self) -> None:
        dtcg = {
            "color": {
                "brand": {
                    "primary": {
                        "$type": "color",
                        "$value": "#1F5E51",
                        "$description": "Primary brand color",
                        "$extensions": {"mode": {"dark": "#5EEAD4"}},
                    }
                },
                "action": {
                    "bg": {"$type": "color", "$value": "{color.brand.primary}"}
                },
            },
            "spacing": {"md": {"$type": "dimension", "$value": "16px"}},
            "font": {"sans": {"$type": "fontFamily", "$value": "Inter, sans-serif"}},
        }
        figma = export_figma_variables(dtcg, collection_name="TestDesign")
        self.assertEqual(figma["schemaVersion"], "1.0")
        self.assertEqual(len(figma["collections"]), 1)
        modes = figma["collections"][0]["modes"]
        self.assertEqual([m["name"] for m in modes], ["Light", "Dark"])

        vars_by_name = {v["name"]: v for v in figma["variables"]}
        primary_v = vars_by_name["color/brand/primary"]
        self.assertEqual(primary_v["resolvedType"], "COLOR")
        self.assertAlmostEqual(primary_v["valuesByMode"]["mode_light"]["r"], 0x1F / 255.0, places=4)
        action_v = vars_by_name["color/action/bg"]
        self.assertEqual(action_v["valuesByMode"]["mode_light"]["type"], "VARIABLE_ALIAS")
        self.assertEqual(action_v["valuesByMode"]["mode_light"]["id"], primary_v["id"])

        reimported = import_figma_variables(figma)
        self.assertEqual(reimported["color"]["brand"]["primary"]["$value"], "#1F5E51")
        self.assertEqual(
            reimported["color"]["brand"]["primary"]["$extensions"]["mode"]["dark"],
            "#5EEAD4",
        )
        self.assertEqual(reimported["color"]["action"]["bg"]["$value"], "{color.brand.primary}")
        self.assertEqual(reimported["spacing"]["md"]["$value"], "16px")
        self.assertEqual(reimported["font"]["sans"]["$value"], "Inter, sans-serif")

    def test_compile_all_formats_backward_compatible(self) -> None:
        dtcg = {
            "color": {
                "light": {"bg": {"$type": "color", "$value": "#FFFFFF"}, "fg": {"$type": "color", "$value": "#111827"}},
                "dark": {"bg": {"$type": "color", "$value": "#0F172A"}, "fg": {"$type": "color", "$value": "#F8FAFC"}},
            }
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5480-all-") as td:
            in_p = Path(td) / "t.json"
            in_p.write_text(json.dumps(dtcg), encoding="utf-8")
            res = compile_dtcg_tokens(in_p, Path(td) / "out", formats="all")
            self.assertTrue(res["ok"])
            for key in ("css", "tailwind", "scss", "figma", "swift", "android"):
                self.assertIn(key, res["files"])
                self.assertTrue(Path(res["files"][key]).is_file())


if __name__ == "__main__":
    unittest.main()
