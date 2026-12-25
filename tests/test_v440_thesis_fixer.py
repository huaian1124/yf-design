"""v4.4.0 M2 & M3 综合验收测试：存量 Word 论文一键无损自动修复闭环、原位审阅批注、双模式对比报告与 CLI 透传。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

import docx
from docx.shared import Cm, Inches
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import thesis_fixer  # noqa: E402
import ui_audit  # noqa: E402
import yf_design  # noqa: E402

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_low_res_png(path: Path, size: tuple[int, int] = (100, 60)) -> Path:
    """生成低分辨率测试插图，用于精准触发 low-dpi-image 不可机修审阅批注。"""
    img = Image.new("RGB", size, (238, 241, 246))
    draw = ImageDraw.Draw(img)
    draw.rectangle([4, 4, size[0] - 5, size[1] - 5], outline=(28, 72, 118), width=2)
    draw.line([8, size[1] - 8, size[0] - 8, 8], fill=(182, 72, 36), width=2)
    img.save(path, format="PNG")
    return path


def _build_dirty_thesis_docx(path: Path, low_res_png: Path) -> Path:
    """构造含 9 类顽疾的存量 Word 论文：错纸张/页边距、缺东亚字体、15 行两级表头长表缺跨页标签、标题缺防孤行、双写前缀、尾空行、占位符/裸LaTeX/低DPI图。"""
    doc = docx.Document()
    sec = doc.sections[0]
    # 1. 非 A4（US Letter）与错页边距
    sec.page_width = Inches(8.5)
    sec.page_height = Inches(11.0)
    sec.top_margin = Cm(1.2)
    sec.bottom_margin = Cm(1.2)
    sec.left_margin = Cm(3.8)
    sec.right_margin = Cm(3.8)

    # 2. 1–2 级标题故意关闭 keep_with_next，且含双写章号
    h1 = doc.add_heading("第 1 章 1 绪论与研究背景", level=1)
    h1.paragraph_format.keep_with_next = False
    p_intro = doc.add_paragraph(
        "本文研究存量学位论文的无损自动修复方法，如图图 1 所示，传统排版流程常遗留多种版式缺陷，详见表 1 [1]。"
    )
    p_intro.paragraph_format.widow_control = False
    p_intro.paragraph_format.line_spacing = 1.0

    h2 = doc.add_heading("1.1 实验设置与待补充项", level=2)
    h2.paragraph_format.keep_with_next = False
    doc.add_paragraph("本节存在未完成占位 TODO: 待补充实验 数据，且遗留裸露源码 \\ref{fig:old} 需要人工核查。")

    # 3. 植入 100×60 低 DPI 插图（拉宽至 5 英寸 -> 20 DPI）
    doc.add_picture(str(low_res_png), width=Inches(5.0))
    doc.add_paragraph("图 1 低分辨率实验示意图")

    # 4. 构造含两级合并表头的 15 行长表（共 2 行表头 + 13 行数据 = 15 行），故意不设 tblHeader/cantSplit
    doc.add_paragraph("表 1 多模型对比实验结果汇总")
    tbl = doc.add_table(rows=15, cols=4)
    # 首行横向合并两列（形成两级分组表头）
    tbl.cell(0, 0).text = "模型方案"
    tbl.cell(0, 1).merge(tbl.cell(0, 2)).text = "核心精度指标"
    tbl.cell(0, 3).text = "效率指标"
    # 次行纵向合并第 0 列并写子列头
    tbl.cell(0, 0).merge(tbl.cell(1, 0))
    tbl.cell(1, 1).text = "准确率 (%)"
    tbl.cell(1, 2).text = "F1 (%)"
    tbl.cell(1, 3).text = "耗时 (ms)"
    for idx in range(2, 15):
        tbl.cell(idx, 0).text = f"Model-{idx - 1:02d}"
        tbl.cell(idx, 1).text = f"{88.0 + (idx - 2) * 0.5:.1f}"
        tbl.cell(idx, 2).text = f"{87.4 + (idx - 2) * 0.5:.1f}"
        tbl.cell(idx, 3).text = f"{9.2 - (idx - 2) * 0.2:.1f}"

    doc.add_heading("参考文献", level=1)
    doc.add_paragraph("[1] 张三. 学位论文自动排版研究[J]. 计算机学报, 2025, 48(1): 1-12.")

    # 5. 文末插入 10 个多余纯空段落
    for _ in range(10):
        doc.add_paragraph("")

    doc.save(str(path))
    return path


class V440ThesisFixerTests(unittest.TestCase):
    def test_fix_dirty_docx_end_to_end_and_preserve_source(self) -> None:
        """端到端修复 9 类存量顽疾：源文件字节级不变、健康分提升、XML 加固达标且成功写入原生批注。"""
        with tempfile.TemporaryDirectory(prefix="yf-v440-fix-") as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low.png", size=(100, 60))
            src = _build_dirty_thesis_docx(tmp / "dirty_thesis.docx", low_png)
            out = tmp / "fixed_thesis.docx"
            src_hash_before = _sha256(src)

            res = thesis_fixer.fix_docx(src, out, preset="cn-thesis-tsinghua")
            self.assertTrue(res["ok"], res)
            self.assertTrue(out.is_file())
            self.assertEqual(_sha256(src), src_hash_before, "严禁修改源文件！")

            self.assertGreater(res["after"]["score"], res["before"]["score"], res)
            self.assertGreaterEqual(res["errors_fixed"], 2, res)

            action_codes = {a["code"] for a in res["actions_applied"]}
            for expected_code in (
                "fix-page-geometry",
                "fix-page-margins",
                "fix-eastasia-fonts",
                "fix-heading-keep-with-next",
                "fix-table-pagination",
                "fix-duplicate-prefixes",
                "fix-trailing-empty-paragraphs",
            ):
                self.assertIn(expected_code, action_codes, f"缺少预期修复动作 {expected_code}: {action_codes}")

            # 核实输出 DOCX 的版式、字体、表格、标题与文本
            fixed_doc = docx.Document(str(out))
            for sec in fixed_doc.sections:
                self.assertAlmostEqual(sec.page_width.cm, 21.0, delta=0.1)
                self.assertAlmostEqual(sec.page_height.cm, 29.7, delta=0.1)
                self.assertAlmostEqual(sec.top_margin.cm, 2.5, delta=0.05)
                self.assertAlmostEqual(sec.bottom_margin.cm, 2.5, delta=0.05)
                self.assertAlmostEqual(sec.left_margin.cm, 2.5, delta=0.05)
                self.assertAlmostEqual(sec.right_margin.cm, 2.5, delta=0.05)

            full_text = "\n".join(p.text for p in fixed_doc.paragraphs)
            self.assertNotIn("如图图 1", full_text)
            self.assertNotIn("第 1 章 1 ", full_text)
            self.assertIn("如图 1", full_text)
            self.assertIn("第 1 章 绪论与研究背景", full_text)

            # 校验 1-2 级标题均具备 keep_with_next=True
            checked_headings = 0
            for p in fixed_doc.paragraphs:
                sname = (p.style.name or "") if p.style else ""
                if sname.startswith("Heading"):
                    self.assertTrue(p.paragraph_format.keep_with_next, f"标题缺少 keep_with_next: {p.text}")
                    checked_headings += 1
            self.assertGreaterEqual(checked_headings, 2)

            # 校验底层 XML：w:eastAsia、两级表头 w:tblHeader、全表行 w:cantSplit 与 word/comments.xml
            with zipfile.ZipFile(out, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("word/comments.xml", names, "未生成 word/comments.xml 原生审阅批注")
                doc_root = ET.fromstring(zf.read("word/document.xml"))
                comments_root = ET.fromstring(zf.read("word/comments.xml"))

            # 东亚字体绑定核查
            ea_fonts = [
                rf.attrib.get(f"{{{W_NS}}}eastAsia")
                for rf in doc_root.findall(f".//{{{W_NS}}}rFonts")
                if rf.attrib.get(f"{{{W_NS}}}eastAsia")
            ]
            self.assertGreater(len(ea_fonts), 0, "未检测到 w:eastAsia 字体绑定")

            # 表格两级表头 tblHeader + 全行 cantSplit 核查
            tbls = doc_root.findall(f".//{{{W_NS}}}tbl")
            self.assertEqual(len(tbls), 1)
            trs = tbls[0].findall(f"./{{{W_NS}}}tr")
            self.assertEqual(len(trs), 15)
            for hdr_idx in (0, 1):
                tr_pr = trs[hdr_idx].find(f"./{{{W_NS}}}trPr")
                self.assertIsNotNone(tr_pr)
                assert tr_pr is not None
                self.assertEqual(len(tr_pr.findall(f"./{{{W_NS}}}tblHeader")), 1)
            for tr in trs:
                tr_pr = tr.find(f"./{{{W_NS}}}trPr")
                self.assertIsNotNone(tr_pr)
                assert tr_pr is not None
                self.assertGreaterEqual(len(tr_pr.findall(f"./{{{W_NS}}}cantSplit")), 1)

            # 原生批注条数核查
            comment_nodes = comments_root.findall(f"{{{W_NS}}}comment")
            self.assertGreaterEqual(res["comments_added"], 2, res)
            self.assertGreaterEqual(len(comment_nodes), 2)

    def test_refuse_overwrite_source_docx(self) -> None:
        """严禁覆盖原文件：src_docx == out_docx 必须明确抛出 ValueError。"""
        with tempfile.TemporaryDirectory(prefix="yf-v440-no-overwrite-") as td:
            tmp = Path(td)
            src = tmp / "same.docx"
            doc = docx.Document()
            doc.add_paragraph("测试正文段落")
            doc.save(str(src))
            with self.assertRaises(ValueError):
                thesis_fixer.fix_docx(src, src, preset="cn-thesis")

    def test_fix_comparison_html_passes_ui_audit_render_dual_mode(self) -> None:
        """离线前后对比 HTML 报告必须通过 ui_audit 静态 + 浅/深/320px 真渲染门禁（0 Error / 0 Warning）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v440-html-") as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_html.png", size=(100, 60))
            src = _build_dirty_thesis_docx(tmp / "dirty_html.docx", low_png)
            out = tmp / "fixed_html.docx"
            html_out = tmp / "fix_compare.html"

            res = thesis_fixer.fix_docx(
                src,
                out,
                preset="cn-thesis-tsinghua",
                html_out=html_out,
                palette_name="warm-editorial",
            )
            self.assertEqual(res["html_report"], str(html_out.resolve()))
            self.assertTrue(html_out.is_file())

            static_res = ui_audit.audit_paths([html_out])
            self.assertEqual(static_res["error_count"], 0, static_res)
            self.assertEqual(static_res["warning_count"], 0, static_res)

            render_res = ui_audit.audit_rendered_html(html_out, out_dir=tmp / "ui_shots", check_dark=True)
            self.assertEqual(render_res["error_count"], 0, render_res)
            self.assertEqual(render_res["warning_count"], 0, render_res)

    def test_fix_docx_idempotent_second_pass(self) -> None:
        """幂等性测试：对已修复输出的 fixed.docx 再次运行 fix_docx，分数不下降且结构完整。"""
        with tempfile.TemporaryDirectory(prefix="yf-v440-idempotent-") as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_idem.png", size=(100, 60))
            src = _build_dirty_thesis_docx(tmp / "dirty_idem.docx", low_png)
            pass1_out = tmp / "fixed_pass1.docx"
            pass2_out = tmp / "fixed_pass2.docx"

            res1 = thesis_fixer.fix_docx(src, pass1_out, preset="cn-thesis-tsinghua", annotate_manual=False)
            res2 = thesis_fixer.fix_docx(pass1_out, pass2_out, preset="cn-thesis-tsinghua", annotate_manual=False)

            self.assertGreaterEqual(res2["after"]["score"], res1["after"]["score"])
            self.assertEqual(res2["after"]["counts"], res1["after"]["counts"])
            self.assertEqual(len(res2["actions_applied"]), 0, f"二轮修复不应产生多余变更：{res2['actions_applied']}")

    def test_cli_yf_design_paper_fix_passthrough(self) -> None:
        """总入口 v4.4.0 版本、paper-fix 路由注册与子进程 CLI 端到端透传测试。"""
        ver_tuple = tuple(int(p) for p in yf_design.VERSION.split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (4, 4, 0))
        self.assertEqual(yf_design.ROUTES.get("paper-fix"), "thesis_fixer.py")

        cli_script = SCRIPTS / "yf_design.py"
        with tempfile.TemporaryDirectory(prefix="yf-v440-cli-") as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_cli.png", size=(100, 60))
            src = _build_dirty_thesis_docx(tmp / "dirty_cli.docx", low_png)
            dst = tmp / "fixed_cli.docx"
            cmp_html = tmp / "cmp_cli.html"

            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(cli_script),
                    "paper-fix",
                    str(src),
                    "--out",
                    str(dst),
                    "--preset",
                    "cn-thesis-fudan",
                    "--html",
                    str(cmp_html),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["preset"], "cn-thesis-fudan")
            self.assertTrue(dst.is_file())
            self.assertTrue(cmp_html.is_file())

    def test_fix_preserves_existing_images_and_tables(self) -> None:
        """无损保真测试：修复后嵌入式图片数量与全部表格单元格业务文字 100% 完整保留。"""
        with tempfile.TemporaryDirectory(prefix="yf-v440-preserve-") as td:
            tmp = Path(td)
            low_png = _make_low_res_png(tmp / "low_pres.png", size=(100, 60))
            src = _build_dirty_thesis_docx(tmp / "dirty_pres.docx", low_png)
            out = tmp / "fixed_pres.docx"

            src_doc = docx.Document(str(src))
            src_img_count = len(src_doc.inline_shapes)
            src_table_cells = [
                [[c.text.strip() for c in r.cells] for r in t.rows]
                for t in src_doc.tables
            ]

            thesis_fixer.fix_docx(src, out, preset="cn-thesis-tsinghua", annotate_manual=True)

            out_doc = docx.Document(str(out))
            self.assertEqual(len(out_doc.inline_shapes), src_img_count)
            out_table_cells = [
                [[c.text.strip() for c in r.cells] for r in t.rows]
                for t in out_doc.tables
            ]
            self.assertEqual(out_table_cells, src_table_cells)


if __name__ == "__main__":
    unittest.main()
