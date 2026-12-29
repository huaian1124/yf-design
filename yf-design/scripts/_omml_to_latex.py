"""纯标准库 OMML (<m:oMath> / <m:oMathPara>) -> LaTeX AST 还原引擎。

仅依赖 Python 标准库，同时兼容 xml.etree.ElementTree 与 lxml.etree 节点。
"""
from __future__ import annotations

import re
from typing import Any

# Unicode 数学符号 -> LaTeX 宏映射表
_UNICODE_TO_LATEX: dict[str, str] = {
    # 希腊字母（小写）
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\varepsilon", "ϵ": r"\epsilon", "ζ": r"\zeta", "η": r"\eta",
    "θ": r"\theta", "ϑ": r"\vartheta", "ι": r"\iota", "κ": r"\kappa",
    "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi",
    "π": r"\pi", "ϖ": r"\varpi", "ρ": r"\rho", "ϱ": r"\varrho",
    "σ": r"\sigma", "ς": r"\varsigma", "τ": r"\tau", "υ": r"\upsilon",
    "φ": r"\varphi", "ϕ": r"\phi", "χ": r"\chi", "ψ": r"\psi",
    "ω": r"\omega",
    # 希腊字母（大写）
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda",
    "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Υ": r"\Upsilon",
    "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
    # 常见运算符与关系符
    "≤": r"\le", "≥": r"\ge", "≠": r"\neq", "≈": r"\approx",
    "≡": r"\equiv", "∼": r"\sim", "≃": r"\simeq", "≅": r"\cong",
    "∝": r"\propto", "×": r"\times", "÷": r"\div", "⋅": r"\cdot",
    "·": r"\cdot", "±": r"\pm", "∓": r"\mp", "∞": r"\infty",
    "∂": r"\partial", "∇": r"\nabla", "∈": r"\in", "∉": r"\notin",
    "∋": r"\ni", "⊂": r"\subset", "⊃": r"\supset", "⊆": r"\subseteq",
    "⊇": r"\supseteq", "∪": r"\cup", "∩": r"\cap", "∅": r"\emptyset",
    "∀": r"\forall", "∃": r"\exists", "¬": r"\neg", "∧": r"\wedge",
    "∨": r"\vee", "⊕": r"\oplus", "⊗": r"\otimes", "⊙": r"\odot",
    "⊥": r"\perp", "∥": r"\|", "‖": r"\|", "⟨": r"\langle",
    "⟩": r"\rangle", "⌊": r"\lfloor", "⌋": r"\rfloor", "⌈": r"\lceil",
    "⌉": r"\rceil", "∑": r"\sum", "∫": r"\int", "∬": r"\iint",
    "∭": r"\iiint", "∮": r"\oint", "∏": r"\prod", "∐": r"\coprod",
    "⋃": r"\bigcup", "⋂": r"\bigcap", "⨁": r"\bigoplus", "⨂": r"\bigotimes",
    "→": r"\to", "←": r"\leftarrow", "↔": r"\leftrightarrow",
    "⇒": r"\Rightarrow", "⇐": r"\Leftarrow", "⇔": r"\Leftrightarrow",
    "↦": r"\mapsto", "↑": r"\uparrow", "↓": r"\downarrow",
    "…": r"\ldots", "⋯": r"\cdots", "⋮": r"\vdots", "⋱": r"\ddots",
    "′": "'", "″": "''", "°": r"^\circ", "−": "-",
    "ℓ": r"\ell", "ℏ": r"\hbar", "ℜ": r"\Re", "ℑ": r"\Im",
    "ℵ": r"\aleph", "⋆": r"\star", "∗": "*", "∘": r"\circ",
    "•": r"\bullet", "≪": r"\ll", "≫": r"\gg", "⊤": r"\top",
    "⊢": r"\vdash", "⊨": r"\models", "∖": r"\setminus", "△": r"\triangle",
    # 花体 Unicode (script / calligraphic)
    "𝒜": r"\mathcal{A}", "ℬ": r"\mathcal{B}", "𝒞": r"\mathcal{C}", "𝒟": r"\mathcal{D}",
    "ℰ": r"\mathcal{E}", "ℱ": r"\mathcal{F}", "𝒢": r"\mathcal{G}", "ℋ": r"\mathcal{H}",
    "ℐ": r"\mathcal{I}", "𝒥": r"\mathcal{J}", "𝒦": r"\mathcal{K}", "ℒ": r"\mathcal{L}",
    "ℳ": r"\mathcal{M}", "𝒩": r"\mathcal{N}", "𝒪": r"\mathcal{O}", "𝒫": r"\mathcal{P}",
    "𝒬": r"\mathcal{Q}", "ℛ": r"\mathcal{R}", "𝒮": r"\mathcal{S}", "𝒯": r"\mathcal{T}",
    "𝒰": r"\mathcal{U}", "𝒱": r"\mathcal{V}", "𝒲": r"\mathcal{W}", "𝒳": r"\mathcal{X}",
    "𝒴": r"\mathcal{Y}", "𝒵": r"\mathcal{Z}",
    # 黑板粗体 Unicode (double-struck)
    "𝔸": r"\mathbb{A}", "𝔹": r"\mathbb{B}", "ℂ": r"\mathbb{C}", "𝔻": r"\mathbb{D}",
    "𝔼": r"\mathbb{E}", "𝔽": r"\mathbb{F}", "𝔾": r"\mathbb{G}", "ℍ": r"\mathbb{H}",
    "𝕀": r"\mathbb{I}", "𝕁": r"\mathbb{J}", "𝕂": r"\mathbb{K}", "𝕃": r"\mathbb{L}",
    "𝕄": r"\mathbb{M}", "ℕ": r"\mathbb{N}", "𝕆": r"\mathbb{O}", "ℙ": r"\mathbb{P}",
    "ℚ": r"\mathbb{Q}", "ℝ": r"\mathbb{R}", "𝕊": r"\mathbb{S}", "𝕋": r"\mathbb{T}",
    "𝕌": r"\mathbb{U}", "𝕍": r"\mathbb{V}", "𝕎": r"\mathbb{W}", "𝕏": r"\mathbb{X}",
    "𝕐": r"\mathbb{Y}", "ℤ": r"\mathbb{Z}",
}

