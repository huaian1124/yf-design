"""v5.35.0 验收测试：ACL / CVPR / ICLR 3 套国际顶会离线 LaTeX 模板（22→25 模板）。"""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import latex_builder
import yf_design


def _sample_conf_spec(*, anonymous: bool = False, extra: dict | None = None) -> dict:
    spec = {
        "title": "Perceptual Typography Evaluation for Offline Academic Publishing",
        "subtitle": "Benchmarking Layout Fidelity Across Standard TeX Engines",
        "authors": ["Lin Wei", "Chen Ming"],
        "affiliation": "Department of Computer Science, Sample University",
        "date": "2026-05-15",
        "year": 2026,
        "abstract": "We present an offline LaTeX template suite compatible with Tectonic and standard packages.",
        "keywords": ["LaTeX", "Typography", "Academic Publishing"],
        "sections": [
            {
                "heading": "Introduction",
                "paragraphs": [
                    "Academic conferences require strict adherence to layout geometry and double-blind review rules.",
                    "Our implementation relies exclusively on standard offline packages to guarantee reproducible builds.",
                ],
                "tables": [
                    {
                        "caption": "Template geometry overview.",
                        "label": "tab:geom",
                        "headers": ["Venue", "Paper", "Columns"],
                        "rows": [
                            ["ACL", "A4", 2],
                            ["CVPR", "Letter", 2],
                            ["ICLR", "Letter", 1],
                        ],
                    }
                ],
            },
            {
                "heading": "Conclusion",
                "paragraphs": ["We verified offline compilation and lint cleanliness across all three templates."],
            },
        ],
        "references": [
            {
                "key": "vaswani2017",
                "type": "article",
                "authors": ["Ashish Vaswani", "Noam Shazeer"],
                "title": "Attention Is All You Need",
                "journal": "NeurIPS",
                "year": 2017,
            }
        ],
        "anonymous": anonymous,
    }
    if extra:
        spec.update(extra)
    return spec


def _find_tectonic_exe() -> str | None:
    on_path = shutil.which("tectonic")
    if on_path:
        return on_path
    win_default = Path(r"D:\Tectonic\tectonic.exe")
    if win_default.is_file():
        return str(win_default)
    return None


