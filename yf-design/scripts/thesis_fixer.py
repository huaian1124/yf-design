"""yf-design v4.4.0 存量 Word 论文一键无损自动修复闭环、原位审阅批注与离线双模式对比报告。"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import html
import json
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import build_poster_palette, build_semantic_tokens, resolve_theme

_LAZY_EXPORTS: tuple[str, ...] = (
    "docx_builder",
    "thesis_audit",
    "thesis_presets",
    "_cjk_typography",
)


def __getattr__(name: str) -> Any:
    """PEP 562 lazy re-export for heavy sibling modules."""
    if name in _LAZY_EXPORTS:
        import importlib
        mod = importlib.import_module(name)
        globals()[name] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"

_A4_WIDTH_CM = 21.0
_A4_HEIGHT_CM = 29.7
_EMU_PER_CM = 360000.0

_HEADING_STYLE_RE = re.compile(r"^(?:Heading|标题)\s*[123]\b", re.IGNORECASE)
_HEADING_TEXT_RE = re.compile(
    r"^\s*(?:第\s*(?:\d+|[一二三四五六七八九十百]+)\s*章(?:\s+|$)|Chapter\s+\d+(?:\s+|$)|\d+(?:\.\d+){1,2}\s+\S)",
    re.IGNORECASE,
)

# 100% 确定无学术语义损伤的机械双写前缀与重复章号清理规则
_SAFE_TEXT_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("dup-fig-prefix-ru", re.compile(r"如图\s*图\s*(\d+)"), r"如图 \1"),
    ("dup-tab-prefix-ru", re.compile(r"如表\s*表\s*(\d+)"), r"如表 \1"),
    ("dup-fig-prefix-sp", re.compile(r"图\s+图\s*(\d+)"), r"图 \1"),
    ("dup-tab-prefix-sp", re.compile(r"表\s+表\s*(\d+)"), r"表 \1"),
    ("dup-fig-prefix-tight", re.compile(r"图\s*图\s*(\d+)"), r"图 \1"),
    ("dup-tab-prefix-tight", re.compile(r"表\s*表\s*(\d+)"), r"表 \1"),
    ("dup-eq-prefix", re.compile(r"式\s*式\s*(\(?\d+)"), r"式 \1"),
    ("dup-chap-arabic", re.compile(r"第\s*(\d+)\s*章\s+\1\s+"), r"第 \1 章 "),
    ("dup-chap-cn", re.compile(r"第([一二三四五六七八九十]+)章\s+第\1章"), r"第\1章"),
    ("dup-sec-arabic", re.compile(r"^(\s*\d+(?:\.\d+)+)\s+\1(?=\s|$|[^\d.])"), r"\1"),
)

_LOC_PARA_RE = re.compile(r"第\s*(\d+)\s*段")
_LOC_TABLE_RE = re.compile(r"表格\s*(\d+)\s*第\s*(\d+)\s*行")

# ---------------------------------------------------------------------------
# v5.38.0 裸露 LaTeX 源码原位自愈为 Word 原生 Cambria Math OMML 矢量公式
# ---------------------------------------------------------------------------
_BLOCK_DOLLAR_EQ_RE = re.compile(
    r"^\s*\$\$(.+?)\$\$\s*(?:([（(]\s*\d+(?:[-.]\d+)*\s*[）)]))?\s*$",
    re.DOTALL,
)
_BLOCK_ENV_EQ_RE = re.compile(
    r"^\s*(\\begin\{(align|aligned|gather|gathered|cases|matrix|pmatrix|bmatrix|equation)\*?\}"
    r".*?"
    r"\\end\{\2\*?\})\s*(?:([（(]\s*\d+(?:[-.]\d+)*\s*[）)]))?\s*$",
    re.DOTALL,
)
_TRAILING_EQ_NUM_RE = re.compile(r"\s*([（(]\s*\d+(?:[-.]\d+)*\s*[）)])\s*$")
_INLINE_MATH_CANDIDATE_RE = re.compile(
    r"\$\$([^$]+?)\$\$|\$(?!\s)([^$\n]+?)(?<!\s)\$"
)
_INLINE_LATEX_INDICATOR_RE = re.compile(r"\\[A-Za-z]+|[\^_]")
_CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_PROSE_PUNCT_RE = re.compile(r"[。；！？”“]")
_OMML_STRUCT_TAGS = (
    "f", "rad", "nary", "m", "sSup", "sSub", "sSubSup",
    "d", "acc", "limLow", "limUpp", "eqArr", "bar", "func",
)


def _is_valid_inline_latex(expr: str) -> bool:
    """判断 $...$ 内部文本是否为合法行内 LaTeX 公式（严防误伤货币金额如 $5 - $10、$1,200）。"""
    cand = (expr or "").strip()
    if not cand:
        return False
    # 必须包含反斜杠宏（如 \alpha, \frac）或上下标符号（^ / _）
    return bool(_INLINE_LATEX_INDICATOR_RE.search(cand))


def _is_mathtype_toggle_span(text: str, start: int, end: int) -> bool:
    """判断给定字符区间是否位于合法 MathType Toggle TeX \\[ ... \\] 内部。"""
    import thesis_audit

    for m in thesis_audit._MATHTYPE_TOGGLE_TEX_RE.finditer(text):
        if m.start() <= start and end <= m.end():
            return True
    return False


def _convert_latex_to_omml_strict(expr: str) -> Any | None:
    """调用 docx_builder._latex_to_omml_element 生成 OMML；失败或退化为纯文本时返回 None 以保留原文。"""
    import docx_builder

    clean_expr = docx_builder._normalize_latex_for_omml(expr)
    if not clean_expr:
        return None
    try:
        omath = docx_builder._latex_to_omml_element(clean_expr)
    except Exception:
        return None
    if omath is None:
        return None

    # 防护：docx_builder 在 Pandoc 失败时会退化为纯文本 <m:oMath><m:r><m:t>clean_expr</m:t></m:r></m:oMath>
    # 若存在未转换的反斜杠命令且无任何 OMML 结构子节点，则视为转换失败并保留原文
    has_struct = any(omath.find(f".//{{{_M_NS}}}{tag}") is not None for tag in _OMML_STRUCT_TAGS)
    if not has_struct and re.search(r"\\[A-Za-z]+", clean_expr):
        raw_t = "".join(t.text for t in omath.findall(f".//{{{_M_NS}}}t") if t.text).strip()
        if raw_t == clean_expr.strip():
            return None
    return omath


def _make_text_run_el(text: str, template_rpr: Any | None = None) -> Any:
    """构造带可选模板 <w:rPr> 的纯文本 <w:r> 节点。"""
    import copy
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    r_el = OxmlElement("w:r")
    if template_rpr is not None:
        r_el.append(copy.deepcopy(template_rpr))
    t_el = OxmlElement("w:t")
    if text.startswith(" ") or text.endswith(" ") or "  " in text:
        t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t_el.text = text
    r_el.append(t_el)
    return r_el


def _replace_paragraph_with_block_omml(
    doc: Any,
    p: Any,
    omath: Any,
    eq_num: str | None = None,
    *,
    in_table: bool = False,
) -> None:
    """将裸露块级公式原位替换为出版级居中 OMML（正文流带编号时升级为对称三列居中公式表 [1272, 6528, 1272]）。"""
    import copy
    import docx_builder
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from lxml import etree

    omath_para = etree.Element(f"{{{_M_NS}}}oMathPara", nsmap={"m": _M_NS, "w": _W_NS})
    omath_para_pr = etree.SubElement(omath_para, f"{{{_M_NS}}}oMathParaPr")
    m_jc = etree.SubElement(omath_para_pr, f"{{{_M_NS}}}jc")
    m_jc.set(f"{{{_M_NS}}}val", "center")
    omath_para.append(omath)

    # 正文流中带编号块级公式升级为对称无边框三列表 [1272, 6528, 1272]（真居中公式 + 右对齐编号）
    if (not in_table) and eq_num and p._p.getparent() is not None:
        tbl = doc.add_table(rows=1, cols=3)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        docx_builder._set_table_fixed_widths(tbl, [1272, 6528, 1272])
        c_left, c_eq, c_num = tbl.cell(0, 0), tbl.cell(0, 1), tbl.cell(0, 2)
        for c in (c_left, c_eq, c_num):
            docx_builder._set_cell_borders(c)
            docx_builder._set_cell_valign(c, "center")
        docx_builder._set_cell_margins(c_left, top=110, bottom=110, left=0, right=20)
        docx_builder._set_cell_margins(c_eq, top=110, bottom=110, left=40, right=40)
        docx_builder._set_cell_margins(c_num, top=110, bottom=110, left=20, right=0)

        for cp in (c_left.paragraphs[0], c_eq.paragraphs[0], c_num.paragraphs[0]):
            cp.paragraph_format.space_before = Pt(0)
            cp.paragraph_format.space_after = Pt(0)
            cp.paragraph_format.first_line_indent = Pt(0)
        c_eq.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        c_eq.paragraphs[0]._p.append(omath_para)

        p_num = c_num.paragraphs[0]
        p_num.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        num_s = eq_num.strip()
        r_num = p_num.add_run(num_s if num_s.startswith("(") else f"({num_s})")
        r_num.font.size = Pt(10.5)
        docx_builder._bind_east_asia_font(r_num, "Times New Roman", "SimSun")

        # 将新建三列表移动到原段落精确位置并移除原裸源码段落
        p._p.addprevious(tbl._tbl)
        p._p.getparent().remove(p._p)
        return

    p_el = p._p
    first_rpr = None
    for r in p_el.findall(qn("w:r")):
        rpr = r.find(qn("w:rPr"))
        if rpr is not None:
            first_rpr = copy.deepcopy(rpr)
            break

    for child in list(p_el):
        if child.tag != qn("w:pPr"):
            p_el.remove(child)

    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    if eq_num:
        p_el.append(omath)
        p_el.append(_make_text_run_el(f"    {eq_num.strip()}", first_rpr))
    else:
        p_el.append(omath_para)


def _heal_inline_math_in_paragraph(p: Any) -> int:
    """原位将段落中合法行内 $...$（及嵌套 $$...$$）LaTeX 替换为原生 <m:oMath>，跳过货币与 \\[...\\]。"""
    import copy
    import thesis_audit
    from docx.oxml.ns import qn

    full_text = p.text or ""
    if "$" not in full_text:
        return 0

    toggle_spans = [(m.start(), m.end()) for m in thesis_audit._MATHTYPE_TOGGLE_TEX_RE.finditer(full_text)]

    def _in_toggle(s: int, e: int) -> bool:
        return any(ts <= s and e <= te for ts, te in toggle_spans)

    def _split_text_to_nodes(segment: str, rpr_tpl: Any | None, base_offset: int) -> tuple[list[Any], int]:
        nodes: list[Any] = []
        cursor = 0
        converted = 0
        for m in _INLINE_MATH_CANDIDATE_RE.finditer(segment):
            ms, me = m.start(), m.end()
            if _in_toggle(base_offset + ms, base_offset + me):
                continue
            is_display_delim = m.group(1) is not None
            expr = m.group(1) if is_display_delim else m.group(2)
            if not expr:
                continue
            # 单 $ 严格要求包含 LaTeX 宏或上下标，杜绝误伤货币金额
            if not is_display_delim and not _is_valid_inline_latex(expr):
                continue
            omath = _convert_latex_to_omml_strict(expr)
            if omath is None:
                continue
            if ms > cursor:
                nodes.append(_make_text_run_el(segment[cursor:ms], rpr_tpl))
            nodes.append(omath)
            cursor = me
            converted += 1
        if converted == 0:
            return [], 0
        if cursor < len(segment):
            nodes.append(_make_text_run_el(segment[cursor:], rpr_tpl))
        return nodes, converted

    p_el = p._p
    total_converted = 0
    offset = 0
    # 第 1 轮：逐 Run 就地拆分（最大限度保留加粗/斜体/字体属性）
    for r_el in list(p_el.findall(qn("w:r"))):
        t_els = r_el.findall(qn("w:t"))
        r_text = "".join(t.text for t in t_els if t.text)
        if not r_text:
            continue
        if "$" in r_text and not _run_has_media_or_math(r_el):
            rpr = r_el.find(qn("w:rPr"))
            new_nodes, cnt = _split_text_to_nodes(r_text, rpr, offset)
            if cnt > 0:
                idx = list(p_el).index(r_el)
                p_el.remove(r_el)
                for off_i, node in enumerate(new_nodes):
                    p_el.insert(idx + off_i, node)
                total_converted += cnt
        offset += len(r_text)

    if total_converted > 0:
        return total_converted

    # 第 2 轮：若 $...$ 跨 Run 边界切分，合并纯文本后原位替换（保留首个 Run 字体属性）
    joined_runs = list(p_el.findall(qn("w:r")))
    if len(joined_runs) >= 2 and not _paragraph_has_complex_xml(p_el):
        joined_text = "".join(
            "".join(t.text for t in r.findall(qn("w:t")) if t.text) for r in joined_runs
        )
        if "$" in joined_text:
            first_rpr = None
            for r in joined_runs:
                rpr = r.find(qn("w:rPr"))
                if rpr is not None:
                    first_rpr = copy.deepcopy(rpr)
                    break
            new_nodes, cnt = _split_text_to_nodes(joined_text, first_rpr, 0)
            if cnt > 0:
                for child in list(p_el):
                    if child.tag != qn("w:pPr"):
                        p_el.remove(child)
                for node in new_nodes:
                    p_el.append(node)
                return cnt

    return 0


def _heal_raw_latex_equations(doc: Any) -> int:
    """扫描并原位自愈文档中的裸露 LaTeX 块级与行内公式，返回成功转换的公式总数。"""
    import docx_builder
    import thesis_audit

    if not docx_builder._find_pandoc_exe():
        return 0

    fixed_count = 0
    for p, in_table in list(_iter_all_paragraphs(doc)):
        style_name = (p.style.name or "") if p.style is not None else ""
        if thesis_audit._is_code_style_name(style_name):
            continue
        if _paragraph_has_complex_xml(p._p):
            continue

        raw_text = p.text or ""
        stripped = raw_text.strip()
        if not stripped:
            continue

        # 跳过纯 MathType Toggle TeX \[...\] 段落
        scrubbed_toggle = thesis_audit._MATHTYPE_TOGGLE_TEX_RE.sub("", stripped).strip()
        if not scrubbed_toggle:
            continue

        # 1) 整段 $$...$$（可选尾随编号）
        m_blk = _BLOCK_DOLLAR_EQ_RE.match(stripped)
        if m_blk:
            expr = m_blk.group(1).strip()
            eq_num = m_blk.group(2)
            omath = _convert_latex_to_omml_strict(expr)
            if omath is not None:
                _replace_paragraph_with_block_omml(doc, p, omath, eq_num=eq_num, in_table=in_table)
                fixed_count += 1
                continue

        # 2) 整段 \begin{aligned|cases|...}...\end{...}（可选尾随编号）
        m_env = _BLOCK_ENV_EQ_RE.match(stripped)
        if m_env:
            expr = m_env.group(1).strip()
            eq_num = m_env.group(3)
            omath = _convert_latex_to_omml_strict(expr)
            if omath is not None:
                _replace_paragraph_with_block_omml(doc, p, omath, eq_num=eq_num, in_table=in_table)
                fixed_count += 1
                continue

        # 3) 整段无 $$ 的裸露 LaTeX 数学公式（如 \frac{a}{b}=c 或 \sum_{i=1}^n x_i）
        if (
            "$" not in stripped
            and not _PROSE_PUNCT_RE.search(scrubbed_toggle)
            and len(_CJK_CHAR_RE.findall(scrubbed_toggle)) <= 2
            and thesis_audit._RAW_LATEX_MATH_LEAK_RE.search(scrubbed_toggle)
            and scrubbed_toggle == stripped
        ):
            eq_num = None
            body_expr = stripped
            m_num = _TRAILING_EQ_NUM_RE.search(stripped)
            if m_num:
                eq_num = m_num.group(1)
                body_expr = stripped[: m_num.start()].strip()
            omath = _convert_latex_to_omml_strict(body_expr)
            if omath is not None:
                _replace_paragraph_with_block_omml(doc, p, omath, eq_num=eq_num, in_table=in_table)
                fixed_count += 1
                continue

        # 4) 行内 $...$（及嵌套 $$...$$）LaTeX 公式自愈
        inline_hits = _heal_inline_math_in_paragraph(p)
        if inline_hits > 0:
            fixed_count += inline_hits

    return fixed_count


def _bind_rfonts(rPr: Any, ascii_font: str, east_asia_font: str, *, force_ascii: bool = False) -> bool:
    """在指定 w:rPr 节点上补全 w:ascii、w:hAnsi、w:eastAsia 与 w:cs 字体绑定，返回是否发生变更。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rfonts = rPr.find(qn("w:rFonts"))
    changed = False
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        # 遵循 OOXML 顺序：w:rStyle 之后、其余属性之前
        rstyle = rPr.find(qn("w:rStyle"))
        if rstyle is not None:
            insert_pos = list(rPr).index(rstyle) + 1
            rPr.insert(insert_pos, rfonts)
        else:
            rPr.insert(0, rfonts)
        changed = True

    ea_key = qn("w:eastAsia")
    if (rfonts.get(ea_key) or "").strip() != east_asia_font:
        rfonts.set(ea_key, east_asia_font)
        changed = True

    for attr_name in ("w:ascii", "w:hAnsi", "w:cs"):
        key = qn(attr_name)
        cur = (rfonts.get(key) or "").strip()
        if force_ascii:
            if cur != ascii_font:
                rfonts.set(key, ascii_font)
                changed = True
        elif not cur:
            rfonts.set(key, ascii_font)
            changed = True

    return changed


