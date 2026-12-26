"""yf-design v4.8.0 M1 声明式全栈交付编排器（project_bundle.py）验收测试。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import academic_poster
import brand_guide
import figure_chart
import pdf_builder
import project_bundle
import ui_audit
import yf_design


class V480ProjectBundleTests(unittest.TestCase):
    def test_parse_simple_yaml_nested_lists_colors_and_comments(self) -> None:
        sample_yaml = """
# 顶层注释
project:
  title: "OKLCH 全栈交付 #2026"  # 行内注释不应砍掉引号内 #
  accent: #B84A27  # 裸 #HEX 颜色后的注释应被移除
  secondary: "#1D4ED8"
  short_hex: #abc
  enabled: true
  draft: false
  empty_val: null
  tilde_null: ~
  dpi: 300
  ratio: 1.618
  tags: [academic, "#0F766E", #F59E0B, 42]  # 行内数组注释
  meta: {author: "张明远", version: 4.8, active: true}
  summary: |
    第一行正文
    第二行正文
  folded_note: >-
    第一段摘要
    继续折叠为同一行
figures:
  charts:
    - spec: figures/exp_bar.chart.json
      out_name: exp_bar
      formats:
        - png
        - pdf
      dpi: 300
    - spec:
        type: line
        title: "内联折线图"
      out_name: inline_line
"""
        parsed = project_bundle.parse_simple_yaml(sample_yaml)
        proj = parsed["project"]
        self.assertEqual(proj["title"], "OKLCH 全栈交付 #2026")
        self.assertEqual(proj["accent"], "#B84A27")
        self.assertEqual(proj["secondary"], "#1D4ED8")
        self.assertEqual(proj["short_hex"], "#abc")
        self.assertIs(proj["enabled"], True)
        self.assertIs(proj["draft"], False)
        self.assertIsNone(proj["empty_val"])
        self.assertIsNone(proj["tilde_null"])
        self.assertEqual(proj["dpi"], 300)
        self.assertAlmostEqual(proj["ratio"], 1.618, places=6)
        self.assertEqual(proj["tags"], ["academic", "#0F766E", "#F59E0B", 42])
        self.assertEqual(proj["meta"], {"author": "张明远", "version": 4.8, "active": True})
        self.assertEqual(proj["summary"], "第一行正文\n第二行正文\n")
        self.assertEqual(proj["folded_note"], "第一段摘要 继续折叠为同一行")

        charts = parsed["figures"]["charts"]
        self.assertEqual(len(charts), 2)
        self.assertEqual(charts[0]["spec"], "figures/exp_bar.chart.json")
        self.assertEqual(charts[0]["formats"], ["png", "pdf"])
        self.assertEqual(charts[0]["dpi"], 300)
        self.assertEqual(charts[1]["spec"]["type"], "line")
        self.assertEqual(charts[1]["spec"]["title"], "内联折线图")

    def test_bundle_init_and_validate_json_and_yaml(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-bundle-init-") as td:
            root = Path(td)
            json_dir = root / "proj_json"
            res_json = project_bundle.init_bundle_project(
                json_dir,
                mode="academic",
                title="JSON 学术示范工程",
                author="李思涵",
                preset="cn-thesis-fudan",
                palette="academic-paper",
                as_yaml=False,
            )
            self.assertTrue(res_json["ok"])
            self.assertTrue(Path(res_json["config_path"]).name == "yf-project.json")
            for fp in res_json["files"]:
                self.assertTrue(Path(fp).is_file(), f"脚手架文件缺失：{fp}")

            val_json = project_bundle.validate_bundle_config(json_dir)
            self.assertTrue(val_json["ok"], val_json)
            self.assertEqual(
                val_json["stages"],
                ["figures", "paper", "audit", "poster", "graphical_abstract", "review"],
            )

            yaml_dir = root / "proj_yaml"
            res_yaml = project_bundle.init_bundle_project(
                yaml_dir,
                mode="full",
                title="YAML 全栈示范工程",
                author="张明远",
                brand_name="清禾实验室",
                as_yaml=True,
            )
            self.assertTrue(res_yaml["ok"])
            self.assertEqual(Path(res_yaml["config_path"]).name, "yf-project.yaml")

            val_yaml = project_bundle.validate_bundle_config(yaml_dir)
            self.assertTrue(val_yaml["ok"], val_yaml)
            self.assertEqual(
                val_yaml["stages"],
                ["figures", "paper", "audit", "poster", "graphical_abstract", "brand", "review"],
            )

    def test_bundle_e2e_academic_pipeline_and_review_board(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-bundle-e2e-") as td:
            proj_dir = Path(td) / "acad_proj"
            init_res = project_bundle.init_bundle_project(
                proj_dir,
                mode="academic",
                title="端到端学术交付示范论文",
                author="张明远",
                preset="cn-thesis-fudan",
                palette="academic-paper",
            )
            self.assertTrue(init_res["ok"])

            out_dir = proj_dir / "dist"
            manifest = project_bundle.run_bundle(
                proj_dir,
                out_dir=out_dir,
                skip_latex_compile=True,
            )
            self.assertTrue(manifest["ok"], manifest)

            manifest_file = out_dir / "bundle_manifest.json"
            self.assertTrue(manifest_file.is_file() and manifest_file.stat().st_size > 0)

            artifacts = manifest["artifacts"]
            required_keys = (
                "figure_exp_bar_png",
                "figure_exp_bar_pdf",
                "paper_docx",
                "paper_pdf",
                "paper_tex",
                "paper_audit_json",
                "paper_audit_html",
                "poster_png",
                "poster_pdf",
                "graphical_abstract_png",
                "graphical_abstract_pdf",
                "review_html",
            )
            for key in required_keys:
                self.assertIn(key, artifacts, f"缺少产物键 {key}: {list(artifacts.keys())}")
                p = Path(artifacts[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"产物缺失或为空 {key}: {p}")

            step_status = {s["name"]: s["status"] for s in manifest["steps"]}
            for ran in ("figures", "paper", "audit", "poster", "graphical_abstract", "review"):
                self.assertEqual(step_status[ran], "ok", manifest["steps"])
            self.assertEqual(step_status["brand"], "skipped")

    def test_bundle_yaml_brand_and_only_filter(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-bundle-yaml-") as td:
            proj_dir = Path(td) / "yaml_brand"
            proj_dir.mkdir(parents=True, exist_ok=True)
            yaml_path = proj_dir / "yf-project.yaml"
            yaml_path.write_text(
                """# 品牌与选择性阶段编排测试
project:
  title: "Celadon Studio VI 交付"
  palette: warm-editorial
  out_dir: out_brand
brand:
  name: "Celadon Studio"
  style: hexagon
  palette: warm-editorial
  subtitle: "Editorial & Academic Design System"
  tagline: "以感知均匀色板构筑长期品牌视觉秩序"
  export_pdf: true
  export_png: true
review:
  enabled: true
  title: "Celadon Studio 品牌审阅看板"
""",
                encoding="utf-8",
            )

            manifest = project_bundle.run_bundle(
                yaml_path,
                only={"brand", "review"},
            )
            self.assertTrue(manifest["ok"], manifest)

            step_status = {s["name"]: s["status"] for s in manifest["steps"]}
            self.assertEqual(step_status["brand"], "ok")
            self.assertEqual(step_status["review"], "ok")
            for skipped in ("figures", "paper", "audit", "poster", "graphical_abstract"):
                self.assertEqual(step_status[skipped], "skipped", manifest["steps"])

            artifacts = manifest["artifacts"]
            for key in ("brand_guidelines_html", "brand_guidelines_pdf", "review_html"):
                p = Path(artifacts[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"产物缺失或为空 {key}: {p}")

    def test_yf_design_bundle_cli_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES.get("bundle"), "project_bundle.py")
        total_cmds = sum(len(items) for _, items in yf_design.COMMAND_GROUPS)
        self.assertGreaterEqual(total_cmds, 29)

        cli_script = SCRIPTS / "yf_design.py"
        proc_help = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli_script), "bundle", "--help"],
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc_help.returncode, 0, proc_help.stderr)
        self.assertIn("init", proc_help.stdout)
        self.assertIn("run", proc_help.stdout)
        self.assertIn("validate", proc_help.stdout)

        with tempfile.TemporaryDirectory(prefix="yf-bundle-cli-") as td:
            proj_dir = Path(td) / "cli_proj"
            project_bundle.init_bundle_project(proj_dir, mode="brand", brand_name="CLI Brand")
            proc_val = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli_script), "bundle", "validate", str(proj_dir), "--json"],
                capture_output=True,
                encoding="utf-8",
                timeout=20,
            )
            self.assertEqual(proc_val.returncode, 0, f"STDOUT:\n{proc_val.stdout}\nSTDERR:\n{proc_val.stderr}")
            payload = json.loads(proc_val.stdout)
            self.assertTrue(payload["ok"], payload)
            self.assertEqual(payload["stages"], ["brand", "review"])


class V480PolishM2Tests(unittest.TestCase):
    def test_pdf_true_roman_and_arabic_page_numbers_via_pymupdf(self) -> None:
        import pymupdf

        spec = {
            "template": "cn-thesis-fudan",
            "palette": "academic-paper",
            "title": "基于感知均匀色彩空间的单源学术出版排版方法研究",
            "title_en": "Single-Source Academic Publishing Typography Based on Perceptually Uniform Color Spaces",
            "authors": ["张明远"],
            "school": "信息科学与工程学院",
            "major": "计算机科学与技术",
            "advisor": "李建国 教授",
            "student_id": "23210240001",
            "date": "2026年6月",
            "declaration": True,
            "toc": True,
            "abstract": "本文面向高校学位论文与顶会展板协同出版场景，提出一套单源多端渲染与版式审计引擎，实现封面、独创性声明、前置罗马页码与正文阿拉伯页码的零偏差出版级输出。",
            "keywords": ["学位论文", "单源出版", "页码重印", "OKLCH"],
            "abstract_en": "This thesis presents a single-source academic publishing engine with deterministic page numbering and visual auditing for formal university theses.",
            "keywords_en": ["Thesis", "Single-Source Publishing", "Page Numbering", "OKLCH"],
            "sections": [
                {
                    "heading": "绪论",
                    "paragraphs": [
                        "学位论文的页码规范要求封面与独创性声明不编页码，前置摘要与目录采用大写罗马数字从 I 起编，正文第一章起采用阿拉伯数字从 1 起编。",
                        "传统浏览器打印引擎难以可靠复位 CSS 命名页面计数器，通过 PyMuPDF 内容流精准抹除占位标记并居中落印标准衬线体页码，可实现零偏差交付。",
                    ],
                },
                {
                    "heading": "核心方法与实验验证",
                    "paragraphs": [
                        "本节构建端到端自动化验证流程，对导出 PDF 的每一页页脚区域进行坐标裁剪与文本提取，确保前置页与正文页的编号连续、无偏移、无残留标记。",
                        "实验结果表明，该方法在复旦、清华、北大等高校模板下均能稳定通过零残留与精确页码核验。",
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory(prefix="yf-m2-thesis-") as td:
            out_pdf = Path(td) / "fudan_thesis.pdf"
            res = pdf_builder.build_paper_pdf(spec, out_pdf)
            self.assertTrue(res["ok"], res)
            self.assertIn("page_numbering", res)
            pg = res["page_numbering"]
            self.assertTrue(pg["restamped"], pg)
            self.assertGreaterEqual(pg["front_pages"], 1)
            self.assertGreaterEqual(pg["body_pages"], 2)

            with pymupdf.open(out_pdf) as doc:
                self.assertGreaterEqual(len(doc), 5)
                for p_idx, page in enumerate(doc, start=1):
                    full_txt = page.get_text("text")
                    self.assertNotIn("YF-PG-FRONT", full_txt, f"第 {p_idx} 页残留 YF-PG-FRONT")
                    self.assertNotIn("YF-PG-BODY", full_txt, f"第 {p_idx} 页残留 YF-PG-BODY")

                def _footer_text(page_obj: Any) -> str:
                    clip = pymupdf.Rect(0, page_obj.rect.height - 62.0, page_obj.rect.width, page_obj.rect.height)
                    return page_obj.get_text("text", clip=clip).strip()

                # 第 1 页（封面）与第 2 页（独创性声明）底部无页码
                self.assertEqual(_footer_text(doc[0]), "")
                self.assertEqual(_footer_text(doc[1]), "")

                # 前置摘要/目录页从第 3 页起精确为 I, II, ...
                front_n = pg["front_pages"]
                for i in range(front_n):
                    expected_roman = pdf_builder._int_to_roman(i + 1)
                    self.assertEqual(_footer_text(doc[2 + i]), expected_roman)

                # 正文页紧接前置页后从 1, 2, ... 起编
                body_n = pg["body_pages"]
                for j in range(body_n):
                    self.assertEqual(_footer_text(doc[2 + front_n + j]), str(j + 1))

    def test_academic_poster_from_md_polish_p2(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-m2-poster-") as td:
            root = Path(td)
            chart_spec = {
                "type": "bar",
                "title": "单源引擎吞吐对比",
                "categories": ["Baseline A", "Baseline B", "本文方法"],
                "series": [{"name": "Score", "values": [78.4, 83.2, 94.6]}],
                "highlight_ours": True,
            }
            (root / "exp.chart.json").write_text(json.dumps(chart_spec, ensure_ascii=False), encoding="utf-8")

            md_text = """---
title: 单源出版引擎视觉打磨验证展板
author: 张明远
affiliation: 复旦大学信息学院
palette: academic-paper
---

## 1. 交错内容与核心公式

首段文字介绍单源引擎如何解析行内公式 $E = mc^2$ 并防止行尾腰斩。

$$
\\mathcal{L}(\\theta) = \\sum_{i=1}^{N} w_i \\cdot \\ell_i(\\theta)
$$

第二段文字紧随公式之后，用于验证卡片交错块顺序不被重排。

```python
def render_once(spec):
    return build_all(spec)
```

## 2. 实验结果与三线表对比

| 方法 | 准确率 (%) | 耗时 (ms) |
| --- | --- | --- |
| Baseline A | 81.2 | 42.0 |
| Baseline B | 86.5 | 38.5 |
| 本文方法 | 94.8 | 21.3 |

![各方法吞吐量对比](exp.chart.json)

## 3. 消融分析

- 启用焦点高亮后，最优方法视觉辨识速度显著提升。
- 竖版双栏按权重动态规划切分后，左右栏底部更加齐平。

## 4. 总结与展望

通过 PyMuPDF 后处理与展板细节清零，实现全栈出版级零瑕疵交付。
"""
            md_path = root / "paper.md"
            md_path.write_text(md_text, encoding="utf-8")

            spec = academic_poster.spec_from_markdown(md_path, preset="a0-portrait")
            res = academic_poster.build_conference_poster(
                spec,
                root / "poster_polish_p2",
                preset="a0-portrait",
                formats=("html",),
            )
            self.assertTrue(res["ok"], res)
            html_out = Path(res["outputs"]["html"]).read_text(encoding="utf-8")

            self.assertIn("图 1.", html_out)
            self.assertIn("row-highlight", html_out)
            self.assertIn("white-space: nowrap", html_out)

            # 验证首节交错块顺序：首段 -> 公式 -> 第二段 -> 代码块
            pos_p1 = html_out.find("首段文字介绍单源引擎")
            pos_eq = html_out.find('class="eq-box"')
            pos_p2 = html_out.find("第二段文字紧随公式之后")
            pos_code = html_out.find('class="poster-code-wrap"')
            self.assertGreater(pos_p1, -1)
            self.assertTrue(pos_p1 < pos_eq < pos_p2 < pos_code, (pos_p1, pos_eq, pos_p2, pos_code))

    def test_figure_chart_single_bar_focus_highlight(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-m2-bar-") as td:
            root = Path(td)
            spec_ours = {
                "type": "bar",
                "title": "Single Bar Focus (Ours)",
                "categories": ["Baseline A", "Baseline B", "Ours"],
                "series": [{"name": "F1", "values": [76.2, 82.5, 93.4]}],
                "highlight_ours": True,
                "show_values": True,
            }
            res_ours = figure_chart.render_figure(
                spec_ours,
                root / "bar_ours",
                formats=("png", "pdf"),
                dpi=300,
                palette_name="academic-paper",
            )
            self.assertTrue(res_ours["ok"], res_ours)
            for fmt in ("png", "pdf"):
                p = Path(res_ours["outputs"][fmt])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, p)

            spec_labels = {
                "type": "bar",
                "title": "Single Bar Focus (Explicit Labels)",
                "categories": ["Method A", "Method B", "Method C"],
                "series": [{"name": "Acc", "values": [71.0, 91.8, 79.4]}],
                "highlight_labels": ["Method B"],
                "show_values": True,
            }
            res_labels = figure_chart.render_figure(
                spec_labels,
                root / "bar_labels",
                formats=("png", "pdf"),
                dpi=300,
                palette_name="academic-paper",
            )
            self.assertTrue(res_labels["ok"], res_labels)
            for fmt in ("png", "pdf"):
                p = Path(res_labels["outputs"][fmt])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, p)

    def test_brand_guide_print_swatch_val_tightened(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-m2-brand-") as td:
            out_dir = Path(td) / "brand_vi"
            res = brand_guide.build_brand_guidelines(
                "Celadon Studio",
                out_dir,
                palette_name="warm-editorial",
                export_pdf=False,
                export_png=False,
            )
            self.assertTrue(res["ok"], res)
            html_path = Path(res["html"])
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("0.69rem", html_text)
            self.assertIn("letter-spacing: -0.01em", html_text)

            audit = ui_audit.audit_paths([html_path])
            self.assertEqual(audit["error_count"], 0, audit)
            self.assertEqual(audit["warning_count"], 0, audit)


if __name__ == "__main__":
    unittest.main()