_NARY_MAP: dict[str, str] = {
    "∑": r"\sum",
    "∫": r"\int",
    "∬": r"\iint",
    "∭": r"\iiint",
    "∮": r"\oint",
    "∏": r"\prod",
    "∐": r"\coprod",
    "⋃": r"\bigcup",
    "⋂": r"\bigcap",
    "⨁": r"\bigoplus",
    "⨂": r"\bigotimes",
}

_ACCENT_MAP: dict[str, str] = {
    "\u0302": "hat", "^": "hat", "ˆ": "hat", "\u02c6": "hat",
    "\u0303": "tilde", "~": "tilde", "˜": "tilde", "\u02dc": "tilde",
    "\u20d7": "vec", "→": "vec", "\u20d6": "overleftarrow",
    "\u0304": "bar", "\u0305": "bar", "¯": "bar", "ˉ": "bar", "-": "bar",
    "\u0307": "dot", "˙": "dot", ".": "dot",
    "\u0308": "ddot", "¨": "ddot",
    "\u030c": "check", "ˇ": "check",
    "\u0306": "breve", "˘": "breve",
    "\u0301": "acute", "´": "acute",
    "\u0300": "grave", "`": "grave",
}

_KNOWN_FUNCS: set[str] = {
    "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "coth",
    "log", "ln", "lg", "exp", "lim", "limsup", "liminf",
    "max", "min", "sup", "inf", "arg", "argmax", "argmin",
    "det", "dim", "ker", "rank", "tr", "deg", "gcd", "Pr", "mod",
}

_ALIGNED_START_RE = re.compile(
    r"^(?:=|\\le\b|\\ge\b|\\neq\b|\\approx\b|\\equiv\b|\\sim\b|\\simeq\b|\\cong\b|"
    r"\\propto\b|\\to\b|\\in\b|\\notin\b|\\subset\b|\\subseteq\b|\\Rightarrow\b|"
    r"\\Leftrightarrow\b|<|>|\+|-|\\pm\b|\\mp\b|\\cdot\b|\\times\b)"
)

_TRAILING_MACRO_RE = re.compile(r"\\[A-Za-z]+$")
_FALSE_VALS = {"0", "off", "false", "no"}


def _local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _get_attr(el: Any, name: str, default: str | None = None) -> str | None:
    attrib = getattr(el, "attrib", None) or {}
    if name in attrib:
        return str(attrib[name])
    suffix = "}" + name
    for k, v in attrib.items():
        if isinstance(k, str) and k.endswith(suffix):
            return str(v)
    return default


