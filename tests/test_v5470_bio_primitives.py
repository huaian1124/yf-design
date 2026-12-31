"""Unit tests for yf-design v5.47.0 BioRender-grade pure-SVG primitives library."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _bio_primitives as bp


class BioPrimitivesTests(unittest.TestCase):
    def test_categories_and_counts(self) -> None:
        self.assertEqual(
            set(bp.PRIMITIVE_CATEGORIES),
            {"cellular", "molecular", "therapeutics", "organs", "lab"},
        )
        all_names = bp.list_primitives()
        self.assertGreaterEqual(len(all_names), 40)
        self.assertEqual(len(all_names), len(set(all_names)))

        expected_min = {
            "cellular": 8,
            "molecular": 10,
            "therapeutics": 8,
            "organs": 6,
            "lab": 8,
        }
        for cat, count in expected_min.items():
            names = bp.list_primitives(cat)
            self.assertGreaterEqual(len(names), count, msg=f"category {cat}")
            for name in names:
                self.assertIn(name, all_names)

    def test_every_primitive_valid_xml_and_no_external_urls(self) -> None:
        for name in bp.list_primitives():
            svg = bp.get_primitive_svg(name, standalone=True)
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertEqual(root.attrib.get("viewBox"), "0 0 100 100")
            self.assertNotIn("http://example", svg)
            self.assertNotIn("https://", svg)

            embedded = bp.get_primitive_svg(name, x=12, y=24, w=64, h=64, standalone=False)
            emb_root = ET.fromstring(embedded)
            self.assertEqual(emb_root.attrib.get("x"), "12")
            self.assertEqual(emb_root.attrib.get("y"), "24")
            self.assertEqual(emb_root.attrib.get("width"), "64")
            self.assertEqual(emb_root.attrib.get("height"), "64")

            inner = bp.get_primitive_inner(name)
            wrapped = f'<g xmlns="http://www.w3.org/2000/svg">{inner}</g>'
            ET.fromstring(wrapped)

    def test_color_parameterization_and_xml_escaping(self) -> None:
        svg = bp.get_primitive_svg(
            "antibody_y",
            primary="#112233",
            accent="#AA5500",
            fill="#F0F4F8",
            stroke="#001122",
            standalone=True,
        )
        ET.fromstring(svg)
        self.assertIn("#112233", svg)
        self.assertIn("#AA5500", svg)
        self.assertIn("#001122", svg)

        # Ensure quotes/ampersands in theme values are safely XML-escaped
        escaped = bp.get_primitive_svg(
            "dna_helix",
            primary='#123456" data-x="1',
            standalone=True,
        )
        ET.fromstring(escaped)
        self.assertIn("&quot;", escaped)

    def test_unknown_name_and_category_raise(self) -> None:
        with self.assertRaises(ValueError):
            bp.get_primitive_inner("does_not_exist")
        with self.assertRaises(ValueError):
            bp.get_primitive_svg("does_not_exist")
        with self.assertRaises(ValueError):
            bp.list_primitives("unknown_category")

    def test_render_primitive_catalog_svg(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "catalog.svg"
            res = bp.render_primitive_catalog_svg(
                out,
                palette_name="academic-paper",
                cols=8,
            )
            self.assertEqual(res, out)
            self.assertTrue(out.exists())
            content = out.read_text(encoding="utf-8")
            root = ET.fromstring(content)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertIn("40 vector icons", content)
            self.assertIn("Antibody (IgG)", content)
            self.assertIn("CRISPR-Cas9", content)

            with self.assertRaises(ValueError):
                bp.render_primitive_catalog_svg(out, palette_name="nonexistent-palette")
            with self.assertRaises(ValueError):
                bp.render_primitive_catalog_svg(out, cols=0)


if __name__ == "__main__":
    unittest.main()
