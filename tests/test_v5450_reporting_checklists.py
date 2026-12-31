"""Tests for yf-design v5.45.0 Pillar 2: Biomedical & Clinical AI Reporting Checklists."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _common import import_pymupdf  # noqa: E402
from _reporting_checklists import (  # noqa: E402
    REPORTING_CHECKLISTS,
    audit_reporting_checklist,
    main,
)


_RICH_TRIPOD_EN = """
# Machine learning prediction model for ICU mortality

## Abstract
A structured abstract describing objectives, data, methods, performance, and limitations.

## Background
Intended use and clinical rationale for early risk stratification in critical care.

## Methods
Data source: multi-center retrospective cohort from 2019 to 2024.
Eligibility criteria included adult patients; exclusion criteria removed stays under 24h.
Missing data were handled with multiple imputation and feature engineering.
Primary outcome definition was 30-day mortality assessed blindly.
Sample size exceeded 20 events per parameter based on power calculation.
Model development used 5-fold cross-validation and hyperparameter tuning.
Subgroup analysis evaluated algorithmic fairness across age and sex.

## Results
Internal validation achieved AUROC 0.89 (95% CI 0.87-0.91) with good calibration and decision curve analysis.
External validation in an independent cohort confirmed performance.
Explainability used SHAP values; code availability is on GitHub.

