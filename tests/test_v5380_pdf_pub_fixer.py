"""yf-design v5.38.0 验收测试：出版 PDF 7 维缺陷无损自动修复器 fix-pub 与 build_paper_pdf 元数据根治。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _common import import_pymupdf  # noqa: E402
from _pdf_builder.pub_audit import audit_publication_pdf  # noqa: E402
from _pdf_builder.pub_fixer import fix_publication_pdf  # noqa: E402
import pdf_builder  # noqa: E402


def _create_multi_defect_pdf(path: Path, tmp_dir: Path) -> int:
    """生成含 4 类缺陷的合成 PDF：第 1 页低 DPI 图 + 标题，第 2 页纯空白页，第 3 页异形 Letter 页，缺失元数据。"""
    pymupdf = import_pymupdf()
    tiny_img = tmp_dir / "tiny60.png"
    Image.new("RGB", (60, 60), (160, 58, 42)).save(tiny_img)

    doc = pymupdf.open()
    # 页 1：A4，标题大字号 + 低 DPI 位图（60px 铺 2in => ~30 DPI）
    p1 = doc.new_page(width=595.0, height=842.0)
    p1.insert_text((72.0, 96.0), "Annual Publication Report", fontsize=22)
    p1.insert_text((72.0, 128.0), "This body text validates lossless fixing and text extraction.", fontsize=11)
    p1.insert_image(pymupdf.Rect(72.0, 160.0, 216.0, 304.0), filename=str(tiny_img))

    # 页 2：纯空白页（PDF002）
    doc.new_page(width=595.0, height=842.0)

    # 页 3：异形尺寸页 400x600 pt（PDF006）
    p3 = doc.new_page(width=400.0, height=600.0)
    p3.insert_text((50.0, 90.0), "Odd page size content remains searchable.", fontsize=12)

    # 页 4：正常 A4，保证 A4 是出现频次最高的主尺寸
    p4 = doc.new_page(width=595.0, height=842.0)
    p4.insert_text((72.0, 90.0), "Final A4 page keeping A4 as primary canonical size.", fontsize=12)

    doc.save(str(path))
    imgs = doc[0].get_images(full=True)
    xref = int(imgs[0][0]) if imgs else 0
    doc.close()
    return xref


class V5380PdfPubFixerTests(unittest.TestCase):
    """v5.38.0 pub_audit PDF003 元字段、pub_fixer 无损修复、报告/SARIF 与 build_paper_pdf 元数据测试。"""

    def test_01_pub_audit_pdf003_structured_fields(self) -> None:
        """PDF003 低 DPI finding 必须附带 xref/bbox/width_px/height_px/effective_dpi/recommended_min_px。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5380-audit-") as td:
            root = Path(td)
            src = root / "defects.pdf"
            xref = _create_multi_defect_pdf(src, root)
            res = audit_publication_pdf(src, min_dpi=150.0)
            pdf003 = [f for f in res["findings"] if f["code"] == "PDF003"]
            self.assertEqual(len(pdf003), 1)
            item = pdf003[0]
            self.assertEqual(item["xref"], xref)
            self.assertEqual(len(item["bbox"]), 4)
            self.assertEqual(item["width_px"], 60)
            self.assertEqual(item["height_px"], 60)
            self.assertLess(item["effective_dpi"], 150.0)
            self.assertEqual(item["recommended_min_px"], [300, 300])

    def test_02_refuse_in_place_overwrite(self) -> None:
        """严禁覆盖原文件：src 与 out 解析后相同必须抛出 ValueError。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5380-same-") as td:
            root = Path(td)
            src = root / "sample.pdf"
            _create_multi_defect_pdf(src, root)
            with self.assertRaises(ValueError):
                fix_publication_pdf(src, src)

    def test_03_full_lossless_fix_with_image_replace_html_and_sarif(self) -> None:
        """实测空白页剔除 + 启发式标题/显式作者补全 + 异形页归一化 + 位图原位高清替换 + HTML/SARIF 产出。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5380-full-") as td:
            root = Path(td)
            src = root / "broken.pdf"
            out = root / "fixed.pdf"
            rep_dir = root / "hi_imgs"
            rep_dir.mkdir(parents=True, exist_ok=True)
            report_html = root / "compare.html"
            sarif_out = root / "residual.sarif.json"

            xref = _create_multi_defect_pdf(src, root)
            hi_path = rep_dir / f"p1_xref{xref}.png"
            Image.new("RGB", (600, 600), (40, 100, 140)).save(hi_path)

            res = fix_publication_pdf(
                src,
                out,
                author="Dr. Lin",
                normalize_size=True,
                replace_images_dir=rep_dir,
                min_dpi=150.0,
                report_html=report_html,
                sarif_out=sarif_out,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["after"]["page_count"], 3)
            self.assertGreater(res["score_delta"], 0)
            self.assertGreaterEqual(res["errors_fixed"], 2)
            self.assertEqual(res["after"]["error_count"], 0)
            self.assertEqual(res["after"]["metrics"]["metadata"]["title"], "Annual Publication Report")
            self.assertEqual(res["after"]["metrics"]["metadata"]["author"], "Dr. Lin")
            self.assertEqual(res["after"]["metrics"]["metadata"]["creator"], "yf-design")
            self.assertFalse(any(f["code"] in ("PDF002", "PDF003", "PDF006") for f in res["after"]["findings"]))
            self.assertTrue(report_html.is_file())
            self.assertTrue(sarif_out.is_file())

            # 校验离线双模式对比 HTML 质量
            html_text = report_html.read_text(encoding="utf-8")
            self.assertNotIn("https://", html_text)
            self.assertNotIn("http://", html_text)
            self.assertIn('id="themeToggle"', html_text)
            self.assertIn('data-theme="dark"', html_text)
            self.assertIn("prefers-color-scheme: dark", html_text)

            # 校验 OASIS SARIF 2.1.0 结构合法性
            sarif = json.loads(sarif_out.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("$schema"), "https://json.schemastore.org/sarif-2.1.0.json")
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertEqual(len(sarif.get("runs") or []), 1)
            self.assertEqual(sarif["runs"][0]["tool"]["driver"]["name"], "yf-design-pub-fixer")

            # 确认归一化后异形页的文本层依然可检索
            pymupdf = import_pymupdf()
            fixed_doc = pymupdf.open(str(out))
            try:
                all_txt = "\n".join(p.get_text("text") for p in fixed_doc)
                self.assertIn("Odd page size content remains searchable.", all_txt)
            finally:
                fixed_doc.close()

    def test_04_unreplaced_low_dpi_reported_honestly_in_manual_items(self) -> None:
        """未提供高清替换图时严禁插值造假，必须在 manual_items 精确列出 page/xref/bbox/effective_dpi/recommended_min_px。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5380-honest-") as td:
            root = Path(td)
            src = root / "broken.pdf"
            out = root / "partial_fixed.pdf"
            sarif_out = root / "residual.sarif.json"
            xref = _create_multi_defect_pdf(src, root)

            res = fix_publication_pdf(
                src,
                out,
                author="Dr. Chen",
                normalize_size=True,
                min_dpi=150.0,
                sarif_out=sarif_out,
            )
            self.assertFalse(res["ok"])
            pdf003_manual = [m for m in res["manual_items"] if m["code"] == "PDF003"]
            self.assertEqual(len(pdf003_manual), 1)
            m = pdf003_manual[0]
            self.assertEqual(m["page"], 1)
            self.assertGreater(m["xref"], 0)
            after_pdf003 = [f for f in res["after"]["findings"] if f.get("code") == "PDF003"]
            self.assertEqual(len(after_pdf003), 1)
            self.assertEqual(m["xref"], after_pdf003[0]["xref"])
            self.assertEqual(len(m["bbox"]), 4)
            self.assertLess(m["effective_dpi"], 150.0)
            self.assertEqual(m["recommended_min_px"], [300, 300])

            sarif = json.loads(sarif_out.read_text(encoding="utf-8"))
            results = sarif["runs"][0]["results"]
            self.assertTrue(any(r["ruleId"] == "PDF003" for r in results))

    def test_05_build_paper_pdf_injects_metadata_zero_pdf007_meta_warning(self) -> None:
        """build_paper_pdf() 导出后自动注入规范元数据，audit_publication_pdf 核验 0 条元数据缺失警告。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5380-meta-") as td:
            root = Path(td)
            out_pdf = root / "paper.pdf"

            def _fake_html_to_pdf(_html: str, target: Path, page_format: str = "A4") -> None:
                pymupdf = import_pymupdf()
                doc = pymupdf.open()
                pg = doc.new_page(width=595.0, height=842.0)
                pg.insert_text((72.0, 96.0), "Generated Paper Title", fontsize=18)
                pg.insert_text((72.0, 130.0), "Body content with valid margins.", fontsize=11)
                doc.save(str(target))
                doc.close()

            spec = {
                "title": "Structured Publication Pipeline",
                "authors": ["Alice Zhang", "Bob Li"],
                "abstract": "An automated workflow ensuring zero metadata warnings.",
                "sections": [],
            }
            with mock.patch.object(pdf_builder, "html_to_pdf", side_effect=_fake_html_to_pdf):
                pdf_builder.build_paper_pdf(spec, out_pdf)

            audit = audit_publication_pdf(out_pdf)
            meta = audit["metrics"]["metadata"]
            self.assertEqual(meta["title"], "Structured Publication Pipeline")
            self.assertEqual(meta["author"], "Alice Zhang, Bob Li")
            self.assertEqual(meta["creator"], "yf-design")
            self.assertIn("zero metadata warnings", meta["subject"])
            meta_warnings = [
                f for f in audit["findings"] if f["code"] == "PDF007" and "元数据缺失" in f["title"]
            ]
            self.assertEqual(meta_warnings, [])


if __name__ == "__main__":
    unittest.main()
