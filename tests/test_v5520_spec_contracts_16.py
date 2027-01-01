"""yf-design v5.52.0 Pillar 1: 16-target declarative Spec contract tests."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _spec_schema

NEW_FIVE = (
    "supplementary",
    "cover-letter",
    "star-methods",
    "multi-brand",
    "spot-prepress",
)

EXISTING_ELEVEN = (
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
    "pathway",
)


class TestV5520SpecContracts16(unittest.TestCase):
    def test_01_supported_targets_count_is_16(self) -> None:
        self.assertEqual(len(_spec_schema.SUPPORTED_TARGETS), 16)
        for target in EXISTING_ELEVEN + NEW_FIVE:
            self.assertIn(target, _spec_schema.SUPPORTED_TARGETS)

    def test_02_all_16_targets_schema_structure(self) -> None:
        required_keys = (
            "target",
            "summary",
            "required_fields",
            "optional_fields",
            "aliases",
            "nested_schemas",
            "notes",
        )
        for target in _spec_schema.SUPPORTED_TARGETS:
            with self.subTest(target=target):
                schema = _spec_schema.get_spec_schema(target)
                self.assertEqual(schema["target"], target)
                for key in required_keys:
                    self.assertIn(key, schema)

    def test_03_all_16_golden_examples_validate_strict_non_mutating(self) -> None:
        for target in _spec_schema.SUPPORTED_TARGETS:
            with self.subTest(target=target):
                example = _spec_schema.get_spec_example(target)
                snapshot = copy.deepcopy(example)
                res = _spec_schema.normalize_and_validate_spec(target, example, strict=True)
                self.assertTrue(res["ok"], f"{target} failed strict validation: {res['errors']}")
                self.assertEqual(res["errors"], [])
                self.assertEqual(res["aliases_applied"], [])
                self.assertEqual(example, snapshot, f"{target} example was mutated")

    def test_04_supplementary_alias_normalization(self) -> None:
        raw = {
            "title": "SI Alias Check",
            "author": "Alice Wang",
            "si_figures": [{"id": "S1", "caption": "QC plot", "path": ""}],
            "si_tables": [{"id": "S1", "caption": "Metrics", "columns": ["A", "B"], "rows": [["1", "2"]]}],
            "si_notes": [{"id": "S1", "title": "Protocol", "body": "Details."}],
            "si_equations": [{"id": "S1", "tex": r"x = y + 1"}],
        }
        snap = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("supplementary", raw)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(raw, snap)
        norm = res["normalized"]
        self.assertEqual(norm["authors"], ["Alice Wang"])
        self.assertEqual(len(norm["figures"]), 1)
        self.assertEqual(norm["tables"][0]["headers"], ["A", "B"])
        self.assertEqual(len(norm["notes"]), 1)
        self.assertEqual(norm["equations"][0]["expr"], r"x = y + 1")

        # Canonical keys win over aliases
        canon = {
            "title": "Precedence",
            "figures": [{"id": "S1", "caption": "Canon"}],
            "si_figures": [{"id": "S2", "caption": "Alias"}],
        }
        res_c = _spec_schema.normalize_and_validate_spec("supplementary", canon)
        self.assertTrue(res_c["ok"])
        self.assertEqual(res_c["normalized"]["figures"][0]["caption"], "Canon")

    def test_05_cover_letter_alias_normalization(self) -> None:
        raw = {
            "manuscript_title": "Single-Cell Dynamics",
            "manuscript_type": "Research Article",
            "significance": "Major conceptual advance.",
            "author": "Dr. Li",
        }
        snap = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("cover-letter", raw)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(raw, snap)
        norm = res["normalized"]
        self.assertEqual(norm["title"], "Single-Cell Dynamics")
        self.assertEqual(norm["article_type"], "Research Article")
        self.assertEqual(norm["novelty_pitch"], "Major conceptual advance.")
        self.assertEqual(norm["authors"], ["Dr. Li"])

    def test_06_star_methods_alias_normalization(self) -> None:
        raw = {
            "items": [
                {
                    "category": "Antibodies",
                    "resource": "Anti-GFP",
                    "vendor": "Abcam",
                    "id": "Cat# ab290; RRID:AB_303395",
                },
            ],
        }
        snap = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("star-methods", raw)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(raw, snap)
        entry = res["normalized"]["resources"][0]
        self.assertEqual(entry["reagent"], "Anti-GFP")
        self.assertEqual(entry["source"], "Abcam")
        self.assertEqual(entry["identifier"], "Cat# ab290; RRID:AB_303395")

    def test_07_multi_brand_alias_normalization(self) -> None:
        raw = {
            "themes": [
                {"id": "brand-a", "name": "Brand A", "seed": "#1F5E51"},
                {"id": "brand-b", "name": "Brand B", "seed": "#B45309"},
            ],
        }
        snap = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("multi-brand", raw)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(raw, snap)
        self.assertEqual(len(res["normalized"]["brands"]), 2)
        self.assertNotIn("themes", res["normalized"])

    def test_08_spot_prepress_alias_normalization(self) -> None:
        raw = {
            "source": "poster.png",
            "intent": "FOGRA39",
            "spot_regions": [
                {"spot": "Spot-Foil-Gold", "type": "rect", "x": 0.1, "y": 0.1, "w": 0.5, "h": 0.2},
            ],
        }
        snap = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("spot-prepress", raw)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(raw, snap)
        norm = res["normalized"]
        self.assertEqual(norm["src"], "poster.png")
        self.assertEqual(norm["pdfx_intent"], "FOGRA39")
        self.assertEqual(norm["regions"][0]["channel"], "Spot-Foil-Gold")
        self.assertEqual(norm["regions"][0]["shape"], "rect")

    def test_09_supplementary_missing_required_and_typo_suggestion(self) -> None:
        res = _spec_schema.normalize_and_validate_spec("supplementary", {"tittel": "Bad"}, strict=True)
        self.assertFalse(res["ok"])
        self.assertTrue(any("title" in e for e in res["errors"]))
        self.assertTrue(any("did you mean 'title'" in w for w in res["warnings"]))

    def test_10_cover_letter_missing_required_and_typo_suggestion(self) -> None:
        res = _spec_schema.normalize_and_validate_spec("cover-letter", {"tittel": "Bad"}, strict=True)
        self.assertFalse(res["ok"])
        self.assertTrue(any("title" in e for e in res["errors"]))
        self.assertTrue(any("did you mean 'title'" in w for w in res["warnings"]))

    def test_11_star_methods_missing_required_and_typo_suggestion(self) -> None:
        res = _spec_schema.normalize_and_validate_spec("star-methods", {"resouces": []}, strict=True)
        self.assertFalse(res["ok"])
        self.assertTrue(any("resources" in e for e in res["errors"]))
        self.assertTrue(any("did you mean 'resources'" in w for w in res["warnings"]))

    def test_12_multi_brand_min_two_and_typo_suggestion(self) -> None:
        res = _spec_schema.normalize_and_validate_spec(
            "multi-brand",
            {"brands": [{"id": "only-one", "seed": "#1F5E51"}], "tittel": "X"},
            strict=True,
        )
        self.assertFalse(res["ok"])
        self.assertTrue(any("brands" in e for e in res["errors"]))
        self.assertTrue(any("did you mean 'title'" in w for w in res["warnings"]))

    def test_13_spot_prepress_missing_required_and_typo_suggestion(self) -> None:
        res = _spec_schema.normalize_and_validate_spec("spot-prepress", {"regons": []}, strict=True)
        self.assertFalse(res["ok"])
        self.assertTrue(any("regions" in e for e in res["errors"]))
        self.assertTrue(any("did you mean 'regions'" in w for w in res["warnings"]))

    def test_14_downstream_supplementary_executes(self) -> None:
        import _supplementary_builder

        spec = _spec_schema.get_spec_example("supplementary")
        with tempfile.TemporaryDirectory(prefix="yf-v5520-si-") as td:
            res = _supplementary_builder.build_supplementary_pack(spec, td, build_docx=True, compile_pdf=False)
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["tex_path"]).is_file())
            self.assertTrue(Path(res["manifest_path"]).is_file())
            if res.get("docx_path"):
                self.assertTrue(Path(res["docx_path"]).is_file())

    def test_15_downstream_cover_letter_executes(self) -> None:
        import _submission_extras

        spec = _spec_schema.get_spec_example("cover-letter")
        with tempfile.TemporaryDirectory(prefix="yf-v5520-cl-") as td:
            res = _submission_extras.build_cover_letter(spec, td)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["warnings"], [])
            for fp in res["files"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

    def test_16_downstream_star_methods_executes(self) -> None:
        import _submission_extras

        spec = _spec_schema.get_spec_example("star-methods")
        with tempfile.TemporaryDirectory(prefix="yf-v5520-krt-") as td:
            res = _submission_extras.build_star_methods_krt(spec, td)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["warnings"], [])
            self.assertEqual(res["total_resources"], 4)
            for fp in res["files"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

    def test_17_downstream_multi_brand_executes(self) -> None:
        from _ui_kit.multi_brand import build_multi_brand_matrix

        spec = _spec_schema.get_spec_example("multi-brand")
        with tempfile.TemporaryDirectory(prefix="yf-v5520-mb-") as td:
            res = build_multi_brand_matrix(spec["brands"], td)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["brand_count"], 3)
            self.assertTrue(Path(res["files"]["tokens_css"]).is_file())
            self.assertTrue(Path(res["files"]["contrast_matrix_json"]).is_file())
            self.assertTrue(Path(res["files"]["preview_html"]).is_file())
            for dtcg in res["files"]["brand_dtcg_json"].values():
                self.assertTrue(Path(dtcg).is_file())

    def test_18_downstream_spot_prepress_executes(self) -> None:
        from PIL import Image
        from _poster_factory.spot_prepress import build_spot_overprint_pdf, inspect_spot_channels

        spec = _spec_schema.get_spec_example("spot-prepress")
        with tempfile.TemporaryDirectory(prefix="yf-v5520-spot-") as td:
            out_dir = Path(td)
            src_png = out_dir / "base.png"
            Image.new("RGB", (600, 800), (245, 245, 240)).save(str(src_png), format="PNG", dpi=(150, 150))
            out_pdf = out_dir / "spot.pdf"
            proof_png = out_dir / "proof.png"
            res = build_spot_overprint_pdf(
                src_png,
                spec["regions"],
                out_pdf,
                bleed_mm=spec["bleed_mm"],
                proof_png=proof_png,
                pdfx_intent=spec["pdfx_intent"],
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(out_pdf.is_file() and out_pdf.stat().st_size > 0)
            self.assertTrue(proof_png.is_file() and proof_png.stat().st_size > 0)
            insp = inspect_spot_channels(out_pdf)
            self.assertTrue(insp["ok"])
            self.assertIn("Spot-Foil-Gold", insp["channels"])
            self.assertIn("Spot-UV", insp["channels"])

    def test_19_cli_schema_and_example_for_new_targets(self) -> None:
        cli = SCRIPTS / "yf_design.py"
        for target in NEW_FIVE:
            for flag in ("--schema", "--example"):
                with self.subTest(target=target, flag=flag):
                    proc = subprocess.run(
                        [sys.executable, str(cli), flag, target],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=30,
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    payload = json.loads(proc.stdout)
                    self.assertIsInstance(payload, dict)
                    if flag == "--schema":
                        self.assertEqual(payload["target"], target)


if __name__ == "__main__":
    unittest.main()
