"""v5.36.0 单元测试：国际顶刊/顶会原生英文文献引擎（_intl_bib）与 LaTeX Spec 别名容错。"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _intl_bib
import latex_builder


SAMPLE_REFS = [
    {
        "key": "lin2024acl",
        "entry_type": "inproceedings",
        "authors": ["Wei Lin", "Yue Chen", "Hao Zhang"],
        "title": "Structured Reasoning for Long-Context Models",
        "venue": "ACL",
        "year": "2024",
        "pages": "101-115",
    },
    {
        "key": "smith2025nat",
        "entry_type": "article",
        "author": "Alice Smith and Bob Jones",
        "title": "Scalable Alignment & Safety",
        "journal": "Nature Machine Intelligence",
        "volume": "7",
        "number": "2",
        "pages": "210-225",
        "year": "2025",
    },
]


def _find_tectonic() -> str | None:
    found = shutil.which("tectonic")
    if found:
        return found
    win_path = Path(r"D:\Tectonic\tectonic.exe")
    if win_path.is_file():
        return str(win_path)
    return None


class TestV5360IntlBib(unittest.TestCase):
    def test_01_four_intl_styles_no_gbt_tags(self) -> None:
        for style in ("ieee", "acl", "nature", "acm"):
            res = _intl_bib.format_intl_bibliography(SAMPLE_REFS, style=style)
            self.assertEqual(res["style"], style)
            self.assertEqual(len(res["items"]), 2)
            for item in res["items"]:
                for bad_tag in ("[J]", "[C]//", "[M]", "[D]"):
                    self.assertNotIn(bad_tag, item["text"])
                    self.assertNotIn(bad_tag, item["latex"])

        ieee_items = _intl_bib.format_intl_bibliography(SAMPLE_REFS, style="ieee")["items"]
        self.assertIn("W. Lin, Y. Chen, and H. Zhang", ieee_items[0]["latex"])
        self.assertIn(r"in \textit{Proc. ACL}", ieee_items[0]["latex"])
        self.assertIn("vol. 7, no. 2, pp. 210--225, 2025", ieee_items[1]["latex"])
        self.assertIn(r"\&", ieee_items[1]["latex"])

        acl_items = _intl_bib.format_intl_bibliography(SAMPLE_REFS, style="acl")["items"]
        self.assertIn(r"In \textit{Proceedings of ACL}, pages 101--115.", acl_items[0]["latex"])
        self.assertIn(r"\textit{Nature Machine Intelligence}, 7(2):210--225.", acl_items[1]["latex"])

        nat_items = _intl_bib.format_intl_bibliography(SAMPLE_REFS, style="nature")["items"]
        self.assertIn(r"\textbf{7}, 210--225 (2025).", nat_items[1]["latex"])

        acm_items = _intl_bib.format_intl_bibliography(SAMPLE_REFS, style="acm")["items"]
        self.assertIn(r"Wei Lin, Yue Chen, and Hao Zhang. 2024.", acm_items[0]["latex"])
        self.assertIn(r"In \textit{ACL}. 101--115.", acm_items[0]["latex"])

    def test_02_intl_templates_default_and_gbt_fallback(self) -> None:
        base_spec = {
            "title": "Test Intl Paper",
            "authors": ["Wei Lin"],
            "abstract": "Short abstract citing \\cite{lin2024acl}.",
            "sections": [{"heading": "Intro", "paragraphs": ["See \\cite{lin2024acl} and \\cite{smith2025nat}."]}],
            "references": SAMPLE_REFS,
        }
        with tempfile.TemporaryDirectory() as td:
            for tpl, marker in (
                ("acl", r"In \textit{Proceedings of ACL}"),
                ("cvpr", r"in \textit{Proc. ACL}"),
                ("iclr", r"In \textit{Proceedings of ACL}"),
                ("springer-nature", r"\textbf{7}, 210--225 (2025)."),
            ):
                out_dir = Path(td) / tpl
                gen = latex_builder.generate_latex_project(base_spec, out_dir=out_dir, template=tpl)
                tex = Path(gen["tex"]).read_text(encoding="utf-8")
                self.assertIn(marker, tex)
                self.assertNotIn("[C]//", tex)
                self.assertNotIn("[J]", tex)

            fb_spec = dict(base_spec, bib_style="gbt7714")
            gen_fb = latex_builder.generate_latex_project(fb_spec, out_dir=Path(td) / "acl_gbt", template="acl")
            tex_fb = Path(gen_fb["tex"]).read_text(encoding="utf-8")
            self.assertIn("[C]//", tex_fb)

    def test_03_chinese_templates_stay_gbt7714(self) -> None:
        cn_spec = {
            "title": "中文测试论文",
            "authors": ["林伟"],
            "abstract": "中文摘要测试。",
            "sections": [{"heading": "绪论", "paragraphs": ["参考文献测试。"]}],
            "references": SAMPLE_REFS,
        }
        with tempfile.TemporaryDirectory() as td:
            for tpl in ("cn-article", "cn-thesis-tsinghua"):
                spec = dict(cn_spec, bib_format="gbt7714") if tpl == "cn-article" else cn_spec
                gen = latex_builder.generate_latex_project(spec, out_dir=Path(td) / tpl, template=tpl)
                tex = Path(gen["tex"]).read_text(encoding="utf-8")
                self.assertIn("[C]//", tex)

    def test_04_spec_aliases_preserved(self) -> None:
        spec = {
            "title": "Alias Tolerance Paper",
            "authors": ["Wei Lin"],
            "abstract": "Abstract.",
            "sections": [
                {
                    "title": "Methodology Alias",
                    "paragraphs": ["Using alias fields."],
                    "equations": [{"tex": "E = mc^2", "label": "eq:e"}],
                    "tables": [
                        {
                            "caption": "Alias Table",
                            "columns": ["Model", "Score"],
                            "rows": [["A", "91.2"]],
                        }
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            gen = latex_builder.generate_latex_project(spec, out_dir=Path(td) / "alias", template="acl")
            tex = Path(gen["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\section{Methodology Alias}", tex)
            self.assertIn("E = mc^2", tex)
            self.assertIn("Model", tex)
            self.assertIn("Score", tex)

    def test_05_optional_tectonic_real_compile(self) -> None:
        if not _find_tectonic():
            self.skipTest("Tectonic not installed on this machine")
        spec = {
            "title": "Tectonic Intl Bib Verification",
            "authors": ["Wei Lin", "Yue Chen"],
            "abstract": "We evaluate structured reasoning \\cite{lin2024acl}.",
            "sections": [{"heading": "Introduction", "paragraphs": ["Building on \\cite{smith2025nat}."]}],
            "references": SAMPLE_REFS,
        }
        with tempfile.TemporaryDirectory() as td:
            for tpl in ("acl", "cvpr", "iclr"):
                out_dir = Path(td) / tpl
                gen = latex_builder.generate_latex_project(spec, out_dir=out_dir, template=tpl)
                res = latex_builder.compile_latex(Path(gen["tex"]))
                self.assertTrue(res["ok"], f"Tectonic failed for {tpl}: {res}")
                pdf_path = Path(res["output"])
                self.assertTrue(pdf_path.is_file(), f"Tectonic failed for {tpl}: {res}")
                self.assertGreater(pdf_path.stat().st_size, 1024)


if __name__ == "__main__":
    unittest.main()