def _ensure_rpr(parent: Any) -> Any:
    """确保 <w:r> 或样式节点下存在 <w:rPr> 子节点。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rpr = parent.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        parent.insert(0, rpr)
    return rpr


def _is_heading_paragraph(paragraph: Any) -> bool:
    """判断段落是否为 1–3 级章节标题（基于样式名或独立章节号短行特征）。"""
    style_name = (paragraph.style.name or "") if paragraph.style is not None else ""
    if _HEADING_STYLE_RE.match(style_name):
        return True
    txt = (paragraph.text or "").strip()
    if not txt or len(txt) > 60:
        return False
    if txt.endswith(("。", ".", "；", ";")):
        return False
    return bool(_HEADING_TEXT_RE.match(txt))


def _iter_tables_recursive(container: Any):
    """递归遍历文档及单元格内的全部表格。"""
    for tbl in getattr(container, "tables", []):
        yield tbl
        seen_tcs: set[Any] = set()
        for row in tbl.rows:
            for cell in row.cells:
                tc = cell._tc
                if tc in seen_tcs:
                    continue
                seen_tcs.add(tc)
                yield from _iter_tables_recursive(cell)


def _iter_all_paragraphs(doc: Any):
    """遍历正文与全部表格单元格内的段落（对合并单元格按底层 w:tc 去重），产出 (paragraph, in_table)。"""
    for p in doc.paragraphs:
        yield p, False
    for tbl in _iter_tables_recursive(doc):
        seen_tcs: set[Any] = set()
        for row in tbl.rows:
            for cell in row.cells:
                tc = cell._tc
                if tc in seen_tcs:
                    continue
                seen_tcs.add(tc)
                for p in cell.paragraphs:
                    yield p, True


def _paragraph_has_complex_xml(p_el: Any) -> bool:
    """检查段落是否包含公式、插图、超链接、域代码或既有批注标记。"""
    for tag in (
        f".//{{{_M_NS}}}oMath",
        f".//{{{_W_NS}}}drawing",
        f".//{{{_W_NS}}}pict",
        f".//{{{_W_NS}}}hyperlink",
        f".//{{{_W_NS}}}fldChar",
        f".//{{{_W_NS}}}instrText",
        f".//{{{_W_NS}}}commentRangeStart",
        f".//{{{_W_NS}}}commentRangeEnd",
    ):
        if p_el.find(tag) is not None:
            return True
    return False


def _run_has_media_or_math(r_el: Any) -> bool:
    """检查单个 Run 是否包含图片、公式或分页/换行控制符。"""
    for tag in (
        f".//{{{_M_NS}}}oMath",
        f".//{{{_W_NS}}}drawing",
        f".//{{{_W_NS}}}pict",
        f".//{{{_W_NS}}}br",
        f".//{{{_W_NS}}}fldChar",
    ):
        if r_el.find(tag) is not None:
            return True
    return False


def _apply_safe_text_rules(text: str) -> tuple[str, int]:
    """按顺序执行安全机械双写前缀清理规则，返回 (新文本, 命中次数)。"""
    cur = text
    hits = 0
    for _name, pat, repl in _SAFE_TEXT_RULES:
        new_txt, n = pat.subn(repl, cur)
        if n > 0 and new_txt != cur:
            cur = new_txt
            hits += n
    return cur, hits


def _is_pure_empty_paragraph(p_el: Any) -> bool:
    """判断 <w:p> 是否为既无有效文本、又无插图/公式/分页符/节属性/批注的纯空白段落。"""
    texts = [t.text for t in p_el.findall(f".//{{{_W_NS}}}t") if t.text]
    if "".join(texts).strip():
        return False
    for tag in (
        f".//{{{_W_NS}}}drawing",
        f".//{{{_W_NS}}}pict",
        f".//{{{_M_NS}}}oMath",
        f".//{{{_W_NS}}}br",
        f".//{{{_W_NS}}}sectPr",
        f".//{{{_W_NS}}}commentRangeStart",
        f".//{{{_W_NS}}}commentRangeEnd",
        f".//{{{_W_NS}}}fldChar",
        f".//{{{_W_NS}}}instrText",
    ):
        if p_el.find(tag) is not None:
            return False
    return True


def _extract_anchor_snippet(text: str, preferred_token: str | None = None, max_len: int = 26) -> str:
    """从段落纯文本中截取适合挂载 w:comment 的短锚点，保证为原段落的精确子串。"""
    if not text or not text.strip():
        return ""
    if preferred_token and preferred_token in text:
        pos = text.find(preferred_token)
        start = max(0, pos - 4)
        end = min(len(text), pos + len(preferred_token) + 6)
        snippet = text[start:end].strip()
        if snippet and snippet in text:
            return snippet
        return preferred_token
    stripped = text.strip()
    if len(stripped) <= max_len:
        return stripped
    return stripped[:max_len].strip() or stripped[:max_len]


def _extract_token_from_finding(finding: dict[str, Any]) -> str | None:
    """根据审查问题类型与证据文本提取最精准的短锚点关键字。"""
    code = str(finding.get("code") or "")
    ev = str(finding.get("evidence") or "")

    if code == "placeholder-leak":
        for pat in (
            r"\b(?:TODO|FIXME|TBD|DEMO)\b",
            r"\bLorem\s+ipsum\b",
            r"\bAuthor\b",
        ):
            m = re.search(pat, ev, re.IGNORECASE)
            if m:
                return m.group(0)
        if "|" in ev:
            return "|"

    if code == "raw-markup-leak":
        for pat in (
            r"\\ref\{[^}]*\}",
            r"\\eqref\{[^}]*\}",
            r"\\cite\{[^}]*\}",
            r"\\mathcal\b",
            r"\\frac\{",
            r"\\begin\{",
            r"\[@[A-Za-z0-9_:\-]+\]",
            r"@(?:fig|tab|eq):[A-Za-z0-9_\-]+",
            r"\[\?\]",
            r'TITLE="',
        ):
            m = re.search(pat, ev)
            if m:
                return m.group(0)

    if code in ("dangling-xref", "uncited-figure", "uncited-table"):
        m = re.search(r"「((?:图|表)\s*\d+(?:[-.]\d+)?)」", ev)
        if m:
            return m.group(1)

    if code in ("dangling-citation", "uncited-reference", "bib-format-issue"):
        m = re.search(r"(\[\d+\])", ev)
        if m:
            return m.group(1)

    return None


def _fit_table_to_content_width(tbl_el: Any, max_twips: int) -> bool:
    """按目标净版心宽（twips）等比收敛超宽表格的 tblW / tblGrid / tcW，杜绝表格冲破右边距。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    if max_twips <= 0:
        return False
    tbl_pr = tbl_el.find(qn("w:tblPr"))
    if tbl_pr is None:
        tbl_pr = OxmlElement("w:tblPr")
        tbl_el.insert(0, tbl_pr)

    tbl_grid = tbl_el.find(qn("w:tblGrid"))
    grid_cols = tbl_grid.findall(qn("w:gridCol")) if tbl_grid is not None else []
    col_widths: list[int] = []
    for gc in grid_cols:
        raw_w = gc.get(qn("w:w"))
        col_widths.append(int(raw_w) if raw_w and raw_w.isdigit() else 0)

    # 若无 tblGrid 或列宽为 0，则从首行单元格推算总列数与宽度
    trs = tbl_el.findall(qn("w:tr"))
    if not trs:
        return False
    if not col_widths or sum(col_widths) <= 0:
        inferred: list[int] = []
        for tc in trs[0].findall(qn("w:tc")):
            tc_pr = tc.find(qn("w:tcPr"))
            gs_el = tc_pr.find(qn("w:gridSpan")) if tc_pr is not None else None
            span = int(gs_el.get(qn("w:val")) or "1") if gs_el is not None else 1
            tcw_el = tc_pr.find(qn("w:tcW")) if tc_pr is not None else None
            w_val = int(tcw_el.get(qn("w:w"))) if (tcw_el is not None and (tcw_el.get(qn("w:w")) or "").isdigit() and tcw_el.get(qn("w:type")) in (None, "", "dxa")) else 0
            per = max(800, w_val // max(1, span)) if w_val > 0 else 2000
            inferred.extend([per] * max(1, span))
        col_widths = inferred

    tbl_w_el = tbl_pr.find(qn("w:tblW"))
    cur_tbl_w = 0
    if tbl_w_el is not None and tbl_w_el.get(qn("w:type")) in (None, "", "dxa") and (tbl_w_el.get(qn("w:w")) or "").isdigit():
        cur_tbl_w = int(tbl_w_el.get(qn("w:w")))

    total_grid_w = sum(col_widths)
    effective_w = max(total_grid_w, cur_tbl_w)
    if effective_w <= max_twips and total_grid_w > 0:
        return False

    n_cols = max(1, len(col_widths))
    base_sum = total_grid_w if total_grid_w > 0 else max_twips
    scale = max_twips / float(base_sum)
    min_col = min(560, max(240, max_twips // (n_cols * 2)))
    new_cols = [max(min_col, int(round(w * scale))) for w in col_widths]
    # 精确配平总和等于 max_twips，防止累计舍入微幅溢出
    diff = max_twips - sum(new_cols)
    if diff != 0 and new_cols:
        widest_idx = max(range(len(new_cols)), key=lambda idx: new_cols[idx])
        new_cols[widest_idx] = max(min_col, new_cols[widest_idx] + diff)

    # 写入 w:tblW（dxa）与 w:tblLayout（fixed）确保 Word 与 LibreOffice 严格锁定净版心宽
    if tbl_w_el is None:
        tbl_w_el = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w_el)
    tbl_w_el.set(qn("w:w"), str(sum(new_cols)))
    tbl_w_el.set(qn("w:type"), "dxa")

    tbl_layout = tbl_pr.find(qn("w:tblLayout"))
    if tbl_layout is None:
        tbl_layout = OxmlElement("w:tblLayout")
        tbl_pr.append(tbl_layout)
    tbl_layout.set(qn("w:type"), "fixed")

    if tbl_grid is None:
        tbl_grid = OxmlElement("w:tblGrid")
        tbl_el.insert(1, tbl_grid)
    for old_gc in list(tbl_grid.findall(qn("w:gridCol"))):
        tbl_grid.remove(old_gc)
    for w_new in new_cols:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_new))
        tbl_grid.append(gc)

    for tr in trs:
        col_cursor = 0
        for tc in tr.findall(qn("w:tc")):
            tc_pr = tc.find(qn("w:tcPr"))
            if tc_pr is None:
                tc_pr = OxmlElement("w:tcPr")
                tc.insert(0, tc_pr)
            gs_el = tc_pr.find(qn("w:gridSpan"))
            span = max(1, int(gs_el.get(qn("w:val")) or "1")) if gs_el is not None else 1
            seg = new_cols[col_cursor: col_cursor + span]
            cell_w = sum(seg) if seg else new_cols[-1]
            col_cursor += span
            tcw_el = tc_pr.find(qn("w:tcW"))
            if tcw_el is None:
                tcw_el = OxmlElement("w:tcW")
                tc_pr.insert(0, tcw_el)
            tcw_el.set(qn("w:w"), str(cell_w))
            tcw_el.set(qn("w:type"), "dxa")
    return True


