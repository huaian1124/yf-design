"""学术论文与专业报告 DOCX 排版构建与质量审计引擎（python-docx + 中英双字体 XML 绑定 + 三线表 + 公式编号 + 页眉页码）。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES, _parse_hex, resolve_theme


def _rgb_tuple(hex_str: str) -> tuple[int, int, int]:
    return _parse_hex(hex_str)


def _hex6(hex_str: str) -> str:
    r, g, b = _parse_hex(hex_str)
    return f"{r:02X}{g:02X}{b:02X}"


def _bind_east_asia_font(run_or_style, ascii_font: str, east_asia_font: str) -> None:
    """显式写入 w:rFonts，确保 Word/WPS 中英混排不回退乱码。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rPr = run_or_style._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), ascii_font)
    rFonts.set(qn("w:hAnsi"), ascii_font)
    rFonts.set(qn("w:eastAsia"), east_asia_font)
    rFonts.set(qn("w:cs"), ascii_font)


def _add_field(paragraph, field_instr: str, *, font_size_pt: float = 9.0) -> None:
    """向段落插入原生 Word 域代码（如 PAGE / NUMPAGES / TOC）。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run = paragraph.add_run()
    run.font.size = Pt(font_size_pt)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_instr} "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


def _set_cell_borders(cell, *, top=None, bottom=None, left=None, right=None) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = tcPr.find(qn("w:tcBorders"))
    if tcBorders is None:
        tcBorders = OxmlElement("w:tcBorders")
        tcPr.append(tcBorders)
    for edge, cfg in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        el = tcBorders.find(qn(f"w:{edge}"))
        if el is None:
            el = OxmlElement(f"w:{edge}")
            tcBorders.append(el)
        if cfg is None:
            el.set(qn("w:val"), "nil")
        else:
            el.set(qn("w:val"), cfg.get("val", "single"))
            el.set(qn("w:sz"), str(cfg.get("sz", 4)))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), cfg.get("color", "1A1C20"))


def _set_cell_margins(cell, *, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = tcPr.find(qn("w:tcMar"))
    if tcMar is None:
        tcMar = OxmlElement("w:tcMar")
        tcPr.append(tcMar)
    for edge, dxa in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = tcMar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tcMar.append(node)
        node.set(qn("w:w"), str(dxa))
        node.set(qn("w:type"), "dxa")


def _set_cell_shading(cell, fill_hex: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _hex6(fill_hex))
    tcPr.append(shd)


def _add_booktabs_table(
    doc,
    headers: list[str],
    rows: list[list[Any]],
    *,
    caption: str | None = None,
    accent_hex: str = "1F4E79",
    ink_hex: str = "1A1C20",
    body_cn: str = "SimSun",
    body_en: str = "Times New Roman",
    zebra_hex: str | None = None,
) -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    if caption:
        cap_p = doc.add_paragraph()
        cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap_p.paragraph_format.space_before = Pt(8)
        cap_p.paragraph_format.space_after = Pt(4)
        cap_p.paragraph_format.keep_with_next = True
        r = cap_p.add_run(caption)
        r.bold = True
        r.font.size = Pt(10.5)
        r.font.color.rgb = RGBColor(*_rgb_tuple(ink_hex))
        _bind_east_asia_font(r, body_en, "SimHei")

    table = doc.add_table(rows=1 + len(rows), cols=max(1, len(headers)))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    top_rule = {"val": "single", "sz": 12, "color": _hex6(accent_hex)}
    mid_rule = {"val": "single", "sz": 6, "color": _hex6(accent_hex)}
    bot_rule = {"val": "single", "sz": 12, "color": _hex6(accent_hex)}

    # 表头行重复跨页
    trPr = table.rows[0]._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:tblHeader"))

    for c_idx, h_text in enumerate(headers):
        cell = table.cell(0, c_idx)
        _set_cell_borders(cell, top=top_rule, bottom=mid_rule)
        _set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(str(h_text))
        r.bold = True
        r.font.size = Pt(10)
        r.font.color.rgb = RGBColor(*_rgb_tuple(ink_hex))
        _bind_east_asia_font(r, body_en, "SimHei")

    for r_idx, row_vals in enumerate(rows, start=1):
        is_last = r_idx == len(rows)
        for c_idx in range(len(headers)):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = table.cell(r_idx, c_idx)
            _set_cell_borders(cell, bottom=bot_rule if is_last else None)
            _set_cell_margins(cell)
            if zebra_hex and r_idx % 2 == 0:
                _set_cell_shading(cell, zebra_hex)
            p = cell.paragraphs[0]
            is_num = isinstance(val, (int, float)) or bool(re.fullmatch(r"[-+]?\d+(?:\.\d+)?%?", str(val).strip()))
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if is_num else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(1.5)
            r = p.add_run(str(val))
            r.font.size = Pt(10)
            r.font.color.rgb = RGBColor(*_rgb_tuple(ink_hex))
            _bind_east_asia_font(r, body_en, body_cn)


def _add_equation_block(doc, expr: str, number: str, *, body_en: str = "Times New Roman") -> None:
    """使用无边框两列表格实现居中公式 + 右对齐编号（学术论文标准排法）。"""
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    tbl = doc.add_table(rows=1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    c_eq, c_num = tbl.cell(0, 0), tbl.cell(0, 1)
    c_eq.width = Inches(5.3)
    c_num.width = Inches(1.0)
    for cell in (c_eq, c_num):
        _set_cell_borders(cell)
        _set_cell_margins(cell, top=40, bottom=40, left=40, right=40)
    p1 = c_eq.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p1.add_run(expr)
    r1.italic = True
    r1.font.size = Pt(11)
    _bind_east_asia_font(r1, body_en, "Cambria Math")
    p2 = c_num.paragraphs[0]
    p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r2 = p2.add_run(f"({number})" if not str(number).startswith("(") else str(number))
    r2.font.size = Pt(10.5)
    _bind_east_asia_font(r2, body_en, body_en)


def build_docx(spec: dict[str, Any], out_path: Path, *, palette_name: str | None = None, base_dir: Path | None = None) -> dict[str, Any]:
    """根据结构化论文/报告 JSON 生成符合中文/国际出版规范的 .docx 文档并执行结构审计。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Inches, Pt, RGBColor

    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    style_mode = str(spec.get("template", "cn-paper")).lower()
    body_cn = "SimSun" if style_mode == "cn-paper" else "Microsoft YaHei"
    heading_cn = "SimHei" if style_mode == "cn-paper" else "Microsoft YaHei"
    body_en = "Times New Roman" if style_mode == "cn-paper" else "Segoe UI"
    ink_rgb = RGBColor(*_rgb_tuple(theme["ink"]))
    accent_rgb = RGBColor(*_rgb_tuple(theme["accent"]))
    muted_rgb = RGBColor(*_rgb_tuple(theme["semantic"]["text_secondary"]))

    doc = Document()
    sec = doc.sections[0]
    page_size = str(spec.get("page_size", "a4")).lower()
    if page_size == "letter":
        sec.page_width = Inches(8.5)
        sec.page_height = Inches(11.0)
    else:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.54)
    sec.left_margin = Cm(2.8)
    sec.right_margin = Cm(2.8)

    # 基础正文样式
    normal = doc.styles["Normal"]
    normal.font.name = body_en
    normal.font.size = Pt(10.5 if style_mode == "cn-paper" else 11)
    normal.font.color.rgb = ink_rgb
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(4)
    _bind_east_asia_font(normal, body_en, body_cn)

    # 配置 1–3 级标题样式
    heading_sizes = {1: 15, 2: 13, 3: 11.5}
    for lvl, pt_size in heading_sizes.items():
        st = doc.styles[f"Heading {lvl}"]
        st.font.name = body_en
        st.font.size = Pt(pt_size)
        st.font.bold = True
        st.font.color.rgb = accent_rgb if lvl == 1 else ink_rgb
        st.paragraph_format.space_before = Pt(14 if lvl == 1 else 10)
        st.paragraph_format.space_after = Pt(6 if lvl == 1 else 4)
        st.paragraph_format.keep_with_next = True
        _bind_east_asia_font(st, body_en, heading_cn)

    # 页眉与页脚页码
    sec.different_first_page_header_footer = bool(spec.get("different_first_page", True))
    header_text = spec.get("running_header") or spec.get("title", "")
    if header_text:
        hp = sec.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hr = hp.add_run(header_text[:48])
        hr.font.size = Pt(9)
        hr.font.color.rgb = muted_rgb
        _bind_east_asia_font(hr, body_en, body_cn)
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr1 = fp.add_run("第 ")
    fr1.font.size = Pt(9)
    fr1.font.color.rgb = muted_rgb
    _bind_east_asia_font(fr1, body_en, body_cn)
    _add_field(fp, "PAGE", font_size_pt=9)
    fr2 = fp.add_run(" 页 / 共 ")
    fr2.font.size = Pt(9)
    fr2.font.color.rgb = muted_rgb
    _bind_east_asia_font(fr2, body_en, body_cn)
    _add_field(fp, "NUMPAGES", font_size_pt=9)
    fr3 = fp.add_run(" 页")
    fr3.font.size = Pt(9)
    fr3.font.color.rgb = muted_rgb
    _bind_east_asia_font(fr3, body_en, body_cn)

    # 标题、作者、单位、日期
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_before = Pt(6)
    title_p.paragraph_format.space_after = Pt(8)
    tr = title_p.add_run(spec.get("title", "未命名论文"))
    tr.bold = True
    tr.font.size = Pt(18)
    tr.font.color.rgb = ink_rgb
    _bind_east_asia_font(tr, body_en, heading_cn)

    if spec.get("subtitle"):
        sp = doc.add_paragraph()
        sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sp.paragraph_format.space_after = Pt(8)
        sr = sp.add_run(spec["subtitle"])
        sr.font.size = Pt(12)
        sr.font.color.rgb = muted_rgb
        _bind_east_asia_font(sr, body_en, body_cn)

    authors = spec.get("authors")
    if authors:
        ap = doc.add_paragraph()
        ap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ap.paragraph_format.space_after = Pt(4)
        text = "，".join(authors) if isinstance(authors, list) else str(authors)
        ar = ap.add_run(text)
        ar.font.size = Pt(11)
        _bind_east_asia_font(ar, body_en, body_cn)

    if spec.get("affiliation") or spec.get("date"):
        mp = doc.add_paragraph()
        mp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        mp.paragraph_format.space_after = Pt(12)
        meta_text = " · ".join(x for x in (spec.get("affiliation"), spec.get("date")) if x)
        mr = mp.add_run(meta_text)
        mr.font.size = Pt(9.5)
        mr.font.color.rgb = muted_rgb
        _bind_east_asia_font(mr, body_en, body_cn)

    # 摘要与关键词
    if spec.get("abstract"):
        ab = doc.add_paragraph()
        ab.paragraph_format.left_indent = Cm(0.6)
        ab.paragraph_format.right_indent = Cm(0.6)
        ab.paragraph_format.space_after = Pt(6)
        ab_lbl = ab.add_run("摘要：")
        ab_lbl.bold = True
        ab_lbl.font.color.rgb = accent_rgb
        _bind_east_asia_font(ab_lbl, body_en, heading_cn)
        ab_txt = ab.add_run(spec["abstract"])
        _bind_east_asia_font(ab_txt, body_en, body_cn)

    if spec.get("keywords"):
        kp = doc.add_paragraph()
        kp.paragraph_format.left_indent = Cm(0.6)
        kp.paragraph_format.right_indent = Cm(0.6)
        kp.paragraph_format.space_after = Pt(12)
        kl = kp.add_run("关键词：")
        kl.bold = True
        kl.font.color.rgb = accent_rgb
        _bind_east_asia_font(kl, body_en, heading_cn)
        kw_str = "；".join(spec["keywords"]) if isinstance(spec["keywords"], list) else str(spec["keywords"])
        kt = kp.add_run(kw_str)
        _bind_east_asia_font(kt, body_en, body_cn)

    # 可选自动目录域
    if spec.get("toc"):
        toc_h = doc.add_heading("目录", level=1)
        toc_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        toc_p = doc.add_paragraph()
        _add_field(toc_p, 'TOC \\o "1-3" \\h \\z \\u', font_size_pt=10.5)
        doc.add_page_break()

    # 正文章节（支持段落、子章节、三线表、公式、插图、要点列表）
    fig_count = 0
    tbl_count = 0
    eq_count = 0
    root_dir = base_dir or out_path.parent

    def _render_section(sec_obj: dict[str, Any], level: int = 1) -> None:
        nonlocal fig_count, tbl_count, eq_count
        if sec_obj.get("heading"):
            doc.add_heading(sec_obj["heading"], level=min(3, level))
        for para_text in sec_obj.get("paragraphs", []):
            p = doc.add_paragraph()
            if style_mode == "cn-paper":
                p.paragraph_format.first_line_indent = Pt(21)  # 首行缩进 2 字符
            r = p.add_run(para_text)
            _bind_east_asia_font(r, body_en, body_cn)
        for bullet in sec_obj.get("bullets", []):
            bp = doc.add_paragraph(style="List Bullet")
            br = bp.add_run(bullet)
            _bind_east_asia_font(br, body_en, body_cn)
        for eq in sec_obj.get("equations", []):
            eq_count += 1
            expr = eq["expr"] if isinstance(eq, dict) else str(eq)
            num = eq.get("number", str(eq_count)) if isinstance(eq, dict) else str(eq_count)
            _add_equation_block(doc, expr, num, body_en=body_en)
        for tbl in sec_obj.get("tables", []):
            tbl_count += 1
            _add_booktabs_table(
                doc,
                tbl.get("headers", []),
                tbl.get("rows", []),
                caption=tbl.get("caption") or f"表 {tbl_count}",
                accent_hex=theme["accent"],
                ink_hex=theme["ink"],
                body_cn=body_cn,
                body_en=body_en,
                zebra_hex=theme["neutral_scale"]["50"] if style_mode != "cn-paper" else None,
            )
        for fig in sec_obj.get("figures", []):
            fig_count += 1
            img_path = Path(fig["path"])
            if not img_path.is_absolute():
                img_path = (root_dir / img_path).resolve()
            if not img_path.is_file():
                raise FileNotFoundError(f"插图文件不存在：{img_path}")
            fp_img = doc.add_paragraph()
            fp_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            fp_img.paragraph_format.space_before = Pt(8)
            fp_img.paragraph_format.space_after = Pt(4)
            fp_img.paragraph_format.keep_with_next = True
            width_in = float(fig.get("width_in", 5.2))
            fp_img.add_run().add_picture(str(img_path), width=Inches(width_in))
            cap_p = doc.add_paragraph()
            cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap_p.paragraph_format.space_after = Pt(8)
            cr = cap_p.add_run(fig.get("caption") or f"图 {fig_count}")
            cr.font.size = Pt(9.5)
            cr.font.color.rgb = muted_rgb
            _bind_east_asia_font(cr, body_en, body_cn)
        for sub in sec_obj.get("subsections", []):
            _render_section(sub, level + 1)

    for section in spec.get("sections", []):
        _render_section(section, level=1)

    # 参考文献（GB/T 7714 悬挂缩进）
    refs = spec.get("references", [])
    if refs:
        doc.add_heading("参考文献", level=1)
        for idx, ref_text in enumerate(refs, start=1):
            rp = doc.add_paragraph()
            rp.paragraph_format.left_indent = Cm(0.75)
            rp.paragraph_format.first_line_indent = Cm(-0.75)
            rp.paragraph_format.line_spacing = 1.25
            rp.paragraph_format.space_after = Pt(3)
            prefix = "" if re.match(r"^\[\d+\]", str(ref_text).strip()) else f"[{idx}] "
            rr = rp.add_run(f"{prefix}{ref_text}")
            rr.font.size = Pt(9.5)
            _bind_east_asia_font(rr, body_en, body_cn)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    audit = inspect_docx(out_path)
    return {
        "ok": audit["ok"],
        "output": str(out_path),
        "palette": pal_name,
        "template": style_mode,
        "tables": tbl_count,
        "figures": fig_count,
        "equations": eq_count,
        "references": len(refs),
        "audit": audit,
    }


