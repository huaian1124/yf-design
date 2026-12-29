"""yf-design v3.4.0 第一波单测：Markdown 围栏代码块与子图复制、DOCX 行内公式/富文本/cn-thesis/代码块/反向抽取、PDF 离线公式/代码块/抽取/中文水印。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder
import paper_ingest
import pdf_builder


class V340DocPdfTests(unittest.TestCase):
    def test_markdown_fenced_code_blocks_and_inline_rich_text_parse(self) -> None:
        md = """---
title: 代码与公式混合解析测试
authors:
  - 张三
template: cn-thesis
---

## 1 方法

当学习率设为 $\\eta = 0.01$ 时，使用 `AdamW` 优化器可获得 **显著** 且 *稳定* 的收敛。
```python
def step(x, lr=0.01):
    return x - lr * grad(x)
```
后续段落继续说明价格区间 $5 - $10 不应被误判为公式。
"""
        spec = paper_ingest.parse_markdown_paper(md)
        self.assertEqual(spec["template"], "cn-thesis")
        self.assertEqual(len(spec["sections"]), 1)
        sec = spec["sections"][0]
        self.assertEqual(len(sec["paragraphs"]), 2)
        self.assertIn("$\\eta = 0.01$", sec["paragraphs"][0])
        self.assertIn("$5 - $10", sec["paragraphs"][1])
        self.assertEqual(len(sec.get("code_blocks", [])), 1)
        cb = sec["code_blocks"][0]
        self.assertEqual(cb["lang"], "python")
        self.assertIn("    return x - lr * grad(x)", cb["code"])

    def test_docx_inline_omml_currency_guard_lru_cache_and_code_block(self) -> None:
        # 1. 验证 LRU 缓存返回独立深拷贝，同一公式多次插入不会移走已有节点
        el1 = docx_builder._latex_to_omml_element(r"\alpha + \beta")
        el2 = docx_builder._latex_to_omml_element(r"\alpha + \beta")
        self.assertIsNot(el1, el2)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = {
                "title": "行内公式与代码块验证",
                "template": "cn-paper",
                "sections": [
                    {
                        "heading": "1 公式与富文本",
                        "paragraphs": [
                            "设输入为 $x_i \\in \\mathbb{R}$，重复出现 $x_i \\in \\mathbb{R}$，"
                            "采用 `quantize()` 与 **动态剪枝** 及 *轻量化* 策略，单价仅 $5 - $10（或 $5-$10）。",
                        ],
                        "bullets": [
                            "核心目标：最小化 $\\lambda \\|W\\|_2^2$ 并保持 `INT8` 精度。",
                        ],
                        "code_blocks": [
                            {
                                "lang": "python",
                                "caption": "量化核心伪代码",
                                "code": "def quantize(x, scale):\n    return round(x / scale)",
                            }
                        ],
                    }
                ],
            }
            out_docx = root / "rich.docx"
            res = docx_builder.build_docx(spec, out_docx)
            self.assertTrue(res["ok"], res)
            # 2 个重复段落行内公式 + 1 个列表项行内公式 = 3 个原生 <m:oMath>；货币金额 $5 - $10 / $5-$10 不应产生额外 oMath
            self.assertEqual(res["audit"]["omml_equations"], 3)

            with zipfile.ZipFile(out_docx, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("Consolas", doc_xml)
            self.assertIn("$5 - $10", doc_xml)
            self.assertIn("PYTHON · 量化核心伪代码", doc_xml)
            self.assertIn("def quantize(x, scale):", doc_xml)

            # 反向抽取验证（含 Heading 大纲、拼接 .//m:t 公式文本与表格摘要）
            ext = docx_builder.extract_docx(out_docx)
            self.assertTrue(ext["ok"])
            self.assertEqual(len(ext["sections"]), 1)
            self.assertEqual(ext["sections"][0]["heading"], "1 公式与富文本")
            joined = "\n".join(ext["paragraphs"])
            self.assertIn("$5 - $10", joined)
            self.assertIn("$5-$10", joined)
            self.assertIn("quantize()", joined)
            # 确认公式文本未丢失（无论是 Pandoc 还是回退路径，公式变量均保留在 m:t 中）
            self.assertTrue("W" in joined and "x" in joined, joined)
            self.assertGreaterEqual(len(ext["tables"]), 1)

            # CLI extract 子命令验证
            ext_json = root / "extracted.json"
            rc = docx_builder.main(["extract", str(out_docx), "--out", str(ext_json)])
            self.assertEqual(rc, 0)
            loaded = json.loads(ext_json.read_text(encoding="utf-8"))
            self.assertTrue(loaded["ok"])
            self.assertEqual(loaded["sections"][0]["heading"], "1 公式与富文本")

    def test_docx_cn_thesis_multi_section_page_numbers_and_bilingual_abstract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = {
                "title": "基于边缘智能的精密传感系统研究",
                "subtitle": "硕士学位论文",
                "authors": ["陈一"],
                "affiliation": "信息与通信工程学院",
                "date": "2026年12月",
                "template": "cn-thesis",
                "abstract": "本文研究了低功耗边缘传感融合架构与实时调度方法。",
                "keywords": ["边缘智能", "传感融合"],
                "abstract_en": "This thesis investigates a low-power edge sensor fusion architecture.",
                "keywords_en": ["Edge Intelligence", "Sensor Fusion"],
                "sections": [
                    {
                        "heading": "第 1 章 绪论",
                        "paragraphs": ["随着物联网节点的普及，端侧智能处理需求持续增长。"],
                        "subsections": [
                            {
                                "heading": "1.1 研究背景",
                                "paragraphs": ["本节回顾典型低功耗感知算法。"],
                            }
                        ],
                    }
                ],
            }
            out_docx = root / "thesis.docx"
            res = docx_builder.build_docx(spec, out_docx)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["template"], "cn-thesis")

            with zipfile.ZipFile(out_docx, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn('w:fmt="upperRoman"', doc_xml)
            self.assertIn('w:fmt="decimal"', doc_xml)
            self.assertIn('w:start="1"', doc_xml)
            self.assertIn("TOC \\o", doc_xml)
            self.assertIn("Abstract: ", doc_xml)
            self.assertIn("Keywords: ", doc_xml)
            self.assertIn("SimSun", doc_xml)

            ext = docx_builder.extract_docx(out_docx)
            self.assertEqual(ext["stats"]["section_breaks"], 3)
            headings = [s["heading"] for s in ext["sections"]]
            self.assertIn("目录", headings)
            self.assertIn("第 1 章 绪论", headings)
            self.assertIn("1.1 研究背景", headings)

    def test_pdf_offline_math_html_code_block_extract_and_chinese_stamp(self) -> None:
        # 1. 离线数学 HTML 渲染校验
        expr = r"L = \frac{1}{N} \sum_{i=1}^{N} \sqrt{(y_i - \hat{y}_i)^2} + \lambda \|W\|_2^2 + \mathrm{reg}(\theta)"
        math_html = pdf_builder._latex_to_math_html(expr)
        self.assertTrue("math-frac" in math_html or "<mfrac>" in math_html, math_html)
        self.assertTrue("math-sqrt" in math_html or "<msqrt>" in math_html, math_html)
        self.assertIn("∑", math_html)
        self.assertIn("λ", math_html)
        self.assertIn("θ", math_html)
        self.assertNotIn(r"\frac", math_html)
        self.assertNotIn(r"\sum", math_html)
        self.assertNotIn(r"\lambda", math_html)

        inline = pdf_builder._render_inline_html(
            "参数 $\\alpha \\leq \\beta$，调用 `run()`，强调 **关键** 与 *细节*，价格 $5 - $10。"
        )
        self.assertIn('<span class="math-inline">', inline)
        self.assertIn("α", inline)
        self.assertIn("≤", inline)
        self.assertIn('<code class="inline-code">run()</code>', inline)
        self.assertIn("<strong>关键</strong>", inline)
        self.assertIn("<em>细节</em>", inline)
        self.assertIn("$5 - $10", inline)

        # 2. 真实 PDF 生成、代码块渲染、extract_pdf 与中文 stamp_pdf 验证
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = {
                "title": "离线公式与中文水印实测文档",
                "authors": ["林二"],
                "affiliation": "计算成像实验室",
                "date": "2026年12月",
                "abstract": "验证无 CDN 数学排版、代码块与 PDF 文本抽取和中文水印叠加。",
                "keywords": ["离线公式", "PDF 水印"],
                "sections": [
                    {
                        "heading": "1 实验与实现",
                        "paragraphs": [
                            "损失函数满足 $\\Delta = \\frac{a}{b}$ 且使用 `pymupdf` 完成 **离线** 渲染。",
                        ],
                        "equations": [{"expr": expr, "number": "1"}],
                        "code_blocks": [
                            {
                                "lang": "python",
                                "caption": "推理示例",
                                "code": "for step in range(3):\n    loss = forward(step)",
                            }
                        ],
                    }
                ],
            }
            pdf_out = root / "paper.pdf"
            built = pdf_builder.build_paper_pdf(spec, pdf_out, base_dir=root)
            self.assertTrue(built["ok"], built)
            html_content = Path(built["html"]).read_text(encoding="utf-8")
            self.assertIn("math-frac", html_content)
            self.assertIn('<pre class="code-block"><code>', html_content)
            self.assertNotIn(r"\frac", html_content)

            # extract_pdf 实测
            ext = pdf_builder.extract_pdf(pdf_out, start_page=1, end_page=1)
            self.assertTrue(ext["ok"])
            self.assertGreaterEqual(ext["pages"], 1)
            self.assertEqual(len(ext["texts"]), 1)
            self.assertIn("离线公式与中文水印实测文档", ext["texts"][0]["text"])
            self.assertIn("forward(step)", ext["texts"][0]["text"])

            # stamp_pdf 中文水印实测（且绝不覆盖原文件）
            orig_bytes = pdf_out.read_bytes()
            with self.assertRaises(ValueError):
                pdf_builder.stamp_pdf(pdf_out, pdf_out, text="内部审阅稿")

            stamped_pdf = root / "paper_stamped.pdf"
            st = pdf_builder.stamp_pdf(pdf_out, stamped_pdf, text="内部评审稿", mode="diagonal", opacity=0.16)
            self.assertTrue(st["ok"], st)
            self.assertTrue(stamped_pdf.is_file())
            self.assertEqual(pdf_out.read_bytes(), orig_bytes, "水印输出不得覆盖原 PDF")
            st_insp = pdf_builder.inspect_pdf(stamped_pdf)
            self.assertTrue(st_insp["ok"], st_insp)
            st_ext = pdf_builder.extract_pdf(stamped_pdf)
            self.assertIn("内部评审稿", st_ext["texts"][0]["text"])


if __name__ == "__main__":
    unittest.main()
