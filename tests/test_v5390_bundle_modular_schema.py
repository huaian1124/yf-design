"""Unit tests for yf-design v5.39.0 Pillar 4: modular _project_bundle & 10-target _spec_schema."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class TestProjectBundleModular(unittest.TestCase):
    def test_subpackage_independent_import(self) -> None:
        import _project_bundle
        from _project_bundle import signoff_report, yaml_config

        self.assertTrue(hasattr(_project_bundle, "parse_simple_yaml"))
        self.assertTrue(hasattr(yaml_config, "dump_simple_yaml"))
        self.assertTrue(hasattr(yaml_config, "validate_bundle_config"))
        self.assertTrue(hasattr(signoff_report, "_compute_artifact_manifest"))
        self.assertTrue(hasattr(signoff_report, "_render_delivery_signoff_html"))

    def test_yaml_roundtrip(self) -> None:
        from _project_bundle.yaml_config import dump_simple_yaml, parse_simple_yaml

        sample = {"project": {"name": "demo", "palette": "academic-paper"}, "enabled": True}
        text = dump_simple_yaml(sample)
        parsed = parse_simple_yaml(text)
        self.assertEqual(parsed, sample)

    def test_project_bundle_line_budget_and_reexports(self) -> None:
        pb_path = SCRIPTS_DIR / "project_bundle.py"
        line_count = len(pb_path.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(
            line_count,
            2250,
            f"project_bundle.py must be <= 2250 lines, got {line_count}",
        )

        import project_bundle

        expected_symbols = (
            "CONFIG_FILENAMES",
            "STAGE_ORDER",
            "STAGE_ALIASES",
            "parse_simple_yaml",
            "dump_simple_yaml",
            "resolve_config_path",
            "load_project_config",
            "validate_bundle_config",
            "_strip_yaml_comment",
            "_split_flow_items",
            "_find_mapping_colon",
            "_unquote_key",
            "_parse_yaml_scalar",
            "_consume_block_scalar",
            "_yaml_quote_str",
            "_resolve_rel",
            "_load_spec_or_inline",
            "_normalize_only_filter",
            "_get_ga_cfg",
            "_stage_is_configured",
            "_compute_artifact_manifest",
            "_format_byte_size",
            "_render_delivery_signoff_html",
        )
        for sym in expected_symbols:
            self.assertTrue(hasattr(project_bundle, sym), f"missing re-export: {sym}")


class TestSpecSchemaTenTargets(unittest.TestCase):
    EXPECTED_TARGETS = (
        "latex",
        "pdf",
        "docx",
        "editorial-chart",
        "figure",
        "bundle",
        "conference-poster",
        "graphical-abstract",
        "storyboard",
        "poster",
    )

    def test_supported_targets_count_and_names(self) -> None:
        import _spec_schema

        self.assertGreaterEqual(len(_spec_schema.SUPPORTED_TARGETS), 10)
        for target in self.EXPECTED_TARGETS:
            self.assertIn(target, _spec_schema.SUPPORTED_TARGETS)

    def test_all_ten_targets_schema_example_validate(self) -> None:
        import _spec_schema

        for target in self.EXPECTED_TARGETS:
            with self.subTest(target=target):
                schema = _spec_schema.get_spec_schema(target)
                self.assertEqual(schema["target"], target)
                self.assertIn("required_fields", schema)
                self.assertIn("optional_fields", schema)

                example = _spec_schema.get_spec_example(target)
                snapshot = copy.deepcopy(example)
                res = _spec_schema.normalize_and_validate_spec(target, example, strict=True)
                self.assertTrue(res["ok"], f"{target} failed: {res['errors']}")
                self.assertEqual(example, snapshot, "input spec must not be mutated")

    def test_new_targets_alias_normalization(self) -> None:
        import _spec_schema

        # conference-poster aliases
        cp_in = {
            "title": "Test Poster",
            "cols": 3,
            "conference": "NeurIPS 2025",
            "affiliations": "Lab A",
            "author": "Alice",
            "sections": [{"heading": "Intro", "column": 1, "paragraphs": ["Body"]}],
        }
        cp_res = _spec_schema.normalize_and_validate_spec("conference-poster", cp_in)
        self.assertTrue(cp_res["ok"], cp_res["errors"])
        self.assertEqual(cp_res["normalized"]["columns"], 3)
        self.assertEqual(cp_res["normalized"]["venue"], "NeurIPS 2025")
        self.assertEqual(cp_res["normalized"]["affiliation"], "Lab A")
        self.assertEqual(cp_res["normalized"]["authors"], ["Alice"])
        self.assertEqual(cp_res["normalized"]["sections"][0]["title"], "Intro")
        self.assertEqual(cp_res["normalized"]["sections"][0]["col"], 1)

        # graphical-abstract aliases
        ga_in = {
            "title": "Test GA",
            "steps": [{"heading": "S1", "label": "Step 1"}],
        }
        ga_res = _spec_schema.normalize_and_validate_spec("graphical-abstract", ga_in)
        self.assertTrue(ga_res["ok"], ga_res["errors"])
        self.assertEqual(ga_res["normalized"]["stages"][0]["title"], "S1")
        self.assertEqual(ga_res["normalized"]["stages"][0]["tag"], "Step 1")

        # storyboard aliases
        sb_in = {
            "cols": 2,
            "subpanels": [{"type": "story_line", "x": "date", "y": ["val"], "data": "a.csv"}],
        }
        sb_res = _spec_schema.normalize_and_validate_spec("storyboard", sb_in)
        self.assertTrue(sb_res["ok"], sb_res["errors"])
        self.assertEqual(sb_res["normalized"]["grid_cols"], 2)
        panel = sb_res["normalized"]["panels"][0]
        self.assertEqual(panel["chart_type"], "story_line")
        self.assertEqual(panel["x_col"], "date")
        self.assertEqual(panel["y_cols"], ["val"])
        self.assertEqual(panel["data_path"], "a.csv")

        # poster aliases
        p_in = {
            "heading": "Launch Event",
            "brand_name": "Studio X",
            "bg_image": "hero.png",
            "author": "Bob",
            "venue": "Beijing",
        }
        p_res = _spec_schema.normalize_and_validate_spec("poster", p_in)
        self.assertTrue(p_res["ok"], p_res["errors"])
        self.assertEqual(p_res["normalized"]["title"], "Launch Event")
        self.assertEqual(p_res["normalized"]["brand"], "Studio X")
        self.assertEqual(p_res["normalized"]["hero_image"], "hero.png")
        self.assertEqual(p_res["normalized"]["authors"], "Bob")
        self.assertEqual(p_res["normalized"]["conference"], "Beijing")


if __name__ == "__main__":
    unittest.main()
