"""yf-design v3.8.0 第一波单测：存量 Word/PDF 反向导入翻新闭环、三端学术高频块（有序列表/定理算法框/表底注脚）与 DOCX 跨 Run 修订/批注。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from docx import Document
from lxml import etree
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder
import latex_builder
import paper_ingest
import pdf_builder


class V380RoundtripBlocksCrossrunTests(unittest.TestCase):
    def test_docx_and_pdf_reverse_import_and_renovation_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img_path = root / "exp_curve.png"
            Image.new("RGB", (360, 220), (31, 78, 121)).save(img_path)

            src_spec = {
                "title": "多模态自适应控制翻新测试论文",
                "authors": ["陈思远"],
                "affiliation": "自动化与智能系统实验室",
                "date": "2026年12月",
                "template": "cn-paper",
                "palette": "academic-paper",
                "sections": [
                    {
                        "heading": "1 系统建模",
                        "paragraphs": [
                            "前序段落说明系统状态方程满足 $x_{k+1} = A x_k + B u_k$ 关系。"
                        ],
                        "equations": [
                            {"expr": r"J = \sum_{k=0}^{N} (x_k^T Q x_k + u_k^T R u_k)", "number": "1", "label": "eq:cost"}
                        ],
                        "tables": [
                            {
                                "caption": "表 1 关键参数配置",
                                "headers": ["参数", "数值", "单位"],
                                "rows": [
                                    ["采样周期", 10, "ms"],
                                    ["权重系数", 0.85, "-"],
                                ],
                            }
                        ],
                    },
                    {
                        "heading": "2 实验验证",
                        "paragraphs": ["后序段落位于表格之后，用于验证块级顺序严格保持。"],
                        "ordered_bullets": ["配置实验平台参数", "采集闭环响应波形"],
                        "bullets": ["稳态误差低于 1%"],
                        "figures": [
                            {"path": str(img_path), "caption": "图 1 闭环响应曲线", "label": "fig:resp"}
                        ],
                    },
                ],
            }

            # 1. 先产出真实 DOCX 与 PDF
            src_docx = root / "legacy.docx"
            src_pdf = root / "legacy.pdf"
            d_build = docx_builder.build_docx(src_spec, src_docx)
            self.assertTrue(d_build["ok"], d_build)
            p_build = pdf_builder.build_paper_pdf(src_spec, src_pdf, base_dir=root)
            self.assertTrue(p_build["ok"], p_build)

            # 2. 反向导入 DOCX -> Markdown，校验块顺序、公式、表格与图片抽出
            docx_md = root / "imported_docx" / "renovate_docx.md"
            imp_docx = paper_ingest.import_docx_to_markdown(src_docx, docx_md)
            self.assertTrue(imp_docx["ok"], imp_docx)
            self.assertGreaterEqual(imp_docx["sections"], 2)
            self.assertGreaterEqual(imp_docx["tables"], 1)
            self.assertGreaterEqual(imp_docx["equations"], 1)
            self.assertGreaterEqual(len(imp_docx["assets"]), 1)
            for asset_p in imp_docx["assets"]:
                self.assertTrue(Path(asset_p).is_file(), asset_p)

            docx_md_text = docx_md.read_text(encoding="utf-8")
            self.assertTrue(docx_md_text.startswith("---\n"))
            self.assertIn("title:", docx_md_text)
            self.assertIn("$", docx_md_text)
            self.assertIn("| 参数 | 数值 | 单位 |", docx_md_text)
            self.assertIn("![图 1](assets/", docx_md_text)
            # 严格验证文档真实块顺序：前序段落 < 表格 < 二级标题 2 实验验证 < 后序段落
            pos_pre = docx_md_text.index("前序段落说明")
            pos_tbl = docx_md_text.index("| 参数 | 数值 | 单位 |")
            pos_sec2 = docx_md_text.index("## 2 实验验证")
            pos_post = docx_md_text.index("后序段落位于表格之后")
            self.assertTrue(pos_pre < pos_tbl < pos_sec2 < pos_post)

            # 3. 反向导入 PDF -> Markdown，校验字号中位数、标题识别与图片抽出
            pdf_md = root / "imported_pdf" / "renovate_pdf.md"
            imp_pdf = paper_ingest.import_pdf_to_markdown(src_pdf, pdf_md)
            self.assertTrue(imp_pdf["ok"], imp_pdf)
            self.assertGreaterEqual(imp_pdf["pages"], 1)
            self.assertGreater(imp_pdf["body_size"], 6.0)
            self.assertGreaterEqual(len(imp_pdf["assets"]), 1)
            for asset_p in imp_pdf["assets"]:
                self.assertTrue(Path(asset_p).is_file(), asset_p)

            pdf_md_text = pdf_md.read_text(encoding="utf-8")
            self.assertTrue(pdf_md_text.startswith("---\n"))
            self.assertIn("![图 1](assets/", pdf_md_text)

            # 4. 将两份导出的 Markdown 直接喂给 compile_markdown_paper 验证端到端翻新成功
            ren_docx_res = paper_ingest.compile_markdown_paper(
                docx_md,
                root / "dist_from_docx",
                targets=("docx", "pdf"),
            )
            self.assertTrue(ren_docx_res["ok"], ren_docx_res)
            self.assertTrue(Path(ren_docx_res["outputs"]["docx"]["output"]).is_file())
            self.assertTrue(Path(ren_docx_res["outputs"]["pdf"]["output"]).is_file())

            ren_pdf_res = paper_ingest.compile_markdown_paper(
                pdf_md,
                root / "dist_from_pdf",
                targets=("docx", "pdf"),
            )
            self.assertTrue(ren_pdf_res["ok"], ren_pdf_res)
            self.assertTrue(Path(ren_pdf_res["outputs"]["docx"]["output"]).is_file())
            self.assertTrue(Path(ren_pdf_res["outputs"]["pdf"]["output"]).is_file())

    def test_academic_blocks_three_targets_and_five_latex_templates(self) -> None:
        engine, _ = latex_builder.detect_tex_engine()
        self.assertIsNotNone(engine, "本机未检测到 Tectonic/XeLaTeX 编译器，无法执行真编译验收")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            md_path = root / "blocks_paper.md"
            md_path.write_text(
                """---
