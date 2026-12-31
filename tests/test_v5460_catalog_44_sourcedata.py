"""Unit tests for yf-design v5.46.0 Pillar 4: 44-Type Catalog, Source Data .xlsx Export & Doc Sync."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import openpyxl

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import figure_chart
import figure_clinical_omics

NEW_TYPES = ("shap_beeswarm", "shap_waterfall", "spatial_tissue", "cross_layout")


class TestV5460Catalog44SourceData(unittest.TestCase):
    def test_catalog_registered_28_clinical_44_total(self) -> None:
        types = figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES
        for t in NEW_TYPES:
            self.assertIn(t, types)
        self.assertEqual(len(types), 28)

        # Ensure figure_clinical_omics.py stays compact (<200 lines)
        cli_path = SCRIPTS_DIR / "figure_clinical_omics.py"
        line_count = len(cli_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 200, f"figure_clinical_omics.py has {line_count} lines")

    def test_reference_doc_sync_bounds_and_fences(self) -> None:
        ref_path = REPO_ROOT / "yf-design" / "references" / "image-and-figures.md"
        text = ref_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 90, f"image-and-figures.md has {len(lines)} lines")
        fence_count = sum(1 for ln in lines if ln.strip().startswith("```"))
        self.assertEqual(fence_count % 2, 0, "Unbalanced markdown code fences")
        self.assertIn("44", text)
        for t in NEW_TYPES:
            self.assertIn(t, text)

    def test_source_data_xlsx_export_all_four_new_types_with_numpy(self) -> None:
        spec = {
            "title": "v5.46.0 Pillar 4 Multi-Panel Source Data",
            "panels": [
                {
                    "panel_tag": "a",
                    "type": "shap_beeswarm",
                    "title": "SHAP Beeswarm",
                    "shap_values": np.array([[0.12, -0.34, 0.56], [-0.08, 0.25, -0.19]]),
                    "feature_values": np.array([[1.1, 2.2, 3.3], [4.4, 5.5, 6.6]]),
                    "feature_names": ["Age", "BMI", "CRP"],
                    "sample_ids": ["P1", "P2"],
                },
                {
                    "panel_tag": "b",
                    "type": "shap_waterfall",
                    "title": "SHAP Waterfall",
                    "shap_values": np.array([0.42, -0.15, 0.28]),
                    "feature_values": np.array([62.0, 24.5, 18.2]),
                    "feature_names": ["Age", "BMI", "CRP"],
                    "base_value": np.float64(0.31),
                },
                {
                    "panel_tag": "c",
                    "type": "spatial_tissue",
                    "title": "Spatial Tissue",
                    "coords": np.array([[10.0, 20.0], [15.5, 25.0], [30.2, 12.8]]),
                    "values": np.array([1.5, 3.2, 0.7]),
                    "labels": np.array(["Tumor", "Stroma", "Immune"]),
                    "spot_ids": ["BC1", "BC2", "BC3"],
                },
                {
                    "panel_tag": "d",
                    "type": "cross_layout",
                    "title": "Cross Layout",
                    "matrix": np.array([[0.91, 0.85], [0.78, 0.94]]),
                    "row_labels": ["Model_A", "Model_B"],
                    "col_labels": ["AUC", "F1"],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out_xlsx = Path(td) / "source_data_v5460.xlsx"
            res = figure_chart.export_source_data_xlsx(spec, out_xlsx)
            self.assertTrue(res["ok"])
            self.assertTrue(out_xlsx.is_file())
            self.assertEqual(res["panels"], 4)

            wb = openpyxl.load_workbook(out_xlsx)
            self.assertEqual(wb.sheetnames, ["README", "Panel_a", "Panel_b", "Panel_c", "Panel_d"])

            ws_a = wb["Panel_a"]
            self.assertEqual([c.value for c in ws_a[1]], ["Sample", "Feature", "SHAP_Value", "Feature_Value"])
            self.assertEqual(ws_a.max_row, 7)  # 1 header + 2*3 rows
            self.assertAlmostEqual(ws_a.cell(row=2, column=3).value, 0.12)

            ws_b = wb["Panel_b"]
            self.assertEqual([c.value for c in ws_b[1]], ["Feature", "SHAP_Value", "Feature_Value", "Base_Value"])
            self.assertEqual(ws_b.max_row, 4)  # 1 header + 3 features
            self.assertAlmostEqual(ws_b.cell(row=2, column=4).value, 0.31)

            ws_c = wb["Panel_c"]
            self.assertEqual([c.value for c in ws_c[1]], ["Spot_ID", "X", "Y", "Value", "Label"])
            self.assertEqual(ws_c.max_row, 4)  # 1 header + 3 spots
            self.assertEqual(ws_c.cell(row=2, column=5).value, "Tumor")

            ws_d = wb["Panel_d"]
            self.assertEqual([c.value for c in ws_d[1]], ["Row", "AUC", "F1"])
            self.assertEqual(ws_d.max_row, 3)  # 1 header + 2 rows
            self.assertAlmostEqual(ws_d.cell(row=3, column=3).value, 0.94)

    def test_source_data_variants_items_xy_cells(self) -> None:
        spec = {
            "panels": [
                {
                    "panel_tag": "a",
                    "type": "shap_waterfall",
                    "base_value": 0.2,
                    "items": [
                        {"feature": "TP53", "shap_value": np.float64(0.35), "feature_value": 1},
                        {"feature": "KRAS", "value": -0.1, "feature_value": 0},
                    ],
                },
                {
                    "panel_tag": "b",
                    "type": "spatial_tissue",
                    "x": np.array([1.0, 2.0]),
                    "y": np.array([3.0, 4.0]),
                    "expression": np.array([0.8, 1.9]),
                    "clusters": ["C0", "C1"],
                },
                {
                    "panel_tag": "c",
                    "type": "cross_layout",
                    "cells": [
                        {"row": 0, "col": 0, "label": "H&E", "value": 1.0},
                        {"row": 0, "col": 1, "label": "Overlay", "value": np.float64(0.88)},
                    ],
                },
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            out_xlsx = Path(td) / "variants.xlsx"
            res = figure_chart.export_source_data_xlsx(spec, out_xlsx)
            self.assertTrue(res["ok"])
            wb = openpyxl.load_workbook(out_xlsx)
            self.assertEqual(wb["Panel_a"].max_row, 3)
            self.assertEqual(wb["Panel_b"].max_row, 3)
            self.assertEqual(wb["Panel_c"].max_row, 3)
            self.assertAlmostEqual(wb["Panel_c"].cell(row=3, column=4).value, 0.88)


if __name__ == "__main__":
    unittest.main()
