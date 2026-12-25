"""v4.1.0 M1 综合验收测试：GB/T 7714-2015 参考文献引擎 + 中国高校学位论文模板（清华/北大/浙大）全链路验证。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import docx  # noqa: E402
import fitz  # noqa: E402
import docx_builder  # noqa: E402
import gbt7714  # noqa: E402
import latex_builder  # noqa: E402
import paper_ingest  # noqa: E402
import pdf_builder  # noqa: E402
import thesis_presets  # noqa: E402


def _make_sample_png(path: Path) -> Path:
    """生成一张合法的最小 PNG 图像供插图测试使用（纯标准库）。"""
    import struct
    import zlib

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    w, h = 64, 48
    raw = b"".join(b"\x00" + b"\x22\x55\x88" * w for _ in range(h))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    return path


def test_gbt7714_types_authors_compression_and_author_year() -> None:
    """测试 GB/T 7714-2015 的 12+ 文献类型、中英文作者规范、顺序编号压缩、著者-出版年制与字段审计。"""
    sample_bib = r"""
@article{cn_journal,
  author = {张三 and 李四 and 王五 and 赵六},
  title = {面向智能排版的多模态文档结构分析},
  journal = {计算机学报},
  year = {2024},
  volume = {47},
  number = {3},
  pages = {512--528},
  doi = {10.11897/SP.J.1016.2024.00512}
}

