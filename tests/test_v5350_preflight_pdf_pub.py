"""yf-design v5.35.0 验收测试：project_bundle preflight 接入 7 维 PDF 出版预检（--audit-pdf-pub）。"""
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
import project_bundle  # noqa: E402
import ui_audit  # noqa: E402


def _create_clean_pdf(path: Path, tmp_dir: Path) -> None:
    """生成一份符合 7 维出版预检标准的高清 A4 PDF（完整元数据、安全边距、300 DPI 位图）。"""
    pymupdf = import_pymupdf()
    hi_img = tmp_dir / "hi300.png"
    Image.new("RGB", (600, 600), (42, 92, 128)).save(hi_img)
    doc = pymupdf.open()
    doc.set_metadata({"title": "Clean Publication Sample", "author": "Dr. Lin"})
    pg = doc.new_page(width=595.0, height=842.0)
    pg.insert_text((72.0, 90.0), "Section 1: Publication Quality Preflight Verification.", fontsize=12)
    pg.insert_image(pymupdf.Rect(72, 140, 216, 284), filename=str(hi_img))
    doc.save(str(path))
    doc.close()


def _create_low_dpi_pdf(path: Path, tmp_dir: Path) -> None:
    """生成一份含极低有效 DPI 位图（~15 DPI）与缺失元数据的 PDF。"""
    pymupdf = import_pymupdf()
    tiny_img = tmp_dir / "tiny60.png"
    Image.new("RGB", (60, 60), (140, 60, 45)).save(tiny_img)
    doc = pymupdf.open()
    pg = doc.new_page(width=595.0, height=842.0)
    pg.insert_text((72.0, 90.0), "Low DPI sample document for rejection gate test.", fontsize=12)
    pg.insert_image(pymupdf.Rect(72, 120, 360, 408), filename=str(tiny_img))
    doc.save(str(path))
    doc.close()


