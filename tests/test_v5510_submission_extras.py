"""v5.51.0 Pillar 4 tests: Cover Letter Generator & Cell Press STAR Methods KRT Engine."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document as DocxDocument
from openpyxl import load_workbook

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _submission_extras  # noqa: E402
import paper_ingest  # noqa: E402


def _sample_cover_spec(venue: str = "nature") -> dict:
    return {
        "venue": venue,
        "title": "Single-Cell Chromatin Remodeling Drives Metabolic Adaptation",
        "article_type": "Article",
        "date": "2026-12-31",
        "authors": ["Alice Smith", "Bob Chen"],
        "corresponding_author": {
            "name": "Dr. Alice Smith",
            "affiliation": "Department of Biology, Example University",
            "email": "alice.smith@example.edu",
            "orcid": "0000-0001-2345-6789",
        },
        "novelty_pitch": "We uncover a conserved chromatin switch that couples nutrient sensing to lineage plasticity.",
        "key_findings": [
            "Single-cell ATAC-seq reveals a 3.4-fold enhancer expansion during adaptation.",
            "Genetic perturbation abolishes metabolic reprogramming in vivo.",
        ],
        "suggested_reviewers": [
            {"name": "Prof. Jane Doe", "affiliation": "State Univ", "email": "jdoe@state.edu", "reason": "Epigenetics expert"},
        ],
        "excluded_reviewers": [
            {"name": "Dr. John Roe", "affiliation": "Other Inst", "reason": "Recent collaborator"},
        ],
        "declarations": {
            "originality": "Original work not submitted elsewhere.",
            "competing_interests": "No competing interests.",
            "data_availability": "GEO: GSE123456.",
            "code_availability": "https://github.com/example/repo",
            "ethics": "Approved under IRB-2026-001.",
        },
    }


def _sample_krt_spec() -> dict:
    return {
        "title": "Key Resources Table",
        "resources": [
            {
                "category": "Antibodies",
                "reagent": "Rabbit anti-H3K27ac",
                "source": "Abcam",
                "identifier": "Cat# ab4729; RRID:AB_2118291",
            },
            {
                "category": "Antibodies",
                "reagent": "Mouse anti-Actin (missing id test)",
                "source": "VendorX",
                "identifier": "UNSPECIFIED",
            },
            {
                "category": "Chemicals, peptides, and recombinant proteins",
                "reagent": "Doxycycline hyclate",
                "source": "Sigma-Aldrich",
                "identifier": "Cat# D9891",
            },
            {
                "category": "Deposited data",
                "reagent": "scATAC-seq raw and processed data",
                "source": "This paper",
                "identifier": "GEO: GSE123456",
            },
            {
                "category": "Deposited data",
                "reagent": "Unregistered table",
                "source": "Internal",
                "identifier": "pending",
            },
            {
                "category": "Software and algorithms",
                "reagent": "Python 3.11 / Scanpy",
                "source": "Wolf et al., 2018",
                "identifier": "DOI: 10.1186/s13059-017-1382-0",
            },
            {
                "category": "Experimental models: Cell lines",
                "reagent": "HEK293T",
                "source": "ATCC",
                "identifier": "Cat# CRL-3216; RRID:CVCL_0063",
            },
            {
                "category": "Experimental models: Cell lines",
                "reagent": "CustomLine",
                "source": "",
                "identifier": "RRID:BADFORMAT",
            },
        ],
    }


class TestV5510SubmissionExtras(unittest.TestCase):
    def test_cover_letter_supported_venues_and_exports(self) -> None:
        self.assertEqual(
            set(_submission_extras.SUPPORTED_COVER_VENUES),
            {"nature", "science", "cell", "nejm", "lancet", "neurips", "cvpr"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            for venue in ("nature", "cell", "neurips", "cvpr"):
                out_dir = Path(tmp) / venue
                res = _submission_extras.build_cover_letter(_sample_cover_spec(venue), out_dir)
                self.assertTrue(res["ok"])
                self.assertEqual(res["venue"], venue)
                for key, ext in (("md", "cover_letter.md"), ("tex", "cover_letter.tex"), ("docx", "cover_letter.docx")):
                    p = Path(res["files"][key])
                    self.assertTrue(p.exists())
                    self.assertEqual(p.name, ext)

                md_text = Path(res["files"]["md"]).read_text(encoding="utf-8")
                self.assertIn("Single-Cell Chromatin Remodeling", md_text)
                self.assertIn("enhancer expansion", md_text)
                self.assertIn("Prof. Jane Doe", md_text)
                self.assertIn("Dr. John Roe", md_text)
                self.assertIn("IRB-2026-001", md_text)

                tex_text = Path(res["files"]["tex"]).read_text(encoding="utf-8")
                self.assertIn(r"\begin{document}", tex_text)
                self.assertIn(r"\end{document}", tex_text)
                self.assertIn("Required Declarations", tex_text)

                doc = DocxDocument(res["files"]["docx"])
                full_text = "\n".join(p.text for p in doc.paragraphs)
                self.assertIn("Single-Cell Chromatin Remodeling", full_text)
                self.assertIn("Dr. Alice Smith", full_text)

    def test_cover_letter_rejects_unknown_venue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                _submission_extras.build_cover_letter(_sample_cover_spec("unknown-journal"), tmp)

    def test_star_methods_krt_exports_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "krt"
            res = _submission_extras.build_star_methods_krt(_sample_krt_spec(), out_dir)
            self.assertTrue(res["ok"])
            self.assertEqual(res["total_resources"], 8)
            self.assertEqual(
                res["categories_present"],
                [
                    "Antibodies",
                    "Chemicals, peptides, and recombinant proteins",
                    "Deposited data",
                    "Experimental models: Cell lines",
                    "Software and algorithms",
                ],
            )
            # Validation warnings should catch missing/malformed RRID, missing source, and missing DOI/accession.
            joined_warn = "\n".join(res["warnings"])
            self.assertIn("Mouse anti-Actin", joined_warn)
            self.assertIn("Unregistered table", joined_warn)
            self.assertIn("missing SOURCE", joined_warn)
            self.assertIn("malformed RRID", joined_warn)

            md_text = Path(res["files"]["md"]).read_text(encoding="utf-8")
            self.assertIn("| REAGENT or RESOURCE | SOURCE | IDENTIFIER |", md_text)
            self.assertIn("**Antibodies**", md_text)
            self.assertIn("RRID:AB_2118291", md_text)

            tex_text = Path(res["files"]["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\midrule", tex_text)
            self.assertIn(r"\bottomrule", tex_text)
            self.assertIn("booktabs", tex_text)

            doc = DocxDocument(res["files"]["docx"])
            self.assertEqual(len(doc.tables), 1)
            table = doc.tables[0]
            self.assertEqual(
                [c.text.strip() for c in table.rows[0].cells],
                ["REAGENT or RESOURCE", "SOURCE", "IDENTIFIER"],
            )
            hdr_xml = table.rows[0]._tr.xml
            self.assertIn("tblHeader", hdr_xml)
            cat_xml = table.rows[1]._tr.xml
            self.assertIn("w:shd", cat_xml)
            self.assertIn("Antibodies", table.rows[1].cells[0].text)

            wb = load_workbook(res["files"]["xlsx"])
            self.assertIn("Key Resources Table", wb.sheetnames)
            self.assertIn("Validation Warnings", wb.sheetnames)
            ws = wb["Key Resources Table"]
            self.assertEqual(
                [ws.cell(1, 1).value, ws.cell(1, 2).value, ws.cell(1, 3).value],
                ["REAGENT or RESOURCE", "SOURCE", "IDENTIFIER"],
            )
            self.assertEqual(ws.cell(2, 1).value, "Antibodies")

    def test_cli_subcommands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cl_spec = tmp_path / "cover.json"
            krt_spec = tmp_path / "krt.json"
            cl_spec.write_text(json.dumps(_sample_cover_spec("science")), encoding="utf-8")
            krt_spec.write_text(json.dumps(_sample_krt_spec()), encoding="utf-8")

            rc_cl = paper_ingest.main([
                "cover-letter",
                str(cl_spec),
                "--out-dir",
                str(tmp_path / "cl_out"),
                "--venue",
                "nejm",
            ])
            self.assertEqual(rc_cl, 0)
            self.assertTrue((tmp_path / "cl_out" / "cover_letter.docx").exists())

            rc_krt = paper_ingest.main([
                "star-methods",
                str(krt_spec),
                "--out-dir",
                str(tmp_path / "krt_out"),
            ])
            self.assertEqual(rc_krt, 0)
            self.assertTrue((tmp_path / "krt_out" / "key_resources_table.xlsx").exists())

    def test_reference_docs_line_budget(self) -> None:
        for rel in ("yf-design/references/docx-paper.md", "yf-design/references/latex-paper.md"):
            doc_path = REPO / rel
            text = doc_path.read_text(encoding="utf-8")
            line_count = len(text.splitlines())
            self.assertLessEqual(line_count, 90, f"{rel} exceeded 90 lines: {line_count}")
            self.assertRegex(text, r"v5\.(5[1-9]|[6-9]\d)\.\d+")
            self.assertIn("cover-letter", text)
            self.assertIn("star-methods", text)


if __name__ == "__main__":
    unittest.main()
