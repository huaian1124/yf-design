"""v5.38.0 端到端跨模块闭环回归测试：OMML 往返无损、Word 裸 LaTeX 自愈、PDF 出版自愈与统一 CLI。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _common import import_pymupdf  # noqa: E402
import docx_builder  # noqa: E402
import paper_ingest  # noqa: E402
import pdf_builder  # noqa: E402
import thesis_audit  # noqa: E402
import thesis_fixer  # noqa: E402


class TestV5380E2ESelfHealing(unittest.TestCase):
    """验证 v5.38.0 四大支柱协同工作的端到端真实闭环。"""

    def test_01_markdown_to_docx_pdf_and_omml_roundtrip(self) -> None:
        """含复杂公式的 Markdown 编译为 DOCX+PDF：PDF 0 元数据缺失；DOCX 反向导入保留 LaTeX 结构且不被误判为普通表。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5380-e2e-rt-") as td:
            root = Path(td)
            md_path = root / "manuscript.md"
            md_path.write_text(
                "---\n"
                'title: "Bidirectional Lossless Mathematical Publishing"\n'
                "authors:\n"
                '  - "Lin Wei"\n'
                'abstract: "Verifies lossless roundtrip of complex equations and automatic PDF metadata."\n'
                "---\n\n"
                "## 1. Formulation\n\n"
                "We define the regularized objective with inline $\\alpha x + \\beta$ below:\n\n"
                "$$\n"
                "\\mathcal{L}(\\theta) = \\frac{1}{N} \\sum_{i=1}^{N} (y_i - \\hat{y}_i)^2\n"
                "$$\n"
                "<!-- where: $\\mathcal{L}(\\theta)$ denotes total loss | $N$ denotes sample count -->\n\n"
                "$$\n"
                "\\begin{aligned}\n"
                "g_t &= \\nabla_{\\theta} \\mathcal{L}(\\theta_t) \\\\\n"
                "\\theta_{t+1} &= \\theta_t - \\eta g_t\n"
                "\\end{aligned}\n"
                "$$\n\n"
                "$$\n"
                "f(x) = \\begin{cases}\n"
                "x^2, & x \\ge 0 \\\\\n"
                "-x, & x < 0\n"
                "\\end{cases}\n"
                "$$\n",
                encoding="utf-8",
            )
            out_dir = root / "dist"
            comp = paper_ingest.compile_markdown_paper(
                md_path,
                out_dir,
                targets=("docx", "pdf"),
                math_mode="omml",
            )
            self.assertTrue(comp["ok"])
            docx_out = Path(comp["outputs"]["docx"]["output"])
            pdf_out = Path(comp["outputs"]["pdf"]["output"])
            self.assertTrue(docx_out.is_file())
            self.assertTrue(pdf_out.is_file())

            # 1) PDF 7 维出版预检：0 Error，且无 PDF007 元数据缺失警告
            pub_res = pdf_builder.audit_publication_pdf(pdf_out)
            self.assertTrue(pub_res["ok"], f"PDF 出版预检未通过: {pub_res['findings']}")
            meta_warns = [
                f for f in pub_res["findings"]
                if f.get("code") == "PDF007" and "元数据" in str(f.get("title") or "")
            ]
            self.assertEqual(meta_warns, [], f"自家生成 PDF 不应缺元数据: {meta_warns}")

            # 2) DOCX 反向导入回 Markdown：3 列公式表不被误判为普通 Markdown 表格，且保留分式/求和/cases/aligned
            imported_md = root / "reimported.md"
            imp = paper_ingest.import_docx_to_markdown(docx_out, imported_md)
            self.assertTrue(imp["ok"])
            self.assertEqual(imp["tables"], 0, "对称 3 列公式表不得被误识别为普通 Markdown 表格")
            self.assertGreaterEqual(imp["equations"], 3)
            re_txt = imported_md.read_text(encoding="utf-8")
            self.assertIn(r"\frac", re_txt)
            self.assertIn(r"\sum", re_txt)
            self.assertIn(r"\begin{cases}", re_txt)
            self.assertIn(r"\begin{aligned}", re_txt)

            # 3) 二次编译还原 Markdown 回 DOCX 验证零崩溃
            out_dir2 = root / "dist_round2"
            comp2 = paper_ingest.compile_markdown_paper(imported_md, out_dir2, targets=("docx",))
            self.assertTrue(comp2["ok"])
            self.assertGreaterEqual(comp2["outputs"]["docx"]["equations"], 3)

    def test_02_legacy_docx_raw_latex_self_healing(self) -> None:
        """存量含裸露 LaTeX 源码的 Word 经 thesis_fixer 自愈后复审 MATH_RAW_LATEX_LEAK 归零。"""
        if not docx_builder._find_pandoc_exe():
            self.skipTest("当前环境未安装 Pandoc")
        import docx

        with tempfile.TemporaryDirectory(prefix="yf-v5380-e2e-docx-") as td:
            root = Path(td)
            src = root / "legacy_raw.docx"
            dst = root / "legacy_healed.docx"
            doc = docx.Document()
            doc.add_heading("1 绪论", level=1)
            doc.add_paragraph("成本区间为 $5 - $10，核心指标定义为 $\\frac{a+b}{c}$。")
            doc.add_paragraph("$$\\sum_{i=1}^{n} x_i^2 = S_n$$ (1)")
            doc.save(str(src))

            before = thesis_audit.audit_docx(src)
            before_leaks = [f for f in before["findings"] if f.get("code") == "MATH_RAW_LATEX_LEAK"]
            self.assertGreaterEqual(len(before_leaks), 2)

            res = thesis_fixer.fix_docx(src, dst, annotate_manual=False)
            self.assertTrue(res["ok"])
            after = thesis_audit.audit_docx(dst)
            after_leaks = [f for f in after["findings"] if f.get("code") == "MATH_RAW_LATEX_LEAK"]
            self.assertEqual(after_leaks, [], f"修复后仍残留裸公式泄漏: {after_leaks}")
            omml_cnt = int((after.get("stats") or after.get("metrics") or {}).get("omml_equation_count", 0))
            if omml_cnt == 0:
                import docx as _docx
                healed_doc = _docx.Document(str(dst))
                omml_cnt = len(healed_doc.element.body.findall(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"))
            self.assertGreaterEqual(omml_cnt, 2)

    def test_03_multi_defect_pdf_fix_pub_and_sarif(self) -> None:
        """多缺陷 PDF（空白页 + 缺元数据 + 异形页）经 fix-pub 自愈后通过 audit-pub 0 Error 且导出合法 SARIF。"""
        pymupdf = import_pymupdf()
        with tempfile.TemporaryDirectory(prefix="yf-v5380-e2e-pdf-") as td:
            root = Path(td)
            src = root / "broken.pdf"
            dst = root / "fixed.pdf"
            sarif_p = root / "residual.sarif.json"
            html_p = root / "compare.html"

            doc = pymupdf.open()
            p1 = doc.new_page(width=595.0, height=842.0)
            p1.insert_text((72.0, 90.0), "Autonomous Self-Healing Paper", fontsize=20)
            p1.insert_text((72.0, 130.0), "Main body text on standard A4 page.", fontsize=11)
            doc.new_page(width=595.0, height=842.0)  # 纯空白页
            p3 = doc.new_page(width=595.0, height=842.0)
            p3.insert_text((72.0, 96.0), "Second content page on standard A4.", fontsize=11)
            p4 = doc.new_page(width=420.0, height=595.0)  # A5 异形页
            p4.insert_text((60.0, 90.0), "Appendix page in A5 size.", fontsize=11)
            doc.set_metadata({"title": "", "author": "", "subject": "", "creator": ""})
            doc.save(str(src))
            doc.close()

            res = pdf_builder.fix_publication_pdf(
                src,
                dst,
                author="Dr. Lin",
                normalize_size=True,
                report_html=html_p,
                sarif_out=sarif_p,
            )
            self.assertTrue(res["ok"], f"fix-pub 后仍有错误: {res['after']['findings']}")
            self.assertEqual(res["after"]["page_count"], 3)
            self.assertTrue(html_p.is_file())
            self.assertTrue(sarif_p.is_file())
            sarif_obj = json.loads(sarif_p.read_text(encoding="utf-8"))
            self.assertEqual(sarif_obj.get("version"), "2.1.0")

    def test_04_unified_cli_new_subcommands_help(self) -> None:
        """统一 CLI 入口 yf_design.py 透传 pdf fix-pub / paper compile / paper-fix 帮助全部退出 0。"""
        cli = SCRIPTS_DIR / "yf_design.py"
        for sub_args in (
            ["pdf", "fix-pub", "--help"],
            ["paper", "compile", "--help"],
            ["paper-fix", "--help"],
        ):
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli), *sub_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, f"CLI {sub_args} 退出非 0: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