class V5350PreflightPdfPubTests(unittest.TestCase):
    """v5.35.0 C3 project_bundle.preflight_bundle 接入 7 维 PDF 出版预检测试。"""

    def test_01_default_disabled_keeps_existing_gate_unchanged(self) -> None:
        """默认 audit_pdf_pub=False 不写入 checks['pdf_pub_audit']，也不渲染 7 维 PDF 预检卡片。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5350-default-") as td:
            root = Path(td)
            out_dir = root / "dist"
            out_dir.mkdir(parents=True, exist_ok=True)
            _create_clean_pdf(out_dir / "paper.pdf", root)

            res = project_bundle.preflight_bundle(out_dir, palette_name="warm-editorial", brand_compliance=False)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["signoff_status"], "APPROVED")
            self.assertNotIn("pdf_pub_audit", res["checks"])
            self.assertFalse((out_dir / "audits" / "pdf_pub").exists())
            signoff_html = Path(res["signoff_html"]).read_text(encoding="utf-8")
            self.assertNotIn("PDF 出版质量预检（7 维）", signoff_html)

    def test_02_clean_pdf_approved_with_report_card_and_ui_audit_clean(self) -> None:
        """启用 audit_pdf_pub=True 后合规 PDF 判 APPROVED，产出 HTML 体检报告与签发卡片且过 ui_audit 0 Error。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5350-clean-") as td:
            root = Path(td)
            out_dir = root / "dist"
            out_dir.mkdir(parents=True, exist_ok=True)
            _create_clean_pdf(out_dir / "clean_report.pdf", root)

            res = project_bundle.preflight_bundle(
                out_dir,
                palette_name="celadon-craft",
                brand_compliance=False,
                audit_pdf_pub=True,
                pdf_min_dpi=150.0,
                pdf_margin_mm=8.0,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["signoff_status"], "APPROVED")
            pp = res["checks"]["pdf_pub_audit"]
            self.assertTrue(pp["enabled"])
            self.assertTrue(pp["ok"])
            self.assertFalse(pp["incomplete"])
            self.assertEqual(pp["audited_pdfs"], 1)
            self.assertEqual(pp["error_count"], 0)
            self.assertGreaterEqual(pp["min_score"], 90)
            self.assertEqual(len(pp["reports"]), 1)

            rep_rel = pp["reports"][0]["report_html"]
            self.assertTrue(rep_rel and rep_rel.startswith("audits/pdf_pub/"))
            self.assertTrue((out_dir / rep_rel).is_file())

            signoff_path = Path(res["signoff_html"])
            signoff_html = signoff_path.read_text(encoding="utf-8")
            self.assertIn("PDF 出版质量预检（7 维）", signoff_html)
            self.assertIn(rep_rel, signoff_html)

            ua = ui_audit.audit_paths([signoff_path])
            self.assertEqual(ua["error_count"], 0, ua["findings"])

    def test_03_empty_dir_marked_incomplete(self) -> None:
        """空交付目录启用 audit_pdf_pub=True 时必须判 INCOMPLETE，绝不误判 APPROVED。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5350-empty-") as td:
            out_dir = Path(td) / "dist"
            out_dir.mkdir(parents=True, exist_ok=True)

            res = project_bundle.preflight_bundle(
                out_dir,
                palette_name="warm-editorial",
                brand_compliance=False,
                audit_pdf_pub=True,
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["signoff_status"], "INCOMPLETE")
            pp = res["checks"]["pdf_pub_audit"]
            self.assertTrue(pp["incomplete"])
            self.assertFalse(pp["ok"])
            self.assertEqual(pp["audited_pdfs"], 0)
            self.assertTrue(any("[pdf_pub_audit]" in e for e in res["blocking_errors"]))

    def test_04_corrupt_and_low_dpi_pdf_rejected(self) -> None:
        """损坏 PDF 与低 DPI PDF 启用 audit_pdf_pub=True 均判 REJECTED 并带 [pdf_pub_audit] 阻断错误。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5350-bad-") as td:
            root = Path(td)
            corrupt_dir = root / "corrupt_dist"
            corrupt_dir.mkdir(parents=True, exist_ok=True)
            (corrupt_dir / "broken.pdf").write_bytes(b"NOT_A_VALID_PDF")

            r_corrupt = project_bundle.preflight_bundle(
                corrupt_dir,
                brand_compliance=False,
                audit_pdf_pub=True,
            )
            self.assertFalse(r_corrupt["ok"])
            self.assertEqual(r_corrupt["signoff_status"], "REJECTED")
            self.assertTrue(any("[pdf_pub_audit]" in e for e in r_corrupt["blocking_errors"]))

            low_dir = root / "low_dist"
            low_dir.mkdir(parents=True, exist_ok=True)
            _create_low_dpi_pdf(low_dir / "low_dpi.pdf", root)

            r_low = project_bundle.preflight_bundle(
                low_dir,
                brand_compliance=False,
                audit_pdf_pub=True,
                pdf_min_dpi=150.0,
            )
            self.assertFalse(r_low["ok"])
            self.assertEqual(r_low["signoff_status"], "REJECTED")
            self.assertTrue(r_low["checks"]["pdf_pub_audit"]["error_count"] >= 1)
            pdf_errs = [e for e in r_low["blocking_errors"] if "[pdf_pub_audit]" in e]
            self.assertTrue(pdf_errs)
            self.assertTrue(
                any(len(e.split("]", 2)[-1].strip()) > 6 for e in pdf_errs),
                f"阻断错误缺少可读详情：{pdf_errs}",
            )

    def test_05_cli_audit_pdf_pub_json_end_to_end(self) -> None:
        """CLI preflight --audit-pdf-pub --json 端到端透传参数并返回结构化结果。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5350-cli-") as td:
            root = Path(td)
            out_dir = root / "dist"
            out_dir.mkdir(parents=True, exist_ok=True)
            _create_clean_pdf(out_dir / "cli_clean.pdf", root)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = project_bundle.main([
                    "preflight",
                    str(out_dir),
                    "--palette",
                    "warm-editorial",
                    "--no-brand-compliance",
                    "--audit-pdf-pub",
                    "--pdf-min-dpi",
                    "150",
                    "--pdf-margin-mm",
                    "8",
                    "--strict",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertTrue(data["ok"])
            self.assertEqual(data["signoff_status"], "APPROVED")
            self.assertIn("pdf_pub_audit", data["checks"])
            self.assertTrue(data["checks"]["pdf_pub_audit"]["ok"])
            self.assertEqual(data["checks"]["pdf_pub_audit"]["audited_pdfs"], 1)


if __name__ == "__main__":
    unittest.main()
