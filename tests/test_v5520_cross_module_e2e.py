"""Cross-module flagship E2E integration tests for yf-design v5.52.0 Pillar 4.

Exercises real end-to-end pipelines across v5.45.0-v5.51.0 using stdlib unittest.TestCase.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _bio_primitives as bp
from _brand_guide.lottie_motion import build_brand_lottie
from _clinical_omics.cross_layout import draw_cross_layout_panel
from _clinical_omics.explainability import (
    draw_shap_beeswarm_panel,
    draw_shap_waterfall_panel,
)
from _clinical_omics.spatial_omics import draw_spatial_tissue_panel
import _credit_roles
import _figure_audit
import _math_consistency
from _poster_factory import spot_prepress
import _prereview_radar
from _project_bundle.ds_scorecard import DIMENSION_WEIGHTS, build_ds_scorecard
import _reporting_checklists
import _saliency_audit
import _statcheck
import _submission_extras
import _supplementary_builder as si
from _svg_opt import optimize_svg_string
from _swiss_grid import (
    audit_swiss_grid_alignment,
    build_swiss_grid_poster,
    compute_swiss_grid_spec,
)
from _ui_audit.wcag22 import audit_wcag22
from _ui_kit.dtcg_compiler import (
    compile_dtcg_tokens,
    export_figma_variables,
    import_figma_variables,
)
from _ui_kit.multi_brand import build_multi_brand_matrix
from _ui_kit.registry import DEFAULT_REGISTRY_COMPONENTS, build_shadcn_registry
import latex_builder
import pathway_diagram
import ui_refiner


class TestV5520CrossModuleE2E(unittest.TestCase):
    """16 cross-module E2E pipelines covering yf-design v5.45.0 through v5.51.0."""

    def test_01_academic_integrity_statcheck_checklist_credit(self) -> None:
        manuscript = (
            "# ICU Mortality Prediction Model\n"
            "## Abstract\n"
            "Structured abstract covering objectives, data sources, methods, performance, and limitations.\n"
            "## Background\n"
            "Intended use and clinical rationale for early risk stratification.\n"
            "## Methods\n"
            "Data source: multi-center cohort. Eligibility criteria and exclusion criteria defined.\n"
            "Missing data handled via multiple imputation and feature engineering.\n"
            "Primary outcome definition was 30-day mortality. Sample size justified by power calculation.\n"
            "Model development used 5-fold cross-validation and hyperparameter tuning.\n"
            "Subgroup analysis evaluated fairness across age and sex.\n"
            "## Results\n"
            "AUROC 0.89 (95% CI 0.87-0.91), calibration, decision curve analysis, external validation.\n"
            "Key tests: t(28) = 2.76, p = .010; F(2, 45) = 3.20, p = 0.050; z = 1.96, p = 0.050.\n"
            "Explainability via SHAP values; code availability on GitHub.\n"
            "## Ethics & Limitations\n"
            "Ethics approval by IRB; limitations and conflict of interest disclosed.\n"
        )
        stat_res = _statcheck.audit_statistical_reporting(manuscript, alpha=0.05)
        self.assertTrue(stat_res["ok"], stat_res["findings"])
        self.assertEqual(stat_res["error_count"], 0)
        self.assertEqual(stat_res["consistent_count"], 3)

        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "paper.md"
            md_path.write_text(manuscript, encoding="utf-8")
            chk_res = _reporting_checklists.audit_reporting_checklist(
                md_path, guideline="tripod-ai"
            )
            self.assertEqual(chk_res["guideline"], "tripod-ai")
            self.assertGreater(chk_res["coverage_pct"], 50.0)

            credit_spec = {
                "title": "ICU Mortality Model",
                "authors": [
                    {
                        "name": "Alice Smith",
                        "roles": {
                            "Conceptualization": "lead",
                            "Methodology": "equal",
                            "Writing – original draft": "lead",
                        },
                    },
                    {
                        "name": "Bob Chen",
                        "roles": {
                            "Software": "lead",
                            "Formal analysis": "equal",
                            "Writing – review & editing": "equal",
                        },
                    },
                ],
            }
            norm = _credit_roles.normalize_credit_spec(credit_spec)
            self.assertEqual(len(norm["authors"]), 2)
            stmt = _credit_roles.format_credit_statement(credit_spec, lang="en")
            self.assertIn("Alice Smith", stmt)
            self.assertIn("Bob Chen", stmt)
            bundle = _credit_roles.export_credit_bundle(credit_spec, Path(td) / "credit")
            self.assertTrue(bundle["ok"])

    def test_02_latex_arxiv_pack_clean_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "paper"
            out = root / "dist"
            (proj / "figs").mkdir(parents=True)
            img = Image.new("RGB", (32, 32), (30, 64, 175))
            img.save(proj / "figs" / "used.png", format="PNG")
            img.save(proj / "figs" / "unused.png", format="PNG")
            (proj / "main.aux").write_text("aux noise\n", encoding="utf-8")
            (proj / "main.log").write_text("log noise\n", encoding="utf-8")
            (proj / "main.bbl").write_text(
                "\\begin{thebibliography}{1}\\bibitem{a} A.\\end{thebibliography}\n",
                encoding="utf-8",
            )
            (proj / "main.tex").write_text(
                "\\documentclass{article}\n"
                "\\usepackage{graphicx}\n"
                "\\begin{document}\n"
                "% private TODO comment\n"
                "\\includegraphics{figs/used}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )

            res = latex_builder.build_arxiv_package(proj, out)
            self.assertTrue(res["ok"])
            included = set(res["included_files"])
            self.assertIn("main.tex", included)
            self.assertIn("figs/used.png", included)
            self.assertNotIn("main.aux", included)
            self.assertNotIn("main.log", included)
            self.assertNotIn("figs/unused.png", included)

            manifest = json.loads((out / "arxiv_manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["ok"])
            tgz = out / "arxiv_submission.tar.gz"
            self.assertTrue(tgz.is_file())
            with tarfile.open(tgz, "r:gz") as tf:
                names = set(tf.getnames())
            self.assertTrue(any(n.endswith("main.tex") for n in names))
            self.assertFalse(any(n.endswith(".aux") or n.endswith(".log") for n in names))

    def test_03_clinical_explainability_spatial_and_cross_layout(self) -> None:
        rng = np.random.default_rng(42)

        fig1, (ax_b, ax_w) = plt.subplots(1, 2, figsize=(11.0, 4.6), dpi=150)
        try:
            feats = ["Age", "CRP", "LDH", "SOFA", "Lactate"]
            bs_res = draw_shap_beeswarm_panel(
                ax_b,
                {
                    "title": "SHAP Summary",
                    "features": feats,
                    "shap_values": rng.normal(0, 0.7, size=(30, 5)),
                    "feature_values": rng.uniform(0, 10, size=(30, 5)),
                },
            )
            self.assertEqual(bs_res["n_features"], 5)
            wf_res = draw_shap_waterfall_panel(
                ax_w,
                {
                    "title": "Patient #12 Waterfall",
                    "base_value": 0.2,
                    "features": ["SOFA", "CRP", "Age"],
                    "shap_values": [0.35, 0.18, -0.09],
                    "feature_values": [8, 120, 62],
                },
            )
            self.assertIn("final_value", wf_res)
            fig1.tight_layout(pad=1.0)
            audit1 = _figure_audit.audit_figure_layout(fig1)
            self.assertEqual(audit1["error_count"], 0, audit1["issues"])
        finally:
            plt.close(fig1)

        xs, ys = np.meshgrid(np.linspace(0, 400, 6), np.linspace(0, 400, 6))
        x, y = xs.ravel(), ys.ravel()
        vals = np.sin(x / 120.0) + np.cos(y / 120.0) + 2.0
        fig2, ax2 = plt.subplots(figsize=(5.4, 4.4), dpi=150)
        try:
            sp_meta = draw_spatial_tissue_panel(
                ax2,
                {
                    "x": x,
                    "y": y,
                    "values": vals,
                    "spot_shape": "hexagon",
                    "show_tissue_outline": True,
                    "scale_bar": {"length": 100.0, "label": "100 μm", "loc": "lower left"},
                    "title": "Spatial MKI67",
                },
            )
            self.assertEqual(sp_meta["n_spots"], 36)
            self.assertTrue(sp_meta["has_scale_bar"])
        finally:
            plt.close(fig2)

        fig3, ax3 = plt.subplots(figsize=(8.0, 6.0), dpi=150)
        try:
            cl_res = draw_cross_layout_panel(
                ax3,
                {
                    "center_type": "heatmap",
                    "title": "Cross-Layout Matrix",
                    "matrix": rng.normal(0, 1.2, size=(5, 6)),
                    "row_labels": [f"G{i}" for i in range(5)],
                    "col_labels": [f"S{j}" for j in range(6)],
                    "top": [{"type": "bar", "name": "Score", "values": rng.uniform(0, 1, 6)}],
                    "right": [{"type": "numbers", "name": "FDR", "values": np.full(5, 0.01), "fmt": "{:.2f}"}],
                },
            )
            self.assertEqual(cl_res["shape"], (5, 6))
        finally:
            plt.close(fig3)

    def test_04_bio_primitives_and_pathway_svg_drawio(self) -> None:
        all_names = bp.list_primitives()
        self.assertGreaterEqual(len(all_names), 40)
        sample_svg = bp.get_primitive_svg("antibody_y", primary="#112233", standalone=True)
        self.assertTrue(ET.fromstring(sample_svg).tag.endswith("svg"))

        spec = {
            "title": "EGFR-MAPK Signaling",
            "compartments": [
                {"id": "extracellular", "kind": "extracellular", "label": "Extracellular"},
                {"id": "membrane", "kind": "membrane", "label": "Membrane"},
                {"id": "cytoplasm", "kind": "cytoplasm", "label": "Cytoplasm"},
                {"id": "nucleus", "kind": "nucleus", "label": "Nucleus"},
            ],
            "nodes": [
                {"id": "egf", "label": "EGF", "primitive": "ligand", "compartment": "extracellular"},
                {"id": "egfr", "label": "EGFR", "primitive": "receptor", "compartment": "membrane", "badge": "P"},
                {"id": "erk", "label": "ERK", "primitive": "kinase", "compartment": "cytoplasm", "badge": "P"},
                {"id": "myc", "label": "c-MYC", "primitive": "tf", "compartment": "nucleus"},
            ],
            "edges": [
                {"source": "egf", "target": "egfr", "kind": "bind"},
                {"source": "egfr", "target": "erk", "kind": "activate"},
                {"source": "erk", "target": "myc", "kind": "translocate"},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "egfr_mapk"
            res = pathway_diagram.render_pathway_diagram(
                spec, out_base, formats=("svg", "drawio"), palette_name="nature"
            )
            self.assertTrue(res["ok"])
            svg_root = ET.fromstring(Path(res["outputs"]["svg"]).read_text(encoding="utf-8"))
            self.assertTrue(svg_root.tag.endswith("svg"))
            mx_root = ET.fromstring(Path(res["outputs"]["drawio"]).read_text(encoding="utf-8"))
            self.assertEqual(mx_root.tag, "mxfile")
            self.assertGreater(len(mx_root.findall(".//mxCell")), 5)

    def test_05_dtcg_tw4_oklch_and_figma_roundtrip(self) -> None:
        dtcg = {
            "color": {
                "brand": {
                    "primary": {
                        "$type": "color",
                        "$value": "#1F5E51",
                        "$extensions": {"mode": {"dark": "#5EEAD4"}},
                    }
                },
                "surface": {
                    "canvas": {
                        "$type": "color",
                        "$value": "#F7F4EE",
                        "$extensions": {"mode": {"dark": "#0F172A"}},
                    }
                },
            },
            "spacing": {"card": {"$type": "dimension", "$value": "24px"}},
        }
        with tempfile.TemporaryDirectory() as td:
            in_p = Path(td) / "tokens.json"
            out_d = Path(td) / "out"
            in_p.write_text(json.dumps(dtcg), encoding="utf-8")

            res = compile_dtcg_tokens(
                in_p, out_d, brand_name="Celadon", formats=("tailwind-v4", "figma")
            )
            self.assertTrue(res["ok"])
            tw_css = Path(res["files"]["tailwind-v4"]).read_text(encoding="utf-8")
            self.assertIn("@theme inline {", tw_css)
            self.assertIn("oklch(", tw_css)

            figma_payload = export_figma_variables(dtcg)
            roundtrip = import_figma_variables(figma_payload)
            self.assertIn("color", roundtrip)
            self.assertIn("brand", roundtrip["color"])
            self.assertIn("primary", roundtrip["color"]["brand"])

    def test_06_shadcn_registry_and_container_queries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "reg"
            res = build_shadcn_registry(out_dir, palette_name="celadon-craft", brand="yf-design")
            self.assertTrue(res["ok"])
            reg = json.loads(Path(res["files"]["registry_json"]).read_text(encoding="utf-8"))
            self.assertEqual(len(reg["items"]), len(DEFAULT_REGISTRY_COMPONENTS))
            card_item = json.loads((out_dir / "items" / "card.json").read_text(encoding="utf-8"))
            css_entry = next(f for f in card_item["files"] if f["path"].endswith(".css"))
            self.assertIn("container-type: inline-size", css_entry["content"])
            self.assertIn("@container", css_entry["content"])

    def test_07_wcag22_and_ui_refiner_r26_r28_closure(self) -> None:
        bad_html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Needs Healing</title>
  <style>
    .btn-no-outline:focus { outline: none; }
    .btn-thin:focus { outline: 1px solid #1F5E51; }
  </style>
</head>
<body>
  <main>
    <h1>Demo</h1>
    <button style="width: 16px; height: 18px;">X</button>
    <img src="bare.png" alt="bare">
  </main>
</body>
</html>
"""
        before = audit_wcag22(bad_html, "before.html", is_html=True)
        before_codes = {f["code"] for f in before}
        self.assertIn("R26-TARGET-SIZE", before_codes)
        self.assertIn("R27-FOCUS-APPEARANCE", before_codes)
        self.assertIn("R28-CLS-RISK", before_codes)

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.html"
            out = Path(td) / "out.html"
            src.write_text(bad_html, encoding="utf-8")
            res = ui_refiner.refine_ui_file(src, out, palette_name="warm-editorial")
            stats = res["stats"]
            self.assertGreaterEqual(stats["r26_target_size_fixed"], 1)
            self.assertGreaterEqual(stats["r27_focus_appearance_fixed"], 1)
            self.assertGreaterEqual(stats["r28_cls_risk_fixed"], 1)

            after_html = out.read_text(encoding="utf-8")
            after = audit_wcag22(after_html, "after.html", is_html=True)
            after_errs = [f for f in after if f["severity"] == "error"]
            self.assertEqual(after_errs, [], after_errs)

    def test_08_saliency_audit_heatmap_and_hierarchy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            hero_path = root / "hero.png"
            im = Image.new("RGB", (240, 360), (16, 18, 24))
            draw = ImageDraw.Draw(im)
            draw.ellipse((70, 40, 170, 140), fill=(255, 224, 92))
            im.save(hero_path, format="PNG")

            hm_path = root / "hero_saliency.png"
            res = _saliency_audit.audit_visual_saliency(hero_path, out_heatmap=hm_path, alpha=0.5)
            self.assertTrue(hm_path.is_file())
            self.assertGreater(res["above_fold_ratio"], 0.55)
            self.assertGreaterEqual(len(res["top_focal_points"]), 1)
            self.assertIn("hierarchy_score", res)

    def test_09_swiss_grid_spec_alignment_and_html(self) -> None:
        spec = compute_swiss_grid_spec(1080, 1350, columns=12, margin_px=60, gutter_px=16, baseline_px=12)
        audit = audit_swiss_grid_alignment(list(spec["focal_zones"].values()), spec, tolerance_px=0.5)
        self.assertTrue(audit["passed"])
        self.assertEqual(audit["alignment_score"], 100.0)
        with tempfile.TemporaryDirectory() as td:
            out_html = Path(td) / "swiss.html"
            res = build_swiss_grid_poster(
                spec,
                out_html,
                palette_name="cobalt-press",
                show_grid_overlay=True,
                title="Musica Viva",
                subtitle="Tonhalle 1958",
            )
            self.assertTrue(out_html.is_file())
            self.assertTrue(res["show_grid_overlay"])

    def test_10_spot_prepress_pdfx4_and_inspect(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_png = root / "base.png"
            im = Image.new("RGB", (600, 800), (22, 32, 48))
            im.save(src_png, format="PNG", dpi=(300, 300))

            out_pdf = root / "foil.pdf"
            proof_png = root / "proof.png"
            regions = [
                {"channel": "Spot-Foil-Gold", "shape": "rect", "x": 0.1, "y": 0.1, "w": 0.8, "h": 0.15},
                {"channel": "Spot-UV", "shape": "circle", "cx": 0.5, "cy": 0.5, "r": 0.2},
            ]
            res = spot_prepress.build_spot_overprint_pdf(
                src_png, regions, out_pdf, bleed_mm=3.0, proof_png=proof_png, pdfx_intent="FOGRA39"
            )
            self.assertTrue(res["ok"])
            self.assertTrue(out_pdf.is_file())
            self.assertTrue(proof_png.is_file())

            info = spot_prepress.inspect_spot_channels(out_pdf)
            channels = set(info.get("channels", []))
            self.assertIn("Spot-Foil-Gold", channels)
            self.assertIn("Spot-UV", channels)

    def test_11_svg_opt_byte_reduction_and_valid_xml(self) -> None:
        verbose_svg = """<?xml version="1.0" encoding="UTF-8"?>
<!-- Generator: Inkscape 1.3.2 verbose comment -->
<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     role="img" aria-labelledby="t1"
     viewBox="0.0000 0.0000 200.0000 100.0000">
  <title id="t1">Chart</title>
  <g id="empty"></g>
  <g><g><rect x="10.0000" y="20.0000" width="80.123456" height="40.987654" fill-opacity="1" /></g></g>
</svg>
"""
        opt_svg, stats = optimize_svg_string(verbose_svg, precision=2)
        self.assertTrue(stats["xml_valid"])
        self.assertLess(stats["optimized_bytes"], stats["original_bytes"])
        self.assertGreater(stats["reduction_pct"], 0.0)
        ET.fromstring(opt_svg)
        self.assertIn("<title", opt_svg)

    def test_12_multi_brand_matrix_and_wcag_apca_table(self) -> None:
        brands = [
            {"id": "celadon", "name": "Celadon Studio", "seed": "#1F5E51", "palette": "celadon-craft"},
            {"id": "amber", "name": "Amber Press", "seed": "#B45309"},
        ]
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "mb"
            res = build_multi_brand_matrix(brands, out_dir)
            self.assertTrue(res["ok"])
            self.assertTrue(res["all_wcag_aa_pass"])
            matrix = json.loads(Path(res["files"]["contrast_matrix_json"]).read_text(encoding="utf-8"))
            self.assertEqual(matrix["brand_count"], 2)
            self.assertIn("wcag_ratio", matrix["brands"]["celadon"]["modes"]["light"]["body"])
            self.assertIn("apca_lc", matrix["brands"]["amber"]["modes"]["dark"]["body"])

    def test_13_lottie_motion_v574_and_offline_preview(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "lottie"
            res = build_brand_lottie(
                "青瓷工坊",
                out_dir,
                style="golden-spiral",
                palette_name="celadon-craft",
                preset="reveal",
                fps=30,
                duration_sec=2.0,
                size_px=256,
            )
            self.assertTrue(res["ok"])
            data = json.loads(Path(res["lottie_json"]).read_text(encoding="utf-8"))
            self.assertEqual(data["v"], "5.7.4")
            self.assertEqual(data["op"], 60)
            self.assertTrue(Path(res["preview_html"]).is_file())

    def test_14_ds_scorecard_five_pillars_and_sarif(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ds"
            root.mkdir()
            (root / "tokens.dtcg.json").write_text(
                json.dumps({"color": {"brand": {"primary": {"$type": "color", "$value": "#1F5E51"}}}}),
                encoding="utf-8",
            )
            (root / "tokens.css").write_text(
                ":root { color-scheme: light dark; --bg: #FAF7F2; --fg: #1F1D1A; }\n"
                ":focus-visible { outline: 2px solid var(--fg); }\n",
                encoding="utf-8",
            )
            sarif_out = Path(td) / "out" / "scorecard.sarif.json"
            res = build_ds_scorecard(root, out_dir=Path(td) / "out", brand_name="Demo", sarif_out=sarif_out)
            self.assertAlmostEqual(sum(DIMENSION_WEIGHTS.values()), 1.0, places=6)
            self.assertTrue(Path(res["html_path"]).is_file())
            self.assertTrue(sarif_out.is_file())
            sarif = json.loads(sarif_out.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")

    def test_15_math_consistency_and_prereview_radar_sarif(self) -> None:
        text = (
            "# Sepsis Prediction Model\n"
            "## Abstract\n"
            "We evaluate an intensive care unit (ICU) model using area under the receiver operating characteristic curve (AUROC).\n"
            "## Methods\n"
            "We optimize loss $\\mathcal{L} = \\alpha + \\beta$, where $\\alpha$ denotes learning rate and $\\beta$ is momentum.\n"
            "Sample size was justified by power calculation with eligibility criteria and missing data imputation.\n"
            "## Results\n"
            "Model achieved AUROC = 0.89 (95% CI [0.86, 0.92]), t(28) = 2.76, p = 0.010 with updated $\\alpha$ and $\\beta$.\n"
            "## Data Availability\n"
            "Zenodo repository. ## Code Availability\nGitHub repository. ## Ethics\nIRB approved.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / "paper.md"
            doc.write_text(text, encoding="utf-8")
            math_sarif = root / "math.sarif.json"
            math_res = _math_consistency.audit_math_and_acronyms(doc, sarif_out=math_sarif)
            self.assertTrue(math_res["ok"], math_res["findings"])
            self.assertEqual(json.loads(math_sarif.read_text(encoding="utf-8"))["version"], "2.1.0")

            radar_sarif = root / "radar.sarif.json"
            radar_res = _prereview_radar.run_prereview_audit(
                doc, out_dir=root / "radar", guideline="tripod-ai", venue="nature", sarif_out=radar_sarif
            )
            self.assertEqual(len(radar_res["axes"]), 5)
            self.assertTrue((root / "radar" / "prereview_radar.html").is_file())
            self.assertEqual(json.loads(radar_sarif.read_text(encoding="utf-8"))["version"], "2.1.0")

    def test_16_supplementary_and_submission_extras_pack(self) -> None:
        si_spec = {
            "title": "Unified Layout Study",
            "authors": ["Alice Zhang", "Bob Li"],
            "notes": [{"id": "S1", "title": "Protocol", "body": "Training details."}],
            "figures": [{"id": "S1", "caption": "Ablation.", "path": "figs/a.png"}],
            "tables": [
                {
                    "id": "S1",
                    "caption": "Metrics.",
                    "headers": ["Dataset", "AUC"],
                    "rows": [["Cohort A", "0.94"]],
                }
            ],
            "equations": [{"id": "S1", "expr": r"\mathcal{L} = \lambda_1 \mathcal{L}_1", "where": "lambda_1 weight"}],
        }
        main_tex = "See Fig. S1, Table S1, Eq. (S1), and Supplementary Note S1."
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            si_res = si.build_supplementary_pack(si_spec, root / "si", main_manuscript=main_tex, build_docx=True)
            self.assertTrue(si_res["ok"])
            self.assertTrue(si_res["cross_ref_ok"])
            with zipfile.ZipFile(si_res["docx_path"], "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("oMath", doc_xml)

            cover_res = _submission_extras.build_cover_letter(
                {
                    "venue": "nature",
                    "title": "Unified Layout Study",
                    "authors": ["Alice Zhang"],
                    "corresponding_author": {"name": "Alice Zhang", "email": "a@example.edu"},
                    "novelty_pitch": "A unified framework.",
                },
                root / "cover",
            )
            self.assertTrue(cover_res["ok"])
            self.assertTrue(Path(cover_res["files"]["docx"]).is_file())

            krt_res = _submission_extras.build_star_methods_krt(
                {
                    "resources": [
                        {
                            "category": "Antibodies",
                            "reagent": "Rabbit anti-H3K27ac",
                            "source": "Abcam",
                            "identifier": "RRID:AB_2118291",
                        }
                    ]
                },
                root / "krt",
            )
            self.assertTrue(krt_res["ok"])
            self.assertEqual(krt_res["warnings"], [])


if __name__ == "__main__":
    unittest.main()
