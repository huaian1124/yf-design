"""yf-design v5.47.0 Pillar 4: pathway runtime contract schema & reference doc hygiene tests."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "yf-design" / "scripts"
REFS = ROOT / "yf-design" / "references"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _spec_schema


class TestPathwaySchema(unittest.TestCase):
    EXISTING_TEN = (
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

    def test_01_pathway_registered_and_existing_ten_intact(self) -> None:
        self.assertIn("pathway", _spec_schema.SUPPORTED_TARGETS)
        for target in self.EXISTING_TEN:
            with self.subTest(target=target):
                self.assertIn(target, _spec_schema.SUPPORTED_TARGETS)
                schema = _spec_schema.get_spec_schema(target)
                self.assertEqual(schema["target"], target)
                example = _spec_schema.get_spec_example(target)
                res = _spec_schema.normalize_and_validate_spec(target, example, strict=True)
                self.assertTrue(res["ok"], f"{target} failed: {res['errors']}")

    def test_02_pathway_schema_and_golden_example(self) -> None:
        schema = _spec_schema.get_spec_schema("pathway")
        for key in ("target", "summary", "required_fields", "optional_fields", "aliases", "nested_schemas", "notes"):
            self.assertIn(key, schema)
        self.assertEqual(schema["target"], "pathway")
        for alias_key in ("layers", "elements", "links", "interactions", "edges[].from", "edges[].to"):
            self.assertIn(alias_key, schema["aliases"])

        example = _spec_schema.get_spec_example("pathway")
        snapshot = copy.deepcopy(example)
        self.assertGreaterEqual(len(example["compartments"]), 3)
        self.assertGreaterEqual(len(example["nodes"]), 5)
        self.assertGreaterEqual(len(example["edges"]), 5)

        res = _spec_schema.normalize_and_validate_spec("pathway", example, strict=True)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        self.assertEqual(res["aliases_applied"], [])
        self.assertEqual(example, snapshot, "input example must not be mutated")

    def test_03_pathway_alias_normalization_and_non_destructive(self) -> None:
        raw = {
            "title": "Alias Pathway",
            "layers": [{"id": "cyto", "label": "Cytosol"}],
            "elements": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
            "links": [{"from": "a", "to": "b", "type": "activation"}],
        }
        snapshot = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("pathway", raw)
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(raw, snapshot, "input dict must not be mutated")

        norm = res["normalized"]
        self.assertEqual(len(norm["compartments"]), 1)
        self.assertEqual(len(norm["nodes"]), 2)
        self.assertEqual(norm["edges"][0]["source"], "a")
        self.assertEqual(norm["edges"][0]["target"], "b")
        self.assertNotIn("from", norm["edges"][0])
        self.assertNotIn("to", norm["edges"][0])

        # interactions -> edges
        raw2 = {
            "nodes": [{"id": "x", "label": "X"}, {"id": "y", "label": "Y"}],
            "interactions": [{"from": "x", "to": "y", "type": "inhibition"}],
        }
        res2 = _spec_schema.normalize_and_validate_spec("pathway", raw2)
        self.assertTrue(res2["ok"], res2["errors"])
        self.assertEqual(res2["normalized"]["edges"][0]["source"], "x")
        self.assertEqual(res2["normalized"]["edges"][0]["target"], "y")

        # Canonical keys take precedence over aliases
        raw3 = {
            "nodes": [{"id": "canon", "label": "Canon"}],
            "elements": [{"id": "alias", "label": "Alias"}],
            "edges": [{"source": "s1", "target": "t1", "from": "s2", "to": "t2"}],
        }
        res3 = _spec_schema.normalize_and_validate_spec("pathway", raw3)
        self.assertTrue(res3["ok"], res3["errors"])
        self.assertEqual(res3["normalized"]["nodes"][0]["id"], "canon")
        self.assertEqual(res3["normalized"]["edges"][0]["source"], "s1")
        self.assertEqual(res3["normalized"]["edges"][0]["target"], "t1")

    def test_04_pathway_missing_required_nodes(self) -> None:
        res = _spec_schema.normalize_and_validate_spec("pathway", {"title": "Empty Pathway"})
        self.assertFalse(res["ok"])
        self.assertTrue(any("nodes" in e for e in res["errors"]))

    def test_05_cli_schema_and_example_pathway(self) -> None:
        cli = SCRIPTS / "yf_design.py"
        for flag in ("--schema", "--example"):
            with self.subTest(flag=flag):
                proc = subprocess.run(
                    [sys.executable, str(cli), flag, "pathway"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                payload = json.loads(proc.stdout)
                self.assertIsInstance(payload, dict)
                if flag == "--schema":
                    self.assertEqual(payload["target"], "pathway")
                else:
                    self.assertIn("nodes", payload)
                    self.assertIn("edges", payload)


class TestReferenceDocsHygiene(unittest.TestCase):
    def _check_doc(self, filename: str) -> str:
        path = REFS / filename
        self.assertTrue(path.is_file(), f"missing reference doc: {path}")
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 90, f"{filename} exceeds 90 lines: {len(lines)}")
        fence_count = sum(1 for line in lines if line.strip().startswith("```"))
        self.assertEqual(fence_count % 2, 0, f"{filename} has unbalanced code fences: {fence_count}")
        return text

    def test_image_and_figures_doc(self) -> None:
        text = self._check_doc("image-and-figures.md")
        self.assertIn("pathway_diagram.py", text)
        self.assertIn("_bio_primitives.py", text)
        self.assertIn("graphical-abstract", text)
        self.assertIn("figure_composer.py", text)

    def test_poster_build_doc(self) -> None:
        text = self._check_doc("poster-build.md")
        self.assertIn("pathway_diagram.py", text)
        self.assertIn("_bio_primitives.py", text)
        self.assertIn("graphical-abstract", text)


if __name__ == "__main__":
    unittest.main()
