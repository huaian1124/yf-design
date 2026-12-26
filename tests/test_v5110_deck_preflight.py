"""yf-design v5.11.0 M2 验收测试：8 页原生品牌提案 PPTX 引擎、信纸 DOCX/PDF 版式同构与 5 维企业交付前门禁。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import docx
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
import pymupdf

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_guide  # noqa: E402
import project_bundle  # noqa: E402


def _collect_imported_modules(py_path: Path) -> set[str]:
    """解析脚本 AST，收集全部顶层及函数内 import 的根模块名。"""
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    return imported


def _make_clean_pdf(path: Path) -> Path:
    """用 PyMuPDF 创建合法的单页 A4 测试 PDF。"""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 96), "Qinghe Clean Delivery PDF", fontsize=14)
    doc.save(str(path))
    doc.close()
    return path


class V5110DeckAndPreflightTests(unittest.TestCase):
    def test_01_build_brand_deck_8_slides_with_collateral_and_auto_chart(self) -> None:
        """1. 端到端测试 build_brand_deck（附真实 collateral_dir 与自动 viz_editorial 商图）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-deck-") as td:
            root = Path(td)
            col_dir = root / "collateral"
            col_res = brand_guide.build_brand_collateral(
                "清禾工坊",
                col_dir,
                style="golden-spiral",
                palette_name="warm-editorial",
                subtitle="Qinghe Design Studio",
                tagline="以感知均匀色板构筑长期品牌资产",
                person_name="林知行",
                person_title="品牌总监",
                phone="+86 21 6880 1024",
                email="contact@qinghe-studio.cn",
                website="https://qinghe-studio.cn",
                address="上海市徐汇区衡山路 128 号",
                include_icons=False,
                export_docx=True,
                export_pdf=True,
            )
            self.assertTrue(col_res["ok"], col_res)

            out_pptx = root / "qinghe_brand_deck.pptx"
            res = brand_guide.build_brand_deck(
                "清禾工坊",
                out_pptx,
                style="golden-spiral",
                palette_name="warm-editorial",
                subtitle="Qinghe Design Studio",
                tagline="以感知均匀色板构筑长期品牌资产",
                person_name="林知行",
                person_title="品牌总监",
                phone="+86 21 6880 1024",
                email="contact@qinghe-studio.cn",
                website="https://qinghe-studio.cn",
                address="上海市徐汇区衡山路 128 号",
                collateral_dir=col_dir,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["slide_count"], 8)
            self.assertTrue(out_pptx.is_file() and out_pptx.stat().st_size > 10_000)
            self.assertTrue(res["embedded_charts"], "未传入 charts 时应自动生成 viz_editorial 商图")
            self.assertGreaterEqual(len(res["embedded_collateral"]), 3, res["embedded_collateral"])

            prs = Presentation(str(out_pptx))
            self.assertEqual(len(prs.slides), 8)
            self.assertAlmostEqual(prs.slide_width.inches, 13.333, delta=0.02)
            self.assertAlmostEqual(prs.slide_height.inches, 7.5, delta=0.02)

            # 每页包含原生文本框与非空中文内容
            for idx, slide in enumerate(prs.slides, start=1):
                texts = [
                    shp.text_frame.text.strip()
                    for shp in slide.shapes
                    if shp.has_text_frame and shp.text_frame.text.strip()
                ]
                joined = "\n".join(texts)
                self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in joined), f"第 {idx} 页缺少中文文本")

            # 第 5 页含原生表格
            slide5_tables = [shp for shp in prs.slides[4].shapes if shp.has_table]
            self.assertGreaterEqual(len(slide5_tables), 1, "第 5 页应包含原生可编辑排印字阶表格")
            self.assertEqual(len(slide5_tables[0].table.rows), 5)

            # 第 1、3、6、7、8 页嵌入真实图片
            for page_no in (1, 3, 6, 7, 8):
                pics = [shp for shp in prs.slides[page_no - 1].shapes if shp.shape_type == MSO_SHAPE_TYPE.PICTURE]
                self.assertGreaterEqual(len(pics), 1, f"第 {page_no} 页应嵌入真实图片")

    def test_02_brand_guide_ast_forbids_poster_and_thesis_audit(self) -> None:
        """2. AST 架构铁律守卫：brand_guide.py 严禁导入 poster 或 thesis_audit。"""
        imports = _collect_imported_modules(SCRIPTS / "brand_guide.py")
        self.assertNotIn("poster", imports, "brand_guide.py 严禁 import poster")
        self.assertNotIn("thesis_audit", imports, "brand_guide.py 严禁 import thesis_audit")

    def test_03_libreoffice_pptx_to_pdf_8_pages_widescreen(self) -> None:
        """3. LibreOffice 转换验证（若本机 soffice 可用）：校验转换后恰好 8 页且为 16:9 宽屏。"""
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            for cand in (
                Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
                Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
            ):
                if cand.is_file():
                    soffice = str(cand)
                    break
        if not soffice:
            self.skipTest("当前环境未检测到 soffice/libreoffice，跳过 PPTX->PDF 转换测试")

        with tempfile.TemporaryDirectory(prefix="yf-v5110-lo-") as td:
            root = Path(td)
            out_pptx = root / "deck_lo.pptx"
            res = brand_guide.build_brand_deck(
                "青瓷工坊",
                out_pptx,
                style="celadon-seal" if "celadon-seal" in brand_guide.brand_kit.SVG_STYLES else "seal-stamp",
                palette_name="celadon-craft",
            )
            self.assertTrue(res["ok"])

            lo_profile = (root / "lo_profile").resolve().as_uri()
            proc = subprocess.run(
                [
                    soffice,
                    f"-env:UserInstallation={lo_profile}",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(root),
                    str(out_pptx),
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            pdf_path = root / "deck_lo.pdf"
            self.assertTrue(pdf_path.is_file())
            with pymupdf.open(str(pdf_path)) as doc:
                self.assertEqual(doc.page_count, 8, f"转换后应恰好 8 页，实际 {doc.page_count} 页")
                rect = doc[0].rect
                ratio = rect.width / rect.height
                self.assertAlmostEqual(ratio, 16.0 / 9.0, delta=0.05)

    def test_04_brand_guide_deck_cli_json(self) -> None:
        """4. brand_guide.py deck CLI 子命令端到端测试。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-deck-cli-") as td:
            out_pptx = Path(td) / "cli_deck.pptx"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "brand_guide.py"),
                    "deck",
                    "--brand",
                    "星轨设计",
                    "--out",
                    str(out_pptx),
                    "--style",
                    "orbital-ring",
                    "--palette",
                    "cobalt-press",
                    "--website",
                    "https://xinggui-design.cn",
                    "--email",
                    "contact@xinggui-design.cn",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["slide_count"], 8)
            self.assertTrue(Path(payload["pptx"]).is_file())

    def test_05_letterhead_docx_isomorphic_with_pdf(self) -> None:
        """5. 信纸 DOCX 与 PDF 版式同构校验：页眉底部强调色边框、右栏无重复品牌名、页脚 2 列表格顶部细线。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-lh-") as td:
            out_dir = Path(td) / "lh"
            res = brand_guide.build_brand_collateral(
                "砚青出版设计",
                out_dir,
                style="interlock-knot",
                palette_name="celadon-craft",
                subtitle="Yanqing Editorial Studio",
                email="contact@yanqing-press.cn",
                website="https://yanqing-press.cn",
                include_icons=False,
                export_docx=True,
                export_pdf=True,
            )
            self.assertTrue(res["ok"])
            docx_path = Path(res["letterhead"]["docx"])
            d = docx.Document(str(docx_path))
            sec = d.sections[0]

            # 页边距对齐 PDF (18/16/22/22 mm)
            self.assertAlmostEqual(sec.top_margin.mm, 18.0, delta=0.5)
            self.assertAlmostEqual(sec.bottom_margin.mm, 16.0, delta=0.5)
            self.assertAlmostEqual(sec.left_margin.mm, 22.0, delta=0.5)
            self.assertAlmostEqual(sec.right_margin.mm, 22.0, delta=0.5)

            # 页眉 2 列表格：左栏 Logo，右栏不重复品牌名，单元格底部含 w:bottom 强调色单实线
            self.assertEqual(len(sec.header.tables), 1)
            htbl = sec.header.tables[0]
            self.assertEqual(len(htbl.columns), 2)
            right_text = htbl.rows[0].cells[1].text.strip()
            self.assertNotIn("砚青出版设计", right_text, f"页眉右栏不应重复出现品牌名：{right_text!r}")
            self.assertIn("yanqing-press.cn", right_text)
            self.assertIn("contact@yanqing-press.cn", right_text)
            for cell in htbl.rows[0].cells:
                cxml = cell._tc.xml
                self.assertIn("w:bottom", cxml)
                self.assertIn('w:val="single"', cxml)
                self.assertIn('w:sz="12"', cxml)

            # 正文主标题干净输出，不附带 subtitle
            titles = [p.text for p in d.paragraphs if "官方公函" in p.text]
            self.assertEqual(titles, ["砚青出版设计官方公函"])

            # 页脚 2 列表格 + 顶部细线
            self.assertEqual(len(sec.footer.tables), 1)
            ftbl = sec.footer.tables[0]
            self.assertEqual(len(ftbl.columns), 2)
            self.assertIn("砚青出版设计", ftbl.rows[0].cells[0].text)
            self.assertIn("yanqing-press.cn", ftbl.rows[0].cells[1].text)
            for cell in ftbl.rows[0].cells:
                fxml = cell._tc.xml
                self.assertIn("w:top", fxml)
                self.assertIn('w:sz="6"', fxml)

    def test_06_preflight_bundle_clean_directory_passes_100(self) -> None:
        """6. preflight_bundle 洁净目录通过测试（含有效 HTML + PDF + PNG）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-pre-ok-") as td:
            root = Path(td) / "clean_dist"
            root.mkdir(parents=True, exist_ok=True)

            # 合法 HTML（使用 warm-editorial 主题变量、零 Tailwind 泄漏、零占位符）
            (root / "index.html").write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>清禾工坊正式交付页</title>
<style>
:root { --yf-bg: #F6F3EC; --yf-fg: #1F1B18; --yf-accent: #B84A27; }
@media (prefers-color-scheme: dark) { :root { --yf-bg: #161412; --yf-fg: #F5F1E8; } }
body { margin: 0; font-family: "Microsoft YaHei", sans-serif; background: var(--yf-bg); color: var(--yf-fg); }
</style>
</head>
<body><main><h1>清禾工坊视觉交付</h1><p>正式发布内容，访问 qinghe-studio.cn 获取支持。</p></main></body>
</html>
""",
                encoding="utf-8",
            )
            _make_clean_pdf(root / "deliverable.pdf")
            Image.new("RGB", (480, 320), (184, 74, 39)).save(root / "hero.png", format="PNG")

            res = project_bundle.preflight_bundle(root, palette_name="warm-editorial", write_report=True)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["score"], 100, res)
            self.assertEqual(res["blocking_errors"], [])
            report_path = root / "audits" / "preflight_audit.json"
            self.assertTrue(report_path.is_file())
            disk = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(disk["ok"])
            self.assertEqual(disk["score"], 100)

    def test_07_preflight_bundle_blocks_tailwind_placeholder_and_corrupt_pdf(self) -> None:
        """7. preflight_bundle 阻断拦截测试：精准捕获 Tailwind #3B82F6、example.org + TODO 与损坏 PDF。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-pre-fail-") as td:
            root = Path(td) / "bad_dist"
            root.mkdir(parents=True, exist_ok=True)

            (root / "bad_page.html").write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/><title>草稿页</title>
<style>body { color: #3B82F6; }</style>
</head>
<body><p>TODO: 请联系 https://example.org 补全正文</p></body>
</html>
""",
                encoding="utf-8",
            )
            (root / "corrupt.pdf").write_bytes(b"NOT_A_VALID_PDF_BINARY_DATA")
            Image.new("RGB", (240, 240), (184, 74, 39)).save(root / "ok_img.png", format="PNG")

            res = project_bundle.preflight_bundle(root, palette_name="warm-editorial", write_report=True)
            self.assertFalse(res["ok"])
            self.assertLess(res["score"], 100)
            self.assertFalse(res["checks"]["brand_dna"]["ok"])
            self.assertFalse(res["checks"]["placeholder_leaks"]["ok"])
            self.assertFalse(res["checks"]["pdf_integrity"]["ok"])

            joined_errs = "\n".join(res["blocking_errors"])
            self.assertIn("#3B82F6", joined_errs)
            self.assertIn("example.org", joined_errs)
            self.assertIn("TODO", joined_errs)
            self.assertIn("corrupt.pdf", joined_errs)

    def test_08_project_bundle_preflight_cli_strict_exit_code_and_json(self) -> None:
        """8. project_bundle.py preflight --strict --json CLI 退出码与 JSON 输出测试。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-pre-cli-") as td:
            root = Path(td)
            clean_dir = root / "clean"
            clean_dir.mkdir()
            _make_clean_pdf(clean_dir / "ok.pdf")
            Image.new("RGB", (320, 240), (184, 74, 39)).save(clean_dir / "card.png", format="PNG")

            proc_ok = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "project_bundle.py"),
                    "preflight",
                    str(clean_dir),
                    "--palette",
                    "warm-editorial",
                    "--strict",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(proc_ok.returncode, 0, f"STDOUT:\n{proc_ok.stdout}\nSTDERR:\n{proc_ok.stderr}")
            data_ok = json.loads(proc_ok.stdout)
            self.assertTrue(data_ok["ok"])
            self.assertEqual(data_ok["score"], 100)

            bad_dir = root / "bad"
            bad_dir.mkdir()
            (bad_dir / "draft.md").write_text("FIXME: contact https://example.com\n", encoding="utf-8")

            proc_bad = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "project_bundle.py"),
                    "preflight",
                    str(bad_dir),
                    "--palette",
                    "warm-editorial",
                    "--strict",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(proc_bad.returncode, 1, f"严格模式存在阻断项应返回 1，实际 {proc_bad.returncode}")
            data_bad = json.loads(proc_bad.stdout)
            self.assertFalse(data_bad["ok"])
            self.assertGreaterEqual(len(data_bad["blocking_errors"]), 1)


if __name__ == "__main__":
    unittest.main()
