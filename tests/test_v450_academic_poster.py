"""yf-design v4.5.0 验收测试：顶会 A0/A1 学术会议展板（conference-poster）与顶刊图形摘要（graphical-abstract）。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image
import pymupdf

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import academic_poster
import paper_ingest
import pdf_builder
import yf_design


def _sample_neurips_poster_spec() -> dict:
    return {
        "venue": "NeurIPS 2026 · Oral",
        "title": "Sparse-Gate Multi-Scale Attention for Real-Time Edge Perception",
        "subtitle": "面向边缘端实时感知的稀疏门控多尺度注意力架构",
        "authors": ["Lin Chen", "Minghao Wu", "Qian Zhao"],
        "affiliation": "Visual Intelligence & Publishing Lab, Tsinghua University",
        "badge": "Oral #042",
        "header_style": "banner",
        "sections": [
            {
                "col": 0,
                "num": "01",
                "title": "Motivation & Problem Formulation",
                "paragraphs": [
                    "Dense Vision Transformers incur quadratic token complexity $O(N^2)$ and struggle under strict edge latency budgets.",
                    "We introduce **Sparse-Gate Multi-Scale Attention (SG-MSA)** to dynamically prune redundant spatial tokens while preserving boundary fidelity.",
                ],
                "bullets": [
                    "Adaptive token routing reduces FLOPs by **41.8%** with zero accuracy drop.",
                    "Hardware-friendly block sparsity achieves linear memory scaling.",
                ],
                "metrics": [
                    {"value": "96.8%", "delta": "+5.2%", "label": "Top-1 Accuracy"},
                    {"value": "3.8 ms", "delta": "-38%", "label": "Edge Latency"},
                ],
                "takeaway": "Key Insight: Learnable multi-scale gates eliminate redundant background tokens before self-attention.",
            },
            {
                "col": 1,
                "num": "02",
                "title": "Methodology & Objective",
                "paragraphs": [
                    "Given token sequence $X \\in \\mathbb{R}^{N \\times d}$, the gating head computes soft retention scores $\\alpha_i$ and updates representations via sparse attention:",
                ],
                "equations": [
                    {
                        "latex": r"\mathcal{L} = \mathcal{L}_{\mathrm{CE}}(y, \hat{y}) + \lambda \sum_{l=1}^{L} \frac{\| \mathbf{g}_l \|_1}{N_l}",
                        "number": "1",
                    }
                ],
                "figures": [
                    {
                        "caption": "Fig. 1. Validation accuracy convergence across training epochs (300 DPI inline render).",
                        "chart_spec": {
                            "type": "line",
                            "title": "Accuracy vs. Training Epoch",
                            "xlabel": "Epoch",
                            "ylabel": "Accuracy (%)",
                            "figsize": [5.2, 3.0],
                            "x": [1, 5, 10, 15, 20, 25],
                            "series": [
                                {"name": "Baseline-ViT", "y": [74.2, 82.0, 86.1, 88.5, 90.4, 91.6]},
                                {"name": "SG-MSA (Ours)", "y": [78.5, 87.4, 91.9, 94.6, 96.1, 96.8]},
                            ],
                        },
                    }
                ],
            },
            {
                "col": 2,
                "num": "03",
                "title": "Quantitative Benchmarks",
                "paragraphs": [
                    "Table 1 compares SG-MSA against competitive backbones under identical FP16 TensorRT deployment.",
                ],
                "tables": [
                    {
                        "caption": "Table 1. Benchmark Comparison on Edge-Perception Suite",
                        "header_groups": [
                            {"label": "", "span": 1},
                            {"label": "Accuracy", "span": 2},
                            {"label": "Efficiency", "span": 1},
                        ],
                        "headers": ["Model", "Top-1 (%)", "F1 (%)", "Latency (ms)"],
                        "rows": [
                            ["ResNet-50", "88.4", "87.9", "5.9"],
                            ["Swin-Tiny", "91.6", "91.2", "6.1"],
                            ["SG-MSA (Ours)", "96.8", "96.5", "3.8"],
                        ],
                        "highlight_row": 2,
                        "note": "Best results highlighted. Latency measured on Jetson Orin Nano (batch=1).",
                    }
                ],
                "takeaway": "SG-MSA establishes a new Pareto frontier across accuracy and real-time latency.",
            },
        ],
        "references": [
            "[1] Dosovitskiy et al., An Image is Worth 16x16 Words, ICLR 2021.",
            "[2] Liu et al., Swin Transformer: Hierarchical Vision Transformer, ICCV 2021.",
        ],
        "contact": "contact@example.edu",
        "funding": "Supported by National Key R&D Program",
        "qr_codes": [
            {"url": "https://example.org/sg-msa-paper", "label": "Paper PDF"},
            {"url": "https://example.org/sg-msa-code", "label": "GitHub Code"},
        ],
    }


def _sample_ga_spec(title: str = "Sparse-Gate Multi-Scale Attention Pipeline") -> dict:
    return {
        "title": title,
        "subtitle": "3-Second Visual Overview",
        "stages": [
            {
                "tag": "01 Input & Problem",
                "title": "Redundant Dense Tokens",
                "bullets": [
                    "Quadratic cost $O(N^2)$ on high-res inputs",
                    "Over 40% background tokens carry low entropy",
                ],
                "arrow_label": "Gate Routing",
            },
            {
                "tag": "02 Core Mechanism",
                "title": "Sparse-Gate Attention",
                "equation": r"\mathbf{Y} = \mathrm{Softmax}\!\left(\frac{Q K^\top}{\sqrt{d}}\right) V",
                "bullets": [
                    "Multi-scale token pruning & feature fusion",
                ],
                "arrow_label": "Benchmarks",
            },
            {
                "tag": "03 Key Findings",
                "title": "Higher Accuracy, Lower Latency",
                "highlight": True,
                "chart_spec": {
                    "type": "bar",
                    "title": "Top-1 Accuracy (%)",
                    "figsize": [4.2, 2.4],
                    "categories": ["CNN", "ViT", "Ours"],
                    "values": [88.4, 91.6, 96.8],
                    "ylabel": "Acc (%)",
                },
                "metrics": [
                    {"value": "+5.2%", "label": "Accuracy"},
                    {"value": "3.8 ms", "label": "Latency"},
                ],
            },
        ],
        "takeaway": "Conclusion: Sparse-Gate Attention cuts latency by 38% while boosting accuracy to 96.8%.",
    }


class V450AcademicPosterTests(unittest.TestCase):
    def test_presets_catalog_and_list_cli(self) -> None:
        self.assertEqual(len(academic_poster.CONFERENCE_PRESETS), 6)
        self.assertEqual(len(academic_poster.GA_PRESETS), 4)
        self.assertAlmostEqual(academic_poster.CONFERENCE_PRESETS["a0-landscape"]["width_mm"], 1189.0)
        self.assertAlmostEqual(academic_poster.CONFERENCE_PRESETS["a0-landscape"]["height_mm"], 841.0)
        self.assertAlmostEqual(academic_poster.CONFERENCE_PRESETS["neurips"]["width_mm"], 1219.2)
        self.assertAlmostEqual(academic_poster.CONFERENCE_PRESETS["neurips"]["height_mm"], 914.4)
        self.assertEqual(academic_poster.GA_PRESETS["elsevier"]["width_px"], 1328)
        self.assertEqual(academic_poster.GA_PRESETS["elsevier"]["height_px"], 531)
        self.assertEqual(academic_poster.GA_PRESETS["cell"]["width_px"], 1200)
        self.assertEqual(academic_poster.GA_PRESETS["cell"]["height_px"], 1200)
        self.assertEqual(academic_poster.GA_PRESETS["nature"]["width_px"], 1920)
        self.assertEqual(academic_poster.GA_PRESETS["nature"]["height_px"], 1080)
        self.assertEqual(academic_poster.GA_PRESETS["acs"]["width_px"], 1650)
        self.assertEqual(academic_poster.GA_PRESETS["acs"]["height_px"], 825)

        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS / "academic_poster.py"), "--list-presets"],
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for token in ("a0-landscape", "a0-portrait", "neurips", "cvpr", "iclr", "elsevier", "cell", "nature", "acs"):
            self.assertIn(token, proc.stdout)

    def test_neurips_three_column_poster_full_features(self) -> None:
        spec = _sample_neurips_poster_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v450-neurips-") as td:
            out_base = Path(td) / "neurips_poster"
            res = academic_poster.build_conference_poster(
                spec,
                out_base,
                preset="neurips",
                palette_name="academic-paper",
                formats=("pdf", "png", "html"),
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["mode"], "conference-poster")
            self.assertEqual(res["columns"], 3)
            for ext in ("pdf", "png", "html"):
                p = Path(res["outputs"][ext])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"缺少产物 {ext}: {p}")

            doc = pymupdf.open(res["outputs"]["pdf"])
            try:
                self.assertEqual(len(doc), 1, f"展板 PDF 应为严格 1 页，实际 {len(doc)} 页")
                w_mm = float(doc[0].rect.width) / 72.0 * 25.4
                h_mm = float(doc[0].rect.height) / 72.0 * 25.4
                self.assertLess(abs(w_mm - 1219.2), 3.0, f"PDF 宽度偏差过大：{w_mm:.2f} mm")
                self.assertLess(abs(h_mm - 914.4), 3.0, f"PDF 高度偏差过大：{h_mm:.2f} mm")
            finally:
                doc.close()

            audit = res["layout_audit"]
            self.assertFalse(audit["canvas_overflow_x"], audit)
            self.assertFalse(audit["canvas_overflow_y"], audit)
            self.assertEqual(audit["clipped_cards"], 0, audit)
            self.assertEqual(audit["overlapping_cards"], 0, audit)
            self.assertEqual(audit["qr_count"], 2, audit)
            self.assertGreaterEqual(audit["equation_count"], 1, audit)
            self.assertGreaterEqual(audit["table_count"], 1, audit)
            self.assertGreaterEqual(audit["figure_count"], 1, audit)

    def test_a0_portrait_and_from_markdown_pipeline(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v450-from-md-") as td:
            paper_dir = Path(td) / "paper_proj"
            init_res = paper_ingest.init_paper_project(paper_dir, template="cn-article")
            md_path = Path(init_res["manuscript"])
            poster_spec = academic_poster.spec_from_markdown(md_path, venue="ICLR 2026", preset="a0-portrait")
            self.assertTrue(poster_spec["sections"], "从 Markdown 提炼的展板卡片不应为空")

            out_base = Path(td) / "a0_portrait_poster"
            res = academic_poster.build_conference_poster(
                poster_spec,
                out_base,
                preset="a0-portrait",
                formats=("pdf", "png", "html"),
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["columns"], 2)

            doc = pymupdf.open(res["outputs"]["pdf"])
            try:
                self.assertEqual(len(doc), 1, f"A0 竖版展板 PDF 应为 1 页，实际 {len(doc)} 页")
                w_mm = float(doc[0].rect.width) / 72.0 * 25.4
                h_mm = float(doc[0].rect.height) / 72.0 * 25.4
                self.assertGreater(h_mm, w_mm, f"竖版展板应满足高 > 宽：{w_mm:.1f} × {h_mm:.1f} mm")
                self.assertLess(abs(w_mm - 841.0), 3.0)
                self.assertLess(abs(h_mm - 1189.0), 3.0)
            finally:
                doc.close()

            audit = res["layout_audit"]
            self.assertFalse(audit["canvas_overflow_x"], audit)
            self.assertFalse(audit["canvas_overflow_y"], audit)
            self.assertEqual(audit["clipped_cards"], 0, audit)

    def test_graphical_abstract_elsevier_exact_pixels_and_300dpi(self) -> None:
        spec = _sample_ga_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v450-ga-els-") as td:
            out_base = Path(td) / "ga_elsevier"
            res = academic_poster.build_graphical_abstract(
                spec,
                out_base,
                preset="elsevier",
                palette_name="academic-paper",
                formats=("png", "pdf", "html"),
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["mode"], "graphical-abstract")
            self.assertEqual(res["png_size_px"], [1328, 531])

            with Image.open(res["outputs"]["png"]) as im:
                self.assertEqual(im.size, (1328, 531))
                dpi_val = im.info.get("dpi")
                self.assertIsNotNone(dpi_val)
                self.assertAlmostEqual(float(dpi_val[0]), 300.0, delta=1.0)
                self.assertAlmostEqual(float(dpi_val[1]), 300.0, delta=1.0)

            doc = pymupdf.open(res["outputs"]["pdf"])
            try:
                self.assertEqual(len(doc), 1)
            finally:
                doc.close()

            audit = res["layout_audit"]
            self.assertFalse(audit["canvas_overflow_x"], audit)
            self.assertFalse(audit["canvas_overflow_y"], audit)
            self.assertEqual(audit["clipped_stages"], 0, audit)

    def test_graphical_abstract_cell_square_and_nature_widescreen(self) -> None:
        spec = _sample_ga_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v450-ga-multi-") as td:
            cell_res = academic_poster.build_graphical_abstract(
                spec,
                Path(td) / "ga_cell",
                preset="cell",
                formats=("png", "pdf", "html"),
            )
            self.assertTrue(cell_res["ok"], cell_res)
            self.assertEqual(cell_res["png_size_px"], [1200, 1200])
            with Image.open(cell_res["outputs"]["png"]) as im:
                self.assertEqual(im.size, (1200, 1200))
            doc_cell = pymupdf.open(cell_res["outputs"]["pdf"])
            try:
                self.assertEqual(len(doc_cell), 1)
            finally:
                doc_cell.close()
            self.assertFalse(cell_res["layout_audit"]["canvas_overflow_y"], cell_res["layout_audit"])
            self.assertEqual(cell_res["layout_audit"]["clipped_stages"], 0, cell_res["layout_audit"])

            nature_res = academic_poster.build_graphical_abstract(
                spec,
                Path(td) / "ga_nature",
                preset="nature",
                formats=("png", "pdf", "html"),
            )
            self.assertTrue(nature_res["ok"], nature_res)
            self.assertEqual(nature_res["png_size_px"], [1920, 1080])
            with Image.open(nature_res["outputs"]["png"]) as im:
                self.assertEqual(im.size, (1920, 1080))
            doc_nat = pymupdf.open(nature_res["outputs"]["pdf"])
            try:
                self.assertEqual(len(doc_nat), 1)
            finally:
                doc_nat.close()
            self.assertFalse(nature_res["layout_audit"]["canvas_overflow_y"], nature_res["layout_audit"])
            self.assertEqual(nature_res["layout_audit"]["clipped_stages"], 0, nature_res["layout_audit"])

    def test_cli_yf_design_conference_poster_and_ga_passthrough(self) -> None:
        ver_tuple = tuple(int(p) for p in yf_design.VERSION.split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (4, 5, 0))
        self.assertEqual(yf_design.ROUTES.get("conference-poster"), "academic_poster.py")
        self.assertEqual(yf_design.ROUTES.get("graphical-abstract"), "academic_poster.py")
        cli_script = SCRIPTS / "yf_design.py"

        proc_list = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "conference-poster", "--list-presets"],
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc_list.returncode, 0, proc_list.stderr)
        self.assertIn("neurips", proc_list.stdout)

        with tempfile.TemporaryDirectory(prefix="yf-v450-cli-") as td:
            spec_path = Path(td) / "ga_spec.json"
            spec_path.write_text(json.dumps(_sample_ga_spec(), ensure_ascii=False), encoding="utf-8")
            out_base = Path(td) / "cli_ga"
            proc_ga = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(cli_script),
                    "graphical-abstract",
                    str(spec_path),
                    "--out",
                    str(out_base),
                    "--preset",
                    "acs",
                    "--json",
                ],
                capture_output=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(proc_ga.returncode, 0, f"STDOUT:\n{proc_ga.stdout}\nSTDERR:\n{proc_ga.stderr}")
            payload = json.loads(proc_ga.stdout)
            self.assertTrue(payload["ok"], payload)
            self.assertEqual(payload["png_size_px"], [1650, 825])

    def test_visual_audit_option_generates_grayscale(self) -> None:
        spec = _sample_ga_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v450-audit-") as td:
            out_base = Path(td) / "ga_audit"
            res = academic_poster.build_graphical_abstract(
                spec,
                out_base,
                preset="elsevier",
                formats=("png",),
                visual_audit=True,
            )
            self.assertTrue(res["ok"], res)
            self.assertIn("aesthetic_audit", res)
            audit_payload = res["aesthetic_audit"]
            self.assertTrue(audit_payload.get("ok"), audit_payload)
            sheet_path = Path(audit_payload["compare_sheet"])
            self.assertTrue(sheet_path.is_file() and sheet_path.stat().st_size > 0)

    def test_offline_math_symbols_top_odot_ell_and_upright_digits(self) -> None:
        """防回归：离线公式引擎正确映射 \\top/\\odot/\\ell、伸缩定界符与正体数字常量。"""
        expr = r"\mathbf{Y} = \mathrm{Softmax}\!\left(\frac{Q K^\top}{\sqrt{d}}\right) \odot V + \ell(25.4, 300)"
        rendered = pdf_builder._render_math_tokens(expr)
        self.assertIn("⊤", rendered)
        self.assertIn("⊙", rendered)
        self.assertIn("ℓ", rendered)
        self.assertNotIn("top", rendered)
        self.assertNotIn("odot", rendered)
        self.assertNotIn("ell", rendered)
        self.assertIn('class="math-delim"', rendered)
        self.assertIn('<span class="m-num">25.4</span>', rendered)
        self.assertIn('<span class="m-num">300</span>', rendered)

    def test_from_markdown_resolves_xrefs_bib_footnotes_code_and_chart_order(self) -> None:
        """防回归：单源 Markdown 展板完整展开引文、交叉引用、脚注、代码块、.chart.json 与单调列序。"""
        import re

        with tempfile.TemporaryDirectory(prefix="yf-v450-md-hard-") as td:
            paper_dir = Path(td) / "paper_proj"
            init_res = paper_ingest.init_paper_project(paper_dir, template="cn-article")
            md_path = Path(init_res["manuscript"])
            poster_spec = academic_poster.spec_from_markdown(md_path, venue="ICLR 2026", preset="a0-portrait")

            out_base = Path(td) / "a0_from_md_hard"
            res = academic_poster.build_conference_poster(
                poster_spec,
                out_base,
                preset="a0-portrait",
                formats=("html", "png", "pdf"),
            )
            self.assertTrue(res["ok"], res)
            audit = res["layout_audit"]
            self.assertFalse(audit["canvas_overflow_x"], audit)
            self.assertFalse(audit["canvas_overflow_y"], audit)
            self.assertEqual(audit["clipped_cards"], 0, audit)
            self.assertGreaterEqual(audit["figure_count"], 1, audit)

            html_text = Path(res["outputs"]["html"]).read_text(encoding="utf-8")
            # 1. 不得残留任何裸露 Markdown 引文/交叉引用/脚注语法
            for bad_tok in ("[@", "@fig:", "@tab:", "@eq:", "[^1]"):
                self.assertNotIn(bad_tok, html_text, f"HTML 中残留未展开标记：{bad_tok}")
            # 2. 包含渲染后的代码块与展开后的 GB/T 7714 参考文献（西文作者姓全大写）
            self.assertIn("def train_step", html_text)
            html_lower = html_text.lower()
            self.assertIn("vaswani", html_lower)
            self.assertIn("he k", html_lower)
            # 3. 全部 <img> 均为有效内嵌 data:image/（0 破图，.chart.json 已现场渲染为高清 PNG）
            img_srcs = re.findall(r'<img\s+[^>]*src="([^"]+)"', html_text)
            self.assertGreaterEqual(len(img_srcs), 1, "应至少嵌入 1 张 .chart.json 渲染图")
            for src in img_srcs:
                self.assertTrue(src.startswith("data:image/"), f"存在未内嵌或破损图片路径：{src}")
            # 4. 双栏卡片编号呈严格单调列序（col 0 先小后大，col 1 紧接递增）
            col_blocks = re.findall(r'<div class="poster-col" data-col="(\d+)">(.*?)</div>(?=<div class="poster-col"|</main>)', html_text, re.DOTALL)
            self.assertEqual(len(col_blocks), 2, "a0-portrait 应包含严格 2 栏")
            col_nums: list[list[int]] = []
            for _, block in col_blocks:
                nums = [int(x) for x in re.findall(r'<span class="card-num">(\d+)</span>', block)]
                self.assertEqual(nums, sorted(nums), f"单栏内卡片编号未单调递增：{nums}")
                col_nums.append(nums)
            self.assertTrue(col_nums[0] and col_nums[1], f"两栏均应包含卡片：{col_nums}")
            self.assertLess(max(col_nums[0]), min(col_nums[1]), f"跨栏卡片编号倒置：{col_nums}")

    def test_references_no_double_numbering_and_ga_no_watermark(self) -> None:
        """防回归：参考文献杜绝 1. [1] 双重编号；图形摘要空副标题不印画内规格水印。"""
        spec_poster = _sample_neurips_poster_spec()
        spec_poster["references"] = [
            "[1] Foo et al., Neural Scaling Laws, 2024.",
            "[2] Bar et al., Sparse Routing, 2025.",
        ]
        with tempfile.TemporaryDirectory(prefix="yf-v450-dedup-wm-") as td:
            res_p = academic_poster.build_conference_poster(
                spec_poster,
                Path(td) / "poster_refs",
                preset="neurips",
                formats=("html",),
            )
            self.assertTrue(res_p["ok"], res_p)
            p_html = Path(res_p["outputs"]["html"]).read_text(encoding="utf-8")
            self.assertNotIn("1. [1]", p_html)
            self.assertNotIn("<li>[1]", p_html)
            self.assertIn("Foo et al.", p_html)

            for ga_preset in ("elsevier", "cell"):
                ga_spec = _sample_ga_spec()
                ga_spec["subtitle"] = ""
                res_ga = academic_poster.build_graphical_abstract(
                    ga_spec,
                    Path(td) / f"ga_{ga_preset}",
                    preset=ga_preset,
                    formats=("html",),
                )
                self.assertTrue(res_ga["ok"], res_ga)
                ga_html = Path(res_ga["outputs"]["html"]).read_text(encoding="utf-8")
                self.assertNotIn("Graphical Abstract", ga_html)
                self.assertNotIn("@ 300 DPI", ga_html)


if __name__ == "__main__":
    unittest.main()