def _is_enabled_flag(el: Any) -> bool:
    if el is None:
        return False
    val = _get_attr(el, "val")
    if val is None:
        return True
    return val.strip().lower() not in _FALSE_VALS


def _find_child(el: Any, local: str) -> Any | None:
    for ch in el:
        if _local_name(ch.tag) == local:
            return ch
    return None


def _find_children(el: Any, local: str) -> list[Any]:
    return [ch for ch in el if _local_name(ch.tag) == local]


def _smart_join(parts: list[str]) -> str:
    """拼接 LaTeX 片段，防止多字母控制词与后续英文字母或数字粘连。"""
    out = ""
    for part in parts:
        if not part:
            continue
        if out and _TRAILING_MACRO_RE.search(out) and part[0].isascii() and (part[0].isalpha() or part[0].isdigit()):
            out += " "
        out += part
    return out


def _translate_text(text: str) -> str:
    """将文本中的 Unicode 数学符号逐字符映射为 LaTeX，保证宏后接字母插空格。"""
    out_parts: list[str] = []
    for ch in text:
        mapped = _UNICODE_TO_LATEX.get(ch)
        if mapped is not None:
            out_parts.append(mapped)
        elif "\U0001d434" <= ch <= "\U0001d467":
            # Math Italic A-Z (U+1D434..U+1D44D) / a-z (U+1D44E..U+1D467)
            code = ord(ch) - 0x1D434
            out_parts.append(chr(ord("A") + code) if code < 26 else chr(ord("a") + code - 26))
        else:
            out_parts.append(ch)
    return _smart_join(out_parts)


def _format_delim(ch: str, *, is_left: bool) -> str:
    if not ch:
        return "."
    if ch == "{":
        return r"\{"
    if ch == "}":
        return r"\}"
    if ch in ("‖", "∥", "||"):
        return r"\|"
    if ch == "⟨":
        return r"\langle"
    if ch == "⟩":
        return r"\rangle"
    if ch == "⌊":
        return r"\lfloor"
    if ch == "⌋":
        return r"\rfloor"
    if ch == "⌈":
        return r"\lceil"
    if ch == "⌉":
        return r"\rceil"
    return ch


def _needs_script_braces(base: str) -> bool:
    s = base.strip()
    if not s:
        return True
    if len(s) == 1:
        return False
    if re.fullmatch(r"\\[A-Za-z]+", s):
        return False
    return True


def _convert_matrix_rows(m_el: Any) -> list[list[str]]:
    rows: list[list[str]] = []
    for mr in _find_children(m_el, "mr"):
        cells = [_convert_children(e).strip() for e in _find_children(mr, "e")]
        if cells:
            rows.append(cells)
    return rows


_ALIGNED_INLINE_REL_RE = re.compile(r"(=|\\le\b|\\ge\b|\\approx\b|\\ne\b|\\equiv\b|\\propto\b)")


def _is_aligned_matrix(m_el: Any, rows: list[list[str]]) -> bool:
    if not rows:
        return False
    # 1) 1 列多行左对齐等式矩阵（v5.38.0 跨 LibreOffice/Word 零 ¿ 标准写法）
    if len(rows) >= 2 and all(len(r) == 1 for r in rows):
        if all(_ALIGNED_INLINE_REL_RE.search(r[0]) for r in rows):
            return True
    if not all(len(r) == 2 for r in rows):
        return False
    # 2) 检查 v5.37.0 <m:mPr><m:mcs> 中 right/left 对齐声明
    m_pr = _find_child(m_el, "mPr")
    if m_pr is not None:
        mcs = _find_child(m_pr, "mcs")
        if mcs is not None:
            jcs: list[str] = []
            for mc in _find_children(mcs, "mc"):
                mc_pr = _find_child(mc, "mcPr")
                if mc_pr is not None:
                    mc_jc = _find_child(mc_pr, "mcJc")
                    if mc_jc is not None:
                        val = (_get_attr(mc_jc, "val") or "").strip().lower()
                        jcs.append(val)
            if jcs == ["right", "left"]:
                return True
    # 回退：任意行右侧以关系符/二元运算符开头
    for _, right in rows:
        if _ALIGNED_START_RE.match(right.strip()):
            return True
    return False


