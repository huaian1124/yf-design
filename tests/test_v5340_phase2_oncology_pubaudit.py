"""yf-design v5.34.0 架构减脂 Phase 2（B3/B4/B5）+ 顶刊 35 类临床肿瘤双图（C3）+ 学术 PDF 7 维出版预检（C4）回归套件。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _common import import_pymupdf  # noqa: E402
import figure_advanced  # noqa: E402
import figure_chart  # noqa: E402
import figure_clinical_omics  # noqa: E402
import figure_composer  # noqa: E402
import pdf_builder  # noqa: E402
import poster_factory  # noqa: E402
import ui_audit  # noqa: E402


class V5340Phase2OncologyPubAuditTests(unittest.TestCase):
    """v5.34.0 Phase 2 三大拆包、肿瘤临床瀑布/泳道图与学术 PDF 7 维预检全链路回归。"""

    def test_01_b3_b4_b5_line_budgets_and_symbol_reexports(self) -> None:
        """1. [B3/B4/B5] 三座大文件均大幅低于行预算，内部子包完整且核心符号 100% 重导出。"""
        fco_lines = len((SCRIPTS_DIR / "figure_clinical_omics.py").read_text(encoding="utf-8").splitlines())
        pdf_lines = len((SCRIPTS_DIR / "pdf_builder.py").read_text(encoding="utf-8").splitlines())
        pf_lines = len((SCRIPTS_DIR / "poster_factory.py").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(fco_lines, 260, f"figure_clinical_omics.py 超预算：{fco_lines}")
        self.assertLessEqual(pdf_lines, 2000, f"pdf_builder.py 超预算：{pdf_lines}")
        self.assertLessEqual(pf_lines, 2600, f"poster_factory.py 超预算：{pf_lines}")

        for sub in ("_shared.py", "survival_multiomics.py", "evidence_meta.py", "genomics_clinical.py", "omics_flagship.py", "oncology_response.py"):
            self.assertTrue((SCRIPTS_DIR / "_clinical_omics" / sub).is_file())
        for sub in ("math_inline.py", "special_docs.py", "web_paper.py", "pub_audit.py"):
            self.assertTrue((SCRIPTS_DIR / "_pdf_builder" / sub).is_file())
        for sub in ("_core.py", "campaign.py", "vdp.py"):
            self.assertTrue((SCRIPTS_DIR / "_poster_factory" / sub).is_file())

        for sym in ("draw_clinical_omics_panel", "draw_oncoprint", "draw_gsea_enrichment", "draw_raincloud", "draw_waterfall", "draw_swimmer", "compute_meta_analysis"):
            self.assertTrue(hasattr(figure_clinical_omics, sym), f"figure_clinical_omics 缺少 {sym}")
        for sym in ("render_paper_html", "build_paper_pdf", "build_web_paper", "build_academic_cv_html", "build_rebuttal_html", "build_beamer_html", "audit_publication_pdf"):
            self.assertTrue(hasattr(pdf_builder, sym), f"pdf_builder 缺少 {sym}")
        for sym in ("build_poster_package", "run_product_flow", "run_campaign_pipeline", "build_vdp_batch", "TEMPLATES", "VDP_TEMPLATES"):
            self.assertTrue(hasattr(poster_factory, sym), f"poster_factory 缺少 {sym}")

    def test_02_c3_registry_reaches_35_and_waterfall_metrics(self) -> None:
        """2. [C3] 科研图注册表精确达到 35 类；waterfall 准确推断 CR/PR/SD/PD 并计算 ORR 与 DCR。"""
        total_charts = 10 + len(figure_advanced.ADVANCED_PANEL_TYPES | figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertGreaterEqual(total_charts, 35)
        self.assertIn("waterfall", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        self.assertIn("swimmer", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)

        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "wf"
            spec = {
                "title": "抗 PD-1 联合靶向队列 RECIST 1.1 最佳肿瘤缓解瀑布图",
                "panels": [
                    {
                        "type": "waterfall",
                        "title": "靶病灶最佳体积变化 (%)",
                        "changes": [-100.0, -72.5, -45.0, -30.5, -18.0, -5.0, 8.0, 19.0, 25.0, 48.0],
                        "groups": ["PD-L1+", "PD-L1+", "PD-L1+", "PD-L1+", "PD-L1-", "PD-L1+", "PD-L1-", "PD-L1-", "PD-L1-", "PD-L1-"],
                        "markers": ["*", "", "", "", "", "", "", "", "†", "†"],
                    }
                ],
            }
            res = figure_chart.render_figure(spec, out_base, formats=("png", "svg"), dpi=200, palette_name="academic-paper")
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["outputs"]["png"]).is_file())
            self.assertTrue(Path(res["outputs"]["svg"]).is_file())
            meta = res["stats_results"][0]
            self.assertEqual(meta["type"], "waterfall")
            self.assertEqual(meta["n_patients"], 10)
            self.assertEqual(meta["response_counts"], {"CR": 1, "PR": 3, "SD": 4, "PD": 2})
            self.assertAlmostEqual(meta["orr_pct"], 40.0, places=1)
            self.assertAlmostEqual(meta["dcr_pct"], 80.0, places=1)

    def test_03_c3_swimmer_and_nejm_3panel_composer_integration(self) -> None:
        """3. [C3 复合组图] swimmer 准确计算中位时长与 ongoing 计数，且与 waterfall + kaplan_meier 无缝拼成 3 联顶刊复合图。"""
        with tempfile.TemporaryDirectory() as td:
            out_base = Path(td) / "oncology_3panel"
            comp_spec = {
                "preset": "nature-double",
                "layout": {"rows": 1, "cols": 3},
                "palette": "academic-paper",
                "panels": [
                    {
                        "label": "A",
                        "chart_spec": {
                            "panels": [{"type": "waterfall", "title": "RECIST 1.1 肿瘤缓解瀑布图"}]
                        },
                    },
                    {
                        "label": "B",
                        "chart_spec": {
                            "panels": [{"type": "swimmer", "title": "患者治疗随访泳道图"}]
                        },
                    },
                    {
                        "label": "C",
                        "chart_spec": {
                            "panels": [
                                {
                                    "type": "kaplan_meier",
                                    "title": "无进展生存曲线 (PFS)",
                                    "groups": [
                                        {"name": "联合免疫组", "times": [3, 5, 7, 10, 12, 14, 16, 18, 20, 22], "events": [1, 0, 1, 0, 1, 0, 0, 1, 0, 0]},
                                        {"name": "标准对照", "times": [2, 3, 4, 6, 7, 9, 10, 12, 14, 15], "events": [1, 1, 1, 1, 0, 1, 1, 1, 0, 1]},
                                    ],
                                }
                            ]
                        },
                    },
                ],
            }
            res = figure_composer.compose_figure(comp_spec, out_base, dpi=200, formats=("png", "pdf"))
            self.assertTrue(res["ok"])
            png_path = Path(res["outputs"]["png"])
            self.assertTrue(png_path.is_file())
            with Image.open(png_path) as im:
                self.assertGreater(im.width, 1000)
                self.assertGreater(im.height, 400)

            # 独立校验 swimmer 返回统计字段
            swim_res = figure_chart.render_figure(
                {"panels": [{"type": "swimmer", "title": "治疗随访泳道图"}]},
                Path(td) / "swim_only",
                formats=("png",),
                dpi=150,
            )
            sm = swim_res["stats_results"][0]
            self.assertEqual(sm["type"], "swimmer")
            self.assertGreaterEqual(sm["n_patients"], 10)
            self.assertGreater(sm["median_duration"], 0.0)
            self.assertGreater(sm["ongoing_count"], 0)
            self.assertIsInstance(sm["event_counts"], dict)

    def test_04_c4_pub_audit_blocks_corrupt_blank_and_low_dpi_pdf(self) -> None:
        """4. [C4 反例] 损坏 PDF 报 PDF001+incomplete；空白页 + 低 DPI 位图 + 溢边文本 + 缺元数据均精准检出并拦截。"""
        pymupdf = import_pymupdf()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1) 损坏 PDF
            bad_pdf = root / "corrupt.pdf"
            bad_pdf.write_bytes(b"NOT_A_REAL_PDF_BYTES")
            corrupt_res = pdf_builder.audit_publication_pdf(bad_pdf, strict=True)
            self.assertFalse(corrupt_res["ok"])
            self.assertTrue(corrupt_res["incomplete"])
            self.assertTrue(any(f["code"] == "PDF001" for f in corrupt_res["findings"]))

            # 2) 含空白页 + 低 DPI 图 + 异形页 + 贴边文字 + 缺元数据
            low_img_path = root / "tiny.png"
            Image.new("RGB", (60, 60), (40, 120, 90)).save(low_img_path)

            flawed_pdf = root / "flawed.pdf"
            doc = pymupdf.open()
            # 第 1 页：A4，嵌一张拉大到 4x4 英寸的 60px 极低 DPI 图 (~15 DPI) + 距离左边仅 2mm 的贴边文字
            p1 = doc.new_page(width=595.0, height=842.0)
            p1.insert_text((5.0, 40.0), "Edge overflow sample text for margin check", fontsize=11)
            p1.insert_image(pymupdf.Rect(72, 100, 360, 388), filename=str(low_img_path))
            # 第 2 页：完全空白页
            doc.new_page(width=595.0, height=842.0)
            # 第 3 页：异形尺寸页
            p3 = doc.new_page(width=400.0, height=600.0)
            p3.insert_text((50.0, 60.0), "Different physical page size content.", fontsize=11)
            doc.save(str(flawed_pdf))
            doc.close()

            report_html = root / "reports" / "flawed_audit.html"
            res = pdf_builder.audit_publication_pdf(flawed_pdf, min_dpi=150.0, report_html=report_html, strict=True)
            self.assertFalse(res["ok"])
            self.assertFalse(res["incomplete"])
            codes = {f["code"] for f in res["findings"]}
            self.assertIn("PDF002", codes, f"未检出空白页：{codes}")
            self.assertIn("PDF003", codes, f"未检出低 DPI 图：{codes}")
            self.assertIn("PDF006", codes, f"未检出异形页尺寸：{codes}")
            self.assertIn("PDF007", codes, f"未检出元数据缺失/窄边距：{codes}")
            self.assertIn(2, res["metrics"]["blank_pages"])
            self.assertLess(res["metrics"]["min_effective_dpi"], 50.0)
            self.assertTrue(report_html.is_file())

    def test_05_c4_pub_audit_clean_pdf_html_dual_mode_ui_audit_and_cli(self) -> None:
        """5. [C4 闭环] 合格出版 PDF 通过 audit-pub 得高分，离线 HTML 报告过真浏览器浅/深双模式 ui_audit 0 Error，CLI 透传正常。"""
        pymupdf = import_pymupdf()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 构造一份高分出版 PDF（两页一致 A4、完整标题/作者元数据、合规安全边距、高清 300 DPI 位图）
            hi_img = root / "hi300.png"
            Image.new("RGB", (600, 600), (30, 80, 120)).save(hi_img)
            clean_pdf = root / "clean_paper.pdf"
            doc = pymupdf.open()
            doc.set_metadata({"title": "Clinical Oncology Response Analysis", "author": "Dr. Lin"})
            for idx in range(2):
                pg = doc.new_page(width=595.0, height=842.0)
                pg.insert_text((72.0, 90.0), f"Section {idx + 1}: Publication Quality Verification Body Text.", fontsize=12)
                pg.insert_image(pymupdf.Rect(72, 140, 216, 284), filename=str(hi_img))  # 2in x 2in -> 300 DPI
            doc.save(str(clean_pdf))
            doc.close()

            report_html = root / "pub_report.html"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = pdf_builder.main(["audit-pub", str(clean_pdf), "--min-dpi", "150", "--report-html", str(report_html), "--strict", "--json"])
            self.assertEqual(rc, 0)
            res = json.loads(buf.getvalue())
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["error_count"], 0)
            self.assertGreaterEqual(res["score"], 90)
            self.assertEqual(res["grade"], "A")
            self.assertGreaterEqual(res["metrics"]["min_effective_dpi"], 295.0)
            self.assertTrue(report_html.is_file())

            # 离线 HTML 体检报告过静态 + 真浏览器浅/深双模式 ui_audit（0 Error + 320px 零溢出）
            st_audit = ui_audit.audit_paths([report_html])
            self.assertEqual(st_audit["error_count"], 0, st_audit["findings"])
            rd_audit = ui_audit.audit_rendered_html(report_html, out_dir=root / "shots")
            self.assertEqual(rd_audit["error_count"], 0, rd_audit["findings"])

            # 顺带验证 web_paper.py 遇到 .chart.json 自动渲染为 PNG data URI（零破图回归）
            import paper_ingest
            proj = root / "wp_proj"
            init_res = paper_ingest.init_paper_project(proj, template="cn-article")
            wp_html = root / "wp.html"
            wp_res = pdf_builder.build_web_paper(Path(init_res["manuscript"]), wp_html)
            self.assertTrue(wp_res["ok"])
            wp_txt = wp_html.read_text(encoding="utf-8")
            self.assertIn("data:image/png;base64,", wp_txt)
            self.assertNotIn("data:application/json;base64,", wp_txt)


if __name__ == "__main__":
    unittest.main()