def _build_manual_comment_plan(
    docx_path: Path,
    mid_report: dict[str, Any],
) -> list[dict[str, str]]:
    """根据中检报告中不可机修的 error/warn 问题，为每条规划精准 DOCX 批注锚点与审阅意见。"""
    import zipfile
    from lxml import etree

    with zipfile.ZipFile(docx_path, "r") as zf:
        doc_root = etree.fromstring(zf.read("word/document.xml"))

    all_xml_p = doc_root.findall(f".//{{{_W_NS}}}p")
    all_xml_texts: list[str] = [
        "".join(t.text for t in p.findall(f".//{{{_W_NS}}}t") if t.text) for p in all_xml_p
    ]

    body_el = doc_root.find(f"{{{_W_NS}}}body")
    body_p = body_el.findall(f"./{{{_W_NS}}}p") if body_el is not None else []
    body_texts: list[str] = [
        "".join(t.text for t in p.findall(f".//{{{_W_NS}}}t") if t.text) for p in body_p
    ]

    fallback_anchor = ""
    for txt in body_texts:
        if txt.strip():
            fallback_anchor = _extract_anchor_snippet(txt, max_len=20)
            if fallback_anchor:
                break
    if not fallback_anchor:
        for txt in all_xml_texts:
            if txt.strip():
                fallback_anchor = _extract_anchor_snippet(txt, max_len=20)
                if fallback_anchor:
                    break

    if not fallback_anchor:
        return []

    plan: list[dict[str, str]] = []
    for f in mid_report.get("findings") or []:
        sev = str(f.get("severity") or "info").lower()
        code = str(f.get("code") or "")
        # 凡 error/warn 或学位论文必需结构缺失项均纳入 Word 原生审阅批注，与对比表人工待办口径严格一致
        if sev not in ("error", "warn") and code != "missing-thesis-section":
            continue

        rule = str(f.get("rule") or "")
        loc = str(f.get("location") or "")
        ev = str(f.get("evidence") or "").strip().rstrip("。.")
        fix = str(f.get("fix") or "").strip()
        pref_tok = _extract_token_from_finding(f)

        anchor = ""
        used_fallback = False

        if code == "low-dpi-image":
            m_p = _LOC_PARA_RE.search(loc)
            if m_p:
                idx0 = int(m_p.group(1)) - 1
                # 先看图片所在段落本身文本，再看紧邻后两段（通常是图注）及前一段
                candidate_indices = [idx0, idx0 + 1, idx0 + 2, idx0 - 1]
                for ci in candidate_indices:
                    if 0 <= ci < len(all_xml_texts) and all_xml_texts[ci].strip():
                        anchor = _extract_anchor_snippet(all_xml_texts[ci], max_len=26)
                        if anchor:
                            break
        else:
            m_p = _LOC_PARA_RE.search(loc)
            if m_p:
                idx0 = int(m_p.group(1)) - 1
                if 0 <= idx0 < len(body_texts) and body_texts[idx0].strip():
                    anchor = _extract_anchor_snippet(body_texts[idx0], preferred_token=pref_tok, max_len=26)
            elif _LOC_TABLE_RE.search(loc) and pref_tok:
                for txt in all_xml_texts:
                    if pref_tok in txt:
                        anchor = _extract_anchor_snippet(txt, preferred_token=pref_tok, max_len=26)
                        if anchor:
                            break

        if not anchor and pref_tok:
            for txt in all_xml_texts:
                if pref_tok in txt:
                    anchor = _extract_anchor_snippet(txt, preferred_token=pref_tok, max_len=26)
                    if anchor:
                        break

        if not anchor:
            anchor = fallback_anchor
            used_fallback = True

        loc_hint = f"（定位：{loc}）" if used_fallback and loc else ""
        comment_text = f"[{rule}][{sev.upper()}][{code}]{loc_hint} {ev}。建议：{fix}"
        plan.append(
            {
                "rule": rule,
                "code": code,
                "severity": sev,
                "location": loc,
                "anchor": anchor,
                "anchor_truncated": "1" if len(anchor) >= 24 else "",
                "comment": comment_text,
            }
        )

    # 合并相同或存在子串包含重叠的锚点批注，避免跨 commentRangeStart 失配截断与 Word 侧边栏重复气泡堆叠
    merged: list[dict[str, Any]] = []
    for item in plan:
        anc = item["anchor"]
        target_group: dict[str, Any] | None = None
        for grp in merged:
            g_anc = grp["anchor"]
            if anc == g_anc or anc in g_anc or g_anc in anc:
                target_group = grp
                break
        if target_group is None:
            merged.append(
                {
                    "rule": item["rule"],
                    "code": item["code"],
                    "codes": [item["code"]],
                    "severity": item["severity"],
                    "location": item["location"],
                    "anchor": anc,
                    "anchor_truncated": item["anchor_truncated"],
                    "comments": [item["comment"]],
                    "comment": item["comment"],
                    "covered_count": 1,
                }
            )
        else:
            # 选用较短公共/被包含锚点确保 Word 段落稳定命中
            if len(anc) < len(target_group["anchor"]):
                target_group["anchor"] = anc
                target_group["anchor_truncated"] = item["anchor_truncated"]
            if item["code"] not in target_group["codes"]:
                target_group["codes"].append(item["code"])
            target_group["comments"].append(item["comment"])
            target_group["covered_count"] += 1
            numbered = [f"({i + 1}) {c}" for i, c in enumerate(target_group["comments"])]
            target_group["comment"] = f"本处汇总 {len(numbered)} 项人工待办：" + "；".join(numbered)
    return merged


