"""v5.41.0 中文出版微排版底座与学术文档体检/自愈闭环测试（纯标准库 unittest）。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _cjk_typography  # noqa: E402
import pdf_builder  # noqa: E402
import thesis_audit  # noqa: E402
import thesis_fixer  # noqa: E402


class TestCjkTypographyCore(unittest.TestCase):
    def test_protected_spans_zero_modification_and_zero_false_positive(self) -> None:
        samples = [
            "行内公式 $x_1+y_2=1$ 与块级公式 $$E=mc^2$$ 均应保持原样。",
            "括号公式 \\(a+b=c\\) 不应被改动。",
            "行内代码 `foo_bar` 以及代码块：\n```python\nprint(\"a,b\")\n```",
            "项目地址 https://github.com/sivan/heti 与邮箱 foo@bar.com 应原样保留。",
            "参考链接 [说明](https://example.com/a,b?x=1) 保持目标不变。",
            "数值千分位 1,200、比例 4.5:1、小数 3.14、百分比 98.5%、温度 37°C 与千分比 5‰ 保持完整。",
            "English sentence like Hello, world! Should stay untouched.",
        ]
        for text in samples:
            audit = _cjk_typography.audit_cjk_typography(text)
            self.assertEqual(audit["issue_count"], 0, f"误报样本：{text} -> {audit}")
            fixed, stats = _cjk_typography.fix_cjk_typography(text)
            self.assertEqual(fixed, text, f"误改样本：{text} -> {fixed}")
            self.assertEqual(sum(stats.values()), 0, f"统计非零：{text} -> {stats}")

    def test_apply_pangu_spacing_examples(self) -> None:
        self.assertEqual(
            _cjk_typography.apply_pangu_spacing("基于Transformer模型的96.8%准确率"),
            "基于 Transformer 模型的 96.8% 准确率",
        )
        # 幂等性：重复运行不产生双空格
        once = _cjk_typography.apply_pangu_spacing("中文English与123数字。")
        twice = _cjk_typography.apply_pangu_spacing(once)
        self.assertEqual(once, "中文 English 与 123 数字。")
        self.assertEqual(once, twice)
        self.assertNotIn("  ", once)

    def test_detect_and_fix_all_four_issue_types(self) -> None:
        dirty = "基于Transformer的９８.５%准确率,效果显著。。"
        audit = _cjk_typography.audit_cjk_typography(dirty)
        self.assertFalse(audit["ok"])
        self.assertGreater(audit["issue_count"], 0)
        self.assertGreater(audit["counts"]["CJK001-MISSING-SPACE"], 0)
        self.assertGreater(audit["counts"]["CJK002-MIXED-PUNCT"], 0)
        self.assertGreater(audit["counts"]["CJK003-FULLWIDTH-ALNUM"], 0)
        self.assertGreater(audit["counts"]["CJK004-REPEAT-PUNCT"], 0)

        fixed, stats = _cjk_typography.fix_cjk_typography(dirty)
        self.assertEqual(fixed, "基于 Transformer 的 98.5% 准确率，效果显著。")
        self.assertGreater(stats["pangu_spaces_added"], 0)
        self.assertGreater(stats["mixed_punct_fixed"], 0)
        self.assertGreater(stats["fullwidth_alnum_fixed"], 0)
        self.assertGreater(stats["repeat_punct_fixed"], 0)

        after = _cjk_typography.audit_cjk_typography(fixed)
        self.assertTrue(after["ok"], f"修复后仍有残留问题：{after}")
        self.assertEqual(after["issue_count"], 0)

    def test_ellipsis_and_emdash_preserved(self) -> None:
        text = "结果如下……原因在于系统延迟——见实验章节。"
        audit = _cjk_typography.audit_cjk_typography(text)
        self.assertEqual(audit["counts"]["CJK004-REPEAT-PUNCT"], 0)
        fixed, _ = _cjk_typography.fix_cjk_typography(text)
        self.assertEqual(fixed, text)

    def test_pdf_builder_injects_heti_css(self) -> None:
        spec = {
            "title": "中文微排版测试论文",
            "authors": ["张三"],
            "abstract": "基于 Transformer 的实验分析。",
            "sections": [{"heading": "1 引言", "blocks": [{"type": "p", "text": "正文段落。"}]}],
        }
        html_out = pdf_builder.render_paper_html(spec)
        self.assertIn("line-break: strict;", html_out)
        self.assertIn("hanging-punctuation: allow-end;", html_out)
        self.assertIn("text-autospace: ideograph-alpha ideograph-numeric;", html_out)
        self.assertIn('font-feature-settings: "chws" 1;', html_out)


class TestDocxAuditAndFixLoop(unittest.TestCase):
    def test_audit_sarif_and_fix_cjk_preserving_omml(self) -> None:
        try:
            import docx
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn
        except ImportError:
            self.skipTest("python-docx 未安装")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            src = tmp_dir / "dirty.docx"
            out = tmp_dir / "fixed.docx"
            sarif_path = tmp_dir / "audit.sarif"

            d = docx.Document()
            d.add_heading("第一章 引言", level=1)
            d.add_paragraph("基于Transformer的９８.５%准确率,效果显著。。")

            # 注入包含原生 OMML 公式的段落（验证绝不被误改）
            p_math = d.add_paragraph()
            p_math.add_run("公式段落基于Transformer:")
            omath = OxmlElement("m:oMath")
            mr = OxmlElement("m:r")
            mt = OxmlElement("m:t")
            mt.text = "x+y=1"
            mr.append(mt)
            omath.append(mr)
            p_math._p.append(omath)

            d.save(str(src))

            # 1. 审计检出 CJK_TYPOGRAPHY_ISSUES 且 severity=info 并导出 SARIF
            report_before = thesis_audit.audit_docx(src, sarif_out=sarif_path)
            cjk_findings = [
                f for f in report_before["findings"] if f.get("code") == "CJK_TYPOGRAPHY_ISSUES"
            ]
            self.assertEqual(len(cjk_findings), 1)
            self.assertEqual(cjk_findings[0]["severity"], "info")
            self.assertTrue(sarif_path.is_file())
            sarif_data = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertIn("runs", sarif_data)
            sarif_rule_ids = [
                r.get("ruleId", "") for r in sarif_data["runs"][0].get("results", [])
            ]
            self.assertTrue(
                any("CJK_TYPOGRAPHY_ISSUES" in rid for rid in sarif_rule_ids),
                f"SARIF 未包含 CJK_TYPOGRAPHY_ISSUES：{sarif_rule_ids}",
            )

            # 2. 修复：默认 fix_cjk=False 不改动中文微排版
            out_default = tmp_dir / "default.docx"
            res_default = thesis_fixer.fix_docx(
                src, out_default, annotate_manual=False, fix_math=False
            )
            self.assertEqual(res_default["cjk_typography_fixed"], 0)
            after_default = thesis_audit.audit_docx(out_default)
            self.assertTrue(
                any(f.get("code") == "CJK_TYPOGRAPHY_ISSUES" for f in after_default["findings"])
            )

            # 3. 修复：开启 fix_cjk=True 后清零，且 OMML 段落纹丝不动
            res_fixed = thesis_fixer.fix_docx(
                src, out, annotate_manual=False, fix_math=False, fix_cjk=True
            )
            self.assertGreater(res_fixed["cjk_typography_fixed"], 0)

            d_out = docx.Document(str(out))
            self.assertEqual(
                d_out.paragraphs[1].text,
                "基于 Transformer 的 98.5% 准确率，效果显著。",
            )
            # OMML 段落文本及公式均未被修改
            self.assertEqual(d_out.paragraphs[2].text, "公式段落基于Transformer:")
            omath_el = d_out.paragraphs[2]._p.find(qn("m:oMath"))
            self.assertIsNotNone(omath_el)
            self.assertEqual(omath_el.find(f".//{qn('m:t')}").text, "x+y=1")

            after_fixed = thesis_audit.audit_docx(out)
            self.assertFalse(
                any(f.get("code") == "CJK_TYPOGRAPHY_ISSUES" for f in after_fixed["findings"]),
                f"修复后仍存在 CJK_TYPOGRAPHY_ISSUES：{after_fixed['findings']}",
            )

    def test_7_thesis_fixer_cjk_preserves_multirun_formatting(self) -> None:
        """多 run 富文本段落开启 fix_cjk=True 时必须补齐跨 run 盘古之白且 100% 保留加粗/斜体格式。"""
        import docx
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "multirun.docx"
            out = root / "multirun_fixed.docx"
            doc = docx.Document()
            p = doc.add_paragraph()
            r0 = p.add_run("基于")
            r1 = p.add_run("Transformer")
            r1.bold = True
            r2 = p.add_run("与")
            r3 = p.add_run("LoRA")
            r3.italic = True
            r4 = p.add_run("的98.5%效果,提升显著。。")
            doc.save(src)

            res = thesis_fixer.fix_docx(src, out, fix_cjk=True)
            self.assertTrue(res["ok"])
            d_out = docx.Document(str(out))
            p_out = d_out.paragraphs[0]
            self.assertEqual(p_out.text, "基于 Transformer 与 LoRA 的 98.5% 效果，提升显著。")
            # 验证加粗与斜体 run 均被完整保留，绝不被合并抹除
            bold_text = "".join(r.text for r in p_out.runs if r.bold).strip()
            italic_text = "".join(r.text for r in p_out.runs if r.italic).strip()
            self.assertEqual(bold_text, "Transformer")
            self.assertEqual(italic_text, "LoRA")


if __name__ == "__main__":
    unittest.main()