## Ethics & Limitations
Ethics approval was granted by the IRB; limitations and conflict of interest are disclosed.
"""

_SPARSE_TEXT = """
# Short Draft
This preliminary note discusses a clinical topic without details.
"""

_RICH_TRIPOD_ZH = """
# 基于深度学习的脓毒症预测模型研究
摘要：本研究旨在构建临床预测模型并完成外部验证。
临床背景：明确预期用途与临床价值。
数据来源：多中心回顾性队列，纳入标准与排除标准明确。
预处理：对缺失值进行插补并开展特征工程。
主要结局：结局定义为28天死亡率。
样本量：基于功效分析确定。
模型开发：采用交叉验证与超参数调优，并进行公平性亚组分析。
性能指标：报告曲线下面积、校准曲线和决策曲线。
外部验证：在独立队列中验证。
可解释性：提供代码可用性与数据可用性声明。
伦理审查：已获批准，并披露利益冲突与局限性。
"""


class TestReportingChecklists(unittest.TestCase):
    def test_all_four_guidelines_schema(self) -> None:
        expected = {"tripod-ai", "strobe", "arrive", "consort-2025"}
        self.assertEqual(set(REPORTING_CHECKLISTS.keys()), expected)
        for key, spec in REPORTING_CHECKLISTS.items():
            items = spec["items"]
            self.assertGreaterEqual(len(items), 12, f"{key} should have >=12 items")
            self.assertLessEqual(len(items), 16, f"{key} should have <=16 items")
            ids = [it["id"] for it in items]
            self.assertEqual(len(ids), len(set(ids)), f"{key} has duplicate item IDs")
            for it in items:
                for field in ("id", "section", "item", "required", "patterns"):
                    self.assertIn(field, it, f"{key}:{it} missing {field}")
                self.assertTrue(len(it["patterns"]) >= 2)

    def test_rich_vs_sparse_coverage_tripod_and_zh(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rich_md = root / "rich.md"
            sparse_md = root / "sparse.md"
            zh_txt = root / "zh.txt"
            rich_md.write_text(_RICH_TRIPOD_EN, encoding="utf-8")
            sparse_md.write_text(_SPARSE_TEXT, encoding="utf-8")
            zh_txt.write_text(_RICH_TRIPOD_ZH, encoding="utf-8")

            rich_res = audit_reporting_checklist(rich_md, guideline="tripod-ai")
            sparse_res = audit_reporting_checklist(sparse_md, guideline="tripod-ai")
            zh_res = audit_reporting_checklist(zh_txt, guideline="tripod-ai")

            self.assertGreater(rich_res["coverage_pct"], 85.0)
            self.assertEqual(rich_res["required_reported"], rich_res["required_total"])
            self.assertLess(sparse_res["coverage_pct"], 25.0)
            self.assertGreater(rich_res["coverage_pct"], sparse_res["coverage_pct"])
            self.assertGreater(zh_res["coverage_pct"], 85.0)

    def test_strobe_arrive_consort_scanning(self) -> None:
        samples = {
            "strobe": (
                "A cohort study evaluating exposure and confounders. Objective, setting, follow-up, "
                "eligibility, data source, selection bias, sample size, multivariable regression, "
                "participant flow diagram, baseline characteristics, Table 1, adjusted hazard ratio 95% CI, "
                "limitations, funding and ethics."
            ),
            "arrive": (
                "Experimental unit with control group, n=10 per group, sample size by power analysis. "
                "Exclusion criteria, randomised allocation, blinded outcome assessment, primary outcome, "
                "ANOVA statistical analysis, male C57BL/6 mice 8 weeks old, isoflurane anesthesia, 10 mg/kg intraperitoneal, "
                "mean ± SD p < 0.01, SPF housing 12h light, protocol registered, IACUC approval, data availability."
            ),
            "consort-2025": (
                "A randomized controlled trial (NCT12345678, ClinicalTrials.gov) with structured abstract. "
                "Statistical analysis plan and data sharing. Parallel-group 1:1 allocation ratio, multi-center eligibility. "
                "Intervention vs placebo, primary outcome, secondary outcome. Sample size power 80% alpha 0.05 dropout. "
                "Allocation concealment with permuted block, double-blind. Intention-to-treat analysis. "
                "CONSORT diagram, lost to follow-up, hazard ratio 95% CI, adverse events reported."
            ),
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for guide, text in samples.items():
                p = root / f"{guide}.tex"
                p.write_text(text, encoding="utf-8")
                res = audit_reporting_checklist(p, guideline=guide)
                self.assertGreaterEqual(res["coverage_pct"], 85.0, f"{guide} coverage too low: {res}")
                self.assertTrue(all(it["location"].startswith("L") for it in res["items"] if it["reported"]))

    def test_pdf_and_docx_scanning_and_all_exports(self) -> None:
        import docx as _docx

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Create real minimal PDF with PyMuPDF
            pdf_path = root / "manuscript.pdf"
            pymupdf = import_pymupdf()
            pdf = pymupdf.open()
            page = pdf.new_page()
            page.insert_text((72, 72), "A machine learning prediction model study with structured abstract.")
            page.insert_text((72, 92), "External validation achieved AUROC 0.91 and calibration (95% CI, _test_ & $100 #1).")
            pdf.save(str(pdf_path))
            pdf.close()

            out_md = root / "out" / "checklist.md"
            out_tex = root / "out" / "checklist.tex"
            out_docx = root / "out" / "checklist.docx"
            out_sarif = root / "out" / "checklist.sarif.json"

            res = audit_reporting_checklist(
                pdf_path,
                guideline="tripod-ai",
                out_md=out_md,
                out_tex=out_tex,
                out_docx=out_docx,
                sarif_out=out_sarif,
            )

            self.assertGreater(res["reported_items"], 0)
            self.assertTrue(any(it["location"] == "p.1" for it in res["items"] if it["reported"]))
            self.assertTrue(out_md.is_file())
            self.assertTrue(out_tex.is_file())
            self.assertTrue(out_docx.is_file())
            self.assertTrue(out_sarif.is_file())

            md_text = out_md.read_text(encoding="utf-8")
            self.assertIn("| ID | Section | Item | Req | Status | Location | Evidence |", md_text)
            self.assertIn("TRIPOD+AI 2024", md_text)

            tex_text = out_tex.read_text(encoding="utf-8")
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\midrule", tex_text)
            self.assertIn(r"\bottomrule", tex_text)
            self.assertIn(r"\%", tex_text)
            self.assertIn(r"\&", tex_text)
            self.assertIn(r"\_", tex_text)
            self.assertIn(r"\$", tex_text)
            self.assertIn(r"\#", tex_text)

            exported_doc = _docx.Document(str(out_docx))
            self.assertEqual(len(exported_doc.tables), 1)
            self.assertEqual(len(exported_doc.tables[0].rows), len(res["items"]) + 1)

            sarif = json.loads(out_sarif.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")
            self.assertIn("sarif-2.1.0.json", sarif["$schema"])
            results = sarif["runs"][0]["results"]
            missing_count = res["total_items"] - res["reported_items"]
            self.assertEqual(len(results), missing_count)
            self.assertTrue(all(r["ruleId"].startswith("CHK001-") for r in results))

            # Scan DOCX input
            docx_in = root / "input.docx"
            d = _docx.Document()
            d.add_paragraph("Randomized controlled trial registered at ClinicalTrials.gov (NCT00001234).")
            d.add_paragraph("Double-blind parallel-group 1:1 allocation ratio with intention-to-treat analysis.")
            d.save(str(docx_in))

            docx_res = audit_reporting_checklist(docx_in, guideline="consort-2025")
            self.assertGreaterEqual(docx_res["reported_items"], 4)
            self.assertTrue(any(it["location"].startswith("L") for it in docx_res["items"] if it["reported"]))

    def test_cli_and_error_handling(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "note.md"
            src.write_text("Cohort study with 95% CI and limitations.\n", encoding="utf-8")
            md_out = root / "r.md"
            rc = main([str(src), "--guideline", "strobe", "--md", str(md_out)])
            self.assertEqual(rc, 0)
            self.assertTrue(md_out.is_file())

            with self.assertRaises(ValueError):
                audit_reporting_checklist(src, guideline="unknown-guide")
            with self.assertRaises(FileNotFoundError):
                audit_reporting_checklist(root / "missing.md", guideline="strobe")
            bad_ext = root / "data.csv"
            bad_ext.write_text("a,b\n1,2\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                audit_reporting_checklist(bad_ext, guideline="strobe")


if __name__ == "__main__":
    unittest.main()