def _render_matrix_env(rows: list[list[str]], env: str) -> str:
    if env == "aligned" and rows and all(len(r) == 1 for r in rows):
        aligned_lines: list[str] = []
        for r in rows:
            line = r[0].strip()
            m_rel = _ALIGNED_INLINE_REL_RE.search(line)
            if m_rel and "&" not in line:
                line = f"{line[:m_rel.start()].rstrip()} &{line[m_rel.start():].lstrip()}"
            aligned_lines.append(line)
        body = r" \\ ".join(aligned_lines)
        return f"\\begin{{aligned}} {body} \\end{{aligned}}"
    body = r" \\ ".join(" & ".join(r) for r in rows)
    return f"\\begin{{{env}}} {body} \\end{{{env}}}"


def _convert_run(r_el: Any) -> str:
    r_pr = _find_child(r_el, "rPr")
    t_nodes = _find_children(r_el, "t")
    raw_text = "".join((t.text or "") for t in t_nodes)
    if not raw_text:
        return ""

    is_nor = False
    scr_val = ""
    sty_val = ""
    if r_pr is not None:
        is_nor = _is_enabled_flag(_find_child(r_pr, "nor"))
        scr_el = _find_child(r_pr, "scr")
        if scr_el is not None:
            scr_val = (_get_attr(scr_el, "val") or "").strip().lower()
        sty_el = _find_child(r_pr, "sty")
        if sty_el is not None:
            sty_val = (_get_attr(sty_el, "val") or "").strip().lower()

    if is_nor:
        return f"\\mathrm{{{raw_text}}}"

    mapped = _translate_text(raw_text)
    if scr_val == "script" and not mapped.startswith(r"\mathcal{"):
        return f"\\mathcal{{{mapped}}}"
    if scr_val == "double-struck" and not mapped.startswith(r"\mathbb{"):
        return f"\\mathbb{{{mapped}}}"
    if scr_val == "fraktur" and not mapped.startswith(r"\mathfrak{"):
        return f"\\mathfrak{{{mapped}}}"
    if sty_val in ("b", "bi"):
        return f"\\mathbf{{{mapped}}}"
    return mapped