def _summarize_audit(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "score": int(report.get("score", 0)),
        "grade": str(report.get("grade", "D")),
        "passed": bool(report.get("ok", False)),
        "counts": {
            "error": int(report.get("error_count", 0)),
            "warn": int(report.get("warning_count", 0)),
            "info": int(report.get("info_count", 0)),
        },
    }


def _diff_findings(
    before_findings: list[dict[str, Any]],
    after_findings: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """对比修复前后审查发现，返回 (已清零问题列表, 仍待人工处理问题列表)。"""
    after_counter: Counter[tuple[str, str, str, str]] = Counter(
        (
            str(f.get("rule") or ""),
            str(f.get("code") or ""),
            str(f.get("severity") or ""),
            str(f.get("evidence") or ""),
        )
        for f in after_findings
    )
    fixed: list[dict[str, Any]] = []
    for f in before_findings:
        key = (
            str(f.get("rule") or ""),
            str(f.get("code") or ""),
            str(f.get("severity") or ""),
            str(f.get("evidence") or ""),
        )
        if after_counter[key] > 0:
            after_counter[key] -= 1
        else:
            fixed.append(f)
    return fixed, list(after_findings)


def fix_docx(
    src_docx: Path,
    out_docx: Path,
    *,
    preset: str = "cn-thesis",
    annotate_manual: bool = True,
    fix_math: bool = True,
    fix_cjk: bool = False,
    html_out: Path | None = None,
    json_out: Path | None = None,
    palette_name: str = "warm-editorial",
    author: str = "yf-design-fixer",
) -> dict[str, Any]:
    """对存量 Word (.docx) 论文执行 7 步无损自动修复闭环、挂载原位审阅批注并输出前后对比报告。"""
    import shutil
    import tempfile
    import docx
    import docx_builder
    import thesis_audit
    import thesis_presets
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm

    # 第 1 步：安全校验 & 修复前基准审查
    src_path = Path(src_docx)
    out_path = Path(out_docx)
    if not src_path.is_file():
        raise FileNotFoundError(f"源 DOCX 文件不存在：{src_path}")
    if src_path.suffix.lower() != ".docx":
        raise ValueError(f"仅支持 .docx 文件，收到：{src_path.suffix}")
    if src_path.resolve() == out_path.resolve():
        raise ValueError("输出路径不能与源文件相同，严禁覆盖原文件。")

    preset_cfg = thesis_presets.get_thesis_preset(preset)
    norm_preset = str(preset_cfg["name"])
    before_report = thesis_audit.audit_docx(src_path, preset=norm_preset)

    doc = docx.Document(str(src_path))
    actions_applied: list[dict[str, Any]] = []

    # 第 2 步：页面尺寸与页边距校准（无损）
    geom_fixed = 0
    margin_fixed = 0
    exp_m = preset_cfg["margins_cm"]
    for sec in doc.sections:
        cur_w_cm = (sec.page_width or 0) / _EMU_PER_CM
        cur_h_cm = (sec.page_height or 0) / _EMU_PER_CM
        if abs(cur_w_cm - _A4_WIDTH_CM) > 0.05 or abs(cur_h_cm - _A4_HEIGHT_CM) > 0.05:
            sec.page_width = Cm(_A4_WIDTH_CM)
            sec.page_height = Cm(_A4_HEIGHT_CM)
            geom_fixed += 1

        sec_margin_changed = False
        for attr, key in (
            ("top_margin", "top"),
            ("bottom_margin", "bottom"),
            ("left_margin", "left"),
            ("right_margin", "right"),
        ):
            target_cm = float(exp_m[key])
            cur_cm = (getattr(sec, attr) or 0) / _EMU_PER_CM
            if abs(cur_cm - target_cm) > 0.02:
                setattr(sec, attr, Cm(target_cm))
                sec_margin_changed = True
        if sec_margin_changed:
            margin_fixed += 1

    if geom_fixed > 0:
        actions_applied.append(
            {
                "category": "page-layout",
                "code": "fix-page-geometry",
                "count": geom_fixed,
                "summary": f"已将 {geom_fixed} 个节的页面规格统一校准为标准 A4（21.0 × 29.7 cm）。",
            }
        )
    if margin_fixed > 0:
        actions_applied.append(
            {
                "category": "page-layout",
                "code": "fix-page-margins",
                "count": margin_fixed,
                "summary": (
                    f"已按预设 {norm_preset} 校准 {margin_fixed} 个节的页边距"
                    f"（上 {exp_m['top']} / 下 {exp_m['bottom']} / 左 {exp_m['left']} / 右 {exp_m['right']} cm）。"
                ),
            }
        )

    # 第 3 步：东亚/西文双字体无损绑定与段落排版加固
    body_font_cn = str(preset_cfg.get("body_font_cn", "SimSun"))
    body_font_en = str(preset_cfg.get("body_font_en", "Times New Roman"))
    heading_font_cn = str(preset_cfg.get("heading_font_cn", "SimHei"))
    target_line_spacing = float(preset_cfg.get("line_spacing", 1.5))

    style_fonts_fixed = 0
    # 绑定 docDefaults
    styles_el = doc.styles.element
    doc_defaults = styles_el.find(qn("w:docDefaults"))
    if doc_defaults is not None:
        rpr_default = doc_defaults.find(qn("w:rPrDefault"))
        if rpr_default is None:
            rpr_default = OxmlElement("w:rPrDefault")
            doc_defaults.insert(0, rpr_default)
        dd_rpr = _ensure_rpr(rpr_default)
        if _bind_rfonts(dd_rpr, body_font_en, body_font_cn, force_ascii=True):
            style_fonts_fixed += 1

    # 绑定 Normal 与 Heading 1/2/3（含中文字段样式名）
    body_style_names = {"normal", "正文", "body text", "bodytext"}
    heading_style_names = {"heading 1", "heading 2", "heading 3", "标题 1", "标题 2", "标题 3"}
    for st in doc.styles:
        sname = (st.name or "").strip().lower()
        if sname in body_style_names:
            st_rpr = _ensure_rpr(st._element)
            if _bind_rfonts(st_rpr, body_font_en, body_font_cn, force_ascii=True):
                style_fonts_fixed += 1
        elif sname in heading_style_names:
            st_rpr = _ensure_rpr(st._element)
            if _bind_rfonts(st_rpr, body_font_en, heading_font_cn, force_ascii=True):
                style_fonts_fixed += 1

    run_fonts_fixed = 0
    headings_guarded = 0
    body_typography_fixed = 0

    for p, in_table in _iter_all_paragraphs(doc):
        style_name = (p.style.name or "") if p.style is not None else ""
        if thesis_audit._is_code_style_name(style_name):
            continue

        is_heading = _is_heading_paragraph(p)
        target_cn = heading_font_cn if is_heading else body_font_cn

        for run in p.runs:
            if not (run.text or ""):
                continue
            rpr = _ensure_rpr(run._r)
            rfonts = rpr.find(qn("w:rFonts"))
            existing_ea = (rfonts.get(qn("w:eastAsia")) or "").strip() if rfonts is not None else ""
            if not existing_ea:
                if _bind_rfonts(rpr, body_font_en, target_cn, force_ascii=False):
                    run_fonts_fixed += 1

        if not in_table:
            txt = (p.text or "").strip()
            if is_heading and txt:
                changed_h = False
                if p.paragraph_format.keep_with_next is not True:
                    p.paragraph_format.keep_with_next = True
                    changed_h = True
                if p.paragraph_format.keep_together is not True:
                    p.paragraph_format.keep_together = True
                    changed_h = True
                if changed_h:
                    headings_guarded += 1
            elif txt:
                changed_b = False
                if p.paragraph_format.widow_control is not True:
                    p.paragraph_format.widow_control = True
                    changed_b = True
                ls = p.paragraph_format.line_spacing
                if ls is None:
                    p.paragraph_format.line_spacing = target_line_spacing
                    changed_b = True
                elif isinstance(ls, float) and (ls < 1.15 or ls > 2.2):
                    p.paragraph_format.line_spacing = target_line_spacing
                    changed_b = True
                if changed_b:
                    body_typography_fixed += 1

    if style_fonts_fixed + run_fonts_fixed > 0:
        actions_applied.append(
            {
                "category": "typography",
                "code": "fix-eastasia-fonts",
                "count": style_fonts_fixed + run_fonts_fixed,
                "summary": (
                    f"已补全 {style_fonts_fixed} 处样式表与 {run_fonts_fixed} 处文本 Run 的"
                    f"中英文双字体绑定（正文 {body_font_cn}/{body_font_en}，标题 {heading_font_cn}）。"
                ),
            }
        )
    if headings_guarded > 0:
        actions_applied.append(
            {
                "category": "typography",
                "code": "fix-heading-keep-with-next",
                "count": headings_guarded,
                "summary": f"已为 {headings_guarded} 个 1–3 级标题强制启用与下段同页（keep_with_next）及段中不分页。",
            }
        )
    if body_typography_fixed > 0:
        actions_applied.append(
            {
                "category": "typography",
                "code": "fix-body-paragraph-layout",
                "count": body_typography_fixed,
                "summary": f"已为 {body_typography_fixed} 个正文段落加固孤寡行控制并将异常行距规范为 {target_line_spacing:g} 倍。",
            }
        )

    # 第 4 步：全文表格跨页出版加固（<w:tblHeader/> + <w:cantSplit/>）+ 按新版心宽等比缩放超宽表格
    content_width_cm = max(10.0, _A4_WIDTH_CM - float(exp_m["left"]) - float(exp_m["right"]))
    content_twips = int(round((content_width_cm / 2.54) * 1440.0))
    tables_hardened = 0
    tables_resized = 0
    tbl_headers_added = 0
    cant_splits_added = 0
    for tbl in _iter_tables_recursive(doc):
        trs = tbl._tbl.findall(qn("w:tr"))
        if not trs:
            continue

        if _fit_table_to_content_width(tbl._tbl, content_twips):
            tables_resized += 1

        row0_has_grid_span = any(
            int(gs.get(qn("w:val")) or "1") > 1
            for gs in trs[0].findall(f"./{{{_W_NS}}}tc/{{{_W_NS}}}tcPr/{{{_W_NS}}}gridSpan")
        )
        row1_has_vmerge = False
        if len(trs) >= 2:
            for vm in trs[1].findall(f"./{{{_W_NS}}}tc/{{{_W_NS}}}tcPr/{{{_W_NS}}}vMerge"):
                val = (vm.get(qn("w:val")) or "").strip().lower()
                if val in ("", "continue"):
                    row1_has_vmerge = True
                    break

        is_multilevel = len(trs) >= 2 and (row0_has_grid_span or row1_has_vmerge)
        header_rows = min(len(trs), 2 if is_multilevel else 1)

        tbl_changed = False
        for r_idx, tr in enumerate(trs):
            tr_pr = tr.find(qn("w:trPr"))
            if tr_pr is None:
                tr_pr = OxmlElement("w:trPr")
                tr.insert(0, tr_pr)
            if r_idx < header_rows:
                if tr_pr.find(qn("w:tblHeader")) is None:
                    tr_pr.append(OxmlElement("w:tblHeader"))
                    tbl_headers_added += 1
                    tbl_changed = True
            if tr_pr.find(qn("w:cantSplit")) is None:
                tr_pr.append(OxmlElement("w:cantSplit"))
                cant_splits_added += 1
                tbl_changed = True
        if tbl_changed:
            tables_hardened += 1

    if tables_hardened > 0 or tables_resized > 0:
        resize_note = f"、{tables_resized} 个超宽表格已按 {content_width_cm:.2f} cm 净版心等比收敛防裁边" if tables_resized > 0 else ""
        actions_applied.append(
            {
                "category": "table-publishing",
                "code": "fix-table-pagination",
                "count": max(tables_hardened, tables_resized),
                "summary": (
                    f"已对 {max(tables_hardened, tables_resized)} 个表格完成跨页出版与版心加固"
                    f"（新增 {tbl_headers_added} 行跨页重复表头 w:tblHeader、{cant_splits_added} 行防劈裂 w:cantSplit{resize_note}）。"
                ),
            }
        )

    # 第 5 步：安全文本级机械洁净修复（保留格式、图片与公式）+ 尾部空段落清理
    dup_prefix_fixes = 0
    for p, _in_table in _iter_all_paragraphs(doc):
        style_name = (p.style.name or "") if p.style is not None else ""
        if thesis_audit._is_code_style_name(style_name):
            continue

        # 优先在单个 Run 内就地替换，完整保留粗体/斜体/上标/公式/图片
        for run in p.runs:
            if not run.text or _run_has_media_or_math(run._r):
                continue
            cleaned, hits = _apply_safe_text_rules(run.text)
            if hits > 0:
                run.text = cleaned
                dup_prefix_fixes += hits

        # 若跨 Run 边界仍有命中且段落不含复杂对象，则安全合并到首个文本 Run 并保留首 Run 格式
        if not _paragraph_has_complex_xml(p._p):
            text_runs = [r for r in p.runs if r.text]
            if len(text_runs) >= 2:
                joined = "".join(r.text for r in text_runs)
                cleaned_full, full_hits = _apply_safe_text_rules(joined)
                if full_hits > 0:
                    text_runs[0].text = cleaned_full
                    for extra_r in text_runs[1:]:
                        extra_r.text = ""
                    dup_prefix_fixes += full_hits

    if dup_prefix_fixes > 0:
        actions_applied.append(
            {
                "category": "text-hygiene",
                "code": "fix-duplicate-prefixes",
                "count": dup_prefix_fixes,
                "summary": f"已无损清理 {dup_prefix_fixes} 处重复图表前缀或重复章节编号。",
            }
        )

    # 第 5.5 步：裸露 LaTeX 公式源码原位自愈为 Word 原生 Cambria Math OMML 矢量公式
    if fix_math:
        math_fixes = _heal_raw_latex_equations(doc)
        if math_fixes > 0:
            actions_applied.append(
                {
                    "category": "math",
                    "code": "fix-raw-latex-equations",
                    "count": math_fixes,
                    "summary": (
                        f"已通过 Pandoc 原位将 {math_fixes} 处裸露 LaTeX 公式无损自愈为"
                        " Word 原生 Cambria Math OMML 矢量公式（保留货币金额与 MathType \\[...\\] 标记）。"
                    ),
                }
            )

    # 第 5.6 步：可选中文出版微排版一键安全修复（默认关闭保持 100% 向后兼容）
    cjk_typography_stats: dict[str, int] = {
        "pangu_spaces_added": 0,
        "mixed_punct_fixed": 0,
        "fullwidth_alnum_fixed": 0,
        "repeat_punct_fixed": 0,
    }
    cjk_typography_fixed = 0
    if fix_cjk:
        import _cjk_typography

        in_refs_cjk = False
        for p in doc.paragraphs:
            raw_p_text = (p.text or "").strip()
            if not raw_p_text:
                continue
            if thesis_audit._REF_HEADING_RE.match(raw_p_text):
                in_refs_cjk = True
                continue
            if in_refs_cjk and thesis_audit._POST_REF_HEADING_RE.match(raw_p_text):
                in_refs_cjk = False
                continue
            if in_refs_cjk or thesis_audit._REF_ITEM_RE.match(raw_p_text) or thesis_audit._TOC_LINE_RE.search(raw_p_text):
                continue
            style_name = (p.style.name or "") if p.style is not None else ""
            if thesis_audit._is_code_style_name(style_name) or _is_heading_paragraph(p):
                continue
            if _paragraph_has_complex_xml(p._p):
                continue
            text_runs = [r for r in p.runs if r.text]
            if not text_runs:
                continue
            # 逐 run 原位修复：100% 保留每个 run 自身的加粗、斜体、字体、颜色与上下标格式
            for r in text_runs:
                if r.font.superscript or r.font.subscript:
                    continue
                fixed_r, st = _cjk_typography.fix_cjk_typography(r.text)
                if fixed_r != r.text:
                    r.text = fixed_r
                    for k, v in st.items():
                        cjk_typography_stats[k] += int(v)
                        cjk_typography_fixed += int(v)
            # 相邻非上下标文本 run 边界补齐盘古之白（不合并 run，绝不丢弃内联样式）
            for r_prev, r_next in zip(text_runs, text_runs[1:]):
                if r_prev.font.superscript or r_prev.font.subscript or r_next.font.superscript or r_next.font.subscript:
                    continue
                if not r_prev.text or not r_next.text:
                    continue
                pair_raw = r_prev.text[-1] + r_next.text[0]
                pair_fixed = _cjk_typography.apply_pangu_spacing(pair_raw)
                if pair_fixed == f"{r_prev.text[-1]} {r_next.text[0]}":
                    r_prev.text = r_prev.text + " "
                    cjk_typography_stats["pangu_spaces_added"] += 1
                    cjk_typography_fixed += 1
        if cjk_typography_fixed > 0:
            actions_applied.append(
                {
                    "category": "typography",
                    "code": "fix-cjk-typography",
                    "count": cjk_typography_fixed,
                    "summary": (
                        f"已安全修复 {cjk_typography_fixed} 处中文微排版问题"
                        f"（盘古补距 {cjk_typography_stats['pangu_spaces_added']}、"
                        f"混用标点 {cjk_typography_stats['mixed_punct_fixed']}、"
                        f"全角字母数字 {cjk_typography_stats['fullwidth_alnum_fixed']}、"
                        f"重复标点 {cjk_typography_stats['repeat_punct_fixed']}）。"
                    ),
                }
            )

    # 清理文档尾部连续纯空白段落（绝不误删含图片/公式/分页符/节属性的段落）
    trailing_empty_removed = 0
    body_el = doc.element.body
    children = list(body_el)
    for child in reversed(children):
        if child.tag == qn("w:sectPr"):
            continue
        if child.tag == qn("w:p") and _is_pure_empty_paragraph(child):
            body_el.remove(child)
            trailing_empty_removed += 1
        else:
            break

    if trailing_empty_removed > 0:
        actions_applied.append(
            {
                "category": "page-layout",
                "code": "fix-trailing-empty-paragraphs",
                "count": trailing_empty_removed,
                "summary": f"已清理文档尾部 {trailing_empty_removed} 个纯空白段落，消除多余空白尾页风险。",
            }
        )

    # 第 6 步：安全落盘 + 中检 + 对不可机修项精准挂载 Word 原生审阅批注（w:comment）
    out_path.parent.mkdir(parents=True, exist_ok=True)
    comments_added = 0
    comment_items: list[dict[str, str]] = []

    with tempfile.NamedTemporaryFile(
        dir=out_path.parent,
        prefix=".yf_fix_tmp_",
        suffix=".docx",
        delete=False,
    ) as tf:
        tmp_docx = Path(tf.name)

    try:
        doc.save(str(tmp_docx))
        mid_report = thesis_audit.audit_docx(tmp_docx, preset=norm_preset)

        if annotate_manual:
            plan = _build_manual_comment_plan(tmp_docx, mid_report)
            if plan:
                pairs = [(item["anchor"], item["comment"]) for item in plan]
                c_res = docx_builder.add_docx_comments(tmp_docx, out_path, pairs, author=author)
                comments_added = int(c_res.get("comments_applied", c_res.get("comments_added", 0)))
                comment_items = plan[:comments_added] if comments_added < len(plan) else plan
            else:
                shutil.move(str(tmp_docx), str(out_path))
        else:
            shutil.move(str(tmp_docx), str(out_path))
    finally:
        if tmp_docx.exists():
            try:
                tmp_docx.unlink()
            except OSError:
                pass

    covered_manual_items = sum(int(it.get("covered_count", 1)) for it in comment_items)
    if comments_added > 0:
        actions_applied.append(
            {
                "category": "manual-review",
                "code": "annotate-manual-comments",
                "count": comments_added,
                "summary": (
                    f"已挂载 {comments_added} 条 Word 原生审阅批注（w:comment），"
                    f"完整覆盖 {covered_manual_items} 项不可机修的人工待办（同锚点自动合并防重叠）。"
                ),
            }
        )

    # 第 7 步：修复后最终复审 + 汇总结构化 JSON + 可选离线对比报告 HTML
    after_report = thesis_audit.audit_docx(out_path, preset=norm_preset)
    before_summary = _summarize_audit(before_report)
    after_summary = _summarize_audit(after_report)
    fixed_findings, remaining_findings = _diff_findings(
        list(before_report.get("findings") or []),
        list(after_report.get("findings") or []),
    )

    def _raw_deduction(summary_obj: dict[str, Any]) -> int:
        cnts = summary_obj.get("counts") or {}
        return int(cnts.get("error", 0)) * 12 + int(cnts.get("warn", 0)) * 4 + int(cnts.get("info", 0))

    raw_deduct_before = _raw_deduction(before_summary)
    raw_deduct_after = _raw_deduction(after_summary)
    deduction_reduced = max(0, raw_deduct_before - raw_deduct_after)

    result: dict[str, Any] = {
        "ok": True,
        "source": str(src_path.resolve()),
        "output": str(out_path.resolve()),
        "preset": norm_preset,
        "before": before_summary,
        "after": after_summary,
        "score_delta": after_summary["score"] - before_summary["score"],
        "raw_deduction_before": raw_deduct_before,
        "raw_deduction_after": raw_deduct_after,
        "deduction_reduced": deduction_reduced,
        "errors_fixed": max(0, before_summary["counts"]["error"] - after_summary["counts"]["error"]),
        "warnings_fixed": max(0, before_summary["counts"]["warn"] - after_summary["counts"]["warn"]),
        "cjk_typography_fixed": cjk_typography_fixed,
        "cjk_typography_stats": cjk_typography_stats,
        "actions_applied": actions_applied,
        "comments_added": comments_added,
        "comments_covered_findings": covered_manual_items,
        "comment_items": [
            {
                "code": " / ".join(it.get("codes") or [it["code"]]),
                "anchor": it["anchor"],
                "anchor_truncated": bool(it.get("anchor_truncated")),
                "covered_count": int(it.get("covered_count", 1)),
                "comment": it["comment"],
            }
            for it in comment_items
        ],
        "fixed_findings": fixed_findings,
        "remaining_findings": remaining_findings,
        "before_report": before_report,
        "after_report": after_report,
        "html_report": None,
        "json_report": None,
    }

    if html_out is not None:
        html_path = render_fix_comparison_html(result, html_out, palette_name=palette_name)
        result["html_report"] = str(html_path)

    if json_out is not None:
        jp = Path(json_out).resolve()
        jp.parent.mkdir(parents=True, exist_ok=True)
        result["json_report"] = str(jp)
        jp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return result


# ---------------------------------------------------------------------------
# 单文件离线双模式修复前后对比报告 HTML（零 CDN、WCAG ≥4.85:1、320px 零溢出）
# ---------------------------------------------------------------------------

def render_fix_comparison_html(
    result: dict[str, Any],
    out_html: Path,
    *,
    palette_name: str = "warm-editorial",
    title: str | None = None,
) -> Path:
    """生成零外部 CDN、深浅双模式 WCAG ≥4.85:1 对照校色的离线修复前后对比报告 HTML。"""
    import thesis_audit

    out_path = Path(out_html).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = thesis_audit._build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = thesis_audit._build_mode_vars(tokens["dark"], is_dark=True)

    src_name = Path(str(result.get("source") or "input.docx")).name
    out_name = Path(str(result.get("output") or "output.docx")).name
    page_title = title or f"论文自动修复前后对比报告 · {src_name}"
    esc_title = html.escape(page_title, quote=True)
    esc_src = html.escape(src_name, quote=True)
    esc_out = html.escape(out_name, quote=True)
    esc_preset = html.escape(str(result.get("preset") or "cn-thesis"), quote=True)
    esc_palette = html.escape(palette_name, quote=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    before = result.get("before") or {}
    after = result.get("after") or {}
    b_score = int(before.get("score", 0))
    a_score = int(after.get("score", 0))
    b_grade = html.escape(str(before.get("grade", "D")), quote=True)
    a_grade = html.escape(str(after.get("grade", "D")), quote=True)
    delta = int(result.get("score_delta", a_score - b_score))
    delta_str = f"+{delta}" if delta >= 0 else str(delta)
    errors_fixed = int(result.get("errors_fixed", 0))
    warnings_fixed = int(result.get("warnings_fixed", 0))
    deduction_reduced = int(result.get("deduction_reduced", 0))
    actions_applied: list[dict[str, Any]] = list(result.get("actions_applied") or [])
    comment_items: list[dict[str, Any]] = list(result.get("comment_items") or [])
    fixed_findings: list[dict[str, Any]] = list(result.get("fixed_findings") or [])
    remaining_findings: list[dict[str, Any]] = list(result.get("remaining_findings") or [])
    comments_added = int(result.get("comments_added", len(comment_items)))
    comments_covered = int(result.get("comments_covered_findings", sum(int(c.get("covered_count", 1)) for c in comment_items)))
    comments_kpi_val = f"{comments_added} 条（覆盖 {comments_covered} 项）" if comments_covered > comments_added else f"{comments_added}"
    comments_sec_title = (
        f"已插入 Word 审阅批注（{comments_added} 条，覆盖全部 {comments_covered} 项人工待办）"
        if comments_covered > comments_added
        else f"已插入 Word 审阅批注的人工待办 ({comments_added})"
    )
    auto_action_total = sum(int(a.get("count", 0)) for a in actions_applied if a.get("code") != "annotate-manual-comments")

    floor_clamped = (b_score == 0 and a_score == 0 and deduction_reduced > 0)
    if floor_clamped:
        hero_badge_text = f"扣分压降 −{deduction_reduced} · 清零 {errors_fixed} 项阻断 / {warnings_fixed} 项预警"
        kpi_score_label = "累计扣分压降（健康分 0→0）"
        kpi_score_value = f"−{deduction_reduced} 分"
        hero_cls = "status-info"
    else:
        hero_badge_text = f"{b_score} ({b_grade}) → {a_score} ({a_grade}) · {delta_str} 分"
        kpi_score_label = "健康分变化"
        kpi_score_value = f"{b_score} → {a_score} ({delta_str})"
        hero_cls = "status-pass" if a_score >= b_score and int((after.get("counts") or {}).get("error", 0)) == 0 else (
            "status-info" if delta > 0 else "status-warn"
        )

    # 自动修复明细卡片
    action_cards: list[str] = []
    for act in actions_applied:
        esc_cat = html.escape(str(act.get("category") or ""), quote=True)
        esc_code = html.escape(str(act.get("code") or ""), quote=True)
        cnt = int(act.get("count", 0))
        esc_sum = html.escape(str(act.get("summary") or ""), quote=True)
        action_cards.append(
            '<article class="action-card">'
            '<div class="card-head">'
            f'<span class="rule-pill">{esc_cat} · {esc_code}</span>'
            f'<span class="status-badge status-pass">已处理 {cnt} 项</span>'
            "</div>"
            f'<p class="card-body">{esc_sum}</p>'
            "</article>"
        )
    if not action_cards:
        action_cards.append('<div class="empty-box"><p>源文档基础版式已满足预设规范，未触发自动结构改动。</p></div>')

    # 已插入 Word 原生批注的人工待办清单
    comment_cards: list[str] = []
    for c in comment_items:
        esc_code = html.escape(str(c.get("code") or ""), quote=True)
        raw_anchor = str(c.get("anchor") or "")
        disp_anchor = (raw_anchor + "…") if c.get("anchor_truncated") else raw_anchor
        esc_anchor = html.escape(disp_anchor, quote=True)
        esc_comment = html.escape(str(c.get("comment") or ""), quote=True)
        comment_cards.append(
            '<article class="comment-card">'
            '<div class="card-head">'
            f'<span class="status-badge status-warn">Word 审阅批注</span>'
            f'<span class="rule-pill">{esc_code}</span>'
            f'<span class="loc-text">锚点：「{esc_anchor}」</span>'
            "</div>"
            f'<p class="card-body">{esc_comment}</p>'
            "</article>"
        )
    if not comment_cards:
        comment_cards.append('<div class="empty-box"><p>未发现需要人工介入的遗留审查项，无需挂载额外审阅批注。</p></div>')

    # 修复前后逐条规则对比行
    compare_rows: list[str] = []
    for f in fixed_findings:
        sev = str(f.get("severity") or "info").lower()
        sev_lbl = "ERROR" if sev == "error" else ("WARN" if sev == "warn" else "INFO")
        compare_rows.append(
            '<tr class="cmp-row" data-state="fixed">'
            '<td class="col-state" data-label="状态"><span class="status-badge status-pass">已清零</span></td>'
            f'<td class="col-rule" data-label="规则"><span class="rule-pill">{html.escape(str(f.get("rule") or ""), quote=True)} · {html.escape(str(f.get("code") or ""), quote=True)}</span></td>'
            f'<td class="col-sev" data-label="原级别">{sev_lbl}</td>'
            f'<td class="col-loc" data-label="位置">{html.escape(str(f.get("location") or ""), quote=True)}</td>'
            f'<td class="col-desc" data-label="问题描述">{html.escape(str(f.get("evidence") or ""), quote=True)}</td>'
            "</tr>"
        )
    for f in remaining_findings:
        sev = str(f.get("severity") or "info").lower()
        sev_cls = "fail" if sev == "error" else ("warn" if sev == "warn" else "info")
        sev_lbl = "ERROR" if sev == "error" else ("WARN" if sev == "warn" else "INFO")
        compare_rows.append(
            '<tr class="cmp-row" data-state="manual">'
            f'<td class="col-state" data-label="状态"><span class="status-badge status-{sev_cls}">仍待人工处理</span></td>'
            f'<td class="col-rule" data-label="规则"><span class="rule-pill">{html.escape(str(f.get("rule") or ""), quote=True)} · {html.escape(str(f.get("code") or ""), quote=True)}</span></td>'
            f'<td class="col-sev" data-label="原级别">{sev_lbl}</td>'
            f'<td class="col-loc" data-label="位置">{html.escape(str(f.get("location") or ""), quote=True)}</td>'
            f'<td class="col-desc" data-label="问题描述">{html.escape(str(f.get("evidence") or ""), quote=True)}</td>'
            "</tr>"
        )

    total_rows = len(fixed_findings) + len(remaining_findings)
    if compare_rows:
        compare_table_html = (
            '<div class="table-wrap">'
            '<table class="cmp-table">'
            '<colgroup>'
            '<col style="width:128px"><col style="width:210px"><col style="width:82px"><col style="width:168px"><col>'
            "</colgroup>"
            "<thead><tr>"
            '<th class="col-state">状态</th><th class="col-rule">规则</th><th class="col-sev">原级别</th><th class="col-loc">位置</th><th class="col-desc">问题描述</th>'
            "</tr></thead>"
            f"<tbody>{''.join(compare_rows)}</tbody>"
            "</table></div>"
        )
    else:
        compare_table_html = '<div class="empty-box"><p>修复前后均未发现形式审查问题，全稿保持零缺陷状态。</p></div>'

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{thesis_audit._css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{thesis_audit._css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{thesis_audit._css_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{thesis_audit._css_var_lines(light_vars)}
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1160px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 28px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 260px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--accent);
  overflow-wrap: anywhere;
}}
h1 {{
  margin: 0;
  font-size: clamp(1.35rem, 3vw, 1.9rem);
  line-height: 1.25;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 8px 0 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.top-actions {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.score-badge {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  font-weight: 700;
  font-size: 1rem;
  overflow-wrap: anywhere;
}}
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 10px 16px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}}
.btn:hover {{
  background-color: var(--surface-alt);
}}
.btn[aria-pressed="true"] {{
  background-color: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.btn:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 14px;
  margin-top: 20px;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  min-width: 0;
}}
.kpi-label {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.kpi-value {{
  margin: 6px 0 0;
  font-size: 1.45rem;
  font-weight: 700;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}}
.section {{
  margin-top: 28px;
}}
.sec-head {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}}
h2 {{
  margin: 0;
  font-size: 1.2rem;
  color: var(--fg);
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.card-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}}
.comment-list {{
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}}
.action-card,
.comment-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  min-width: 0;
}}
.card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}}
.card-body {{
  margin: 0;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.status-badge {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 700;
  line-height: 1.35;
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.status-info {{
  background-color: var(--info-bg);
  color: var(--info-fg);
}}
.rule-pill {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 6px;
  background-color: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  overflow-wrap: anywhere;
}}
.loc-text {{
  font-size: 0.875rem;
  color: var(--fg-muted);
  overflow-wrap: anywhere;
}}
.empty-box {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  color: var(--fg-sec);
}}
.empty-box p {{
  margin: 0;
}}
.table-wrap {{
  width: 100%;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
}}
.cmp-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
.cmp-table th,
.cmp-table td {{
  padding: 11px 14px;
  text-align: left;
  vertical-align: top;
  border-bottom: 1px solid var(--border);
  overflow-wrap: break-word;
}}
.cmp-table .col-state,
.cmp-table .col-sev {{
  white-space: nowrap;
  word-break: keep-all;
}}
.cmp-table .col-state .status-badge,
.cmp-table .col-rule .rule-pill {{
  white-space: nowrap;
}}
.cmp-table .col-loc {{
  font-family: var(--font-mono);
  font-size: 0.84rem;
  color: var(--fg-sec);
  word-break: keep-all;
  overflow-wrap: break-word;
}}
.cmp-table th {{
  background-color: var(--surface-alt);
  color: var(--fg);
  font-weight: 700;
}}
.cmp-table tbody tr:last-child td {{
  border-bottom: none;
}}
.cmp-row[hidden] {{
  display: none;
}}
@media (max-width: 640px) {{
  .kpi-grid,
  .card-grid {{
    grid-template-columns: 1fr;
  }}
  .cmp-table thead {{
    display: none;
  }}
  .cmp-table,
  .cmp-table tbody,
  .cmp-table tr,
  .cmp-table td {{
    display: block;
    width: 100%;
  }}
  .cmp-table tr {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--border-strong);
  }}
  .cmp-table tr:last-child {{
    border-bottom: none;
  }}
  .cmp-table td {{
    border-bottom: none;
    padding: 4px 0;
  }}
  .cmp-table td::before {{
    content: attr(data-label) "：";
    font-weight: 700;
    color: var(--fg-sec);
    margin-right: 6px;
  }}
}}
</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN · 存量论文无损自动修复 · 预设 {esc_preset}</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">源文件：{esc_src} · 输出文件：{esc_out} · 色板：{esc_palette} · 生成时间：{generated_at}</p>
    </div>
    <div class="top-actions">
      <span class="score-badge {hero_cls}">{hero_badge_text}</span>
      <button type="button" id="btn-theme" class="btn" aria-pressed="false">切换为深色</button>
    </div>
  </header>

  <section class="kpi-grid" aria-label="核心修复对比指标">
    <div class="kpi-card">
      <p class="kpi-label">{kpi_score_label}</p>
      <p class="kpi-value">{kpi_score_value}</p>
    </div>
    <div class="kpi-card">
      <p class="kpi-label">已清零错误 / 预警</p>
      <p class="kpi-value">{errors_fixed} / {warnings_fixed}</p>
    </div>
    <div class="kpi-card">
      <p class="kpi-label">自动结构修复项</p>
      <p class="kpi-value">{auto_action_total}</p>
    </div>
    <div class="kpi-card">
      <p class="kpi-label">Word 原生审阅批注</p>
      <p class="kpi-value">{comments_kpi_val}</p>
    </div>
  </section>

  <section class="section" aria-labelledby="sec-actions">
    <div class="sec-head">
      <h2 id="sec-actions">自动无损修复明细 ({len(actions_applied)})</h2>
    </div>
    <div class="card-grid">
      {"".join(action_cards)}
    </div>
  </section>

  <section class="section" aria-labelledby="sec-comments">
    <div class="sec-head">
      <h2 id="sec-comments">{comments_sec_title}</h2>
    </div>
    <div class="comment-list">
      {"".join(comment_cards)}
    </div>
  </section>

  <section class="section" aria-labelledby="sec-compare">
    <div class="sec-head">
      <h2 id="sec-compare">修复前后逐条规则对比 ({total_rows})</h2>
      <div class="filter-bar" role="group" aria-label="按修复状态筛选">
        <button type="button" class="btn filter-btn" data-filter="all" aria-pressed="true">全部 ({total_rows})</button>
        <button type="button" class="btn filter-btn" data-filter="fixed" aria-pressed="false">已修复 ({len(fixed_findings)})</button>
        <button type="button" class="btn filter-btn" data-filter="manual" aria-pressed="false">人工待办 ({len(remaining_findings)})</button>
      </div>
    </div>
    {compare_table_html}
  </section>
