"""yf-design v5.42.0 Pillar 1 单测：import-latex 反向无损导入。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from docx import Document
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import paper_ingest


class TestV5420ImportLatex(unittest.TestCase):
    def _create_sample_project(self, root: Path) -> Path:
        bib_content = (
            "@article{smith2024,\n"
            "  author = {Smith, Alice and Zhang, Wei},\n"
            "  title = {Adaptive Multi-Target Typesetting},\n"
            "  journal = {Journal of Document Engineering},\n"
            "  year = {2024}\n"
            "}\n"
        )
        (root / "refs.bib").write_text(bib_content, encoding="utf-8")
        Image.new("RGB", (320, 180), color=(236, 242, 248)).save(root / "fig_arch.png")

        sub_tex = (
            "\\subsection{核心公式}\n"
            "系统误差控制在 5\\% 以内 % 这是一条应被剥离的注释\n"
            "且满足行内公式 $E = mc^2$ 与 \\(a^2 + b^2 = c^2\\)。\n\n"
            "\\begin{align}\n"
            "  y_1 &= W_1 x + b_1 \\\\\n"
            "  y_2 &= \\sigma(y_1)\n"
            "\\end{align}\n\n"
            "\\begin{cases}\n"
            "  1, & x \\ge 0 \\\\\n"
            "  0, & x < 0\n"
            "\\end{cases}\n"
        )
        (root / "sec_math.tex").write_text(sub_tex, encoding="utf-8")

        main_tex = (
            "\\documentclass{article}\n"
            "\\title{面向学术三端的反向导入研究\\thanks{基金资助}}\n"
            "\\author{张三\\thanks{通讯作者} \\and Alice Smith}\n"
            "\\date{2026-12-30}\n"
            "\\begin{document}\n"
            "\\begin{abstract}\n"
            "本文验证 LaTeX 到 Markdown 的反向无损导入链路，覆盖中英文混合排版。\n"
            "\\end{abstract}\n"
            "\\textbf{关键词}：学术排版，反向导入，公式转换\n\n"
            "\\section{引言}\n"
            "本方法提供 \\textbf{高保真}、\\emph{可扩展} 的 \\texttt{import-latex} 能力，"
            "详见 \\href{https://example.com}{项目主页} 或 \\url{https://example.org}。"
            "正如文献 \\cite{smith2024} 所示\\footnote{这是一条测试脚注}。\n\n"
            "\\input{sec_math}\n\n"
            "\\section{实验结果}\n"
            "\\begin{table}[htbp]\n"
            "\\centering\n"
            "\\caption{基准性能对比}\n"
            "\\label{tab:bench}\n"
            "\\begin{tabular}{lcc}\n"
            "\\toprule\n"
            "\\textbf{方法} & \\textbf{准确率} & \\textbf{耗时} \\\\\n"
            "\\midrule\n"
            "Baseline & 88.4\\% & 42ms \\\\\n"
            "Proposed & 95.2\\% & 19ms \\\\\n"
            "\\bottomrule\n"
            "\\end{tabular}\n"
            "\\end{table}\n\n"
            "\\begin{figure}[htbp]\n"
            "\\centering\n"
            "\\includegraphics[width=0.8\\linewidth]{fig_arch.png}\n"
            "\\caption{整体架构示意图}\n"
            "\\label{fig:arch}\n"
            "\\end{figure}\n\n"
            "\\bibliography{refs}\n"
            "\\end{document}\n"
        )
        tex_path = root / "paper.tex"
        tex_path.write_text(main_tex, encoding="utf-8")
        return tex_path

    def test_full_latex_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex_path = self._create_sample_project(root)
            out_md = root / "paper_imported.md"
            res = paper_ingest.import_latex_to_markdown(tex_path, out_md=out_md)

            self.assertEqual(res["status"], "ok")
            self.assertTrue(out_md.is_file())
            md = res["markdown"]

            self.assertIn("title: 面向学术三端的反向导入研究", md)
            self.assertIn("张三", md)
            self.assertIn("Alice Smith", md)
            self.assertIn("bibliography: refs.bib", md)
            self.assertIn("abstract:", md)
            self.assertIn("学术排版", md)

            self.assertIn("5% 以内", md)
            self.assertNotIn("这是一条应被剥离的注释", md)

            self.assertIn("## 引言", md)
            self.assertIn("### 核心公式", md)
            self.assertIn("$E = mc^2$", md)
            self.assertIn(r"\(a^2 + b^2 = c^2\)", md)
            self.assertIn("\\begin{aligned}", md)
            self.assertIn("\\begin{cases}", md)
            self.assertIn("| 方法 | 准确率 | 耗时 |", md)
            self.assertIn("| Proposed | 95.2% | 19ms |", md)
            self.assertIn("![整体架构示意图](fig_arch.png)", md)
            self.assertIn("**高保真**", md)
            self.assertIn("*可扩展*", md)
            self.assertIn("`import-latex`", md)
            self.assertIn("[项目主页](https://example.com)", md)
            self.assertIn("<https://example.org>", md)
            self.assertIn("[@smith2024]", md)
            self.assertIn("[^1]", md)
            self.assertIn("[^1]: 这是一条测试脚注", md)

            stats = res["stats"]
            self.assertEqual(stats["inputs_resolved"], 1)
            self.assertEqual(stats["equations"], 2)
            self.assertEqual(stats["tables"], 1)
            self.assertEqual(stats["figures"], 1)
            self.assertGreaterEqual(stats["citations"], 1)
            self.assertGreaterEqual(stats["sections"], 3)

    def test_security_traversal_and_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            outer_path = Path(outer)
            secret = outer_path / "secret.tex"
            secret.write_text("TOP_SECRET_TOKEN_XYZ", encoding="utf-8")

            work = outer_path / "proj"
            work.mkdir()
            (work / "b.tex").write_text("来自B\n\\input{a.tex}\n", encoding="utf-8")
            a_tex = work / "a.tex"
            a_tex.write_text(
                "\\documentclass{article}\\begin{document}\n"
                "\\section{安全测试}\n"
                "\\input{../secret.tex}\n"
                "\\input{b.tex}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )

            res = paper_ingest.import_latex_to_markdown(a_tex)
            self.assertEqual(res["status"], "ok")
            self.assertNotIn("TOP_SECRET_TOKEN_XYZ", res["markdown"])
            self.assertIn("来自B", res["markdown"])
            joined_warn = "\n".join(res["warnings"])
            self.assertIn("越界", joined_warn)
            self.assertIn("循环", joined_warn)

    def test_end_to_end_roundtrip_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex_path = self._create_sample_project(root)
            out_md = root / "roundtrip.md"
            paper_ingest.import_latex_to_markdown(tex_path, out_md=out_md)

            spec = paper_ingest.parse_markdown_paper(out_md.read_text(encoding="utf-8"))
            self.assertEqual(spec["title"], "面向学术三端的反向导入研究")
            self.assertGreaterEqual(len(spec["sections"]), 2)
            self.assertIn("1", spec["footnotes"])

            out_dir = root / "compiled"
            comp = paper_ingest.compile_markdown_paper(
                out_md,
                out_dir,
                targets=("docx",),
                compile_tex=False,
            )
            self.assertTrue(comp["ok"])
            docx_path = Path(comp["outputs"]["docx"]["output"])
            self.assertTrue(docx_path.is_file())

            doc = Document(str(docx_path))
            all_text = "\n".join(p.text for p in doc.paragraphs)
            for tbl in doc.tables:
                for row in tbl.rows:
                    all_text += "\n" + " ".join(c.text for c in row.cells)

            for leaked in ("\\textbf{", "\\begin{tabular}", "\\includegraphics", "\\cite{", "\\footnote{", "\\input{"):
                self.assertNotIn(leaked, all_text)

    def test_cli_import_latex_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex_path = self._create_sample_project(root)
            out_md = root / "cli_out.md"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "paper_ingest.py"),
                    "import-latex",
                    str(tex_path),
                    "-o",
                    str(out_md),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertTrue(out_md.is_file())
            self.assertIn("stats", payload)
            self.assertIn("warnings", payload)


if __name__ == "__main__":
    unittest.main()
