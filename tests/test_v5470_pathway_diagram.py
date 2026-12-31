"""Tests for yf-design v5.47.0 Pillar 2: Signaling Pathway & Mechanism Canvas Engine."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pathway_diagram  # noqa: E402


def _sample_mapk_pi3k_spec() -> dict:
    return {
        "title": "RTK / MAPK / PI3K-AKT Signaling Pathway",
        "subtitle": "Compartmentalized signaling with PTM badges and negative feedback",
        "compartments": [
            {"id": "extracellular", "kind": "extracellular", "label": "Extracellular Space"},
            {"id": "membrane", "kind": "membrane", "label": "Plasma Membrane"},
            {"id": "cytoplasm", "kind": "cytoplasm", "label": "Cytoplasm"},
            {"id": "nucleus", "kind": "nucleus", "label": "Nucleus"},
        ],
        "nodes": [
            {"id": "egf", "label": "EGF", "sublabel": "Ligand", "primitive": "ligand", "compartment": "extracellular"},
            {"id": "egfr", "label": "EGFR", "sublabel": "RTK", "primitive": "receptor", "compartment": "membrane", "badge": "P"},
            {"id": "ras", "label": "RAS", "sublabel": "GTPase", "primitive": "protein", "compartment": "cytoplasm"},
            {"id": "raf", "label": "RAF", "sublabel": "MAP3K", "primitive": "kinase", "compartment": "cytoplasm", "badge": "P"},
            {"id": "mek", "label": "MEK1/2", "sublabel": "MAP2K", "primitive": "kinase", "compartment": "cytoplasm", "badge": "P"},
            {"id": "erk", "label": "ERK1/2", "sublabel": "MAPK", "primitive": "kinase", "compartment": "cytoplasm", "badge": ["P", "Ub"]},
            {"id": "pten", "label": "PTEN", "sublabel": "Phosphatase", "primitive": "protein", "compartment": "cytoplasm", "color": "#DC2626"},
            {"id": "pi3k", "label": "PI3K", "sublabel": "p110/p85", "primitive": "kinase", "compartment": "cytoplasm"},
            {"id": "akt", "label": "AKT", "sublabel": "PKB", "primitive": "kinase", "compartment": "cytoplasm", "badge": "P"},
            {"id": "myc", "label": "c-MYC", "sublabel": "TF", "primitive": "tf", "compartment": "nucleus", "badge": "Ac"},
            {"id": "target_dna", "label": "Proliferation", "sublabel": "Target Genes", "primitive": "dna", "compartment": "nucleus"},
        ],
        "edges": [
            {"source": "egf", "target": "egfr", "kind": "bind", "label": "binds"},
            {"source": "egfr", "target": "ras", "kind": "activate", "label": "SOS/GRB2"},
            {"source": "ras", "target": "raf", "kind": "activate"},
            {"source": "raf", "target": "mek", "kind": "catalyze", "label": "phos."},
            {"source": "mek", "target": "erk", "kind": "activate"},
            {"source": "egfr", "target": "pi3k", "kind": "activate"},
            {"source": "pten", "target": "pi3k", "kind": "inhibit", "label": "blocks"},
            {"source": "pi3k", "target": "akt", "kind": "activate"},
            {"source": "erk", "target": "myc", "kind": "translocate", "label": "nuclear import"},
            {"source": "myc", "target": "target_dna", "kind": "activate", "label": "transcription"},
            {"source": "erk", "target": "raf", "kind": "feedback", "label": "neg. feedback"},
        ],
    }


class TestPathwayDiagramV5470(unittest.TestCase):
    def test_render_svg_xml_and_zero_duplicate_defs(self) -> None:
        spec = _sample_mapk_pi3k_spec()
        svg = pathway_diagram.render_pathway_svg(spec, palette_name="nature")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))

        # Verify zero duplicate IDs in <defs>
        defs_ids: list[str] = []
        for elem in root.iter():
            if elem.tag.endswith("defs"):
                for child in elem:
                    cid = child.attrib.get("id")
                    if cid:
                        defs_ids.append(cid)
        self.assertGreaterEqual(len(defs_ids), 6)
        self.assertEqual(len(defs_ids), len(set(defs_ids)), f"Duplicate defs IDs: {defs_ids}")

        # Verify key visual features present
        self.assertIn("pw-marker-inhibit", svg)
        self.assertIn("pw-marker-activate", svg)
        self.assertIn("pw-marker-translocate", svg)
        self.assertIn("pw-marker-bind", svg)
        self.assertIn("pw-marker-catalyze", svg)
        self.assertIn("pw-marker-feedback", svg)
        self.assertIn("Plasma Membrane", svg)
        self.assertIn("Nucleus", svg)
        self.assertIn(">P<", svg)
        self.assertIn(">Ub<", svg)
        self.assertIn(">Ac<", svg)

    def test_export_all_formats_and_drawio_xml(self) -> None:
        spec = _sample_mapk_pi3k_spec()
        with tempfile.TemporaryDirectory() as tmp:
            out_base = Path(tmp) / "mapk_pi3k"
            res = pathway_diagram.render_pathway_diagram(
                spec,
                out_base,
                formats=("svg", "png", "pdf", "drawio"),
                dpi=300,
                palette_name="nature",
            )
            self.assertTrue(res["ok"])
            outputs = res["outputs"]
            for fmt in ("svg", "drawio", "png", "pdf"):
                self.assertIn(fmt, outputs)
                p = Path(outputs[fmt])
                self.assertTrue(p.is_file(), f"Missing {fmt} output at {p}")
                self.assertGreater(p.stat().st_size, 0, f"Empty {fmt} output")

            # Verify .drawio mxGraph XML structure
            drawio_text = Path(outputs["drawio"]).read_text(encoding="utf-8")
            mx = ET.fromstring(drawio_text)
            self.assertEqual(mx.tag, "mxfile")
            cells = mx.findall(".//mxCell")
            self.assertGreater(len(cells), 15)
            self.assertIn("comp_extracellular", drawio_text)
            self.assertIn("comp_membrane", drawio_text)
            self.assertIn("comp_cytoplasm", drawio_text)
            self.assertIn("comp_nucleus", drawio_text)

            # Verify PNG magic bytes & PDF magic bytes
            self.assertEqual(Path(outputs["png"]).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(Path(outputs["pdf"]).read_bytes()[:4], b"%PDF")

    def test_cli_render_exit_zero(self) -> None:
        spec = _sample_mapk_pi3k_spec()
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            out_base = Path(tmp) / "cli_out"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "pathway_diagram.py"),
                    "render",
                    str(spec_path),
                    "--out",
                    str(out_base),
                    "--formats",
                    "svg,drawio",
                    "--palette",
                    "cell",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"CLI stderr: {proc.stderr}\nstdout: {proc.stdout}")
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertTrue(Path(payload["outputs"]["svg"]).is_file())
            self.assertTrue(Path(payload["outputs"]["drawio"]).is_file())


if __name__ == "__main__":
    unittest.main()
