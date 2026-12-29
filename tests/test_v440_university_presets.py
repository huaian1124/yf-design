"""v4.4.0 M1 综合验收测试：复旦/上海交大/中科大学位论文预设（DOCX/PDF/LaTeX/Audit 四端）与脚手架零改过审。"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import latex_builder  # noqa: E402
import paper_ingest  # noqa: E402
import thesis_audit  # noqa: E402
import thesis_presets  # noqa: E402


class V440UniversityPresetsTests(unittest.TestCase):
    """验证 6 所国内高校学位论文预设与脚手架零改通过形式审查。"""

    def test_all_six_university_presets_metadata_and_margins(self) -> None:
        """验证 6 校预设完整注册，以及复旦/上交/中科大各自的页边距、章号样式、分隔符与双语封面开关。"""
        expected_univs = (
            "cn-thesis-tsinghua",
            "cn-thesis-pku",
            "cn-thesis-zju",
            "cn-thesis-fudan",
            "cn-thesis-sjtu",
            "cn-thesis-ustc",
        )
        self.assertGreaterEqual(len(thesis_presets.UNIVERSITY_THESIS_TEMPLATES), 6)
        for tpl in expected_univs:
            self.assertIn(tpl, thesis_presets.UNIVERSITY_THESIS_TEMPLATES)
            self.assertIn(tpl, thesis_presets.THESIS_PRESETS)
            self.assertIn(tpl, thesis_presets.THESIS_TEMPLATE_NAMES)
            self.assertIn(tpl, latex_builder.TEMPLATES)
            self.assertTrue(thesis_presets.is_thesis_template(tpl))
            self.assertTrue(thesis_presets.is_university_thesis_template(tpl))

        self.assertGreaterEqual(len(latex_builder.TEMPLATES), 16)

        # 复旦大学：中文数字章号、点号分隔、左装订 3.0 cm、双语封面
        fudan = thesis_presets.resolve_thesis_meta({"title": "测试论文"}, template_name="cn-thesis-fudan")
        self.assertEqual(fudan["university"], "复旦大学")
        self.assertEqual(fudan["header_text"], "复旦大学硕士学位论文")
        self.assertEqual(fudan["chapter_style"], "chinese")
        self.assertEqual(thesis_presets.format_chapter_heading(1, "1 引言", style=fudan["chapter_style"]), "第一章 引言")
        self.assertEqual(fudan["number_sep"], ".")
        self.assertEqual(fudan["margins_cm"], {"top": 2.54, "bottom": 2.54, "left": 3.0, "right": 2.5})
        self.assertTrue(fudan["bilingual_cover"])
        self.assertTrue(fudan["chapter_numbering"])

        # 上海交通大学：中文数字章号、短横线分隔、左右 3.0 cm、双语封面
        sjtu = thesis_presets.resolve_thesis_meta({"title": "测试论文"}, template_name="cn-thesis-sjtu")
        self.assertEqual(sjtu["university"], "上海交通大学")
        self.assertEqual(sjtu["header_text"], "上海交通大学硕士学位论文")
        self.assertEqual(sjtu["chapter_style"], "chinese")
        self.assertEqual(thesis_presets.format_chapter_heading(2, "2 方法", style=sjtu["chapter_style"]), "第二章 方法")
        self.assertEqual(sjtu["number_sep"], "-")
        self.assertEqual(sjtu["margins_cm"], {"top": 2.5, "bottom": 2.5, "left": 3.0, "right": 3.0})
        self.assertTrue(sjtu["bilingual_cover"])

        # 中国科学技术大学：阿拉伯数字章号、点号分隔、左右 2.8 cm、双语封面
        ustc = thesis_presets.resolve_thesis_meta({"title": "测试论文"}, template_name="cn-thesis-ustc")
        self.assertEqual(ustc["university"], "中国科学技术大学")
        self.assertEqual(ustc["header_text"], "中国科学技术大学硕士学位论文")
        self.assertEqual(ustc["chapter_style"], "arabic")
        self.assertEqual(thesis_presets.format_chapter_heading(1, "1 引言", style=ustc["chapter_style"]), "第 1 章 引言")
        self.assertEqual(ustc["number_sep"], ".")
        self.assertEqual(ustc["margins_cm"], {"top": 2.54, "bottom": 2.54, "left": 2.8, "right": 2.8})
        self.assertTrue(ustc["bilingual_cover"])

    def test_fudan_sjtu_ustc_docx_and_pdf_compile_and_audit(self) -> None:
        """验证复旦/上交/中科大脚手架零改编译 DOCX 与 PDF，且均通过 thesis_audit（0 Error）。"""
        for tpl in ("cn-thesis-fudan", "cn-thesis-sjtu", "cn-thesis-ustc"):
            with self.subTest(template=tpl):
                with tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    proj_dir = root / "proj"
                    out_dir = root / "dist"

                    init_res = paper_ingest.init_paper_project(proj_dir, template=tpl)
                    self.assertTrue(init_res["ok"], init_res)

                    cmp_res = paper_ingest.compile_markdown_paper(
                        Path(init_res["manuscript"]),
                        out_dir,
                        targets=("docx", "pdf"),
                    )
                    self.assertTrue(cmp_res["ok"], cmp_res)
                    docx_path = Path(cmp_res["outputs"]["docx"]["output"])
                    pdf_path = Path(cmp_res["outputs"]["pdf"]["output"])
                    self.assertTrue(docx_path.is_file(), docx_path)
                    self.assertTrue(pdf_path.is_file(), pdf_path)

                    docx_audit = thesis_audit.audit_paper(docx_path, preset=tpl)
                    self.assertTrue(docx_audit["ok"], docx_audit)
                    self.assertEqual(docx_audit["error_count"], 0, docx_audit["findings"])

                    pdf_audit = thesis_audit.audit_paper(pdf_path, preset=tpl)
                    self.assertTrue(pdf_audit["ok"], pdf_audit)
                    self.assertEqual(pdf_audit["error_count"], 0, pdf_audit["findings"])

    def test_fudan_sjtu_ustc_latex_generate_lint_and_tectonic(self) -> None:
        """验证新三校 LaTeX 工程静态校验 0 Error，若检测到 Tectonic 则真编译复旦模板输出合法 PDF。"""
        engine, _ = latex_builder.detect_tex_engine()
        expected_tex_markers = {
            "cn-thesis-fudan": ("复旦大学", r"\chinese{section}", r"\arabic{section}.\arabic{figure}", "left=3.0cm,right=2.5cm"),
            "cn-thesis-sjtu": ("上海交通大学", r"\chinese{section}", r"\arabic{section}-\arabic{figure}", "left=3.0cm,right=3.0cm"),
            "cn-thesis-ustc": ("中国科学技术大学", r"\arabic{section}", r"\arabic{section}.\arabic{figure}", "left=2.8cm,right=2.8cm"),
        }

        for tpl, markers in expected_tex_markers.items():
            with self.subTest(template=tpl):
                with tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    proj_dir = root / "proj"
                    out_dir = root / "dist"

                    init_res = paper_ingest.init_paper_project(proj_dir, template=tpl)
                    self.assertTrue(init_res["ok"], init_res)

                    should_compile = (tpl == "cn-thesis-fudan") and (engine == "tectonic")
                    cmp_res = paper_ingest.compile_markdown_paper(
                        Path(init_res["manuscript"]),
                        out_dir,
                        targets=("latex",),
                        latex_template=tpl,
                        compile_tex=should_compile,
                    )
                    self.assertTrue(cmp_res["ok"], cmp_res)
                    gen_res = cmp_res["outputs"]["latex"]["generate"]
                    self.assertTrue(gen_res["ok"], gen_res)
                    self.assertEqual(gen_res["lint"]["issues"], [], gen_res["lint"])

                    tex_src = Path(gen_res["tex"]).read_text(encoding="utf-8")
                    for marker in markers:
                        self.assertIn(marker, tex_src)

                    if should_compile:
                        build_res = cmp_res["outputs"]["latex"]["build"]
                        self.assertIsNotNone(build_res)
                        self.assertTrue(build_res["ok"], build_res)
                        self.assertEqual(build_res["engine"], "tectonic", build_res)
                        pdf_out = Path(build_res["output"])
                        self.assertTrue(pdf_out.is_file(), pdf_out)
                        with pymupdf.open(str(pdf_out)) as doc:
                            self.assertGreaterEqual(len(doc), 3, f"复旦 LaTeX 编译页数不足：{len(doc)}")

    def test_init_cn_article_zero_edit_passes_thesis_audit(self) -> None:
        """验证默认 cn-article 脚手架零人工修改直接编译出的 DOCX 与 PDF 均通过 thesis_audit（0 Error）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj_dir = root / "article_proj"
            out_dir = root / "article_dist"

            init_res = paper_ingest.init_paper_project(proj_dir, template="cn-article")
            self.assertTrue(init_res["ok"], init_res)

            cmp_res = paper_ingest.compile_markdown_paper(
                Path(init_res["manuscript"]),
                out_dir,
                targets=("docx", "pdf"),
            )
            self.assertTrue(cmp_res["ok"], cmp_res)
            docx_path = Path(cmp_res["outputs"]["docx"]["output"])
            pdf_path = Path(cmp_res["outputs"]["pdf"]["output"])

            for label, target_path in (("docx", docx_path), ("pdf", pdf_path)):
                with self.subTest(target=label):
                    audit_res = thesis_audit.audit_paper(target_path)
                    self.assertTrue(audit_res["ok"], audit_res)
                    self.assertEqual(audit_res["error_count"], 0, audit_res["findings"])
                    codes = {f["code"] for f in audit_res["findings"]}
                    self.assertNotIn("duplicate-prefix", codes, audit_res["findings"])
                    self.assertNotIn("raw-markup-leak", codes, audit_res["findings"])
                    self.assertNotIn("low-dpi-image", codes, audit_res["findings"])

    def test_cli_paper_init_new_university_templates(self) -> None:
        """子进程测试 paper_ingest.py init 支持新高校模板并生成规范 frontmatter。"""
        with tempfile.TemporaryDirectory() as td:
            proj_dir = Path(td) / "sjtu_cli_proj"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "paper_ingest.py"),
                    "init",
                    str(proj_dir),
                    "--template",
                    "cn-thesis-sjtu",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            manuscript = proj_dir / "manuscript.md"
            self.assertTrue(manuscript.is_file(), manuscript)
            content = manuscript.read_text(encoding="utf-8")
            self.assertIn("template: cn-thesis-sjtu", content)
            self.assertIn("latex_template: cn-thesis-sjtu", content)
            self.assertIn("university: 上海交通大学", content)
            self.assertIn("如@fig:conv 所示", content)
            self.assertNotIn("如图@fig:conv 所示", content)


if __name__ == "__main__":
    unittest.main()