def _convert_node(node: Any) -> str:
    name = _local_name(node.tag)

    if name in ("oMathPara", "oMath", "box", "borderBox", "e", "num", "den", "sub", "sup", "deg", "lim", "fName"):
        return _convert_children(node)

    if name == "r":
        return _convert_run(node)

    if name == "t":
        return _translate_text(node.text or "")

    if name == "f":
        f_pr = _find_child(node, "fPr")
        is_binom = False
        if f_pr is not None:
            type_el = _find_child(f_pr, "type")
            if type_el is not None:
                f_type = (_get_attr(type_el, "val") or "").strip().lower()
                if f_type in ("nobar", "barhide"):
                    is_binom = True
            bar_hide = _find_child(f_pr, "barHide")
            if bar_hide is not None and _is_enabled_flag(bar_hide):
                is_binom = True
        num = _convert_node(_find_child(node, "num")).strip() if _find_child(node, "num") is not None else ""
        den = _convert_node(_find_child(node, "den")).strip() if _find_child(node, "den") is not None else ""
        cmd = r"\binom" if is_binom else r"\frac"
        return f"{cmd}{{{num}}}{{{den}}}"

    if name == "sSup":
        base = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        sup = _convert_node(_find_child(node, "sup")).strip() if _find_child(node, "sup") is not None else ""
        base_out = f"{{{base}}}" if _needs_script_braces(base) else base
        return f"{base_out}^{{{sup}}}"

    if name == "sSub":
        base = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        sub = _convert_node(_find_child(node, "sub")).strip() if _find_child(node, "sub") is not None else ""
        base_out = f"{{{base}}}" if _needs_script_braces(base) else base
        return f"{base_out}_{{{sub}}}"

    if name == "sSubSup":
        base = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        sub = _convert_node(_find_child(node, "sub")).strip() if _find_child(node, "sub") is not None else ""
        sup = _convert_node(_find_child(node, "sup")).strip() if _find_child(node, "sup") is not None else ""
        base_out = f"{{{base}}}" if _needs_script_braces(base) else base
        return f"{base_out}_{{{sub}}}^{{{sup}}}"

    if name == "sPre":
        base = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        sub = _convert_node(_find_child(node, "sub")).strip() if _find_child(node, "sub") is not None else ""
        sup = _convert_node(_find_child(node, "sup")).strip() if _find_child(node, "sup") is not None else ""
        pre = "{}"
        if sub:
            pre += f"_{{{sub}}}"
        if sup:
            pre += f"^{{{sup}}}"
        return f"{pre}{base}"

    if name == "rad":
        rad_pr = _find_child(node, "radPr")
        deg_hide = rad_pr is not None and _is_enabled_flag(_find_child(rad_pr, "degHide"))
        deg_el = _find_child(node, "deg")
        deg = "" if deg_hide or deg_el is None else _convert_node(deg_el).strip()
        body = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        if deg:
            return f"\\sqrt[{deg}]{{{body}}}"
        return f"\\sqrt{{{body}}}"

    if name == "nary":
        nary_pr = _find_child(node, "naryPr")
        chr_val = "∫"
        sub_hide = False
        sup_hide = False
        if nary_pr is not None:
            chr_el = _find_child(nary_pr, "chr")
            if chr_el is not None:
                chr_val = _get_attr(chr_el, "val") or chr_val
            sub_hide = _is_enabled_flag(_find_child(nary_pr, "subHide"))
            sup_hide = _is_enabled_flag(_find_child(nary_pr, "supHide"))
        op = _NARY_MAP.get(chr_val, _UNICODE_TO_LATEX.get(chr_val, chr_val))
        sub_el = _find_child(node, "sub")
        sup_el = _find_child(node, "sup")
        e_el = _find_child(node, "e")
        sub = "" if sub_hide or sub_el is None else _convert_node(sub_el).strip()
        sup = "" if sup_hide or sup_el is None else _convert_node(sup_el).strip()
        body = _convert_node(e_el).strip() if e_el is not None else ""
        out = op
        if sub:
            out += f"_{{{sub}}}"
        if sup:
            out += f"^{{{sup}}}"
        if body:
            out = _smart_join([out, f" {body}"])
        return out

    if name == "d":
        d_pr = _find_child(node, "dPr")
        beg = "("
        end = ")"
        sep = "|"
        if d_pr is not None:
            beg_el = _find_child(d_pr, "begChr")
            if beg_el is not None:
                beg = _get_attr(beg_el, "val")
                if beg is None:
                    beg = ""
            end_el = _find_child(d_pr, "endChr")
            if end_el is not None:
                end = _get_attr(end_el, "val")
                if end is None:
                    end = ""
            sep_el = _find_child(d_pr, "sepChr")
            if sep_el is not None:
                sep = _get_attr(sep_el, "val")
                if sep is None:
                    sep = ""

        e_list = _find_children(node, "e")
        if len(e_list) == 1:
            inner_children = list(e_list[0])
            if len(inner_children) == 1:
                inner_tag = _local_name(inner_children[0].tag)
                # 智能识别单侧左花括号 + 内部矩阵 / eqArr -> \begin{cases}...\end{cases}
                if beg == "{" and end == "" and inner_tag in ("m", "eqArr"):
                    if inner_tag == "m":
                        rows = _convert_matrix_rows(inner_children[0])
                        return _render_matrix_env(rows, "cases")
                    eq_rows = [_convert_node(er).strip() for er in _find_children(inner_children[0], "e")]
                    return f"\\begin{{cases}} {r' \\ '.join(eq_rows)} \\end{{cases}}"
                # 外层括号包裹普通矩阵 -> pmatrix/bmatrix/Bmatrix/vmatrix/Vmatrix
                if inner_tag == "m":
                    rows = _convert_matrix_rows(inner_children[0])
                    if _is_aligned_matrix(inner_children[0], rows) and beg == "" and end == "":
                        return _render_matrix_env(rows, "aligned")
                    env_map = {
                        ("(", ")"): "pmatrix",
                        ("[", "]"): "bmatrix",
                        ("{", "}"): "Bmatrix",
                        ("|", "|"): "vmatrix",
                        ("‖", "‖"): "Vmatrix",
                        ("∥", "∥"): "Vmatrix",
                        ("||", "||"): "Vmatrix",
                    }
                    env_name = env_map.get((beg, end))
                    if env_name:
                        return _render_matrix_env(rows, env_name)

        sep_tex = _format_delim(sep, is_left=False) if sep else ""
        joined = f" {sep_tex} ".join(_convert_node(e).strip() for e in e_list) if sep_tex else ", ".join(_convert_node(e).strip() for e in e_list)
        if beg == "" and end == "":
            return joined
        left_tex = _format_delim(beg, is_left=True)
        right_tex = _format_delim(end, is_left=False)
        return f"\\left{left_tex} {joined} \\right{right_tex}"

    if name == "m":
        rows = _convert_matrix_rows(node)
        if not rows:
            return ""
        if _is_aligned_matrix(node, rows):
            return _render_matrix_env(rows, "aligned")
        return _render_matrix_env(rows, "bmatrix")

    if name == "eqArr":
        eq_rows = [_convert_node(er).strip() for er in _find_children(node, "e")]
        return f"\\begin{{aligned}} {r' \\ '.join(eq_rows)} \\end{{aligned}}"

    if name == "acc":
        acc_pr = _find_child(node, "accPr")
        chr_val = "\u0302"
        if acc_pr is not None:
            chr_el = _find_child(acc_pr, "chr")
            if chr_el is not None:
                chr_val = _get_attr(chr_el, "val") or chr_val
        cmd = _ACCENT_MAP.get(chr_val, "hat")
        body = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        return f"\\{cmd}{{{body}}}"

    if name == "bar":
        bar_pr = _find_child(node, "barPr")
        pos = "top"
        if bar_pr is not None:
            pos_el = _find_child(bar_pr, "pos")
            if pos_el is not None:
                pos = (_get_attr(pos_el, "val") or "top").strip().lower()
        body = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        cmd = r"\underline" if pos == "bot" else r"\overline"
        return f"{cmd}{{{body}}}"

    if name == "func":
        fn_el = _find_child(node, "fName")
        e_el = _find_child(node, "e")
        fn_txt = _convert_node(fn_el).strip() if fn_el is not None else ""
        body = _convert_node(e_el).strip() if e_el is not None else ""
        # 如果 fName 是 \mathrm{sin} 形式，提取函数名还原为 \sin
        m_rm = re.fullmatch(r"\\mathrm\{([A-Za-z]+)\}", fn_txt)
        plain_fn = m_rm.group(1) if m_rm else fn_txt
        if plain_fn in _KNOWN_FUNCS:
            fn_out = f"\\{plain_fn}"
        elif plain_fn.startswith("\\"):
            fn_out = plain_fn
        elif plain_fn and plain_fn.isascii() and plain_fn.isalpha() and len(plain_fn) > 1:
            fn_out = f"\\operatorname{{{plain_fn}}}"
        else:
            fn_out = fn_txt
        if not body:
            return fn_out
        return _smart_join([fn_out, body])

    if name == "limLow":
        base = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        lim = _convert_node(_find_child(node, "lim")).strip() if _find_child(node, "lim") is not None else ""
        if base in _KNOWN_FUNCS:
            base = f"\\{base}"
        return f"{base}_{{{lim}}}"

    if name == "limUpp":
        base = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        lim = _convert_node(_find_child(node, "lim")).strip() if _find_child(node, "lim") is not None else ""
        return f"{base}^{{{lim}}}"

    if name == "groupChr":
        gc_pr = _find_child(node, "groupChrPr")
        chr_val = "⏟"
        pos = "bot"
        if gc_pr is not None:
            chr_el = _find_child(gc_pr, "chr")
            if chr_el is not None:
                chr_val = _get_attr(chr_el, "val") or chr_val
            pos_el = _find_child(gc_pr, "pos")
            if pos_el is not None:
                pos = (_get_attr(pos_el, "val") or "bot").strip().lower()
        body = _convert_node(_find_child(node, "e")).strip() if _find_child(node, "e") is not None else ""
        if chr_val in ("⏞", "\u23de"):
            return f"\\overbrace{{{body}}}"
        if chr_val in ("⏟", "\u23df"):
            return f"\\underbrace{{{body}}}"
        if chr_val in ("→", "\u2192", "\u20d7"):
            return (r"\underrightarrow" if pos == "bot" else r"\overrightarrow") + f"{{{body}}}"
        if chr_val in ("←", "\u2190"):
            return (r"\underleftarrow" if pos == "bot" else r"\overleftarrow") + f"{{{body}}}"
        return (r"\underline" if pos == "bot" else r"\overline") + f"{{{body}}}"

    # 跳过纯属性节点
    if name.endswith("Pr"):
        return ""

    return _convert_children(node)


def _convert_children(node: Any) -> str:
    parts = [_convert_node(ch) for ch in node]
    return _smart_join(parts)


def omml_to_latex(node: Any) -> str:
    """将 OMML 节点（<m:oMath> / <m:oMathPara> 或任意容器节点）递归还原为 LaTeX 字符串。"""
    if node is None:
        return ""
    res = _convert_node(node)
    # 清理多余连续空格，但保留换行与对齐符两侧规范空格
    res = re.sub(r"[ \t]{2,}", " ", res).strip()
    return res


extract_omath_latex = omml_to_latex
