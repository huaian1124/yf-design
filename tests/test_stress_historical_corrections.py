"""yf-design v5.55.0 Pillar 2: Permanent 26-Class High-Intensity Historical-Correction Stress Test Suite.

MIT License. Zero new third-party dependencies. Uses Python stdlib unittest.TestCase.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
import xml.etree.ElementTree as ET
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


@contextmanager
def _patch_single_module(name: str, mod: types.ModuleType):
    """Replace a single sys.modules key without disturbing lazily loaded C extensions."""
    sentinel = object()
    prev = sys.modules.get(name, sentinel)
    sys.modules[name] = mod
    try:
        yield
    finally:
        if prev is sentinel:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev  # type: ignore[assignment]


class TestHistoricalCorrectionsStress(unittest.TestCase):
    def test_cor_001_docx_omml_eqarr_no_amp_leak(self) -> None:
        import docx
        import docx_builder

        spec = {
            "title": "OMML EqArr Stress Test",
            "template": "cn-paper",
            "sections": [
                {
                    "heading": "Equations",
                    "paragraphs": ["Multi-line align and cases equations:"],
                    "equations": [
                        {
                            "env": "align",
                            "lines": [
                                r"y &= \frac{x + 1}{2}",
                                r"z &= \sqrt{y + \alpha}",
                                r"w &= \sum_{i=1}^{n} z_i",
                            ],
                            "where": "where $x$ is input and $w$ is output.",
                        },
                        {
                            "env": "cases",
                            "expr": r"f(x) = \begin{cases} 1, & x \ge 0 \\ 0, & x < 0 \end{cases}",
                            "numbered": False,
                        },
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "eqarr_stress.docx"
            res = docx_builder.build_docx(spec, out_path)
            self.assertTrue(res["ok"])
            self.assertTrue(out_path.is_file())

            with zipfile.ZipFile(out_path, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")

            self.assertIn("oMath", doc_xml)
            self.assertNotIn("<m:t>&amp;</m:t>", doc_xml)
            self.assertNotIn("<m:t>&amp;=", doc_xml)

            d = docx.Document(str(out_path))
            self.assertGreaterEqual(
                len(d.element.body.findall(f".//{{{docx_builder.OMML_NS}}}oMath")), 2
            )

    def test_cor_002_currency_protection(self) -> None:
        import docx
        import docx_builder
        import latex_builder

        currency_prose = "Estimated cost is $5 - $10 per sample, or $100 for a full batch."
        spec = {
            "title": "Currency Protection Stress Test",
            "template": "cn-paper",
            "sections": [
                {
                    "heading": "Budget",
                    "paragraphs": [currency_prose],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            docx_path = Path(td) / "currency.docx"
            res = docx_builder.build_docx(spec, docx_path)
            self.assertTrue(res["ok"])
            d = docx.Document(str(docx_path))
            full_text = "\n".join(p.text for p in d.paragraphs)
            self.assertIn("$5", full_text)
            self.assertIn("$10", full_text)
            self.assertIn("$100", full_text)

            tex_bare = Path(td) / "bare_currency.tex"
            tex_bare.write_text(
                "\\documentclass{article}\n\\begin{document}\n"
                "Estimated cost is $5 - $10 or $100 total.\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            lint_bare = latex_builder.lint_latex(tex_bare)
            self.assertIn("warnings", lint_bare)

            tex_escaped = Path(td) / "escaped_currency.tex"
            tex_escaped.write_text(
                "\\documentclass{article}\n\\begin{document}\n"
                "Estimated cost is \\$5 - \\$10 or \\$100 total.\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            lint_esc = latex_builder.lint_latex(tex_escaped)
            bare_currency_warns = [
                w for w in lint_esc.get("warnings", [])
                if "currency" in str(w).lower() or "dollar" in str(w).lower() or "货币" in str(w)
            ]
            self.assertEqual(bare_currency_warns, [])

    def test_cor_003_si_single_pass_escape_no_double_brace(self) -> None:
        import _html_shell
        import _supplementary_builder

        samples = [
            f"Term {i}: \\lambda={i}%, cost=${i}, key_{{a{i}}}=\\alpha_{i}."
            for i in range(25)
        ]
        for s in samples:
            escaped = _html_shell.escape_tex(s)
            self.assertNotIn(r"\{\}", escaped)
            self.assertNotIn("..", escaped)
            self.assertIn(r"\%", escaped)
            self.assertIn(r"\$", escaped)

        spec = {
            "title": "SI Escape Stress",
            "authors": ["A. Author"],
            "venue": "Nature",
            "notes": [
                {"id": 1, "title": "Parameters", "body": " ".join(samples[:5])}
            ],
            "equations": [
                {
                    "id": 1,
                    "expr": r"L = \lambda \alpha_1",
                    "where": r"where $\lambda$ is regularization and $\alpha_1$ is scale.",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            res = _supplementary_builder.build_supplementary_pack(
                spec, td, build_docx=False
            )
            self.assertTrue(res["ok"])
            tex = (Path(td) / "supplementary.tex").read_text(encoding="utf-8")
            self.assertNotIn(r"\{\}", tex)
            self.assertNotIn("..", tex)

    def test_cor_004_si_title_no_duplicate_prefix_and_toc_safe(self) -> None:
        import docx
        import _supplementary_builder

        notes = [
            {
                "id": i,
                "title": f"Detailed Sensitivity Analysis and Robustness Checks for Cohort Segment {i} Under Perturbation",
                "body": f"Results for cohort segment {i} remain stable across perturbations.",
            }
            for i in range(1, 13)
        ]
        spec = {
            "title": "Supplementary Information: Long Stress Study",
            "authors": ["Stress Author"],
            "venue": "Nature Methods",
            "notes": notes,
        }
        with tempfile.TemporaryDirectory() as td:
            res = _supplementary_builder.build_supplementary_pack(spec, td, build_docx=True)
            self.assertTrue(res["ok"])
            tex = (Path(td) / "supplementary.tex").read_text(encoding="utf-8")
            self.assertNotIn("Supplementary Information: Supplementary Information:", tex)
            self.assertIn(r"\addcontentsline{toc}{section}", tex)
            self.assertEqual(tex.count(r"\addcontentsline{toc}{section}"), 12)

            docx_path = Path(td) / "supplementary.docx"
            self.assertTrue(docx_path.is_file())
            d = docx.Document(str(docx_path))
            all_text = "\n".join(p.text for p in d.paragraphs)
            self.assertNotIn("Supplementary Information: Supplementary Information:", all_text)

    def test_cor_005_si_docx_native_omml_equations(self) -> None:
        import _supplementary_builder

        eqs = [
            {
                "id": i,
                "expr": rf"y_{i} = \sum_{{j=1}}^{{N}} p_j \exp(-\lambda x_{i})",
                "where": r"where $p_i$ denotes probability weight and $\lambda$ is the decay rate.",
            }
            for i in range(1, 6)
        ]
        spec = {
            "title": "SI OMML Equations Stress",
            "authors": ["Math Tester"],
            "venue": "Science",
            "equations": eqs,
        }
        with tempfile.TemporaryDirectory() as td:
            res = _supplementary_builder.build_supplementary_pack(spec, td, build_docx=True)
            self.assertTrue(res["ok"])
            docx_path = Path(td) / "supplementary.docx"
            with zipfile.ZipFile(docx_path, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("oMath", doc_xml)
            self.assertGreaterEqual(doc_xml.count("oMath>"), 5)

    def test_cor_006_cover_letter_title_alias_no_untitled_leak(self) -> None:
        import _submission_extras

        venues = ("nature", "science", "cell", "nejm", "lancet", "neurips", "cvpr")
        for venue in venues:
            with tempfile.TemporaryDirectory() as td:
                spec = {
                    "venue": venue,
                    "manuscript_title": f"High-Precision Stress Manuscript for {venue.upper()}",
                    "manuscript_type": "Original Research Article",
                    "corresponding_author": {
                        "name": "Dr. Alex Rivera",
                        "affiliation": "Example Research Institute",
                        "email": "alex@institute.edu",
                    },
                    "significance": "Demonstrates robust reproducible gains across benchmarks.",
                    "suggested_reviewers": [
                        {"name": "Dr. Sam Lee", "affiliation": "State Univ", "email": "sam@state.edu"}
                    ],
                    "excluded_reviewers": [],
                }
                res = _submission_extras.build_cover_letter(spec, td)
                self.assertTrue(res["ok"], f"Failed for venue={venue}")
                md = (Path(td) / "cover_letter.md").read_text(encoding="utf-8")
                tex = (Path(td) / "cover_letter.tex").read_text(encoding="utf-8")
                self.assertNotIn("Untitled Manuscript", md)
                self.assertNotIn("Untitled Manuscript", tex)
                import docx

                self.assertIn(f"High-Precision Stress Manuscript for {venue.upper()}", md)
                docx_doc = docx.Document(str(Path(td) / "cover_letter.docx"))
                docx_paras = [p.text.strip() for p in docx_doc.paragraphs]
                self.assertNotIn("Suggested Reviewers", docx_paras)

    def test_cor_007_math_consistency_50_symbols_multiline_where(self) -> None:
        import _math_consistency
        import ui_audit

        lines = [
            r"\documentclass{article}",
            r"\begin{document}",
            r"\section{Model}",
            r"We define the objective as:",
            r"\begin{equation}",
            r"L = \alpha x_1 + \beta x_2 + \gamma x_3 + \gamma x_4 + \delta x_5 + \zeta x_6 + \eta x_7 + \theta x_8",
            r"+ \kappa x_9 + \lambda x_{10} + \mu x_{11} + \nu x_{12} + \xi x_{13} + \pi x_{14} + \rho x_{15}",
            r"+ \sigma x_{16} + \tau x_{17} + \phi x_{18} + \chi x_{19} + \psi x_{20} + \omega x_{21}",
            r"+ \Gamma x_{22} + \Delta x_{23} + \Theta x_{24} + \Lambda x_{25} + \Sigma x_{26}",
            r"\end{equation}",
            r"where",
            r"$\alpha$ is the learning rate,",
            r"$\beta$ is the momentum factor,",
            r"$\delta$ is the dropout probability,",
            r"$\zeta$ is the decay weight,",
            r"$\eta$ is the step size,",
            r"$\theta$ is the phase angle,",
            r"$\kappa$ is the curvature,",
            r"$\lambda$ is the regularization penalty,",
            r"$\mu$ is the empirical mean,",
            r"$\nu$ is the degrees of freedom,",
            r"$\xi$ is the slack variable,",
            r"$\pi$ is the mixing ratio,",
            r"$\rho$ is the correlation,",
            r"$\sigma$ is the standard deviation,",
            r"$\tau$ is the temperature,",
            r"$\phi$ is the potential,",
            r"$\chi$ is the test statistic,",
            r"$\psi$ is the wave amplitude,",
            r"$\omega$ is the angular frequency,",
            r"$\Gamma$ is the coupling matrix,",
            r"$\Delta$ is the increment operator,",
            r"$\Theta$ is the parameter manifold,",
            r"$\Lambda$ is the eigenvalue diagonal,",
            r"$\Sigma$ is the covariance matrix.",
            r"Later in Section 2, we also compute $\gamma + \gamma^2$.",
            r"Here $\alpha$ denotes the thermal expansion coefficient.",
            r"\end{document}",
        ]
        with tempfile.TemporaryDirectory() as td:
            tex_path = Path(td) / "clean_manuscript.tex"
            html_path = Path(td) / "math_report.html"
            tex_path.write_text("\n".join(lines), encoding="utf-8")

            res = _math_consistency.audit_math_and_acronyms(tex_path, out_html=html_path)
            codes = {f["code"] for f in res.get("findings", [])}
            self.assertIn("MATH002-CONFLICTING-SYMBOL", codes, codes)
            self.assertIn("MATH001-UNDEFINED-SYMBOL", codes, codes)
            self.assertTrue(html_path.is_file())

            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("clean_manuscript.tex", html_text)
            self.assertNotIn(str(tex_path), html_text)

            audit_res = ui_audit.audit_paths([html_path])
            self.assertEqual(audit_res.get("error_count", 0), 0, audit_res.get("findings"))

    def test_cor_008_prereview_negative_phrases_rejected(self) -> None:
        import _prereview_radar

        manuscript = (
            "# Abstract\n"
            "We evaluated the intervention and observed p = 0.012 without effect size or confidence interval.\n\n"
            "# Methods\n"
            "TBD: add sample size and randomization procedure.\n\n"
            "# Results\n"
            "Primary outcome achieved p = 0.004.\n\n"
            "# Discussion\n"
            "Findings are preliminary.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            ms_path = Path(td) / "negative_manuscript.md"
            ms_path.write_text(manuscript, encoding="utf-8")
            report = _prereview_radar.run_prereview_audit(ms_path, out_dir=td)
            codes = {str(f.get("code", "")) for f in report.get("findings", [])}
            for prefix in ("PRV001", "PRV002", "PRV003"):
                self.assertTrue(
                    any(c.startswith(prefix) for c in codes),
                    f"Missing {prefix} in {codes}",
                )

    def test_cor_009_prereview_radar_svg_wide_viewbox(self) -> None:
        import _prereview_radar

        manuscript = (
            "# Abstract\n"
            "Cohort study (n = 240) yielded HR = 0.72, 95% CI 0.56-0.91, p = 0.008.\n"
            "# Methods\nWe used Cox regression.\n"
            "# Results\nSignificant reduction in risk.\n"
            "# Discussion\nConsistent with prior work.\n"
            "Data availability: available upon request.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            ms_path = Path(td) / "radar_check.md"
            ms_path.write_text(manuscript, encoding="utf-8")
            _prereview_radar.run_prereview_audit(ms_path, out_dir=td)
            html_text = (Path(td) / "prereview_radar.html").read_text(encoding="utf-8")
            self.assertIn('viewBox="0 0 560 400"', html_text)

    def test_cor_010_si_crossref_stress_missing_and_uncited(self) -> None:
        import _supplementary_builder

        spec = {
            "title": "SI Crossref Stress",
            "authors": ["A. B."],
            "venue": "Nature",
            "figures": [{"id": i, "caption": f"Fig S{i}"} for i in range(1, 6)],
            "tables": [{"id": i, "caption": f"Table S{i}"} for i in range(1, 6)],
            "notes": [{"id": i, "title": f"Note {i}", "body": f"Body {i}."} for i in range(1, 6)],
        }
        main_text = (
            "As shown in Fig. S1-S5 and Table S1-S5 and Supplementary Notes S1-S4, "
            "results hold. See also Table S99 for breakdown.\n"
            "% Fig. S99 commented out and must be ignored\n"
        )
        with tempfile.TemporaryDirectory() as td:
            res = _supplementary_builder.build_supplementary_pack(
                spec, td, main_manuscript=main_text, build_docx=False
            )
            audit = res.get("audit", res)
            missing = set(audit.get("missing_in_si", []))
            uncited = set(audit.get("uncited_in_main", []))
            self.assertIn("Table S99", missing)
            self.assertNotIn("Fig. S99", missing)
            self.assertIn("Supplementary Note S5", uncited)
            self.assertNotIn("Supplementary Note S1", uncited)

    def test_cor_011_ui_refiner_anti_redos_100kb_css(self) -> None:
        from _ui_audit import wcag22
        import ui_refiner

        css_chunk = (
            ".card-x:focus { outline: none; box-shadow: 0 0 0 2px rgba(10,20,30,0.4), "
            "0 4px 12px rgba(0,0,0,0.12); }\n"
            "div > section > article > .inner .item { border: 1px solid #333; }\n"
        )
        repeat_count = max(1, (100 * 1024) // len(css_chunk))
        big_css = css_chunk * repeat_count
        html_doc = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>ReDoS Stress</title><style>{big_css}</style></head>"
            "<body><main><button type='button'>Run</button></main></body></html>"
        )
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "big.html"
            out = Path(td) / "big_fixed.html"
            src.write_text(html_doc, encoding="utf-8")

            t0 = time.perf_counter()
            wcag22.audit_wcag22(html_doc, "big.html", is_html=True)
            ui_refiner.refine_ui_file(src, out, render_audit=False)
            elapsed = time.perf_counter() - t0

            self.assertLess(elapsed, 3.0, f"Anti-ReDoS budget exceeded: {elapsed:.2f}s")
            self.assertTrue(out.is_file())

    def test_cor_012_wcag22_r26_r27_r28_precision(self) -> None:
        from _ui_audit import wcag22

        html_doc = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>WCAG22 Precision</title>
<style>
  button.tiny-btn { width: 16px; height: 16px; }
  .no-ring:focus { outline: none; }
  .thin-ring:focus-visible { outline: 0.5px solid #2563EB; }
</style>
</head>
<body>
  <button class="tiny-btn" type="button">x</button>
  <button class="no-ring" type="button">No Ring</button>
  <button class="thin-ring" type="button">Thin Ring</button>
  <img src="photo.png" alt="missing dims">
  <img src="data:image/png;base64,iVBORw0KGgo=" alt="inline data uri">
</body>
</html>
"""
        findings = wcag22.audit_wcag22(html_doc, "wcag22_test.html", is_html=True)
        codes = {str(f.get("code", "")) for f in findings}
        self.assertTrue(any("R26" in c for c in codes), f"Expected R26 in {codes}")
        self.assertTrue(any("R27" in c for c in codes), f"Expected R27 in {codes}")
        self.assertTrue(any("R28" in c for c in codes), f"Expected R28 in {codes}")
        # data: URI image must be exempted from R28
        r28_msgs = " ".join(str(f.get("detail", "")) + str(f.get("message", "")) for f in findings if "R28" in str(f.get("code", "")))
        self.assertNotIn("data:image/png", r28_msgs)

    def test_cor_013_multi_brand_dark_no_transition_and_td_color(self) -> None:
        from _ui_kit import multi_brand
        import ui_audit

        brands = [
            {"id": f"brand-{i}", "name": f"Brand {i}", "palette": p}
            for i, p in enumerate(
                ("warm-editorial", "cobalt-press", "celadon-craft", "burgundy-folio", "obsidian-brass", "finance-ink"),
                start=1,
            )
        ]
        with tempfile.TemporaryDirectory() as td:
            res = multi_brand.build_multi_brand_matrix(brands, td)
            self.assertTrue(res["ok"])
            self.assertEqual(res["brand_count"], 6)
            preview = Path(res["files"]["preview_html"])
            html_text = preview.read_text(encoding="utf-8")

            m_body = re.search(r"\bbody\s*\{[^}]*\}", html_text)
            if m_body:
                self.assertNotIn("transition:", m_body.group(0))
            m_td = re.search(r"\btd\s*\{[^}]*\}", html_text)
            self.assertIsNotNone(m_td)
            self.assertIn("color:", m_td.group(0))  # type: ignore[union-attr]

            audit_res = ui_audit.audit_paths([preview])
            self.assertEqual(audit_res.get("error_count", 0), 0, audit_res.get("findings"))

    def test_cor_014_poster_studio_no_btn_color_transition_race(self) -> None:
        import poster_studio

        with tempfile.TemporaryDirectory() as td:
            out_html = Path(td) / "studio.html"
            poster_studio.build_poster_studio(out_html)
            html_text = out_html.read_text(encoding="utf-8")
            m_btn = re.search(r"\.btn\s*\{[^}]*\}", html_text)
            self.assertIsNotNone(m_btn)
            self.assertNotIn("transition: background-color", m_btn.group(0))  # type: ignore[union-attr]

    def test_cor_015_dom_diff_dense_callout_collision_avoidance(self) -> None:
        from PIL import Image
        from _visual_diff import dom_diff

        base_img = Image.new("RGB", (600, 420), (255, 255, 255))
        curr_img = Image.new("RGB", (600, 420), (255, 255, 255))
        elements = [
            {
                "key": f"id:el{i}",
                "tag": "div",
                "status": "style-changed",
                "baseline_bbox": {"x": 40, "y": 50 + i * 16, "w": 120, "h": 14},
                "current_bbox": {"x": 40, "y": 50 + i * 16, "w": 120, "h": 14},
                "max_geom_delta_px": 0.0,
                "mean_de": 12.0 + i,
            }
            for i in range(8)
        ]
        with tempfile.TemporaryDirectory() as td:
            out_png = Path(td) / "annotated_dense.png"
            dom_diff._render_annotated_png(base_img, curr_img, elements, out_png)
            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 1000)

    def test_cor_016_offline_portals_zero_cls_and_zero_cdn(self) -> None:
        from _ui_kit import full_showcase
        import ui_audit

        with tempfile.TemporaryDirectory() as td:
            res = full_showcase.build_full_showcase_portal(td)
            self.assertTrue(res["ok"])
            portal_html = Path(res["portal_html"])
            html_text = portal_html.read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r'<(?:script|link)\b[^>]+(?:src|href)=["\']https?://', html_text, re.IGNORECASE)
            )
            audit_res = ui_audit.audit_paths([portal_html])
            self.assertEqual(audit_res.get("error_count", 0), 0, audit_res.get("findings"))

    def test_cor_017_pathway_bio_primitives_nested_svg_overflow_hidden(self) -> None:
        import pathway_diagram

        spec = {
            "title": "Bio Primitives Stress Pathway",
            "compartments": [
                {"id": "extra", "kind": "extracellular", "label": "Extracellular"},
                {"id": "mem", "kind": "membrane", "label": "Membrane"},
                {"id": "cyto", "kind": "cytoplasm", "label": "Cytoplasm"},
                {"id": "nuc", "kind": "nucleus", "label": "Nucleus"},
            ],
            "nodes": [
                {"id": "n1", "label": "Ligand", "primitive": "ligand", "compartment": "extra"},
                {"id": "n2", "label": "Receptor", "primitive": "receptor", "compartment": "mem", "badge": "P"},
                {"id": "n3", "label": "ProtA", "primitive": "protein", "compartment": "cyto"},
                {"id": "n4", "label": "Kinase1", "primitive": "kinase", "compartment": "cyto", "badge": "P"},
                {"id": "n5", "label": "Kinase2", "primitive": "kinase", "compartment": "cyto"},
                {"id": "n6", "label": "Kinase3", "primitive": "kinase", "compartment": "cyto", "badge": "Ub"},
                {"id": "n7", "label": "ProtB", "primitive": "protein", "compartment": "cyto"},
                {"id": "n8", "label": "Kinase4", "primitive": "kinase", "compartment": "cyto"},
                {"id": "n9", "label": "TF1", "primitive": "tf", "compartment": "nuc", "badge": "Ac"},
                {"id": "n10", "label": "Gene", "primitive": "dna", "compartment": "nuc"},
            ],
            "edges": [
                {"source": "n1", "target": "n2", "kind": "bind"},
                {"source": "n2", "target": "n3", "kind": "activate"},
                {"source": "n3", "target": "n4", "kind": "activate"},
                {"source": "n4", "target": "n5", "kind": "catalyze"},
                {"source": "n5", "target": "n6", "kind": "activate"},
                {"source": "n7", "target": "n8", "kind": "inhibit"},
                {"source": "n6", "target": "n9", "kind": "translocate"},
                {"source": "n9", "target": "n10", "kind": "activate"},
            ],
        }
        svg = pathway_diagram.render_pathway_svg(spec, palette_name="nature")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        nested_svgs = [
            el for el in root.iter()
            if el is not root and el.tag.endswith("svg")
        ]
        self.assertGreaterEqual(len(nested_svgs), 1)
        self.assertTrue(all(el.attrib.get("overflow") == "hidden" for el in nested_svgs))

    def test_cor_018_spot_prepress_norm_and_mm_aliases_no_flood(self) -> None:
        from PIL import Image
        from _poster_factory import spot_prepress

        with tempfile.TemporaryDirectory() as td:
            src_img = Path(td) / "base.png"
            out_pdf = Path(td) / "spot_out.pdf"
            Image.new("RGB", (600, 800), (240, 240, 245)).save(src_img, format="PNG", dpi=(300, 300))

            regions = [
                {
                    "channel": "Spot-Foil-Gold",
                    "shape": "rect",
                    "x_norm": 0.1,
                    "y_norm": 0.1,
                    "w_norm": 0.4,
                    "h_norm": 0.2,
                },
                {
                    "channel": "Spot-UV",
                    "shape": "rect",
                    "x_mm": 10.0,
                    "y_mm": 25.0,
                    "w_mm": 20.0,
                    "h_mm": 15.0,
                },
            ]
            res = spot_prepress.build_spot_overprint_pdf(src_img, regions, out_pdf)
            self.assertTrue(res["ok"])
            info = spot_prepress.inspect_spot_channels(out_pdf)
            channels = set(info.get("channels", []))
            self.assertIn("Spot-Foil-Gold", channels)
            self.assertIn("Spot-UV", channels)
            self.assertTrue(bool(info.get("overprint", {}).get("has_overprint")), info.get("overprint"))

    def test_cor_019_saliency_leader_lines_and_legend_height(self) -> None:
        from PIL import Image, ImageDraw
        import _saliency_audit

        with tempfile.TemporaryDirectory() as td:
            for name, size in (("small", (400, 520)), ("large", (1000, 1400))):
                w, h = size
                img = Image.new("RGB", size, (248, 246, 240))
                draw = ImageDraw.Draw(img)
                draw.rectangle([w // 6, h // 8, 5 * w // 6, h // 3], fill=(20, 60, 140))
                draw.ellipse([w // 3, h // 2, 2 * w // 3, 2 * h // 3], fill=(220, 50, 70))
                src = Path(td) / f"poster_{name}.png"
                hm = Path(td) / f"heatmap_{name}.png"
                img.save(src, format="PNG")

                res = _saliency_audit.audit_visual_saliency(src, out_heatmap=hm)
                self.assertIn("hierarchy_score", res)
                self.assertGreaterEqual(res["hierarchy_score"], 0.0)
                self.assertLessEqual(res["hierarchy_score"], 100.0)
                self.assertTrue(hm.is_file())
                self.assertGreater(hm.stat().st_size, 1000)

    def test_cor_020_svg_opt_preserves_defs_aria_and_shrinks(self) -> None:
        import _svg_opt

        rects = "".join(
            f'  <rect x="{(i % 8) * 20}.123456789" y="{(i // 8) * 20}.987654321" '
            f'width="16.000000" height="16.000000" fill="url(#grad1)" />\n'
            f'  <!-- redundant editor comment number {i} for padding and shrink test -->\n'
            for i in range(40)
        )
        verbose_svg = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120" aria-label="Stress Vector Diagram">\n'
            '  <metadata>Verbose creator metadata payload that should be removed during optimization.</metadata>\n'
            '  <defs>\n'
            '    <linearGradient id="grad1" x1="0%" y1="0%" x2="100%" y2="100%">\n'
            '      <stop offset="0%" stop-color="#1E3A8A" />\n'
            '      <stop offset="100%" stop-color="#0EA5E9" />\n'
            '    </linearGradient>\n'
            '  </defs>\n'
            f'{rects}'
            '</svg>\n'
        )
        opt_svg, stats = _svg_opt.optimize_svg_string(verbose_svg)
        self.assertTrue(stats["xml_valid"])
        ET.fromstring(opt_svg)
        self.assertIn("url(#grad1)", opt_svg)
        self.assertIn('aria-label="Stress Vector Diagram"', opt_svg)
        self.assertGreaterEqual(stats["reduction_pct"], 20.0, stats)

    def test_cor_021_visual_diff_v2_fingerprint_and_brand_placeholder_gate(self) -> None:
        from PIL import Image, ImageDraw
        import brand_guide
        import visual_diff

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b_img = Image.new("RGB", (120, 120), (255, 255, 255))
            a_img = Image.new("RGB", (120, 120), (255, 255, 255))
            ImageDraw.Draw(b_img).rectangle([30, 30, 90, 90], fill=(20, 80, 200))
            ImageDraw.Draw(a_img).rectangle([30, 30, 90, 90], fill=(200, 30, 50))
            bp = root / "before.png"
            ap = root / "after.png"
            b_img.save(bp)
            a_img.save(ap)

            # 100% ignore-region mask must be rejected (ok=False with 100% status_reason)
            masked_res = visual_diff.compare_images(bp, ap, ignore_regions=[(0, 0, 120, 120)])
            self.assertFalse(masked_res["ok"], masked_res)
            self.assertIn("100%", str(masked_res.get("status_reason", "")))

            # Color swap on identical coordinates must be detected as diff
            diff_res = visual_diff.compare_images(bp, ap, max_diff_ratio=0.01)
            self.assertFalse(diff_res["ok"])
            self.assertGreater(diff_res["diff_pixels"], 0)

            # Brand compliance must catch TODO/DEMO placeholder leak
            brand_dir = root / "brand_assets"
            brand_dir.mkdir()
            (brand_dir / "index.html").write_text(
                "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>B</title></head>"
                "<body><p>TODO: replace DEMO copy before launch.</p></body></html>",
                encoding="utf-8",
            )
            comp = brand_guide.audit_brand_compliance(brand_dir)
            rules = {str(f.get("rule", "")) for f in comp.get("findings", [])}
            self.assertIn("placeholder-leak", rules, rules)

    def test_cor_022_all_39_cli_zero_heavy_toplevel_imports(self) -> None:
        import _perf_audit

        report = _perf_audit.audit_architecture(check_cli_heavy_imports=True)
        self.assertTrue(report["ok"], report.get("findings"))
        self.assertEqual(report["cli_heavy_imports"], {})
        self.assertTrue(report["brand_isolation_ok"])
        facades = report["facade_lines"]
        self.assertLessEqual(facades["yf_design.py"], 650)
        self.assertLessEqual(facades["visual_diff.py"], 350)
        self.assertLessEqual(facades["project_bundle.py"], 2250)

    def test_cor_023_cold_start_and_import_heap_budgets(self) -> None:
        bench_script = REPO_ROOT / "tools" / "bench_perf.py"
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(bench_script), "--quick", "--assert-budgets", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr}\nstdout={proc.stdout}")
        data = json.loads(proc.stdout)
        self.assertTrue(data["budget_check"]["ok"], data["budget_check"])

    def test_cor_024_warm_browser_pool_5x_stress_isolation(self) -> None:
        import _common

        t0 = time.perf_counter()
        raw_browsers: list[int] = []
        for idx in range(5):
            with _common.open_browser() as b:
                underlying = getattr(b, "_browser", b)
                raw_browsers.append(id(underlying))
                ctx = b.new_context(viewport={"width": 320, "height": 200})
                page = ctx.new_page()
                page.set_content(f"<html><body><p id='v'>{idx}</p></body></html>")
                self.assertEqual(page.locator("#v").inner_text(), str(idx))
                ctx.close()
                if idx == 2:
                    b.close()
        elapsed = time.perf_counter() - t0
        self.assertEqual(len(set(raw_browsers)), 1, f"Expected shared pooled browser, got {raw_browsers}")
        self.assertLess(elapsed, 12.0, f"Warm browser pool 5x took {elapsed:.2f}s")

    def test_cor_025_compact_protocol_and_batch_stress(self) -> None:
        import _batch_runner
        import _compact_output

        verbose_findings = [
            {
                "code": f"STRESS{i:03d}",
                "severity": "warning" if i % 3 else "error",
                "file": f"module_{i}.py",
                "line": i + 1,
                "message": "Verbose diagnostic payload " + ("x" * 180),
                "fix": "Apply remediation step " + ("y" * 120),
            }
            for i in range(150)
        ]
        payload = {"ok": False, "version": "5.55.0", "findings": verbose_findings}
        raw_bytes = len(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
        compact_str = _compact_output.format_agent_json(payload, compact=True)
        compact_bytes = len(compact_str.encode("utf-8"))
        self.assertGreaterEqual(raw_bytes / max(compact_bytes, 1), 10.0)

        manifest = {
            "jobs": [
                {"id": "j1", "cmd": "doctor", "args": ["--help"]},
                {"id": "j2", "cmd": "palette", "args": ["--help"], "depends_on": ["j1"]},
                {"id": "j3", "cmd": "qr", "args": ["--help"], "depends_on": ["j2"]},
            ]
        }
        batch_res = _batch_runner.run_batch_manifest(manifest, compact=True)
        self.assertTrue(batch_res["ok"], batch_res)
        self.assertIn("in_process", batch_res.get("mode", ""))
        self.assertTrue(all(r.get("dispatch") == "in_process" for r in batch_res.get("results", [])))

        skill_md = REPO_ROOT / "yf-design" / "SKILL.md"
        skill_text = skill_md.read_text(encoding="utf-8")
        self.assertLessEqual(len(skill_text), 3000, f"SKILL.md chars={len(skill_text)}")

        refs_dir = REPO_ROOT / "yf-design" / "references"
        total_chars = len(skill_text) + sum(
            len(p.read_text(encoding="utf-8")) for p in refs_dir.glob("*.md")
        )
        self.assertLessEqual(total_chars, 33000, f"Total docs chars={total_chars}")

    def test_cor_026_lazy_module_single_key_patch_no_cext_crash(self) -> None:
        import importlib

        for _ in range(2):
            stub = types.ModuleType("pathway_diagram")
            with _patch_single_module("pathway_diagram", stub):
                fc = importlib.import_module("figure_composer")
                fch = importlib.import_module("figure_chart")
                self.assertIsNotNone(fc)
                self.assertIsNotNone(fch)

    def test_cor_027_pixel_contrast_split_bg_and_fullpage(self) -> None:
        from PIL import Image
        import numpy as np
        from _pixel_contrast import audit_pixel_contrast

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # 1) 白字叠在黑白分裂地平线（含 50% 同色极亮背景），绝不能被前景距离过滤器误剔
            split_img = tdir / "split.png"
            arr = np.zeros((240, 480, 3), dtype=np.uint8)
            arr[:110, :, :] = (246, 248, 250)
            arr[110:, :, :] = (16, 20, 26)
            Image.fromarray(arr).save(split_img)
            box = [{
                "label": "horizon-title",
                "text": "Split Horizon",
                "color": "#f8fafc",
                "font_size_px": 18.0,
                "font_weight": 400,
                "x0": 40, "y0": 80, "x1": 400, "y1": 140,
                "selector": "h1",
            }]
            res_split = audit_pixel_contrast(split_img, box, allow_busy_bg=False)
            codes = {i["code"] for i in res_split["issues"]}
            self.assertIn("R14-BUSY-BG", codes)
            self.assertIn("R14-PIXEL-CONTRAST", codes)
            self.assertGreater(res_split["items"][0]["bg_std"], 0.20)

            # 2) 长页整页截图（高度 2400 > 视口 900），Y 轴必须用各向同性 DPR=1.0 而不按 img_h/vh 拉伸
            tall_img = tdir / "tall.png"
            tall = np.full((2400, 1440, 3), (20, 32, 46), dtype=np.uint8)
            tall[1950:2200, :, :] = (232, 236, 240)
            Image.fromarray(tall).save(tall_img)
            tall_boxes = [
                {"label": "top-ok", "text": "Top", "color": "#f8fafc", "font_size_px": 16.0, "font_weight": 400,
                 "x0": 60, "y0": 60, "x1": 360, "y1": 110, "selector": "h1"},
                {"label": "bottom-low", "text": "Bottom", "color": "#f8fafc", "font_size_px": 16.0, "font_weight": 400,
                 "x0": 60, "y0": 2020, "x1": 360, "y1": 2080, "selector": "p"},
            ]
            res_tall = audit_pixel_contrast(tall_img, tall_boxes, viewport_size=(1440, 900))
            by_lbl = {i["label"]: i for i in res_tall["items"]}
            self.assertTrue(by_lbl["top-ok"]["passed"], by_lbl["top-ok"])
            self.assertFalse(by_lbl["bottom-low"]["passed"], by_lbl["bottom-low"])

    def test_cor_028_dtcg2025_designmd_and_lazy_compat(self) -> None:
        from _ui_kit.dtcg_contrast import _set_dtcg_token_value
        from _ui_kit.design_md import export_design_md
        from _ui_kit.brief_site import build_brief_site

        # 1) 不支持 colorSpace 回退 OKLCH 时必须保持 colorSpace="oklch"，绝不能把 OKLCH 坐标标成原空间
        doc = {
            "color": {
                "accent": {
                    "$type": "color",
                    "$value": {"colorSpace": "xyz-d65", "components": [0.2, 0.2, 0.2], "alpha": 0.9},
                }
            }
        }
        self.assertTrue(_set_dtcg_token_value(doc, "color.accent", "#1F5E51"))
        val = doc["color"]["accent"]["$value"]
        self.assertEqual(val["colorSpace"], "oklch")
        self.assertEqual(val["alpha"], 0.9)
        self.assertEqual(val["hex"], "#1F5E51")

        # 2) 显式 --design-md 优先于简报默认 seed
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            dmd = tdir / "SYS.md"
            dmd.write_text(export_design_md(palette_name="celadon-craft", name="Sys"), encoding="utf-8")
            res = build_brief_site(
                {"brand": "Sys", "tagline": "Calm", "seed": "#8B2635", "features": [{"title": "A", "desc": "B"}]},
                tdir / "site",
                design_md_path=dmd,
            )
            self.assertEqual(res["palette"], "design-md:SYS.md")

        # 3) image_to_psd PEP 562 兼容 urllib 且不拉起 poster
        import image_to_psd
        self.assertTrue(hasattr(image_to_psd, "urllib"))
        self.assertTrue(hasattr(image_to_psd, "write_artifact"))

    def test_cor_029_multi_brand_resolver_orthogonality_and_refiner_lazy(self) -> None:
        from _ui_kit.dtcg_resolver import resolve_dtcg_resolver
        from _ui_kit.multi_brand import build_multi_brand_matrix
        import ui_refiner

        # 1) 多品牌 Resolver 中非默认品牌切换 light/dark 必须产生不同表面色且保留品牌强调色
        with tempfile.TemporaryDirectory() as tmp:
            res = build_multi_brand_matrix(
                [
                    {"id": "celadon", "name": "Celadon", "seed": "#1F5E51"},
                    {"id": "amber", "name": "Amber", "seed": "#B45309"},
                ],
                Path(tmp) / "mb",
            )
            rpath = Path(res["resolver_json"])
            amb_l = resolve_dtcg_resolver(rpath, contexts={"brand": "amber", "theme": "light"})
            amb_d = resolve_dtcg_resolver(rpath, contexts={"brand": "amber", "theme": "dark"})
            cel_d = resolve_dtcg_resolver(rpath, contexts={"brand": "celadon", "theme": "dark"})
            self.assertNotEqual(
                amb_l["tokens"]["semantic"]["bg"]["$value"],
                amb_d["tokens"]["semantic"]["bg"]["$value"],
            )
            self.assertNotEqual(
                amb_d["tokens"]["semantic"]["accent"]["$value"],
                cel_d["tokens"]["semantic"]["accent"]["$value"],
            )

        # 2) ui_refiner PEP 562 必须完整兼容 _REFINER_IDREF_ATTRS 符号导出
        self.assertIn("aria-owns", ui_refiner._REFINER_IDREF_ATTRS)
        self.assertIn("aria-labelledby", ui_refiner._REFINER_IDREF_ATTRS)


if __name__ == "__main__":
    unittest.main()