</main>
<script>
(() => {{
  const rootEl = document.documentElement;
  const themeBtn = document.getElementById('btn-theme');
  const filterBtns = Array.from(document.querySelectorAll('.filter-btn'));
  const rows = Array.from(document.querySelectorAll('.cmp-row'));

  const effectiveTheme = () => {{
    const explicit = rootEl.getAttribute('data-theme');
    if (explicit === 'dark' || explicit === 'light') return explicit;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }};

  const applyTheme = (mode) => {{
    const resolved = mode === 'dark' ? 'dark' : 'light';
    rootEl.setAttribute('data-theme', resolved);
    if (themeBtn) {{
      themeBtn.setAttribute('aria-pressed', String(resolved === 'dark'));
      themeBtn.textContent = resolved === 'dark' ? '切换为浅色' : '切换为深色';
    }}
  }};

  applyTheme(effectiveTheme());

  if (themeBtn) {{
    themeBtn.addEventListener('click', () => {{
      const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
      applyTheme(next);
    }});
  }}

  filterBtns.forEach((btn) => {{
    btn.addEventListener('click', () => {{
      const target = btn.dataset.filter || 'all';
      filterBtns.forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
      rows.forEach((row) => {{
        const st = row.dataset.state || 'manual';
        row.hidden = target !== 'all' && st !== target;
      }});
    }});
  }});
}})();
</script>
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return out_path


