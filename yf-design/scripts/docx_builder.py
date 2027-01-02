"""学术论文与专业报告 DOCX 排版构建与质量审计引擎（原生 OMML 公式 + 中英双字体 XML 绑定 + 三线表 + 模板套用/修订 + LibreOffice 视觉审计）。"""
from __future__ import annotations

import argparse

from datetime import datetime, timezone
from functools import lru_cache
import json
import re


import sys


from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_LAZY_MODULE_EXPORTS: dict[str, tuple[str, str | None]] = {
    "prepare_runtime_spec": ("_spec_schema", "prepare_runtime_spec"),
    "gbt7714": ("gbt7714", None),
    "thesis_presets": ("thesis_presets", None),
}


def __getattr__(name: str) -> Any:
    entry = _LAZY_MODULE_EXPORTS.get(name)
    if entry is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    mod = importlib.import_module(entry[0])
    val = mod if entry[1] is None else getattr(mod, entry[1])
    globals()[name] = val
    return val
from palette import ALL_PALETTES, _parse_hex, resolve_theme



OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
COMMENTS_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
COMMENTS_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"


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


def _set_cell_valign(cell, val: str = "center") -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcPr = cell._tc.get_or_add_tcPr()
    vAlign = tcPr.find(qn("w:vAlign"))
    if vAlign is None:
        vAlign = OxmlElement("w:vAlign")
        tcPr.append(vAlign)
    vAlign.set(qn("w:val"), val)


def _set_table_fixed_widths(tbl, col_widths_dxa: list[int]) -> None:
    """显式写入 w:tblW、w:tblLayout=fixed、w:tblGrid 与逐格 w:tcW，确保 Word 与 LibreOffice 列宽一致。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    total_w = sum(col_widths_dxa)
    tblPr = tbl._tbl.tblPr
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:w"), str(total_w))
    tblW.set(qn("w:type"), "dxa")

    tblLayout = tblPr.find(qn("w:tblLayout"))
    if tblLayout is None:
        tblLayout = OxmlElement("w:tblLayout")
        tblPr.append(tblLayout)
    tblLayout.set(qn("w:type"), "fixed")

    tblGrid = tbl._tbl.find(qn("w:tblGrid"))
    if tblGrid is None:
        tblGrid = OxmlElement("w:tblGrid")
        tblPr.addnext(tblGrid)
    else:
        for child in list(tblGrid):
            tblGrid.remove(child)
    for w_dxa in col_widths_dxa:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_dxa))
        tblGrid.append(gc)

    for row in tbl.rows:
        for idx, w_dxa in enumerate(col_widths_dxa):
            if idx >= len(row.cells):
                break
            tcPr = row.cells[idx]._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is None:
                tcW = OxmlElement("w:tcW")
                tcPr.append(tcW)
            tcW.set(qn("w:w"), str(w_dxa))
            tcW.set(qn("w:type"), "dxa")


def _normalize_omml_norm_bars(omath) -> None:
    """将 OMML 中的 U+2225 (∥) 规范化为直立双竖线 U+2016 (‖) 并保持 <m:sty m:val='p'/>，避免 LibreOffice 渲染为斜体 //。"""
    from lxml import etree

    m_r_tag = f"{{{OMML_NS}}}r"
    m_rpr_tag = f"{{{OMML_NS}}}rPr"
    m_sty_tag = f"{{{OMML_NS}}}sty"
    m_val_attr = f"{{{OMML_NS}}}val"
    for m_t in omath.findall(f".//{{{OMML_NS}}}t"):
        if m_t.text and "\u2225" in m_t.text:
            m_t.text = m_t.text.replace("\u2225", "\u2016")
            parent = m_t.getparent()
            if parent is not None and parent.tag == m_r_tag:
                m_rpr = parent.find(m_rpr_tag)
                if m_rpr is None:
                    m_rpr = etree.Element(m_rpr_tag)
                    parent.insert(0, m_rpr)
                m_sty = m_rpr.find(m_sty_tag)
                if m_sty is None:
                    m_sty = etree.SubElement(m_rpr, m_sty_tag)
                m_sty.set(m_val_attr, "p")
    for tag_name in ("begChr", "endChr", "chr"):
        for elem in omath.findall(f".//{{{OMML_NS}}}{tag_name}"):
            val = elem.get(m_val_attr)
            if val and "\u2225" in val:
                elem.set(m_val_attr, val.replace("\u2225", "\u2016"))


def _find_pandoc_exe() -> str | None:
    """探测本机 Pandoc 可执行路径（优先 PATH，再检查 Windows/macOS/Linux 常见安装位置）。"""
    import shutil

    found = shutil.which("pandoc")
    if found:
        return found
    candidates = (
        Path.home() / "AppData/Local/Pandoc/pandoc.EXE",
        Path.home() / "AppData/Local/Pandoc/pandoc.exe",
        Path(r"C:\Program Files\Pandoc\pandoc.exe"),
        Path(r"C:\Program Files (x86)\Pandoc\pandoc.exe"),
        Path("/usr/local/bin/pandoc"),
        Path("/opt/homebrew/bin/pandoc"),
        Path("/usr/bin/pandoc"),
    )
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _normalize_latex_for_omml(
    expr: str,
    *,
    env: str | None = None,
    lines: list[str] | None = None,
) -> str:
    """将多行公式、align/aligned/gather/cases 等规范化为 Pandoc 100% 兼容的 LaTeX 表达式。"""
    norm_env = str(env or "").strip().lower().rstrip("*")
    if lines:
        cleaned_lines = [str(ln).strip().strip("$") for ln in lines if str(ln).strip()]
        body = " \\\\ ".join(cleaned_lines)
    else:
        body = str(expr or "").strip().strip("$")

    if not body:
        return ""

    if norm_env in ("align", "aligned", "gather"):
        if not re.search(r"\\begin\{aligned\}", body):
            m_env = re.fullmatch(
                r"\\begin\{(?:align|aligned|gather)\*?\}(.*?)\\end\{(?:align|aligned|gather)\*?\}",
                body,
                flags=re.DOTALL,
            )
            if m_env:
                body = m_env.group(1).strip()
            body = f"\\begin{{aligned}} {body} \\end{{aligned}}"
        return body

    if norm_env == "cases":
        if "\\begin{cases}" not in body:
            body = f"\\begin{{cases}} {body} \\end{{cases}}"
        return body

    m_auto = re.fullmatch(
        r"\\begin\{(?:align|gather)\*?\}(.*?)\\end\{(?:align|gather)\*?\}",
        body,
        flags=re.DOTALL,
    )
    if m_auto:
        return f"\\begin{{aligned}} {m_auto.group(1).strip()} \\end{{aligned}}"

    if lines and len(lines) > 1 and not body.startswith("\\begin{"):
        return f"\\begin{{aligned}} {body} \\end{{aligned}}"

    return body


_OMML_SCRIPT_MAP: dict[str, str] = {
    "A": "𝒜", "B": "ℬ", "C": "𝒞", "D": "𝒟", "E": "ℰ", "F": "ℱ",
    "G": "𝒢", "H": "ℋ", "I": "ℐ", "J": "𝒥", "K": "𝒦", "L": "ℒ",
    "M": "ℳ", "N": "𝒩", "O": "𝒪", "P": "𝒫", "Q": "𝒬", "R": "ℛ",
    "S": "𝒮", "T": "𝒯", "U": "𝒰", "V": "𝒱", "W": "𝒲", "X": "𝒳",
    "Y": "𝒴", "Z": "𝒵",
}
_OMML_BB_MAP: dict[str, str] = {
    "C": "ℂ", "E": "𝔼", "F": "𝔽", "H": "ℍ", "I": "𝕀", "K": "𝕂",
    "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "S": "𝕊", "T": "𝕋", "Z": "ℤ",
}


def _convert_omml_eqarr_to_matrix(omath) -> None:
    """将 Pandoc 生成的 <m:eqArr>（含 Word 私有 & 对齐符）转为跨平台标准 1 列左对齐 <m:m>（完整等式保留于单单元格），彻底消除 LibreOffice 裸 & 与缺左操作数倒问号 ¿。"""
    from lxml import etree

    eqarr_tag = f"{{{OMML_NS}}}eqArr"
    e_tag = f"{{{OMML_NS}}}e"
    r_tag = f"{{{OMML_NS}}}r"
    t_tag = f"{{{OMML_NS}}}t"

    for eqarr in list(omath.findall(f".//{eqarr_tag}")):
        rows = eqarr.findall(e_tag)
        if not rows:
            continue
        has_amp = False
        for row in rows:
            for ch in row:
                if ch.tag == r_tag:
                    mt = ch.find(t_tag)
                    if mt is not None and mt.text and "&" in mt.text:
                        has_amp = True
                        break
            if has_amp:
                break
        if not has_amp:
            continue

        m_el = etree.Element(f"{{{OMML_NS}}}m")
        m_pr = etree.SubElement(m_el, f"{{{OMML_NS}}}mPr")
        bj = etree.SubElement(m_pr, f"{{{OMML_NS}}}baseJc")
        bj.set(f"{{{OMML_NS}}}val", "center")
        ph = etree.SubElement(m_pr, f"{{{OMML_NS}}}plcHide")
        ph.set(f"{{{OMML_NS}}}val", "on")
        mcs = etree.SubElement(m_pr, f"{{{OMML_NS}}}mcs")
        mc = etree.SubElement(mcs, f"{{{OMML_NS}}}mc")
        mc_pr = etree.SubElement(mc, f"{{{OMML_NS}}}mcPr")
        cnt = etree.SubElement(mc_pr, f"{{{OMML_NS}}}count")
        cnt.set(f"{{{OMML_NS}}}val", "1")
        mc_jc = etree.SubElement(mc_pr, f"{{{OMML_NS}}}mcJc")
        mc_jc.set(f"{{{OMML_NS}}}val", "left")

        for row in rows:
            mr = etree.SubElement(m_el, f"{{{OMML_NS}}}mr")
            cell_e = etree.SubElement(mr, e_tag)
            for ch in list(row):
                if ch.tag == r_tag:
                    mt = ch.find(t_tag)
                    if mt is not None and mt.text and "&" in mt.text:
                        cleaned = mt.text.replace("&", "")
                        if not cleaned:
                            continue
                        mt.text = cleaned
                cell_e.append(ch)

        parent = eqarr.getparent()
        if parent is not None:
            idx = list(parent).index(eqarr)
            parent.remove(eqarr)
            parent.insert(idx, m_el)


def _ensure_omml_cambria_math(omath) -> None:
    """规范化 <m:oMath>：消除 <m:eqArr> 裸 &、映射花体/黑板粗体 Unicode 字形、显式绑定 Cambria Math 与常规字重。"""
    from lxml import etree

    _convert_omml_eqarr_to_matrix(omath)

    m_r_tag = f"{{{OMML_NS}}}r"
    m_rpr_tag = f"{{{OMML_NS}}}rPr"
    m_scr_tag = f"{{{OMML_NS}}}scr"
    m_sty_tag = f"{{{OMML_NS}}}sty"
    m_t_tag = f"{{{OMML_NS}}}t"
    m_val_attr = f"{{{OMML_NS}}}val"
    w_rpr_tag = f"{{{W_NS}}}rPr"
    w_rfonts_tag = f"{{{W_NS}}}rFonts"
    w_b_tag = f"{{{W_NS}}}b"
    w_val_attr = f"{{{W_NS}}}val"
    ascii_attr = f"{{{W_NS}}}ascii"
    hansi_attr = f"{{{W_NS}}}hAnsi"

    for m_r in omath.findall(f".//{m_r_tag}"):
        m_rpr = m_r.find(m_rpr_tag)
        m_t = m_r.find(m_t_tag)
        is_bold = False
        if m_rpr is not None:
            m_sty = m_rpr.find(m_sty_tag)
            if m_sty is not None and str(m_sty.get(m_val_attr) or "") in ("b", "bi"):
                is_bold = True
            m_scr = m_rpr.find(m_scr_tag)
            if m_scr is not None and m_t is not None and m_t.text:
                scr_val = str(m_scr.get(m_val_attr) or "").lower()
                # 保留标准 <m:scr m:val="script"/> 以避免 SMP 花体字符在 LibreOffice OpenSymbol 中缺字形消失；
                # double-struck 优先使用 BMP 完整支持的黑板粗体字符（ℝ/ℕ/ℤ/𝔼/ℂ）。
                if scr_val == "double-struck":
                    mapped = "".join(_OMML_BB_MAP.get(ch, ch) for ch in m_t.text)
                    if mapped != m_t.text:
                        m_t.text = mapped
                        m_rpr.remove(m_scr)

        w_rpr = m_r.find(w_rpr_tag)
        if w_rpr is None:
            w_rpr = etree.Element(w_rpr_tag)
            insert_idx = list(m_r).index(m_rpr) + 1 if m_rpr is not None else 0
            m_r.insert(insert_idx, w_rpr)
        r_fonts = w_rpr.find(w_rfonts_tag)
        if r_fonts is None:
            r_fonts = etree.SubElement(w_rpr, w_rfonts_tag)
        if not r_fonts.get(ascii_attr):
            r_fonts.set(ascii_attr, "Cambria Math")
        if not r_fonts.get(hansi_attr):
            r_fonts.set(hansi_attr, "Cambria Math")
        if not is_bold and w_rpr.find(w_b_tag) is None:
            wb = etree.SubElement(w_rpr, w_b_tag)
            wb.set(w_val_attr, "0")


@lru_cache(maxsize=256)
def _latex_to_omml_cached(clean_expr: str):
    """内部缓存：将规范化后的 LaTeX 表达式转为 <m:oMath> 节点（调用方必须 deepcopy 后再插入文档）。"""
    from lxml import etree

    import subprocess
    import tempfile
    import zipfile

    pandoc_exe = _find_pandoc_exe()
    if pandoc_exe:
        try:
            with tempfile.TemporaryDirectory() as td:
                out_docx = Path(td) / "eq.docx"
                proc = subprocess.run(
                    [pandoc_exe, "-f", "markdown", "-t", "docx", "-o", str(out_docx)],
                    input=f"$${clean_expr}$$\n",
                    text=True,
                    encoding="utf-8",
                    capture_output=True,
                    timeout=15,
                )
                if proc.returncode == 0 and out_docx.is_file():
                    with zipfile.ZipFile(out_docx, "r") as zf:
                        root = etree.fromstring(zf.read("word/document.xml"))
                    omath = root.find(f".//{{{OMML_NS}}}oMath")
                    if omath is not None:
                        _normalize_omml_norm_bars(omath)
                        _ensure_omml_cambria_math(omath)
                        return omath
        except Exception:
            pass

    # 纯 Python 兜底：构造标准 <m:oMath><m:r><m:t>...</m:t></m:r></m:oMath>
    omath = etree.Element(f"{{{OMML_NS}}}oMath", nsmap={"m": OMML_NS, "w": W_NS})
    m_r = etree.SubElement(omath, f"{{{OMML_NS}}}r")
    w_rpr = etree.SubElement(m_r, f"{{{W_NS}}}rPr")
    r_fonts = etree.SubElement(w_rpr, f"{{{W_NS}}}rFonts")
    r_fonts.set(f"{{{W_NS}}}ascii", "Cambria Math")
    r_fonts.set(f"{{{W_NS}}}hAnsi", "Cambria Math")
    m_t = etree.SubElement(m_r, f"{{{OMML_NS}}}t")
    m_t.text = clean_expr
    _normalize_omml_norm_bars(omath)
    return omath


