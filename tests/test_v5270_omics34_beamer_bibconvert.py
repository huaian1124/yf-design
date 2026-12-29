"""v5.27.0 验收测试：顶刊科研图 31→34 类（oncoprint / gsea_enrichment / raincloud）+ 第 18 套学术模板 academic-beamer（Tectonic 16:9 真编译 + HTML/PDF 双源）+ gbt7714 BibTeX↔RIS↔CSL-JSON 六向互转与多源智能去重。"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
from PIL import Image

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_advanced  # noqa: E402
import figure_chart  # noqa: E402
import figure_clinical_omics  # noqa: E402
import figure_composer  # noqa: E402
import gbt7714  # noqa: E402
import latex_builder  # noqa: E402
import pdf_builder  # noqa: E402


def _assert_non_blank_png(testcase: unittest.TestCase, png_path: Path) -> None:
    testcase.assertTrue(png_path.is_file(), f"缺少输出 PNG: {png_path}")
    testcase.assertGreater(png_path.stat().st_size, 4000, f"PNG 文件过小: {png_path}")
    with Image.open(png_path) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float32)
        testcase.assertGreater(float(np.std(arr)), 4.0, f"PNG 画面接近空白: {png_path}")


def _make_sample_png(path: Path) -> Path:
    """生成一个高对比度的测试小图供 Beamer 幻灯片两栏图文插图使用。"""
    w, h = 480, 300
    arr = np.full((h, w, 3), 246, dtype=np.uint8)
    arr[40:260, 40:440] = [232, 240, 248]
    arr[80:220, 90:150] = [43, 91, 132]
    arr[110:220, 190:250] = [192, 86, 62]
    arr[60:220, 290:350] = [59, 122, 87]
    Image.fromarray(arr).save(path)
    return path


def _make_beamer_spec(img_path: Path) -> dict:
    return {
        "title": "多组学肿瘤演进与临床转化研究进展",
        "subtitle": "v5.27.0 Academic Beamer 16:9 宽屏答辩模板验收",
        "authors": ["张明远", "李清荷"],
        "affiliation": "计算医学与生物信息学实验室",
        "date": "2026年12月29日",
        "venue": "2026 学术年会主旨报告",
        "palette": "academic-paper",
        "slides": [
            {
                "type": "title",
                "title": "多组学肿瘤演进与临床转化研究进展",
                "subtitle": "从 OncoPrint 突变图谱到 GSEA 通路富集与云雨分布评估",
                "kicker": "KEYNOTE PRESENTATION",
            },
            {
                "type": "section",
                "number": "SECTION 01",
                "title": "研究背景与核心方法学",
                "subtitle": "高维基因组突变谱与统计推断框架",
            },
            {
                "type": "content",
                "title": "加权基因集富集分析数学模型",
                "subtitle": "Subramanian 2005 加权随机游走统计量",
                "bullets": [
                    "基于全转录组排秩指标构建有序基因列表，捕捉协同通路偏移。",
                    "引入权重幂次 p=1 强化头部高相关性基因的贡献。",
                    "通过置换检验计算标准化富集得分 NES 与 BH 校正 FDR q 值。",
                ],
                "equation": r"ES(S) = \max_{1 \le i \le N} \left| \sum_{g_j \in S, j \le i} \frac{|r_j|^p}{N_R} - \sum_{g_j \notin S, j \le i} \frac{1}{N - N_H} \right|",
                "callout": {
                    "title": "核心结论",
                    "body": "E2F 与 MYC 靶基因通路在高风险亚型中显著正富集（FDR q < 0.01）。",
                },
            },
            {
                "type": "two-column",
                "title": "队列亚型分布与可视化结果",
                "left": {
                    "title": "关键发现",
                    "bullets": [
                        "TP53 与 KRAS 呈现显著突变负荷富集。",
                        "Basal 亚型伴随更高频的拷贝数扩增与缺失叠加。",
                        "跨队列验证保持一致的生存分层效能。",
                    ],
                },
                "right": {
                    "figure": {
                        "path": str(img_path),
                        "caption": "图 1 队列特征分布示意",
                    },
                },
            },
            {
                "type": "table",
                "title": "多中心队列基线与模型性能对比",
                "table": {
                    "caption": "表 1 不同模型在验证队列中的 C-index 与 Brier Score",
                    "headers": ["模型", "C-index", "Brier Score", "FDR q"],
                    "rows": [
                        ["Clinical Only", "0.712", "0.194", "0.021"],
                        ["Omics Signature", "0.798", "0.152", "0.004"],
                        ["Integrated Model", "0.856", "0.118", "<0.001"],
                    ],
                },
            },
            {
                "type": "references",
                "title": "主要参考文献",
            },
        ],
        "references": [
            {
                "key": "subramanian2005",
                "type": "article",
                "author": "Subramanian, Aravind and Tamayo, Pablo",
                "title": "Gene set enrichment analysis: A knowledge-based approach",
                "journal": "PNAS",
                "year": "2005",
                "volume": "102",
                "number": "43",
                "pages": "15545-15550",
            },
            {
                "key": "allen2019",
                "type": "article",
                "author": "Allen, Micah and Poggiali, Davide",
                "title": "Raincloud plots: a multi-platform tool for robust data visualization",
                "journal": "Wellcome Open Research",
                "year": "2019",
                "volume": "4",
                "pages": "63",
            },
        ],
    }


class V5270Omics34BeamerBibconvertTests(unittest.TestCase):
    """v5.27.0 10 项全真机验收测试。"""

    def test_01_oncoprint_standalone_and_sorting(self) -> None:
        """测试 1：oncoprint 独立绘制、多突变叠加、基因频率降序与样本互斥阶梯排序。"""
        self.assertIn("oncoprint", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES), 17)

        spec = {
            "type": "oncoprint",
            "title": "TCGA Cohort OncoPrint Mutation Landscape",
            "genes": ["RB1", "TP53", "KRAS", "EGFR"],
            "samples": ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"],
            "alterations": [
                ["", "", "Deletion", "", "", "", "", ""],
                ["Missense", "Missense;Amplification", "Nonsense", "Frameshift", "Missense", "", "Splice", ""],
                ["", "Missense", "", "Missense;Deletion", "Missense", "Inframe", "", ""],
                ["Amplification", "", "", "", "", "Missense", "", "Amplification"],
            ],
            "clinical_track": {
                "name": "Subtype",
                "values": ["Basal", "Basal", "HER2", "LumB", "LumA", "LumA", "HER2", "LumA"],
            },
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5270-onco-") as td:
            res = figure_chart.render_figure(spec, Path(td) / "oncoprint", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)

            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "oncoprint")
            # 基因按突变率降序排列：TP53 (6/8=75%) > KRAS (4/8=50%) > EGFR (3/8=37.5%) > RB1 (1/8=12.5%)
            self.assertEqual(st["sorted_genes"], ["TP53", "KRAS", "EGFR", "RB1"])
            self.assertEqual(st["multi_hit_cells"], 2)
            self.assertTrue(st["has_clinical_track"])
            # 互斥阶梯排序：TP53 与 KRAS 均突变的样本应排在最左侧（S2/S4/S5 位于前部）
            self.assertIn(st["sorted_samples"][0], {"S1", "S2", "S3", "S4", "S5", "S7"})
            self.assertEqual(st["sorted_samples"][-1], "S8")

            # 验证缺省演示数据也能无错绘制
            res_default = figure_chart.render_figure(
                {"type": "oncoprint", "title": "Default Cohort OncoPrint"},
                Path(td) / "oncoprint_default",
                formats=("png",),
                dpi=120,
            )
            self.assertTrue(res_default["ok"])
            self.assertEqual(res_default["stats_results"][0]["n_genes"], 8)
            self.assertEqual(res_default["stats_results"][0]["n_samples"], 24)

    def test_02_gsea_enrichment_multi_pathway(self) -> None:
        """测试 2：gsea_enrichment 多通路 Running ES 计算、NES/FDR 统计值与三层联动出图。"""
        self.assertIn("gsea_enrichment", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        n_genes = 300
        scores = np.linspace(3.0, -3.0, n_genes).tolist()
        spec = {
            "type": "gsea_enrichment",
            "title": "Multi-Pathway GSEA Enrichment Analysis",
            "scores": scores,
            "pathways": [
                {"name": "HALLMARK_E2F_TARGETS", "hits": [2, 5, 8, 12, 16, 20, 25, 31, 38, 45, 55, 70, 95]},
                {"name": "HALLMARK_APOPTOSIS", "hits": [195, 220, 240, 252, 260, 268, 274, 280, 285, 290, 295]},
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5270-gsea-") as td:
            res = figure_chart.render_figure(spec, Path(td) / "gsea", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"])
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            st = res["stats_results"][0]
            self.assertEqual(st["kind"], "gsea_enrichment")
            self.assertEqual(st["n_pathways"], 2)
            pws = {p["name"]: p for p in st["pathways"]}
            # E2F 命中头部 -> 正富集；APOPTOSIS 命中尾部 -> 负富集
            self.assertGreater(pws["HALLMARK_E2F_TARGETS"]["es"], 0.4)
            self.assertGreater(pws["HALLMARK_E2F_TARGETS"]["nes"], 1.0)
            self.assertLess(pws["HALLMARK_APOPTOSIS"]["es"], -0.4)
            self.assertLess(pws["HALLMARK_APOPTOSIS"]["nes"], -1.0)
            self.assertLessEqual(pws["HALLMARK_E2F_TARGETS"]["fdr_q"], 0.05)

    def test_03_raincloud_with_auto_stats_brackets(self) -> None:
        """测试 3：raincloud 垂直与水平两种方向绘制及自动统计显著性标注。"""
        self.assertIn("raincloud", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        rng = np.random.default_rng(42)
        data = {
            "Control": rng.normal(10.0, 1.5, size=30).tolist(),
            "Treatment A": rng.normal(13.2, 1.6, size=30).tolist(),
            "Treatment B": rng.normal(17.5, 1.7, size=30).tolist(),
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5270-rain-") as td:
            res_v = figure_chart.render_figure(
                {
                    "type": "raincloud",
                    "title": "Biomarker Expression Raincloud (Vertical)",
                    "data": data,
                    "ylabel": "Expression (log2 TPM)",
                    "orientation": "vertical",
                    "show_stats": True,
                },
                Path(td) / "raincloud_v",
                formats=("png", "pdf"),
                dpi=150,
            )
            self.assertTrue(res_v["ok"])
            _assert_non_blank_png(self, Path(res_v["outputs"]["png"]))
            st_v = res_v["stats_results"][0]
            self.assertEqual(st_v["kind"], "raincloud")
            self.assertEqual(st_v["orientation"], "vertical")
            self.assertEqual(st_v["n_groups"], 3)
            self.assertIsNotNone(st_v["omnibus_p"])
            self.assertLess(st_v["omnibus_p"], 0.001)
            self.assertGreaterEqual(len(st_v["pairwise"]), 3)

            res_h = figure_chart.render_figure(
                {
                    "type": "raincloud",
                    "title": "Biomarker Expression Raincloud (Horizontal)",
                    "data": data,
                    "xlabel": "Expression (log2 TPM)",
                    "orientation": "horizontal",
                    "show_stats": True,
                },
                Path(td) / "raincloud_h",
                formats=("png",),
                dpi=150,
            )
            self.assertTrue(res_h["ok"])
            _assert_non_blank_png(self, Path(res_h["outputs"]["png"]))
            self.assertEqual(res_h["stats_results"][0]["orientation"], "horizontal")

    def test_04_figure_composer_integrates_all_3_new_panels(self) -> None:
        """测试 4：用 figure_composer.py 将 oncoprint + gsea_enrichment + raincloud 拼成 3 联顶刊复合图。"""
        # 验证总科研图类目：基础 11 + 进阶 ADVANCED_PANEL_TYPES(6) + 临床组学 CLINICAL_OMICS_PANEL_TYPES(17) = 34
        total_advanced_omics = len(figure_advanced.ADVANCED_PANEL_TYPES) + len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(total_advanced_omics, 23)
        self.assertGreaterEqual(len(figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES), 17)

        comp_spec = {
            "journal": "nature-double",
            "title": "v5.27.0 Multi-Omics 3-Panel Flagship Composite Figure",
            "grid": {"rows": 1, "cols": 3},
            "panels": [
                {
                    "tag": "a",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {"panels": [{"type": "oncoprint", "title": "OncoPrint Landscape"}]},
                },
                {
                    "tag": "b",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {"panels": [{"type": "gsea_enrichment", "title": "GSEA Pathways"}]},
                },
                {
                    "tag": "c",
                    "row": 0,
                    "col": 2,
                    "chart_spec": {"panels": [{"type": "raincloud", "title": "Cohort Distribution", "ylabel": "Score"}]},
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5270-comp-") as td:
            res = figure_composer.compose_figure(comp_spec, Path(td) / "omics34_composite", formats=("png", "pdf"), dpi=150)
            self.assertTrue(res["ok"], res)
            _assert_non_blank_png(self, Path(res["outputs"]["png"]))
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 4000)

    def test_05_academic_beamer_tectonic_real_compile(self) -> None:
        """测试 5：academic-beamer 含中文封面、章节帧、两栏图文、公式与三线表，调用本地 Tectonic 0.17.0 真编译输出 16:9 横版多页 PDF。"""
        self.assertIn("academic-beamer", latex_builder.TEMPLATES)
        self.assertGreaterEqual(len(latex_builder.TEMPLATES), 18)

        engine, exe = latex_builder.detect_tex_engine()
        self.assertIsNotNone(engine, "本机未检测到 Tectonic/XeLaTeX 编译器")
        self.assertIsNotNone(exe)

        with tempfile.TemporaryDirectory(prefix="yf-v5270-beamer-tex-") as td:
            td_path = Path(td)
            img = _make_sample_png(td_path / "cohort_chart.png")
            spec = _make_beamer_spec(img)
            proj_dir = td_path / "proj"
            gen = latex_builder.generate_latex_project(spec, proj_dir, template="academic-beamer")
            self.assertTrue(gen["ok"], gen)

            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            pdf_path = Path(comp["output"])
            self.assertTrue(pdf_path.is_file())
            with pymupdf.open(pdf_path) as doc:
                self.assertGreaterEqual(len(doc), 4, f"Beamer 页数不足: {len(doc)}")
                rect = doc[0].rect
                aspect = rect.width / max(rect.height, 1.0)
                self.assertAlmostEqual(aspect, 16.0 / 9.0, delta=0.08, msg=f"非 16:9 横版比例: {rect.width}x{rect.height}")

    def test_06_academic_beamer_pdf_builder_dual_source(self) -> None:
        """测试 6：pdf_builder.py 渲染同一 academic-beamer 规范导出 16:9 横版 PDF，验证页数与尺寸合规。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5270-beamer-pdf-") as td:
            td_path = Path(td)
            img = _make_sample_png(td_path / "cohort_chart.png")
            spec = _make_beamer_spec(img)
            out_pdf = td_path / "beamer_html.pdf"
            res = pdf_builder.build_paper_pdf(spec, out_pdf, template="academic-beamer", base_dir=td_path)
            self.assertTrue(res["ok"], res)
            self.assertTrue(out_pdf.is_file())
            with pymupdf.open(out_pdf) as doc:
                self.assertGreaterEqual(len(doc), 4)
                rect = doc[0].rect
                aspect = rect.width / max(rect.height, 1.0)
                self.assertAlmostEqual(aspect, 16.0 / 9.0, delta=0.08, msg=f"HTML-PDF 非 16:9 比例: {rect.width}x{rect.height}")

    def test_07_academic_beamer_fallback_from_plain_article_spec(self) -> None:
        """测试 7：传入不含 slides 且含多作者 \\and 的常规论文 spec，验证 academic-beamer 自动分帧且 Tectonic 真编译 0 报错。"""
        plain_spec = {
            "title": "Unified Graph Neural Models for Multi-Modal Biomarkers",
            "subtitle": "Plain Article Spec Fallback Verification",
            "authors": ["Alice Chen", "Bob Zhang", "Carol Li"],
            "affiliation": "Institute of Computational Medicine",
            "date": "2026-12-29",
            "abstract": "This article verifies automatic slide chunking from a standard paper specification without an explicit slides field.",
            "keywords": ["Graph Neural Networks", "Biomarkers", "Beamer"],
            "sections": [
                {
                    "heading": "1 Introduction",
                    "paragraphs": [
                        "Multi-modal biomedical cohorts require unified statistical modeling.",
                        "Our framework integrates genomic mutations with transcriptomic enrichment.",
                    ],
                },
                {
                    "heading": "2 Experimental Results",
                    "paragraphs": ["Across three cohorts, our model improves C-index by 0.06."],
                    "tables": [
                        {
                            "caption": "Validation Summary",
                            "headers": ["Cohort", "N", "C-index"],
                            "rows": [["TCGA-BRCA", "512", "0.84"], ["METABRIC", "380", "0.82"]],
                        }
                    ],
                },
            ],
            "references": [
                {
                    "key": "chen2026gnn",
                    "type": "article",
                    "author": "Chen, Alice and Zhang, Bob",
                    "title": "Unified Graph Models",
                    "journal": "Bioinformatics",
                    "year": "2026",
                }
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-v5270-beamer-fb-") as td:
            proj_dir = Path(td) / "fb_proj"
            gen = latex_builder.generate_latex_project(plain_spec, proj_dir, template="academic-beamer")
            self.assertTrue(gen["ok"], gen)
            tex_text = Path(gen["tex"]).read_text(encoding="utf-8")
            self.assertNotIn("\\and", tex_text, "多作者中的 \\and 未被规范化，可能触发 Beamer \\crcr 报错")
            comp = latex_builder.compile_latex(Path(gen["tex"]), fallback_pdf=False)
            self.assertTrue(comp["ok"], comp)
            with pymupdf.open(Path(comp["output"])) as doc:
                self.assertGreaterEqual(len(doc), 4)

    def test_08_gbt7714_bibtex_ris_csl_roundtrip(self) -> None:
        """测试 8：中英文混合参考文献经 BibTeX → RIS → CSL-JSON → BibTeX 全链互转后关键元数据完整保留。"""
        bib_src = """
@article{subramanian2005,
  author = {Subramanian, Aravind and Tamayo, Pablo},
  title = {Gene set enrichment analysis},
  journal = {PNAS},
  year = {2005},
  volume = {102},
  number = {43},
  pages = {15545-15550},
  doi = {10.1073/pnas.0506580102},
}

@article{zhang2025cn,
  author = {张伟 and 李敏},
  title = {多组学肿瘤精准分型研究综述},
  journal = {中国科学：生命科学},
  year = {2025},
  volume = {55},
  number = {3},
  pages = {412-426},
  doi = {10.1360/SSV-2025-0018},
}
"""
        entries_0 = gbt7714.parse_bibtex_entries(bib_src)
        self.assertEqual(len(entries_0), 2)

        ris_text = gbt7714.export_ris(entries_0)
        entries_1 = gbt7714.parse_ris(ris_text)
        self.assertEqual(len(entries_1), 2)

        csl_text = gbt7714.export_csl_json(entries_1)
        entries_2 = gbt7714.parse_csl_json(csl_text)
        self.assertEqual(len(entries_2), 2)

        bib_final = gbt7714.export_bibtex(entries_2)
        entries_3 = gbt7714.parse_bibtex_entries(bib_final)
        self.assertEqual(len(entries_3), 2)

        by_key = {e["key"]: e for e in entries_3}
        en = by_key["subramanian2005"]
        self.assertEqual(en["title"], "Gene set enrichment analysis")
        self.assertEqual(en["journal"], "PNAS")
        self.assertEqual(en["year"], "2005")
        self.assertEqual(en["volume"], "102")
        self.assertEqual(en["number"], "43")
        self.assertEqual(en["pages"], "15545-15550")
        self.assertEqual(en["doi"], "10.1073/pnas.0506580102")

        cn = by_key["zhang2025cn"]
        self.assertEqual(cn["title"], "多组学肿瘤精准分型研究综述")
        self.assertIn("张伟", str(cn["author"]))
        self.assertIn("李敏", str(cn["author"]))
        self.assertEqual(cn["year"], "2025")
        self.assertEqual(cn["doi"], "10.1360/SSV-2025-0018")

    def test_09_gbt7714_dedupe_cross_format_merging(self) -> None:
        """测试 9：合并包含重复 DOI 与重复标题+首作者+年份的 .bib + .ris + .json，验证去重数量、字段补全与报告输出准确。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5270-dedupe-") as td:
            td_p = Path(td)
            bib_p = td_p / "a.bib"
            ris_p = td_p / "b.ris"
            json_p = td_p / "c.json"
            out_bib = td_p / "merged.bib"
            rep_p = td_p / "dedupe_report.json"

            # a.bib: 含 DOI 但缺 pages/volume，另含 1 条无 DOI 论文
            bib_p.write_text(
                """@article{dup_doi_1,
  author = {Smith, Jane and Doe, John},
  title = {Deep Clinical Genomics},
  journal = {Nature Medicine},
  year = {2025},
  doi = {https://doi.org/10.1038/s41591-025-0001-x},
}

@article{dup_title_1,
  author = {Wang, Lei},
  title = {Spatial Transcriptomics Atlas},
  journal = {Cell},
  year = {2024},
}
""",
                encoding="utf-8",
            )
            # b.ris: 同 DOI 补全 volume/pages，另含 1 条独立文献
            ris_p.write_text(
                """TY  - JOUR
ID  - dup_doi_2
AU  - Smith, Jane
AU  - Doe, John
TI  - Deep Clinical Genomics
JO  - Nature Medicine
PY  - 2025
VL  - 31
IS  - 4
SP  - 101
EP  - 115
DO  - 10.1038/s41591-025-0001-x
ER  - 

TY  - JOUR
ID  - unique_ris
AU  - Chen, Yu
TI  - Novel Single-Cell Metric
JO  - Genome Biology
PY  - 2026
ER  - 
""",
                encoding="utf-8",
            )
            # c.json: 同标题+首作者+年份（无 DOI）补全 pages 与 url
            json_p.write_text(
                json.dumps(
                    [
                        {
                            "id": "dup_title_2",
                            "type": "article-journal",
                            "title": "Spatial Transcriptomics Atlas!",
                            "author": [{"family": "Wang", "given": "Lei"}],
                            "container-title": "Cell",
                            "issued": {"date-parts": [[2024]]},
                            "volume": "187",
                            "page": "220-235",
                            "URL": "https://example.org/spatial-atlas",
                        }
                    ],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            res = gbt7714.dedupe_references([bib_p, ris_p, json_p], out_bib, report_out=rep_p)
            self.assertTrue(res["ok"])
            self.assertEqual(res["input_count"], 5)
            self.assertEqual(res["unique_count"], 3)
            self.assertEqual(res["removed_duplicates"], 2)
            self.assertEqual(len(res["merged_groups"]), 2)
            self.assertTrue(rep_p.is_file())

            merged_entries = gbt7714.parse_bibtex_entries(out_bib.read_text(encoding="utf-8"))
            self.assertEqual(len(merged_entries), 3)
            by_title = {e["title"].lower().rstrip("!"): e for e in merged_entries}
            # 验证字段补全
            self.assertEqual(by_title["deep clinical genomics"]["pages"], "101-115")
            self.assertEqual(by_title["deep clinical genomics"]["volume"], "31")
            self.assertEqual(by_title["spatial transcriptomics atlas"]["pages"], "220-235")
            self.assertEqual(by_title["spatial transcriptomics atlas"]["url"], "https://example.org/spatial-atlas")

    def test_10_cli_gbt7714_and_latex_beamer_end_to_end(self) -> None:
        """测试 10：端到端验证 gbt7714.main(['convert', ...])、gbt7714.main(['dedupe', ...]) 与 latex_builder academic-beamer CLI 透传。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5270-cli-") as td:
            td_p = Path(td)
            bib_in = td_p / "refs.bib"
            ris_out = td_p / "refs.ris"
            dedupe_out = td_p / "deduped.json"
            bib_in.write_text(
                "@article{k1,\n  author = {Li, Hua},\n  title = {CLI End to End Test},\n  journal = {Science},\n  year = {2026},\n  doi = {10.1126/test.2026},\n}\n",
                encoding="utf-8",
            )

            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                rc1 = gbt7714.main(["convert", str(bib_in), "--out", str(ris_out)])
            self.assertEqual(rc1, 0)
            self.assertTrue(ris_out.is_file())
            self.assertEqual(json.loads(buf1.getvalue())["to_format"], "ris")

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = gbt7714.main(["dedupe", str(bib_in), str(ris_out), "--out", str(dedupe_out)])
            self.assertEqual(rc2, 0)
            dedupe_payload = json.loads(buf2.getvalue())
            self.assertEqual(dedupe_payload["unique_count"], 1)
            self.assertEqual(dedupe_payload["removed_duplicates"], 1)
            self.assertTrue(dedupe_out.is_file())

            # latex_builder CLI 透传 academic-beamer
            img = _make_sample_png(td_p / "cli_fig.png")
            spec_p = td_p / "beamer_spec.json"
            spec_p.write_text(json.dumps(_make_beamer_spec(img), ensure_ascii=False), encoding="utf-8")
            out_dir = td_p / "beamer_cli_out"
            buf3 = io.StringIO()
            with redirect_stdout(buf3):
                rc3 = latex_builder.main(["generate", str(spec_p), "--out-dir", str(out_dir), "--template", "academic-beamer"])
            self.assertEqual(rc3, 0)
            gen_payload = json.loads(buf3.getvalue())
            self.assertTrue(gen_payload["ok"])
            self.assertEqual(gen_payload["template"], "academic-beamer")


if __name__ == "__main__":
    unittest.main()
