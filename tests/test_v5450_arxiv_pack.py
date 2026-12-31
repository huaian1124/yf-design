from __future__ import annotations

import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import latex_builder


class TestArxivPack(unittest.TestCase):
    def _make_sample_project(self, proj: Path, *, with_bbl: bool = True) -> None:
        (proj / "sections").mkdir(parents=True, exist_ok=True)
        (proj / "figs").mkdir(parents=True, exist_ok=True)
        (proj / ".git").mkdir(parents=True, exist_ok=True)
        (proj / ".git" / "config").write_text("[core]\n", encoding="utf-8")
        (proj / "__pycache__").mkdir(parents=True, exist_ok=True)
        (proj / "__pycache__" / "junk.pyc").write_bytes(b"pyc")

        # Valid 32x32 PNG generated via Pillow (strict libpng CRC valid for xdvipdfmx)
        from PIL import Image
        img = Image.new("RGB", (32, 32), (30, 64, 175))
        img.save(proj / "figs" / "used.png", format="PNG")
        img.save(proj / "figs" / "unused.png", format="PNG")
        (proj / "main.aux").write_text("aux noise\n", encoding="utf-8")
        (proj / "main.log").write_text("log noise\n", encoding="utf-8")
        (proj / "main.out").write_text("out noise\n", encoding="utf-8")
        (proj / "main.synctex.gz").write_bytes(b"sync")
        (proj / "custom.sty").write_text(
            "\\NeedsTeXFormat{LaTeX2e}\n\\ProvidesPackage{custom}\n",
            encoding="utf-8",
        )
        (proj / "refs.bib").write_text(
            "@article{demo2025, title={Demo}, author={Doe, Jane}, year={2025}}\n",
            encoding="utf-8",
        )
        if with_bbl:
            (proj / "main.bbl").write_text(
                "\\begin{thebibliography}{1}\n\\bibitem{demo2025} J. Doe, Demo, 2025.\n\\end{thebibliography}\n",
                encoding="utf-8",
            )

        (proj / "sections" / "intro.tex").write_text(
            "% TODO remove private intro note\n"
            "\\section{Intro}\n"
            "Accuracy improved by 50\\% over baseline. % private inline comment\n"
            "\\input{sections/sub}\n",
            encoding="utf-8",
        )
        (proj / "sections" / "sub.tex").write_text(
            "Subsection text with \\includegraphics[width=0.5\\linewidth]{figs/used}.\n",
            encoding="utf-8",
        )
        (proj / "sections" / "conclusion.tex").write_text(
            "\\section{Conclusion}\nDone.\n",
            encoding="utf-8",
        )
        (proj / "main.tex").write_text(
            "% !TeX program = pdflatex\n"
            "% TODO remove top comment\n"
            "\\documentclass{article}\n"
            "\\usepackage{graphicx}\n"
            "\\usepackage{custom}\n"
            "\\begin{document}\n"
            "% \\input{../secret}\n"
            "\\input{sections/intro}\n"
            "\\include{sections/conclusion}\n"
            "\\cite{demo2025}\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )

    def test_flatten_strip_prune_and_targz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "paper"
            out = root / "dist"
            self._make_sample_project(proj, with_bbl=True)

            res = latex_builder.build_arxiv_package(proj, out)
            self.assertTrue(res["ok"])
            self.assertTrue(res["has_bbl"])
            self.assertEqual(res["warnings"], [])

            source_main = (out / "source" / "main.tex").read_text(encoding="utf-8")
            # Flattened
            self.assertIn("\\section{Intro}", source_main)
            self.assertIn("Subsection text", source_main)
            self.assertIn("\\section{Conclusion}", source_main)
            self.assertNotIn("\\input{sections/intro}", source_main)
            self.assertNotIn("\\include{sections/conclusion}", source_main)
            # Comment stripping rules
            self.assertIn("% !TeX program = pdflatex", source_main)
            self.assertIn("50\\% over baseline.", source_main)
            self.assertNotIn("TODO remove", source_main)
            self.assertNotIn("private inline comment", source_main)
            self.assertNotIn("../secret", source_main)

            # Asset pruning
            included = set(res["included_files"])
            self.assertIn("main.tex", included)
            self.assertIn("figs/used.png", included)
            self.assertIn("custom.sty", included)
            self.assertIn("refs.bib", included)
            self.assertIn("main.bbl", included)
            self.assertNotIn("figs/unused.png", included)
            self.assertNotIn("main.aux", included)
            self.assertNotIn("main.log", included)
            self.assertNotIn("main.out", included)
            self.assertNotIn("main.synctex.gz", included)
            self.assertNotIn(".git/config", included)

            # Manifest & tar.gz with POSIX paths
            manifest_path = out / "arxiv_manifest.json"
            self.assertTrue(manifest_path.is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertTrue(manifest["ok"])

            tgz = out / "arxiv_submission.tar.gz"
            self.assertTrue(tgz.is_file())
            with tarfile.open(tgz, "r:gz") as tf:
                names = tf.getnames()
            for name in names:
                self.assertNotIn("\\", name)
            self.assertIn("main.tex", names)
            self.assertIn("figs/used.png", names)
            self.assertNotIn("figs/unused.png", names)

    def test_bib_without_bbl_warns_and_size_limit_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "paper"
            out = root / "dist"
            self._make_sample_project(proj, with_bbl=False)

            res = latex_builder.build_arxiv_package(proj, out, max_size_mb=0.0001)
            self.assertFalse(res["ok"])
            self.assertFalse(res["has_bbl"])
            self.assertTrue(any(".bbl" in w for w in res["warnings"]))
            self.assertTrue(any("max_size_mb" in e for e in res["errors"]))

    def test_path_traversal_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "paper"
            proj.mkdir()
            (root / "secret.tex").write_text("TOP SECRET\n", encoding="utf-8")
            (proj / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\n\\input{../secret}\n\\end{document}\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                latex_builder.build_arxiv_package(proj, root / "out")

    def test_circular_input_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "paper"
            proj.mkdir()
            (proj / "a.tex").write_text("\\input{b}\n", encoding="utf-8")
            (proj / "b.tex").write_text("\\input{a}\n", encoding="utf-8")
            (proj / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\n\\input{a}\n\\end{document}\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                latex_builder.build_arxiv_package(proj, root / "out")

    def test_cli_exit_zero_and_optional_tectonic_compile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "paper"
            out = root / "dist"
            self._make_sample_project(proj, with_bbl=True)

            rc = latex_builder.main(["arxiv-pack", str(proj), "--out-dir", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue((out / "arxiv_submission.tar.gz").is_file())

            engine, _exe = latex_builder.detect_tex_engine(proj)
            if engine == "tectonic":
                c_res = latex_builder.compile_latex(out / "source" / "main.tex", out_pdf=out / "compiled.pdf")
                self.assertTrue(c_res["ok"], f"Tectonic failed: {c_res}")
                self.assertTrue((out / "compiled.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
