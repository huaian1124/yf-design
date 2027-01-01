"""yf-design v5.51.0 Pillar 2: Supplementary Information 自动打包器与交叉引用审计测试。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _supplementary_builder as si


def _sample_spec(fig_path: str = "figs/ablation.png") -> dict:
    return {
        "title": "Unified Scientific Layout Optimization",
        "authors": ["Alice Zhang", "Bob Li"],
        "venue": "Nature Communications (2026)",
        "notes": [
            {
                "id": "S1",
                "title": "Extended Hyperparameter Protocol",
                "body": "All models were trained with cosine decay and weight decay 1e-4.\n\nRandom seeds were fixed at 42.",
            }
        ],
        "figures": [
            {"id": "S1", "caption": "Extended ablation across datasets.", "path": fig_path},
            {"id": "S2", "caption": "Convergence curves under noise.", "path": fig_path},
        ],
        "tables": [
            {
                "id": "S1",
                "caption": "Per-dataset metrics (mean ± std).",
                "headers": ["Dataset", "AUC", "F1"],
                "rows": [
                    ["Cohort A", "0.942", "0.881"],
                    ["Cohort B", "0.918", "0.854"],
                ],
                "note": "Values averaged over 5 folds.",
            }
        ],
        "equations": [
            {
                "id": "S1",
                "expr": r"\mathcal{L}_{\mathrm{SI}} = \lambda_1 \mathcal{L}_{\mathrm{align}} + \lambda_2 \mathcal{L}_{\mathrm{reg}}",
                "where": "lambda_1 and lambda_2 balance alignment and regularization",
            }
        ],
    }


class TestV5510Supplementary(unittest.TestCase):
    def test_latex_s_prefix_macros_and_labels(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-si-tex-") as td:
            out_dir = Path(td) / "out"
            res = si.build_supplementary_pack(_sample_spec(), out_dir, build_docx=False)
            self.assertTrue(res["ok"])
            tex = Path(res["tex_path"]).read_text(encoding="utf-8")
            self.assertIn(r"\renewcommand{\thefigure}{S\arabic{figure}}", tex)
            self.assertIn(r"\renewcommand{\thetable}{S\arabic{table}}", tex)
            self.assertIn(r"\renewcommand{\theequation}{S\arabic{equation}}", tex)
            self.assertIn(r"\renewcommand{\thesection}{Supplementary Note S\arabic{section}}", tex)
            self.assertIn(r"\toprule", tex)
            self.assertIn(r"\midrule", tex)
            self.assertIn(r"\bottomrule", tex)
            self.assertIn(r"\includegraphics", tex)
            self.assertIn(r"\label{fig:S1}", tex)
            self.assertIn(r"\label{tab:S1}", tex)
            self.assertIn(r"\label{eq:S1}", tex)
            self.assertIn(r"\label{note:S1}", tex)
            self.assertIsNone(res["docx_path"])

    def test_docx_generation_with_tbl_header(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-si-docx-") as td:
            out_dir = Path(td) / "out"
            res = si.build_supplementary_pack(_sample_spec(), out_dir, build_docx=True)
            self.assertTrue(res["ok"])
            docx_path = Path(res["docx_path"])
            self.assertTrue(docx_path.is_file())
            with zipfile.ZipFile(docx_path, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("w:tblHeader", doc_xml)
            self.assertIn("w:cantSplit", doc_xml)
            self.assertIn("oMath", doc_xml)
            self.assertIn("Cohort A", doc_xml)
            self.assertIn("Supplementary Note S1", doc_xml)

    def test_cross_reference_audit_missing_and_uncited(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-si-audit-") as td:
            out_dir = Path(td) / "out"
            main_tex = (
                "As shown in Fig. S1 and Table S9, the loss follows Eq. (S1). "
                "Details appear in Supplementary Note S1. % Fig. S2 is commented out\n"
            )
            res = si.build_supplementary_pack(_sample_spec(), out_dir, main_manuscript=main_tex, build_docx=False)
            self.assertFalse(res["cross_ref_ok"])
            self.assertIn("Table S9", res["missing_in_si"])
            self.assertIn("Fig. S2", res["uncited_in_main"])
            self.assertIn("Table S1", res["uncited_in_main"])

            manifest = json.loads(Path(res["manifest_path"]).read_text(encoding="utf-8"))
            self.assertFalse(manifest["audit"]["cross_ref_ok"])
            self.assertEqual(manifest["audit"]["missing_in_si"], res["missing_in_si"])

    def test_cross_reference_audit_clean_match(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-si-clean-") as td:
            out_dir = Path(td) / "out"
            main_tex = (
                "We report extended ablations in Fig. S1 and Fig. S2, metrics in Table S1, "
                "derivation in Eq. (S1), and settings in Supplementary Note S1."
            )
            res = si.build_supplementary_pack(_sample_spec(), out_dir, main_manuscript=main_tex, build_docx=False)
            self.assertTrue(res["cross_ref_ok"])
            self.assertEqual(res["missing_in_si"], [])
            self.assertEqual(res["uncited_in_main"], [])

    def test_cli_supplementary_json(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-si-cli-") as td:
            spec_path = Path(td) / "si_spec.json"
            main_path = Path(td) / "main.tex"
            out_dir = Path(td) / "out"
            spec_path.write_text(json.dumps(_sample_spec(), ensure_ascii=False), encoding="utf-8")
            main_path.write_text(
                "See Fig. S1, Fig. S2, Table S1, Eq. (S1), and Supplementary Note S1.",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "latex_builder.py"),
                    "supplementary",
                    str(spec_path),
                    "--out-dir",
                    str(out_dir),
                    "--main-text",
                    str(main_path),
                    "--no-docx",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["cross_ref_ok"])
            self.assertTrue(Path(payload["tex_path"]).is_file())
            self.assertTrue(Path(payload["manifest_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
