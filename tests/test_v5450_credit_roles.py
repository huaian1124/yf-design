"""v5.45.0 Pillar 3 tests: ANSI/NISO Z39.104 CRediT 14-Role Author Contribution Engine."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document as DocxDocument

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _credit_roles  # noqa: E402


def _sample_spec() -> dict:
    return {
        "title": "Sample Study Contributions",
        "authors": [
            {
                "name": "Alice Smith",
                "roles": {
                    "Conceptualization": "lead",
                    "methodology": "equal",
                    "Writing - original draft": "lead",
                    "Funding Acquisition": "supporting",
                },
            },
            {
                "name": "Bob Chen",
                "initials": "B.C.",
                "roles": {
                    "data_curation": "lead",
                    "software": "lead",
                    "Formal Analysis": "equal",
                    "writing – review & editing": "equal",
                    "Visualization": "supporting",
                },
            },
            {
                "name": "Carol Diaz",
                "roles": ["Investigation", "Validation", "Resources", "Supervision", "Project administration"],
            },
        ],
    }


class TestV5450CreditRoles(unittest.TestCase):
    def test_all_14_official_roles_present(self) -> None:
        self.assertEqual(len(_credit_roles.CREDIT_ROLES), 14)
        names = {r["name"] for r in _credit_roles.CREDIT_ROLES}
        expected = {
            "Conceptualization",
            "Data curation",
            "Formal analysis",
            "Funding acquisition",
            "Investigation",
            "Methodology",
            "Project administration",
            "Resources",
            "Software",
            "Supervision",
            "Validation",
            "Visualization",
            "Writing – original draft",
            "Writing – review & editing",
        }
        self.assertEqual(names, expected)
        for role in _credit_roles.CREDIT_ROLES:
            self.assertTrue(role["short"])
            self.assertTrue(role["zh"])
            self.assertTrue(role["aliases"])

    def test_alias_normalization_and_validation(self) -> None:
        norm = _credit_roles.normalize_credit_spec(_sample_spec())
        self.assertEqual(len(norm["authors"]), 3)
        self.assertEqual(len(norm["roles_used"]), 14)
        self.assertEqual(norm["authors"][0]["initials"], "A.S.")
        self.assertEqual(norm["authors"][0]["roles"]["Writing – original draft"], "lead")
        self.assertEqual(norm["authors"][1]["roles"]["Writing – review & editing"], "equal")
        self.assertEqual(norm["authors"][1]["roles"]["Data curation"], "lead")
        self.assertEqual(norm["authors"][2]["roles"]["Project administration"], "equal")

        # Unknown role rejected
        with self.assertRaises(ValueError):
            _credit_roles.normalize_credit_spec({
                "authors": [{"name": "Eve", "roles": ["Telepathy"]}],
            })

        # Invalid degree rejected
        with self.assertRaises(ValueError):
            _credit_roles.normalize_credit_spec({
                "authors": [{"name": "Eve", "roles": {"Software": "owner"}}],
            })

    def test_statements_nature_and_elsevier_en_zh(self) -> None:
        spec = _sample_spec()
        nat_en = _credit_roles.format_credit_statement(spec, style="nature", lang="en")
        self.assertIn("Alice Smith:", nat_en)
        self.assertIn("Conceptualization (lead)", nat_en)
        self.assertIn("Writing – original draft (lead)", nat_en)

        els_en = _credit_roles.format_credit_statement(spec, style="elsevier", lang="en")
        self.assertIn("Conceptualization: Alice Smith (lead).", els_en)
        self.assertIn("Software: Bob Chen (lead).", els_en)

        nat_zh = _credit_roles.format_credit_statement(spec, style="nature", lang="zh")
        self.assertIn("Alice Smith：", nat_zh)
        self.assertIn("概念构思（主导）", nat_zh)

        els_zh = _credit_roles.format_credit_statement(spec, style="elsevier", lang="zh")
        self.assertIn("数据整理：Bob Chen（主导）", els_zh)

        with self.assertRaises(ValueError):
            _credit_roles.format_credit_statement(spec, style="ieee", lang="en")
        with self.assertRaises(ValueError):
            _credit_roles.format_credit_statement(spec, style="nature", lang="fr")

    def test_render_matrix_and_layout_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_base = Path(tmp) / "credit_matrix"
            res = _credit_roles.render_credit_matrix(_sample_spec(), out_base, formats=("png", "svg"), dpi=300, lang="en")
            self.assertTrue(res["ok"])
            self.assertEqual(res["layout_audit"]["error_count"], 0, msg=res["layout_audit"])
            png = Path(res["outputs"]["png"])
            svg = Path(res["outputs"]["svg"])
            self.assertTrue(png.is_file())
            self.assertTrue(svg.is_file())
            self.assertGreater(png.stat().st_size, 10000)
            self.assertIn("<svg", svg.read_text(encoding="utf-8"))

    def test_export_bundle_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "bundle"
            res = _credit_roles.export_credit_bundle(_sample_spec(), out_dir, style="elsevier", lang="en")
            self.assertTrue(res["ok"])
            self.assertEqual(res["layout_audit"]["error_count"], 0)

            md = Path(res["files"]["md"])
            tex = Path(res["files"]["tex"])
            docx_p = Path(res["files"]["docx"])
            self.assertTrue(md.is_file())
            self.assertTrue(tex.is_file())
            self.assertTrue(docx_p.is_file())
            self.assertIn("Author Contributions (CRediT)", md.read_text(encoding="utf-8"))
            self.assertIn(r"\begin{tabular}", tex.read_text(encoding="utf-8"))
            self.assertIn(r"\&", tex.read_text(encoding="utf-8"))

            doc = DocxDocument(str(docx_p))
            self.assertGreaterEqual(len(doc.tables), 1)
            self.assertEqual(len(doc.tables[0].columns), 15)

            # CLI smoke test
            spec_path = Path(tmp) / "spec.json"
            cli_out = Path(tmp) / "cli_bundle"
            spec_path.write_text(json.dumps(_sample_spec()), encoding="utf-8")
            rc = _credit_roles.main([str(spec_path), "--out-dir", str(cli_out), "--style", "nature", "--lang", "en"])
            self.assertEqual(rc, 0)
            self.assertTrue((cli_out / "credit_statement.md").is_file())
            self.assertTrue((cli_out / "credit_matrix.png").is_file())


if __name__ == "__main__":
    unittest.main()