def _latex_to_omml_element(expr: str, *, env: str | None = None, lines: list[str] | None = None):
    """将 LaTeX 公式优先通过 Pandoc 转为 Word 原生可编辑 <m:oMath> 节点（带 LRU 缓存并返回深拷贝）。"""
    import copy

    clean_expr = _normalize_latex_for_omml(expr, env=env, lines=lines)
    return copy.deepcopy(_latex_to_omml_cached(clean_expr))


_INLINE_RICH_RE = re.compile(
    r"(?P<code_tok>`[^`\n]+`)"
    r"|(?P<math_tok>\$(?!\s)([^$\n]+?)(?<!\s)\$)"
    r"|(?P<bold_tok>\*\*[^*\n]+?\*\*)"
    r"|(?P<italic_tok>(?<!\*)\*[^*\n]+?\*(?!\*))"
    r"|(?P<cite_tok>\[@[A-Za-z0-9_:\-.;\s@]+\])"
    r"|@(?P<xref_tok>(?:fig|tab|eq|thm|lem|alg|note):[A-Za-z0-9_:\-]+)"
    r"|\[\^(?P<fn_id>[^\]]+)\]"
)

_CALLOUT_CN_NAMES: dict[str, str] = {
    "theorem": "定理",
    "lemma": "引理",
    "algorithm": "算法",
    "note": "说明",
}

_XREF_PREFIX_CN: dict[str, str] = {
    "thm": "定理",
    "lem": "引理",
    "alg": "算法",
    "note": "说明",
}

_XREF_DEDUP_RULES: dict[str, tuple[tuple[str, ...], str]] = {
    "fig:": (("图",), r"^图\s*"),
    "tab:": (("表",), r"^表\s*"),
    "eq:": (("公式", "式"), r"^(?:公式|式)\s*"),
    "thm:": (("定理",), r"^定理\s*"),
    "lem:": (("引理",), r"^引理\s*"),
    "alg:": (("算法",), r"^算法\s*"),
    "note:": (("说明",), r"^说明\s*"),
}


def _dedup_xref_display(lbl: str, disp: str, before_text: str) -> str:
    """若交叉引用前文已带对应中文标签词（如图/见表/如式/定理等），剥离 disp 重复中文前缀。"""
    prefix_key = next((pk for pk in _XREF_DEDUP_RULES if lbl.startswith(pk)), None)
    if not prefix_key:
        return disp
    endings, strip_pat = _XREF_DEDUP_RULES[prefix_key]
    before_stripped = before_text.rstrip()
    if prefix_key == "fig:" and before_stripped.endswith("子图"):
        return disp
    if any(before_stripped.endswith(end) for end in endings):
        stripped = re.sub(strip_pat, "", disp).strip()
        return stripped or disp
    return disp


def _format_cite_token_docx(
    raw_token: str,
    cite_map: dict[str, int] | None,
    *,
    bib_result: dict[str, Any] | None = None,
) -> tuple[str, bool]:
    """将 [@k1; @k2] 映射为顺序编码（支持 3+ 连续压缩）或著者-出版年引用；返回 (text, is_numeric_hit)。"""
    inner = raw_token[1:-1]
    keys = [part.strip().lstrip("@").strip() for part in inner.split(";") if part.strip().lstrip("@").strip()]
    if not keys:
        return raw_token, False
    if bib_result and bib_result.get("key_map"):
        km = bib_result["key_map"]
        if not any(k in km for k in keys):
            return raw_token, False
        import gbt7714

        rendered = gbt7714.format_inline_citation(keys, bib_result, superscript=False, output_format="text")
        is_num = bib_result.get("style") != "author-year"
        return rendered, is_num
    if not cite_map:
        return raw_token, False
    if not any(k in cite_map for k in keys):
        return raw_token, False
    resolved = [str(cite_map[k]) if k in cite_map else f"@{k}" for k in keys]
    return "[" + ", ".join(resolved) + "]", True


def _is_currency_math_false_positive(inner: str) -> bool:
    """排除货币金额误判（如 $5 - $10、$5-$10、$100$）：以数字开头且含空格，或为纯数字/金额区间片段。"""
    s = inner.strip()
    if not s:
        return True
    if s[0].isdigit() and (
        " " in s
        or bool(re.fullmatch(r"\d[\d,.]*(?:\s*[-–—/]\s*\d[\d,.]*)?[-–—]?", s))
    ):
        return True
    return False


def _set_run_shading(run, fill_hex: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rPr = run._r.get_or_add_rPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _hex6(fill_hex))
    rPr.append(shd)


def _append_rich_runs(
    paragraph,
    text: str,
    *,
    body_en: str,
    body_cn: str,
    code_bg: str = "F2F2F0",
    cite_map: dict[str, int] | None = None,
    bib_result: dict[str, Any] | None = None,
    cite_superscript: bool = False,
    xref_map: dict[str, str] | None = None,
    footnotes: dict[str, str] | None = None,
    fn_order: list[str] | None = None,
) -> None:
    """按序解析段落中的行内公式 $...$、行内代码 `code`、**bold**、*italic*、[@cite]、@fig:/@tab:/@eq:、[^fn] 与普通文本并写入 runs。"""
    from docx.shared import Pt

    pos = 0
    for m in _INLINE_RICH_RE.finditer(text):
        plain_chunk = text[pos : m.start()] if m.start() > pos else ""
        if m.group("cite_tok"):
            cite_txt, is_num_hit = _format_cite_token_docx(m.group("cite_tok"), cite_map, bib_result=bib_result)
            if cite_superscript and is_num_hit and plain_chunk.endswith(" "):
                plain_chunk = plain_chunk[:-1]
            if plain_chunk:
                r_plain = paragraph.add_run(plain_chunk)
                _bind_east_asia_font(r_plain, body_en, body_cn)
            r_cite = paragraph.add_run(cite_txt)
            if cite_superscript and is_num_hit:
                r_cite.font.superscript = True
            _bind_east_asia_font(r_cite, body_en, body_cn)
        else:
            if plain_chunk:
                r_plain = paragraph.add_run(plain_chunk)
                _bind_east_asia_font(r_plain, body_en, body_cn)
            if m.group("code_tok"):
                code_txt = m.group("code_tok")[1:-1]
                r_code = paragraph.add_run(code_txt)
                r_code.font.name = "Consolas"
                r_code.font.size = Pt(9.5)
                _bind_east_asia_font(r_code, "Consolas", body_cn)
                _set_run_shading(r_code, code_bg)
            elif m.group("math_tok"):
                inner = m.group(3)
                if _is_currency_math_false_positive(inner):
                    r_curr = paragraph.add_run(m.group("math_tok"))
                    _bind_east_asia_font(r_curr, body_en, body_cn)
                else:
                    paragraph._p.append(_latex_to_omml_element(inner))
            elif m.group("bold_tok"):
                r_bold = paragraph.add_run(m.group("bold_tok")[2:-2])
                r_bold.bold = True
                _bind_east_asia_font(r_bold, body_en, body_cn)
            elif m.group("italic_tok"):
                r_it = paragraph.add_run(m.group("italic_tok")[1:-1])
                r_it.italic = True
                _bind_east_asia_font(r_it, body_en, body_cn)
            elif m.group("xref_tok"):
                lbl = m.group("xref_tok")
                rep = xref_map.get(lbl) if xref_map else None
                if rep is not None:
                    rep = _dedup_xref_display(lbl, rep, text[: m.start()])
                r_xr = paragraph.add_run(rep if rep is not None else f"@{lbl}")
                _bind_east_asia_font(r_xr, body_en, body_cn)
            elif m.group("fn_id"):
                fid = m.group("fn_id").strip()
                if footnotes and fid in footnotes and fn_order is not None:
                    if fid not in fn_order:
                        fn_order.append(fid)
                    fn_num = fn_order.index(fid) + 1
                    r_fn = paragraph.add_run(f"[注{fn_num}]")
                    r_fn.font.superscript = True
                    _bind_east_asia_font(r_fn, body_en, body_cn)
                else:
                    r_raw = paragraph.add_run(m.group(0))
                    _bind_east_asia_font(r_raw, body_en, body_cn)
        pos = m.end()
    if pos < len(text):
        r_tail = paragraph.add_run(text[pos:])
        _bind_east_asia_font(r_tail, body_en, body_cn)


