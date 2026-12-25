"""yf-design v4.2.0 M3 验收测试：DOCX/PDF 长表跨页出版加固 + 24 子命令总入口 + showcase v4.2 全链路。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder
import pdf_builder
import ui_audit
import yf_design

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _make_longtable_spec(row_count: int) -> dict:
    rows = [
        [f"Model-{i:02d}", round(85.0 + (i % 12) * 0.85, 2), round(84.2 + (i % 12) * 0.88, 2), round(9.5 - (i % 9) * 0.55, 2)]
        for i in range(1, row_count + 1)
    ]
    return {
        "template": "cn-paper",
        "title": "跨页长表出版级排版与分页续表验收论文",
        "authors": ["测试作者"],
        "affiliation": "视觉与出版工程实验室",
        "abstract": "本文验证长表跨页自动重复两级分组表头、防单行拦腰劈裂以及标题正文孤寡行控制。",
        "keywords": ["长表跨页", "分组表头", "孤寡行控制"],
        "sections": [
            {
                "heading": "1 引言与实验设置",
                "level": 1,
                "paragraphs": [
                    "本节介绍长表跨页测试的实验配置与评价维度，确保正文段落开启孤寡行控制。",
                    "所有实验数据均在统一基准条件下采集并按规范输出为学术三线表。",
                ],
                "subsections": [
                    {
                        "heading": "1.1 数据集与对比指标",
                        "level": 2,
                        "paragraphs": [
                            "指标涵盖分类准确率、F1 分数以及单样本推理耗时三个核心维度。",
                        ],
                        "subsections": [
                            {
                                "heading": "1.1.1 统计口径说明",
                                "level": 3,
                                "paragraphs": [
                                    "全部数值保留两位小数，推理耗时单位为毫秒。",
                                ],
                            }
                        ],
                    }
                ],
            },
            {
                "heading": "2 全量实验结果与跨页长表",
                "level": 1,
                "paragraphs": [
                    "表 1 汇总了全部候选模型在统一测试集上的综合指标对比。",
                ],
                "tables": [
                    {
                        "caption": "表 1  多模型综合性能全量对比长表",
                        "header_groups": [
                            {"label": "", "span": 1},
                            {"label": "精度指标", "span": 2},
                            {"label": "效率指标", "span": 1},
                        ],
                        "headers": ["模型编号", "准确率 (%)", "F1 分数 (%)", "推理耗时 (ms)"],
                        "rows": rows,
                        "note": "全部指标在相同测试环境测得，用于验证长表跨页重复两级表头。",
                    }
                ],
            },
        ],
    }


class V420LongtablePublishingTests(unittest.TestCase):
    def test_docx_longtable_xml_headers_cant_split_and_orphan_guards(self) -> None:
        from docx import Document

        spec = _make_longtable_spec(38)
        with tempfile.TemporaryDirectory(prefix="yf-v420-docx-") as td:
            out_docx = Path(td) / "longtable_paper.docx"
            res = docx_builder.build_docx(spec, out_docx)
            self.assertTrue(res["ok"], res)
            self.assertTrue(out_docx.is_file() and out_docx.stat().st_size > 0)

            with zipfile.ZipFile(out_docx, "r") as zf:
                root = ET.fromstring(zf.read("word/document.xml"))

            tables = root.findall(f".//{{{W_NS}}}tbl")
            target_tbl = None
            for tbl in tables:
                if len(tbl.findall(f"./{{{W_NS}}}tr")) == 40:
                    target_tbl = tbl
                    break
            self.assertIsNotNone(target_tbl, "未找到含 2 行表头 + 38 行数据的 40 行长表")
            assert target_tbl is not None
            trs = target_tbl.findall(f"./{{{W_NS}}}tr")
            self.assertEqual(len(trs), 40)

            # 第 0 行（分组表头）与第 1 行（列头）均须包含恰好 1 个 <w:tblHeader/>
            for hdr_idx in (0, 1):
                tr_pr = trs[hdr_idx].find(f"./{{{W_NS}}}trPr")
                self.assertIsNotNone(tr_pr, f"表头第 {hdr_idx} 行缺少 w:trPr")
                assert tr_pr is not None
                tbl_headers = tr_pr.findall(f"./{{{W_NS}}}tblHeader")
                self.assertEqual(len(tbl_headers), 1, f"表头第 {hdr_idx} 行应恰好有 1 个 w:tblHeader")

            # 数据行不应带 w:tblHeader
            for data_idx in range(2, 40):
                tr_pr = trs[data_idx].find(f"./{{{W_NS}}}trPr")
                self.assertIsNotNone(tr_pr, f"数据第 {data_idx} 行缺少 w:trPr")
                assert tr_pr is not None
                self.assertEqual(len(tr_pr.findall(f"./{{{W_NS}}}tblHeader")), 0)

            # 全部 40 行（2 表头 + 38 数据行）均须包含 <w:cantSplit/>
            for row_idx, tr in enumerate(trs):
                tr_pr = tr.find(f"./{{{W_NS}}}trPr")
                self.assertIsNotNone(tr_pr, f"第 {row_idx} 行缺少 w:trPr")
                assert tr_pr is not None
                self.assertGreaterEqual(
                    len(tr_pr.findall(f"./{{{W_NS}}}cantSplit")),
                    1,
                    f"第 {row_idx} 行缺少 w:cantSplit",
                )

            # 校验 1-3 级章节标题 keep_with_next=True，正文段落 widow_control=True
            doc = Document(str(out_docx))
            heading_checked = 0
            body_checked = 0
            for p in doc.paragraphs:
                txt = p.text.strip()
                if not txt:
                    continue
                style_name = (p.style.name or "") if p.style else ""
                if style_name.startswith("Heading"):
                    self.assertTrue(p.paragraph_format.keep_with_next, f"标题缺少 keep_with_next: {txt}")
                    heading_checked += 1
                elif txt in (
                    "本节介绍长表跨页测试的实验配置与评价维度，确保正文段落开启孤寡行控制。",
                    "指标涵盖分类准确率、F1 分数以及单样本推理耗时三个核心维度。",
                    "全部数值保留两位小数，推理耗时单位为毫秒。",
                    "表 1 汇总了全部候选模型在统一测试集上的综合指标对比。",
                ):
                    self.assertTrue(p.paragraph_format.widow_control, f"正文缺少 widow_control: {txt}")
                    body_checked += 1
            self.assertGreaterEqual(heading_checked, 4)
            self.assertGreaterEqual(body_checked, 4)

    def test_pdf_longtable_real_pagination_repeats_two_level_headers(self) -> None:
        import pymupdf

        spec = _make_longtable_spec(45)
        with tempfile.TemporaryDirectory(prefix="yf-v420-pdf-") as td:
            out_pdf = Path(td) / "longtable_paper.pdf"
            res = pdf_builder.build_paper_pdf(spec, out_pdf)
            self.assertTrue(res["ok"], res)
            self.assertTrue(out_pdf.is_file() and out_pdf.stat().st_size > 0)

            doc = pymupdf.open(str(out_pdf))
            try:
                self.assertGreaterEqual(len(doc), 2, f"45 行长表 PDF 应至少分页为 2 页，实际 {len(doc)} 页")
                page2 = doc[1]
                p2_height = float(page2.rect.height)
                # 仅抽取第 2 页顶部 30% 区域文本，严格验证重复渲染的两级表头位于续页顶部
                top_clip = pymupdf.Rect(0, 0, float(page2.rect.width), p2_height * 0.30)
                top_text = page2.get_text("text", clip=top_clip)
                for expected_tok in ("精度指标", "效率指标", "模型编号", "准确率 (%)", "F1 分数 (%)", "推理耗时 (ms)"):
                    self.assertIn(
                        expected_tok,
                        top_text,
                        f"第 2 页顶部未重复渲染表头文本 {expected_tok!r}；实际顶部文本：\n{top_text}",
                    )
            finally:
                doc.close()


class V420CliAndShowcaseTests(unittest.TestCase):
    def test_cli_24_subcommands_and_compose_paper_audit_passthrough(self) -> None:
        cli_script = SCRIPTS / "yf_design.py"

        ver_tuple = tuple(int(p) for p in yf_design.VERSION.split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (4, 2, 0))
        self.assertGreaterEqual(len(yf_design.ROUTES), 23, f"ROUTES 应不少于 23 项（+1 showcase 共 24+ 项），实际：{len(yf_design.ROUTES)}")
        self.assertEqual(yf_design.ROUTES.get("compose"), "figure_composer.py")
        self.assertEqual(yf_design.ROUTES.get("paper-audit"), "thesis_audit.py")

        proc_help = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "--help"],
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(proc_help.returncode, 0, proc_help.stderr)
        for token in (yf_design.VERSION, "compose", "paper-audit", "showcase"):
            self.assertIn(token, proc_help.stdout)

        proc_compose = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "compose", "--list-journals"],
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc_compose.returncode, 0, proc_compose.stderr)
        self.assertIn("nature-double", proc_compose.stdout)

        proc_audit = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "paper-audit", "--help"],
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc_audit.returncode, 0, proc_audit.stderr)

    def test_showcase_v420_end_to_end(self) -> None:
        cli_script = SCRIPTS / "yf_design.py"
        with tempfile.TemporaryDirectory(prefix="yf-v420-showcase-") as td:
            out_dir = Path(td) / "demo_v420"
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli_script), "showcase", str(out_dir), "--skip-latex-compile", "--json"],
                capture_output=True,
                encoding="utf-8",
                timeout=150,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"], data)

            artifacts = data["artifacts"]
            for key in (
                "docx",
                "pdf",
                "latex_tex",
                "xlsx",
                "booktabs_tex",
                "brand_svg",
                "qr_svg",
                "poster_html",
                "poster_png",
                "composite_png",
                "composite_pdf",
                "poster_studio_html",
                "paper_audit_html",
                "paper_audit_json",
            ):
                self.assertIn(key, artifacts, f"artifacts 缺少键 {key}")
                p = Path(artifacts[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"缺失或空产物 {key}: {p}")

            audit_payload = json.loads(Path(artifacts["paper_audit_json"]).read_text(encoding="utf-8"))
            self.assertEqual(audit_payload.get("error_count"), 0, audit_payload)
            self.assertTrue(audit_payload.get("ok"), audit_payload)

            review_html = Path(data["review_html"])
            paper_audit_html = Path(artifacts["paper_audit_html"])
            ui_res = ui_audit.audit_paths([paper_audit_html, review_html])
            self.assertEqual(ui_res["error_count"], 0, ui_res)


if __name__ == "__main__":
    unittest.main()
