"""v5.44.0 Pillar 2 tests: Top-Venue Rebuttal 2.0 in yf-design/scripts/latex_builder.py."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import latex_builder  # noqa: E402

try:
    import pymupdf  # type: ignore
except ImportError:
    import fitz as pymupdf  # type: ignore


def _write_tiny_png(path: Path, width: int = 160, height: int = 80, rgb: tuple[int, int, int] = (56, 102, 148)) -> Path:
    """Write a valid solid-color RGB PNG using only Python stdlib."""
    raw_row = b"\x00" + bytes(rgb) * width
    raw = raw_row * height

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, level=6)) + _chunk(b"IEND", b"")
    path.write_bytes(png)
    return path


def _make_full_rebuttal_spec(fig_path: Path) -> dict:
    return {
        "title": "Unified Adaptive Calibration for Multi-Domain Transformers",
        "authors": ["Alice Chen", "Bob Lin"],
        "affiliations": "Example Institute of AI",
        "journal": "NeurIPS 2026",
        "manuscript_id": "NIPS-2026-4412",
        "date": "2026-12-31",
        "blind_mode": "double-blind",
        "cover_letter": "We thank the Area Chair and all reviewers for their constructive feedback.",
        "common_responses": [
            {
                "reviewers": ["R1", "R2", "R3"],
                "title": "Additional Out-of-Distribution Benchmarks",
                "comment": "Please evaluate generalization under stronger distribution shifts.",
                "response": "We added ImageNet-C, DomainNet, and a sensitivity ablation (Table R1, Figure R1).",
                "location": "Section 4.3, p. 7",
                "revision": "Across all shifted benchmarks, our method improves top-1 accuracy by +2.4 points.",
                "table": {
                    "caption": "Out-of-distribution accuracy comparison (%).",
                    "headers": ["Method", "IN-C", "IN-R", "DomainNet", "Avg"],
                    "rows": [
                        ["Baseline", "61.2", "44.8", "39.1", "48.4"],
                        ["Ours", "63.8", "47.1", "41.5", "50.8"],
                    ],
                    "note": "Higher is better; averaged over 3 seeds.",
                },
                "figure": {
                    "path": str(fig_path),
                    "caption": "Calibration error curve across shift severities.",
                    "width": 0.65,
                },
            }
        ],
        "reviewers": [
            {
                "name": "Reviewer 1",
                "summary": "We appreciate the positive assessment and address the remaining ablation request.",
                "points": [
                    {
                        "id": "R1.C1",
                        "location": "Section 4.4, p. 8",
                        "status": "Revised",
                        "comment": "How sensitive is the model to temperature initialization?",
                        "response": "Table R2 reports the ablation over initialization values.",
                        "table": {
                            "caption": "Temperature initialization ablation.",
                            "headers": ["Init T", "ECE", "NLL"],
                            "rows": [
                                ["0.5", "0.041", "1.12"],
                                ["1.0", "0.032", "1.05"],
                                ["2.0", "0.035", "1.08"],
                            ],
                        },
                        "revision": "Added Table R2 showing stable calibration for T in [0.5, 2.0].",
                    }
                ],
            }
        ],
    }


class V5440RebuttalV2Tests(unittest.TestCase):
    def test_01_full_rebuttal_common_responses_tables_figures_compile(self) -> None:
        """Full rebuttal with common_responses, reviewer badges, Table R1/R2, Figure R1 compiles via Tectonic."""
        with tempfile.TemporaryDirectory(prefix="yf-v5440-reb-full-") as td:
            td_p = Path(td)
            fig_src = _write_tiny_png(td_p / "shift_curve.png")
            spec = _make_full_rebuttal_spec(fig_src)
            out_dir = td_p / "proj"

            gen = latex_builder.generate_latex_project(spec, out_dir, template="rebuttal")
            self.assertTrue(gen["ok"], gen["lint"])
            self.assertEqual(gen["lint"]["issues"], [])
            tex_txt = Path(gen["tex"]).read_text(encoding="utf-8")

            self.assertIn("Global Response to Common Concerns", tex_txt)
            self.assertIn("[R1, R2, R3]", tex_txt)
            self.assertIn("Table R1:", tex_txt)
            self.assertIn("Table R2:", tex_txt)
            self.assertIn("Figure R1:", tex_txt)
            self.assertIn(r"\resizebox{\linewidth}{!}", tex_txt)
            self.assertTrue((out_dir / "figures" / "fig_r1_shift_curve.png").is_file())
            self.assertIn("figures/fig_r1_shift_curve.png", tex_txt)
            self.assertIn("Anonymous Authors", tex_txt)
            self.assertNotIn("Alice Chen", tex_txt)

            engine, _ = latex_builder.detect_tex_engine(REPO)
            if not engine:
                self.skipTest("No LaTeX compiler detected")
            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            pdf_p = Path(comp["output"])
            self.assertTrue(pdf_p.is_file())
            with pymupdf.open(pdf_p) as doc:
                full_txt = "\n".join(pg.get_text("text") for pg in doc)
            self.assertIn("Global Response to Common Concerns", full_txt)
            self.assertIn("Table R1", full_txt)
            self.assertIn("Table R2", full_txt)
            self.assertIn("Figure R1", full_txt)

    def test_02_compact_1page_rebuttal_within_limit(self) -> None:
        """compact-1page layout uses two-column 9pt, defaults to double-blind, and passes max_pages=1 check."""
        spec = {
            "title": "Compact Adaptive Calibration",
            "authors": ["Secret Author"],
            "affiliations": "Secret Lab",
            "journal": "CVPR 2027",
            "manuscript_id": "CVPR-2027-0192",
            "layout": "compact-1page",
            "common_responses": [
                {
                    "reviewers": ["R1", "R2"],
                    "title": "Compute Overhead",
                    "response": "Overhead is 1.2% wall-clock time on a single GPU.",
                    "table": {
                        "caption": "Latency breakdown (ms).",
                        "headers": ["Model", "Fwd", "Calib", "Total"],
                        "rows": [["Baseline", "12.0", "0.0", "12.0"], ["Ours", "12.0", "0.14", "12.14"]],
                    },
                }
            ],
            "reviewers": [
                {
                    "name": "Reviewer 1",
                    "points": [
                        {
                            "id": "R1.C1",
                            "comment": "Please clarify hyperparameter selection.",
                            "response": "Selected via validation ECE on held-out split.",
                        }
                    ],
                },
                {
                    "name": "Reviewer 2",
                    "points": [
                        {
                            "id": "R2.C1",
                            "comment": "Does it work for ViT-L?",
                            "response": "Yes, top-1 improves by +1.1% with lower ECE.",
                        }
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5440-reb-1p-") as td:
            gen = latex_builder.generate_latex_project(spec, Path(td) / "proj", template="rebuttal")
            self.assertTrue(gen["ok"], gen["lint"])
            tex_txt = Path(gen["tex"]).read_text(encoding="utf-8")
            self.assertIn("twocolumn", tex_txt)
            self.assertIn("0.55in", tex_txt)
            self.assertIn("0.18in", tex_txt)
            self.assertIn("Anonymous Authors", tex_txt)
            self.assertNotIn("Secret Author", tex_txt)
            self.assertNotIn("Secret Lab", tex_txt)
            self.assertIn("yf-rebuttal-max-pages: 1", tex_txt)

            engine, _ = latex_builder.detect_tex_engine(REPO)
            if not engine:
                self.skipTest("No LaTeX compiler detected")
            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            chk = comp.get("rebuttal_page_check")
            self.assertIsNotNone(chk, comp)
            self.assertEqual(chk["max_pages"], 1)
            self.assertEqual(chk["actual_pages"], 1)
            self.assertFalse(chk["page_limit_exceeded"])

    def test_03_compact_1page_overflow_detected(self) -> None:
        """Multi-page compact-1page rebuttal sets page_limit_exceeded=True."""
        long_para = " ".join(
            [
                "We ran comprehensive controlled ablations across five distinct datasets and three random seeds "
                "to confirm robustness under domain shift, label noise, and calibration temperature perturbations."
            ]
            * 10
        )
        points = [
            {
                "id": f"R1.C{i}",
                "comment": f"Detailed concern {i} regarding empirical rigor and theoretical bounds.",
                "response": long_para,
                "revision": f"Updated Section 4.{i} with extended proofs and empirical curves.",
            }
            for i in range(1, 7)
        ]
        spec = {
            "title": "Overflow Rebuttal Test",
            "layout": "compact-1page",
            "journal": "ICLR 2027",
            "manuscript_id": "ICLR-2027-9001",
            "reviewers": [{"name": "Reviewer 1", "points": points}],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5440-reb-ovf-") as td:
            gen = latex_builder.generate_latex_project(spec, Path(td) / "proj", template="rebuttal")
            self.assertTrue(gen["ok"], gen["lint"])
            engine, _ = latex_builder.detect_tex_engine(REPO)
            if not engine:
                self.skipTest("No LaTeX compiler detected")
            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            chk = comp.get("rebuttal_page_check")
            self.assertIsNotNone(chk, comp)
            self.assertEqual(chk["max_pages"], 1)
            self.assertGreater(chk["actual_pages"], 1)
            self.assertTrue(chk["page_limit_exceeded"])


if __name__ == "__main__":
    unittest.main()