@article{en_journal_ol,
  author = {Vaswani, Ashish and Shazeer, Noam and Parmar, Niki and Uszkoreit, Jakob},
  title = {Attention Is All You Need},
  journal = {Journal of Machine Learning Research},
  year = {2023},
  volume = {24},
  number = {1},
  pages = {1--30},
  url = {https://jmlr.org/papers/v24/attention.pdf},
  urldate = {2026-03-01}
}

@book{cn_book,
  author = {周志华},
  title = {机器学习},
  address = {北京},
  publisher = {清华大学出版社},
  year = {2016},
  pages = {15--42}
}

@inproceedings{en_conf,
  author = {Kaiming He and Xiangyu Zhang and Shaoqing Ren},
  title = {Deep Residual Learning for Image Recognition},
  booktitle = {Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition},
  address = {Las Vegas},
  publisher = {IEEE},
  year = {2016},
  pages = {770--778}
}

@phdthesis{cn_thesis,
  author = {陈明},
  title = {大规模中文学术文档自动化排版关键技术研究},
  address = {北京},
  school = {清华大学},
  year = {2025}
}

@techreport{cn_report,
  author = {中国信息通信研究院},
  title = {人工智能生成内容白皮书},
  address = {北京},
  institution = {中国信息通信研究院},
  year = {2025}
}

@standard{cn_std,
  author = {全国信息与文献标准化技术委员会},
  title = {信息与文献 参考文献著录规则: GB/T 7714-2015},
  address = {北京},
  publisher = {中国标准出版社},
  year = {2015}
}

@patent{cn_patent,
  author = {刘洋},
  title = {一种基于语义约束的版面优化方法},
  number = {CN116000001A},
  year = {2024}
}

@newspaper{cn_news,
  author = {人民日报记者},
  title = {推动高水平科技自立自强},
  newspaper = {人民日报},
  date = {2025-03-10},
  pages = {01}
}

@online{web_ref,
  author = {OpenAI},
  title = {Technical Report on Multimodal Models},
  year = {2025},
  url = {https://example.org/report},
  urldate = {2026-04-01}
}

@dataset{db_ref,
  author = {林晓},
  title = {中文科技论文多栏版面标注数据集},
  year = {2024},
  url = {https://example.org/dataset}
}

@software{cp_ref,
  author = {Guido van Rossum},
  title = {Python Programming Language},
  year = {2025},
  url = {https://www.python.org}
}

@misc{z_ref,
  author = {王芳},
  title = {学术排版内部技术备忘录},
  year = {2024}
}
"""
    entries = gbt7714.parse_bibtex_entries(sample_bib)
    assert len(entries) == 13, f"expected 13 entries, got {len(entries)}"

    by_key = {e["key"]: e for e in entries}
    expected_types = {
        "cn_journal": "[J]",
        "en_journal_ol": "[J/OL]",
        "cn_book": "[M]",
        "en_conf": "[C]",
        "cn_thesis": "[D]",
        "cn_report": "[R]",
        "cn_std": "[S]",
        "cn_patent": "[P]",
        "cn_news": "[N]",
        "web_ref": "[EB/OL]",
        "db_ref": "[DB/OL]",
        "cp_ref": "[CP/OL]",
        "z_ref": "[Z]",
    }
    for k, tag in expected_types.items():
        got_tag = gbt7714.infer_ref_type(by_key[k])
        assert got_tag == tag, f"{k}: expected {tag}, got {got_tag}"
        formatted = gbt7714.format_reference_gbt7714(by_key[k])
        assert tag in formatted, f"{k}: tag {tag} missing in {formatted}"

    # 显式 ref_type 覆盖
    override_e = dict(by_key["z_ref"], ref_type="M/OL")
    assert gbt7714.infer_ref_type(override_e) == "[M/OL]"

    # 中英文作者截断与大小写格式
    fmt_cn_j = gbt7714.format_reference_gbt7714(by_key["cn_journal"])
    assert "张三, 李四, 王五, 等." in fmt_cn_j, fmt_cn_j
    assert "2024, 47(3): 512-528" in fmt_cn_j, fmt_cn_j

    fmt_en_j = gbt7714.format_reference_gbt7714(by_key["en_journal_ol"])
    assert "VASWANI A, SHAZEER N, PARMAR N, et al." in fmt_en_j, fmt_en_j

    fmt_en_c = gbt7714.format_reference_gbt7714(by_key["en_conf"])
    assert "HE K, ZHANG X, REN S." in fmt_en_c, fmt_en_c
    assert "//" in fmt_en_c, fmt_en_c

    # 顺序编号压缩
    assert gbt7714.compress_numeric_citations([1, 2, 3, 5]) == "[1-3, 5]"
    assert gbt7714.compress_numeric_citations([1, 2]) == "[1, 2]"
    assert gbt7714.compress_numeric_citations([3, 1, 2, 7, 8, 9, 5]) == "[1-3, 5, 7-9]"

    # 著者-出版年制 + 同作者同年 a/b 消歧
    ay_entries = [
        {"key": "z2024b", "type": "article", "author": "张三", "title": "论文乙", "journal": "软件学报", "year": "2024"},
        {"key": "z2024a", "type": "article", "author": "张三", "title": "论文甲", "journal": "计算机学报", "year": "2024"},
        {"key": "v2017", "type": "inproceedings", "author": "Ashish Vaswani and Noam Shazeer and Niki Parmar and Jakob Uszkoreit", "title": "Attention", "booktitle": "NeurIPS", "year": "2017"},
    ]
    bib_ay = gbt7714.format_bibliography(ay_entries, style="author-year")
    assert bib_ay["style"] == "author-year"
    disamb_years = sorted(bib_ay["key_to_item"][k]["year_disamb"] for k in ("z2024a", "z2024b"))
    assert disamb_years == ["2024a", "2024b"], disamb_years
    inline_ay = gbt7714.format_inline_citation(["z2024a", "v2017"], bib_ay, output_format="text")
    assert "张三" in inline_ay and "2024" in inline_ay and "Vaswani et al., 2017" in inline_ay, inline_ay

    # 字段完整性审计
    bad_entries = [
        {"key": "bad_j", "type": "article", "author": "张三", "title": "缺年份缺期刊"},
        {"key": "bad_ol", "type": "online", "author": "OpenAI", "title": "缺链接", "year": "2025"},
    ]
    lint_res = gbt7714.lint_references(bad_entries)
    assert not lint_res["ok"] and lint_res["warning_count"] >= 3, lint_res

    # CLI 子命令测试（format + lint --strict）
    with tempfile.TemporaryDirectory() as td:
        bib_file = Path(td) / "refs.bib"
        bib_file.write_text(sample_bib, encoding="utf-8")
        p_fmt = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "gbt7714.py"), "format", "--bib", str(bib_file), "--style", "numeric"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert p_fmt.returncode == 0, p_fmt.stderr
        assert "[J]" in p_fmt.stdout and "[M]" in p_fmt.stdout and "[C]" in p_fmt.stdout

        bad_json = Path(td) / "bad.json"
        bad_json.write_text(json.dumps(bad_entries, ensure_ascii=False), encoding="utf-8")
        p_lint = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "gbt7714.py"), "lint", "--json", str(bad_json), "--strict"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        assert p_lint.returncode == 1, f"expected strict lint exit 1, got {p_lint.returncode}"
    print("[OK] test_gbt7714_types_authors_compression_and_author_year")


def test_thesis_presets_api() -> None:
    """测试学位论文预设参数、中文数字转换与元数据覆盖（兼容后续新增高校预设）。"""
    for expected_tpl in (
        "cn-thesis",
        "cn-thesis-tsinghua",
        "cn-thesis-pku",
        "cn-thesis-zju",
    ):
        assert expected_tpl in thesis_presets.THESIS_TEMPLATE_NAMES
    assert thesis_presets.int_to_chinese(1) == "一"
    assert thesis_presets.int_to_chinese(10) == "十"
    assert thesis_presets.int_to_chinese(12) == "十二"
    assert thesis_presets.int_to_chinese(20) == "二十"

    assert thesis_presets.format_chapter_heading(1, "1 引言", style="arabic") == "第 1 章 引言"
    assert thesis_presets.format_chapter_heading(2, "第 2 章 相关工作", style="chinese") == "第二章 相关工作"
    assert thesis_presets.format_numbered_label("figure", 1, 2, chapter_numbering=True, sep="-") == "图 1-2"
    assert thesis_presets.format_numbered_label("table", 2, 1, chapter_numbering=True, sep=".") == "表 2.1"
    assert thesis_presets.format_numbered_label("equation", 3, 1, chapter_numbering=True, sep="-") == "(3-1)"

    tsinghua = thesis_presets.resolve_thesis_meta({"title": "测试论文"}, template_name="cn-thesis-tsinghua")
    assert tsinghua["university"] == "清华大学"
    assert tsinghua["number_sep"] == "-"
    assert tsinghua["chapter_numbering"] is True
    assert tsinghua["formal_thesis_mode"] is True

    pku = thesis_presets.resolve_thesis_meta({"title": "测试论文"}, template_name="cn-thesis-pku")
    assert pku["university"] == "北京大学"
    assert pku["chapter_heading_style"] == "chinese"
    assert pku["number_sep"] == "."
    assert pku["margins_cm"]["left"] == 2.8

    zju = thesis_presets.resolve_thesis_meta({"title": "测试论文"}, template_name="cn-thesis-zju")
    assert zju["university"] == "浙江大学"
    assert zju["bilingual_cover"] is True
    assert zju["number_sep"] == "."

    generic = thesis_presets.resolve_thesis_meta({"title": "普通学位论文"}, template_name="cn-thesis")
    assert generic["formal_thesis_mode"] is False
    assert generic["chapter_numbering"] is False
    print("[OK] test_thesis_presets_api")


def _build_thesis_markdown(template_name: str, *, bib_style: str = "numeric", fig_rel: str = "fig1.png") -> tuple[str, str]:
    md = f"""---
title: 基于多模态版面约束的学术论文自动排版研究
title_en: Research on Automated Academic Typesetting with Multimodal Layout Constraints
authors:
  - 林晨
affiliation: 计算机科学与技术系
date: 2026年5月
template: {template_name}
latex_template: {template_name}
bib_style: {bib_style}
cite_superscript: {"true" if bib_style == "numeric" else "false"}
thesis_meta:
  degree: 硕士学位论文
  school: 计算机科学与技术系
  major: 计算机科学与技术
  student_id: 2024210001
  advisor: 张伟 教授
  classification: TP391
  udc: 004.9
  declaration: true
  acknowledgements: 衷心感谢导师张伟教授在课题研究与论文撰写全过程中的悉心指导。
keywords:
  - 学术排版
  - GB/T 7714
  - 学位论文
keywords_en:
  - Academic Typesetting
  - GB/T 7714
  - Thesis Template
---

## 摘要

本文针对高校学位论文多格式同步编排问题，提出一套单源驱动的自动化排版引擎，支持顺序编码制与著者-出版年制。

## Abstract

This thesis presents a single-source automated academic typesetting engine supporting Chinese university thesis presets and GB/T 7714-2015 references.

# 1 绪论

学术出版与学位论文排版对格式规范要求极高 [@zhang2024; @zhou2016; @he2016]。如图 @fig:arch 所示，系统在单源 Markdown 基础上统一输出 DOCX、PDF 与 LaTeX 工程。

![系统总体架构]({fig_rel}){{#fig:arch}}

# 2 方法设计

核心目标函数如式 @eq:loss 所示，实验指标汇总见表 @tab:metrics [@vaswani2017]。

$$
\\mathcal{{L}}(\\theta) = \\sum_{{i=1}}^{{N}} \\ell(f_\\theta(x_i), y_i)
$$ {{#eq:loss}}

| 方案 | 排版耗时(s) | 规范通过率(%) |
| --- | --- | --- |
| 传统手工 | 120.5 | 86.0 |
| 本文引擎 | 3.2 | 99.6 |
Table: 不同排版方案性能对比 {{#tab:metrics}}

# 3 实验与总结

综合测试表明，本文方法在多校学位论文模板与参考文献著录规则上均达到了出版级质量。
"""
    bib = r"""
@article{zhang2024,
  author = {张三 and 李四 and 王五 and 赵六},
  title = {智能文档版面生成方法研究},
  journal = {计算机学报},
  year = {2024},
  volume = {47},
  number = {2},
  pages = {210--225}
}

@book{zhou2016,
  author = {周志华},
  title = {机器学习},
  address = {北京},
  publisher = {清华大学出版社},
  year = {2016}
}

@inproceedings{he2016,
  author = {Kaiming He and Xiangyu Zhang and Shaoqing Ren and Jian Sun},
  title = {Deep Residual Learning for Image Recognition},
  booktitle = {Proceedings of the IEEE CVPR},
  address = {Las Vegas},
  publisher = {IEEE},
  year = {2016},
  pages = {770--778}
}

@inproceedings{vaswani2017,
  author = {Ashish Vaswani and Noam Shazeer and Niki Parmar and Jakob Uszkoreit},
  title = {Attention Is All You Need},
  booktitle = {Advances in Neural Information Processing Systems},
  year = {2017},
  pages = {5998--6008}
}
"""
    return md, bib


def test_end_to_end_university_templates_and_tectonic() -> None:
    """端到端测试清华/北大/浙大单源编译（DOCX + HTML/PDF + LaTeX）与 Tectonic 真编译。"""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _make_sample_png(tmp / "fig1.png")

        # 1. 清华模板（numeric + 真实 Tectonic 编译）
        md_th, bib_th = _build_thesis_markdown("cn-thesis-tsinghua", bib_style="numeric")
        md_path = tmp / "tsinghua.md"
        bib_path = tmp / "refs.bib"
        md_path.write_text(md_th, encoding="utf-8")
        bib_path.write_text(bib_th, encoding="utf-8")

        out_th = tmp / "out_tsinghua"
        res_th = paper_ingest.compile_markdown_paper(
            md_path,
            out_th,
            bib_path=bib_path,
            targets=("docx", "latex"),
            latex_template="cn-thesis-tsinghua",
            compile_tex=True,
        )
        assert res_th["ok"], json.dumps(res_th, ensure_ascii=False, indent=2)

        # 验证 DOCX
        doc_th = docx.Document(str(out_th / "tsinghua.docx"))
        docx_text = "\n".join(p.text for p in doc_th.paragraphs)
        for tbl in doc_th.tables:
            for row in tbl.rows:
                docx_text += "\n" + " ".join(c.text for c in row.cells)
        assert "清华大学" in docx_text
        assert "独创性声明" in docx_text
        assert "第 1 章 绪论" in docx_text
        assert "图 1-1" in docx_text
        assert "表 2-1" in docx_text
        assert "(2-1)" in docx_text
        assert "[1-3]" in docx_text
        assert "[J]" in docx_text and "[M]" in docx_text
        assert "致谢" in docx_text

        # 验证 PDF HTML 渲染
        spec_th = json.loads((out_th / "tsinghua.paper.json").read_text(encoding="utf-8"))
        html_th = pdf_builder.render_paper_html(spec_th, base_dir=tmp)
        assert "清华大学" in html_th
        assert "独创性声明" in html_th
        assert "第 1 章 绪论" in html_th
        assert "图 1-1" in html_th
        assert "表 2-1" in html_th
        assert "(2-1)" in html_th
        assert "[1-3]" in html_th
        assert "[J]" in html_th and "[M]" in html_th
        assert "致谢" in html_th

        # 验证 Tectonic 真编译出的 PDF
        tex_res = res_th["outputs"]["latex"]["build"]
        assert tex_res["ok"], json.dumps(tex_res, ensure_ascii=False, indent=2)
        assert tex_res["engine"] in ("tectonic", "xelatex", "lualatex"), tex_res
        pdf_path = Path(tex_res["output"])
        assert pdf_path.is_file()
        with fitz.open(str(pdf_path)) as pdf_doc:
            assert pdf_doc.page_count >= 4, f"expected >=4 pages, got {pdf_doc.page_count}"
            full_pdf_text = "\n".join(page.get_text("text") for page in pdf_doc)
        assert "清华大学" in full_pdf_text
        assert "独创性声明" in full_pdf_text
        assert "1-1" in full_pdf_text
        assert "[J]" in full_pdf_text and "[M]" in full_pdf_text
        assert "致谢" in full_pdf_text or "致" in full_pdf_text

        # 2. 北大模板（汉字章号 + '.' 分隔）
        md_pku, _ = _build_thesis_markdown("cn-thesis-pku", bib_style="numeric")
        pku_md = tmp / "pku.md"
        pku_md.write_text(md_pku, encoding="utf-8")
        out_pku = tmp / "out_pku"
        res_pku = paper_ingest.compile_markdown_paper(
            pku_md, out_pku, bib_path=bib_path, targets=("docx", "latex"), latex_template="cn-thesis-pku", compile_tex=False
        )
        assert res_pku["ok"], res_pku
        spec_pku = json.loads((out_pku / "pku.paper.json").read_text(encoding="utf-8"))
        html_pku = pdf_builder.render_paper_html(spec_pku, base_dir=tmp)
        assert "北京大学" in html_pku and "第一章 绪论" in html_pku and "图 1.1" in html_pku and "表 2.1" in html_pku
        tex_pku = (out_pku / "latex" / "main.tex").read_text(encoding="utf-8")
        assert r"\chinese{section}" in tex_pku and r"\arabic{section}.\arabic{figure}" in tex_pku

        # 3. 浙大模板（中英文双题名 + '.' 分隔）
        md_zju, _ = _build_thesis_markdown("cn-thesis-zju", bib_style="numeric")
        zju_md = tmp / "zju.md"
        zju_md.write_text(md_zju, encoding="utf-8")
        out_zju = tmp / "out_zju"
        res_zju = paper_ingest.compile_markdown_paper(
            zju_md, out_zju, bib_path=bib_path, targets=("docx", "latex"), latex_template="cn-thesis-zju", compile_tex=False
        )
        assert res_zju["ok"], res_zju
        spec_zju = json.loads((out_zju / "zju.paper.json").read_text(encoding="utf-8"))
        html_zju = pdf_builder.render_paper_html(spec_zju, base_dir=tmp)
        assert "浙江大学" in html_zju and "Research on Automated Academic Typesetting" in html_zju and "图 1.1" in html_zju

        # 4. 著者-出版年制全链路（DOCX + HTML + LaTeX Tectonic 真编译）
        md_ay, _ = _build_thesis_markdown("cn-thesis-tsinghua", bib_style="author-year")
        ay_md = tmp / "ay.md"
        ay_md.write_text(md_ay, encoding="utf-8")
        out_ay = tmp / "out_ay"
        res_ay = paper_ingest.compile_markdown_paper(
            ay_md, out_ay, bib_path=bib_path, targets=("docx", "latex"), latex_template="cn-thesis-tsinghua", compile_tex=True
        )
        assert res_ay["ok"], json.dumps(res_ay, ensure_ascii=False, indent=2)
        assert res_ay["outputs"]["latex"]["build"]["ok"], res_ay["outputs"]["latex"]["build"]
        doc_ay = docx.Document(str(out_ay / "ay.docx"))
        ay_docx_txt = "\n".join(p.text for p in doc_ay.paragraphs)
        assert "张三等, 2024" in ay_docx_txt or "Vaswani et al., 2017" in ay_docx_txt, ay_docx_txt
        spec_ay = json.loads((out_ay / "ay.paper.json").read_text(encoding="utf-8"))
        html_ay = pdf_builder.render_paper_html(spec_ay, base_dir=tmp)
        assert "Vaswani et al., 2017" in html_ay and "ref-ay" in html_ay
    print("[OK] test_end_to_end_university_templates_and_tectonic")


def test_regression_existing_templates() -> None:
    """回归校验：已有 cn-thesis / cn-article / ieee / acm / arxiv 与 parse_bibtex 向后兼容。"""
    bib = "@inproceedings{vaswani2017, author={Ashish Vaswani}, title={Attention Is All You Need}, booktitle={NeurIPS}, year={2017}}"
    parsed = paper_ingest.parse_bibtex(bib)
    assert len(parsed) == 1 and parsed[0]["type"] == "inproceedings"

    spec = {
        "title": "回归测试论文",
        "authors": ["测试作者"],
        "affiliation": "测试机构",
        "date": "2026年",
        "abstract": "测试摘要 [@vaswani2017]。",
        "keywords": ["测试"],
        "sections": [
            {"heading": "1 引言", "paragraphs": ["正文引用 [@vaswani2017]。"]},
            {"heading": "2 总结", "paragraphs": ["结论段落。"]},
        ],
        "references": parsed,
    }
    with tempfile.TemporaryDirectory() as td:
        for tpl in ("cn-thesis", "cn-article", "ieee", "acm", "arxiv"):
            res = latex_builder.generate_latex_project(spec, Path(td) / tpl, template=tpl)
            assert res["ok"], f"{tpl} failed lint: {res}"
        # 确认 HTML 仍保留经典 href="#ref-1">[1]</a> 锚点
        html_out = pdf_builder.render_paper_html(spec)
        assert '<a class="cite-link" href="#ref-1">[1]</a>' in html_out
        assert '<li id="ref-1">' in html_out
    print("[OK] test_regression_existing_templates")


import unittest


class V410ThesisGbt7714Tests(unittest.TestCase):
    def test_1_gbt7714_types_authors_compression_and_author_year(self) -> None:
        test_gbt7714_types_authors_compression_and_author_year()

    def test_2_thesis_presets_api(self) -> None:
        test_thesis_presets_api()

    def test_3_end_to_end_university_templates_and_tectonic(self) -> None:
        test_end_to_end_university_templates_and_tectonic()

    def test_4_regression_existing_templates(self) -> None:
        test_regression_existing_templates()

    def test_5_unified_cli_v410_subcommands(self) -> None:
        cli = SCRIPTS_DIR / "yf_design.py"
        for subcmd in ("bib", "stats", "studio"):
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli), subcmd, "--help"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{subcmd} --help failed: {proc.stderr}")

    def test_6_v410_cross_review_regressions(self) -> None:
        """回归验证：author-year 转义、gbt7714-author-year 识别、[N] newspaper、bibitem key 清洗、自定义 declaration 与 department 三端一致。"""
        # 1. author-year 行内引用按 latex / html / text 转义
        special_refs = [
            {
                "key": "smith_amp",
                "type": "article",
                "author": "张三&<研究组>",
                "title": "Escaping Test",
                "journal": "Test Journal",
                "year": "2025",
            },
            {
                "key": "news_rmrb",
                "type": "newspaper",
                "author": "本报评论员",
                "title": "深化科技体制改革",
                "newspaper": "人民日报",
                "date": "2025-05-01",
                "pages": "01",
            },
            {
                "key": "bad{key}\\sp 1",
                "type": "misc",
                "author": "张三",
                "title": "异常 Key 清洗测试",
                "year": "2024",
            },
        ]
        bib_ay = gbt7714.format_bibliography(special_refs, style="author-year")
        ay_tex = gbt7714.format_inline_citation(["smith_amp"], bib_ay, output_format="latex")
        ay_html = gbt7714.format_inline_citation(["smith_amp"], bib_ay, output_format="html")
        ay_txt = gbt7714.format_inline_citation(["smith_amp"], bib_ay, output_format="text")
        self.assertIn(r"\&", ay_tex)
        self.assertIn("&amp;", ay_html)
        self.assertIn("&lt;", ay_html)
        self.assertIn("&", ay_txt)
        self.assertIn("<", ay_txt)

        # 2. [N] 报纸文献输出 newspaper 字段
        news_fmt = gbt7714.format_reference_gbt7714(special_refs[1])
        self.assertIn("[N]", news_fmt)
        self.assertIn("人民日报", news_fmt)

        # 3. format_latex_bibliography 清洗异常 bibitem key
        bib_num = gbt7714.format_bibliography(special_refs, style="numeric")
        latex_bib = gbt7714.format_latex_bibliography(bib_num)
        self.assertNotIn(r"\bibitem{bad{key}\sp 1}", latex_bib)
        self.assertIn(r"\bibitem{bad_key_sp_1}", latex_bib)

        # 4. bib_style="gbt7714-author-year" + 自定义 declaration + department 三端一致
        custom_decl = "本论文为自定义独创性声明回归测试文本，完全由作者独立完成。"
        custom_dept = "电子信息与自动化学院"
        spec = {
            "title": "跨端一致性回归测试论文",
            "authors": ["王明"],
            "date": "2026年5月",
            "template": "cn-thesis-tsinghua",
            "latex_template": "cn-thesis-tsinghua",
            "bib_style": "gbt7714-author-year",
            "thesis_meta": {
                "degree": "硕士学位论文",
                "department": custom_dept,
                "major": "信息与通信工程",
                "advisor": "李教授",
                "declaration": custom_decl,
            },
            "abstract": "摘要引用 [@smith_amp]。",
            "sections": [
                {"heading": "1 引言", "paragraphs": ["正文著者年引用 [@smith_amp]。"]},
            ],
            "references": [special_refs[0]],
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # LaTeX
            tex_dir = root / "latex"
            tex_res = latex_builder.generate_latex_project(spec, tex_dir, template="cn-thesis-tsinghua")
            self.assertTrue(tex_res["ok"], tex_res)
            tex_src = (tex_dir / "main.tex").read_text(encoding="utf-8")
            self.assertIn(r"张三\&", tex_src)
            self.assertIn("2025", tex_src)
            self.assertNotIn(r"\cite{smith_amp}", tex_src)
            self.assertIn(custom_decl, tex_src)
            self.assertIn(custom_dept, tex_src)

            # PDF HTML
            html_out = pdf_builder.render_paper_html(spec)
            self.assertIn("张三&amp;&lt;研究组&gt;", html_out)
            self.assertIn("ref-ay", html_out)
            self.assertIn(custom_decl, html_out)
            self.assertIn(custom_dept, html_out)

            # DOCX
            docx_path = root / "out.docx"
            docx_builder.build_docx(spec, docx_path)
            doc_obj = docx.Document(str(docx_path))
            docx_all = "\n".join(p.text for p in doc_obj.paragraphs)
            for tbl in doc_obj.tables:
                for row in tbl.rows:
                    docx_all += "\n" + " ".join(c.text for c in row.cells)
            self.assertIn("张三&<研究组>", docx_all)
            self.assertIn(custom_decl, docx_all)
            self.assertIn(custom_dept, docx_all)

    def test_7_v411_b2_realworld_regressions(self) -> None:
        """v4.1.1 B2-a + B2-b 综合回归：多行 YAML、单数 author、代码块标题、blocks 自然顺序、三端 xref 去重、GB/T 7714 与 PDF 数学/学位论文。"""
        md_src = r"""---
title: 面向长序列状态空间建模的实时推理优化研究
title_en: Real-Time Inference Optimization for Long-Sequence State Space Modeling
author: 林思远
affiliation: 自动化系
date: 2026年6月
template: cn-thesis-tsinghua
latex_template: cn-thesis-tsinghua
bib_style: numeric
cite_superscript: true
thesis_meta:
  degree: 硕士学位论文
  school: 自动化系
  major: 控制科学与工程
  student_id: 2024310088
  advisor: 周明 教授
  classification: TP18
  udc: 004.8
  declaration: true
  acknowledgements: |
    衷心感谢导师周明教授在课题构思与实验设计阶段的悉心指导。
    感谢实验室各位同学在系统联调与算子验证中的鼎力相助。
keywords:
  - 状态空间模型
  - 推理优化
keywords_en:
  - State Space Models
  - Inference Optimization
---

## 摘要

本文研究了复杂度为 $\mathcal{O}(L \log L)$ 的稀疏状态更新算子，并在代价函数 $\mathcal{J}(\theta)$ 下给出收敛性证明。

## Abstract

This thesis studies real-time state space inference with $\mathcal{O}(L \log L)$ complexity.

# 1 绪论

如图 @fig:a 所示，离散步长变化量满足 $\Delta_t$。多项最新工作验证了该趋势 [@k6; @k7]。

![系统架构图](fig_a.png){#fig:a}

# 2 方法与理论分析

## 2.1 核心目标与算法流程

先导段落说明优化目标如式 @eq:b 所示，结合定理 @thm:d 与算法 @alg:e 可得低延迟实现，实验汇总见表 @tab:c。

$$
\mathcal{J}(\theta) = \sum_{t=1}^{T} \frac{\|\Delta_t\|_2^2}{\max(\sigma_t, \epsilon)}
$$ {#eq:b}

:::theorem title="一致性收敛" label="thm:d"
在有界步长条件下，目标函数 $\mathcal{J}(\theta)$ 单调下降。
:::

:::algorithm title="增量状态更新" label="alg:e"
输入：当前状态 $h_{t-1}$ 与步长 $\Delta_t$。
步骤 1：更新状态并返回输出。
:::

```python title="核心片段"
def step(h, delta):
    return h + delta
```

后置总结段落确认公式位于定理、算法与代码之前。

<!-- caption: 延迟与精度对比 {#tab:c} -->
| 方案 | 延迟(ms) | 精度(%) |
| :--- | ---: | ---: |
| 基线 | 18.4 | 91.2 |
| 本文 | 4.1 | 93.8 |
<!-- note: 注：所有指标均在单卡环境下测得。 -->
"""
        bib_src = r"""
@article{k1, author={张三}, title={文献1}, journal={软件学报}, year={2021}, volume={32}, number={1}, pages={1--10}}
@article{k2, author={李四}, title={文献2}, journal={计算机学报}, year={2022}, volume={45}, number={2}, pages={11--20}}
@article{k3, author={王五}, title={文献3}, journal={自动化学报}, year={2023}, volume={49}, number={3}, pages={21--30}}
@article{k4, author={赵六}, title={文献4}, journal={电子学报}, year={2023}, volume={51}, number={4}, pages={31--40}}
@article{k5, author={孙七}, title={文献5}, journal={通信学报}, year={2024}, volume={45}, number={5}, pages={41--50}}
@article{k6, author={AT&T Research Labs}, title={Large-Scale Speech Systems}, journal={IEEE Signal Processing Magazine}, year={2023}, volume={40}, number={2}, pages={12--25}}
@inproceedings{k7, author={Ashish Vaswani and Noam Shazeer and Niki Parmar and Jakob Uszkoreit}, title={Attention Is All You Need}, booktitle={NeurIPS}, year={2017}, pages={5998--6008}}
@newspaper{k8, author={人民日报}, title={加快人工智能算力基础设施建设}, newspaper={人民日报}, date={2024-09-18}, pages={02}}
"""
        # 1. YAML 多行 acknowledgements + 单数 author + 代码块 title/lang 解析
        parsed = paper_ingest.parse_markdown_paper(md_src)
        ack_val = parsed.get("thesis_meta", {}).get("acknowledgements", "")
        self.assertIn("衷心感谢导师周明教授", ack_val)
        self.assertIn("感谢实验室各位同学", ack_val)
        self.assertNotEqual(ack_val.strip(), "|")
        self.assertIn("林思远", parsed.get("authors", []))

        sec2_sub = parsed["sections"][1]["subsections"][0]
        self.assertTrue(sec2_sub.get("blocks"), "应生成 blocks 顺序数组")
        cb0 = sec2_sub["code_blocks"][0]
        self.assertEqual(cb0.get("lang"), "python")
        self.assertEqual(cb0.get("caption"), "核心片段")

        # 2. gbt7714 机构作者不倒置 + author-year 报纸日期与 et al., 2017.
        bib_entries = gbt7714.parse_bibtex_entries(bib_src)
        by_key = {e["key"]: e for e in bib_entries}
        att_fmt = gbt7714.format_reference_gbt7714(by_key["k6"])
        self.assertIn("AT&T Research Labs", att_fmt)
        self.assertNotIn("LABS AR", att_fmt)

        bib_ay = gbt7714.format_bibliography(bib_entries, style="author-year")
        ay_texts = "\n".join(it["formatted"] for it in bib_ay["items"])
        self.assertIn("2024-09-18", ay_texts)
        self.assertIn("et al., 2017.", ay_texts)

        # 3. 端到端三端生成（DOCX + PDF HTML + LaTeX + Tectonic）
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            _make_sample_png(tmp / "fig_a.png")
            md_path = tmp / "b2_thesis.md"
            bib_path = tmp / "refs.bib"
            md_path.write_text(md_src, encoding="utf-8")
            bib_path.write_text(bib_src, encoding="utf-8")

            out_dir = tmp / "out_num"
            res = paper_ingest.compile_markdown_paper(
                md_path,
                out_dir,
                bib_path=bib_path,
                targets=("docx", "latex"),
                latex_template="cn-thesis-tsinghua",
                compile_tex=True,
            )
            self.assertTrue(res["ok"], json.dumps(res, ensure_ascii=False, indent=2))

            # 3a. DOCX 断言：作者、blocks 顺序、xref 去重、代码块标题、静态目录、无 NUMPAGES
            docx_path = out_dir / "b2_thesis.docx"
            doc_obj = docx.Document(str(docx_path))
            ordered_items: list[str] = []
            for child in doc_obj.element.body:
                tag = child.tag.rsplit("}", 1)[-1]
                if tag == "p":
                    ordered_items.append(docx_builder._extract_paragraph_text(child))
                elif tag == "tbl":
                    tbl_txt = " ".join(
                        docx_builder._extract_paragraph_text(p)
                        for p in child.iter(f"{{{docx_builder.W_NS}}}p")
                    )
                    ordered_items.append(tbl_txt)
            joined_docx = "\n".join(ordered_items)

            self.assertIn("林思远", joined_docx)
            self.assertNotIn("PYTHON TITLE=", joined_docx.upper())
            self.assertIn("核心片段", joined_docx)
            self.assertIn("目  录", joined_docx)
            self.assertNotIn("图 图", joined_docx)
            self.assertNotIn("式 式", joined_docx)
            self.assertNotIn("表 表", joined_docx)
            self.assertNotIn("定理 定理", joined_docx)
            self.assertNotIn("算法 算法", joined_docx)

            # 验证公式严格排在定理、算法、代码之前
            pos_eq_docx = joined_docx.find("(2-1)")
            pos_thm_docx = joined_docx.find("定理 2-1")
            pos_alg_docx = joined_docx.find("算法 2-1")
            pos_code_docx = joined_docx.find("def step(h, delta):")
            self.assertGreater(pos_eq_docx, -1)
            self.assertGreater(pos_thm_docx, pos_eq_docx, "DOCX 中公式 (2-1) 应排在定理 2-1 之前")
            self.assertGreater(pos_alg_docx, pos_thm_docx, "DOCX 中定理 2-1 应排在算法 2-1 之前")
            self.assertGreater(pos_code_docx, pos_alg_docx, "DOCX 中算法 2-1 应排在代码块之前")

            # 验证 DOCX 正文页脚不使用 NUMPAGES 且公式表含 fixed 宽度与 oMathPara
            import zipfile
            with zipfile.ZipFile(docx_path, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertIn("oMathPara", doc_xml)
                self.assertIn('w:tblLayout w:type="fixed"', doc_xml)
                footer_xmls = [zf.read(n).decode("utf-8") for n in zf.namelist() if "footer" in n]
                self.assertFalse(any("NUMPAGES" in fx for fx in footer_xmls), "正式学位论文页脚不应使用 NUMPAGES")

            # 3b. PDF HTML 断言：blocks 顺序、xref 去重、无 mathcal 裸露、句号不进下标、目录页、定理/算法按章编号、压缩引用
            spec = json.loads((out_dir / "b2_thesis.paper.json").read_text(encoding="utf-8"))
            html_out = pdf_builder.render_paper_html(spec, base_dir=tmp)
            self.assertIn("林思远", html_out)
            self.assertNotIn("PYTHON TITLE=", html_out.upper())
            self.assertNotIn("mathcal", html_out, "PDF HTML 不应裸露 mathcal 源码")
            self.assertNotIn("<sub>。</sub>", html_out, "中文句号不应被吞入下标")
            self.assertNotIn("<sub>t。</sub>", html_out, "中文句号不应与变量一同被吞入下标")
            self.assertIn('class="thesis-toc"', html_out)
            self.assertIn("目　录", html_out)
            self.assertIn("定理 2-1", html_out)
            self.assertIn("算法 2-1", html_out)
            # 确认双文献引用 [@k6; @k7] 被压缩为 [1, 2]（按引用顺序为 1, 2）而非 [1][2]
            self.assertIn("[1, 2]</a>", html_out)
            self.assertNotIn("[1]</a><sup><a class=\"cite-link\" href=\"#ref-2\">[2]", html_out)
            # 确认 xref 无重复前缀
            self.assertNotIn("如图 <a class=\"xref-link\" href=\"#xref-fig-a\">图 ", html_out)
            self.assertNotIn("如式 <a class=\"xref-link\" href=\"#xref-eq-b\">式 ", html_out)
            self.assertNotIn("见表 <a class=\"xref-link\" href=\"#xref-tab-c\">表 ", html_out)
            self.assertNotIn("定理 <a class=\"xref-link\" href=\"#xref-thm-d\">定理 ", html_out)

            # 验证 PDF HTML 中公式严格排在定理、算法、代码之前
            pos_eq_html = html_out.find('id="xref-eq-b"')
            pos_thm_html = html_out.find('id="xref-thm-d"')
            pos_alg_html = html_out.find('id="xref-alg-e"')
            pos_code_html = html_out.find("def step(h, delta):")
            self.assertGreater(pos_eq_html, -1)
            self.assertGreater(pos_thm_html, pos_eq_html, "PDF HTML 中公式应排在定理之前")
            self.assertGreater(pos_alg_html, pos_thm_html, "PDF HTML 中定理应排在算法之前")
            self.assertGreater(pos_code_html, pos_alg_html, "PDF HTML 中算法应排在代码块之前")

            # 3c. LaTeX 断言：blocks 顺序、xref 去重、二级节无 2.1 2.1、表注无 注：注：、目录含参考文献
            tex_src = (out_dir / "latex" / "main.tex").read_text(encoding="utf-8")
            self.assertNotIn("图~图", tex_src)
            self.assertNotIn("式~式", tex_src)
            self.assertNotIn("表~表", tex_src)
            self.assertNotIn("定理~定理", tex_src)
            self.assertNotIn(r"\subsection{2.1 ", tex_src)
            self.assertNotIn("注：注：", tex_src)
            self.assertIn("参考文献", tex_src)
            pos_eq_tex = tex_src.find(r"\label{eq:b}")
            pos_thm_tex = tex_src.find(r"\label{thm:d}")
            pos_alg_tex = tex_src.find(r"\label{alg:e}")
            pos_code_tex = tex_src.find("def step(h, delta):")
            self.assertGreater(pos_eq_tex, -1)
            self.assertGreater(pos_thm_tex, pos_eq_tex, "LaTeX 中公式应排在定理之前")
            self.assertGreater(pos_alg_tex, pos_thm_tex, "LaTeX 中定理应排在算法之前")
            self.assertGreater(pos_code_tex, pos_alg_tex, "LaTeX 中算法应排在代码块之前")
            self.assertTrue(res["outputs"]["latex"]["build"]["ok"], res["outputs"]["latex"]["build"])

            # 3d. 单独验证含 7 篇文献时的 [6, 7] 压缩引用
            spec_67 = {
                "title": "多文献压缩测试",
                "author": "测试作者",
                "template": "cn-thesis-tsinghua",
                "bib_style": "numeric",
                "cite_superscript": True,
                "sections": [
                    {
                        "heading": "1 引言",
                        "paragraphs": [
                            "前五篇 [@k1; @k2; @k3; @k4; @k5]，后两篇 [@k6; @k7]。",
                        ],
                    }
                ],
                "references": bib_entries[:7],
            }
            html_67 = pdf_builder.render_paper_html(spec_67)
            self.assertIn("[1-5]</a>", html_67)
            self.assertIn("[6, 7]</a>", html_67)

            # 3e. Tectonic 编译著者-出版年制验证
            md_ay_src = md_src.replace("bib_style: numeric", "bib_style: author-year").replace(
                "cite_superscript: true", "cite_superscript: false"
            )
            md_ay_path = tmp / "b2_thesis_ay.md"
            md_ay_path.write_text(md_ay_src, encoding="utf-8")
            out_ay = tmp / "out_ay"
            res_ay = paper_ingest.compile_markdown_paper(
                md_ay_path,
                out_ay,
                bib_path=bib_path,
                targets=("latex",),
                latex_template="cn-thesis-tsinghua",
                compile_tex=True,
            )
            self.assertTrue(res_ay["ok"], json.dumps(res_ay, ensure_ascii=False, indent=2))
            self.assertTrue(res_ay["outputs"]["latex"]["build"]["ok"], res_ay["outputs"]["latex"]["build"])


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(V410ThesisGbt7714Tests)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