def _format_cli_summary(result: dict[str, Any]) -> str:
    b = result["before"]
    a = result["after"]
    delta = result["score_delta"]
    delta_str = f"+{delta}" if delta >= 0 else str(delta)
    lines = [
        f"[thesis_fixer] {result['source']} -> {result['output']}",
        f"  预设: {result['preset']} | 健康分: {b['score']} ({b['grade']}) -> {a['score']} ({a['grade']}) [{delta_str}]",
        f"  清零错误: {result['errors_fixed']} | 清零预警: {result['warnings_fixed']} | 原生批注: {result['comments_added']}",
    ]
    for act in result["actions_applied"]:
        lines.append(f"  - [{act['code']}] {act['summary']}")
    if result.get("html_report"):
        lines.append(f"  前后对比报告 HTML: {result['html_report']}")
    if result.get("json_report"):
        lines.append(f"  结构化报告 JSON: {result['json_report']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="yf-design 存量 Word (.docx) 论文一键无损自动修复、原位审阅批注与离线双模式对比报告"
    )
    parser.add_argument("src_docx", type=Path, help="待修复的源 .docx 论文路径（绝不覆盖原文件）")
    parser.add_argument("--out", dest="out_docx", type=Path, required=True, help="修复后输出的新 .docx 文件路径")
    parser.add_argument(
        "--preset",
        default="cn-thesis",
        help="目标高校学位论文预设（cn-thesis / cn-thesis-tsinghua / pku / zju / fudan / sjtu / ustc）",
    )
    parser.add_argument("--no-comments", action="store_true", help="跳过对不可机修项挂载 Word 原生审阅批注")
    parser.add_argument("--no-fix-math", action="store_true", help="跳过裸露 LaTeX 公式原位自愈为 OMML")
    parser.add_argument("--fix-cjk", action="store_true", help="开启中文微排版一键安全修复（盘古之白/混用标点/全角字母数字/重复标点）")
    parser.add_argument("--html", dest="html_out", type=Path, default=None, help="可选：输出离线双模式前后对比报告 HTML")
    parser.add_argument("--json-out", dest="json_out", type=Path, default=None, help="可选：将完整修复结果写入 JSON 文件")
    parser.add_argument("--palette", default="warm-editorial", help="离线 HTML 报告使用的 OKLCH 色板名")
    parser.add_argument("--author", default="yf-design-fixer", help="Word 原生审阅批注作者名")
    parser.add_argument("--json", dest="as_json", action="store_true", help="在标准输出打印完整结构化 JSON")
    args = parser.parse_args(argv)

    result = fix_docx(
        args.src_docx,
        args.out_docx,
        preset=args.preset,
        annotate_manual=not args.no_comments,
        fix_math=not args.no_fix_math,
        fix_cjk=args.fix_cjk,
        html_out=args.html_out,
        json_out=args.json_out,
        palette_name=args.palette,
        author=args.author,
    )
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(_format_cli_summary(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