class TestIntlConferenceTemplatesV5350(unittest.TestCase):
    def test_01_template_registry_and_help_sync(self) -> None:
        self.assertEqual(len(latex_builder.TEMPLATES), 25)
        for tpl in ("acl", "cvpr", "iclr"):
            self.assertIn(tpl, latex_builder.TEMPLATES)
        help_text = yf_design.format_help()
        self.assertIn("LaTeX 25 模板", help_text)

    def test_02_acl_camera_ready_and_anonymous_with_statements(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # 盲审模式 + Limitations/Ethics Statement（字符串与列表混合）
            spec_anon = _sample_conf_spec(
                anonymous=True,
                extra={
                    "limitations": "Evaluation focuses on English and CJK layouts using standard fonts.",
                    "ethics_statement": [
                        "No human subject data was collected in this benchmark.",
                        "All template code follows open academic publishing norms.",
                    ],
                },
            )
            res_anon = latex_builder.generate_latex_project(spec_anon, Path(td) / "acl_anon", template="acl")
            self.assertTrue(res_anon["ok"], res_anon["lint"])
            self.assertEqual(res_anon["lint"]["issues"], [])
            tex_anon = Path(res_anon["tex"]).read_text(encoding="utf-8")
            self.assertIn("a4paper,top=25mm,bottom=25mm,left=25mm,right=25mm,columnsep=6mm", tex_anon)
            self.assertIn(r"\resizebox{\linewidth}{!}", tex_anon)
            self.assertIn("Anonymous ACL submission", tex_anon)
            self.assertNotIn("Lin Wei", tex_anon)
            self.assertIn(r"\section*{Limitations}", tex_anon)
            self.assertIn(r"\section*{Ethics Statement}", tex_anon)

            # 终稿模式
            spec_pub = _sample_conf_spec(anonymous=False)
            res_pub = latex_builder.generate_latex_project(spec_pub, Path(td) / "acl_pub", template="acl")
            self.assertTrue(res_pub["ok"], res_pub["lint"])
            tex_pub = Path(res_pub["tex"]).read_text(encoding="utf-8")
            self.assertIn("Lin Wei", tex_pub)
            self.assertNotIn("Anonymous ACL submission", tex_pub)

    def test_03_cvpr_paper_id_and_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spec_anon = _sample_conf_spec(anonymous=True, extra={"paper_id": "4291"})
            res_anon = latex_builder.generate_latex_project(spec_anon, Path(td) / "cvpr_anon", template="cvpr")
            self.assertTrue(res_anon["ok"], res_anon["lint"])
            self.assertEqual(res_anon["lint"]["issues"], [])
            tex_anon = Path(res_anon["tex"]).read_text(encoding="utf-8")
            self.assertIn("top=1in,bottom=1.125in,left=0.6875in,right=0.6875in,columnsep=0.3125in", tex_anon)
            self.assertIn("Anonymous CVPR submission", tex_anon)
            self.assertIn("4291", tex_anon)
            self.assertNotIn("Lin Wei", tex_anon)

            spec_pub = _sample_conf_spec(anonymous=False, extra={"paper_id": "4291"})
            res_pub = latex_builder.generate_latex_project(spec_pub, Path(td) / "cvpr_pub", template="cvpr")
            self.assertTrue(res_pub["ok"], res_pub["lint"])
            tex_pub = Path(res_pub["tex"]).read_text(encoding="utf-8")
            self.assertIn("Lin Wei", tex_pub)
            self.assertNotIn("CONFIDENTIAL REVIEW COPY", tex_pub)

    def test_04_iclr_dual_header_and_double_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            spec_anon = _sample_conf_spec(anonymous=True, extra={"year": 2026})
            res_anon = latex_builder.generate_latex_project(spec_anon, Path(td) / "iclr_anon", template="iclr")
            self.assertTrue(res_anon["ok"], res_anon["lint"])
            self.assertEqual(res_anon["lint"]["issues"], [])
            tex_anon = Path(res_anon["tex"]).read_text(encoding="utf-8")
            self.assertIn("left=1.5in,right=1.5in,top=1in,bottom=1in", tex_anon)
            self.assertIn(r"\rule{\linewidth}{2pt}", tex_anon)
            self.assertIn(r"\rule{\linewidth}{0.8pt}", tex_anon)
            self.assertIn("Under review as a conference paper at ICLR 2026", tex_anon)
            self.assertNotIn("Lin Wei", tex_anon)

            spec_pub = _sample_conf_spec(anonymous=False, extra={"year": 2026})
            res_pub = latex_builder.generate_latex_project(spec_pub, Path(td) / "iclr_pub", template="iclr")
            self.assertTrue(res_pub["ok"], res_pub["lint"])
            tex_pub = Path(res_pub["tex"]).read_text(encoding="utf-8")
            self.assertIn("Published as a conference paper at ICLR 2026", tex_pub)
            self.assertIn("Lin Wei", tex_pub)

    def test_05_real_tectonic_compile_if_available(self) -> None:
        tectonic_exe = _find_tectonic_exe()
        if not tectonic_exe:
            self.skipTest("未检测到 Tectonic 可执行文件，跳过真编译验证")
        with tempfile.TemporaryDirectory() as td:
            for tpl, extra in (
                ("acl", {"limitations": "Short test limitation.", "ethics_statement": "No ethical concerns."}),
                ("cvpr", {"paper_id": "1337"}),
                ("iclr", {"year": 2026}),
            ):
                spec = _sample_conf_spec(anonymous=True, extra=extra)
                out_dir = Path(td) / tpl
                gen = latex_builder.generate_latex_project(spec, out_dir, template=tpl)
                self.assertTrue(gen["ok"], gen["lint"])
                built = latex_builder.compile_latex(Path(gen["tex"]))
                self.assertTrue(built["ok"], f"{tpl} 编译失败：{built}")
                pdf_path = Path(built["output"])
                self.assertTrue(pdf_path.is_file(), f"{tpl} 未生成 PDF")
                self.assertGreater(pdf_path.stat().st_size, 1024)
                header = pdf_path.read_bytes()[:5]
                self.assertEqual(header, b"%PDF-", f"{tpl} 产物不是合法 PDF")


if __name__ == "__main__":
    unittest.main()