def inspect_docx(path: Path) -> dict[str, Any]:
    """核查 .docx 文件的段落完整性、中文字体绑定、图片介质、占位符残留与 XML 可读性。"""
    import zipfile
    from docx import Document

    issues: list[dict[str, Any]] = []
    doc = Document(path)
    non_empty_paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    full_text = "\n".join(non_empty_paras)
    if not non_empty_paras:
        issues.append({"code": "empty-document", "detail": "文档无有效段落文本"})

    for token in ("TODO", "TBD", "Lorem ipsum", "Sarah Chen", "Acme Corp"):
        if re.search(rf"\b{re.escape(token)}\b", full_text, re.IGNORECASE):
            issues.append({"code": "placeholder-leak", "detail": f"检测到占位符或假名残留：{token}"})

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        doc_xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", full_text))
        has_ea_font = "w:eastAsia" in doc_xml or (
            "word/styles.xml" in names and "w:eastAsia" in zf.read("word/styles.xml").decode("utf-8", errors="replace")
        )
        if has_cjk and not has_ea_font:
            issues.append({"code": "missing-eastasia-font", "detail": "包含中文内容但未显式绑定 w:eastAsia 字体"})
        media_files = sorted(n for n in names if n.startswith("word/media/"))

    return {
        "ok": len(issues) == 0,
        "paragraphs": len(non_empty_paras),
        "tables": len(doc.tables),
        "media_count": len(media_files),
        "issues": issues,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 学术论文与专业报告 DOCX 构建与审计工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="由结构化 JSON 生成出版级 .docx")
    p_build.add_argument("spec", type=Path, help="论文或报告 JSON 规范文件")
    p_build.add_argument("--out", type=Path, required=True, help="输出 .docx 路径")
    p_build.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))

    p_ins = sub.add_parser("inspect", help="审计已有 .docx 的结构、中文字体绑定与占位符残留")
    p_ins.add_argument("target", type=Path, help="要审计的 .docx 路径")

    args = parser.parse_args(argv)
    if args.cmd == "build":
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = build_docx(spec, args.out, palette_name=args.palette, base_dir=args.spec.parent)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "inspect":
        res = inspect_docx(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
