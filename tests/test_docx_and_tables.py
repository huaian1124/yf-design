"""学术论文 DOCX 排版与审计（docx_builder.py）及 XLSX 公式表格/三线表（table_builder.py）单测。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

from openpyxl import load_workbook
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import docx_builder
import table_builder


class DocxAndTableTests(unittest.TestCase):
    def test_build_and_inspect_academic_docx(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fig = root / "fig1.png"
            Image.new("RGB", (600, 360), (31, 78, 121)).save(fig)
            spec = {
                "title": "基于多源传感融合的精密控制算法研究",
                "subtitle": "实验与工程验证报告",
                "authors": ["王明", "赵芳"],
                "affiliation": "自动化工程实验室",
                "date": "2026年12月",
                "template": "cn-paper",
                "palette": "academic-paper",
                "toc": True,
                "abstract": "针对传统控制方法在负载突变下的超调问题，本文提出一种自适应融合方案。",
                "keywords": ["多源融合", "精密控制", "鲁棒性"],
                "sections": [
                    {
                        "heading": "1 引言",
                        "paragraphs": ["高精度机电系统在科研仪器与工业制造中发挥关键作用。"],
                        "equations": [{"expr": "u(t) = K_p e(t) + K_i ∫e(τ)dτ", "number": "1"}],
                        "tables": [{
                            "caption": "表 1 不同控制策略稳态性能对比",
                            "headers": ["方法", "稳态误差(mm)", "响应时间(ms)"],
                            "rows": [["传统 PID", 0.42, 38.5], ["本文方法", 0.09, 19.2]],
                        }],
                        "figures": [{"path": "fig1.png", "caption": "图 1 阶跃响应曲线对比", "width_in": 4.8}],
                    }
                ],
                "references": [
                    "李华, 周涛. 现代控制理论及工程应用[M]. 北京: 科学出版社, 2024.",
                ],
            }
            out_docx = root / "paper.docx"
            res = docx_builder.build_docx(spec, out_docx, base_dir=root)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["tables"], 1)
            self.assertEqual(res["figures"], 1)
            self.assertEqual(res["equations"], 1)
            self.assertEqual(res["audit"]["media_count"], 1)
            self.assertEqual(res["audit"]["issues"], [])

    def test_docx_inspect_catches_placeholder_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_docx = Path(td) / "leaky.docx"
            res = docx_builder.build_docx(
                {"title": "测试稿", "sections": [{"heading": "1 测试", "paragraphs": ["此处 TODO 待补充"]}]},
                out_docx,
            )
            self.assertFalse(res["ok"])
            self.assertEqual({i["code"] for i in res["audit"]["issues"]}, {"placeholder-leak"})

    def test_xlsx_dynamic_formulas_chart_audit_and_booktabs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = {
                "palette": "finance-ink",
                "sheets": [{
                    "name": "实验指标汇总",
                    "title": "各组算法综合评估",
                    "headers": ["算法名称", "准确率(%)", "推理时延(ms)", "能耗(W)"],
                    "rows": [
                        ["基线模型 A", 89.4, 24.5, 14.2],
                        ["改进模型 B", 93.8, 18.1, 11.6],
                        ["本文模型 C", 96.9, 12.3, 9.4],
                    ],
                    "summary_row": {"label": "平均指标", "columns": {"B": "AVERAGE", "C": "AVERAGE", "D": "AVERAGE"}},
                    "number_formats": {"B": "0.0", "C": "0.0", "D": "0.0"},
                    "chart": {"type": "bar", "title": "模型指标对比", "value_cols": [2, 3]},
                }],
            }
            out_xlsx = root / "metrics.xlsx"
            res = table_builder.build_xlsx(spec, out_xlsx)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["formula_count"], 3)

            wb = load_workbook(out_xlsx, data_only=False)
            ws = wb["实验指标汇总"]
            self.assertEqual(ws["B6"].value, "=AVERAGE(B3:B5)")
            self.assertEqual(len(ws._charts), 1)
            self.assertGreater(ws.column_dimensions["A"].width, 14.0)

            tex_tab = table_builder.export_academic_table(
                spec["sheets"][0]["headers"],
                spec["sheets"][0]["rows"],
                caption="表 1 算法对比",
                label="tab:cmp",
                fmt="latex",
            )
            self.assertIn(r"\toprule", tex_tab)
            self.assertIn(r"\midrule", tex_tab)
            self.assertIn(r"\bottomrule", tex_tab)
            self.assertNotIn("|", tex_tab)

            md_tab = table_builder.export_academic_table(spec["sheets"][0]["headers"], spec["sheets"][0]["rows"], fmt="markdown")
            self.assertIn("| 算法名称 | 准确率(%) |", md_tab)


if __name__ == "__main__":
    unittest.main()
