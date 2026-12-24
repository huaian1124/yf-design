"""yf-design v3.7.0 第一波单测：DOCX 原生审阅批注（w:comment）与高校/期刊母版样式智能探测与映射。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Cm, Pt
from lxml import etree

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder


class V370DocxCommentsTemplateTests(unittest.TestCase):
    def test_add_docx_comments_single_and_incremental(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "base.docx"
            out1 = root / "commented_v1.docx"
            out2 = root / "commented_v2.docx"

            spec = {
                "title": "审阅批注增量追加验证稿",
                "authors": ["林清"],
                "template": "cn-paper",
                "palette": "academic-paper",
                "sections": [
                    {
                        "heading": "1 引言",
                        "paragraphs": [
                            "本文提出一种高精度传感融合方法，并在复杂负载场景下验证了系统的鲁棒性表现。"
                        ],
                    }
                ],
            }
            build_res = docx_builder.build_docx(spec, src)
            self.assertTrue(build_res["ok"], build_res)
            self.assertEqual(build_res["audit"]["comments_count"], 0)
            orig_bytes = src.read_bytes()

            # 严禁覆盖原文件
            with self.assertRaises(ValueError):
                docx_builder.add_docx_comments(src, src, {"高精度": "禁止原地覆盖"})

            # 第一次添加批注
            res1 = docx_builder.add_docx_comments(
                src,
                out1,
                {"高精度": "请补充具体误差上限（单位 mm）。"},
                author="审稿人A",
                initials="RA",
            )
            self.assertTrue(res1["ok"], res1)
            self.assertEqual(res1["comments_applied"], 1)
            self.assertEqual(res1["audit"]["comments_count"], 1)
            self.assertEqual(src.read_bytes(), orig_bytes, "原文件字节不得被修改")

            # 第二次增量追加批注
            res2 = docx_builder.add_docx_comments(
                out1,
                out2,
                [("鲁棒性表现", "建议补充极端扰动工况的对比实验。")],
                author="审稿人B",
                initials="RB",
            )
            self.assertTrue(res2["ok"], res2)
            self.assertEqual(res2["comments_applied"], 1)
            self.assertEqual(res2["audit"]["comments_count"], 2)
            self.assertEqual(src.read_bytes(), orig_bytes, "原文件字节不得被修改")

            # 验证 OOXML 结构合规性
            with zipfile.ZipFile(out2, "r") as zf:
                doc_root = etree.fromstring(zf.read("word/document.xml"))
                comments_root = etree.fromstring(zf.read("word/comments.xml"))
                rels_root = etree.fromstring(zf.read("word/_rels/document.xml.rels"))
                ct_root = etree.fromstring(zf.read("[Content_Types].xml"))

            w_ns = docx_builder.W_NS
            comment_nodes = comments_root.findall(f"{{{w_ns}}}comment")
            self.assertEqual(len(comment_nodes), 2)
            self.assertEqual([c.get(f"{{{w_ns}}}id") for c in comment_nodes], ["0", "1"])

            starts = doc_root.findall(f".//{{{w_ns}}}commentRangeStart")
            ends = doc_root.findall(f".//{{{w_ns}}}commentRangeEnd")
            refs = doc_root.findall(f".//{{{w_ns}}}commentReference")
            self.assertEqual(len(starts), 2)
            self.assertEqual(len(ends), 2)
            self.assertEqual(len(refs), 2)
            for node in (*starts, *ends):
                self.assertEqual(
                    node.getparent().tag,
                    f"{{{w_ns}}}p",
                    "commentRangeStart/commentRangeEnd 必须为 w:p 直接子节点",
                )

            # rels 与 Content_Types 无重复项
            cmt_rels = [
                rel for rel in rels_root.findall(f"{{{docx_builder.REL_NS}}}Relationship")
                if rel.get("Type") == docx_builder.COMMENTS_REL_TYPE
            ]
            self.assertEqual(len(cmt_rels), 1)
            cmt_cts = [
                ov for ov in ct_root.findall(f"{{{docx_builder.CT_NS}}}Override")
                if ov.get("PartName") == "/word/comments.xml"
            ]
            self.assertEqual(len(cmt_cts), 1)

            # 若本机有 LibreOffice，验证带批注的 .docx 可正常经 visual_audit_docx 渲染不报错
            if docx_builder.detect_libreoffice():
                va = docx_builder.visual_audit_docx(out2)
                self.assertTrue(va["ok"], va)
                self.assertGreaterEqual(va["pages"], 1)

    def test_inspect_template_and_build_with_chinese_styles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl_path = root / "university_template.docx"
            out_path = root / "thesis_from_tpl.docx"

            # 构造含自定义中文样式 "标题 1" / "标题 2" 与左 3.2cm 页边距的高校模板
            tpl_doc = Document()
            sec = tpl_doc.sections[0]
            sec.page_width = Cm(21.0)
            sec.page_height = Cm(29.7)
            sec.top_margin = Cm(2.6)
            sec.bottom_margin = Cm(2.4)
            sec.left_margin = Cm(3.2)
            sec.right_margin = Cm(2.5)

            normal_st = tpl_doc.styles["Normal"]
            normal_st.font.name = "Times New Roman"
            normal_st.font.size = Pt(12)
            docx_builder._bind_east_asia_font(normal_st, "Times New Roman", "SimSun")

            h1 = tpl_doc.styles.add_style("标题 1", WD_STYLE_TYPE.PARAGRAPH)
            h1.font.name = "Arial"
            h1.font.size = Pt(16)
            h1.font.bold = True
            docx_builder._bind_east_asia_font(h1, "Arial", "SimHei")

            h2 = tpl_doc.styles.add_style("标题 2", WD_STYLE_TYPE.PARAGRAPH)
            h2.font.name = "Arial"
            h2.font.size = Pt(14)
            h2.font.bold = True
            docx_builder._bind_east_asia_font(h2, "Arial", "SimHei")

            tpl_doc.add_paragraph("模板示例标题", style="标题 1")
            tpl_doc.add_paragraph("模板示例正文，套用时应被清空。")
            tpl_doc.save(tpl_path)

            # 1. inspect_template_docx 探测校验
            profile = docx_builder.inspect_template_docx(tpl_path)
            self.assertTrue(profile["ok"], profile)
            self.assertAlmostEqual(profile["page_width_cm"], 21.0, places=1)
            self.assertAlmostEqual(profile["page_height_cm"], 29.7, places=1)
            self.assertAlmostEqual(profile["margins_cm"]["left"], 3.2, places=1)
            self.assertAlmostEqual(profile["margins_cm"]["top"], 2.6, places=1)
            self.assertEqual(profile["normal_style"], "Normal")
            self.assertEqual(profile["heading_styles"][1], "标题 1")
            self.assertEqual(profile["heading_styles"][2], "标题 2")
            self.assertEqual(profile["fonts"]["标题 1"]["ascii"], "Arial")
            self.assertEqual(profile["fonts"]["标题 1"]["eastAsia"], "SimHei")
            self.assertEqual(profile["fonts"]["Normal"]["eastAsia"], "SimSun")

            # 2. build_docx 套用该母版生成正式论文
            spec = {
                "title": "高校学位论文母版套用测试",
                "authors": ["周远"],
                "template": "cn-paper",
                "palette": "academic-paper",
                "sections": [
                    {
                        "heading": "第一章 绪论",
                        "paragraphs": ["本章介绍研究背景与母版样式保留验证。"],
                        "subsections": [
                            {
                                "heading": "1.1 研究意义",
                                "paragraphs": ["验证二级标题自动映射至模板的中文标题样式。"],
                            }
                        ],
                    }
                ],
            }
            res = docx_builder.build_docx(spec, out_path, template_docx=tpl_path)
            self.assertTrue(res["ok"], res)
            self.assertIsNotNone(res["template_profile"])
            self.assertEqual(res["template_profile"]["heading_styles"][1], "标题 1")

            built_doc = Document(out_path)
            self.assertAlmostEqual(built_doc.sections[0].left_margin.cm, 3.2, places=1)
            para_styles_by_text = {p.text.strip(): (p.style.name if p.style else "") for p in built_doc.paragraphs if p.text.strip()}
            self.assertNotIn("模板示例正文，套用时应被清空。", para_styles_by_text)
            self.assertEqual(para_styles_by_text.get("第一章 绪论"), "标题 1")
            self.assertEqual(para_styles_by_text.get("1.1 研究意义"), "标题 2")
            self.assertEqual(para_styles_by_text.get("本章介绍研究背景与母版样式保留验证。"), "Normal")


if __name__ == "__main__":
    unittest.main()
