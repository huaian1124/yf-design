"""yf-design v5.44.0 Pillar 1 unit tests: Pure-Python Manuscript Diff Engine."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from docx import Document
from docx.oxml import parse_xml

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _revision_diff as revision_diff

OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _add_omml_paragraph(doc: Document, text_before: str, math_text: str, text_after: str = "") -> None:
    p = doc.add_paragraph()
    if text_before:
        p.add_run(text_before)
    omath = parse_xml(
        f'<m:oMath xmlns:m="{OMML_NS}"><m:r><m:t>{math_text}</m:t></m:r></m:oMath>'
    )
    p._p.append(omath)
    if text_after:
        p.add_run(text_after)


class TestV5440RevisionDiff(unittest.TestCase):
    def test_latex_diff_macros_no_duplicate_packages_and_math_protection(self) -> None:
        old_tex = (
            r"\documentclass{article}" "\n"
            r"\usepackage{amsmath}" "\n"
            r"\usepackage{xcolor}" "\n"
            r"\begin{document}" "\n"
            r"\section{Introduction}" "\n"
            r"This baseline model achieves good accuracy with $E = mc^2$ and \cite{smith2023}." "\n"
            r"The formula \[a^2 + b^2 = c^2\] stays unchanged." "\n"
            r"\begin{equation}" "\n"
            r"y = W x + b" "\n"
            r"\end{equation}" "\n"
            r"\section{Method}" "\n"
            r"We evaluate legacy features on small datasets." "\n"
            r"\end{document}" "\n"
        )
        new_tex = (
            r"\documentclass{article}" "\n"
            r"\usepackage{amsmath}" "\n"
            r"\usepackage{xcolor}" "\n"
            r"\begin{document}" "\n"
            r"\section{Introduction}" "\n"
            r"This proposed model achieves superior accuracy with $E = mc^2$ and \cite{smith2023}." "\n"
            r"The formula \[a^2 + b^2 = c^2\] stays unchanged." "\n"
            r"\begin{equation}" "\n"
            r"y = W x + b" "\n"
            r"\end{equation}" "\n"
            r"\section{Method}" "\n"
            r"We evaluate adaptive features on large benchmarks." "\n"
            r"\end{document}" "\n"
        )
        res = revision_diff.diff_latex_source(old_tex, new_tex)
        self.assertTrue(res["ok"])
        diff_tex = res["diff_tex"]

        # Macros injected, xcolor NOT duplicated
        self.assertIn(r"\providecommand{\yfadd}", diff_tex)
        self.assertIn(r"\providecommand{\yfdel}", diff_tex)
        self.assertEqual(diff_tex.count(r"\usepackage{xcolor}"), 1)
        self.assertEqual(diff_tex.count(r"\usepackage[normalem]{ulem}"), 1)

        # Prose changes marked with \yfdel / \yfadd
        self.assertIn(r"\yfdel{baseline}", diff_tex)
        self.assertIn(r"\yfadd{proposed}", diff_tex)
        self.assertIn(r"\yfdel{good}", diff_tex)
        self.assertIn(r"\yfadd{superior}", diff_tex)

        # Unchanged math and citations stay untouched
        self.assertIn(r"$E = mc^2$", diff_tex)
        self.assertIn(r"\cite{smith2023}", diff_tex)
        self.assertIn(r"\[a^2 + b^2 = c^2\]", diff_tex)
        self.assertIn(r"\begin{equation}", diff_tex)

        # Section-grouped summary
        self.assertGreater(res["added_tokens"], 0)
        self.assertGreater(res["deleted_tokens"], 0)
        self.assertGreaterEqual(len(res["sections"]), 2)
        sec_names = [s["section"] for s in res["sections"]]
        self.assertIn("Introduction", sec_names)
        self.assertIn("Method", sec_names)

    def test_latex_diff_changed_math_uses_textcolor_and_cjk_tokens(self) -> None:
        old_tex = (
            r"\documentclass{article}" "\n"
            r"\begin{document}" "\n"
            r"\section{Results}" "\n"
            r"Old equation $x = 1$ with 基准方法准确率低。" "\n"
            r"\end{document}" "\n"
        )
        new_tex = (
            r"\documentclass{article}" "\n"
            r"\begin{document}" "\n"
            r"\section{Results}" "\n"
            r"New equation $x = 2$ with 改进方法准确率高。" "\n"
            r"\end{document}" "\n"
        )
        res = revision_diff.diff_latex_source(old_tex, new_tex)
        diff_tex = res["diff_tex"]
        self.assertIn(r"\textcolor[HTML]{B91C1C}{$x = 1$}", diff_tex)
        self.assertIn(r"\textcolor[HTML]{1D4ED8}{$x = 2$}", diff_tex)
        self.assertIn(r"\yfdel{", diff_tex)
        self.assertIn(r"\yfadd{", diff_tex)

    def test_latex_diff_files_reports_and_tectonic_compile(self) -> None:
        old_tex = (
            r"\documentclass{article}" "\n"
            r"\usepackage{amsmath}" "\n"
            r"\begin{document}" "\n"
            r"\section{Overview}" "\n"
            r"Initial experiment shows baseline error $e = 0.25$ and cites \ref{eq:loss}." "\n"
            r"\begin{align}" "\n"
            r"L &= \frac{1}{n} \sum_{i=1}^{n} (y_i - \hat{y}_i)^2 \label{eq:loss}" "\n"
            r"\end{align}" "\n"
            r"\end{document}" "\n"
        )
        new_tex = (
            r"\documentclass{article}" "\n"
            r"\usepackage{amsmath}" "\n"
            r"\begin{document}" "\n"
            r"\section{Overview}" "\n"
            r"Revised experiment shows reduced error $e = 0.12$ and cites \ref{eq:loss}." "\n"
            r"\begin{align}" "\n"
            r"L &= \frac{1}{n} \sum_{i=1}^{n} (y_i - \hat{y}_i)^2 \label{eq:loss}" "\n"
            r"\end{align}" "\n"
            r"\end{document}" "\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_old = root / "old.tex"
            p_new = root / "new.tex"
            p_out = root / "diff.tex"
            p_json = root / "report.json"
            p_md = root / "report.md"
            p_old.write_text(old_tex, encoding="utf-8")
            p_new.write_text(new_tex, encoding="utf-8")

            tectonic_bin = revision_diff._find_tectonic_binary()
            res = revision_diff.diff_latex_files(
                p_old,
                p_new,
                p_out,
                compile_pdf=bool(tectonic_bin),
                report_json=p_json,
                report_md=p_md,
            )
            self.assertTrue(p_out.is_file())
            self.assertTrue(p_json.is_file())
            self.assertTrue(p_md.is_file())
            loaded = json.loads(p_json.read_text(encoding="utf-8"))
            self.assertIn("sections", loaded)
            self.assertIn("## Changes by Section", p_md.read_text(encoding="utf-8"))

            if tectonic_bin:
                self.assertTrue(res["compiled"], msg=str(res.get("error")))
                pdf_path = Path(res["pdf_path"])
                self.assertTrue(pdf_path.is_file())
                self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF"))

    def test_docx_diff_native_tracked_changes_and_omml_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_docx = root / "old.docx"
            new_docx = root / "new.docx"
            out_docx = root / "diff.docx"
            report_json = root / "docx_report.json"

            d_old = Document()
            d_old.add_paragraph("Introduction to Manuscript Diff")
            d_old.add_paragraph("This baseline paragraph uses old terminology.")
            _add_omml_paragraph(d_old, "Formula: ", "E=mc^2", " stays intact.")
            d_old.add_paragraph("Removed legacy conclusion paragraph.")
            d_old.save(old_docx)

            d_new = Document()
            d_new.add_paragraph("Introduction to Manuscript Diff")
            d_new.add_paragraph("This revised paragraph uses updated terminology.")
            _add_omml_paragraph(d_new, "Formula: ", "E=mc^2", " stays intact.")
            d_new.add_paragraph("Added new discussion paragraph.")
            d_new.save(new_docx)

            old_bytes = old_docx.read_bytes()
            new_bytes = new_docx.read_bytes()

            res = revision_diff.diff_docx_files(
                old_docx, new_docx, out_docx, author="ReviewerA", report_json=report_json
            )
            self.assertTrue(res["ok"])
            self.assertTrue(out_docx.is_file())
            self.assertTrue(report_json.is_file())

            # Source files never mutated
            self.assertEqual(old_docx.read_bytes(), old_bytes)
            self.assertEqual(new_docx.read_bytes(), new_bytes)

            # Verify clean open & native OOXML tracked changes + OMML intact
            _ = Document(out_docx)
            with zipfile.ZipFile(out_docx, "r") as zf:
                xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("<w:ins ", xml)
            self.assertIn("<w:del ", xml)
            self.assertIn("<w:delText", xml)
            self.assertIn('w:author="ReviewerA"', xml)
            self.assertGreaterEqual(res["tracked_changes"]["ins"], 1)
            self.assertGreaterEqual(res["tracked_changes"]["del"], 1)
            self.assertGreaterEqual(res["omml_equations"], 1)
            self.assertIn("E=mc^2", xml)

    def test_docx_diff_rejects_in_place_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_old = root / "old.docx"
            p_new = root / "new.docx"
            Document().save(p_old)
            Document().save(p_new)
            with self.assertRaises(ValueError):
                revision_diff.diff_docx_files(p_old, p_new, p_new)

    def test_cli_latex_and_docx_builder_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_old_tex = root / "a.tex"
            p_new_tex = root / "b.tex"
            p_out_tex = root / "out.tex"
            p_old_tex.write_text(r"\documentclass{article}\begin{document}Hello world.\end{document}", encoding="utf-8")
            p_new_tex.write_text(r"\documentclass{article}\begin{document}Hello Python.\end{document}", encoding="utf-8")

            proc_tex = subprocess.run(
                [sys.executable, str(SCRIPTS / "_revision_diff.py"), "latex", str(p_old_tex), str(p_new_tex), "--out", str(p_out_tex)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_tex.returncode, 0, msg=proc_tex.stderr)
            self.assertTrue(p_out_tex.is_file())
            self.assertIn(r"\yfdel{world}", p_out_tex.read_text(encoding="utf-8"))

            p_old_dx = root / "old.docx"
            p_new_dx = root / "new.docx"
            p_out_dx = root / "diff.docx"
            p_rep_dx = root / "rep.json"
            d1 = Document()
            d1.add_paragraph("Alpha beta")
            d1.save(p_old_dx)
            d2 = Document()
            d2.add_paragraph("Alpha gamma")
            d2.save(p_new_dx)

            proc_dx = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "docx_builder.py"),
                    "diff",
                    str(p_old_dx),
                    str(p_new_dx),
                    "--out",
                    str(p_out_dx),
                    "--author",
                    "CLIAuthor",
                    "--report",
                    str(p_rep_dx),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_dx.returncode, 0, msg=proc_dx.stderr)
            self.assertTrue(p_out_dx.is_file())
            self.assertTrue(p_rep_dx.is_file())
            data = json.loads(p_rep_dx.read_text(encoding="utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(data["author"], "CLIAuthor")


if __name__ == "__main__":
    unittest.main()