def _set_section_page_numbering(section, *, fmt: str = "decimal", start: int = 1) -> None:
    """设置节的页码格式（upperRoman / decimal 等）与起始页码。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    sectPr = section._sectPr
    pgNumType = sectPr.find(qn("w:pgNumType"))
    if pgNumType is None:
        pgNumType = OxmlElement("w:pgNumType")
        sectPr.append(pgNumType)
    pgNumType.set(qn("w:fmt"), fmt)
    pgNumType.set(qn("w:start"), str(start))


def _add_code_block(
    doc,
    code: str,
    *,
    lang: str = "",
    caption: str = "",
    accent_hex: str = "1F4E79",
    bg_hex: str = "F8F8F6",
    border_hex: str = "D8DCE0",
    ink_hex: str = "1A1C20",
    muted_hex: str = "5A6270",
    body_cn: str = "SimSun",
) -> None:
    """用单格表渲染学术代码块（左粗强调边、浅灰底纹、Consolas 等宽字体、可选语言/标题标头）。"""
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Pt, RGBColor

    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True
    cell = tbl.cell(0, 0)
    thin = {"val": "single", "sz": 4, "color": _hex6(border_hex)}
    thick = {"val": "single", "sz": 18, "color": _hex6(accent_hex)}
    _set_cell_borders(cell, top=thin, bottom=thin, left=thick, right=thin)
    _set_cell_margins(cell, top=90, bottom=90, left=140, right=120)
    _set_cell_shading(cell, bg_hex)

    ink_rgb = RGBColor(*_rgb_tuple(ink_hex))
    muted_rgb = RGBColor(*_rgb_tuple(muted_hex))
    header_parts = [p for p in (lang.upper() if lang else "", caption) if p]
    first_para_used = False

    if header_parts:
        hp = cell.paragraphs[0]
        hp.paragraph_format.space_before = Pt(0)
        hp.paragraph_format.space_after = Pt(4)
        hp.paragraph_format.line_spacing = 1.15
        hr = hp.add_run(" · ".join(header_parts))
        hr.bold = True
        hr.font.name = "Consolas"
        hr.font.size = Pt(8.5)
        hr.font.color.rgb = muted_rgb
        _bind_east_asia_font(hr, "Consolas", body_cn)
        first_para_used = True

    code_lines = code.splitlines() or [""]
    for idx, line_txt in enumerate(code_lines):
        cp = cell.paragraphs[0] if (idx == 0 and not first_para_used) else cell.add_paragraph()
        cp.paragraph_format.space_before = Pt(0)
        cp.paragraph_format.space_after = Pt(0)
        cp.paragraph_format.line_spacing = 1.15
        cr = cp.add_run(line_txt)
        cr.font.name = "Consolas"
        cr.font.size = Pt(9)
        cr.font.color.rgb = ink_rgb
        _bind_east_asia_font(cr, "Consolas", body_cn)


def _add_callout_box(
    doc,
    kind: str,
    title: str,
    body: str,
    *,
    number: int | str = 1,
    accent_hex: str = "1F4E79",
    bg_hex: str = "F4F7FA",
    ink_hex: str = "1A1C20",
    body_en: str = "Times New Roman",
    body_cn: str = "SimSun",
    heading_cn: str = "SimHei",
    cite_map: dict[str, int] | None = None,
    bib_result: dict[str, Any] | None = None,
    cite_superscript: bool = False,
    xref_map: dict[str, str] | None = None,
    footnotes: dict[str, str] | None = None,
    fn_order: list[str] | None = None,
) -> None:
    """渲染学术定理/引理/算法/提示框：algorithm 采用三线算法框，其余采用左侧强调色粗边+柔和底纹卡片。"""
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Pt, RGBColor

    k = kind.strip().lower()
    cn_name = _CALLOUT_CN_NAMES.get(k, "说明")
    header_txt = f"{cn_name} {number}" + (f"（{title}）" if title.strip() else "")
    accent_rgb = RGBColor(*_rgb_tuple(accent_hex))
    ink_rgb = RGBColor(*_rgb_tuple(ink_hex))

    if k == "algorithm":
        tbl = doc.add_table(rows=2, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = True
        top_rule = {"val": "single", "sz": 12, "color": _hex6(accent_hex)}
        mid_rule = {"val": "single", "sz": 6, "color": _hex6(accent_hex)}
        bot_rule = {"val": "single", "sz": 12, "color": _hex6(accent_hex)}

        c_head = tbl.cell(0, 0)
        _set_cell_borders(c_head, top=top_rule, bottom=mid_rule)
        _set_cell_margins(c_head, top=60, bottom=60, left=100, right=100)
        hp = c_head.paragraphs[0]
        hp.paragraph_format.space_before = Pt(0)
        hp.paragraph_format.space_after = Pt(0)
        hr = hp.add_run(header_txt)
        hr.bold = True
        hr.font.size = Pt(10.5)
        hr.font.color.rgb = accent_rgb
        _bind_east_asia_font(hr, body_en, heading_cn)

        c_body = tbl.cell(1, 0)
        _set_cell_borders(c_body, bottom=bot_rule)
        _set_cell_margins(c_body, top=70, bottom=70, left=100, right=100)
        body_lines = [ln for ln in body.splitlines() if ln.strip()] or [""]
        for idx, ln in enumerate(body_lines):
            bp = c_body.paragraphs[0] if idx == 0 else c_body.add_paragraph()
            bp.paragraph_format.space_before = Pt(0)
            bp.paragraph_format.space_after = Pt(2)
            bp.paragraph_format.line_spacing = 1.25
            _append_rich_runs(
                bp,
                ln,
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
                footnotes=footnotes,
                fn_order=fn_order,
            )
            for r in bp.runs:
                if r.font.size is None:
                    r.font.size = Pt(9.8)
                if r.font.color.rgb is None:
                    r.font.color.rgb = ink_rgb
    else:
        tbl = doc.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = True
        cell = tbl.cell(0, 0)
        thick_left = {"val": "single", "sz": 18, "color": _hex6(accent_hex)}
        _set_cell_borders(cell, left=thick_left)
        _set_cell_margins(cell, top=80, bottom=80, left=140, right=120)
        _set_cell_shading(cell, bg_hex)

        hp = cell.paragraphs[0]
        hp.paragraph_format.space_before = Pt(0)
        hp.paragraph_format.space_after = Pt(4)
        hr = hp.add_run(header_txt)
        hr.bold = True
        hr.font.size = Pt(10.5)
        hr.font.color.rgb = accent_rgb
        _bind_east_asia_font(hr, body_en, heading_cn)

        body_lines = [ln for ln in body.splitlines() if ln.strip()] or [""]
        for ln in body_lines:
            bp = cell.add_paragraph()
            bp.paragraph_format.space_before = Pt(0)
            bp.paragraph_format.space_after = Pt(2)
            bp.paragraph_format.line_spacing = 1.3
            _append_rich_runs(
                bp,
                ln,
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
                footnotes=footnotes,
                fn_order=fn_order,
            )
            for r in bp.runs:
                if r.font.size is None:
                    r.font.size = Pt(10)
                if r.font.color.rgb is None:
                    r.font.color.rgb = ink_rgb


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
    header_groups: list[dict[str, Any]] | None = None,
    note: str | None = None,
    muted_hex: str = "5A6270",
) -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    from table_builder import _validate_header_groups

    groups = _validate_header_groups(header_groups, len(headers))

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

    header_row_count = 2 if groups else 1
    table = doc.add_table(rows=header_row_count + len(rows), cols=max(1, len(headers)))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    top_rule = {"val": "single", "sz": 12, "color": _hex6(accent_hex)}
    mid_rule = {"val": "single", "sz": 6, "color": _hex6(accent_hex)}
    bot_rule = {"val": "single", "sz": 12, "color": _hex6(accent_hex)}
    grp_rule = {"val": "single", "sz": 4, "color": _hex6(accent_hex)}

    # 表头行跨页重复（单级/两级分组表头均写入 w:tblHeader）+ 全表所有行禁止单行跨页劈裂（w:cantSplit）
    for h_r in range(header_row_count):
        trPr = table.rows[h_r]._tr.get_or_add_trPr()
        if trPr.find(qn("w:tblHeader")) is None:
            trPr.append(OxmlElement("w:tblHeader"))
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))
    for row_obj in table.rows[header_row_count:]:
        trPr = row_obj._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))

    if groups:
        col_cursor = 0
        for grp in groups:
            span = grp["span"]
            end_col = col_cursor + span - 1
            g_label = grp["label"].strip()
            cell = table.cell(0, col_cursor)
            if span > 1:
                cell = cell.merge(table.cell(0, end_col))
            _set_cell_borders(cell, top=top_rule, bottom=grp_rule if g_label else None)
            _set_cell_margins(cell)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            if g_label:
                r = p.add_run(g_label)
                r.bold = True
                r.font.size = Pt(10)
                r.font.color.rgb = RGBColor(*_rgb_tuple(ink_hex))
                _bind_east_asia_font(r, body_en, "SimHei")
            col_cursor = end_col + 1

    sub_hdr_row = 1 if groups else 0
    for c_idx, h_text in enumerate(headers):
        cell = table.cell(sub_hdr_row, c_idx)
        _set_cell_borders(cell, top=None if groups else top_rule, bottom=mid_rule)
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

    for data_i, row_vals in enumerate(rows):
        r_idx = header_row_count + data_i
        is_last = data_i == len(rows) - 1
        for c_idx in range(len(headers)):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = table.cell(r_idx, c_idx)
            _set_cell_borders(cell, bottom=bot_rule if is_last else None)
            _set_cell_margins(cell)
            if zebra_hex and (data_i + 1) % 2 == 0:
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

    if note and str(note).strip():
        note_raw = str(note).strip()
        note_str = note_raw if re.match(r"^(?:注[：:]|Note\s*:)", note_raw, re.IGNORECASE) else f"注：{note_raw}"
        np = doc.add_paragraph()
        np.paragraph_format.space_before = Pt(3)
        np.paragraph_format.space_after = Pt(8)
        nr = np.add_run(note_str)
        nr.font.size = Pt(8.5)
        nr.font.color.rgb = RGBColor(*_rgb_tuple(muted_hex))
        _bind_east_asia_font(nr, body_en, body_cn)


def _add_subfigures_block(
    doc,
    subfigs: list[dict[str, Any]],
    *,
    caption: str,
    root_dir: Path,
    ncols: int,
    total_width_in: float = 5.8,
    body_en: str = "Times New Roman",
    body_cn: str = "SimSun",
    muted_rgb=None,
) -> None:
    """使用无边框固定布局等宽多列表格并排插入多子图与居中小字子题注，表格下方输出总图注。"""
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    cols = max(1, ncols)
    rows = (len(subfigs) + cols - 1) // cols
    col_w = total_width_in / cols
    img_w = max(1.0, col_w - 0.18)
    col_dxa = int(round(col_w * 1440))

    tbl = doc.add_table(rows=rows, cols=cols)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False

    # 显式写入固定布局 <w:tblLayout w:type="fixed"/>
    tblPr = tbl._tbl.tblPr
    tblLayout = tblPr.find(qn("w:tblLayout"))
    if tblLayout is None:
        tblLayout = OxmlElement("w:tblLayout")
        tblPr.append(tblLayout)
    tblLayout.set(qn("w:type"), "fixed")

    for r_i in range(rows):
        for c_i in range(cols):
            cell = tbl.cell(r_i, c_i)
            cell.width = Inches(col_w)
            _set_cell_borders(cell)
            _set_cell_margins(cell, top=40, bottom=40, left=60, right=60)
            tcPr = cell._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is None:
                tcW = OxmlElement("w:tcW")
                tcPr.append(tcW)
            tcW.set(qn("w:w"), str(col_dxa))
            tcW.set(qn("w:type"), "dxa")

            sf_idx = r_i * cols + c_i
            if sf_idx < len(subfigs):
                sf = subfigs[sf_idx]
                sf_path = Path(sf["path"])
                if not sf_path.is_absolute():
                    sf_path = (root_dir / sf_path).resolve()
                if not sf_path.is_file():
                    raise FileNotFoundError(f"子图文件不存在：{sf_path}")

                p_img = cell.paragraphs[0]
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.space_before = Pt(2)
                p_img.paragraph_format.space_after = Pt(2)
                p_img.paragraph_format.keep_with_next = True
                p_img.add_run().add_picture(str(sf_path), width=Inches(img_w))

                tag = f"({chr(ord('a') + sf_idx)})"
                raw_sc = str(sf.get("caption") or "").strip()
                if raw_sc:
                    sc_text = raw_sc if re.match(r"^\([a-zA-Z0-9]+\)", raw_sc) else f"{tag} {raw_sc}"
                else:
                    sc_text = tag
                p_sc = cell.add_paragraph()
                p_sc.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_sc.paragraph_format.space_before = Pt(0)
                p_sc.paragraph_format.space_after = Pt(4)
                p_sc.paragraph_format.keep_with_next = True
                r_sc = p_sc.add_run(sc_text)
                r_sc.font.size = Pt(8.5)
                if muted_rgb is not None:
                    r_sc.font.color.rgb = muted_rgb
                _bind_east_asia_font(r_sc, body_en, body_cn)
            else:
                cell.paragraphs[0].paragraph_format.keep_with_next = True

    cap_p = doc.add_paragraph()
    cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap_p.paragraph_format.space_before = Pt(2)
    cap_p.paragraph_format.space_after = Pt(8)
    cr = cap_p.add_run(caption)
    cr.font.size = Pt(9.5)
    if muted_rgb is not None:
        cr.font.color.rgb = muted_rgb
    _bind_east_asia_font(cr, body_en, body_cn)


def _add_equation_block(
    doc,
    expr: str,
    number: str = "",
    *,
    body_en: str = "Times New Roman",
    body_cn: str = "SimSun",
    math_mode: str = "omml",
    env: str | None = None,
    lines: list[str] | None = None,
    numbered: bool = True,
    where: list[str] | str | None = None,
) -> None:
    """使用对称固定净宽无边框三列表格 [1272, 6528, 1272] 实现「绝对真居中公式 + 垂直居中右对齐编号」。"""
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    from lxml import etree

    mode = str(math_mode or "omml").strip().lower()
    if mode not in ("omml", "mathtype-tex"):
        mode = "omml"

    tbl = doc.add_table(rows=1, cols=3)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_fixed_widths(tbl, [1272, 6528, 1272])
    c_left, c_eq, c_num = tbl.cell(0, 0), tbl.cell(0, 1), tbl.cell(0, 2)
    _set_cell_borders(c_left)
    _set_cell_borders(c_eq)
    _set_cell_borders(c_num)
    _set_cell_margins(c_left, top=110, bottom=110, left=0, right=20)
    _set_cell_margins(c_eq, top=110, bottom=110, left=40, right=40)
    _set_cell_margins(c_num, top=110, bottom=110, left=20, right=0)
    _set_cell_valign(c_left, "center")
    _set_cell_valign(c_eq, "center")
    _set_cell_valign(c_num, "center")

    p1 = c_eq.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_before = Pt(0)
    p1.paragraph_format.space_after = Pt(0)
    p1.paragraph_format.first_line_indent = Pt(0)
    p_left = c_left.paragraphs[0]
    p_left.paragraph_format.space_before = Pt(0)
    p_left.paragraph_format.space_after = Pt(0)
    p_left.paragraph_format.first_line_indent = Pt(0)

    norm_expr = _normalize_latex_for_omml(expr, env=env, lines=lines)
    if mode == "mathtype-tex":
        tex_run = p1.add_run(f"\\[ {norm_expr} \\]")
        tex_run.font.size = Pt(10.0)
        tex_run.font.name = "Cambria Math"
        _bind_east_asia_font(tex_run, "Cambria Math", body_cn)
    else:
        omath_el = _latex_to_omml_element(expr, env=env, lines=lines)
        omath_para = etree.Element(f"{{{OMML_NS}}}oMathPara", nsmap={"m": OMML_NS, "w": W_NS})
        omath_para_pr = etree.SubElement(omath_para, f"{{{OMML_NS}}}oMathParaPr")
        m_jc = etree.SubElement(omath_para_pr, f"{{{OMML_NS}}}jc")
        m_jc.set(f"{{{OMML_NS}}}val", "center")
        omath_para.append(omath_el)
        p1._p.append(omath_para)

    p2 = c_num.paragraphs[0]
    p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(0)
    p2.paragraph_format.first_line_indent = Pt(0)
    if numbered and str(number).strip():
        r2 = p2.add_run(f"({number})" if not str(number).startswith("(") else str(number))
        r2.font.size = Pt(10.5)
        _bind_east_asia_font(r2, body_en, body_en)

    if where:
        if isinstance(where, list):
            items = [str(w).strip() for w in where if str(w).strip()]
            has_cjk_where = any(re.search(r"[\u4e00-\u9fff]", it) for it in items)
            where_text = ("；" if has_cjk_where else "; ").join(items)
        else:
            where_text = str(where).strip()
            has_cjk_where = bool(re.search(r"[\u4e00-\u9fff]", where_text))
        if where_text:
            if not re.match(r"^(?:其中|where\b)", where_text, flags=re.IGNORECASE):
                where_text = ("其中，" if has_cjk_where else "where ") + where_text
            if has_cjk_where and not where_text.endswith(("。", "；", "：", ".", ";")):
                where_text += "。"
            pw = doc.add_paragraph()
            pw.paragraph_format.first_line_indent = Pt(0)
            pw.paragraph_format.space_before = Pt(2)
            pw.paragraph_format.space_after = Pt(6)
            pw.paragraph_format.line_spacing = 1.2
            _append_rich_runs(pw, where_text, body_en=body_en, body_cn=body_cn)
            for run in pw.runs:
                if run.font.size is None:
                    run.font.size = Pt(10.0)


def detect_libreoffice() -> str | None:
    """探测本机 LibreOffice（soffice）可执行路径。"""
    import shutil

    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for cand in (
        Path("C:/Program Files/LibreOffice/program/soffice.exe"),
        Path("C:/Program Files (x86)/LibreOffice/program/soffice.exe"),
        Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
    ):
        if cand.is_file():
            return str(cand)
    return None


def convert_office_to_pdf(src_path: Path, out_dir: Path) -> Path:
    """使用隔离 Profile 调用 LibreOffice 无头将 .docx/.xlsx 转为 .pdf 供视觉审计。"""
    import subprocess
    import tempfile

    soffice = detect_libreoffice()
    if not soffice:
        raise RuntimeError("未检测到 LibreOffice (soffice)，无法执行 Office 转 PDF 视觉审计。")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as prof_dir:
        prof_uri = Path(prof_dir).resolve().as_uri()
        proc = subprocess.run(
            [
                soffice,
                f"-env:UserInstallation={prof_uri}",
                "--headless",
                "--norestore",
                "--convert-to", "pdf",
                "--outdir", str(out_dir.resolve()),
                str(src_path.resolve()),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        pdf_path = out_dir / f"{src_path.stem}.pdf"
        if proc.returncode != 0 or not pdf_path.is_file():
            raise RuntimeError(f"LibreOffice 转 PDF 失败 (rc={proc.returncode}): {proc.stderr or proc.stdout}")
        return pdf_path


def visual_audit_docx(docx_path: Path) -> dict[str, Any]:
    """通过 LibreOffice → PDF → PyMuPDF 逐页 PNG + aesthetic_audit 灰度分层核验 DOCX 实际排版效果。"""
    import aesthetic_audit
    import pdf_builder

    preview_dir = docx_path.parent / f"{docx_path.stem}_visual_audit"
    pdf_path = convert_office_to_pdf(docx_path, preview_dir)
    pdf_info = pdf_builder.inspect_pdf(pdf_path)
    pngs = pdf_builder.pdf_to_images(pdf_path, preview_dir, dpi=140)
    sheet = preview_dir / "overview-aesthetic.png"
    audit = aesthetic_audit.audit_targets(pngs, out_sheet=sheet)
    # 白底文字页尾页（如仅几行参考文献）墨色像素占比可 <1%，不套用海报 P01 阈值误杀；以无空白页且每页存在有效墨色为准。
    has_ink_all_pages = all(
        (item["zones"]["dark_pct"] + item["zones"]["mid_pct"]) > 0.05
        for item in audit.get("items", [])
    )
    return {
        "ok": pdf_info["ok"] and has_ink_all_pages,
        "pdf": str(pdf_path),
        "pages": pdf_info["pages"],
        "preview_pages": [str(p) for p in pngs],
        "compare_sheet": audit["compare_sheet"],
        "pdf_issues": pdf_info["issues"],
        "visual_audit": audit,
    }


def _find_and_split_span_in_paragraph(p, target_text: str):
    """在 <w:p> 中跨连续纯文本 <w:r> 精确定位 target_text，仅在首尾边界拆分 run，返回 (insert_idx, matched_runs, template_rpr)。"""
    from lxml import etree

    import copy

    if not target_text:
        return None

    xml_space_attr = "{http://www.w3.org/XML/1998/namespace}space"
    tag_r = f"{{{W_NS}}}r"
    tag_t = f"{{{W_NS}}}t"
    tag_rpr = f"{{{W_NS}}}rPr"

    def _is_pure_text_run(el) -> bool:
        if el.tag != tag_r:
            return False
        t_nodes = [c for c in el if c.tag == tag_t]
        if len(t_nodes) != 1:
            return False
        for c in el:
            if c.tag not in (tag_rpr, tag_t):
                return False
        return bool(t_nodes[0].text)

    def _make_text_run(txt: str, rpr):
        el = etree.Element(tag_r)
        if rpr is not None:
            el.append(copy.deepcopy(rpr))
        t_el = etree.SubElement(el, tag_t)
        t_el.set(xml_space_attr, "preserve")
        t_el.text = txt
        return el

    # 将连续纯文本 <w:r> 划为段；遇到 <w:del>/<w:ins>/<m:oMath>/超链接/含换行或图片等非纯文本 run 时断开段
    segments: list[list[Any]] = []
    cur_seg: list[Any] = []
    for child in list(p):
        if _is_pure_text_run(child):
            cur_seg.append(child)
        else:
            if cur_seg:
                segments.append(cur_seg)
                cur_seg = []
    if cur_seg:
        segments.append(cur_seg)

    for seg in segments:
        offsets: list[tuple[Any, int, int]] = []
        buf: list[str] = []
        cursor = 0
        for r_el in seg:
            txt = r_el.find(tag_t).text or ""
            offsets.append((r_el, cursor, cursor + len(txt)))
            buf.append(txt)
            cursor += len(txt)
        full_seg = "".join(buf)
        hit_start = full_seg.find(target_text)
        if hit_start == -1:
            continue
        hit_end = hit_start + len(target_text)

        overlapping = [(r_el, s, e) for (r_el, s, e) in offsets if e > hit_start and s < hit_end]
        if not overlapping:
            continue

        first_r, f_start, _f_end = overlapping[0]
        last_r, l_start, _l_end = overlapping[-1]
        first_rpr = first_r.find(tag_rpr)
        template_rpr = copy.deepcopy(first_rpr) if first_rpr is not None else None

        if first_r is last_r:
            orig_txt = first_r.find(tag_t).text or ""
            cut_s = hit_start - f_start
            cut_e = hit_end - f_start
            before = orig_txt[:cut_s]
            mid = orig_txt[cut_s:cut_e]
            after = orig_txt[cut_e:]
            idx = list(p).index(first_r)
            if before or after:
                p.remove(first_r)
                pos = idx
                if before:
                    p.insert(pos, _make_text_run(before, first_rpr))
                    pos += 1
                mid_run = _make_text_run(mid, first_rpr)
                p.insert(pos, mid_run)
                if after:
                    p.insert(pos + 1, _make_text_run(after, first_rpr))
                return pos, [mid_run], template_rpr
            return idx, [first_r], template_rpr

        # 跨多个 <w:r>：仅在首尾边界拆分，中间 run 完整保留原样与样式
        cut_f = hit_start - f_start
        if cut_f > 0:
            f_t = first_r.find(tag_t)
            f_txt = f_t.text or ""
            before_run = _make_text_run(f_txt[:cut_f], first_rpr)
            p.insert(list(p).index(first_r), before_run)
            f_t.set(xml_space_attr, "preserve")
            f_t.text = f_txt[cut_f:]

        cut_l = hit_end - l_start
        l_t = last_r.find(tag_t)
        l_txt = l_t.text or ""
        if cut_l < len(l_txt):
            last_rpr = last_r.find(tag_rpr)
            after_run = _make_text_run(l_txt[cut_l:], last_rpr)
            l_t.set(xml_space_attr, "preserve")
            l_t.text = l_txt[:cut_l]
            p.insert(list(p).index(last_r) + 1, after_run)

        matched_runs = [r_el for r_el, _, _ in overlapping]
        insert_idx = list(p).index(matched_runs[0])
        return insert_idx, matched_runs, template_rpr

    return None


def patch_docx_with_revision(
    src_docx: Path,
    out_docx: Path,
    replacements: dict[str, str],
    *,
    author: str = "yf-design",
) -> dict[str, Any]:
    """在副本上以原生 OOXML 修订模式（w:del + w:ins）执行定向改稿（支持跨 <w:r> 命中），绝不覆盖原文件。"""
    from lxml import etree

    if src_docx.resolve() == out_docx.resolve():
        raise ValueError("修订改稿须输出到新副本路径，严禁覆盖原文件。")
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    xml_space_attr = "{http://www.w3.org/XML/1998/namespace}space"
    import copy
    import zipfile

    rev_id = 100
    applied = 0

    with zipfile.ZipFile(src_docx, "r") as zin, zipfile.ZipFile(out_docx, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            raw = zin.read(item.filename)
            if item.filename == "word/document.xml":
                root = etree.fromstring(raw)
                for p in root.findall(f".//{{{W_NS}}}p"):
                    for old_txt, new_txt in replacements.items():
                        if not old_txt:
                            continue
                        while True:
                            hit = _find_and_split_span_in_paragraph(p, old_txt)
                            if hit is None:
                                break
                            insert_idx, matched_runs, template_rpr = hit
                            rev_id += 1
                            w_del = etree.Element(
                                f"{{{W_NS}}}del",
                                {f"{{{W_NS}}}id": str(rev_id), f"{{{W_NS}}}author": author, f"{{{W_NS}}}date": now_iso},
                            )
                            for mr in matched_runs:
                                mr_rpr = mr.find(f"{{{W_NS}}}rPr")
                                mr_t = mr.find(f"{{{W_NS}}}t")
                                rd = etree.SubElement(w_del, f"{{{W_NS}}}r")
                                if mr_rpr is not None:
                                    rd.append(copy.deepcopy(mr_rpr))
                                dt = etree.SubElement(rd, f"{{{W_NS}}}delText")
                                dt.set(xml_space_attr, "preserve")
                                dt.text = (mr_t.text or "") if mr_t is not None else ""
                                p.remove(mr)

                            p.insert(insert_idx, w_del)

                            rev_id += 1
                            w_ins = etree.Element(
                                f"{{{W_NS}}}ins",
                                {f"{{{W_NS}}}id": str(rev_id), f"{{{W_NS}}}author": author, f"{{{W_NS}}}date": now_iso},
                            )
                            ri = etree.SubElement(w_ins, f"{{{W_NS}}}r")
                            if template_rpr is not None:
                                ri.append(copy.deepcopy(template_rpr))
                            it = etree.SubElement(ri, f"{{{W_NS}}}t")
                            it.set(xml_space_attr, "preserve")
                            it.text = new_txt
                            p.insert(insert_idx + 1, w_ins)
                            applied += 1
                raw = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(item, raw)

    audit = inspect_docx(out_docx)
    return {"ok": audit["ok"] and applied > 0, "output": str(out_docx), "revisions_applied": applied, "audit": audit}


def add_docx_comments(
    src_docx: Path,
    out_docx: Path,
    comments: dict[str, str] | list[tuple[str, str]],
    *,
    author: str = "yf-design",
    initials: str = "YF",
) -> dict[str, Any]:
    """在副本上向命中文本插入 Word 原生审阅批注（w:comment，支持跨 <w:r> 命中并完整保留原格式），绝不覆盖原文件。"""
    from lxml import etree

    src_docx = Path(src_docx)
    out_docx = Path(out_docx)
    if src_docx.resolve() == out_docx.resolve():
        raise ValueError("审阅批注须输出到新副本路径，严禁覆盖原文件。")
    out_docx.parent.mkdir(parents=True, exist_ok=True)

    import zipfile

    comment_pairs: list[tuple[str, str]] = (
        list(comments.items()) if isinstance(comments, dict) else [(str(k), str(v)) for k, v in comments]
    )
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    xml_space_attr = "{http://www.w3.org/XML/1998/namespace}space"

    with zipfile.ZipFile(src_docx, "r") as zin:
        existing_names = set(zin.namelist())
        if "word/comments.xml" in existing_names:
            comments_root = etree.fromstring(zin.read("word/comments.xml"))
            existing_ids: list[int] = []
            for c_node in comments_root.findall(f"{{{W_NS}}}comment"):
                raw_id = c_node.get(f"{{{W_NS}}}id")
                if raw_id is not None and raw_id.lstrip("-").isdigit():
                    existing_ids.append(int(raw_id))
            next_id = (max(existing_ids) + 1) if existing_ids else 0
        else:
            comments_root = etree.Element(f"{{{W_NS}}}comments", nsmap={"w": W_NS})
            next_id = 0

        doc_root = etree.fromstring(zin.read("word/document.xml"))
        applied = 0

        for target_txt, comment_txt in comment_pairs:
            if not target_txt:
                continue
            for p in doc_root.findall(f".//{{{W_NS}}}p"):
                hit = _find_and_split_span_in_paragraph(p, target_txt)
                if hit is None:
                    continue
                insert_idx, matched_runs, _template_rpr = hit
                cid = str(next_id)
                next_id += 1

                c_start = etree.Element(f"{{{W_NS}}}commentRangeStart", {f"{{{W_NS}}}id": cid})
                p.insert(insert_idx, c_start)

                end_pos = list(p).index(matched_runs[-1]) + 1
                c_end = etree.Element(f"{{{W_NS}}}commentRangeEnd", {f"{{{W_NS}}}id": cid})
                p.insert(end_pos, c_end)

                r_ref = etree.Element(f"{{{W_NS}}}r")
                r_ref_pr = etree.SubElement(r_ref, f"{{{W_NS}}}rPr")
                r_ref_style = etree.SubElement(r_ref_pr, f"{{{W_NS}}}rStyle")
                r_ref_style.set(f"{{{W_NS}}}val", "CommentReference")
                c_ref = etree.SubElement(r_ref, f"{{{W_NS}}}commentReference")
                c_ref.set(f"{{{W_NS}}}id", cid)
                p.insert(end_pos + 1, r_ref)

                c_el = etree.SubElement(
                    comments_root,
                    f"{{{W_NS}}}comment",
                    {
                        f"{{{W_NS}}}id": cid,
                        f"{{{W_NS}}}author": author,
                        f"{{{W_NS}}}date": now_iso,
                        f"{{{W_NS}}}initials": initials,
                    },
                )
                c_p = etree.SubElement(c_el, f"{{{W_NS}}}p")
                c_r = etree.SubElement(c_p, f"{{{W_NS}}}r")
                c_t = etree.SubElement(c_r, f"{{{W_NS}}}t")
                c_t.set(xml_space_attr, "preserve")
                c_t.text = comment_txt

                applied += 1
                break

        comments_bytes = etree.tostring(comments_root, xml_declaration=True, encoding="UTF-8", standalone=True)
        doc_bytes = etree.tostring(doc_root, xml_declaration=True, encoding="UTF-8", standalone=True)

        with zipfile.ZipFile(out_docx, "w", zipfile.ZIP_DEFLATED) as zout:
            wrote_comments = False
            for item in zin.infolist():
                raw = zin.read(item.filename)
                if item.filename == "word/document.xml" and applied > 0:
                    raw = doc_bytes
                elif item.filename == "word/comments.xml" and applied > 0:
                    raw = comments_bytes
                    wrote_comments = True
                elif item.filename == "word/_rels/document.xml.rels" and applied > 0:
                    rels_root = etree.fromstring(raw)
                    rels = rels_root.findall(f"{{{REL_NS}}}Relationship")
                    if not any(rel.get("Type") == COMMENTS_REL_TYPE for rel in rels):
                        used_rids = {rel.get("Id", "") for rel in rels}
                        rid_num = 1
                        while f"rId{rid_num}" in used_rids:
                            rid_num += 1
                        rel_el = etree.SubElement(rels_root, f"{{{REL_NS}}}Relationship")
                        rel_el.set("Id", f"rId{rid_num}")
                        rel_el.set("Type", COMMENTS_REL_TYPE)
                        rel_el.set("Target", "comments.xml")
                        raw = etree.tostring(rels_root, xml_declaration=True, encoding="UTF-8", standalone=True)
                elif item.filename == "[Content_Types].xml" and applied > 0:
                    ct_root = etree.fromstring(raw)
                    overrides = ct_root.findall(f"{{{CT_NS}}}Override")
                    if not any(ov.get("PartName") == "/word/comments.xml" for ov in overrides):
                        ov_el = etree.SubElement(ct_root, f"{{{CT_NS}}}Override")
                        ov_el.set("PartName", "/word/comments.xml")
                        ov_el.set("ContentType", COMMENTS_CONTENT_TYPE)
                        raw = etree.tostring(ct_root, xml_declaration=True, encoding="UTF-8", standalone=True)
                zout.writestr(item, raw)

            if applied > 0 and not wrote_comments:
                zout.writestr("word/comments.xml", comments_bytes)

    audit = inspect_docx(out_docx)
    return {
        "ok": audit["ok"] and applied > 0,
        "output": str(out_docx),
        "comments_applied": applied,
        "audit": audit,
    }


def _extract_style_fonts(style) -> dict[str, str | None]:
    """从段落样式（必要时回溯 base_style）提取 ascii 与 eastAsia 字体名。"""
    from docx.oxml.ns import qn

    ascii_font: str | None = None
    ea_font: str | None = None
    cur = style
    visited: set[int] = set()
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        rPr = cur._element.find(qn("w:rPr"))
        if rPr is not None:
            rFonts = rPr.find(qn("w:rFonts"))
            if rFonts is not None:
                if ascii_font is None:
                    ascii_font = rFonts.get(qn("w:ascii")) or rFonts.get(qn("w:hAnsi"))
                if ea_font is None:
                    ea_font = rFonts.get(qn("w:eastAsia"))
        if ascii_font is None and cur.font is not None and cur.font.name:
            ascii_font = cur.font.name
        if ascii_font is not None and ea_font is not None:
            break
        cur = getattr(cur, "base_style", None)
    return {"ascii": ascii_font, "eastAsia": ea_font}


def inspect_template_docx(template_path: Path) -> dict[str, Any]:
    """探测高校/期刊 .docx 母版的页面尺寸、四边页边距、中英文样式映射及字体配置。"""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE

    template_path = Path(template_path)
    doc = Document(str(template_path))
    sec = doc.sections[0]
    page_width_cm = round(sec.page_width.cm, 2) if sec.page_width is not None else None
    page_height_cm = round(sec.page_height.cm, 2) if sec.page_height is not None else None
    margins_cm = {
        "top": round(sec.top_margin.cm, 2) if sec.top_margin is not None else None,
        "bottom": round(sec.bottom_margin.cm, 2) if sec.bottom_margin is not None else None,
        "left": round(sec.left_margin.cm, 2) if sec.left_margin is not None else None,
        "right": round(sec.right_margin.cm, 2) if sec.right_margin is not None else None,
    }

    para_styles: dict[str, Any] = {}
    para_styles_lower: dict[str, str] = {}
    for st in doc.styles:
        if st.type == WD_STYLE_TYPE.PARAGRAPH and st.name:
            para_styles[st.name] = st
            para_styles_lower.setdefault(st.name.strip().lower(), st.name)

    def _pick_style(candidates: tuple[str, ...]) -> str | None:
        for cand in candidates:
            if cand in para_styles:
                return cand
            low = cand.lower()
            if low in para_styles_lower:
                return para_styles_lower[low]
        return None

    normal_style = _pick_style(("正文", "Normal"))
    heading_styles: dict[int, str] = {}
    for lvl in (1, 2, 3):
        matched_name = _pick_style((f"标题 {lvl}", f"标题{lvl}", f"Heading {lvl}", f"Heading{lvl}"))
        if matched_name:
            heading_styles[lvl] = matched_name

    fonts: dict[str, dict[str, str | None]] = {}
    for st_name in [normal_style, *heading_styles.values()]:
        if st_name and st_name in para_styles and st_name not in fonts:
            fonts[st_name] = _extract_style_fonts(para_styles[st_name])

    return {
        "ok": True,
        "template": str(template_path),
        "page_width_cm": page_width_cm,
        "page_height_cm": page_height_cm,
        "margins_cm": margins_cm,
        "normal_style": normal_style,
        "heading_styles": heading_styles,
        "fonts": fonts,
    }


def _add_list_paragraph(
    doc,
    *,
    ordered: bool,
    index: int,
    body_en: str = "Times New Roman",
    body_cn: str = "SimSun",
):
    """安全创建列表段落：优先探测母版可用列表样式，缺失时回退普通段落 + 悬挂缩进 + 前缀，绝不抛 KeyError。"""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.shared import Cm

    candidates = (
        ("List Number", "列出编号", "列表编号")
        if ordered
        else ("List Bullet", "列出项目符号", "列表项目符号")
    )
    available = {
        st.name: st.name
        for st in doc.styles
        if st.type == WD_STYLE_TYPE.PARAGRAPH and st.name
    }
    available_lower = {k.strip().lower(): k for k in available}
    for cand in candidates:
        matched = available.get(cand) or available_lower.get(cand.lower())
        if matched:
            return doc.add_paragraph(style=matched)

    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.75)
    p.paragraph_format.first_line_indent = Cm(-0.45)
    prefix = f"{index}. " if ordered else "• "
    r_pref = p.add_run(prefix)
    _bind_east_asia_font(r_pref, body_en, body_cn)
    return p


def build_docx(
    spec: dict[str, Any],
    out_path: Path,
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
    template_docx: Path | None = None,
    visual_audit: bool = False,
    math_mode: str | None = None,
) -> dict[str, Any]:
    """根据结构化论文/报告 JSON 生成符合中文/国际出版规范的 .docx 文档并执行结构与可选视觉审计。"""
    from _spec_schema import prepare_runtime_spec
    import gbt7714
    import thesis_presets

    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("docx", spec)
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Inches, Pt, RGBColor

    pal_name = palette_name or spec.get("palette") or "academic-paper"
    effective_math_mode = str(math_mode or spec.get("math_mode") or "omml").strip().lower()
    if effective_math_mode not in ("omml", "mathtype-tex"):
        effective_math_mode = "omml"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    style_mode = str(spec.get("template", "cn-paper")).lower()
    is_cn_thesis = thesis_presets.is_thesis_template(style_mode)
    is_cn_academic = style_mode == "cn-paper" or is_cn_thesis
    tmeta = thesis_presets.resolve_thesis_meta(spec, style_mode)
    formal_thesis = bool(is_cn_thesis and tmeta["formal_thesis_mode"])
    chapter_numbering = bool(tmeta["chapter_numbering"]) if (is_cn_thesis or spec.get("chapter_numbering")) else False
    num_sep = str(tmeta.get("number_sep") or "-")
    body_cn = tmeta["body_font_cn"] if formal_thesis else ("SimSun" if is_cn_academic else "Microsoft YaHei")
    heading_cn = tmeta["heading_font_cn"] if formal_thesis else ("SimHei" if is_cn_academic else "Microsoft YaHei")
    body_en = tmeta["body_font_en"] if formal_thesis else ("Times New Roman" if is_cn_academic else "Segoe UI")
    ink_rgb = RGBColor(*_rgb_tuple(theme["ink"]))
    accent_rgb = RGBColor(*_rgb_tuple(theme["accent"]))
    muted_rgb = RGBColor(*_rgb_tuple(theme["semantic"]["text_secondary"]))

    def _apply_page_geometry(target_sec) -> None:
        page_size = str(spec.get("page_size", "a4")).lower()
        if page_size == "letter":
            target_sec.page_width = Inches(8.5)
            target_sec.page_height = Inches(11.0)
        else:
            target_sec.page_width = Cm(21.0)
            target_sec.page_height = Cm(29.7)
        if formal_thesis:
            m_cm = tmeta["margins_cm"]
            target_sec.top_margin = Cm(float(m_cm["top"]))
            target_sec.bottom_margin = Cm(float(m_cm["bottom"]))
            target_sec.left_margin = Cm(float(m_cm["left"]))
            target_sec.right_margin = Cm(float(m_cm["right"]))
        else:
            target_sec.top_margin = Cm(2.54)
            target_sec.bottom_margin = Cm(2.54)
            target_sec.left_margin = Cm(2.8)
            target_sec.right_margin = Cm(2.8)

    def _apply_body_header_footer(target_sec, header_text: str) -> None:
        if header_text:
            hp = target_sec.header.paragraphs[0]
            hp.alignment = WD_ALIGN_PARAGRAPH.CENTER if formal_thesis else WD_ALIGN_PARAGRAPH.RIGHT
            hr = hp.add_run(header_text[:48])
            hr.font.size = Pt(9)
            hr.font.color.rgb = muted_rgb
            _bind_east_asia_font(hr, body_en, body_cn)
        fp = target_sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if formal_thesis:
            fr_l = fp.add_run("- ")
            fr_l.font.size = Pt(9)
            fr_l.font.color.rgb = muted_rgb
            _bind_east_asia_font(fr_l, body_en, body_cn)
            _add_field(fp, "PAGE", font_size_pt=9)
            fr_r = fp.add_run(" -")
            fr_r.font.size = Pt(9)
            fr_r.font.color.rgb = muted_rgb
            _bind_east_asia_font(fr_r, body_en, body_cn)
        else:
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

    header_text = spec.get("running_header") or (tmeta.get("header_text") if formal_thesis else "") or spec.get("title", "")
    using_template = template_docx is not None and template_docx.is_file()
    tpl_profile: dict[str, Any] | None = inspect_template_docx(template_docx) if using_template else None
    doc = Document(str(template_docx)) if using_template else Document()
    # 写入真实标题与作者元数据，覆盖 python-docx 默认的 "python-docx" 占位作者
    raw_doc_title = str(spec.get("title") or "").strip()
    if raw_doc_title:
        doc.core_properties.title = raw_doc_title
    raw_authors = spec.get("authors") or spec.get("author")
    if isinstance(raw_authors, list):
        author_names = [
            str(a.get("name") if isinstance(a, dict) else a).strip()
            for a in raw_authors
            if (a.get("name") if isinstance(a, dict) else a)
        ]
        doc.core_properties.author = ", ".join(a for a in author_names if a)
    elif isinstance(raw_authors, str) and raw_authors.strip():
        doc.core_properties.author = raw_authors.strip()
    else:
        doc.core_properties.author = ""
    if using_template:
        # 复用母版页面设置、页眉页脚与样式，清空示例正文段落但不破坏节属性
        for p in list(doc.paragraphs):
            if p._element.find(f"{{{W_NS}}}pPr/{{{W_NS}}}sectPr") is not None:
                for child in list(p._element):
                    if child.tag != f"{{{W_NS}}}pPr":
                        p._element.remove(child)
            else:
                p._element.getparent().remove(p._element)
        for t in list(doc.tables):
            t._element.getparent().remove(t._element)
    else:
        sec = doc.sections[0]
        _apply_page_geometry(sec)

        normal = doc.styles["Normal"]
        normal.font.name = body_en
        normal.font.size = Pt(float(tmeta["body_size_pt"]) if formal_thesis else (10.5 if is_cn_academic else 11))
        normal.font.color.rgb = ink_rgb
        normal.paragraph_format.line_spacing = float(tmeta["line_spacing"]) if formal_thesis else 1.5
        normal.paragraph_format.space_after = Pt(4)
        _bind_east_asia_font(normal, body_en, body_cn)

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

        if not is_cn_thesis:
            sec.different_first_page_header_footer = bool(spec.get("different_first_page", True))
            _apply_body_header_footer(sec, header_text)

    def _add_body_paragraph(text: str = "") -> Any:
        if using_template and tpl_profile and tpl_profile.get("normal_style"):
            p = doc.add_paragraph(text, style=tpl_profile["normal_style"])
        else:
            p = doc.add_paragraph(text)
        p.paragraph_format.widow_control = True
        return p

    def _add_styled_heading(text: str, level: int = 1) -> Any:
        lvl = max(1, min(3, level))
        if using_template and tpl_profile:
            mapped = tpl_profile.get("heading_styles", {}).get(lvl)
            if mapped:
                hp = doc.add_paragraph(text, style=mapped)
                hp.paragraph_format.keep_with_next = True
                return hp
        hp = doc.add_heading(text, level=lvl)
        hp.paragraph_format.keep_with_next = True
        return hp

    # 标题、作者、单位、日期（formal_thesis 正式高校封面页 / 通用 cn-thesis / 期刊论文标题区）
    if formal_thesis:
        from docx.enum.table import WD_TABLE_ALIGNMENT

        if tmeta.get("classification") or tmeta.get("udc"):
            cls_tbl = doc.add_table(rows=1, cols=2)
            cls_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            cls_tbl.autofit = False
            _set_table_fixed_widths(cls_tbl, [4536, 4536])
            c_cls, c_udc = cls_tbl.cell(0, 0), cls_tbl.cell(0, 1)
            for c_top in (c_cls, c_udc):
                _set_cell_borders(c_top)
                _set_cell_margins(c_top, top=20, bottom=80, left=0, right=0)
            p_cls = c_cls.paragraphs[0]
            p_cls.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p_cls.paragraph_format.space_after = Pt(0)
            if tmeta.get("classification"):
                r_cls = p_cls.add_run(f"分类号：{tmeta['classification']}")
                r_cls.font.size = Pt(10)
                r_cls.font.color.rgb = muted_rgb
                _bind_east_asia_font(r_cls, body_en, body_cn)
            p_udc = c_udc.paragraphs[0]
            p_udc.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_udc.paragraph_format.space_after = Pt(0)
            if tmeta.get("udc"):
                r_udc = p_udc.add_run(f"UDC：{tmeta['udc']}")
                r_udc.font.size = Pt(10)
                r_udc.font.color.rgb = muted_rgb
                _bind_east_asia_font(r_udc, body_en, body_cn)

        if tmeta.get("university"):
            up = doc.add_paragraph()
            up.alignment = WD_ALIGN_PARAGRAPH.CENTER
            up.paragraph_format.space_before = Pt(28)
            up.paragraph_format.space_after = Pt(8)
            ur = up.add_run(str(tmeta["university"]))
            ur.bold = True
            ur.font.size = Pt(24)
            ur.font.color.rgb = accent_rgb
            _bind_east_asia_font(ur, body_en, heading_cn)

        if tmeta.get("degree"):
            dp = doc.add_paragraph()
            dp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            dp.paragraph_format.space_after = Pt(32)
            dr = dp.add_run(str(tmeta["degree"]))
            dr.bold = True
            dr.font.size = Pt(16)
            dr.font.color.rgb = ink_rgb
            _bind_east_asia_font(dr, body_en, heading_cn)

        title_p = doc.add_paragraph()
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_p.paragraph_format.space_before = Pt(12)
        title_p.paragraph_format.space_after = Pt(10)
        tr = title_p.add_run(spec.get("title", "未命名论文"))
        tr.bold = True
        tr.font.size = Pt(22)
        tr.font.color.rgb = ink_rgb
        _bind_east_asia_font(tr, body_en, heading_cn)

        if tmeta.get("title_en"):
            te_p = doc.add_paragraph()
            te_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            te_p.paragraph_format.space_after = Pt(18)
            ter = te_p.add_run(str(tmeta["title_en"]))
            ter.bold = bool(tmeta.get("bilingual_cover"))
            ter.font.size = Pt(14)
            ter.font.color.rgb = ink_rgb if tmeta.get("bilingual_cover") else muted_rgb
            _bind_east_asia_font(ter, body_en, body_cn)
        elif spec.get("subtitle"):
            sp = doc.add_paragraph()
            sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            sp.paragraph_format.space_after = Pt(18)
            sr = sp.add_run(spec["subtitle"])
            sr.font.size = Pt(14)
            sr.font.color.rgb = muted_rgb
            _bind_east_asia_font(sr, body_en, body_cn)

        authors_raw = spec.get("authors") or spec.get("author")
        authors_str = (
            "、".join(str(a).strip() for a in authors_raw if str(a).strip())
            if isinstance(authors_raw, list)
            else str(authors_raw or "").strip()
        )
        school_val = str(tmeta.get("school") or tmeta.get("department") or spec.get("affiliation") or "").strip()
        cover_rows: list[tuple[str, str]] = []
        if authors_str:
            cover_rows.append(("作　　者：", authors_str))
        if tmeta.get("student_id"):
            cover_rows.append(("学　　号：", str(tmeta["student_id"])))
        if school_val:
            cover_rows.append(("院　　系：", school_val))
        if tmeta.get("major"):
            cover_rows.append(("专　　业：", str(tmeta["major"])))
        if tmeta.get("advisor"):
            cover_rows.append(("指导教师：", str(tmeta["advisor"])))
        if tmeta.get("co_advisor"):
            cover_rows.append(("合作导师：", str(tmeta["co_advisor"])))
        if tmeta.get("date") or spec.get("date"):
            cover_rows.append(("完成日期：", str(tmeta.get("date") or spec.get("date"))))

        if cover_rows:
            spacer = doc.add_paragraph()
            spacer.paragraph_format.space_before = Pt(36)
            mtbl = doc.add_table(rows=len(cover_rows), cols=2)
            mtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            mtbl.autofit = False
            _set_table_fixed_widths(mtbl, [1800, 5000])
            underline_bdr = {"val": "single", "sz": 6, "color": _hex6(theme["ink"])}
            for r_i, (lbl_txt, val_txt) in enumerate(cover_rows):
                c0 = mtbl.cell(r_i, 0)
                c1 = mtbl.cell(r_i, 1)
                _set_cell_borders(c0)
                _set_cell_borders(c1, bottom=underline_bdr)
                _set_cell_margins(c0, top=70, bottom=70, left=40, right=40)
                _set_cell_margins(c1, top=70, bottom=70, left=60, right=60)
                _set_cell_valign(c0, "center")
                _set_cell_valign(c1, "center")
                p0 = c0.paragraphs[0]
                p0.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                p0.paragraph_format.space_after = Pt(0)
                r0 = p0.add_run(lbl_txt)
                r0.bold = True
                r0.font.size = Pt(12)
                _bind_east_asia_font(r0, body_en, heading_cn)
                p1 = c1.paragraphs[0]
                p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p1.paragraph_format.space_after = Pt(0)
                r1 = p1.add_run(val_txt)
                r1.font.size = Pt(12)
                _bind_east_asia_font(r1, body_en, body_cn)

        if tmeta.get("declaration_enabled"):
            doc.add_page_break()
            dh1 = doc.add_paragraph()
            dh1.alignment = WD_ALIGN_PARAGRAPH.CENTER
            dh1.paragraph_format.space_before = Pt(18)
            dh1.paragraph_format.space_after = Pt(12)
            dr1 = dh1.add_run("独创性声明")
            dr1.bold = True
            dr1.font.size = Pt(15)
            _bind_east_asia_font(dr1, body_en, heading_cn)

            dp1 = _add_body_paragraph(str(tmeta["declaration_text"]))
            dp1.paragraph_format.first_line_indent = Pt(24)
            for rr in dp1.runs:
                _bind_east_asia_font(rr, body_en, body_cn)

            sig1 = doc.add_paragraph()
            sig1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            sig1.paragraph_format.space_before = Pt(18)
            sig1.paragraph_format.space_after = Pt(28)
            sr1 = sig1.add_run("学位论文作者签名：______________　　日期：____ 年 __ 月 __ 日")
            sr1.font.size = Pt(11)
            _bind_east_asia_font(sr1, body_en, body_cn)

            dh2 = doc.add_paragraph()
            dh2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            dh2.paragraph_format.space_before = Pt(12)
            dh2.paragraph_format.space_after = Pt(12)
            dr2 = dh2.add_run("学位论文版权使用授权书")
            dr2.bold = True
            dr2.font.size = Pt(15)
            _bind_east_asia_font(dr2, body_en, heading_cn)

            dp2 = _add_body_paragraph(str(tmeta["copyright_text"]))
            dp2.paragraph_format.first_line_indent = Pt(24)
            for rr in dp2.runs:
                _bind_east_asia_font(rr, body_en, body_cn)

            sig2a = doc.add_paragraph()
            sig2a.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            sig2a.paragraph_format.space_before = Pt(18)
            sig2a.paragraph_format.space_after = Pt(8)
            sr2a = sig2a.add_run("学位论文作者签名：______________　　日期：____ 年 __ 月 __ 日")
            sr2a.font.size = Pt(11)
            _bind_east_asia_font(sr2a, body_en, body_cn)

            sig2b = doc.add_paragraph()
            sig2b.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            sig2b.paragraph_format.space_before = Pt(4)
            sr2b = sig2b.add_run("指导教师签名：__________________　　日期：____ 年 __ 月 __ 日")
            sr2b.font.size = Pt(11)
            _bind_east_asia_font(sr2b, body_en, body_cn)
    else:
        title_p = doc.add_paragraph()
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_p.paragraph_format.space_before = Pt(72 if is_cn_thesis else 6)
        title_p.paragraph_format.space_after = Pt(14 if is_cn_thesis else 8)
        tr = title_p.add_run(spec.get("title", "未命名论文"))
        tr.bold = True
        tr.font.size = Pt(22 if is_cn_thesis else 18)
        tr.font.color.rgb = ink_rgb
        _bind_east_asia_font(tr, body_en, heading_cn)

        if spec.get("subtitle"):
            sp = doc.add_paragraph()
            sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            sp.paragraph_format.space_after = Pt(18 if is_cn_thesis else 8)
            sr = sp.add_run(spec["subtitle"])
            sr.font.size = Pt(14 if is_cn_thesis else 12)
            sr.font.color.rgb = muted_rgb
            _bind_east_asia_font(sr, body_en, body_cn)

        authors = spec.get("authors") or spec.get("author")
        if authors:
            ap = doc.add_paragraph()
            ap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ap.paragraph_format.space_before = Pt(36 if is_cn_thesis else 0)
            ap.paragraph_format.space_after = Pt(8 if is_cn_thesis else 4)
            text = "，".join(authors) if isinstance(authors, list) else str(authors)
            ar = ap.add_run(text)
            ar.font.size = Pt(12 if is_cn_thesis else 11)
            _bind_east_asia_font(ar, body_en, body_cn)

        if spec.get("affiliation") or spec.get("date"):
            mp = doc.add_paragraph()
            mp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            mp.paragraph_format.space_after = Pt(12)
            meta_text = " · ".join(x for x in (spec.get("affiliation"), spec.get("date")) if x)
            mr = mp.add_run(meta_text)
            mr.font.size = Pt(10.5 if is_cn_thesis else 9.5)
            mr.font.color.rgb = muted_rgb
            _bind_east_asia_font(mr, body_en, body_cn)

    if is_cn_thesis:
        # 前置节：大写罗马页码，输出中英文摘要与目录
        front_sec = doc.add_section(WD_SECTION.NEW_PAGE)
        if not using_template:
            _apply_page_geometry(front_sec)
        front_sec.different_first_page_header_footer = False
        front_sec.header.is_linked_to_previous = False
        front_sec.footer.is_linked_to_previous = False
        _set_section_page_numbering(front_sec, fmt="upperRoman", start=1)
        ffp = front_sec.footer.paragraphs[0]
        ffp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_field(ffp, "PAGE", font_size_pt=9)

    # 预扫描章节树构建交叉引用映射 xref_map、文献引用映射 cite_map / bib_result 与脚注表
    xref_map: dict[str, str] = {}
    _pre_ch = 0
    _pre_fig = 0
    _pre_tbl = 0
    _pre_eq = 0
    _pre_callout: dict[str, int] = {"theorem": 0, "lemma": 0, "algorithm": 0, "note": 0}

    def _prescan_xrefs(sec_obj: dict[str, Any], level: int = 1) -> None:
        nonlocal _pre_ch, _pre_fig, _pre_tbl, _pre_eq
        if level == 1 and chapter_numbering:
            _pre_ch += 1
            _pre_fig = 0
            _pre_tbl = 0
            _pre_eq = 0
            for ck in _pre_callout:
                _pre_callout[ck] = 0
        for co in sec_obj.get("callouts", []):
            if isinstance(co, dict):
                ckind = str(co.get("kind", "note")).strip().lower()
                if ckind not in _pre_callout:
                    ckind = "note"
                _pre_callout[ckind] += 1
                if co.get("label"):
                    lbl = str(co["label"]).strip()
                    pref = lbl.split(":", 1)[0].lower() if ":" in lbl else ""
                    cn_lbl = _XREF_PREFIX_CN.get(pref, _CALLOUT_CN_NAMES.get(ckind, "说明"))
                    num_str = f"{_pre_ch}{num_sep}{_pre_callout[ckind]}" if chapter_numbering else str(_pre_callout[ckind])
                    xref_map[lbl] = f"{cn_lbl} {num_str}"
        for eq in sec_obj.get("equations", []):
            _pre_eq += 1
            if isinstance(eq, dict):
                if chapter_numbering:
                    num = f"{_pre_ch}{num_sep}{_pre_eq}"
                else:
                    num = str(eq.get("number", str(_pre_eq))).strip().strip("()")
                if eq.get("label"):
                    xref_map[str(eq["label"]).strip()] = f"式 ({num})"
        for tbl in sec_obj.get("tables", []):
            _pre_tbl += 1
            if isinstance(tbl, dict) and tbl.get("label"):
                xref_map[str(tbl["label"]).strip()] = thesis_presets.format_numbered_label(
                    "tab", _pre_ch, _pre_tbl, chapter_numbering=chapter_numbering, sep=num_sep
                )
        for fig in sec_obj.get("figures", []):
            _pre_fig += 1
            if isinstance(fig, dict):
                fig_lbl_disp = thesis_presets.format_numbered_label(
                    "fig", _pre_ch, _pre_fig, chapter_numbering=chapter_numbering, sep=num_sep
                )
                if fig.get("label"):
                    xref_map[str(fig["label"]).strip()] = fig_lbl_disp
                for j, sf in enumerate(fig.get("subfigures") or []):
                    if isinstance(sf, dict) and sf.get("label"):
                        xref_map[str(sf["label"]).strip()] = f"{fig_lbl_disp}({chr(97 + j)})"
        for sub in sec_obj.get("subsections", []):
            if isinstance(sub, dict):
                _prescan_xrefs(sub, level + 1)

    for _sec in spec.get("sections", []):
        if isinstance(_sec, dict):
            _prescan_xrefs(_sec, level=1)

    footnotes_map: dict[str, str] = {
        str(k).strip(): str(v) for k, v in (spec.get("footnotes") or {}).items()
    }
    fn_order: list[str] = []

    refs_raw = spec.get("references", [])
    raw_bib_style = str(spec.get("bib_style") or (tmeta["bib_style"] if formal_thesis else "")).strip().lower()
    _structured_bib_keys = (
        "entry_type", "type", "ref_type", "journal", "booktitle", "publisher",
        "address", "school", "institution", "volume", "number", "pages",
        "doi", "url", "urldate", "eprint", "patent_no", "standard_no",
    )
    has_structured_refs = any(
        isinstance(r, dict) and any(r.get(k) for k in _structured_bib_keys)
        for r in refs_raw
    )
    use_gbt7714 = (
        raw_bib_style.startswith("gbt7714")
        or raw_bib_style in ("numeric", "author-year")
        or formal_thesis
        or (is_cn_academic and has_structured_refs)
    )
    gbt_mode = "author-year" if "author-year" in raw_bib_style else "numeric"
    cite_superscript = bool(tmeta["cite_superscript"]) if (formal_thesis or "cite_superscript" in spec) else False
    if gbt_mode == "author-year":
        cite_superscript = False

    bib_result: dict[str, Any] | None = (
        gbt7714.format_bibliography(refs_raw, style=gbt_mode) if (use_gbt7714 and refs_raw) else None
    )
    cite_map: dict[str, int] = {}
    if bib_result:
        for _k, _item in bib_result["key_map"].items():
            cite_map[_k] = int(_item["index"])
    else:
        for _c_idx, _ref in enumerate(refs_raw, start=1):
            if isinstance(_ref, dict) and _ref.get("key"):
                cite_map[str(_ref["key"]).strip()] = _c_idx

    # 中文摘要与关键词 / 英文摘要与关键词 / 目录
    has_cn_abs = bool(spec.get("abstract") or spec.get("keywords"))
    has_en_abs = bool(spec.get("abstract_en") or spec.get("keywords_en"))

    if formal_thesis:
        if has_cn_abs:
            abs_h = _add_styled_heading("摘  要", level=1)
            abs_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if spec.get("abstract"):
                for abs_line in [ln.strip() for ln in str(spec["abstract"]).splitlines() if ln.strip()]:
                    ab = _add_body_paragraph()
                    ab.paragraph_format.first_line_indent = Pt(24)
                    ab.paragraph_format.space_after = Pt(6)
                    _append_rich_runs(
                        ab,
                        abs_line,
                        body_en=body_en,
                        body_cn=body_cn,
                        cite_map=cite_map,
                        bib_result=bib_result,
                        cite_superscript=cite_superscript,
                        xref_map=xref_map,
                        footnotes=footnotes_map,
                        fn_order=fn_order,
                    )
            if spec.get("keywords"):
                kp = _add_body_paragraph()
                kp.paragraph_format.space_before = Pt(8)
                kp.paragraph_format.space_after = Pt(12)
                kl = kp.add_run("关键词：")
                kl.bold = True
                kl.font.color.rgb = ink_rgb
                _bind_east_asia_font(kl, body_en, heading_cn)
                kw_str = "；".join(spec["keywords"]) if isinstance(spec["keywords"], list) else str(spec["keywords"])
                kt = kp.add_run(kw_str)
                _bind_east_asia_font(kt, body_en, body_cn)

        if has_en_abs:
            abs_en_h = _add_styled_heading("Abstract", level=1)
            abs_en_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if has_cn_abs:
                abs_en_h.paragraph_format.page_break_before = True
            if spec.get("abstract_en"):
                for abs_en_line in [ln.strip() for ln in str(spec["abstract_en"]).splitlines() if ln.strip()]:
                    ab_en = _add_body_paragraph()
                    ab_en.paragraph_format.first_line_indent = Pt(24)
                    ab_en.paragraph_format.space_after = Pt(6)
                    _append_rich_runs(
                        ab_en,
                        abs_en_line,
                        body_en=body_en,
                        body_cn=body_cn,
                        cite_map=cite_map,
                        bib_result=bib_result,
                        cite_superscript=cite_superscript,
                        xref_map=xref_map,
                        footnotes=footnotes_map,
                        fn_order=fn_order,
                    )
            if spec.get("keywords_en"):
                kp_en = _add_body_paragraph()
                kp_en.paragraph_format.space_before = Pt(8)
                kp_en.paragraph_format.space_after = Pt(12)
                kl_en = kp_en.add_run("Keywords: ")
                kl_en.bold = True
                kl_en.font.color.rgb = ink_rgb
                _bind_east_asia_font(kl_en, body_en, heading_cn)
                kw_en_str = "; ".join(spec["keywords_en"]) if isinstance(spec["keywords_en"], list) else str(spec["keywords_en"])
                kt_en = kp_en.add_run(kw_en_str)
                _bind_east_asia_font(kt_en, body_en, body_cn)
    else:
        if spec.get("abstract"):
            ab = doc.add_paragraph()
            ab.paragraph_format.left_indent = Cm(0.6)
            ab.paragraph_format.right_indent = Cm(0.6)
            ab.paragraph_format.space_after = Pt(6)
            ab_lbl = ab.add_run("摘要：")
            ab_lbl.bold = True
            ab_lbl.font.color.rgb = accent_rgb
            _bind_east_asia_font(ab_lbl, body_en, heading_cn)
            _append_rich_runs(
                ab,
                str(spec["abstract"]),
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
                footnotes=footnotes_map,
                fn_order=fn_order,
            )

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

        if spec.get("abstract_en"):
            ab_en = doc.add_paragraph()
            ab_en.paragraph_format.left_indent = Cm(0.6)
            ab_en.paragraph_format.right_indent = Cm(0.6)
            ab_en.paragraph_format.space_after = Pt(6)
            ab_en_lbl = ab_en.add_run("Abstract: ")
            ab_en_lbl.bold = True
            ab_en_lbl.font.color.rgb = accent_rgb
            _bind_east_asia_font(ab_en_lbl, body_en, heading_cn)
            _append_rich_runs(
                ab_en,
                str(spec["abstract_en"]),
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
                footnotes=footnotes_map,
                fn_order=fn_order,
            )

        if spec.get("keywords_en"):
            kp_en = doc.add_paragraph()
            kp_en.paragraph_format.left_indent = Cm(0.6)
            kp_en.paragraph_format.right_indent = Cm(0.6)
            kp_en.paragraph_format.space_after = Pt(12)
            kl_en = kp_en.add_run("Keywords: ")
            kl_en.bold = True
            kl_en.font.color.rgb = accent_rgb
            _bind_east_asia_font(kl_en, body_en, heading_cn)
            kw_en_str = "; ".join(spec["keywords_en"]) if isinstance(spec["keywords_en"], list) else str(spec["keywords_en"])
            kt_en = kp_en.add_run(kw_en_str)
            _bind_east_asia_font(kt_en, body_en, body_cn)

    if is_cn_thesis:
        if spec.get("toc", True):
            toc_h = _add_styled_heading("目  录" if formal_thesis else "目录", level=1)
            toc_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if formal_thesis and (has_cn_abs or has_en_abs):
                toc_h.paragraph_format.page_break_before = True
            toc_p = doc.add_paragraph()
            _add_field(toc_p, 'TOC \\o "1-3" \\h \\z \\u', font_size_pt=10.5)
            if formal_thesis:
                # 静态预填可读目录条目，确保在 LibreOffice 无头转换或未更新域时绝不出现空目录孤标题
                toc_ch = 0
                for _tsec in spec.get("sections", []):
                    if not isinstance(_tsec, dict) or not _tsec.get("heading"):
                        continue
                    toc_ch += 1
                    ch_title = thesis_presets.format_chapter_heading(
                        toc_ch, str(_tsec["heading"]), tmeta["chapter_style"]
                    )
                    tp1 = doc.add_paragraph()
                    tp1.paragraph_format.space_before = Pt(3)
                    tp1.paragraph_format.space_after = Pt(2)
                    tp1.paragraph_format.line_spacing = 1.3
                    tr1 = tp1.add_run(ch_title)
                    tr1.bold = True
                    tr1.font.size = Pt(11)
                    _bind_east_asia_font(tr1, body_en, heading_cn)
                    for _tsub in _tsec.get("subsections", []):
                        if isinstance(_tsub, dict) and _tsub.get("heading"):
                            tp2 = doc.add_paragraph()
                            tp2.paragraph_format.left_indent = Cm(0.75)
                            tp2.paragraph_format.space_before = Pt(1)
                            tp2.paragraph_format.space_after = Pt(1)
                            tp2.paragraph_format.line_spacing = 1.25
                            tr2 = tp2.add_run(str(_tsub["heading"]))
                            tr2.font.size = Pt(10.5)
                            _bind_east_asia_font(tr2, body_en, body_cn)
                if refs_raw:
                    tp_ref = doc.add_paragraph()
                    tp_ref.paragraph_format.space_before = Pt(3)
                    tp_ref.paragraph_format.space_after = Pt(2)
                    tp_ref.paragraph_format.line_spacing = 1.3
                    tr_ref = tp_ref.add_run("参考文献")
                    tr_ref.bold = True
                    tr_ref.font.size = Pt(11)
                    _bind_east_asia_font(tr_ref, body_en, heading_cn)
                if tmeta.get("acknowledgements"):
                    tp_ack = doc.add_paragraph()
                    tp_ack.paragraph_format.space_before = Pt(3)
                    tp_ack.paragraph_format.space_after = Pt(2)
                    tp_ack.paragraph_format.line_spacing = 1.3
                    tr_ack = tp_ack.add_run("致谢")
                    tr_ack.bold = True
                    tr_ack.font.size = Pt(11)
                    _bind_east_asia_font(tr_ack, body_en, heading_cn)
        # 正文节：重置阿拉伯页码并保留正文页眉与页脚页码
        body_sec = doc.add_section(WD_SECTION.NEW_PAGE)
        if not using_template:
            _apply_page_geometry(body_sec)
        body_sec.different_first_page_header_footer = False
        body_sec.header.is_linked_to_previous = False
        body_sec.footer.is_linked_to_previous = False
        _set_section_page_numbering(body_sec, fmt="decimal", start=1)
        _apply_body_header_footer(body_sec, header_text)
    elif spec.get("toc"):
        toc_h = _add_styled_heading("目录", level=1)
        toc_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        toc_p = doc.add_paragraph()
        _add_field(toc_p, 'TOC \\o "1-3" \\h \\z \\u', font_size_pt=10.5)
        doc.add_page_break()

    is_two_col = (not is_cn_thesis) and (int(spec.get("columns", 1)) == 2)
    if is_two_col:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        col_sec = doc.add_section(WD_SECTION.CONTINUOUS)
        if not using_template:
            _apply_page_geometry(col_sec)
        sectPr = col_sec._sectPr
        cols_el = sectPr.find(qn("w:cols"))
        if cols_el is None:
            cols_el = OxmlElement("w:cols")
            sectPr.append(cols_el)
        cols_el.set(qn("w:num"), "2")
        cols_el.set(qn("w:space"), "420")

    chapter_idx = 0
    fig_count = 0
    tbl_count = 0
    eq_count = 0
    total_fig_count = 0
    total_tbl_count = 0
    total_eq_count = 0
    callout_counts: dict[str, int] = {"theorem": 0, "lemma": 0, "algorithm": 0, "note": 0}
    root_dir = base_dir or out_path.parent

    def _prefix_caption(raw_cap: str, label: str) -> str:
        c = str(raw_cap or "").strip()
        if not c:
            return label
        if not chapter_numbering:
            return c
        if re.match(r"^(?:图|表)\s*\d+[\-.]\d+", c):
            return c
        stripped = re.sub(r"^(?:图|表)\s*\d+\s*", "", c).strip()
        return f"{label} {stripped}" if stripped else label

    def _render_section(sec_obj: dict[str, Any], level: int = 1) -> None:
        nonlocal chapter_idx, fig_count, tbl_count, eq_count, total_fig_count, total_tbl_count, total_eq_count
        if level == 1:
            chapter_idx += 1
            if chapter_numbering:
                fig_count = 0
                tbl_count = 0
                eq_count = 0
                for ck in callout_counts:
                    callout_counts[ck] = 0
        if sec_obj.get("heading"):
            h_text = (
                thesis_presets.format_chapter_heading(chapter_idx, sec_obj["heading"], tmeta["chapter_style"])
                if (formal_thesis and level == 1)
                else sec_obj["heading"]
            )
            hp = _add_styled_heading(h_text, level=min(3, level))
            if formal_thesis and level == 1:
                if tmeta.get("chapter_align") == "center":
                    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                if tmeta.get("chapter_page_break") and chapter_idx > 1:
                    hp.paragraph_format.page_break_before = True
        def _emit_paragraph(para_text: Any) -> None:
            p = _add_body_paragraph()
            if is_cn_academic:
                p.paragraph_format.first_line_indent = Pt(24 if formal_thesis else 21)
            _append_rich_runs(
                p,
                str(para_text),
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
                footnotes=footnotes_map,
                fn_order=fn_order,
            )

        def _emit_bullets(items: list[Any]) -> None:
            for b_idx, bullet in enumerate(items, start=1):
                bp = _add_list_paragraph(doc, ordered=False, index=b_idx, body_en=body_en, body_cn=body_cn)
                _append_rich_runs(
                    bp,
                    str(bullet),
                    body_en=body_en,
                    body_cn=body_cn,
                    cite_map=cite_map,
                    bib_result=bib_result,
                    cite_superscript=cite_superscript,
                    xref_map=xref_map,
                    footnotes=footnotes_map,
                    fn_order=fn_order,
                )

        def _emit_ordered_bullets(items: list[Any]) -> None:
            for ob_idx, obullet in enumerate(items, start=1):
                obp = _add_list_paragraph(doc, ordered=True, index=ob_idx, body_en=body_en, body_cn=body_cn)
                _append_rich_runs(
                    obp,
                    str(obullet),
                    body_en=body_en,
                    body_cn=body_cn,
                    cite_map=cite_map,
                    bib_result=bib_result,
                    cite_superscript=cite_superscript,
                    xref_map=xref_map,
                    footnotes=footnotes_map,
                    fn_order=fn_order,
                )

        def _emit_callout(co: Any) -> None:
            if not isinstance(co, dict):
                return
            ckind = str(co.get("kind", "note")).strip().lower()
            if ckind not in callout_counts:
                ckind = "note"
            callout_counts[ckind] += 1
            co_num: int | str = f"{chapter_idx}{num_sep}{callout_counts[ckind]}" if chapter_numbering else callout_counts[ckind]
            _add_callout_box(
                doc,
                ckind,
                str(co.get("title") or ""),
                str(co.get("body") or ""),
                number=co_num,
                accent_hex=theme["accent"],
                bg_hex=theme["accent_scale"]["50"],
                ink_hex=theme["ink"],
                body_en=body_en,
                body_cn=body_cn,
                heading_cn=heading_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
                footnotes=footnotes_map,
                fn_order=fn_order,
            )

        def _emit_code_block(cb: Any) -> None:
            code_str = cb.get("code", "") if isinstance(cb, dict) else str(cb)
            lang = str(cb.get("lang") or cb.get("language") or "") if isinstance(cb, dict) else ""
            cap = cb.get("caption", "") if isinstance(cb, dict) else ""
            _add_code_block(
                doc,
                code_str,
                lang=lang,
                caption=cap,
                accent_hex=theme["accent"],
                bg_hex=theme["neutral_scale"]["50"],
                border_hex=theme["semantic"]["border_subtle"],
                ink_hex=theme["ink"],
                muted_hex=theme["semantic"]["text_secondary"],
                body_cn=body_cn,
            )

        def _emit_equation(eq: Any) -> None:
            nonlocal eq_count, total_eq_count
            if isinstance(eq, dict):
                expr = str(eq.get("expr") or eq.get("tex") or eq.get("latex") or "")
                eq_env = eq.get("env")
                eq_lines = eq.get("lines") if isinstance(eq.get("lines"), list) else None
                numbered = bool(eq.get("numbered", True))
                eq_where = eq.get("where") if eq.get("where") is not None else eq.get("legend")
                eq_mode = str(eq.get("math_mode") or effective_math_mode).strip().lower()
            else:
                expr = str(eq)
                eq_env = None
                eq_lines = None
                numbered = True
                eq_where = None
                eq_mode = effective_math_mode
            if numbered:
                eq_count += 1
                total_eq_count += 1
                num = f"{chapter_idx}{num_sep}{eq_count}" if chapter_numbering else (eq.get("number", str(eq_count)) if isinstance(eq, dict) else str(eq_count))
            else:
                num = ""
            _add_equation_block(
                doc,
                expr,
                num,
                body_en=body_en,
                body_cn=body_cn,
                math_mode=eq_mode,
                env=eq_env,
                lines=eq_lines,
                numbered=numbered,
                where=eq_where,
            )
            return
            total_eq_count += 1

            if chapter_numbering:
                num = f"{chapter_idx}{num_sep}{eq_count}"
            else:
                num = eq.get("number", str(eq_count)) if isinstance(eq, dict) else str(eq_count)


        def _emit_table(tbl: Any) -> None:
            nonlocal tbl_count, total_tbl_count
            tbl_count += 1
            total_tbl_count += 1
            tbl_lbl = thesis_presets.format_numbered_label(
                "tab", chapter_idx, tbl_count, chapter_numbering=chapter_numbering, sep=num_sep
            )
            _add_booktabs_table(
                doc,
                tbl.get("headers", []),
                tbl.get("rows", []),
                caption=_prefix_caption(tbl.get("caption", ""), tbl_lbl),
                accent_hex=theme["accent"],
                ink_hex=theme["ink"],
                body_cn=body_cn,
                body_en=body_en,
                zebra_hex=theme["neutral_scale"]["50"] if not is_cn_academic else None,
                header_groups=tbl.get("header_groups"),
                note=tbl.get("note"),
                muted_hex=theme["semantic"]["text_secondary"],
            )

        def _emit_figure(fig: Any) -> None:
            nonlocal fig_count, total_fig_count
            if not isinstance(fig, dict):
                return
            subfigs = fig.get("subfigures") or []
            if subfigs:
                valid_subfigs = [sf for sf in subfigs if isinstance(sf, dict) and sf.get("path")]
                if not valid_subfigs:
                    return
                fig_count += 1
                total_fig_count += 1
                fig_lbl = thesis_presets.format_numbered_label(
                    "fig", chapter_idx, fig_count, chapter_numbering=chapter_numbering, sep=num_sep
                )
                ncols = int(fig.get("ncols", min(2, len(valid_subfigs))))
                default_sf_w = 3.0 if is_two_col else 5.8
                _add_subfigures_block(
                    doc,
                    valid_subfigs,
                    caption=_prefix_caption(fig.get("caption", ""), fig_lbl),
                    root_dir=root_dir,
                    ncols=ncols,
                    total_width_in=float(fig.get("width_in", default_sf_w)),
                    body_en=body_en,
                    body_cn=body_cn,
                    muted_rgb=muted_rgb,
                )
            else:
                raw_path = fig.get("path")
                if not raw_path:
                    return
                fig_count += 1
                total_fig_count += 1
                fig_lbl = thesis_presets.format_numbered_label(
                    "fig", chapter_idx, fig_count, chapter_numbering=chapter_numbering, sep=num_sep
                )
                img_path = Path(raw_path)
                if not img_path.is_absolute():
                    img_path = (root_dir / img_path).resolve()
                if not img_path.is_file():
                    raise FileNotFoundError(f"插图文件不存在：{img_path}")
                fp_img = doc.add_paragraph()
                fp_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                fp_img.paragraph_format.space_before = Pt(8)
                fp_img.paragraph_format.space_after = Pt(4)
                fp_img.paragraph_format.keep_with_next = True
                default_fig_w = 3.0 if is_two_col else 5.2
                width_in = float(fig.get("width_in", default_fig_w))
                fp_img.add_run().add_picture(str(img_path), width=Inches(width_in))
                cap_p = doc.add_paragraph()
                cap_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cap_p.paragraph_format.space_after = Pt(8)
                cr = cap_p.add_run(_prefix_caption(fig.get("caption", ""), fig_lbl))
                cr.font.size = Pt(9.5)
                cr.font.color.rgb = muted_rgb
                _bind_east_asia_font(cr, body_en, body_cn)

        blocks = sec_obj.get("blocks")
        if isinstance(blocks, list) and blocks:
            paras = sec_obj.get("paragraphs", [])
            bullets = sec_obj.get("bullets", [])
            obullets = sec_obj.get("ordered_bullets", [])
            callouts = sec_obj.get("callouts", [])
            code_blocks = sec_obj.get("code_blocks", [])
            equations = sec_obj.get("equations", [])
            tables = sec_obj.get("tables", [])
            figures = sec_obj.get("figures", [])

            used_para: set[int] = set()
            used_bullets: set[int] = set()
            used_obullets: set[int] = set()
            used_callouts: set[int] = set()
            used_code: set[int] = set()
            used_eq: set[int] = set()
            used_tbl: set[int] = set()
            used_fig: set[int] = set()

            single_dispatch = {
                "paragraph": (paras, used_para, _emit_paragraph),
                "callout": (callouts, used_callouts, _emit_callout),
                "code": (code_blocks, used_code, _emit_code_block),
                "equation": (equations, used_eq, _emit_equation),
                "table": (tables, used_tbl, _emit_table),
                "figure": (figures, used_fig, _emit_figure),
            }

            for blk in blocks:
                if not isinstance(blk, dict):
                    continue
                btype = str(blk.get("type") or "").strip().lower()
                if btype in single_dispatch:
                    arr, used_set, fn = single_dispatch[btype]
                    bidx = blk.get("index")
                    if isinstance(bidx, int) and 0 <= bidx < len(arr) and bidx not in used_set:
                        used_set.add(bidx)
                        fn(arr[bidx])
                elif btype == "bullets":
                    if "start" in blk and "end" in blk:
                        s_i = max(0, int(blk["start"]))
                        e_i = min(len(bullets), int(blk["end"]))
                        chunk = [bullets[k] for k in range(s_i, e_i) if k not in used_bullets]
                        used_bullets.update(range(s_i, e_i))
                        if chunk:
                            _emit_bullets(chunk)
                    elif isinstance(blk.get("index"), int):
                        bidx = blk["index"]
                        if 0 <= bidx < len(bullets) and bidx not in used_bullets:
                            used_bullets.add(bidx)
                            _emit_bullets([bullets[bidx]])
                elif btype == "ordered_bullets":
                    if "start" in blk and "end" in blk:
                        s_i = max(0, int(blk["start"]))
                        e_i = min(len(obullets), int(blk["end"]))
                        chunk = [obullets[k] for k in range(s_i, e_i) if k not in used_obullets]
                        used_obullets.update(range(s_i, e_i))
                        if chunk:
                            _emit_ordered_bullets(chunk)
                    elif isinstance(blk.get("index"), int):
                        bidx = blk["index"]
                        if 0 <= bidx < len(obullets) and bidx not in used_obullets:
                            used_obullets.add(bidx)
                            _emit_ordered_bullets([obullets[bidx]])

            # 兜底渲染未在 blocks 中声明的附加元素，防止外部手改 JSON 时漏渲染
            for idx_p, para in enumerate(paras):
                if idx_p not in used_para:
                    _emit_paragraph(para)
            rem_bullets = [b for idx_b, b in enumerate(bullets) if idx_b not in used_bullets]
            if rem_bullets:
                _emit_bullets(rem_bullets)
            rem_obullets = [ob for idx_ob, ob in enumerate(obullets) if idx_ob not in used_obullets]
            if rem_obullets:
                _emit_ordered_bullets(rem_obullets)
            for idx_co, co in enumerate(callouts):
                if idx_co not in used_callouts:
                    _emit_callout(co)
            for idx_cb, cb in enumerate(code_blocks):
                if idx_cb not in used_code:
                    _emit_code_block(cb)
            for idx_eq, eq in enumerate(equations):
                if idx_eq not in used_eq:
                    _emit_equation(eq)
            for idx_t, tbl in enumerate(tables):
                if idx_t not in used_tbl:
                    _emit_table(tbl)
            for idx_f, fig in enumerate(figures):
                if idx_f not in used_fig:
                    _emit_figure(fig)
        else:
            for para_text in sec_obj.get("paragraphs", []):
                _emit_paragraph(para_text)
            if sec_obj.get("bullets"):
                _emit_bullets(sec_obj["bullets"])
            if sec_obj.get("ordered_bullets"):
                _emit_ordered_bullets(sec_obj["ordered_bullets"])
            for co in sec_obj.get("callouts", []):
                _emit_callout(co)
            for cb in sec_obj.get("code_blocks", []):
                _emit_code_block(cb)
            for eq in sec_obj.get("equations", []):
                _emit_equation(eq)
            for tbl in sec_obj.get("tables", []):
                _emit_table(tbl)
            for fig in sec_obj.get("figures", []):
                _emit_figure(fig)
        for sub in sec_obj.get("subsections", []):
            _render_section(sub, level + 1)

    for section in spec.get("sections", []):
        _render_section(section, level=1)

    if fn_order:
        compact_fn = len(fn_order) <= 3
        fn_h = _add_styled_heading("注释", level=2 if (formal_thesis and compact_fn) else 1)
        if formal_thesis:
            if compact_fn:
                fn_h.alignment = WD_ALIGN_PARAGRAPH.LEFT
                fn_h.paragraph_format.page_break_before = False
                fn_h.paragraph_format.space_before = Pt(12)
                fn_h.paragraph_format.space_after = Pt(4)
                for r_fn_h in fn_h.runs:
                    r_fn_h.font.size = Pt(11)
                    r_fn_h.bold = True
                    _bind_east_asia_font(r_fn_h, body_en, heading_cn)
            else:
                fn_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
                fn_h.paragraph_format.page_break_before = True
        elif compact_fn:
            fn_h.paragraph_format.page_break_before = False
        for idx, fid in enumerate(fn_order, start=1):
            fp_fn = doc.add_paragraph()
            fp_fn.paragraph_format.left_indent = Cm(0.75)
            fp_fn.paragraph_format.first_line_indent = Cm(-0.75)
            fp_fn.paragraph_format.line_spacing = 1.25
            fp_fn.paragraph_format.space_after = Pt(3)
            r_lbl = fp_fn.add_run(f"[注{idx}]")
            r_lbl.font.size = Pt(9.5)
            _bind_east_asia_font(r_lbl, body_en, body_cn)
            r_sp = fp_fn.add_run(" ")
            r_sp.font.size = Pt(9.5)
            _bind_east_asia_font(r_sp, body_en, body_cn)
            _append_rich_runs(
                fp_fn,
                str(footnotes_map[fid]),
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
            )
            for run in fp_fn.runs:
                if run.font.size is None:
                    run.font.size = Pt(9.5)

    refs = spec.get("references", [])
    if refs:
        ref_h = _add_styled_heading("参考文献", level=1)
        if formal_thesis:
            ref_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ref_h.paragraph_format.page_break_before = True
        if bib_result:
            for it in bib_result["items"]:
                rp = doc.add_paragraph()
                rp.paragraph_format.left_indent = Cm(0.75)
                rp.paragraph_format.first_line_indent = Cm(-0.75)
                rp.paragraph_format.line_spacing = 1.25
                rp.paragraph_format.space_after = Pt(3)
                rr = rp.add_run(it["full_text"])
                rr.font.size = Pt(9.5)
                _bind_east_asia_font(rr, body_en, body_cn)
        else:
            for idx, ref_text in enumerate(refs, start=1):
                rp = doc.add_paragraph()
                rp.paragraph_format.left_indent = Cm(0.75)
                rp.paragraph_format.first_line_indent = Cm(-0.75)
                rp.paragraph_format.line_spacing = 1.25
                rp.paragraph_format.space_after = Pt(3)
                if isinstance(ref_text, dict):
                    parts: list[str] = []
                    auth_s = str(ref_text.get("author") or "").strip().rstrip(".")
                    title_s = str(ref_text.get("title") or "").strip().rstrip(".")
                    venue_s = str(ref_text.get("venue") or "").strip().rstrip(",.")
                    year_s = str(ref_text.get("year") or "").strip().rstrip(".")
                    if auth_s:
                        parts.append(f"{auth_s}.")
                    if title_s:
                        parts.append(f"{title_s}.")
                    tail_bits = [b for b in (venue_s, year_s) if b]
                    if tail_bits:
                        parts.append(", ".join(tail_bits) + ".")
                    formatted = " ".join(parts).strip() or str(ref_text.get("text") or ref_text.get("key") or "")
                else:
                    formatted = str(ref_text).strip()
                prefix = "" if re.match(r"^\[\d+\]", formatted) else f"[{idx}] "
                rr = rp.add_run(f"{prefix}{formatted}")
                rr.font.size = Pt(9.5)
                _bind_east_asia_font(rr, body_en, body_cn)

    ack_text = tmeta.get("acknowledgements")
    if ack_text:
        ack_h = _add_styled_heading("致谢", level=1)
        if formal_thesis:
            ack_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ack_h.paragraph_format.page_break_before = True
        for para_line in [ln.strip() for ln in str(ack_text).splitlines() if ln.strip()]:
            ap_ack = _add_body_paragraph()
            ap_ack.paragraph_format.first_line_indent = Pt(24 if formal_thesis else 21)
            _append_rich_runs(
                ap_ack,
                para_line,
                body_en=body_en,
                body_cn=body_cn,
                cite_map=cite_map,
                bib_result=bib_result,
                cite_superscript=cite_superscript,
                xref_map=xref_map,
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    audit = inspect_docx(out_path)
    result: dict[str, Any] = {
        "ok": audit["ok"],
        "output": str(out_path),
        "palette": pal_name,
        "template": style_mode,
        "used_template_docx": str(template_docx) if using_template else None,
        "template_profile": tpl_profile if using_template else None,
        "tables": total_tbl_count,
        "figures": total_fig_count,
        "equations": total_eq_count,
        "references": len(refs),
        "audit": audit,
    }
    if visual_audit:
        va = visual_audit_docx(out_path)
        result["visual_audit"] = va
        result["ok"] = result["ok"] and va["ok"]
    if _spec_aliases:
        result["spec_aliases"] = _spec_aliases
    if _spec_warnings:
        result["spec_warnings"] = _spec_warnings
    return result


def inspect_docx(path: Path) -> dict[str, Any]:
    """核查 .docx 文件的段落完整性、中文字体绑定、原生 OMML 公式数、修订数、图片介质与占位符残留。"""
    from docx import Document

    import zipfile

    issues: list[dict[str, Any]] = []
    doc = Document(path)
    non_empty_paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    full_text = "\n".join(non_empty_paras)

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        doc_xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
        if not non_empty_paras and "<w:t" not in doc_xml:
            issues.append({"code": "empty-document", "detail": "文档无有效段落文本"})
        for token in ("TODO", "TBD", "Lorem ipsum", "Sarah Chen", "Acme Corp"):
            if re.search(rf"\b{re.escape(token)}\b", full_text, re.IGNORECASE):
                issues.append({"code": "placeholder-leak", "detail": f"检测到占位符或假名残留：{token}"})
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", full_text))
        has_ea_font = "w:eastAsia" in doc_xml or (
            "word/styles.xml" in names and "w:eastAsia" in zf.read("word/styles.xml").decode("utf-8", errors="replace")
        )
        if has_cjk and not has_ea_font:
            issues.append({"code": "missing-eastasia-font", "detail": "包含中文内容但未显式绑定 w:eastAsia 字体"})
        media_files = sorted(n for n in names if n.startswith("word/media/"))
        omml_count = doc_xml.count(":oMath>") + doc_xml.count("<m:oMath")
        # 避免开始与闭合标签重复计数，统计 <m:oMath 起始标签
        omml_count = len(re.findall(r"<(?:[a-zA-Z0-9_]+:)?oMath\b", doc_xml))
        ins_count = len(re.findall(r"<w:ins\b", doc_xml))
        del_count = len(re.findall(r"<w:del\b", doc_xml))
        comments_count = 0
        if "word/comments.xml" in names:
            comments_xml = zf.read("word/comments.xml").decode("utf-8", errors="replace")
            comments_count = len(re.findall(r"<w:comment\b", comments_xml))
            if comments_count > 0:
                range_starts = set(re.findall(r'<w:commentRangeStart\b[^>]*\bw:id="([^"]+)"', doc_xml))
                range_ends = set(re.findall(r'<w:commentRangeEnd\b[^>]*\bw:id="([^"]+)"', doc_xml))
                if not range_starts or not range_ends or range_starts != range_ends:
                    issues.append({
                        "code": "invalid-comment-range",
                        "detail": f"word/comments.xml 含 {comments_count} 条批注，但 document.xml 中 commentRangeStart/commentRangeEnd 不匹配",
                    })

    return {
        "ok": len(issues) == 0,
        "paragraphs": len(non_empty_paras),
        "tables": len(doc.tables),
        "media_count": len(media_files),
        "omml_equations": omml_count,
        "tracked_changes": {"ins": ins_count, "del": del_count},
        "comments_count": comments_count,
        "issues": issues,
    }


def _extract_paragraph_text(p_el) -> str:
    """按文档顺序提取段落文本，同时拼接 <w:t> 与 <m:t>（原生 OMML 公式文本），避免丢公式。"""
    parts: list[str] = []
    w_t = f"{{{W_NS}}}t"
    m_t = f"{{{OMML_NS}}}t"
    w_tab = f"{{{W_NS}}}tab"
    w_br = f"{{{W_NS}}}br"
    for node in p_el.iter():
        tag = node.tag
        if tag == w_t or tag == m_t:
            if node.text:
                parts.append(node.text)
        elif tag == w_tab:
            parts.append("\t")
        elif tag == w_br:
            parts.append("\n")
    return "".join(parts).strip()


def extract_docx(path: Path) -> dict[str, Any]:
    """反向抽取 .docx 的核心属性、按 Heading 1/2/3 聚合的 sections 大纲、含公式正文段落与表格摘要。"""
    from docx import Document

    doc = Document(path)
    cp = doc.core_properties
    metadata = {
        "title": cp.title or "",
        "author": cp.author or "",
        "subject": cp.subject or "",
        "keywords": cp.keywords or "",
        "created": cp.created.isoformat() if cp.created else None,
        "modified": cp.modified.isoformat() if cp.modified else None,
    }

    heading_re = re.compile(r"^(?:Heading|标题)\s*([1-3])$", re.IGNORECASE)
    preamble: list[str] = []
    sections: list[dict[str, Any]] = []
    all_paragraphs: list[str] = []
    current_sec: dict[str, Any] | None = None

    for p in doc.paragraphs:
        txt = _extract_paragraph_text(p._p)
        if not txt:
            continue
        style_name = p.style.name if p.style and p.style.name else ""
        m_h = heading_re.match(style_name.strip())
        if m_h:
            lvl = int(m_h.group(1))
            current_sec = {"heading": txt, "level": lvl, "paragraphs": []}
            sections.append(current_sec)
        else:
            all_paragraphs.append(txt)
            if current_sec is not None:
                current_sec["paragraphs"].append(txt)
            else:
                preamble.append(txt)

    tables_summary: list[dict[str, Any]] = []
    for tbl in doc.tables:
        rows_data: list[list[str]] = []
        for row in tbl.rows:
            row_cells: list[str] = []
            for cell in row.cells:
                cell_lines = [t for p in cell.paragraphs if (t := _extract_paragraph_text(p._p))]
                row_cells.append("\n".join(cell_lines))
            rows_data.append(row_cells)
        tables_summary.append({
            "rows": len(tbl.rows),
            "cols": len(tbl.columns),
            "headers": rows_data[0] if rows_data else [],
            "preview_rows": rows_data[1:6],
        })

    return {
        "ok": True,
        "source": str(path),
        "metadata": metadata,
        "preamble": preamble,
        "sections": sections,
        "paragraphs": all_paragraphs,
        "tables": tables_summary,
        "stats": {
            "sections": len(sections),
            "paragraphs": len(all_paragraphs),
            "tables": len(tables_summary),
            "section_breaks": len(doc.sections),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 学术论文与专业报告 DOCX 构建、修订与视觉审计工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="由结构化 JSON 生成出版级 .docx")
    p_build.add_argument("spec", type=Path, help="论文或报告 JSON 规范文件")
    p_build.add_argument("--out", type=Path, required=True, help="输出 .docx 路径")
    p_build.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))
    p_build.add_argument("--template-docx", type=Path, help="可选：套用已有高校/期刊 .docx 模板")
    p_build.add_argument("--visual-audit", action="store_true", help="经 LibreOffice 转 PDF 逐页转图并跑灰度审计")
    p_build.add_argument(
        "--math-mode",
        choices=("omml", "mathtype-tex"),
        default=None,
        help="公式输出模式：omml（默认，Word 原生可编辑）或 mathtype-tex（\\[...\\] 供 MathType Alt+\\ 转换）",
    )

    p_ins = sub.add_parser("inspect", help="审计已有 .docx 的结构、中文字体、OMML 公式与占位符残留")
    p_ins.add_argument("target", type=Path, help="要审计的 .docx 路径")

    p_va = sub.add_parser("visual-audit", help="经 LibreOffice 将已有 .docx 渲染转图并跑灰度层次审计")
    p_va.add_argument("target", type=Path)

    p_rev = sub.add_parser("revise", help="在副本上以原生 Word 修订模式（w:del/w:ins）定向替换文本")
    p_rev.add_argument("source", type=Path)
    p_rev.add_argument("--out", type=Path, required=True)
    p_rev.add_argument("--replace", action="append", required=True, help="格式：原文本=>新文本（可重复多次）")
    p_rev.add_argument("--author", default="yf-design")

    p_cmt = sub.add_parser("comment", help="在副本上以原生 Word 审阅批注（w:comment）定向添加批注")
    p_cmt.add_argument("source", type=Path)
    p_cmt.add_argument("--out", type=Path, required=True)
    p_cmt.add_argument("--comment", action="append", required=True, help="格式：目标文本=>批注内容（可重复多次）")
    p_cmt.add_argument("--author", default="yf-design")

    p_tpl = sub.add_parser("inspect-template", help="探测高校/期刊 .docx 母版的页面尺寸、页边距、中英文样式映射与字体")
    p_tpl.add_argument("target", type=Path, help="要探测的 .docx 母版路径")

    p_ext = sub.add_parser("extract", help="反向抽取 .docx 的核心属性、标题大纲、含公式正文与表格摘要")
    p_ext.add_argument("target", type=Path, help="要抽取的 .docx 路径")
    p_ext.add_argument("--out", type=Path, help="可选：将抽取结果 JSON 写入文件")

    p_diff = sub.add_parser("diff", help="Compare two .docx files and write native OOXML tracked changes on a copy")
    p_diff.add_argument("old_docx", type=Path)
    p_diff.add_argument("new_docx", type=Path)
    p_diff.add_argument("--out", type=Path, required=True)
    p_diff.add_argument("--author", default="Author")
    p_diff.add_argument("--report", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.cmd == "diff":
        from _revision_diff import diff_docx_files

        res = diff_docx_files(
            args.old_docx,
            args.new_docx,
            args.out,
            author=args.author,
            report_json=args.report,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "build":
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = build_docx(
            spec, args.out,
            palette_name=args.palette,
            base_dir=args.spec.parent,
            template_docx=args.template_docx,
            visual_audit=args.visual_audit,
            math_mode=args.math_mode,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "inspect":
        res = inspect_docx(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "visual-audit":
        res = visual_audit_docx(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "revise":
        repls: dict[str, str] = {}
        for item in args.replace:
            if "=>" not in item:
                parser.error("--replace 须采用 '原文本=>新文本' 格式")
            k, v = item.split("=>", 1)
            repls[k] = v
        res = patch_docx_with_revision(args.source, args.out, repls, author=args.author)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "comment":
        pairs: list[tuple[str, str]] = []
        for item in args.comment:
            if "=>" not in item:
                parser.error("--comment 须采用 '目标文本=>批注内容' 格式")
            k, v = item.split("=>", 1)
            pairs.append((k, v))
        res = add_docx_comments(args.source, args.out, pairs, author=args.author)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "inspect-template":
        res = inspect_template_docx(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "extract":
        res = extract_docx(args.target)
        out_json = json.dumps(res, ensure_ascii=False, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(out_json, encoding="utf-8")
        print(out_json)
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