title: 学术高频块三端对齐与五模板真编译验证
authors:
  - 林衡
affiliation: 计算数学与控制研究所
date: 2026年12月
template: cn-paper
latex_template: cn-article
palette: academic-paper
abstract: 验证有序列表、定理/引理/算法/提示框、交叉引用与三线表表底注脚在 DOCX、PDF 与五套 LaTeX 模板中的一致输出。
keywords:
  - 定理框
  - 算法框
  - 表底注脚
---

## 1 理论分析与算法设计

由@thm:conv 与@lem:bound 可知系统全局一致有界；具体迭代流程见@alg:opt，补充细节见@note:impl，性能统计见@tab:perf。

1. 初始化状态估计与协方差矩阵。
2. 在线更新自适应增益并执行状态校正。
3. 判定收敛阈值并输出最优控制律。

:::theorem title="全局收敛性" label="thm:conv"
若步长序列满足 $\\alpha_k > 0$ 且 $\\sum \\alpha_k^2 < \\infty$，则迭代序列以概率 1 收敛至不动点。
:::

:::lemma title="梯度有界引理" label="lem:bound"
在紧凑集合上目标函数梯度范数存在上界 $L > 0$。
:::

:::algorithm title="自适应梯度更新" label="alg:opt"
输入：初始参数 $\\theta_0$，学习率 $\\eta$。
步骤 1：计算小批量梯度 $g_t$。
步骤 2：更新 $\\theta_{t+1} = \\theta_t - \\eta g_t$ 并返回结果。
:::

:::note title="实现说明" label="note:impl"
实验均采用双精度浮点运算以消除累积舍入误差。
:::

