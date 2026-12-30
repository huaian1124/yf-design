"""yf-design v5.40.0 Pillar 1: 10-target _spec_schema runtime wiring tests."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _spec_schema
import academic_poster
import docx_builder
import figure_chart
import latex_builder
import pdf_builder
import poster_factory
import project_bundle
import viz_editorial
import viz_storyboard


class TestV5400SpecRuntimeWiring(unittest.TestCase):
    def test_01_prepare_runtime_spec_aliases_and_preserve_unknown(self) -> None:
        raw = {
            "title": "Demo Paper",
            "custom_advanced_flag": {"nested": True},
            "tittel": "typo should warn not drop",
            "sections": [
                {"heading": "S1", "content": "Paragraph from content"},
                {"heading": "S2", "body": ["Line 1", "Line 2"]},
                {"heading": "S3", "text": "Paragraph from text"},
                {"heading": "S4", "paragraphs": ["Existing"], "content": "Should not overwrite"},
                None,
                "not-a-dict",
            ],
        }
        snap = copy.deepcopy(raw)
        norm, aliases, warnings = _spec_schema.prepare_runtime_spec("docx", raw)
        # Never mutate input
        self.assertEqual(raw, snap)
        # Preserve unknown/advanced keys verbatim
        self.assertEqual(norm["custom_advanced_flag"], {"nested": True})
        self.assertEqual(norm["tittel"], "typo should warn not drop")
        self.assertTrue(any("did you mean 'title'" in w for w in warnings))
        # content / body / text -> paragraphs without overwriting existing paragraphs
        self.assertEqual(norm["sections"][0]["paragraphs"], ["Paragraph from content"])
        self.assertEqual(norm["sections"][1]["paragraphs"], ["Line 1", "Line 2"])
        self.assertEqual(norm["sections"][2]["paragraphs"], ["Paragraph from text"])
        self.assertEqual(norm["sections"][3]["paragraphs"], ["Existing"])
        self.assertGreaterEqual(len(aliases), 3)

        # editorial-chart: chart_type -> type & friendly warning for type=="bar"
        ec_raw = {"chart_type": "bar", "labels": ["A", "B"], "values": [1, 2], "x_custom_opt": 42}
        ec_norm, ec_aliases, ec_warnings = _spec_schema.prepare_runtime_spec("editorial-chart", ec_raw)
        self.assertEqual(ec_norm["type"], "bar")
        self.assertEqual(ec_norm["x_custom_opt"], 42)
        self.assertTrue(any(a["from"] == "chart_type" and a["to"] == "type" for a in ec_aliases))
        self.assertTrue(any("bar_ranked" in w for w in ec_warnings))

        # Non-dict defensive handling
        bad_norm, bad_aliases, bad_warnings = _spec_schema.prepare_runtime_spec("docx", None)  # type: ignore[arg-type]
        self.assertEqual(bad_norm, {})
        self.assertEqual(bad_aliases, [])
        self.assertIsInstance(bad_warnings, list)

    def test_02_storyboard_example_is_offline_self_contained(self) -> None:
        sb_example = _spec_schema.get_spec_example("storyboard")
        self.assertIsInstance(sb_example["panels"], list)
        self.assertGreaterEqual(len(sb_example["panels"]), 2)
        p2 = sb_example["panels"][1]
        self.assertNotIn("data_path", p2)
        self.assertIn("chart_spec", p2)
        self.assertEqual(p2["chart_spec"]["type"], "bar_ranked")
        self.assertEqual(len(p2["chart_spec"]["labels"]), len(p2["chart_spec"]["values"]))

    def test_03_all_ten_golden_examples_run_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5400-10-") as td:
            out = Path(td)

            # 1. docx
            docx_out = out / "demo.docx"
            r_docx = docx_builder.build_docx(_spec_schema.get_spec_example("docx"), docx_out)
            self.assertTrue(r_docx["ok"], r_docx)
            self.assertTrue(docx_out.is_file() and docx_out.stat().st_size > 0)
            self.assertNotIn("spec_aliases", r_docx)

            # 2. pdf
            pdf_out = out / "demo.pdf"
            r_pdf = pdf_builder.build_paper_pdf(_spec_schema.get_spec_example("pdf"), pdf_out)
            self.assertTrue(r_pdf["ok"], r_pdf)
            self.assertTrue(pdf_out.is_file() and pdf_out.stat().st_size > 0)
            self.assertNotIn("spec_aliases", r_pdf)

            # 3. latex
            tex_dir = out / "latex"
            r_tex = latex_builder.generate_latex_project(_spec_schema.get_spec_example("latex"), tex_dir)
            self.assertTrue(r_tex["ok"], r_tex)
            self.assertTrue((tex_dir / "main.tex").is_file() and (tex_dir / "main.tex").stat().st_size > 0)

            # 4. editorial-chart
            r_ec = viz_editorial.render_editorial_chart(
                _spec_schema.get_spec_example("editorial-chart"),
                out / "chart",
                formats=("svg", "html"),
            )
            self.assertTrue(r_ec["ok"], r_ec)
            for fp in r_ec["outputs"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)
            self.assertNotIn("spec_aliases", r_ec)

            # 5. figure
            r_fig = figure_chart.render_figure(
                _spec_schema.get_spec_example("figure"),
                out / "figure",
                formats=("svg", "png"),
            )
            self.assertTrue(r_fig["ok"], r_fig)
            for fp in r_fig["outputs"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

            # 6. bundle
            b_dir = out / "bundle"
            b_dir.mkdir()
            (b_dir / "yf-project.json").write_text(
                json.dumps(_spec_schema.get_spec_example("bundle"), ensure_ascii=False),
                encoding="utf-8",
            )
            r_bundle = project_bundle.validate_bundle_config(b_dir / "yf-project.json")
            self.assertTrue(r_bundle["ok"], r_bundle)

            # 7. conference-poster
            r_cp = academic_poster.build_conference_poster(
                _spec_schema.get_spec_example("conference-poster"),
                out / "conf_poster",
                formats=("html", "pdf"),
            )
            self.assertTrue(r_cp["ok"], r_cp)
            for fp in r_cp["outputs"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

            # 8. graphical-abstract
            r_ga = academic_poster.build_graphical_abstract(
                _spec_schema.get_spec_example("graphical-abstract"),
                out / "ga",
                formats=("html", "pdf"),
            )
            self.assertTrue(r_ga["ok"], r_ga)
            for fp in r_ga["outputs"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

            # 9. storyboard (must NOT crash on data/issues.csv)
            r_sb = viz_storyboard.render_storyboard(
                _spec_schema.get_spec_example("storyboard"),
                out / "storyboard",
                formats=("html",),
            )
            self.assertTrue(r_sb["ok"], r_sb)
            for fp in r_sb["outputs"].values():
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

            # 10. poster
            r_poster = poster_factory.build_poster_package(
                _spec_schema.get_spec_example("poster"),
                out / "poster",
                formats=("html",),
                strict_aesthetic=False,
            )
            self.assertTrue(r_poster["ok"], r_poster)
            self.assertTrue(r_poster["outputs"])
            for fp in r_poster["outputs"]:
                self.assertTrue(Path(fp).is_file() and Path(fp).stat().st_size > 0)

    def test_04_docx_alias_content_never_dropped(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory(prefix="yf-v5400-docx-alias-") as td:
            out_docx = Path(td) / "alias.docx"
            res = docx_builder.build_docx(
                {
                    "title": "Alias Doc",
                    "sections": [{"heading": "S1", "content": "Hello via alias content"}],
                    "custom_ext": "keep-me",
                },
                out_docx,
            )
            self.assertTrue(res["ok"], res)
            self.assertIn("spec_aliases", res)
            self.assertTrue(any(a["from"] == "content" and a["to"] == "paragraphs" for a in res["spec_aliases"]))
            self.assertIn("spec_warnings", res)
            doc = Document(str(out_docx))
            full_text = "\n".join(p.text for p in doc.paragraphs)
            self.assertIn("Hello via alias content", full_text)

    def test_05_other_engines_alias_and_typo_warnings(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5400-wire-") as td:
            out = Path(td)

            # pdf_builder
            r_pdf = pdf_builder.build_paper_pdf(
                {
                    "title": "PDF Alias",
                    "sections": [{"heading": "S1", "content": "PDF alias body"}],
                    "paltte": "academic-paper",
                },
                out / "alias.pdf",
            )
            self.assertTrue(r_pdf["ok"], r_pdf)
            self.assertIn("spec_aliases", r_pdf)
            self.assertTrue(any("did you mean 'palette'" in w for w in r_pdf["spec_warnings"]))
            html_text = Path(r_pdf["html"]).read_text(encoding="utf-8")
            self.assertIn("PDF alias body", html_text)

            # viz_editorial
            r_ec = viz_editorial.render_editorial_chart(
                {
                    "chart_type": "bar_ranked",
                    "labels": ["A", "B"],
                    "values": [10, 20],
                    "subtitl": "typo check",
                },
                out / "ec_alias",
                formats=("svg",),
            )
            self.assertTrue(r_ec["ok"], r_ec)
            self.assertIn("spec_aliases", r_ec)
            self.assertTrue(any("did you mean 'subtitle'" in w for w in r_ec["spec_warnings"]))

            # academic_poster: conference-poster & graphical-abstract
            r_cp = academic_poster.build_conference_poster(
                {
                    "title": "CP Alias",
                    "cols": 2,
                    "sections": [{"heading": "Intro", "paragraphs": ["Hello CP"]}],
                    "vneue": "ICML 2026",
                },
                out / "cp_alias",
                formats=("html",),
            )
            self.assertTrue(r_cp["ok"], r_cp)
            self.assertIn("spec_aliases", r_cp)
            self.assertTrue(any("did you mean 'venue'" in w for w in r_cp["spec_warnings"]))

            r_ga = academic_poster.build_graphical_abstract(
                {
                    "title": "GA Alias",
                    "steps": [{"heading": "Stage A", "label": "S1", "bullets": ["x"]}],
                    "layuot": "horizontal",
                },
                out / "ga_alias",
                formats=("html",),
            )
            self.assertTrue(r_ga["ok"], r_ga)
            self.assertIn("spec_aliases", r_ga)
            self.assertTrue(any("did you mean 'layout'" in w for w in r_ga["spec_warnings"]))

            # poster_factory
            r_p = poster_factory.build_poster_package(
                {
                    "heading": "Poster Alias Title",
                    "subtitl": "typo",
                },
                out / "p_alias",
                formats=("html",),
                strict_aesthetic=False,
            )
            self.assertTrue(r_p["ok"], r_p)
            self.assertIn("spec_aliases", r_p)
            self.assertTrue(any("did you mean 'subtitle'" in w for w in r_p["spec_warnings"]))

            # project_bundle.validate_bundle_config merges typo warnings deduplicated
            b_dir = out / "bundle_typo"
            b_dir.mkdir()
            (b_dir / "yf-project.json").write_text(
                json.dumps({"project": {"name": "demo"}, "barnd": {"name": "X"}}, ensure_ascii=False),
                encoding="utf-8",
            )
            r_b = project_bundle.validate_bundle_config(b_dir / "yf-project.json")
            self.assertTrue(r_b["ok"], r_b)
            self.assertTrue(any("did you mean 'brand'" in w for w in r_b["warnings"]))


if __name__ == "__main__":
    unittest.main()