<!-- caption: 不同算法配置的性能对比 {#tab:perf} -->
| 方案 | 迭代步数 | 误差 |
| :--- | ---: | ---: |
| 基线方法 | 120 | 0.042 |
| 本文算法 | 68 | 0.011 |
<!-- note: 所有结果均为 5 次独立随机种子运行的平均值。 -->
""",
                encoding="utf-8",
            )

            # 1. 解析校验
            parsed = paper_ingest.parse_markdown_paper(md_path.read_text(encoding="utf-8"))
            sec0 = parsed["sections"][0]
            self.assertEqual(len(sec0.get("ordered_bullets", [])), 3)
            self.assertEqual(len(sec0.get("callouts", [])), 4)
            self.assertEqual([c["kind"] for c in sec0["callouts"]], ["theorem", "lemma", "algorithm", "note"])
            self.assertEqual(sec0["callouts"][0]["label"], "thm:conv")
            self.assertEqual(sec0["callouts"][2]["label"], "alg:opt")
            self.assertEqual(sec0["tables"][0].get("note"), "所有结果均为 5 次独立随机种子运行的平均值。")

            # 2. 三端编译校验
            out_dir = root / "dist"
            res = paper_ingest.compile_markdown_paper(
                md_path,
                out_dir,
                targets=("docx", "pdf", "latex"),
            )
            self.assertTrue(res["ok"], res)

            # A. DOCX 校验
            docx_out = Path(res["outputs"]["docx"]["output"])
            docx_ext = docx_builder.extract_docx(docx_out)
            joined_docx = "\n".join(docx_ext["paragraphs"])
            self.assertIn("定理 1", joined_docx)
            self.assertIn("引理 1", joined_docx)
            self.assertIn("算法 1", joined_docx)
            self.assertIn("说明 1", joined_docx)
            self.assertIn("注：所有结果均为 5 次独立随机种子运行的平均值。", joined_docx)
            self.assertIn("初始化状态估计与协方差矩阵。", joined_docx)
            with zipfile.ZipFile(docx_out, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("ListNumber", doc_xml)
            self.assertIn("全局收敛性", doc_xml)
            self.assertIn("自适应梯度更新", doc_xml)

            # B. PDF HTML 校验
            html_text = Path(res["outputs"]["pdf"]["html"]).read_text(encoding="utf-8")
            self.assertIn("<ol><li>初始化状态估计与协方差矩阵。</li>", html_text)
            self.assertIn('<a class="xref-link" href="#xref-thm-conv">定理 1</a>', html_text)
            self.assertIn('<a class="xref-link" href="#xref-alg-opt">算法 1</a>', html_text)
            self.assertIn('<div class="callout-box" data-kind="theorem" id="xref-thm-conv">', html_text)
            self.assertIn('<div class="callout-box" data-kind="algorithm" id="xref-alg-opt">', html_text)
            self.assertIn('<div class="tbl-note">注：所有结果均为 5 次独立随机种子运行的平均值。</div>', html_text)

            # C. LaTeX 校验（默认 cn-article + 其余 4 套模板全部真编译！）
            tex_text = Path(res["outputs"]["latex"]["generate"]["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\begin{enumerate}", tex_text)
            self.assertIn(r"定理~\ref{thm:conv}", tex_text)
            self.assertIn(r"算法~\ref{alg:opt}", tex_text)
            self.assertIn(r"\label{thm:conv}", tex_text)
            self.assertIn(r"\label{alg:opt}", tex_text)
            self.assertEqual(res["outputs"]["latex"]["generate"]["lint"]["warnings"], [])
            self.assertTrue(res["outputs"]["latex"]["build"]["ok"], res["outputs"]["latex"]["build"])

            for tpl in ("cn-thesis", "ieee", "acm", "arxiv"):
                tpl_dir = root / f"tex_{tpl}"
                gen_r = latex_builder.generate_latex_project(parsed, tpl_dir, template=tpl)
                self.assertTrue(gen_r["ok"], f"{tpl} lint failed: {gen_r}")
                self.assertEqual(gen_r["lint"]["warnings"], [], f"{tpl} warnings: {gen_r['lint']}")
                bld_r = latex_builder.compile_latex(Path(gen_r["tex"]))
                self.assertTrue(bld_r["ok"], f"{tpl} compile failed: {bld_r}")
                self.assertTrue(Path(bld_r["output"]).is_file())

    def test_cross_run_revision_and_comments_preserve_formatting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_docx = root / "split_runs.docx"
            rev_docx = root / "split_runs_revised.docx"
            cmt_docx = root / "split_runs_commented.docx"

            # 手工构造单个段落中被故意拆分为 3 个不同样式 <w:r> 的目标词 "自适应融合控制"
            doc = Document()
            normal = doc.styles["Normal"]
            docx_builder._bind_east_asia_font(normal, "Times New Roman", "SimSun")
            p = doc.add_paragraph()
            r0 = p.add_run("前文说明，")
            r1 = p.add_run("自适")
            r2 = p.add_run("应融")
            r2.bold = True
            r3 = p.add_run("合控制")
            r3.italic = True
            r4 = p.add_run("适用于高动态工况。")
            for r in (r0, r1, r2, r3, r4):
                docx_builder._bind_east_asia_font(r, "Times New Roman", "SimSun")
            doc.save(src_docx)

            # 1. 跨 Run 修订测试
            rev_res = docx_builder.patch_docx_with_revision(
                src_docx,
                rev_docx,
                {"自适应融合控制": "鲁棒非线性控制"},
                author="审稿专家",
            )
            self.assertTrue(rev_res["ok"], rev_res)
            self.assertEqual(rev_res["revisions_applied"], 1)
            self.assertEqual(rev_res["audit"]["tracked_changes"]["del"], 1)
            self.assertEqual(rev_res["audit"]["tracked_changes"]["ins"], 1)

            with zipfile.ZipFile(rev_docx, "r") as zf:
                rev_root = etree.fromstring(zf.read("word/document.xml"))
            w_ns = docx_builder.W_NS
            del_texts = "".join(dt.text or "" for dt in rev_root.findall(f".//{{{w_ns}}}delText"))
            ins_texts = "".join(t.text or "" for ins in rev_root.findall(f".//{{{w_ns}}}ins") for t in ins.findall(f".//{{{w_ns}}}t"))
            self.assertEqual(del_texts, "自适应融合控制")
            self.assertEqual(ins_texts, "鲁棒非线性控制")

            # 2. 跨 Run 批注测试（必须保留中间 run 的加粗格式 <w:b/>）
            cmt_res = docx_builder.add_docx_comments(
                src_docx,
                cmt_docx,
                {"自适应融合控制": "请补充此处跨样式术语的数学定义。"},
                author="审稿专家",
                initials="RE",
            )
            self.assertTrue(cmt_res["ok"], cmt_res)
            self.assertEqual(cmt_res["comments_applied"], 1)
            self.assertEqual(cmt_res["audit"]["comments_count"], 1)

            with zipfile.ZipFile(cmt_docx, "r") as zf:
                cmt_root = etree.fromstring(zf.read("word/document.xml"))
            para_el = cmt_root.find(f".//{{{w_ns}}}p")
            self.assertIsNotNone(para_el)
            children = list(para_el)
            start_idx = next(i for i, c in enumerate(children) if c.tag == f"{{{w_ns}}}commentRangeStart")
            end_idx = next(i for i, c in enumerate(children) if c.tag == f"{{{w_ns}}}commentRangeEnd")
            between = children[start_idx + 1 : end_idx]
            self.assertEqual(len(between), 3, "跨 3 个 run 的批注范围应保留全部 3 个原始 run")
            between_text = "".join(t.text or "" for el in between for t in el.findall(f"{{{w_ns}}}t"))
            self.assertEqual(between_text, "自适应融合控制")
            # 验证中间 run（"应融"）保留了加粗 <w:b/>
            mid_rpr = between[1].find(f"{{{w_ns}}}rPr")
            self.assertIsNotNone(mid_rpr)
            self.assertIsNotNone(mid_rpr.find(f"{{{w_ns}}}b"), "中间 run 必须保留原有加粗格式")

            # 3. 若本机有 LibreOffice，验证修订与批注副本均可正常渲染通过
            if docx_builder.detect_libreoffice():
                va_rev = docx_builder.visual_audit_docx(rev_docx)
                self.assertTrue(va_rev["ok"], va_rev)
                va_cmt = docx_builder.visual_audit_docx(cmt_docx)
                self.assertTrue(va_cmt["ok"], va_cmt)


if __name__ == "__main__":
    unittest.main()
