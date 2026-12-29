"""出版级 PDF 排版（HTML/CSS Paged Media → Playwright）与 PDF 拆合/转图/元信息/灰度视觉审计引擎（PyMuPDF）。"""
from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import find_system_font, import_pymupdf, open_browser
import aesthetic_audit
import gbt7714
from palette import ALL_PALETTES, _parse_hex, build_poster_palette, ensure_apca_contrast, ensure_contrast_all, resolve_theme
from thesis_presets import (
    DEFAULT_DECLARATION_COPYRIGHT,
    DEFAULT_DECLARATION_ORIGINALITY,
    format_chapter_heading,
    format_numbered_label,
    is_thesis_template,
    resolve_thesis_meta,
)


_LATEX_SYMBOLS: dict[str, str] = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
    "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ",
    "upsilon": "υ", "phi": "φ", "varphi": "ϕ", "chi": "χ",
    "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ",
    "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "sum": "∑", "int": "∫", "prod": "∏",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥",
    "neq": "≠", "ne": "≠", "approx": "≈", "equiv": "≡",
    "sim": "∼", "propto": "∝", "in": "∈", "notin": "∉",
    "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩",
    "to": "→", "rightarrow": "→", "leftarrow": "←",
    "Rightarrow": "⇒", "Leftrightarrow": "⇔", "mapsto": "↦",
    "infty": "∞", "partial": "∂", "nabla": "∇",
    "cdot": "·", "cdots": "⋯", "ldots": "…", "dots": "…",
    "times": "×", "div": "÷", "pm": "±", "mp": "∓",
    "forall": "∀", "exists": "∃", "emptyset": "∅",
    "angle": "∠", "perp": "⊥", "parallel": "∥",
    "top": "⊤", "bot": "⊥", "odot": "⊙", "otimes": "⊗", "oplus": "⊕",
    "circ": "∘", "star": "⋆", "ell": "ℓ", "dagger": "†", "ddagger": "‡",
    "setminus": "∖", "mid": "∣", "Vert": "‖", "vert": "|",
    "|": "‖", "{": "{", "}": "}", "%": "%", "_": "_",
    ",": "&#x2009;", ";": "&#x2002;", "!": "",
    "quad": '<span class="math-quad">&#x2003;</span><wbr>', "qquad": '<span class="math-quad">&#x2003;&#x2003;</span><wbr>', " ": " ",
}

_BLACKBOARD_MAP: dict[str, str] = {
    "R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ", "E": "𝔼", "P": "ℙ",
    "F": "𝔽", "H": "ℍ", "K": "𝕂", "S": "𝕊", "T": "𝕋", "I": "𝕀",
}

_CALLIGRAPHIC_MAP: dict[str, str] = {
    "A": "𝒜", "B": "ℬ", "C": "𝒞", "D": "𝒟", "E": "ℰ", "F": "ℱ",
    "G": "𝒢", "H": "ℋ", "I": "ℐ", "J": "𝒥", "K": "𝒦", "L": "ℒ",
    "M": "ℳ", "N": "𝒩", "O": "𝒪", "P": "𝒫", "Q": "𝒬", "R": "ℛ",
    "S": "𝒮", "T": "𝒯", "U": "𝒰", "V": "𝒱", "W": "𝒲", "X": "𝒳",
    "Y": "𝒴", "Z": "𝒵",
}

_UPRIGHT_FUNCS = frozenset({
    "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
    "sinh", "cosh", "tanh", "log", "ln", "exp", "max", "min", "arg",
    "lim", "det", "sup", "inf", "Pr", "rank", "tr", "diag",
})


def _read_braced_group(s: str, pos: int) -> tuple[str, int] | None:
    """从 pos 处跳过空白并读取平衡花括号 {...} 内容，返回 (inner, next_pos)。"""
    n = len(s)
    while pos < n and s[pos].isspace():
        pos += 1
    if pos >= n or s[pos] != "{":
        return None
    depth = 0
    start = pos + 1
    i = pos
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] in ("{", "}"):
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
        i += 1
    return None


def _render_math_tokens(s: str) -> str:
    """递归解析已 HTML 转义的 LaTeX 数学字符串并输出离线排版 HTML。"""
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            m_cmd = re.match(r"\\([a-zA-Z]+|[{}\\|,:;!%&_ ])", s[i:])
            if not m_cmd:
                out.append(ch)
                i += 1
                continue
            cmd = m_cmd.group(1)
            next_i = i + len(m_cmd.group(0))
            if cmd in ("frac", "dfrac", "tfrac"):
                g1 = _read_braced_group(s, next_i)
                if g1 is not None:
                    g2 = _read_braced_group(s, g1[1])
                    if g2 is not None:
                        num_html = _render_math_tokens(g1[0])
                        den_html = _render_math_tokens(g2[0])
                        out.append(
                            f'<span class="math-frac">'
                            f'<span class="math-num">{num_html}</span>'
                            f'<span class="math-den">{den_html}</span>'
                            f"</span>"
                        )
                        i = g2[1]
                        continue
            elif cmd == "sqrt":
                cur = next_i
                root_idx = ""
                while cur < n and s[cur].isspace():
                    cur += 1
                if cur < n and s[cur] == "[":
                    end_br = s.find("]", cur + 1)
                    if end_br != -1:
                        root_idx = f"<sup>{_render_math_tokens(s[cur + 1 : end_br])}</sup>"
                        cur = end_br + 1
                g = _read_braced_group(s, cur)
                if g is not None:
                    out.append(
                        f'{root_idx}<span class="math-sqrt">'
                        f'<span class="math-radicand">{_render_math_tokens(g[0])}</span>'
                        f"</span>"
                    )
                    i = g[1]
                    continue
            elif cmd == "mathbb":
                g = _read_braced_group(s, next_i)
                if g is not None:
                    mapped = "".join(_BLACKBOARD_MAP.get(c, c) for c in g[0].strip())
                    out.append(f'<span class="math-rm">{mapped}</span>')
                    i = g[1]
                    continue
            elif cmd == "mathcal":
                g = _read_braced_group(s, next_i)
                if g is not None:
                    mapped = "".join(_CALLIGRAPHIC_MAP.get(c, c) for c in g[0].strip())
                    out.append(f'<span class="math-cal">{mapped}</span>')
                    i = g[1]
                    continue
                cur = next_i
                while cur < n and s[cur].isspace():
                    cur += 1
                if cur < n and s[cur].isascii() and s[cur].isalpha():
                    out.append(f'<span class="math-cal">{_CALLIGRAPHIC_MAP.get(s[cur], s[cur])}</span>')
                    i = cur + 1
                    continue
            elif cmd in ("mathrm", "text", "operatorname"):
                g = _read_braced_group(s, next_i)
                if g is not None:
                    inner = g[0] if cmd == "text" else _render_math_tokens(g[0])
                    out.append(f'<span class="math-rm">{inner}</span>')
                    i = g[1]
                    continue
            elif cmd in ("mathbf", "boldsymbol"):
                g = _read_braced_group(s, next_i)
                if g is not None:
                    out.append(f'<strong class="math-bf">{_render_math_tokens(g[0])}</strong>')
                    i = g[1]
                    continue
            elif cmd in ("hat", "widehat", "tilde", "widetilde", "vec", "bar", "overline"):
                g = _read_braced_group(s, next_i)
                inner_html = ""
                end_pos = next_i
                if g is not None:
                    inner_html = _render_math_tokens(g[0])
                    end_pos = g[1]
                else:
                    cur = next_i
                    while cur < n and s[cur].isspace():
                        cur += 1
                    if cur < n and s[cur] == "\\":
                        m_arg = re.match(r"\\([a-zA-Z]+)", s[cur:])
                        if m_arg:
                            inner_html = _render_math_tokens(m_arg.group(0))
                            end_pos = cur + len(m_arg.group(0))
                    elif cur < n:
                        inner_html = s[cur]
                        end_pos = cur + 1
                if inner_html:
                    accent_marks = {
                        "hat": "&#x02C6;",
                        "widehat": "&#x02C6;",
                        "tilde": "&#x02DC;",
                        "widetilde": "&#x02DC;",
                        "vec": "&#x2192;",
                        "bar": "&#x00AF;",
                        "overline": "&#x00AF;",
                    }
                    mark = accent_marks[cmd]
                    out.append(
                        f'<span class="math-accent">'
                        f'<span class="math-accent-mark" aria-hidden="true">{mark}</span>'
                        f'<span class="math-accent-base">{inner_html}</span>'
                        f"</span>"
                    )
                    i = end_pos
                    continue
            elif cmd in ("left", "right"):
                cur = next_i
                while cur < n and s[cur].isspace():
                    cur += 1
                if cur < n and s[cur] == ".":
                    i = cur + 1
                elif cur < n and s[cur] == "\\":
                    m_delim = re.match(r"\\([a-zA-Z]+|[{}\|])", s[cur:])
                    if m_delim:
                        d_cmd = m_delim.group(1)
                        d_map = {
                            "{": "{", "}": "}", "|": "‖",
                            "vert": "|", "Vert": "‖",
                            "langle": "⟨", "rangle": "⟩",
                            "lfloor": "⌊", "rfloor": "⌋",
                            "lceil": "⌈", "rceil": "⌉",
                        }
                        delim_ch = d_map.get(d_cmd, _LATEX_SYMBOLS.get(d_cmd, d_cmd))
                        out.append(f'<span class="math-delim">{delim_ch}</span>')
                        i = cur + len(m_delim.group(0))
                    else:
                        i = next_i
                elif cur < n and s[cur] in "()[]|/":
                    out.append(f'<span class="math-delim">{s[cur]}</span>')
                    i = cur + 1
                else:
                    i = next_i
                continue
            elif cmd in ("sum", "prod", "int"):
                sym = _LATEX_SYMBOLS[cmd]
                cur = next_i
                lower_html = ""
                upper_html = ""
                for _ in range(2):
                    tmp_cur = cur
                    while tmp_cur < n and s[tmp_cur].isspace():
                        tmp_cur += 1
                    if tmp_cur < n and s[tmp_cur] in ("_", "^"):
                        is_up = s[tmp_cur] == "^"
                        g_lim = _read_braced_group(s, tmp_cur + 1)
                        if g_lim is not None:
                            lim_html = _render_math_tokens(g_lim[0])
                            cur = g_lim[1]
                        elif tmp_cur + 1 < n and s[tmp_cur + 1] == "\\":
                            m_lcmd = re.match(r"\\([a-zA-Z]+|[{}\\|,:;!%&_ ])", s[tmp_cur + 1 :])
                            if m_lcmd:
                                lim_html = _render_math_tokens(m_lcmd.group(0))
                                cur = tmp_cur + 1 + len(m_lcmd.group(0))
                            else:
                                break
                        elif tmp_cur + 1 < n and (
                            (s[tmp_cur + 1].isascii() and s[tmp_cur + 1].isalnum())
                            or s[tmp_cur + 1] in ("*", "+", "-", "∞")
                        ):
                            lim_ch = s[tmp_cur + 1]
                            lim_html = f'<span class="m-num">{lim_ch}</span>' if lim_ch.isdigit() else lim_ch
                            cur = tmp_cur + 2
                        else:
                            break
                        if is_up:
                            upper_html = lim_html
                        else:
                            lower_html = lim_html
                    else:
                        break
                if lower_html or upper_html:
                    up_span = f'<span class="math-op-sup math-op-upper">{upper_html}</span>' if upper_html else ""
                    lo_span = f'<span class="math-op-sub math-op-lower">{lower_html}</span>' if lower_html else ""
                    out.append(f'<span class="math-bigop math-op">{up_span}<span class="math-op-sym">{sym}</span>{lo_span}</span>')
                else:
                    out.append(f'<span class="math-op-sym">{sym}</span>')
                i = cur
                continue
            elif cmd in _LATEX_SYMBOLS:
                out.append(_LATEX_SYMBOLS[cmd])
                i = next_i
                continue
            elif cmd in _UPRIGHT_FUNCS:
                out.append(f'<span class="math-rm">{cmd}</span>')
                i = next_i
                continue
            out.append(cmd)
            i = next_i
        elif ch in ("^", "_"):
            tag = "sup" if ch == "^" else "sub"
            g = _read_braced_group(s, i + 1)
            if g is not None:
                out.append(f"<{tag}>{_render_math_tokens(g[0])}</{tag}>")
                i = g[1]
            elif i + 1 < n:
                nxt = i + 1
                while nxt < n and s[nxt].isspace():
                    nxt += 1
                if nxt < n and s[nxt] == "\\":
                    m_sub = re.match(r"\\([a-zA-Z]+|[{}\\|,:;!%&_ ])", s[nxt:])
                    if m_sub:
                        tok = m_sub.group(0)
                        out.append(f"<{tag}>{_render_math_tokens(tok)}</{tag}>")
                        i = nxt + len(tok)
                        continue
                if nxt < n and (
                    (s[nxt].isascii() and s[nxt].isalnum())
                    or s[nxt] in ("*", "+", "-", "′", "†", "‡", "∞", "⊤", "⊥", "°")
                ):
                    sub_ch = s[nxt]
                    if sub_ch.isdigit():
                        sub_html = f'<span class="m-num">{sub_ch}</span>'
                    elif sub_ch == "*":
                        sub_html = "∗"
                    elif sub_ch == "-":
                        sub_html = "−"
                    else:
                        sub_html = sub_ch
                    out.append(f"<{tag}>{sub_html}</{tag}>")
                    i = nxt + 1
                else:
                    out.append(ch)
                    i += 1
            else:
                out.append(ch)
                i += 1
        elif ch == "{":
            g = _read_braced_group(s, i)
            if g is not None:
                out.append(_render_math_tokens(g[0]))
                i = g[1]
            else:
                out.append(ch)
                i += 1
        elif ch == "&":
            # 完整保留已转义的 HTML 实体（避免实体内的数字被误拆为正体常量）
            m_ent = re.match(r"&(?:#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);", s[i:])
            if m_ent:
                out.append(m_ent.group(0))
                i += len(m_ent.group(0))
            else:
                out.append(ch)
                i += 1
        elif ch.isdigit():
            # 学术排版规范：数学公式中的纯数字常量采用正体
            m_num = re.match(r"\d+(?:\.\d+)?", s[i:])
            num_tok = m_num.group(0) if m_num else ch
            out.append(f'<span class="m-num">{num_tok}</span>')
            i += len(num_tok)
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _latex_to_math_html(expr: str) -> str:
    """离线无 CDN 将 LaTeX 数学表达式转为语义化 HTML（支持分式、根号、上下标、希腊字母与常用符号）。"""
    escaped = html.escape(expr.strip().strip("$"))
    return _render_math_tokens(escaped)


_INLINE_HTML_RE = re.compile(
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


def _safe_xref_id(label: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "-", label.strip())


def _format_reference_item(ref: Any, *, style: str = "numeric") -> str:
    """将 dict 或 str 参考文献按 GB/T 7714-2015 规范格式化为学术文献字符串，杜绝打印 Python dict。"""
    if isinstance(ref, dict):
        return gbt7714.format_reference_gbt7714(ref, style=style)
    return str(ref).strip()


def _render_cite_html(
    raw_token: str,
    cite_map: dict[str, int] | None,
    *,
    bib_info: dict[str, Any] | None = None,
    bib_style: str = "numeric",
    cite_superscript: bool = False,
) -> str:
    if not cite_map:
        return html.escape(raw_token)
    inner = raw_token[1:-1]
    keys = [part.strip().lstrip("@").strip() for part in inner.split(";") if part.strip().lstrip("@").strip()]
    if not keys or not any(k in cite_map for k in keys):
        return html.escape(raw_token)
    if bib_style == "author-year" and bib_info is not None:
        known = [k for k in keys if k in cite_map]
        unknown = [k for k in keys if k not in cite_map]
        out = gbt7714.format_inline_citation(known, bib_info, output_format="html")
        if unknown:
            out += html.escape("[" + "; ".join(f"@{u}" for u in unknown) + "]")
        return out
    known = [k for k in keys if k in cite_map]
    unknown = [k for k in keys if k not in cite_map]
    if len(known) >= 2 and not unknown:
        indices = [cite_map[k] for k in known]
        compressed = gbt7714.compress_numeric_citations(indices)
        first_idx = min(indices)
        link = f'<a class="cite-link" href="#ref-{first_idx}">{html.escape(compressed)}</a>'
        return f"&#x2060;<sup>{link}</sup>" if cite_superscript else link
    chunks: list[str] = []
    for k in keys:
        if k in cite_map:
            idx = cite_map[k]
            link = f'<a class="cite-link" href="#ref-{idx}">[{idx}]</a>'
            chunks.append(f"&#x2060;<sup>{link}</sup>" if cite_superscript else link)
        else:
            chunks.append(html.escape(f"[@{k}]"))
    return "".join(chunks)


def _is_currency_math(inner: str) -> bool:
    s = inner.strip()
    if not s:
        return True
    if s[0].isdigit() and (
        " " in s
        or bool(re.fullmatch(r"\d[\d,.]*(?:\s*[-–—/]\s*\d[\d,.]*)?[-–—]?", s))
    ):
        return True
    return False


def _render_inline_html(
    text: str,
    *,
    cite_map: dict[str, int] | None = None,
    xref_map: dict[str, tuple[str, str]] | None = None,
    footnotes: dict[str, str] | None = None,
    fn_order: list[str] | None = None,
    bib_info: dict[str, Any] | None = None,
    bib_style: str = "numeric",
    cite_superscript: bool = False,
) -> str:
    """渲染段落/列表中的行内公式 $...$、行内代码 `code`、**bold**、*italic*、[@cite]、@fig:/@tab:/@eq:、[^fn] 并安全转义 HTML。"""
    parts: list[str] = []
    pos = 0
    for m in _INLINE_HTML_RE.finditer(text):
        plain_chunk = text[pos : m.start()] if m.start() > pos else ""
        if m.group("cite_tok"):
            rendered_cite = _render_cite_html(
                m.group("cite_tok"),
                cite_map,
                bib_info=bib_info,
                bib_style=bib_style,
                cite_superscript=cite_superscript,
            )
            if cite_superscript and "<sup>" in rendered_cite and plain_chunk.endswith(" "):
                plain_chunk = plain_chunk[:-1]
            if plain_chunk:
                parts.append(html.escape(plain_chunk))
            parts.append(rendered_cite)
        else:
            if plain_chunk:
                parts.append(html.escape(plain_chunk))
            if m.group("code_tok"):
                parts.append(f'<code class="inline-code">{html.escape(m.group("code_tok")[1:-1])}</code>')
            elif m.group("math_tok"):
                inner = m.group(3)
                if _is_currency_math(inner):
                    parts.append(html.escape(m.group("math_tok")))
                else:
                    parts.append(f'<span class="math-inline">{_latex_to_math_html(inner)}</span>')
            elif m.group("bold_tok"):
                parts.append(f"<strong>{html.escape(m.group('bold_tok')[2:-2])}</strong>")
            elif m.group("italic_tok"):
                parts.append(f"<em>{html.escape(m.group('italic_tok')[1:-1])}</em>")
            elif m.group("xref_tok"):
                lbl = m.group("xref_tok")
                hit = xref_map.get(lbl) if xref_map else None
                if hit is not None:
                    disp, safe_id = hit
                    disp = _dedup_xref_display(lbl, disp, text[: m.start()])
                    parts.append(f'<a class="xref-link" href="#xref-{safe_id}">{html.escape(disp)}</a>')
                else:
                    parts.append(html.escape(m.group(0)))
            elif m.group("fn_id"):
                fid = m.group("fn_id").strip()
                if footnotes and fid in footnotes and fn_order is not None:
                    if fid not in fn_order:
                        fn_order.append(fid)
                    n = fn_order.index(fid) + 1
                    parts.append(f'&#x2060;<a class="fn-ref" href="#fn-{n}"><sup>{n}</sup></a>')
                else:
                    parts.append(html.escape(m.group(0)))
        pos = m.end()
    if pos < len(text):
        parts.append(html.escape(text[pos:]))
    return "".join(parts)


def _inline_image_data_uri(img_path: Path) -> str:
    mime = mimetypes.guess_type(img_path.name)[0] or "image/png"
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


_PAGE_SIZE_RE = re.compile(
    r"^(A[3-5]|Letter|Legal|\d+(?:\.\d+)?mm\s+\d+(?:\.\d+)?mm)(?:\s+(portrait|landscape))?$",
    re.IGNORECASE,
)


def _sanitize_page_size(raw: Any) -> str:
    """严格校验 CSS @page size 白名单/正则，阻断样式注入，不合法时回退 A4。"""
    s = str(raw or "A4").strip()
    if _PAGE_SIZE_RE.fullmatch(s):
        return s
    return "A4"


def _esc_css_string(text: Any) -> str:
    """专门转义 CSS content 双引号字符串，剔除换行并拦截 </style，避免 html.escape 把 & 印成 &amp;。"""
    s = str(text or "")
    s = s.replace("\r", " ").replace("\n", " ")
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = re.sub(r"</style", r"<\\/style", s, flags=re.IGNORECASE)
    return s


def _int_to_roman(n: int) -> str:
    """将正整数转为标准大写罗马数字（1->I, 2->II, 4->IV, 9->IX, 10->X, ...）。"""
    val = int(n)
    if val <= 0:
        return str(val)
    numerals = (
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
        (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
        (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    )
    out: list[str] = []
    for k, sym in numerals:
        while val >= k:
            out.append(sym)
            val -= k
    return "".join(out)


def _resolve_cv_highlight_names_html(spec: dict[str, Any]) -> list[str]:
    """解析学术简历 HTML 需自动加粗的本人姓名列表（与 latex_builder.py 共享字段约定）。"""
    raw = spec.get("highlight_author")
    names: list[str] = []
    if isinstance(raw, str) and raw.strip():
        names.append(raw.strip())
    elif isinstance(raw, (list, tuple)):
        for item in raw:
            s = str(item or "").strip()
            if s and s not in names:
                names.append(s)
    if not names:
        fallback = str(spec.get("name") or "").strip()
        if fallback:
            names.append(fallback)
    return sorted(names, key=len, reverse=True)


def _highlight_author_html(authors_val: Any, highlight_names: list[str]) -> str:
    """将论文作者中的本人中英文姓名自动包裹为 <strong>...</strong>。"""
    if isinstance(authors_val, (list, tuple)):
        raw = ", ".join(str(a).strip() for a in authors_val if str(a).strip())
    else:
        raw = str(authors_val or "").strip()
    if not raw:
        return ""
    if not highlight_names:
        return html.escape(raw)

    patterns: list[str] = []
    for nm in highlight_names:
        esc = re.escape(nm)
        if re.match(r"^[A-Za-z]", nm):
            esc = r"(?<![A-Za-z])" + esc
        if re.search(r"[A-Za-z]$", nm):
            esc = esc + r"(?![A-Za-z])"
        patterns.append(esc)
    rx = re.compile("|".join(patterns))

    out: list[str] = []
    pos = 0
    for m in rx.finditer(raw):
        if m.start() > pos:
            out.append(html.escape(raw[pos : m.start()]))
        out.append(f"<strong>{html.escape(m.group(0))}</strong>")
        pos = m.end()
    if pos < len(raw):
        out.append(html.escape(raw[pos:]))
    return "".join(out)


def build_academic_cv_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
) -> str:
    """将单源学术简历 JSON 渲染为零 CDN、双模式/打印友好的出版级 A4 HTML（与 LaTeX academic-cv 同源）。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", json.dumps(spec, ensure_ascii=False)))
    use_bilingual = has_cjk and str(spec.get("lang") or "").strip().lower() != "en"
    custom_titles = spec.get("section_titles") if isinstance(spec.get("section_titles"), dict) else {}

    def _sec_title(key: str, zh: str, en: str) -> str:
        if key in custom_titles and str(custom_titles[key]).strip():
            return html.escape(str(custom_titles[key]))
        return html.escape(f"{zh} · {en}" if use_bilingual else en)

    cv_name = html.escape(str(spec.get("name") or spec.get("title") or "Academic CV"))
    cv_pos = html.escape(str(spec.get("position") or spec.get("subtitle") or ""))
    cv_affil = html.escape(str(spec.get("affiliation") or ""))
    cv_updated = _esc_css_string(str(spec.get("updated") or spec.get("date") or ""))

    contact = spec.get("contact") if isinstance(spec.get("contact"), dict) else {}
    contact_items: list[str] = []
    if contact.get("email"):
        em = str(contact["email"]).strip()
        contact_items.append(f'<span><b>Email:</b> <a href="mailto:{html.escape(em)}">{html.escape(em)}</a></span>')
    if contact.get("orcid"):
        orc = str(contact["orcid"]).strip()
        orc_url = orc if orc.startswith(("http://", "https://")) else f"https://orcid.org/{orc}"
        contact_items.append(f'<span><b>ORCID:</b> <a href="{html.escape(orc_url)}">{html.escape(orc)}</a></span>')
    if contact.get("github"):
        gh = str(contact["github"]).strip()
        gh_url = gh if gh.startswith(("http://", "https://")) else f"https://github.com/{gh.lstrip('@')}"
        contact_items.append(f'<span><b>GitHub:</b> <a href="{html.escape(gh_url)}">{html.escape(gh)}</a></span>')
    if contact.get("scholar"):
        sc = str(contact["scholar"]).strip()
        if sc.startswith(("http://", "https://")):
            contact_items.append(f'<span><b>Scholar:</b> <a href="{html.escape(sc)}">Google Scholar</a></span>')
        else:
            contact_items.append(f"<span><b>Scholar:</b> {html.escape(sc)}</span>")
    if contact.get("website"):
        wb = str(contact["website"]).strip()
        wb_url = wb if wb.startswith(("http://", "https://")) else f"https://{wb}"
        wb_lbl = re.sub(r"^https?://", "", wb).rstrip("/")
        contact_items.append(f'<span><b>Web:</b> <a href="{html.escape(wb_url)}">{html.escape(wb_lbl)}</a></span>')
    if contact.get("phone"):
        contact_items.append(f"<span><b>Tel:</b> {html.escape(str(contact['phone']))}</span>")
    if contact.get("location"):
        contact_items.append(f"<span>{html.escape(str(contact['location']))}</span>")

    blocks: list[str] = []
    hdr_html = [f'<header class="cv-header"><h1>{cv_name}</h1>']
    if cv_pos:
        hdr_html.append(f'<div class="cv-position">{cv_pos}</div>')
    if cv_affil:
        hdr_html.append(f'<div class="cv-affil">{cv_affil}</div>')
    if contact_items:
        hdr_html.append('<div class="cv-contact">' + ' <span class="sep">&middot;</span> '.join(contact_items) + "</div>")
    hdr_html.append("</header>")
    blocks.append("\n".join(hdr_html))

    ri_raw = spec.get("research_interests")
    summary_raw = spec.get("summary") or spec.get("abstract")
    if ri_raw or summary_raw:
        intro_parts: list[str] = ['<section class="cv-intro">']
        if ri_raw:
            ri_txt = " · ".join(html.escape(str(x)) for x in ri_raw) if isinstance(ri_raw, list) else html.escape(str(ri_raw))
            ri_lbl = "研究方向：" if use_bilingual else "Research Interests: "
            intro_parts.append(f'<p class="cv-interests"><strong>{ri_lbl}</strong>{ri_txt}</p>')
        if summary_raw:
            intro_parts.append(f'<p class="cv-summary">{html.escape(str(summary_raw))}</p>')
        intro_parts.append("</section>")
        blocks.append("\n".join(intro_parts))

    edu_list = spec.get("education") or []
    if isinstance(edu_list, list) and edu_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("education", "教育背景", "Education")}</h2>']
        for item in edu_list:
            if not isinstance(item, dict):
                sec_parts.append(f"<p>{html.escape(str(item))}</p>")
                continue
            inst = html.escape(str(item.get("institution") or item.get("school") or ""))
            deg = html.escape(str(item.get("degree") or ""))
            field = html.escape(str(item.get("field") or item.get("major") or ""))
            period = html.escape(str(item.get("period") or item.get("dates") or item.get("year") or ""))
            loc = html.escape(str(item.get("location") or ""))
            left = f"<strong>{inst}</strong>" if inst else ""
            if deg:
                left = f"{left} — {deg}" if left else f"<strong>{deg}</strong>"
            if field:
                left = f"{left}（{field}）" if use_bilingual else f"{left}, {field}"
            right = " | ".join(x for x in (loc, period) if x)
            sec_parts.append(f'<div class="cv-entry"><div class="cv-row"><span class="cv-left">{left}</span><span class="cv-right">{right}</span></div>')
            meta_bits: list[str] = []
            if item.get("advisor"):
                meta_bits.append(("导师：" if use_bilingual else "Advisor: ") + html.escape(str(item["advisor"])))
            if item.get("gpa"):
                meta_bits.append("GPA: " + html.escape(str(item["gpa"])))
            if item.get("thesis"):
                meta_bits.append(("学位论文：" if use_bilingual else "Thesis: ") + html.escape(str(item["thesis"])))
            if meta_bits:
                sec_parts.append(f'<div class="cv-meta">{" · ".join(meta_bits)}</div>')
            details = item.get("details") or item.get("highlights") or []
            if isinstance(details, list) and details:
                lis = "".join(f"<li>{html.escape(str(d))}</li>" for d in details if str(d).strip())
                if lis:
                    sec_parts.append(f'<ul class="cv-list">{lis}</ul>')
            sec_parts.append("</div>")
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    exp_list = spec.get("experience") or spec.get("appointments") or []
    if isinstance(exp_list, list) and exp_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("experience", "学术任职与研究经历", "Academic Appointments & Experience")}</h2>']
        for item in exp_list:
            if not isinstance(item, dict):
                sec_parts.append(f"<p>{html.escape(str(item))}</p>")
                continue
            role = html.escape(str(item.get("role") or item.get("title") or item.get("position") or ""))
            org = html.escape(str(item.get("organization") or item.get("institution") or item.get("company") or ""))
            period = html.escape(str(item.get("period") or item.get("dates") or ""))
            loc = html.escape(str(item.get("location") or ""))
            left = f"<strong>{role}</strong>" if role else ""
            if org:
                left = f"{left}, {org}" if left else f"<strong>{org}</strong>"
            right = " | ".join(x for x in (loc, period) if x)
            sec_parts.append(f'<div class="cv-entry"><div class="cv-row"><span class="cv-left">{left}</span><span class="cv-right">{right}</span></div>')
            if item.get("summary"):
                sec_parts.append(f'<div class="cv-meta">{html.escape(str(item["summary"]))}</div>')
            bullets = item.get("highlights") or item.get("bullets") or []
            if isinstance(bullets, list) and bullets:
                lis = "".join(f"<li>{html.escape(str(b))}</li>" for b in bullets if str(b).strip())
                if lis:
                    sec_parts.append(f'<ul class="cv-list">{lis}</ul>')
            sec_parts.append("</div>")
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    grants_list = spec.get("grants") or spec.get("funding") or []
    if isinstance(grants_list, list) and grants_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("grants", "科研基金与项目", "Grants & Funding")}</h2>']
        for item in grants_list:
            if not isinstance(item, dict):
                sec_parts.append(f"<p>{html.escape(str(item))}</p>")
                continue
            gtitle = html.escape(str(item.get("title") or item.get("name") or ""))
            funder = html.escape(str(item.get("funder") or item.get("agency") or item.get("sponsor") or ""))
            role = html.escape(str(item.get("role") or ""))
            amount = html.escape(str(item.get("amount") or item.get("budget") or ""))
            period = html.escape(str(item.get("period") or item.get("dates") or item.get("year") or ""))
            gid = html.escape(str(item.get("grant_id") or item.get("number") or ""))
            left = f"<strong>{gtitle}</strong>" + (f' <span class="cv-meta-inline">({gid})</span>' if gid else "")
            sec_parts.append(f'<div class="cv-entry"><div class="cv-row"><span class="cv-left">{left}</span><span class="cv-right">{period}</span></div>')
            sub_bits = [x for x in (funder, role, amount) if x]
            if sub_bits:
                sec_parts.append(f'<div class="cv-meta">{" · ".join(sub_bits)}</div>')
            sec_parts.append("</div>")
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    pubs_list = spec.get("publications") or []
    if isinstance(pubs_list, list) and pubs_list:
        highlight_names = _resolve_cv_highlight_names_html(spec)
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("publications", "代表性学术论文", "Selected Publications")}</h2>']
        for idx, pub in enumerate(pubs_list, start=1):
            if not isinstance(pub, dict):
                pub_html = _highlight_author_html(pub, highlight_names)
                sec_parts.append(f'<div class="cv-pub"><span class="cv-pub-idx">[{idx}]</span> <span class="cv-pub-body pub-authors">{pub_html}</span></div>')
                continue
            authors_html = _highlight_author_html(pub.get("authors") or "", highlight_names)
            year = html.escape(str(pub.get("year") or ""))
            raw_ptitle = str(pub.get("title") or "")
            ptitle = html.escape(raw_ptitle)
            venue = html.escape(str(pub.get("venue") or pub.get("journal") or pub.get("booktitle") or ""))
            tag = html.escape(str(pub.get("tag") or pub.get("badge") or ""))
            doi_raw = str(pub.get("doi") or "").strip()
            url_raw = str(pub.get("url") or "").strip()
            note = html.escape(str(pub.get("note") or ""))

            parts: list[str] = []
            if authors_html:
                parts.append(f'<span class="pub-authors">{authors_html}</span>' + (f" ({year})." if year else "."))
            elif year:
                parts.append(f"({year}).")
            if ptitle:
                parts.append(f"《{ptitle}》." if re.search(r"[\u4e00-\u9fff]", raw_ptitle) else f"&ldquo;{ptitle}.&rdquo;")
            if venue:
                parts.append(f"<em><strong>{venue}</strong></em>.")
            if tag:
                parts.append(f'<span class="cv-badge">{tag}</span>')
            if doi_raw:
                doi_url = doi_raw if doi_raw.startswith(("http://", "https://")) else f"https://doi.org/{doi_raw}"
                parts.append(f'<a class="cv-doi" href="{html.escape(doi_url)}">DOI: {html.escape(doi_raw)}</a>')
            elif url_raw:
                parts.append(f'<a class="cv-doi" href="{html.escape(url_raw)}">[Link]</a>')
            if note:
                parts.append(f'<span class="cv-meta-inline">({note})</span>')
            sec_parts.append(f'<div class="cv-pub"><span class="cv-pub-idx">[{idx}]</span> <span class="cv-pub-body">{" ".join(parts)}</span></div>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    honors_list = spec.get("honors") or spec.get("awards") or []
    if isinstance(honors_list, list) and honors_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("honors", "荣誉与奖励", "Honors & Awards")}</h2>']
        for item in honors_list:
            if not isinstance(item, dict):
                sec_parts.append(f'<div class="cv-row"><span>{html.escape(str(item))}</span></div>')
                continue
            htitle = html.escape(str(item.get("title") or item.get("name") or ""))
            issuer = html.escape(str(item.get("issuer") or item.get("organization") or ""))
            year = html.escape(str(item.get("year") or item.get("date") or ""))
            note = html.escape(str(item.get("note") or ""))
            left = f"<strong>{htitle}</strong>" + (f" — {issuer}" if issuer else "") + (f" ({note})" if note else "")
            sec_parts.append(f'<div class="cv-row cv-compact"><span class="cv-left">{left}</span><span class="cv-right">{year}</span></div>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    service_list = spec.get("service") or []
    skills_raw = spec.get("skills")
    if (isinstance(service_list, list) and service_list) or skills_raw:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("service_skills", "学术服务与专业技能", "Academic Service & Skills")}</h2>']
        if isinstance(service_list, list):
            for item in service_list:
                if isinstance(item, dict):
                    role = html.escape(str(item.get("role") or ""))
                    venue = html.escape(str(item.get("venue") or item.get("organization") or ""))
                    period = html.escape(str(item.get("period") or item.get("year") or ""))
                    left = f"<strong>{role}</strong>: {venue}" if role and venue else (f"<strong>{role}</strong>" if role else venue)
                    sec_parts.append(f'<div class="cv-row cv-compact"><span class="cv-left">{left}</span><span class="cv-right">{period}</span></div>')
                else:
                    sec_parts.append(f'<div class="cv-compact">{html.escape(str(item))}</div>')
        if isinstance(skills_raw, dict):
            for cat, vals in skills_raw.items():
                val_str = ", ".join(html.escape(str(v)) for v in vals) if isinstance(vals, list) else html.escape(str(vals))
                sec_parts.append(f'<div class="cv-compact"><strong>{html.escape(str(cat))}:</strong> {val_str}</div>')
        elif isinstance(skills_raw, list):
            for item in skills_raw:
                if isinstance(item, dict):
                    cat = html.escape(str(item.get("category") or item.get("name") or ""))
                    vals = item.get("items") or item.get("values") or []
                    val_str = ", ".join(html.escape(str(v)) for v in vals) if isinstance(vals, list) else html.escape(str(vals))
                    sec_parts.append(f'<div class="cv-compact"><strong>{cat}:</strong> {val_str}</div>')
                else:
                    sec_parts.append(f'<div class="cv-compact">{html.escape(str(item))}</div>')
        elif isinstance(skills_raw, str) and skills_raw.strip():
            sec_parts.append(f'<div class="cv-compact">{html.escape(skills_raw)}</div>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    for sec in spec.get("sections", []):
        if not isinstance(sec, dict):
            continue
        sec_parts = ['<section class="cv-sec">']
        if sec.get("heading"):
            sec_parts.append(f'<h2>{html.escape(str(sec["heading"]))}</h2>')
        for p in sec.get("paragraphs", []):
            sec_parts.append(f"<p>{html.escape(str(p))}</p>")
        if sec.get("bullets"):
            lis = "".join(f"<li>{html.escape(str(b))}</li>" for b in sec["bullets"])
            sec_parts.append(f'<ul class="cv-list">{lis}</ul>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    accent = theme["accent"]
    accent_dark = theme["accent_scale"]["700"]
    accent_soft = theme["accent_scale"]["100"]
    ink = theme["ink"]
    bg = theme["bg"]
    muted = theme["semantic"]["text_secondary"]
    border = theme["semantic"]["border_subtle"]
    foot_l_css = f'content: "{cv_updated}"; font-size: 8.5pt; color: {muted};' if cv_updated else 'content: "";'

    return f"""<!DOCTYPE html>
<html lang="{'zh-CN' if has_cjk else 'en'}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{cv_name} — Academic CV</title>
<style>
  :root {{
    --cv-bg: {bg};
    --cv-surface: #FFFFFF;
    --cv-ink: {ink};
    --cv-muted: {muted};
    --cv-accent: {accent};
    --cv-accent-dark: {accent_dark};
    --cv-accent-soft: {accent_soft};
    --cv-border: {border};
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --cv-bg: #12151B;
      --cv-surface: #181C24;
      --cv-ink: #E6EAF0;
      --cv-muted: #A3AEC0;
      --cv-accent: {accent};
      --cv-accent-dark: #93C5FD;
      --cv-accent-soft: #1E293B;
      --cv-border: #2C3545;
    }}
    .pub-authors strong {{
      color: #FFFFFF;
    }}
  }}
  @page {{
    size: A4;
    margin: 14mm 16mm 15mm 16mm;
    @bottom-left {{ {foot_l_css} }}
    @bottom-center {{
      content: "Page " counter(page) " / " counter(pages);
      font-size: 8.5pt;
      color: {muted};
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 0;
    background: var(--cv-bg);
    color: var(--cv-ink);
    font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "Georgia", "Times New Roman", "PingFang SC", "Microsoft YaHei", serif;
    font-size: 9.8pt;
    line-height: 1.45;
  }}
  .cv-page {{
    max-width: 210mm;
    margin: 0 auto;
    padding: 14mm 16mm;
    background: var(--cv-surface);
  }}
  .cv-header {{
    text-align: center;
    padding-bottom: 8pt;
    border-bottom: 1.4pt solid var(--cv-accent);
    margin-bottom: 10pt;
  }}
  .cv-header h1 {{
    margin: 0 0 3pt;
    font-size: 19pt;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: var(--cv-ink);
  }}
  .cv-position {{
    font-size: 10.5pt;
    color: var(--cv-accent-dark);
    font-weight: 600;
  }}
  .cv-affil {{
    font-size: 9.2pt;
    color: var(--cv-muted);
    margin-top: 2pt;
  }}
  .cv-contact {{
    margin-top: 5pt;
    font-size: 8.6pt;
    color: var(--cv-ink);
    line-height: 1.5;
  }}
  .cv-contact a, .cv-doi {{
    color: var(--cv-accent-dark);
    text-decoration: none;
  }}
  .cv-contact .sep {{
    margin: 0 4pt;
    color: var(--cv-muted);
  }}
  .cv-intro {{
    margin-bottom: 8pt;
    font-size: 9.2pt;
  }}
  .cv-interests, .cv-summary {{
    margin: 2pt 0;
  }}
  .cv-sec {{
    margin-top: 9pt;
  }}
  .cv-sec h2 {{
    margin: 0 0 5pt;
    padding-bottom: 2pt;
    font-size: 11.2pt;
    font-weight: 700;
    color: var(--cv-accent-dark);
    border-bottom: 0.8pt solid var(--cv-accent);
    break-after: avoid;
    page-break-after: avoid;
  }}
  .cv-entry {{
    margin-bottom: 5.5pt;
    break-inside: avoid;
  }}
  .cv-row {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 10pt;
  }}
  .cv-right {{
    font-size: 8.8pt;
    color: var(--cv-muted);
    white-space: nowrap;
  }}
  .cv-meta, .cv-meta-inline {{
    font-size: 8.8pt;
    color: var(--cv-muted);
  }}
  .cv-list {{
    margin: 2pt 0 0 15pt;
    padding: 0;
    font-size: 9.1pt;
  }}
  .cv-list li {{
    margin-bottom: 1.5pt;
  }}
  .cv-pub {{
    display: flex;
    gap: 5pt;
    margin-bottom: 4pt;
    font-size: 9.2pt;
    break-inside: avoid;
  }}
  .cv-pub-idx {{
    font-weight: 700;
    color: var(--cv-accent-dark);
    min-width: 18pt;
  }}
  .pub-authors strong {{
    font-family: 'Segoe UI', 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
    font-weight: 800;
    color: #0B1220;
    border-bottom: 1.5px solid var(--cv-accent);
    padding-bottom: 0.5px;
  }}
  .cv-badge {{
    display: inline-block;
    padding: 0.5pt 4pt;
    border-radius: 2pt;
    background: var(--cv-accent-soft);
    color: var(--cv-accent-dark);
    font-size: 8pt;
    font-weight: 700;
    margin: 0 2pt;
  }}
  .cv-compact {{
    font-size: 9.2pt;
    margin-bottom: 2.5pt;
  }}
  @media print {{
    :root {{
      --cv-bg: #FFFFFF;
      --cv-surface: #FFFFFF;
      --cv-ink: {ink};
      --cv-muted: {muted};
      --cv-accent: {accent};
      --cv-accent-dark: {accent_dark};
      --cv-accent-soft: {accent_soft};
      --cv-border: {border};
    }}
    body {{ background: #FFFFFF; }}
    .cv-page {{ max-width: none; padding: 0; margin: 0; }}
    .pub-authors strong {{ color: #0B1220; }}
  }}
</style>
</head>
<body>
<main class="cv-page">
{chr(10).join(blocks)}
</main>
</body>
</html>"""


def build_rebuttal_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
) -> str:
    """将审稿意见逐条回复信 JSON 渲染为零 CDN、双模式/A4 打印友好的出版级 HTML（与 LaTeX rebuttal 同源）。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    blind_mode = str(spec.get("blind_mode") or "single-blind").strip().lower()
    is_double_blind = blind_mode in ("double-blind", "double", "anonymous", "blind")

    title = html.escape(str(spec.get("title") or "Point-by-Point Response to Reviewers"))
    ms_id = html.escape(str(spec.get("manuscript_id") or ""))
    journal = html.escape(str(spec.get("journal") or ""))
    date_str = html.escape(str(spec.get("date") or ""))
    authors_raw = spec.get("authors") or spec.get("author") or []
    if is_double_blind:
        authors_str = "Anonymous Authors"
        affil_str = ""
    else:
        authors_str = (
            ", ".join(str(a).strip() for a in authors_raw if str(a).strip())
            if isinstance(authors_raw, list)
            else str(authors_raw or "").strip()
        )
        affil_str = str(spec.get("affiliation") or "").strip()

    meta_items: list[str] = []
    if journal:
        meta_items.append(f"<span><strong>Journal / Venue:</strong> {journal}</span>")
    if ms_id:
        meta_items.append(f"<span><strong>Manuscript ID:</strong> {ms_id}</span>")
    if date_str:
        meta_items.append(f"<span><strong>Date:</strong> {date_str}</span>")
    meta_items.append(
        f'<span class="blind-badge">{"Double-Blind (Anonymized)" if is_double_blind else "Single-Blind"}</span>'
    )

    body_blocks: list[str] = [
        '<header class="reb-header">',
        '<div class="reb-eyebrow">POINT-BY-POINT RESPONSE TO REVIEWERS</div>',
        f"<h1>{title}</h1>",
        f'<div class="reb-meta">{" &middot; ".join(meta_items)}</div>',
    ]
    if authors_str:
        body_blocks.append(f'<div class="reb-authors">{html.escape(authors_str)}</div>')
    if affil_str:
        body_blocks.append(f'<div class="reb-affil">{html.escape(affil_str)}</div>')
    body_blocks.append("</header>")

    cover_raw = spec.get("cover_letter")
    if cover_raw:
        cover_paras = cover_raw if isinstance(cover_raw, list) else [p.strip() for p in str(cover_raw).split("\n\n") if p.strip()]
        cover_html = "".join(f"<p>{html.escape(str(p))}</p>" for p in cover_paras)
        body_blocks.append(f'<section class="reb-sec"><h2>Cover Letter to the Editor</h2>{cover_html}</section>')

    reviewers = spec.get("reviewers") if isinstance(spec.get("reviewers"), list) else []
    index_rows: list[str] = []
    for r_i, rev in enumerate(reviewers, start=1):
        if not isinstance(rev, dict):
            continue
        r_name = str(rev.get("name") or f"Reviewer {r_i}")
        for p_i, pt in enumerate(rev.get("points") or [], start=1):
            if not isinstance(pt, dict):
                continue
            pid = html.escape(str(pt.get("id") or f"R{r_i}.C{p_i}"))
            loc = html.escape(str(pt.get("location") or "—"))
            st = html.escape(str(pt.get("status") or "Revised"))
            index_rows.append(
                f"<tr><td><strong>{pid}</strong></td><td>{html.escape(r_name)}</td><td>{loc}</td>"
                f'<td><span class="status-pill">{st}</span></td></tr>'
            )

    if index_rows:
        body_blocks.append(
            '<section class="reb-sec"><h2>Summary of Revisions</h2>'
            '<table class="reb-table"><thead><tr>'
            "<th>Point ID</th><th>Reviewer</th><th>Location in Manuscript</th><th>Status</th>"
            f"</tr></thead><tbody>{''.join(index_rows)}</tbody></table></section>"
        )

    for r_i, rev in enumerate(reviewers, start=1):
        if not isinstance(rev, dict):
            continue
        r_name = html.escape(str(rev.get("name") or f"Reviewer {r_i}"))
        sec_parts = [f'<section class="reb-sec"><h2>Response to {r_name}</h2>']
        if rev.get("summary"):
            sec_parts.append(f'<p class="reb-summary">{html.escape(str(rev["summary"]))}</p>')
        for p_i, pt in enumerate(rev.get("points") or [], start=1):
            if not isinstance(pt, dict):
                continue
            pid = html.escape(str(pt.get("id") or f"R{r_i}.C{p_i}"))
            loc = html.escape(str(pt.get("location") or "").strip())
            st = html.escape(str(pt.get("status") or "Revised").strip())
            comment = html.escape(str(pt.get("comment") or ""))
            response = html.escape(str(pt.get("response") or ""))
            revision = html.escape(str(pt.get("revision") or ""))

            loc_html = f'<span class="reb-loc">{loc}</span>' if loc else ""
            sec_parts.append('<article class="reb-point">')
            sec_parts.append(
                '<div class="reb-comment-box">'
                f'<div class="reb-box-head"><span>Comment {pid}</span>'
                f'<div>{loc_html}<span class="status-pill">{st}</span></div></div>'
                f"<p>{comment}</p></div>"
            )
            if response:
                sec_parts.append(
                    f'<div class="reb-response"><strong>Author Response:</strong> {response}</div>'
                )
            if revision:
                rev_lbl = f"Revised Manuscript Excerpt ({loc})" if loc else "Revised Manuscript Excerpt"
                sec_parts.append(
                    '<div class="reb-revision-box">'
                    f'<div class="reb-rev-head">{rev_lbl}</div>'
                    f"<p>{revision}</p></div>"
                )
            sec_parts.append("</article>")
        sec_parts.append("</section>")
        body_blocks.append("\n".join(sec_parts))

    accent = theme["accent"]
    accent_dark = theme["semantic"].get("accent_dark", accent)
    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    border = theme["semantic"].get("border_subtle", "#CBD5E1")
    running_hdr = _esc_css_string(str(spec.get("title") or "Response to Reviewers")[:44])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{
  --reb-bg: #ffffff;
  --reb-ink: {ink};
  --reb-muted: {muted};
  --reb-accent: {accent};
  --reb-accent-dark: {accent_dark};
  --reb-border: {border};
  --reb-comment-bar: #4A6B8A;
  --reb-comment-bg: #F3F6FA;
  --reb-revision-bar: #B85D3B;
  --reb-revision-bg: #FBF5F2;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --reb-bg: #12151B;
    --reb-ink: #E8ECF2;
    --reb-muted: #A4B0C0;
    --reb-border: #2C3442;
    --reb-comment-bar: #7FA5C8;
    --reb-comment-bg: #1A222E;
    --reb-revision-bar: #D98566;
    --reb-revision-bg: #271D1A;
  }}
}}
@page {{
  size: A4;
  margin: 20mm 20mm 21mm 20mm;
  @top-right {{ content: "{running_hdr}"; font-size: 8pt; color: #64748b; }}
  @bottom-center {{ content: "Page " counter(page); font-size: 8.5pt; color: #64748b; }}
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--reb-bg);
  color: var(--reb-ink);
  font-family: 'Noto Serif SC', 'Source Han Serif SC', Georgia, 'Times New Roman', serif;
  font-size: 10.2pt;
  line-height: 1.58;
}}
.reb-page {{
  max-width: 820px;
  margin: 0 auto;
  padding: 26px 28px 42px;
}}
.reb-header {{
  text-align: center;
  padding-bottom: 12pt;
  border-bottom: 1.4pt solid var(--reb-accent);
  margin-bottom: 16pt;
}}
.reb-eyebrow {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.4pt;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--reb-accent-dark);
  margin-bottom: 5pt;
}}
.reb-header h1 {{
  margin: 0 0 6pt;
  font-size: 15.5pt;
  line-height: 1.3;
  color: var(--reb-ink);
}}
.reb-meta {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.6pt;
  color: var(--reb-muted);
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8pt;
  align-items: center;
}}
.reb-authors {{
  margin-top: 6pt;
  font-size: 9.8pt;
  font-weight: 600;
}}
.reb-affil {{
  margin-top: 2pt;
  font-size: 8.8pt;
  color: var(--reb-muted);
}}
.blind-badge, .status-pill {{
  display: inline-block;
  padding: 1.5pt 6pt;
  border-radius: 3pt;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 7.8pt;
  font-weight: 600;
  background: var(--reb-comment-bg);
  color: var(--reb-accent-dark);
  border: 0.6pt solid var(--reb-border);
}}
.reb-sec {{
  margin-top: 14pt;
}}
.reb-sec h2 {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 11.4pt;
  color: var(--reb-accent-dark);
  margin: 0 0 7pt;
  padding-bottom: 3pt;
  border-bottom: 0.8pt solid var(--reb-accent);
  break-after: avoid;
}}
.reb-table {{
  width: 100%;
  border-collapse: collapse;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.8pt;
  margin-bottom: 10pt;
  border-top: 1.2pt solid var(--reb-ink);
  border-bottom: 1.2pt solid var(--reb-ink);
}}
.reb-table th {{
  text-align: left;
  padding: 5pt 6pt;
  border-bottom: 0.7pt solid var(--reb-ink);
  font-weight: 700;
}}
.reb-table td {{
  padding: 4.5pt 6pt;
  vertical-align: top;
}}
.reb-point {{
  margin: 10pt 0 13pt;
  break-inside: avoid;
}}
.reb-comment-box {{
  border-left: 3pt solid var(--reb-comment-bar);
  background: var(--reb-comment-bg);
  padding: 7pt 10pt;
  margin-bottom: 6pt;
}}
.reb-box-head {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8pt;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.6pt;
  font-weight: 700;
  color: var(--reb-comment-bar);
  margin-bottom: 4pt;
}}
.reb-loc {{
  font-weight: 500;
  color: var(--reb-muted);
  margin-right: 6pt;
}}
.reb-comment-box p, .reb-revision-box p {{
  margin: 0;
}}
.reb-response {{
  margin: 5pt 0 6pt;
}}
.reb-revision-box {{
  border-left: 3pt solid var(--reb-revision-bar);
  background: var(--reb-revision-bg);
  padding: 7pt 10pt;
  font-style: italic;
}}
.reb-rev-head {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-style: normal;
  font-size: 8.3pt;
  font-weight: 700;
  color: var(--reb-revision-bar);
  margin-bottom: 3pt;
}}
@media print {{
  body {{ background: #ffffff; color: #111827; }}
  .reb-page {{ max-width: none; padding: 0; }}
}}
</style>
</head>
<body>
<main class="reb-page">
{"".join(body_blocks)}
</main>
</body>
</html>"""


def build_beamer_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
) -> str:
    """将学术答辩 Beamer 规范渲染为 16:9 宽屏离线 HTML（@page 254mm × 142.875mm，支持封面/章节/两栏/公式/三线表）。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    ink = theme["ink"]
    bg = theme["bg"]
    accent = theme["accent"]
    accent_dark = theme["semantic"].get("accent_dark", accent)
    muted = theme["semantic"].get("text_secondary", "#475569")
    border = theme["semantic"].get("border_subtle", "#CBD5E1")
    root_dir = base_dir or Path.cwd()

    def _resolve_img_src(raw_p: Any) -> str:
        s = str(raw_p or "").strip()
        if not s:
            return ""
        cand = Path(s)
        if not cand.is_absolute():
            cand = root_dir / cand
        if cand.is_file():
            return _inline_image_data_uri(cand)
        return html.escape(s)

    def _fmt_inline(text: Any) -> str:
        return _render_inline_html(str(text or ""))

    def _fmt_table_html(tbl: dict[str, Any]) -> str:
        headers = [str(h) for h in (tbl.get("headers") or tbl.get("columns") or [])]
        rows = tbl.get("rows") or []
        if not headers and rows:
            headers = [f"Col {i + 1}" for i in range(len(rows[0]))]
        if not headers:
            return ""
        cap = str(tbl.get("caption") or tbl.get("title") or "").strip()
        parts: list[str] = []
        if cap:
            parts.append(f'<div class="tbl-cap">{_fmt_inline(cap)}</div>')
        parts.append('<table class="academic-tbl"><thead><tr>')
        for h in headers:
            parts.append(f"<th>{_fmt_inline(h)}</th>")
        parts.append("</tr></thead><tbody>")
        for row in rows:
            if isinstance(row, (list, tuple)):
                parts.append("<tr>" + "".join(f"<td>{_fmt_inline(c)}</td>" for c in row[: len(headers)]) + "</tr>")
        parts.append("</tbody></table>")
        note = str(tbl.get("note") or "").strip()
        if note:
            parts.append(f'<div class="tbl-note">{_fmt_inline(note)}</div>')
        return "".join(parts)

    def _fmt_col_html(col: Any) -> str:
        if isinstance(col, str):
            return f"<p>{_fmt_inline(col)}</p>"
        if isinstance(col, list):
            return "<ul>" + "".join(f"<li>{_fmt_inline(b)}</li>" for b in col) + "</ul>"
        if not isinstance(col, dict):
            return ""
        parts: list[str] = []
        if col.get("title") or col.get("heading"):
            parts.append(f'<h3>{_fmt_inline(col.get("title") or col.get("heading"))}</h3>')
        for p in col.get("paragraphs") or []:
            parts.append(f"<p>{_fmt_inline(p)}</p>")
        bullets = col.get("bullets") or col.get("items") or []
        if bullets:
            parts.append("<ul>" + "".join(f"<li>{_fmt_inline(b)}</li>" for b in bullets) + "</ul>")
        eq = col.get("equation") or col.get("math")
        if eq:
            parts.append(f'<div class="eq-box">{_latex_to_math_html(str(eq).strip().strip("$"))}</div>')
        callout = col.get("callout") or col.get("theorem")
        if callout:
            if isinstance(callout, dict):
                ct = str(callout.get("title") or "Key Insight")
                cb = str(callout.get("body") or callout.get("text") or "")
            else:
                ct, cb = "Key Insight", str(callout)
            parts.append(f'<div class="callout"><div class="callout-title">{html.escape(ct)}</div><div>{_fmt_inline(cb)}</div></div>')
        if isinstance(col.get("table"), dict):
            parts.append(_fmt_table_html(col["table"]))
        fig = col.get("figure") or col.get("image")
        if fig:
            if isinstance(fig, dict):
                src = _resolve_img_src(fig.get("path") or fig.get("src"))
                cap = str(fig.get("caption") or "")
            else:
                src = _resolve_img_src(fig)
                cap = str(col.get("caption") or "")
            if src:
                parts.append(f'<figure class="slide-fig"><img src="{src}" alt="" />' + (f"<figcaption>{_fmt_inline(cap)}</figcaption>" if cap else "") + "</figure>")
        return "".join(parts)

    title_str = str(spec.get("title") or "Academic Presentation")
    subtitle_str = str(spec.get("subtitle") or "")
    authors_raw = spec.get("authors") or spec.get("author") or []
    authors_str = ", ".join(str(a).strip() for a in authors_raw if str(a).strip()) if isinstance(authors_raw, list) else str(authors_raw or "").strip()
    affil_str = str(spec.get("affiliation") or "")
    date_str = str(spec.get("date") or "")
    short_title = title_str if len(title_str) <= 48 else title_str[:45] + "..."

    # 归一化幻灯片列表（支持显式 slides 或由论文结构自动分帧）
    raw_slides = spec.get("slides")
    norm_slides: list[dict[str, Any]] = []
    if isinstance(raw_slides, list) and raw_slides:
        has_title = any(isinstance(s, dict) and str(s.get("type") or "").lower() == "title" for s in raw_slides)
        if not has_title:
            norm_slides.append({
                "type": "title",
                "title": title_str,
                "subtitle": subtitle_str,
                "authors": authors_str,
                "affiliation": affil_str,
                "date": date_str,
                "kicker": str(spec.get("venue") or spec.get("conference") or ""),
            })
        for s in raw_slides:
            if isinstance(s, dict):
                norm_slides.append(s)
    else:
        norm_slides.append({
            "type": "title",
            "title": title_str,
            "subtitle": subtitle_str,
            "authors": authors_str,
            "affiliation": affil_str,
            "date": date_str,
            "kicker": str(spec.get("journal") or spec.get("venue") or "Research Presentation"),
        })
        if spec.get("abstract"):
            norm_slides.append({
                "type": "content",
                "title": "Abstract & Contributions",
                "callout": {"title": "Overview", "body": str(spec["abstract"])},
            })
        for sec in spec.get("sections") or []:
            if isinstance(sec, dict):
                norm_slides.append({
                    "type": "content",
                    "title": str(sec.get("heading") or "Section"),
                    "bullets": list(sec.get("paragraphs") or [])[:4],
                    "equations": list(sec.get("equations") or [])[:2],
                    "table": (sec.get("tables") or [None])[0],
                })
        if spec.get("references"):
            norm_slides.append({"type": "references", "title": "References", "references": spec["references"]})

    total_n = max(len(norm_slides), 1)
    slide_html_blocks: list[str] = []

    for idx_s, sl in enumerate(norm_slides, start=1):
        stype = str(sl.get("type") or "content").strip().lower()
        pct = max(5.0, min(100.0, 100.0 * idx_s / total_n))
        stitle = str(sl.get("title") or sl.get("heading") or "")
        ssub = str(sl.get("subtitle") or "")

        if stype == "title":
            t_val = stitle or title_str
            sub_val = ssub or subtitle_str
            au_raw = sl.get("authors")
            au_val = (", ".join(au_raw) if isinstance(au_raw, list) else str(au_raw)) if au_raw else authors_str
            af_val = str(sl.get("affiliation") or affil_str)
            dt_val = str(sl.get("date") or date_str)
            kicker = str(sl.get("kicker") or sl.get("venue") or "")
            slide_html_blocks.append(
                '<section class="slide slide-cover">'
                + (f'<div class="cover-kicker">{html.escape(kicker)}</div>' if kicker else "")
                + f'<h1 class="cover-title">{_fmt_inline(t_val)}</h1>'
                + (f'<div class="cover-sub">{_fmt_inline(sub_val)}</div>' if sub_val else "")
                + '<div class="cover-rule"></div>'
                + (f'<div class="cover-meta">{html.escape(au_val)}</div>' if au_val else "")
                + (f'<div class="cover-affil">{html.escape(af_val)}</div>' if af_val else "")
                + (f'<div class="cover-date">{html.escape(dt_val)}</div>' if dt_val else "")
                + "</section>"
            )
            continue

        if stype == "section":
            kicker = str(sl.get("number") or sl.get("kicker") or f"SECTION {idx_s:02d}")
            slide_html_blocks.append(
                '<section class="slide slide-section">'
                + f'<div class="sec-kicker">{html.escape(kicker)}</div>'
                + f'<h2 class="sec-title">{_fmt_inline(stitle or f"Section {idx_s}")}</h2>'
                + '<div class="cover-rule"></div>'
                + (f'<div class="sec-sub">{_fmt_inline(ssub)}</div>' if ssub else "")
                + "</section>"
            )
            continue

        body_html_parts: list[str] = []
        if stype == "two-column":
            lw = float(sl.get("left_width", 0.48)) * 100.0
            rw = max(25.0, 96.0 - lw)
            body_html_parts.append(
                f'<div class="two-col" style="grid-template-columns:{lw:.1f}fr {rw:.1f}fr;">'
                f'<div class="col">{_fmt_col_html(sl.get("left"))}</div>'
                f'<div class="col">{_fmt_col_html(sl.get("right"))}</div>'
                "</div>"
            )
        elif stype == "table":
            tbl_obj = sl.get("table") if isinstance(sl.get("table"), dict) else sl
            body_html_parts.append(_fmt_table_html(tbl_obj))
            if sl.get("bullets"):
                body_html_parts.append('<ul class="compact-list">' + "".join(f"<li>{_fmt_inline(b)}</li>" for b in sl["bullets"]) + "</ul>")
        elif stype == "figure":
            fig_obj = sl.get("figure") if isinstance(sl.get("figure"), dict) else sl
            src = _resolve_img_src(fig_obj.get("path") or fig_obj.get("src") or sl.get("image"))
            cap = str(fig_obj.get("caption") or sl.get("caption") or "")
            if src:
                body_html_parts.append(f'<figure class="slide-fig slide-fig-full"><img src="{src}" alt="" />' + (f"<figcaption>{_fmt_inline(cap)}</figcaption>" if cap else "") + "</figure>")
        elif stype == "references":
            refs = sl.get("references") or spec.get("references") or []
            bib_res = gbt7714.format_bibliography(refs, style="numeric")
            body_html_parts.append('<ol class="ref-list">' + "".join(f"<li>{html.escape(str(it.get('text') or it.get('full_text') or ''))}</li>" for it in (bib_res.get("items") or [])[:12]) + "</ol>")
        else:
            for p in sl.get("paragraphs") or []:
                body_html_parts.append(f"<p>{_fmt_inline(p)}</p>")
            bullets = sl.get("bullets") or sl.get("items") or []
            if bullets:
                body_html_parts.append("<ul>" + "".join(f"<li>{_fmt_inline(b)}</li>" for b in bullets) + "</ul>")
            for eq in sl.get("equations") or ([] if not sl.get("equation") else [sl["equation"]]):
                eq_s = str(eq.get("latex") if isinstance(eq, dict) else eq).strip().strip("$")
                if eq_s:
                    body_html_parts.append(f'<div class="eq-box">{_latex_to_math_html(eq_s)}</div>')
            callout = sl.get("callout") or sl.get("theorem")
            if callout:
                if isinstance(callout, dict):
                    ct = str(callout.get("title") or "Key Insight")
                    cb = str(callout.get("body") or callout.get("text") or "")
                else:
                    ct, cb = "Key Insight", str(callout)
                body_html_parts.append(f'<div class="callout"><div class="callout-title">{html.escape(ct)}</div><div>{_fmt_inline(cb)}</div></div>')
            if isinstance(sl.get("table"), dict):
                body_html_parts.append(_fmt_table_html(sl["table"]))

        slide_html_blocks.append(
            '<section class="slide">'
            '<header class="slide-hdr">'
            f'<div class="slide-title">{_fmt_inline(stitle or f"Slide {idx_s}")}</div>'
            + (f'<div class="slide-sub">{_fmt_inline(ssub)}</div>' if ssub else "")
            + f'<div class="progress-track"><div class="progress-fill" style="width:{pct:.1f}%"></div></div>'
            "</header>"
            f'<main class="slide-body">{"".join(body_html_parts)}</main>'
            '<footer class="slide-ftr">'
            f'<span>{html.escape(short_title)}</span>'
            f'<span class="slide-num">{idx_s} / {total_n}</span>'
            "</footer>"
            "</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{html.escape(title_str)}</title>
<style>
@page {{ size: 254mm 142.875mm; margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #FFFFFF; color: {ink}; font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Segoe UI", Arial, sans-serif; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.slide {{ position: relative; width: 254mm; height: 142.875mm; padding: 11mm 15mm 10mm 15mm; display: flex; flex-direction: column; justify-content: space-between; overflow: hidden; page-break-after: always; break-after: page; background: #FFFFFF; }}
.slide:last-child {{ page-break-after: auto; break-after: auto; }}
.slide-cover, .slide-section {{ justify-content: center; padding: 18mm 22mm; background: linear-gradient(135deg, #FFFFFF 0%, {bg} 100%); }}
.cover-kicker, .sec-kicker {{ font-size: 9pt; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: {accent}; margin-bottom: 6pt; }}
.cover-title {{ font-size: 24pt; font-weight: 700; line-height: 1.22; color: {ink}; margin: 0 0 8pt 0; }}
.cover-sub, .sec-sub {{ font-size: 13pt; color: {muted}; margin: 0 0 12pt 0; }}
.cover-rule {{ width: 58mm; height: 2.2pt; background: {accent}; margin: 10pt 0 14pt 0; }}
.cover-meta {{ font-size: 12pt; font-weight: 600; color: {ink}; margin-bottom: 4pt; }}
.cover-affil, .cover-date {{ font-size: 10pt; color: {muted}; margin-bottom: 3pt; }}
.sec-title {{ font-size: 22pt; font-weight: 700; color: {accent_dark}; margin: 0; }}
.slide-hdr {{ flex: 0 0 auto; margin-bottom: 7mm; }}
.slide-title {{ font-size: 17pt; font-weight: 700; color: {ink}; line-height: 1.2; }}
.slide-sub {{ font-size: 9.5pt; color: {muted}; margin-top: 2pt; }}
.progress-track {{ width: 100%; height: 2.8pt; background: #D7DCE3; margin-top: 6pt; border-radius: 2pt; overflow: hidden; }}
.progress-fill {{ height: 100%; background: {accent}; }}
.slide-body {{ flex: 1 1 auto; font-size: 11pt; line-height: 1.52; overflow: hidden; }}
.slide-body p {{ margin: 0 0 7pt 0; }}
.slide-body ul {{ margin: 4pt 0 8pt 16pt; padding: 0; }}
.slide-body li {{ margin-bottom: 5.5pt; line-break: strict; }}
.slide-body h3 {{ font-size: 11.5pt; color: {accent_dark}; margin: 0 0 6pt 0; }}
.two-col {{ display: grid; gap: 10mm; align-items: start; }}
.callout {{ border-left: 3pt solid {accent}; background: {bg}; padding: 8pt 11pt; margin: 7pt 0; border-radius: 0 4pt 4pt 0; }}
.callout-title {{ font-size: 9.5pt; font-weight: 700; color: {accent_dark}; margin-bottom: 3pt; }}
.eq-box {{ text-align: center; font-family: "Cambria Math", "STIX Two Math", Georgia, "Times New Roman", serif; font-size: 12.5pt; line-height: 1.9; margin: 9pt 0; padding: 9pt 12pt; background: {bg}; border-radius: 4pt; }}
.math-frac {{ display: inline-flex; flex-direction: column; align-items: stretch; vertical-align: middle; margin: 0 0.18em; font-size: 0.88em; line-height: 1.15; text-align: center; }}
.math-frac .math-num {{ border-bottom: 1.1px solid currentColor; padding: 0 0.28em 0.12em; width: 100%; }}
.math-frac .math-den {{ padding: 0.12em 0.28em 0; width: 100%; }}
.math-bigop {{ display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; margin: 0 0.14em; line-height: 1.0; }}
.math-bigop .math-op-sym {{ font-size: 1.38em; line-height: 1.0; }}
.math-bigop .math-op-sub {{ font-size: 0.62em; line-height: 1.1; margin-top: 0.1em; }}
.math-delim {{ font-size: 1.45em; vertical-align: middle; font-weight: 300; margin: 0 0.08em; }}
.math-rm {{ font-style: normal; }}
.eq-box sub, .eq-box sup {{ font-size: 0.72em; line-height: 0; }}
.tbl-cap {{ font-size: 10pt; font-weight: 700; color: {accent_dark}; text-align: center; margin: 4pt 0 8pt 0; }}
.academic-tbl {{ width: auto; min-width: 76%; max-width: 96%; margin: 4pt auto 8pt; border-collapse: collapse; font-size: 10pt; border-top: 1.8pt solid {ink}; border-bottom: 1.8pt solid {ink}; font-variant-numeric: tabular-nums; }}
.academic-tbl th {{ text-align: left; padding: 6.5pt 14pt; border-bottom: 0.9pt solid {ink}; font-weight: 700; color: {ink}; }}
.academic-tbl td {{ padding: 6pt 14pt; color: {ink}; }}
.academic-tbl th:not(:first-child), .academic-tbl td:not(:first-child) {{ text-align: center; }}
.tbl-note {{ font-size: 8.5pt; color: {muted}; text-align: center; margin-top: 4pt; }}
.slide-fig {{ margin: 4pt 0; text-align: center; }}
.slide-fig img {{ max-width: 100%; max-height: 74mm; object-fit: contain; }}
.slide-fig-full img {{ max-height: 86mm; }}
.slide-fig figcaption {{ font-size: 8.5pt; color: {muted}; margin-top: 4pt; }}
.ref-list {{ font-size: 8.5pt; line-height: 1.42; margin: 0 0 0 16pt; padding: 0; }}
.ref-list li {{ margin-bottom: 4pt; }}
.slide-ftr {{ flex: 0 0 auto; display: flex; justify-content: space-between; align-items: center; font-size: 8pt; color: {muted}; border-top: 0.5pt solid {border}; padding-top: 4pt; }}
.slide-num {{ font-weight: 700; color: {accent_dark}; }}
</style>
</head>
<body>
{"".join(slide_html_blocks)}
</body>
</html>"""


def render_paper_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
    _page_number_markers: bool = False,
) -> str:
    """将结构化论文/报告 JSON 渲染为支持单/双栏、学术三线表、公式编号与 @page 页码的出版级 HTML。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    tpl_name = str(spec.get("template") or spec.get("latex_template") or "").strip().lower()
    if tpl_name == "academic-cv":
        return build_academic_cv_html(spec, palette_name=pal_name)
    if tpl_name == "rebuttal":
        return build_rebuttal_html(spec, palette_name=pal_name)
    if tpl_name == "academic-beamer":
        return build_beamer_html(spec, palette_name=pal_name, base_dir=base_dir)
    is_thesis = is_thesis_template(tpl_name)
    thesis_meta = resolve_thesis_meta(spec, template_name=tpl_name) if is_thesis else None
    formal_thesis = bool(thesis_meta["formal_thesis_mode"]) if thesis_meta else False
    chapter_numbering = bool(thesis_meta["chapter_numbering"]) if thesis_meta else bool(spec.get("chapter_numbering", False))
    number_sep = thesis_meta["number_sep"] if thesis_meta else "-"
    raw_bib_style = str(spec.get("bib_style") or (thesis_meta["bib_style"] if thesis_meta else "numeric")).strip().lower()
    bib_style = "author-year" if "author-year" in raw_bib_style else "numeric"
    cite_superscript = bool(spec.get("cite_superscript", thesis_meta["cite_superscript"] if thesis_meta else False))
    if bib_style == "author-year":
        cite_superscript = False

    columns = int(spec.get("columns", 1))
    page_size = _sanitize_page_size(spec.get("page_size", "A4"))
    title = html.escape(spec.get("title", "未命名论文"))
    subtitle = html.escape(spec.get("subtitle", "")) if spec.get("subtitle") else ""
    authors_raw = spec.get("authors") or spec.get("author") or []
    author_sep = "、" if formal_thesis else "，"
    authors = (
        author_sep.join(str(a).strip() for a in authors_raw if str(a).strip())
        if isinstance(authors_raw, list)
        else str(authors_raw or "").strip()
    )
    meta_line = " · ".join(x for x in (spec.get("affiliation"), spec.get("date")) if x)
    raw_running_hdr = (
        (thesis_meta["running_header"] if thesis_meta and thesis_meta.get("running_header") else None)
        or spec.get("running_header")
        or spec.get("title", "")
    )
    running_header = _esc_css_string(str(raw_running_hdr)[:44])
    root_dir = base_dir or Path.cwd()

    fig_idx = 0
    tbl_idx = 0
    eq_idx = 0
    body_parts: list[str] = []
    refs_raw = spec.get("references", [])
    bib_info = gbt7714.format_bibliography(refs_raw, style=bib_style) if refs_raw else None
    cite_map: dict[str, int] = dict(bib_info["key_to_index"]) if bib_info else {}
    if not cite_map:
        for _c_idx, _ref in enumerate(refs_raw, start=1):
            if isinstance(_ref, dict) and _ref.get("key"):
                cite_map[str(_ref["key"]).strip()] = _c_idx

    # 预扫描构建交叉引用映射 label -> (display_text, safe_id)
    xref_map: dict[str, tuple[str, str]] = {}
    _pre_ch = 0
    _pre_fig = 0
    _pre_tbl = 0
    _pre_eq = 0
    _pre_callout: dict[str, int] = {"theorem": 0, "lemma": 0, "algorithm": 0, "note": 0}

    def _prescan_xrefs(sec_obj: dict[str, Any], is_top: bool = False) -> None:
        nonlocal _pre_ch, _pre_fig, _pre_tbl, _pre_eq
        if is_top:
            _pre_ch += 1
            if chapter_numbering:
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
                    co_num_s = f"{_pre_ch}{number_sep}{_pre_callout[ckind]}" if chapter_numbering else str(_pre_callout[ckind])
                    xref_map[lbl] = (f"{cn_lbl} {co_num_s}", _safe_xref_id(lbl))
        for eq in sec_obj.get("equations", []):
            _pre_eq += 1
            if isinstance(eq, dict) and eq.get("label"):
                lbl = str(eq["label"]).strip()
                raw_num = str(eq.get("number")).strip().strip("()") if eq.get("number") is not None else ""
                if chapter_numbering and (not raw_num or re.fullmatch(r"\d+", raw_num)):
                    eq_disp = f"式 {format_numbered_label('equation', _pre_ch, _pre_eq, chapter_numbering=True, sep=number_sep)}"
                elif raw_num:
                    eq_disp = f"式 ({raw_num})"
                else:
                    eq_disp = f"式 ({_pre_eq})"
                xref_map[lbl] = (eq_disp, _safe_xref_id(lbl))
        for tbl in sec_obj.get("tables", []):
            _pre_tbl += 1
            if isinstance(tbl, dict) and tbl.get("label"):
                lbl = str(tbl["label"]).strip()
                t_disp = format_numbered_label("table", _pre_ch, _pre_tbl, chapter_numbering=chapter_numbering, sep=number_sep)
                xref_map[lbl] = (t_disp, _safe_xref_id(lbl))
        for fig in sec_obj.get("figures", []):
            _pre_fig += 1
            if isinstance(fig, dict):
                f_disp = format_numbered_label("figure", _pre_ch, _pre_fig, chapter_numbering=chapter_numbering, sep=number_sep)
                if fig.get("label"):
                    lbl = str(fig["label"]).strip()
                    xref_map[lbl] = (f_disp, _safe_xref_id(lbl))
                for s_i, sf in enumerate(fig.get("subfigures") or []):
                    if isinstance(sf, dict) and sf.get("label"):
                        sf_lbl = str(sf["label"]).strip()
                        xref_map[sf_lbl] = (f"{f_disp}({chr(97 + s_i)})", _safe_xref_id(sf_lbl))
        for sub in sec_obj.get("subsections", []):
            if isinstance(sub, dict):
                _prescan_xrefs(sub, is_top=False)

    for _sec in spec.get("sections", []):
        if isinstance(_sec, dict):
            _prescan_xrefs(_sec, is_top=True)

    footnotes_map: dict[str, str] = {
        str(k).strip(): str(v) for k, v in (spec.get("footnotes") or {}).items()
    }
    fn_order: list[str] = []
    callout_counts: dict[str, int] = {"theorem": 0, "lemma": 0, "algorithm": 0, "note": 0}

    def _inline(val: str, *, allow_fn: bool = True) -> str:
        return _render_inline_html(
            val,
            cite_map=cite_map,
            xref_map=xref_map,
            footnotes=footnotes_map if allow_fn else None,
            fn_order=fn_order if allow_fn else None,
            bib_info=bib_info,
            bib_style=bib_style,
            cite_superscript=cite_superscript,
        )

    abstract_blocks: list[str] = []
    if formal_thesis:
        if spec.get("abstract") or spec.get("keywords"):
            kw_raw = spec.get("keywords")
            kw_str = "；".join(str(k) for k in kw_raw) if isinstance(kw_raw, list) else str(kw_raw or "")
            blk = '<section class="thesis-abstract"><h2>摘　要</h2>'
            if spec.get("abstract"):
                for abs_line in [ln.strip() for ln in str(spec["abstract"]).splitlines() if ln.strip()]:
                    blk += f"<p>{_inline(abs_line)}</p>"
            if kw_str:
                blk += f'<p class="thesis-keywords"><strong>关键词：</strong>{html.escape(kw_str)}</p>'
            blk += "</section>"
            abstract_blocks.append(blk)
        if spec.get("abstract_en") or spec.get("keywords_en"):
            kw_en_raw = spec.get("keywords_en")
            kw_en_str = "; ".join(str(k) for k in kw_en_raw) if isinstance(kw_en_raw, list) else str(kw_en_raw or "")
            blk_en = '<section class="thesis-abstract thesis-abstract-en"><h2>Abstract</h2>'
            if spec.get("abstract_en"):
                for abs_en_line in [ln.strip() for ln in str(spec["abstract_en"]).splitlines() if ln.strip()]:
                    blk_en += f"<p>{_inline(abs_en_line)}</p>"
            if kw_en_str:
                blk_en += f'<p class="thesis-keywords"><strong>Keywords: </strong>{html.escape(kw_en_str)}</p>'
            blk_en += "</section>"
            abstract_blocks.append(blk_en)
    else:
        if spec.get("abstract") or spec.get("keywords"):
            kw_raw = spec.get("keywords")
            kw_str = "；".join(str(k) for k in kw_raw) if isinstance(kw_raw, list) else str(kw_raw or "")
            blk = '<section class="abstract">'
            if spec.get("abstract"):
                abs_html = _inline(str(spec["abstract"]))
                blk += f"<p><strong>摘要：</strong>{abs_html}</p>"
            if kw_str:
                blk += f'<p class="keywords"><strong>关键词：</strong>{html.escape(kw_str)}</p>'
            blk += "</section>"
            abstract_blocks.append(blk)
        if spec.get("abstract_en") or spec.get("keywords_en"):
            kw_en_raw = spec.get("keywords_en")
            kw_en_str = "; ".join(str(k) for k in kw_en_raw) if isinstance(kw_en_raw, list) else str(kw_en_raw or "")
            blk_en = '<section class="abstract abstract-en">'
            if spec.get("abstract_en"):
                abs_en_html = _inline(str(spec["abstract_en"]))
                blk_en += f"<p><strong>Abstract: </strong>{abs_en_html}</p>"
            if kw_en_str:
                blk_en += f'<p class="keywords"><strong>Keywords: </strong>{html.escape(kw_en_str)}</p>'
            blk_en += "</section>"
            abstract_blocks.append(blk_en)
    abstract_html = "\n".join(abstract_blocks)

    chapter_idx = 0
    toc_entries: list[tuple[int, str, str]] = []
    sub_sec_counter = 0

    def _emit_section(sec: dict[str, Any], level: int = 2) -> None:
        nonlocal fig_idx, tbl_idx, eq_idx, chapter_idx, sub_sec_counter
        tag = f"h{min(4, level)}"
        if level == 2:
            chapter_idx += 1
            sub_sec_counter = 0
            if chapter_numbering:
                fig_idx = 0
                tbl_idx = 0
                eq_idx = 0
                for ck in callout_counts:
                    callout_counts[ck] = 0
        if sec.get("heading"):
            h_text = str(sec["heading"])
            if level == 2 and formal_thesis and thesis_meta is not None:
                h_text = format_chapter_heading(chapter_idx, h_text, style=thesis_meta["chapter_heading_style"])
                sec_id = f"sec-ch-{chapter_idx}"
                toc_entries.append((1, h_text, sec_id))
                cls_attr = ' class="thesis-chapter"' if chapter_idx > 1 else ' class="thesis-chapter first-chapter"'
                body_parts.append(f'<{tag} id="{sec_id}"{cls_attr}>{html.escape(h_text)}</{tag}>')
            elif level == 3 and formal_thesis:
                sub_sec_counter += 1
                sec_id = f"sec-sub-{chapter_idx}-{sub_sec_counter}"
                toc_entries.append((2, h_text, sec_id))
                body_parts.append(f'<{tag} id="{sec_id}">{html.escape(h_text)}</{tag}>')
            else:
                body_parts.append(f"<{tag}>{html.escape(h_text)}</{tag}>")

        def _emit_paragraph(p: Any) -> None:
            body_parts.append(f"<p>{_inline(str(p))}</p>")

        def _emit_bullets(items: list[Any]) -> None:
            if not items:
                return
            items_html = "".join(f"<li>{_inline(str(b))}</li>" for b in items)
            body_parts.append(f"<ul>{items_html}</ul>")

        def _emit_ordered_bullets(items: list[Any]) -> None:
            if not items:
                return
            oitems_html = "".join(f"<li>{_inline(str(ob))}</li>" for ob in items)
            body_parts.append(f"<ol>{oitems_html}</ol>")

        def _emit_callout(co: Any) -> None:
            if not isinstance(co, dict):
                return
            ckind = str(co.get("kind", "note")).strip().lower()
            if ckind not in callout_counts:
                ckind = "note"
            callout_counts[ckind] += 1
            cn_name = _CALLOUT_CN_NAMES.get(ckind, "说明")
            ctitle = str(co.get("title") or "").strip()
            co_num_s = f"{chapter_idx}{number_sep}{callout_counts[ckind]}" if chapter_numbering else str(callout_counts[ckind])
            head_txt = f"{cn_name} {co_num_s}" + (f"（{ctitle}）" if ctitle else "")
            co_lbl = str(co.get("label") or "").strip()
            co_id_attr = f' id="xref-{_safe_xref_id(co_lbl)}"' if co_lbl else ""
            body_lines = [ln for ln in str(co.get("body") or "").splitlines() if ln.strip()]
            co_body_html = "".join(f"<p>{_inline(ln)}</p>" for ln in body_lines)
            body_parts.append(
                f'<div class="callout-box" data-kind="{html.escape(ckind)}"{co_id_attr}>'
                f'<div class="callout-title">{html.escape(head_txt)}</div>'
                f'<div class="callout-body">{co_body_html}</div></div>'
            )

        def _emit_code_block(cb: Any) -> None:
            code_str = cb.get("code", "") if isinstance(cb, dict) else str(cb)
            lang = str(cb.get("lang") or cb.get("language") or "") if isinstance(cb, dict) else ""
            cap = cb.get("caption", "") if isinstance(cb, dict) else ""
            header_parts = [p for p in (lang.upper() if lang else "", cap) if p]
            head_html = f'<div class="code-head">{html.escape(" · ".join(header_parts))}</div>' if header_parts else ""
            body_parts.append(
                f'<div class="code-wrap">{head_html}<pre class="code-block"><code>{html.escape(code_str)}</code></pre></div>'
            )

        def _emit_equation(eq: Any) -> None:
            nonlocal eq_idx
            eq_idx += 1
            expr = eq["expr"] if isinstance(eq, dict) else str(eq)
            raw_num = str(eq.get("number")).strip().strip("()") if (isinstance(eq, dict) and eq.get("number") is not None) else ""
            if chapter_numbering and (not raw_num or re.fullmatch(r"\d+", raw_num)):
                num_str = format_numbered_label("equation", chapter_idx, eq_idx, chapter_numbering=True, sep=number_sep)
            elif raw_num:
                num_str = f"({raw_num})"
            else:
                num_str = format_numbered_label("equation", chapter_idx, eq_idx, chapter_numbering=chapter_numbering, sep=number_sep)
            eq_lbl = eq.get("label") if isinstance(eq, dict) else None
            eq_id_attr = f' id="xref-{_safe_xref_id(str(eq_lbl))}"' if eq_lbl else ""
            body_parts.append(
                f'<div class="eq-row"{eq_id_attr}><span class="eq-expr">{_latex_to_math_html(expr)}</span>'
                f'<span class="eq-num">{html.escape(num_str)}</span></div>'
            )

        def _emit_table(tbl: Any) -> None:
            nonlocal tbl_idx
            tbl_idx += 1
            tbl_prefix = format_numbered_label("table", chapter_idx, tbl_idx, chapter_numbering=chapter_numbering, sep=number_sep)
            raw_tcap = str(tbl.get("caption") or "").strip()
            if raw_tcap:
                if chapter_numbering and not re.match(r"^(?:表|Table)\s*\d+[-.]\d+", raw_tcap, re.IGNORECASE):
                    cap = html.escape(f"{tbl_prefix}  {raw_tcap}")
                else:
                    cap = html.escape(raw_tcap)
            else:
                cap = html.escape(tbl_prefix)
            tbl_lbl = tbl.get("label")
            tbl_id_attr = f' id="xref-{_safe_xref_id(str(tbl_lbl))}"' if tbl_lbl else ""
            headers_list = tbl.get("headers", [])
            group_tr = ""
            if tbl.get("header_groups"):
                from table_builder import _validate_header_groups

                groups = _validate_header_groups(tbl.get("header_groups"), len(headers_list))
                if groups:
                    g_ths = []
                    for grp in groups:
                        g_lbl = grp["label"].strip()
                        cls = "grp-head grp-named" if g_lbl else "grp-head grp-empty"
                        g_ths.append(f'<th colspan="{grp["span"]}" class="{cls}">{html.escape(g_lbl)}</th>')
                    group_tr = f'<tr class="hdr-group">{"".join(g_ths)}</tr>'
            ths = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers_list)
            trs = []
            for r in tbl.get("rows", []):
                tds = "".join(
                    f'<td class="{"num" if isinstance(v, (int, float)) else ""}">{html.escape(str(v))}</td>'
                    for v in r
                )
                trs.append(f"<tr>{tds}</tr>")
            tbl_note_raw = str(tbl.get("note") or "").strip()
            note_html = ""
            if tbl_note_raw:
                note_str = tbl_note_raw if re.match(r"^(?:注[：:]|Note\s*:)", tbl_note_raw, re.IGNORECASE) else f"注：{tbl_note_raw}"
                note_html = f'<div class="tbl-note">{html.escape(note_str)}</div>'
            body_parts.append(
                f'<figure class="tbl-block"{tbl_id_attr}><figcaption>{cap}</figcaption>'
                f'<table><thead>{group_tr}<tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table>{note_html}</figure>'
            )

        def _emit_figure(fig: Any) -> None:
            nonlocal fig_idx
            if not isinstance(fig, dict):
                return
            subfigs = fig.get("subfigures") or []
            if subfigs:
                valid_subfigs = [sf for sf in subfigs if isinstance(sf, dict) and sf.get("path")]
                if not valid_subfigs:
                    return
                fig_idx += 1
                fig_prefix = format_numbered_label("figure", chapter_idx, fig_idx, chapter_numbering=chapter_numbering, sep=number_sep)
                raw_fcap = str(fig.get("caption") or "").strip()
                if raw_fcap:
                    if chapter_numbering and not re.match(r"^(?:图|Fig(?:ure)?\.?)\s*\d+[-.]\d+", raw_fcap, re.IGNORECASE):
                        cap = html.escape(f"{fig_prefix}  {raw_fcap}")
                    else:
                        cap = html.escape(raw_fcap)
                else:
                    cap = html.escape(fig_prefix)
                fig_lbl = fig.get("label")
                fig_id_attr = f' id="xref-{_safe_xref_id(str(fig_lbl))}"' if fig_lbl else ""
                ncols = max(1, int(fig.get("ncols", min(2, len(valid_subfigs)))))
                sf_items: list[str] = []
                for s_idx, sf in enumerate(valid_subfigs):
                    sf_path = Path(sf["path"])
                    if not sf_path.is_absolute():
                        sf_path = (root_dir / sf_path).resolve()
                    if not sf_path.is_file():
                        raise FileNotFoundError(f"子图文件不存在：{sf_path}")
                    uri = _inline_image_data_uri(sf_path)
                    sub_tag = f"({chr(ord('a') + s_idx)})"
                    raw_sc = str(sf.get("caption") or "").strip()
                    if raw_sc:
                        sc_text = raw_sc if re.match(r"^\([a-zA-Z0-9]+\)", raw_sc) else f"{sub_tag} {raw_sc}"
                    else:
                        sc_text = sub_tag
                    sc_esc = html.escape(sc_text)
                    sf_lbl = sf.get("label")
                    sf_id_attr = f' id="xref-{_safe_xref_id(str(sf_lbl))}"' if sf_lbl else ""
                    sf_items.append(
                        f'<div class="subfig-item"{sf_id_attr}><img src="{uri}" alt="{sc_esc}"/>'
                        f'<div class="subfig-cap">{sc_esc}</div></div>'
                    )
                body_parts.append(
                    f'<figure class="fig-block"{fig_id_attr}><div class="subfig-grid" style="--cols:{ncols}">'
                    f'{"".join(sf_items)}</div><figcaption>{cap}</figcaption></figure>'
                )
            else:
                raw_path = fig.get("path")
                if not raw_path:
                    return
                fig_idx += 1
                fig_prefix = format_numbered_label("figure", chapter_idx, fig_idx, chapter_numbering=chapter_numbering, sep=number_sep)
                raw_fcap = str(fig.get("caption") or "").strip()
                if raw_fcap:
                    if chapter_numbering and not re.match(r"^(?:图|Fig(?:ure)?\.?)\s*\d+[-.]\d+", raw_fcap, re.IGNORECASE):
                        cap = html.escape(f"{fig_prefix}  {raw_fcap}")
                    else:
                        cap = html.escape(raw_fcap)
                else:
                    cap = html.escape(fig_prefix)
                fig_lbl = fig.get("label")
                fig_id_attr = f' id="xref-{_safe_xref_id(str(fig_lbl))}"' if fig_lbl else ""
                img_path = Path(raw_path)
                if not img_path.is_absolute():
                    img_path = (root_dir / img_path).resolve()
                if not img_path.is_file():
                    raise FileNotFoundError(f"插图文件不存在：{img_path}")
                uri = _inline_image_data_uri(img_path)
                body_parts.append(
                    f'<figure class="fig-block"{fig_id_attr}><img src="{uri}" alt="{cap}"/><figcaption>{cap}</figcaption></figure>'
                )

        blocks = sec.get("blocks")
        if isinstance(blocks, list) and blocks:
            paras = sec.get("paragraphs", [])
            bullets = sec.get("bullets", [])
            obullets = sec.get("ordered_bullets", [])
            callouts = sec.get("callouts", [])
            code_blocks = sec.get("code_blocks", [])
            equations = sec.get("equations", [])
            tables = sec.get("tables", [])
            figures = sec.get("figures", [])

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
                        _emit_ordered_bullets(chunk)
                    elif isinstance(blk.get("index"), int):
                        bidx = blk["index"]
                        if 0 <= bidx < len(obullets) and bidx not in used_obullets:
                            used_obullets.add(bidx)
                            _emit_ordered_bullets([obullets[bidx]])

            # 兜底渲染未在 blocks 中声明的附加元素，确保零遗漏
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
            for p in sec.get("paragraphs", []):
                _emit_paragraph(p)
            if sec.get("bullets"):
                _emit_bullets(sec["bullets"])
            if sec.get("ordered_bullets"):
                _emit_ordered_bullets(sec["ordered_bullets"])
            for co in sec.get("callouts", []):
                _emit_callout(co)
            for cb in sec.get("code_blocks", []):
                _emit_code_block(cb)
            for eq in sec.get("equations", []):
                _emit_equation(eq)
            for tbl in sec.get("tables", []):
                _emit_table(tbl)
            for fig in sec.get("figures", []):
                _emit_figure(fig)
        for sub in sec.get("subsections", []):
            _emit_section(sub, level + 1)

    for sec in spec.get("sections", []):
        _emit_section(sec, level=2)

    if fn_order:
        fn_items = []
        for idx, fid in enumerate(fn_order, start=1):
            fn_html = _inline(str(footnotes_map[fid]), allow_fn=False)
            fn_items.append(f'<li id="fn-{idx}">{fn_html}</li>')
        fn_cls = "footnotes footnotes-compact" if (formal_thesis and len(fn_order) <= 3) else "footnotes"
        body_parts.append(
            f'<section class="{fn_cls}"><h2>注释</h2><ol class="fn-list">{"".join(fn_items)}</ol></section>'
        )

    if bib_info and bib_info.get("items"):
        ref_items = []
        for item in bib_info["items"]:
            idx = item["index"]
            txt = item["formatted"]
            if bib_style == "author-year":
                ref_items.append(f'<li id="ref-{idx}" class="ref-ay">{html.escape(txt)}</li>')
            else:
                pref = "" if re.match(r"^\[\d+\]", txt) else f"[{idx}] "
                ref_items.append(f'<li id="ref-{idx}">{html.escape(pref + txt)}</li>')
        body_parts.append(f'<section class="refs" id="sec-refs"><h2>参考文献</h2><ol class="ref-list">{"".join(ref_items)}</ol></section>')
        if formal_thesis:
            toc_entries.append((1, "参考文献", "sec-refs"))

    if thesis_meta and thesis_meta.get("acknowledgements"):
        ack_paras = [ln.strip() for ln in str(thesis_meta["acknowledgements"]).splitlines() if ln.strip()]
        ack_body = "".join(f"<p>{_inline(p)}</p>" for p in ack_paras)
        body_parts.append(f'<section class="thesis-ack" id="sec-ack"><h2>致谢</h2>{ack_body}</section>')
        if formal_thesis:
            toc_entries.append((1, "致谢", "sec-ack"))

    toc_html = ""
    if formal_thesis and spec.get("toc", True) and toc_entries:
        toc_lis = "".join(
            f'<li class="toc-l{lvl}"><a class="toc-link" href="#{html.escape(sid)}">{html.escape(txt)}</a></li>'
            for lvl, txt, sid in toc_entries
        )
        toc_html = f'<nav class="thesis-toc"><h2>目　录</h2><ul class="toc-list">{toc_lis}</ul></nav>'

    header_html = ""
    declaration_html = ""
    if formal_thesis and thesis_meta is not None:
        cls_code = html.escape(str(thesis_meta.get("classification") or ""))
        udc_code = html.escape(str(thesis_meta.get("udc") or ""))
        top_bar = ""
        if cls_code or udc_code:
            top_bar = (
                f'<div class="thesis-top-meta">'
                f'<span>{"分类号：" + cls_code if cls_code else ""}</span>'
                f'<span>{"UDC：" + udc_code if udc_code else ""}</span>'
                f"</div>"
            )
        univ = html.escape(str(thesis_meta.get("university") or ""))
        deg = html.escape(str(thesis_meta.get("degree") or "硕士学位论文"))
        title_en = html.escape(str(thesis_meta.get("title_en") or ""))
        meta_rows: list[tuple[str, str]] = [("作　　者", authors)]
        if thesis_meta.get("student_id"):
            meta_rows.append(("学　　号", str(thesis_meta["student_id"])))
        school_val = thesis_meta.get("school") or thesis_meta.get("department")
        if school_val:
            meta_rows.append(("院　　系", str(school_val)))
        elif spec.get("affiliation"):
            meta_rows.append(("单　　位", str(spec["affiliation"])))
        if thesis_meta.get("major"):
            meta_rows.append(("专　　业", str(thesis_meta["major"])))
        if thesis_meta.get("advisor"):
            meta_rows.append(("指导教师", str(thesis_meta["advisor"])))
        if thesis_meta.get("co_advisor"):
            meta_rows.append(("合作导师", str(thesis_meta["co_advisor"])))
        date_val = thesis_meta.get("date") or spec.get("date")
        if date_val:
            meta_rows.append(("完成日期", str(date_val)))
        grid_rows = "".join(
            f'<div class="tm-row"><span class="tm-k">{html.escape(k)}：</span><span class="tm-v">{html.escape(v)}</span></div>'
            for k, v in meta_rows
            if v
        )
        header_html = (
            '<header class="thesis-cover">'
            f"{top_bar}"
            f'{f"<div class=\"thesis-univ\">{univ}</div>" if univ else ""}'
            f'<div class="thesis-deg">{deg}</div>'
            f'<h1 class="thesis-title">{title}</h1>'
            f'{f"<p class=\"thesis-title-en\">{title_en}</p>" if title_en else ""}'
            f'{f"<p class=\"subtitle\">{subtitle}</p>" if subtitle else ""}'
            f'<div class="thesis-meta-grid">{grid_rows}</div>'
            "</header>"
        )
        if thesis_meta["declaration_enabled"]:
            decl_orig = str(thesis_meta.get("declaration_text") or DEFAULT_DECLARATION_ORIGINALITY)
            declaration_html = (
                '<section class="thesis-declaration">'
                "<h2>独创性声明</h2>"
                f"<p>{html.escape(decl_orig)}</p>"
                '<div class="sign-row"><span>学位论文作者签名：________________</span><span>日期：____ 年 __ 月 __ 日</span></div>'
                "<h2>学位论文版权使用授权书</h2>"
                f"<p>{html.escape(DEFAULT_DECLARATION_COPYRIGHT)}</p>"
                '<div class="sign-row"><span>学位论文作者签名：________________</span><span>日期：____ 年 __ 月 __ 日</span></div>'
                '<div class="sign-row"><span>指导教师签名：____________________</span><span>日期：____ 年 __ 月 __ 日</span></div>'
                "</section>"
            )
    else:
        header_html = (
            '<header class="paper-head">\n'
            f"  <h1>{title}</h1>\n"
            f"  {f'<p class=\"subtitle\">{subtitle}</p>' if subtitle else ''}\n"
            f"  {f'<p class=\"authors\">{html.escape(authors)}</p>' if authors else ''}\n"
            f"  {f'<p class=\"meta\">{html.escape(meta_line)}</p>' if meta_line else ''}\n"
            "</header>"
        )

    page_margin_css = "22mm 20mm 22mm 20mm"
    if thesis_meta is not None:
        m = thesis_meta["margins_cm"]
        page_margin_css = f"{m['top'] * 10:.1f}mm {m['right'] * 10:.1f}mm {m['bottom'] * 10:.1f}mm {m['left'] * 10:.1f}mm"

    col_css = "column-count: 2; column-gap: 7mm;" if columns == 2 else ""
    body_cls = ' class="formal-thesis"' if formal_thesis else ""
    front_matter_html = (
        f'<div class="thesis-front-matter">{abstract_html}\n{toc_html}</div>'
        if formal_thesis
        else abstract_html
    )
    thesis_page_css = ""
    if formal_thesis:
        if _page_number_markers:
            front_bottom_css = """  @bottom-center {
    content: "YF-PG-FRONT";
    font-size: 4pt;
    color: #ffffff;
  }"""
            body_bottom_css = """  @bottom-center {
    content: "YF-PG-BODY";
    font-size: 4pt;
    color: #ffffff;
  }"""
        else:
            front_bottom_css = f"""  @bottom-center {{
    content: counter(page, upper-roman);
    font-family: "Times New Roman", "SimSun", Georgia, serif;
    font-size: 9.5pt;
    color: {theme['semantic']['text_secondary']};
  }}"""
            body_bottom_css = f"""  @bottom-center {{
    content: counter(page);
    font-family: "Times New Roman", "SimSun", Georgia, serif;
    font-size: 9.5pt;
    color: {theme['semantic']['text_secondary']};
  }}"""
        thesis_page_css = f"""
@page thesis_cover {{
  size: {page_size};
  margin: {page_margin_css};
  @top-right {{ content: none; }}
  @top-center {{ content: none; }}
  @bottom-center {{ content: none; }}
}}
@page front_roman {{
  size: {page_size};
  margin: {page_margin_css};
  @top-right {{ content: none; }}
  @top-center {{
    content: "{running_header}";
    font-family: "SimSun", "Songti SC", "Noto Serif CJK SC", serif;
    font-size: 8.5pt;
    color: {theme['semantic']['text_secondary']};
    border-bottom: 0.5pt solid {theme['semantic']['border_subtle']};
    padding-bottom: 3pt;
    margin-bottom: 6pt;
    width: 100%;
  }}
{front_bottom_css}
}}
@page body_page {{
  size: {page_size};
  margin: {page_margin_css};
  @top-right {{ content: none; }}
  @top-center {{
    content: "{running_header}";
    font-family: "SimSun", "Songti SC", "Noto Serif CJK SC", serif;
    font-size: 8.5pt;
    color: {theme['semantic']['text_secondary']};
    border-bottom: 0.5pt solid {theme['semantic']['border_subtle']};
    padding-bottom: 3pt;
    margin-bottom: 6pt;
    width: 100%;
  }}
{body_bottom_css}
}}
"""
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{title}</title>
<style>
@page {{
  size: {page_size};
  margin: {page_margin_css};
  @top-right {{ content: "{running_header}"; font-size: 8.5pt; color: {theme['semantic']['text_secondary']}; }}
  @bottom-center {{ content: counter(page) " / " counter(pages); font-size: 8.5pt; color: {theme['semantic']['text_secondary']}; }}
}}
@page :first {{
  @top-right {{ content: none; }}
  @top-center {{ content: none; }}
  @bottom-center {{ content: {'none' if formal_thesis else 'counter(page) " / " counter(pages)'}; }}
}}
{thesis_page_css}
:root {{
  --bg: {theme['bg']};
  --ink: {theme['ink']};
  --muted: {theme['semantic']['text_secondary']};
  --accent: {theme['accent']};
  --accent-soft: {theme['accent_scale']['50']};
  --border: {theme['semantic']['border_subtle']};
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: 'Noto Serif SC', 'SimSun', 'Songti SC', 'Times New Roman', serif;
  font-size: {'9.5pt' if columns == 2 else '10.5pt'};
  line-height: {'1.48' if columns == 2 else '1.62'};
  font-kerning: normal;
  font-optical-sizing: auto;
  text-rendering: optimizeLegibility;
}}
header.paper-head {{
  text-align: center;
  padding-bottom: 12pt;
  margin-bottom: 14pt;
  border-bottom: 1.5pt solid var(--accent);
}}
header.paper-head h1 {{
  margin: 0 0 6pt;
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 18pt;
  line-height: 1.25;
  text-wrap: balance;
  color: var(--ink);
}}
.subtitle {{ margin: 0 0 6pt; font-size: 11pt; color: var(--muted); }}
.authors {{ margin: 0 0 3pt; font-size: 10.5pt; font-weight: 600; }}
.meta {{ margin: 0; font-size: 9pt; color: var(--muted); }}
.abstract {{
  background: var(--accent-soft);
  border-left: 2.5pt solid var(--accent);
  padding: 9pt 12pt;
  margin: 0 0 14pt;
  font-size: 9.5pt;
  line-height: 1.5;
}}
.abstract p {{ margin: 0 0 4pt; text-indent: 0; }}
.abstract p:last-child {{ margin-bottom: 0; }}
main.paper-body {{ {col_css} }}
h1, h2, h3 {{
  break-after: avoid;
  page-break-after: avoid;
}}
h2 {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 12.5pt;
  color: var(--accent);
  margin: 14pt 0 6pt;
  break-after: avoid;
  page-break-after: avoid;
}}
h3 {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 11pt;
  color: var(--ink);
  margin: 10pt 0 4pt;
  break-after: avoid;
  page-break-after: avoid;
}}
p {{
  margin: 0 0 6pt;
  text-indent: 2em;
  text-align: justify;
  orphans: 2;
  widows: 2;
}}
ul, ol {{ margin: 4pt 0 8pt; padding-left: 1.5em; }}
li {{ margin-bottom: 3pt; }}
.callout-box {{
  margin: 9pt 0;
  padding: 8pt 11pt;
  background: var(--accent-soft);
  border-left: 2.5pt solid var(--accent);
  break-inside: avoid;
  page-break-inside: avoid;
}}
.callout-box[data-kind="algorithm"] {{
  background: transparent;
  border-left: none;
  border-top: 1.4pt solid var(--accent);
  border-bottom: 1.4pt solid var(--accent);
  padding: 6pt 4pt;
}}
.callout-title {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-weight: 700;
  font-size: 9.8pt;
  color: var(--accent);
  margin-bottom: 4pt;
}}
.callout-box[data-kind="algorithm"] .callout-title {{
  border-bottom: 0.7pt solid var(--accent);
  padding-bottom: 3.5pt;
  margin-bottom: 5pt;
}}
.callout-body p {{
  margin: 0 0 3pt;
  text-indent: 0;
  font-size: 9.5pt;
  line-height: 1.52;
}}
.callout-body p:last-child {{
  margin-bottom: 0;
}}
.tbl-note {{
  margin-top: 4pt;
  font-size: 8.4pt;
  line-height: 1.4;
  color: var(--muted);
  text-align: left;
}}
.eq-row {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 8pt 0;
  break-inside: avoid;
}}
.eq-expr {{ flex: 1; text-align: center; font-style: italic; font-family: 'Cambria Math', 'Times New Roman', serif; }}
.eq-num {{ font-variant-numeric: tabular-nums; font-size: 9.5pt; color: var(--muted); min-width: 3em; text-align: right; }}
.math-inline {{ font-style: italic; font-family: 'Cambria Math', 'Times New Roman', serif; padding-right: 0.08em; }}
.math-inline sub, .math-inline sup {{ line-height: 0; font-size: 0.72em; }}
.math-rm {{ font-style: normal; }}
.m-num {{ font-style: normal; }}
.math-delim {{ display: inline-flex; align-items: center; font-style: normal; font-size: 1.55em; line-height: 1; vertical-align: middle; margin: 0 0.03em; }}
.math-bf {{ font-style: normal; font-weight: 700; }}
.math-cal {{ font-style: italic; font-family: 'Cambria Math', 'STIX Two Math', 'Segoe UI Symbol', 'Times New Roman', serif; }}
.math-frac {{ display: inline-flex; flex-direction: column; align-items: stretch; vertical-align: middle; margin: 0 0.16em; font-size: 0.88em; line-height: 1.15; text-align: center; }}
.math-frac .math-num {{ border-bottom: 1px solid currentColor; padding: 0 0.24em 0.1em; width: 100%; }}
.math-frac .math-den {{ padding: 0.1em 0.24em 0; width: 100%; }}
.math-bigop, .math-op {{ display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; line-height: 1.05; margin: 0 0.16em; font-style: normal; }}
.math-op-sym {{ font-size: 1.32em; line-height: 1.05; font-style: normal; }}
.math-op-sup, .math-op-sub, .math-op-upper, .math-op-lower {{ font-size: 0.65em; line-height: 1.08; }}
.math-accent {{ position: relative; display: inline-block; line-height: 1; vertical-align: baseline; margin: 0 0.05em; }}
.math-accent-mark {{ position: absolute; left: 50%; top: -0.44em; transform: translateX(-50%); font-style: normal; font-size: 0.78em; line-height: 1; pointer-events: none; }}
.math-accent-base {{ display: inline; line-height: inherit; }}
.math-sqrt {{ display: inline-flex; align-items: baseline; }}
.math-sqrt::before {{ content: "√"; font-style: normal; margin-right: 0.05em; }}
.math-sqrt .math-radicand {{ border-top: 0.75pt solid currentColor; padding: 0.05em 0.18em 0; }}
.inline-code {{ font-family: 'Consolas', 'Courier New', monospace; font-size: 0.88em; background: #F2F2F0; padding: 0.08em 0.3em; border-radius: 2pt; }}
.code-wrap {{ margin: 8pt 0; break-inside: avoid; page-break-inside: avoid; border: 0.6pt solid var(--border); border-left: 2.5pt solid var(--accent); background: #F8F8F6; border-radius: 2pt; overflow: hidden; }}
.code-head {{ font-family: 'Consolas', 'Noto Sans SC', monospace; font-size: 8pt; font-weight: 600; color: var(--muted); padding: 3.5pt 8pt; border-bottom: 0.5pt solid var(--border); background: #F1F1EE; }}
pre.code-block {{ margin: 0; padding: 7pt 9pt; font-family: 'Consolas', 'Courier New', monospace; font-size: 8.5pt; line-height: 1.45; white-space: pre-wrap; word-break: break-word; text-indent: 0; }}
pre.code-block code {{ font-family: inherit; }}
figure.tbl-block {{
  margin: 10pt 0;
  break-inside: auto;
  page-break-inside: auto;
}}
figure.fig-block {{
  margin: 10pt 0;
  break-inside: avoid;
  page-break-inside: avoid;
}}
figure.tbl-block figcaption {{
  break-after: avoid;
  page-break-after: avoid;
}}
figure.tbl-block figcaption, figure.fig-block figcaption {{
  text-align: center;
  font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  font-size: 9pt;
  font-weight: 600;
  color: var(--ink);
  margin: 4pt 0;
}}
figure.fig-block img {{
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
}}
.cite-link, .xref-link {{
  color: var(--accent);
  text-decoration: none;
  font-weight: 500;
}}
.cite-link + .cite-link {{
  margin-left: 1.5pt;
}}
.fn-ref {{
  color: var(--accent);
  text-decoration: none;
  font-weight: 600;
  margin-left: 1pt;
}}
.footnotes {{
  margin-top: 12pt;
  padding-top: 6pt;
  border-top: 0.6pt solid var(--border);
}}
.fn-list {{
  padding-left: 1.5em;
  margin: 4pt 0 0;
  font-size: 8.6pt;
  line-height: 1.42;
  color: var(--muted);
}}
.fn-list li {{
  margin-bottom: 2.5pt;
}}
.subfig-grid {{
  display: grid;
  grid-template-columns: repeat(var(--cols, 2), minmax(0, 1fr));
  gap: 8pt;
  align-items: end;
}}
.subfig-item {{
  text-align: center;
  break-inside: avoid;
}}
.subfig-item img {{
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
}}
.subfig-cap {{
  font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  font-size: 8.5pt;
  color: var(--muted);
  margin-top: 3pt;
  text-align: center;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  border-top: 1.4pt solid var(--accent);
  border-bottom: 1.4pt solid var(--accent);
  font-size: 9pt;
}}
thead {{
  display: table-header-group;
}}
tfoot {{
  display: table-footer-group;
}}
tbody tr, thead tr {{
  break-inside: avoid;
  page-break-inside: avoid;
}}
thead th {{
  border-bottom: 0.8pt solid var(--accent);
  padding: 4.5pt 6pt;
  text-align: center;
  font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  font-weight: 700;
}}
thead tr:not(.hdr-group) th:first-child {{
  text-align: left;
}}
thead tr.hdr-group th.grp-head {{
  border-bottom: none;
  padding: 3.5pt 6pt 2.5pt;
  position: relative;
}}
thead tr.hdr-group th.grp-head.grp-named::after {{
  content: "";
  position: absolute;
  left: 6pt;
  right: 6pt;
  bottom: 0;
  height: 0.65pt;
  background: var(--accent);
}}
tbody td {{
  padding: 4pt 6pt;
  text-align: center;
  font-variant-numeric: tabular-nums;
  border: none;
}}
tbody td:first-child {{
  text-align: left;
}}
tbody td.num {{
  text-align: center;
  font-variant-numeric: tabular-nums;
}}
.ref-list {{
  list-style: none;
  padding-left: 0;
  margin: 4pt 0 0;
  font-size: 8.8pt;
  line-height: 1.42;
}}
.ref-list li {{
  padding-left: 2.2em;
  text-indent: -2.2em;
  margin-bottom: 3pt;
}}
.ref-list li.ref-ay {{
  padding-left: 1.8em;
  text-indent: -1.8em;
}}
header.thesis-cover {{
  page: thesis_cover;
  text-align: center;
  padding: 18pt 0 24pt;
  break-after: page;
  page-break-after: always;
}}
.thesis-top-meta {{
  display: flex;
  justify-content: space-between;
  font-size: 9pt;
  color: var(--muted);
  margin-bottom: 24pt;
}}
.thesis-univ {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 20pt;
  font-weight: 700;
  color: var(--accent);
  letter-spacing: 0.14em;
  margin-bottom: 6pt;
}}
.thesis-deg {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 15pt;
  font-weight: 600;
  margin-bottom: 32pt;
}}
.thesis-title {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 21pt;
  line-height: 1.3;
  margin: 0 0 8pt;
  color: var(--ink);
}}
.thesis-title-en {{
  font-size: 12pt;
  color: var(--muted);
  margin: 0 0 24pt;
  text-indent: 0;
  text-align: center;
}}
.thesis-meta-grid {{
  width: 74%;
  margin: 32pt auto 0;
  text-align: left;
  font-size: 11pt;
  line-height: 2.0;
}}
.thesis-meta-grid .tm-row {{
  display: flex;
  align-items: baseline;
  margin-bottom: 4pt;
}}
.thesis-meta-grid .tm-k {{
  width: 6.5em;
  font-weight: 700;
  flex-shrink: 0;
  text-align: right;
  white-space: nowrap;
}}
.thesis-meta-grid .tm-v {{
  flex: 1;
  border-bottom: 0.8pt solid var(--ink);
  text-align: center;
  padding-bottom: 1pt;
  font-variant-numeric: tabular-nums;
}}
.thesis-declaration {{
  page: thesis_cover;
  break-after: page;
  page-break-after: always;
}}
.thesis-declaration h2 {{
  text-align: center;
  margin-top: 18pt;
}}
.thesis-declaration .sign-row {{
  display: flex;
  justify-content: space-between;
  margin: 14pt 0 18pt;
  font-size: 10pt;
}}
.thesis-front-matter {{
  page: front_roman;
}}
.thesis-abstract {{
  break-before: page;
  page-break-before: always;
  padding: 6pt 0 12pt;
}}
.thesis-abstract h2 {{
  text-align: center;
  font-size: 14pt;
  color: var(--ink);
  margin: 0 0 14pt;
}}
.thesis-abstract .thesis-keywords {{
  text-indent: 0;
  margin-top: 12pt;
}}
.thesis-toc {{
  break-before: page;
  page-break-before: always;
  break-after: page;
  page-break-after: always;
}}
.thesis-toc h2 {{
  text-align: center;
  font-size: 14pt;
  color: var(--ink);
  margin: 0 0 14pt;
}}
.toc-list {{
  list-style: none;
  padding-left: 0;
  margin: 0;
  line-height: 1.9;
}}
.toc-list li.toc-l1 {{
  font-weight: 700;
  font-size: 10.5pt;
  margin-top: 3pt;
}}
.toc-list li.toc-l2 {{
  padding-left: 1.6em;
  font-size: 10pt;
}}
body.formal-thesis main.paper-body {{
  page: body_page;
}}
body.formal-thesis .xref-link,
body.formal-thesis .cite-link,
body.formal-thesis .fn-ref,
body.formal-thesis .toc-link {{
  color: inherit;
  text-decoration: none;
}}
body.formal-thesis .refs {{
  break-before: page;
  page-break-before: always;
}}
body.formal-thesis .refs h2,
body.formal-thesis .thesis-ack h2,
body.formal-thesis .footnotes h2 {{
  text-align: center;
  font-size: 14pt;
}}
body.formal-thesis .footnotes.footnotes-compact {{
  break-before: auto;
  page-break-before: auto;
  margin-top: 10pt;
  padding-top: 6pt;
}}
body.formal-thesis .footnotes.footnotes-compact h2 {{
  text-align: left;
  font-size: 10.5pt;
  font-weight: 700;
  margin: 0 0 4pt;
  color: var(--ink);
  break-before: auto;
  page-break-before: auto;
}}
h2.thesis-chapter {{
  text-align: center;
  font-size: 14pt;
  break-before: page;
  page-break-before: always;
}}
h2.thesis-chapter.first-chapter {{
  break-before: auto;
  page-break-before: auto;
}}
.thesis-ack {{
  break-before: page;
  page-break-before: always;
}}
.thesis-ack h2 {{
  text-align: center;
}}
</style>
</head>
<body{body_cls}>
{header_html}
{declaration_html}
{front_matter_html}
<main class="paper-body">
{''.join(body_parts)}
</main>
</body>
</html>"""


def html_to_pdf(
    html_text: str,
    out_pdf: Path,
    *,
    page_format: str = "A4",
    landscape: bool = False,
) -> Path:
    """复用 _common.open_browser() 将出版级 HTML 无头渲染为带背景色与 @page 页码的 PDF。"""
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with open_browser() as browser:
        page = browser.new_page(offline=True)
        try:
            page.set_content(html_text, wait_until="load")
            page.evaluate("document.fonts ? document.fonts.ready : Promise.resolve()")
            page.pdf(
                path=str(out_pdf),
                format=page_format,
                landscape=landscape,
                print_background=True,
                prefer_css_page_size=True,
            )
        finally:
            page.close()
    return out_pdf


def pdf_to_images(pdf_path: Path, out_dir: Path, *, dpi: int = 150) -> list[Path]:
    """用 PyMuPDF 将 PDF 每页栅格化为 PNG 以便目视审阅与灰度审计。"""
    pymupdf = import_pymupdf()

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    zoom = dpi / 72.0
    mat = pymupdf.Matrix(zoom, zoom)
    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=mat, alpha=False)
            target = out_dir / f"page-{idx:03d}.png"
            pix.save(str(target))
            saved.append(target)
    return saved


def inspect_pdf(pdf_path: Path) -> dict[str, Any]:
    """检查 PDF 页数、尺寸、字体嵌入、文本可提取性与空白页。"""
    pymupdf = import_pymupdf()

    issues: list[dict[str, Any]] = []
    pages_info: list[dict[str, Any]] = []
    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            text = page.get_text("text").strip()
            fonts = page.get_fonts()
            if not text and len(page.get_images()) == 0:
                issues.append({"page": idx, "code": "blank-page", "detail": f"第 {idx} 页无文字且无图片"})
            pages_info.append({
                "page": idx,
                "width_pt": round(rect.width, 1),
                "height_pt": round(rect.height, 1),
                "chars": len(text),
                "images": len(page.get_images()),
                "fonts": len(fonts),
            })
        meta = dict(doc.metadata or {})
        page_count = len(doc)
    return {
        "ok": len(issues) == 0 and page_count > 0,
        "pages": page_count,
        "metadata": meta,
        "page_details": pages_info,
        "issues": issues,
    }


def merge_pdfs(inputs: list[Path], out_pdf: Path) -> dict[str, Any]:
    """合并多个 PDF 并返回页数统计。"""
    pymupdf = import_pymupdf()

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    merged = pymupdf.open()
    try:
        for src in inputs:
            with pymupdf.open(src) as part:
                merged.insert_pdf(part)
        merged.save(str(out_pdf))
        total = len(merged)
    finally:
        merged.close()
    return {"ok": True, "output": str(out_pdf), "inputs": len(inputs), "pages": total}


def split_pdf(src_pdf: Path, out_pdf: Path, *, start_page: int, end_page: int) -> dict[str, Any]:
    """按 1-based 闭区间 [start_page, end_page] 截取 PDF 子文档。"""
    pymupdf = import_pymupdf()

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(src_pdf) as src:
        total = len(src)
        s = max(1, start_page)
        e = min(total, end_page)
        if s > e:
            raise ValueError(f"非法页码区间 {start_page}..{end_page}（总页数 {total}）")
        out_doc = pymupdf.open()
        try:
            out_doc.insert_pdf(src, from_page=s - 1, to_page=e - 1)
            out_doc.save(str(out_pdf))
            kept = len(out_doc)
        finally:
            out_doc.close()
    return {"ok": True, "output": str(out_pdf), "pages": kept, "range": [s, e]}


def extract_pdf(
    pdf_path: Path,
    *,
    start_page: int = 1,
    end_page: int | None = None,
) -> dict[str, Any]:
    """抽取 PDF 的元信息（metadata）、页数、目录（toc）与指定页码区间的逐页纯文本数组。"""
    pymupdf = import_pymupdf()

    with pymupdf.open(pdf_path) as doc:
        total = len(doc)
        meta = dict(doc.metadata or {})
        toc_raw = doc.get_toc() or []
        toc = [{"level": int(lvl), "title": str(title), "page": int(pg)} for lvl, title, pg in toc_raw]
        if total == 0:
            return {
                "ok": True,
                "source": str(pdf_path),
                "pages": 0,
                "range": [0, 0],
                "metadata": meta,
                "toc": toc,
                "texts": [],
            }
        s = max(1, start_page)
        e = min(total, end_page if end_page is not None else total)
        if s > e:
            raise ValueError(f"非法页码区间 {start_page}..{end_page}（总页数 {total}）")
        texts: list[dict[str, Any]] = []
        for pno in range(s, e + 1):
            texts.append({"page": pno, "text": doc[pno - 1].get_text("text")})
    return {
        "ok": True,
        "source": str(pdf_path),
        "pages": total,
        "range": [s, e],
        "metadata": meta,
        "toc": toc,
        "texts": texts,
    }


def _find_system_cjk_font() -> Path | None:
    """探测本机可用的 CJK TrueType/OpenType 字体文件供 PyMuPDF 水印嵌入。"""
    return find_system_font(cjk=True)


def stamp_pdf(
    src_pdf: Path,
    out_pdf: Path,
    *,
    text: str,
    mode: str = "diagonal",
    opacity: float = 0.14,
    color_hex: str = "#64748B",
) -> dict[str, Any]:
    """基于 PyMuPDF 为 PDF 逐页叠加对角/页眉/页脚水印（自动检测中文并选用 CJK 字体，绝不覆盖原文件）。"""
    pymupdf = import_pymupdf()

    if src_pdf.resolve() == out_pdf.resolve():
        raise ValueError("水印输出路径不能与原 PDF 相同，严禁覆盖原文件。")
    if mode not in ("diagonal", "header", "footer"):
        raise ValueError(f"不支持的水印模式：{mode}（可选 diagonal / header / footer）")

    r, g, b = _parse_hex(color_hex)
    rgb = (r / 255.0, g / 255.0, b / 255.0)
    clamped_opacity = max(0.02, min(1.0, float(opacity)))
    has_cjk = bool(re.search(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]", text))

    fontfile_path = _find_system_cjk_font() if has_cjk else None
    if has_cjk:
        fontname = "cjk_stamp" if fontfile_path is not None else "china-s"
        fontfile = str(fontfile_path) if fontfile_path is not None else None
    else:
        fontname = "helv"
        fontfile = None

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(src_pdf) as doc:
        page_count = len(doc)
        for page in doc:
            rect = page.rect
            if mode == "diagonal":
                fontsize = max(20.0, min(48.0, rect.width * 0.065))
                est_w = len(text) * fontsize * (0.95 if has_cjk else 0.55)
                if est_w > rect.width * 0.9:
                    fontsize = max(14.0, fontsize * (rect.width * 0.9) / est_w)
                    est_w = len(text) * fontsize * (0.95 if has_cjk else 0.55)
                pivot = pymupdf.Point(rect.width / 2.0, rect.height / 2.0)
                origin = pymupdf.Point(pivot.x - est_w / 2.0, pivot.y + fontsize * 0.35)
                morph = (pivot, pymupdf.Matrix(-45))
            elif mode == "header":
                fontsize = 10.5
                est_w = len(text) * fontsize * (0.95 if has_cjk else 0.55)
                origin = pymupdf.Point(max(24.0, (rect.width - est_w) / 2.0), 22.0)
                morph = None
            else:
                fontsize = 10.5
                est_w = len(text) * fontsize * (0.95 if has_cjk else 0.55)
                origin = pymupdf.Point(max(24.0, (rect.width - est_w) / 2.0), rect.height - 16.0)
                morph = None

            kwargs: dict[str, Any] = {
                "fontsize": fontsize,
                "fontname": fontname,
                "color": rgb,
                "fill_opacity": clamped_opacity,
                "overlay": True,
            }
            if fontfile is not None:
                kwargs["fontfile"] = fontfile
            if morph is not None:
                kwargs["morph"] = morph
            page.insert_text(origin, text, **kwargs)
        doc.save(str(out_pdf))

    return {
        "ok": True,
        "source": str(src_pdf),
        "output": str(out_pdf),
        "pages": page_count,
        "mode": mode,
        "text": text,
        "opacity": clamped_opacity,
        "font": fontname,
    }


def restamp_thesis_page_numbers(
    pdf_path: Path,
    *,
    color_hex: str = "#475569",
    bottom_margin_mm: float = 25.0,
) -> dict[str, Any]:
    """用 PyMuPDF 彻底物理抹除页脚占位标记，精准重印前置真罗马页码（I/II/...）与正文真阿拉伯页码（1/2/...）。"""
    pymupdf = import_pymupdf()

    target = Path(pdf_path)
    r, g, b = _parse_hex(color_hex)
    rgb = (r / 255.0, g / 255.0, b / 255.0)
    front_counter = 0
    body_counter = 0
    restamped = False
    page_map: list[dict[str, Any]] = []
    tmp_pdf = target.with_name(f"{target.stem}.tmp.pdf")

    with pymupdf.open(target) as doc:
        for p_idx, page in enumerate(doc, start=1):
            front_rects = page.search_for("YF-PG-FRONT")
            body_rects = page.search_for("YF-PG-BODY")
            if not front_rects and not body_rects:
                page_map.append({"page": p_idx, "section": "cover", "label": ""})
                continue

            is_front = bool(front_rects)
            hit_rects = list(front_rects) + list(body_rects)
            ref_rect = front_rects[0] if is_front else body_rects[0]
            for rc in hit_rects:
                exp_rc = pymupdf.Rect(rc.x0 - 2.0, rc.y0 - 2.0, rc.x1 + 2.0, rc.y1 + 2.0)
                page.add_redact_annot(exp_rc, fill=None)
            page.apply_redactions(images=0, graphics=0)

            if is_front:
                front_counter += 1
                label = _int_to_roman(front_counter)
                section_name = "front"
            else:
                body_counter += 1
                label = str(body_counter)
                section_name = "body"

            text_w = pymupdf.get_text_length(label, fontname="tiro", fontsize=9.5)
            x = (page.rect.width - text_w) / 2.0
            fallback_y = page.rect.height - max(24.0, min(46.0, bottom_margin_mm * 72.0 / 25.4 * 0.50))
            marker_y = (ref_rect.y0 + ref_rect.y1) / 2.0 + 3.0
            y = marker_y if (page.rect.height - 56.0 <= marker_y <= page.rect.height - 14.0) else fallback_y

            page.insert_text(
                pymupdf.Point(x, y),
                label,
                fontname="tiro",
                fontsize=9.5,
                color=rgb,
                overlay=True,
            )
            page_map.append({"page": p_idx, "section": section_name, "label": label})
            restamped = True

        if restamped:
            doc.save(str(tmp_pdf))

    if restamped:
        os.replace(tmp_pdf, target)

    return {
        "ok": True,
        "restamped": restamped,
        "front_pages": front_counter,
        "body_pages": body_counter,
        "page_map": page_map,
    }


def build_paper_pdf(
    spec: dict[str, Any],
    out_pdf: Path,
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
    audit_visual: bool = False,
    template: str | None = None,
) -> dict[str, Any]:
    """一站式由论文 JSON 生成出版级 PDF、保存同源 HTML、执行结构审计并可选生成灰度对照图。"""
    eff_spec = {**spec, "template": template} if template else spec
    html_text = render_paper_html(
        eff_spec,
        palette_name=palette_name,
        base_dir=base_dir,
        _page_number_markers=False,
    )
    html_path = out_pdf.with_suffix(".html")
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_text, encoding="utf-8")

    tpl_name = str(eff_spec.get("template") or eff_spec.get("latex_template") or "").strip().lower()
    thesis_meta = resolve_thesis_meta(spec, template_name=tpl_name) if is_thesis_template(tpl_name) else None
    formal_thesis = bool(thesis_meta["formal_thesis_mode"]) if thesis_meta else False

    page_numbering: dict[str, Any] | None = None
    if formal_thesis:
        pdf_html = render_paper_html(
            spec,
            palette_name=palette_name,
            base_dir=base_dir,
            _page_number_markers=True,
        )
        html_to_pdf(pdf_html, out_pdf, page_format=str(spec.get("page_size", "A4")))
        pal_name = palette_name or spec.get("palette") or "academic-paper"
        theme = resolve_theme(palette_name=pal_name)
        pg_color = theme["semantic"]["text_secondary"] if theme else "#475569"
        bottom_mm = float(thesis_meta["margins_cm"]["bottom"]) * 10.0 if thesis_meta else 25.0
        page_numbering = restamp_thesis_page_numbers(
            out_pdf,
            color_hex=pg_color,
            bottom_margin_mm=bottom_mm,
        )
    else:
        html_to_pdf(html_text, out_pdf, page_format=str(spec.get("page_size", "A4")))

    info = inspect_pdf(out_pdf)
    result: dict[str, Any] = {
        "ok": info["ok"],
        "output": str(out_pdf),
        "html": str(html_path),
        "inspect": info,
    }
    if page_numbering is not None:
        result["page_numbering"] = page_numbering
    if audit_visual:
        preview_dir = out_pdf.parent / f"{out_pdf.stem}_pages"
        pngs = pdf_to_images(out_pdf, preview_dir, dpi=140)
        sheet = preview_dir / "overview-aesthetic.png"
        result["visual_audit"] = aesthetic_audit.audit_targets(pngs, out_sheet=sheet)
        result["preview_pages"] = [str(p) for p in pngs]
    return result


def _entry_to_bibtex(entry: Any, idx: int) -> str:
    """将单条文献（dict 或纯文本）序列化为标准 BibTeX 字符串。"""
    if isinstance(entry, dict):
        key = str(entry.get("key") or f"ref{idx}").strip()
        etype = str(entry.get("entry_type") or entry.get("type") or "article").strip().lower()
        skip = {"key", "entry_type", "type", "raw_text"}
        fields = [
            f"  {k} = {{{v}}}"
            for k, v in entry.items()
            if k not in skip and v is not None and str(v).strip() != ""
        ]
        if not fields and entry.get("raw_text"):
            fields = [f"  title = {{{{{entry['raw_text']}}}}}"]
        return f"@{etype}{{{key},\n" + ",\n".join(fields) + "\n}"
    clean = re.sub(r"^\[\d+\]\s*", "", str(entry).strip())
    return f"@misc{{ref{idx},\n  title = {{{{{clean}}}}}\n}}"


def _build_web_paper_tokens(palette_name: str) -> tuple[dict[str, str], dict[str, str]]:
    """基于 palette.py OKLCH 色板构建严格通过 WCAG AA 与 APCA Lc>=60 门禁的浅/深双模式 CSS 令牌。"""
    base = resolve_theme(palette_name=palette_name)
    assert base is not None
    accent_hex = base["accent"]
    preset = ALL_PALETTES.get(palette_name, {})
    is_light_preset = preset.get("polarity", "light") == "light"
    light_pal = build_poster_palette(
        accent_hex,
        "light",
        bg_hex=preset.get("bg") if is_light_preset else None,
        ink_hex=preset.get("ink") if is_light_preset else None,
    )
    dark_pal = build_poster_palette(accent_hex, "dark")

    l_bg = light_pal["bg"]
    l_s1 = light_pal["surfaces"]["surface_1"]
    l_s2 = light_pal["surfaces"]["surface_2"]
    l_soft = light_pal["accent_scale"]["100"]
    l_ink = ensure_apca_contrast(
        ensure_contrast_all(light_pal["semantic"]["text_primary"], (l_bg, l_s1, l_s2, l_soft), dark_bg=False, min_ratio=7.5),
        l_bg,
        dark_bg=False,
        min_lc=75.0,
    )
    l_muted = ensure_apca_contrast(
        ensure_contrast_all(light_pal["semantic"]["text_secondary"], (l_bg, l_s1, l_s2, l_soft), dark_bg=False, min_ratio=4.9),
        l_bg,
        dark_bg=False,
        min_lc=63.0,
    )
    l_accent = ensure_apca_contrast(
        ensure_contrast_all(light_pal["accent_scale"]["700"], (l_bg, l_s1, l_s2, l_soft), dark_bg=False, min_ratio=4.9),
        l_bg,
        dark_bg=False,
        min_lc=62.0,
    )
    l_tokens = {
        "bg": l_bg,
        "surface": l_s1,
        "surface_2": l_s2,
        "ink": l_ink,
        "muted": l_muted,
        "accent": l_accent,
        "accent_soft": l_soft,
        "border": light_pal["semantic"]["border_subtle"],
        "code_bg": l_s2,
        "shadow": light_pal["shadow_soft"],
    }

    d_bg = dark_pal["bg"]
    d_s1 = dark_pal["surfaces"]["surface_1"]
    d_s2 = dark_pal["surfaces"]["surface_2"]
    d_soft = d_s2
    d_ink = ensure_apca_contrast(
        ensure_contrast_all(dark_pal["semantic"]["text_primary"], (d_bg, d_s1, d_s2, d_soft), dark_bg=True, min_ratio=7.5),
        d_bg,
        dark_bg=True,
        min_lc=75.0,
    )
    d_muted = ensure_apca_contrast(
        ensure_contrast_all(dark_pal["semantic"]["text_secondary"], (d_bg, d_s1, d_s2, d_soft), dark_bg=True, min_ratio=4.9),
        d_bg,
        dark_bg=True,
        min_lc=63.0,
    )
    d_accent = ensure_apca_contrast(
        ensure_contrast_all(dark_pal["accent_scale"]["300"], (d_bg, d_s1, d_s2, d_soft), dark_bg=True, min_ratio=4.9),
        d_bg,
        dark_bg=True,
        min_lc=62.0,
    )
    d_tokens = {
        "bg": d_bg,
        "surface": d_s1,
        "surface_2": d_s2,
        "ink": d_ink,
        "muted": d_muted,
        "accent": d_accent,
        "accent_soft": d_soft,
        "border": dark_pal["semantic"]["border_subtle"],
        "code_bg": d_s2,
        "shadow": dark_pal["shadow_soft"],
    }
    return l_tokens, d_tokens


def build_web_paper(
    source_or_spec: Path | str | dict[str, Any],
    out_html: Path,
    *,
    palette_name: str = "academic-paper",
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """将 Markdown 单源论文或结构化论文 JSON 渲染为 Distill.pub 级零 CDN 离线交互式学术网页论文。"""
    if isinstance(source_or_spec, dict):
        spec = dict(source_or_spec)
        root_dir = base_dir or Path.cwd()
    else:
        src_path = Path(source_or_spec)
        root_dir = base_dir or src_path.parent
        if src_path.suffix.lower() == ".json":
            spec = json.loads(src_path.read_text(encoding="utf-8-sig"))
        else:
            import paper_ingest

            spec = paper_ingest.parse_markdown_paper(src_path.read_text(encoding="utf-8-sig"))
            bib_cfg = spec.get("bibliography")
            if bib_cfg and not spec.get("references"):
                bib_list = [bib_cfg] if isinstance(bib_cfg, str) else [str(x) for x in bib_cfg if x]
                chunks: list[str] = []
                for raw_bp in bib_list:
                    bp = Path(raw_bp)
                    if not bp.is_absolute():
                        bp = (root_dir / bp).resolve()
                    if bp.is_file():
                        chunks.append(bp.read_text(encoding="utf-8-sig").strip())
                if chunks:
                    combined = "\n\n".join(c for c in chunks if c)
                    spec["bibtex"] = combined
                    spec["references"] = paper_ingest.parse_bibtex(combined)

    pal_name = (palette_name or spec.get("palette") or "academic-paper").strip().lower()
    l_tok, d_tok = _build_web_paper_tokens(pal_name)

    raw_title = str(spec.get("title") or "未命名论文")
    title_esc = html.escape(raw_title)
    subtitle_esc = html.escape(str(spec.get("subtitle") or "")) if spec.get("subtitle") else ""
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", json.dumps(spec, ensure_ascii=False)))
    lang_attr = "zh-CN" if has_cjk else "en"
    article_type = html.escape(str(spec.get("article_type") or ("交互式学术论文" if has_cjk else "Interactive Paper")))

    authors_raw = spec.get("authors") or spec.get("author") or []
    authors_str = (
        ("，".join(str(a).strip() for a in authors_raw if str(a).strip()) if has_cjk else ", ".join(str(a).strip() for a in authors_raw if str(a).strip()))
        if isinstance(authors_raw, list)
        else str(authors_raw or "").strip()
    )
    affiliation_str = str(spec.get("affiliation") or "").strip()
    date_str = str(spec.get("date") or "").strip()

    refs_raw = list(spec.get("references") or [])
    if not refs_raw and isinstance(spec.get("bibtex"), str) and spec["bibtex"].strip():
        refs_raw = gbt7714.parse_bibtex_entries(spec["bibtex"])
    bib_info = gbt7714.format_bibliography(refs_raw, style="numeric") if refs_raw else None
    cite_map: dict[str, int] = dict(bib_info["key_to_index"]) if bib_info else {}
    if not cite_map:
        for _ci, _rf in enumerate(refs_raw, start=1):
            if isinstance(_rf, dict) and _rf.get("key"):
                cite_map[str(_rf["key"]).strip()] = _ci

    bib_items_meta: list[dict[str, Any]] = []
    full_bibtex_parts: list[str] = []
    if bib_info and bib_info.get("items"):
        for it in bib_info["items"]:
            idx_i = int(it["index"])
            key_i = str(it.get("key") or f"ref{idx_i}")
            raw_entry = it.get("entry") or {}
            btex = _entry_to_bibtex(raw_entry, idx_i)
            full_bibtex_parts.append(btex)
            bib_items_meta.append({
                "index": idx_i,
                "key": key_i,
                "text": str(it["text"]),
                "bibtex": btex,
            })
    else:
        for idx_i, rf in enumerate(refs_raw, start=1):
            key_i = str(rf.get("key") or f"ref{idx_i}") if isinstance(rf, dict) else f"ref{idx_i}"
            btex = _entry_to_bibtex(rf, idx_i)
            full_bibtex_parts.append(btex)
            bib_items_meta.append({
                "index": idx_i,
                "key": key_i,
                "text": _format_reference_item(rf),
                "bibtex": btex,
            })
    full_bibtex_str = "\n\n".join(full_bibtex_parts) if full_bibtex_parts else (
        f"@article{{paper2026,\n  title = {{{{{raw_title}}}}},\n  author = {{{authors_str or 'Anonymous'}}},\n  year = {{{date_str[:4] if len(date_str) >= 4 and date_str[:4].isdigit() else '2026'}}}\n}}"
    )
    idx_to_key = {item["index"]: item["key"] for item in bib_items_meta}

    # 预扫描交叉引用
    xref_map: dict[str, tuple[str, str]] = {}
    _p_fig = 0
    _p_tbl = 0
    _p_eq = 0
    _p_co: dict[str, int] = {"theorem": 0, "lemma": 0, "algorithm": 0, "note": 0}

    def _prescan_wp(sec_obj: dict[str, Any]) -> None:
        nonlocal _p_fig, _p_tbl, _p_eq
        for co in sec_obj.get("callouts", []):
            if isinstance(co, dict):
                ck = str(co.get("kind", "note")).strip().lower()
                if ck not in _p_co:
                    ck = "note"
                _p_co[ck] += 1
                if co.get("label"):
                    lbl = str(co["label"]).strip()
                    xref_map[lbl] = (f"{_CALLOUT_CN_NAMES.get(ck, '说明')} {_p_co[ck]}", _safe_xref_id(lbl))
        for eq in sec_obj.get("equations", []):
            _p_eq += 1
            if isinstance(eq, dict) and eq.get("label"):
                lbl = str(eq["label"]).strip()
                xref_map[lbl] = (f"式 ({_p_eq})", _safe_xref_id(lbl))
        for tbl in sec_obj.get("tables", []):
            _p_tbl += 1
            if isinstance(tbl, dict) and tbl.get("label"):
                lbl = str(tbl["label"]).strip()
                xref_map[lbl] = (f"表 {_p_tbl}", _safe_xref_id(lbl))
        for fig in sec_obj.get("figures", []):
            _p_fig += 1
            if isinstance(fig, dict) and fig.get("label"):
                lbl = str(fig["label"]).strip()
                xref_map[lbl] = (f"图 {_p_fig}", _safe_xref_id(lbl))
        for sub in sec_obj.get("subsections", []):
            if isinstance(sub, dict):
                _prescan_wp(sub)

    for _s in spec.get("sections", []):
        if isinstance(_s, dict):
            _prescan_wp(_s)

    footnotes_map: dict[str, str] = {str(k).strip(): str(v) for k, v in (spec.get("footnotes") or {}).items()}
    sidenote_order: list[str] = []
    emitted_sidenotes: set[str] = set()
    callout_counts: dict[str, int] = {"theorem": 0, "lemma": 0, "algorithm": 0, "note": 0}

    def _decorate_cites(rendered_html: str) -> str:
        def _repl(m: re.Match[str]) -> str:
            idx_s = m.group(1)
            k_val = html.escape(idx_to_key.get(int(idx_s), f"ref{idx_s}"))
            return f'<a class="cite-link wp-cite-trigger" href="#ref-{idx_s}" data-cite-idx="{idx_s}" data-cite-key="{k_val}">'
        return re.sub(r'<a class="cite-link" href="#ref-(\d+)">', _repl, rendered_html)

    def _inline_wp(val: str, *, allow_fn: bool = True) -> str:
        rendered = _render_inline_html(
            val,
            cite_map=cite_map,
            xref_map=xref_map,
            footnotes=footnotes_map if allow_fn else None,
            fn_order=sidenote_order if allow_fn else None,
            bib_info=bib_info,
            bib_style="numeric",
            cite_superscript=False,
        )
        return _decorate_cites(rendered)

    def _flush_new_sidenotes() -> str:
        chunks: list[str] = []
        for idx_s, fid in enumerate(sidenote_order, start=1):
            if fid in emitted_sidenotes:
                continue
            emitted_sidenotes.add(fid)
            fn_html = _inline_wp(footnotes_map.get(fid, ""), allow_fn=False)
            chunks.append(
                f'<aside class="wp-sidenote" id="fn-{idx_s}" aria-label="边注 {idx_s}">'
                f'<span class="wp-sidenote-num">{idx_s}.</span> {fn_html}</aside>'
            )
        return "\n".join(chunks)

    toc_items: list[tuple[int, str, str]] = []
    body_parts: list[str] = []
    sec_counter = 0
    sub_counter = 0
    fig_idx = 0
    tbl_idx = 0
    eq_idx = 0

    if spec.get("abstract") or spec.get("abstract_en"):
        toc_items.append((2, "摘要" if has_cjk else "Abstract", "sec-abstract"))

    def _emit_wp_sec(sec: dict[str, Any], level: int = 2) -> None:
        nonlocal sec_counter, sub_counter, fig_idx, tbl_idx, eq_idx
        tag = f"h{min(4, level)}"
        heading_text = str(sec.get("heading") or "").strip()
        if level == 2:
            sec_counter += 1
            sub_counter = 0
            sec_id = f"sec-{sec_counter}"
        elif level == 3:
            sub_counter += 1
            sec_id = f"sec-{sec_counter}-{sub_counter}"
        else:
            sec_id = f"sec-{sec_counter}-{sub_counter}-{len(body_parts)}"

        if heading_text:
            if level in (2, 3):
                toc_items.append((level, heading_text, sec_id))
            body_parts.append(f'<{tag} id="{sec_id}" class="wp-heading">{html.escape(heading_text)}</{tag}>')

        def _p(val: Any) -> None:
            p_html = _inline_wp(str(val))
            sn_html = _flush_new_sidenotes()
            if sn_html:
                body_parts.append(sn_html)
            body_parts.append(f"<p>{p_html}</p>")

        def _ul(items: list[Any]) -> None:
            if not items:
                return
            lis = "".join(f"<li>{_inline_wp(str(x))}</li>" for x in items)
            sn_html = _flush_new_sidenotes()
            if sn_html:
                body_parts.append(sn_html)
            body_parts.append(f"<ul>{lis}</ul>")

        def _ol(items: list[Any]) -> None:
            if not items:
                return
            lis = "".join(f"<li>{_inline_wp(str(x))}</li>" for x in items)
            sn_html = _flush_new_sidenotes()
            if sn_html:
                body_parts.append(sn_html)
            body_parts.append(f"<ol>{lis}</ol>")

        def _co(co: Any) -> None:
            if not isinstance(co, dict):
                return
            ck = str(co.get("kind", "note")).strip().lower()
            if ck not in callout_counts:
                ck = "note"
            callout_counts[ck] += 1
            cn_name = _CALLOUT_CN_NAMES.get(ck, "说明")
            ctitle = str(co.get("title") or "").strip()
            head = f"{cn_name} {callout_counts[ck]}" + (f"（{ctitle}）" if ctitle else "")
            co_lbl = str(co.get("label") or "").strip()
            co_id = f' id="xref-{_safe_xref_id(co_lbl)}"' if co_lbl else ""
            lines = [ln for ln in str(co.get("body") or "").splitlines() if ln.strip()]
            inner = "".join(f"<p>{_inline_wp(ln)}</p>" for ln in lines)
            sn_html = _flush_new_sidenotes()
            if sn_html:
                body_parts.append(sn_html)
            body_parts.append(
                f'<div class="wp-callout" data-kind="{html.escape(ck)}"{co_id}>'
                f'<div class="wp-callout-title">{html.escape(head)}</div>'
                f'<div class="wp-callout-body">{inner}</div></div>'
            )

        def _cb(cb: Any) -> None:
            code_str = cb.get("code", "") if isinstance(cb, dict) else str(cb)
            lang = str(cb.get("lang") or cb.get("language") or "") if isinstance(cb, dict) else ""
            cap = str(cb.get("caption") or "") if isinstance(cb, dict) else ""
            head_parts = [p for p in (lang.upper() if lang else "", cap) if p]
            head_html = f'<div class="wp-code-head">{html.escape(" · ".join(head_parts))}</div>' if head_parts else ""
            body_parts.append(
                f'<div class="wp-code-wrap">{head_html}<pre class="wp-code-block"><code>{html.escape(str(code_str))}</code></pre></div>'
            )

        def _eq(eq: Any) -> None:
            nonlocal eq_idx
            eq_idx += 1
            expr = eq["expr"] if isinstance(eq, dict) else str(eq)
            raw_num = str(eq.get("number")).strip().strip("()") if (isinstance(eq, dict) and eq.get("number") is not None) else ""
            num_str = f"({raw_num})" if raw_num else f"({eq_idx})"
            eq_lbl = eq.get("label") if isinstance(eq, dict) else None
            eq_id = f' id="xref-{_safe_xref_id(str(eq_lbl))}"' if eq_lbl else ""
            body_parts.append(
                f'<div class="wp-eq-row eq-block"{eq_id}>'
                f'<div class="wp-eq-expr eq-math">{_latex_to_math_html(expr)}</div>'
                f'<span class="wp-eq-num eq-num">{html.escape(num_str)}</span></div>'
            )

        def _tbl(tbl: Any) -> None:
            nonlocal tbl_idx
            tbl_idx += 1
            cap = _inline_wp(str(tbl.get("caption") or f"表 {tbl_idx}"), allow_fn=False)
            tbl_lbl = tbl.get("label")
            tbl_id = f' id="xref-{_safe_xref_id(str(tbl_lbl))}"' if tbl_lbl else ""
            headers_list = tbl.get("headers", [])
            ths = "".join(f'<th scope="col">{_inline_wp(str(h), allow_fn=False)}</th>' for h in headers_list)
            trs: list[str] = []
            for r in tbl.get("rows", []):
                tds = "".join(
                    f'<td class="{"num" if isinstance(v, (int, float)) else ""}">{_inline_wp(str(v), allow_fn=False)}</td>'
                    for v in r
                )
                trs.append(f"<tr>{tds}</tr>")
            note_raw = str(tbl.get("note") or "").strip()
            note_html = f'<div class="wp-tbl-note">{_inline_wp(note_raw, allow_fn=False)}</div>' if note_raw else ""
            body_parts.append(
                f'<figure class="wp-tbl-block"{tbl_id}><figcaption>{cap}</figcaption>'
                f'<div class="wp-table-wrap wp-table-scroll"><table><thead><tr>{ths}</tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></div>{note_html}</figure>'
            )

        def _fig(fig: Any) -> None:
            nonlocal fig_idx
            if not isinstance(fig, dict):
                return
            raw_p = fig.get("path")
            if not raw_p:
                return
            fp = Path(raw_p)
            if not fp.is_absolute():
                fp = (root_dir / fp).resolve()
            if not fp.is_file():
                raise FileNotFoundError(f"插图文件不存在：{fp}")
            fig_idx += 1
            uri = _inline_image_data_uri(fp)
            cap_plain = str(fig.get("caption") or f"图 {fig_idx}").strip()
            cap_esc = html.escape(cap_plain)
            cap_rich = _inline_wp(cap_plain, allow_fn=False)
            zoom_hint = " · 点击查看大图" if has_cjk else " · Click to zoom"
            fig_lbl = fig.get("label")
            fig_id = f' id="xref-{_safe_xref_id(str(fig_lbl))}"' if fig_lbl else ""
            body_parts.append(
                f'<figure class="wp-fig-card"{fig_id}>'
                f'<button type="button" class="wp-fig-trigger" data-fig-src="{uri}" data-fig-caption="{cap_esc}" '
                f'aria-label="放大查看图表：{cap_esc}">'
                f'<img src="{uri}" alt="{cap_esc}"/>'
                f"</button>"
                f'<figcaption>{cap_rich}<span class="wp-fig-hint">{zoom_hint}</span></figcaption></figure>'
            )

        blocks = sec.get("blocks")
        if isinstance(blocks, list) and blocks:
            paras = sec.get("paragraphs", [])
            bullets = sec.get("bullets", [])
            obullets = sec.get("ordered_bullets", [])
            callouts = sec.get("callouts", [])
            code_blocks = sec.get("code_blocks", [])
            equations = sec.get("equations", [])
            tables = sec.get("tables", [])
            figures = sec.get("figures", [])
            used: dict[str, set[int]] = {k: set() for k in ("paragraph", "bullets", "ordered_bullets", "callout", "code", "equation", "table", "figure")}
            smap = {
                "paragraph": (paras, _p),
                "callout": (callouts, _co),
                "code": (code_blocks, _cb),
                "equation": (equations, _eq),
                "table": (tables, _tbl),
                "figure": (figures, _fig),
            }
            for blk in blocks:
                if not isinstance(blk, dict):
                    continue
                bt = str(blk.get("type") or "").strip().lower()
                if bt in smap:
                    arr, fn = smap[bt]
                    bi = blk.get("index")
                    if isinstance(bi, int) and 0 <= bi < len(arr) and bi not in used[bt]:
                        used[bt].add(bi)
                        fn(arr[bi])
                elif bt == "bullets":
                    if "start" in blk and "end" in blk:
                        s_i, e_i = max(0, int(blk["start"])), min(len(bullets), int(blk["end"]))
                        chunk = [bullets[k] for k in range(s_i, e_i) if k not in used["bullets"]]
                        used["bullets"].update(range(s_i, e_i))
                        _ul(chunk)
                    elif isinstance(blk.get("index"), int) and 0 <= blk["index"] < len(bullets) and blk["index"] not in used["bullets"]:
                        used["bullets"].add(blk["index"])
                        _ul([bullets[blk["index"]]])
                elif bt == "ordered_bullets":
                    if "start" in blk and "end" in blk:
                        s_i, e_i = max(0, int(blk["start"])), min(len(obullets), int(blk["end"]))
                        chunk = [obullets[k] for k in range(s_i, e_i) if k not in used["ordered_bullets"]]
                        used["ordered_bullets"].update(range(s_i, e_i))
                        _ol(chunk)
                    elif isinstance(blk.get("index"), int) and 0 <= blk["index"] < len(obullets) and blk["index"] not in used["ordered_bullets"]:
                        used["ordered_bullets"].add(blk["index"])
                        _ol([obullets[blk["index"]]])
            for i_p, pv in enumerate(paras):
                if i_p not in used["paragraph"]:
                    _p(pv)
            rem_b = [b for i_b, b in enumerate(bullets) if i_b not in used["bullets"]]
            if rem_b:
                _ul(rem_b)
            rem_ob = [b for i_b, b in enumerate(obullets) if i_b not in used["ordered_bullets"]]
            if rem_ob:
                _ol(rem_ob)
            for i_c, cv in enumerate(callouts):
                if i_c not in used["callout"]:
                    _co(cv)
            for i_cb, cbv in enumerate(code_blocks):
                if i_cb not in used["code"]:
                    _cb(cbv)
            for i_e, ev in enumerate(equations):
                if i_e not in used["equation"]:
                    _eq(ev)
            for i_t, tv in enumerate(tables):
                if i_t not in used["table"]:
                    _tbl(tv)
            for i_f, fv in enumerate(figures):
                if i_f not in used["figure"]:
                    _fig(fv)
        else:
            for pv in sec.get("paragraphs", []):
                _p(pv)
            if sec.get("bullets"):
                _ul(sec["bullets"])
            if sec.get("ordered_bullets"):
                _ol(sec["ordered_bullets"])
            for cv in sec.get("callouts", []):
                _co(cv)
            for cbv in sec.get("code_blocks", []):
                _cb(cbv)
            for ev in sec.get("equations", []):
                _eq(ev)
            for tv in sec.get("tables", []):
                _tbl(tv)
            for fv in sec.get("figures", []):
                _fig(fv)

        for sub in sec.get("subsections", []):
            if isinstance(sub, dict):
                _emit_wp_sec(sub, level + 1)

    for _sec in spec.get("sections", []):
        if isinstance(_sec, dict):
            _emit_wp_sec(_sec, level=2)

    # 若有未在正文显式引用的脚注，追加于文末边注
    for fid, ftxt in footnotes_map.items():
        if fid not in emitted_sidenotes:
            if fid not in sidenote_order:
                sidenote_order.append(fid)
            idx_s = sidenote_order.index(fid) + 1
            emitted_sidenotes.add(fid)
            body_parts.append(
                f'<aside class="wp-sidenote" id="fn-{idx_s}" aria-label="边注 {idx_s}">'
                f'<span class="wp-sidenote-num">{idx_s}.</span> {_inline_wp(ftxt, allow_fn=False)}</aside>'
            )

    if bib_items_meta:
        toc_items.append((2, "参考文献" if has_cjk else "References", "sec-references"))
    toc_items.append((2, "引用与 BibTeX" if has_cjk else "Citation & BibTeX", "sec-bibtex"))

    toc_li_html = "\n".join(
        f'<li class="toc-lvl-{lvl}"><a class="wp-toc-link" href="#{sid}">{html.escape(htxt)}</a></li>'
        for lvl, htxt, sid in toc_items
    )

    abstract_section_html = ""
    if spec.get("abstract") or spec.get("abstract_en") or spec.get("keywords") or spec.get("keywords_en"):
        abs_parts: list[str] = [f'<section class="wp-abstract" id="sec-abstract" aria-labelledby="abs-title"><h2 id="abs-title">{"摘要" if has_cjk else "Abstract"}</h2>']
        if spec.get("abstract"):
            abs_parts.append(f"<p>{_inline_wp(str(spec['abstract']), allow_fn=False)}</p>")
        kw_raw = spec.get("keywords")
        if kw_raw:
            kw_s = "；".join(str(k) for k in kw_raw) if isinstance(kw_raw, list) else str(kw_raw)
            abs_parts.append(f'<p class="wp-keywords"><strong>{"关键词：" if has_cjk else "Keywords: "}</strong>{html.escape(kw_s)}</p>')
        if spec.get("abstract_en"):
            abs_parts.append(f"<p><strong>Abstract: </strong>{_inline_wp(str(spec['abstract_en']), allow_fn=False)}</p>")
        kw_en_raw = spec.get("keywords_en")
        if kw_en_raw:
            kw_en_s = "; ".join(str(k) for k in kw_en_raw) if isinstance(kw_en_raw, list) else str(kw_en_raw)
            abs_parts.append(f'<p class="wp-keywords"><strong>Keywords: </strong>{html.escape(kw_en_s)}</p>')
        abs_parts.append("</section>")
        abstract_section_html = "\n".join(abs_parts)

    refs_section_html = ""
    if bib_items_meta:
        ref_lis = "\n".join(
            f'<li id="ref-{item["index"]}"><span class="wp-ref-idx">[{item["index"]}]</span> {html.escape(item["text"])}</li>'
            for item in bib_items_meta
        )
        refs_section_html = (
            f'<section class="wp-refs" id="sec-references" aria-labelledby="refs-title">'
            f'<h2 id="refs-title">{"参考文献" if has_cjk else "References"}</h2>'
            f'<ol class="wp-ref-list">{ref_lis}</ol></section>'
        )

    bibtex_section_html = (
        f'<section class="wp-bibtex-sec" id="sec-bibtex" aria-labelledby="bibtex-title">'
        f'<div class="wp-bibtex-head"><h2 id="bibtex-title">{"引用与 BibTeX" if has_cjk else "Citation & BibTeX"}</h2>'
        f'<button type="button" class="wp-btn" id="wp-copy-bib-bottom" aria-label="复制完整 BibTeX">{"复制全部 BibTeX" if has_cjk else "Copy BibTeX"}</button></div>'
        f'<pre class="wp-code-block" id="wp-full-bibtex"><code>{html.escape(full_bibtex_str)}</code></pre></section>'
    )

    bib_json_safe = json.dumps(bib_items_meta, ensure_ascii=False).replace("</", "<\\/")
    placeholder_svg = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIxIiBoZWlnaHQ9IjEiLz4="

    meta_items: list[str] = []
    if authors_str:
        meta_items.append(f'<span class="wp-meta-author">{html.escape(authors_str)}</span>')
    if affiliation_str:
        meta_items.append(f'<span class="wp-meta-affil">{html.escape(affiliation_str)}</span>')
    if date_str:
        meta_items.append(f'<span class="wp-meta-date">{html.escape(date_str)}</span>')
    meta_html = '<div class="wp-meta">' + " · ".join(meta_items) + "</div>" if meta_items else ""

    html_doc = f"""<!doctype html>
<html lang="{lang_attr}">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{title_esc}</title>
<style>
:root {{
  color-scheme: light dark;
  --wp-bg: {l_tok['bg']};
  --wp-surface: {l_tok['surface']};
  --wp-surface-2: {l_tok['surface_2']};
  --wp-ink: {l_tok['ink']};
  --wp-muted: {l_tok['muted']};
  --wp-accent: {l_tok['accent']};
  --wp-accent-soft: {l_tok['accent_soft']};
  --wp-border: {l_tok['border']};
  --wp-code-bg: {l_tok['code_bg']};
  --wp-shadow: {l_tok['shadow']};
  --wp-serif: "Noto Serif SC", "Source Han Serif SC", "Songti SC", Georgia, "Times New Roman", serif;
  --wp-sans: "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif;
  --wp-mono: "JetBrains Mono", "Cascadia Code", Consolas, ui-monospace, monospace;
}}
:root[data-theme="light"] {{
  color-scheme: light;
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
  --wp-bg: {d_tok['bg']};
  --wp-surface: {d_tok['surface']};
  --wp-surface-2: {d_tok['surface_2']};
  --wp-ink: {d_tok['ink']};
  --wp-muted: {d_tok['muted']};
  --wp-accent: {d_tok['accent']};
  --wp-accent-soft: {d_tok['accent_soft']};
  --wp-border: {d_tok['border']};
  --wp-code-bg: {d_tok['code_bg']};
  --wp-shadow: {d_tok['shadow']};
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --wp-bg: {d_tok['bg']};
    --wp-surface: {d_tok['surface']};
    --wp-surface-2: {d_tok['surface_2']};
    --wp-ink: {d_tok['ink']};
    --wp-muted: {d_tok['muted']};
    --wp-accent: {d_tok['accent']};
    --wp-accent-soft: {d_tok['accent_soft']};
    --wp-border: {d_tok['border']};
    --wp-code-bg: {d_tok['code_bg']};
    --wp-shadow: {d_tok['shadow']};
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{
  background: var(--wp-bg);
  color: var(--wp-ink);
  font-family: var(--wp-sans);
  line-height: 1.75;
  scroll-behavior: smooth;
  max-width: 100%;
}}
body {{
  margin: 0;
  background: var(--wp-bg);
  color: var(--wp-ink);
  font-size: 1rem;
  max-width: 100%;
  overflow-x: clip;
}}
.wp-progress {{
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 3px;
  background: transparent;
  z-index: 60;
  pointer-events: none;
}}
.wp-progress-bar {{
  height: 100%;
  width: 0%;
  background: var(--wp-accent);
  transition: width 80ms linear;
}}
.wp-topbar {{
  position: static;
  border-bottom: 1px solid var(--wp-border);
  background: var(--wp-surface);
  padding: 0.6rem 1rem;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}}
.wp-topbar-brand {{
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--wp-accent);
  letter-spacing: 0.04em;
}}
.wp-topbar-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}}
.wp-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 32px;
  min-width: 32px;
  padding: 0.35rem 0.75rem;
  border: 1px solid var(--wp-border);
  border-radius: 6px;
  background: var(--wp-surface-2);
  color: var(--wp-ink);
  font-family: var(--wp-sans);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 120ms ease, background 120ms ease;
}}
.wp-btn:hover, .wp-btn:focus-visible {{
  border-color: var(--wp-accent);
  outline: 2px solid var(--wp-accent);
  outline-offset: 2px;
}}
.wp-shell {{
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 1.5rem 1rem 4rem;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1.5rem;
}}
.wp-rail-left {{
  display: none;
}}
.wp-rail-right {{
  display: none;
}}
.wp-mobile-toc {{
  margin: 0 0 1.25rem;
  padding: 0.65rem 0.85rem;
  border: 1px solid var(--wp-border);
  border-radius: 8px;
  background: var(--wp-surface);
}}
.wp-mobile-toc summary {{
  cursor: pointer;
  font-weight: 700;
  color: var(--wp-ink);
  min-height: 28px;
  line-height: 28px;
}}
.wp-toc ul {{
  list-style: none;
  margin: 0.5rem 0 0;
  padding: 0;
}}
.wp-toc li {{
  margin: 0.15rem 0;
}}
.wp-toc li.toc-lvl-3 {{
  padding-left: 0.85rem;
}}
.wp-toc-link {{
  display: block;
  min-height: 28px;
  padding: 0.25rem 0.5rem;
  border-left: 2px solid transparent;
  color: var(--wp-muted);
  text-decoration: none;
  font-size: 0.875rem;
  line-height: 1.4;
  overflow-wrap: anywhere;
}}
.wp-toc-link:hover, .wp-toc-link:focus-visible, .wp-toc-link.is-active {{
  color: var(--wp-accent);
  border-left-color: var(--wp-accent);
  font-weight: 600;
}}
.wp-main {{
  min-width: 0;
  max-width: 100%;
}}
.wp-article {{
  min-width: 0;
  max-width: 100%;
}}
.wp-hero {{
  padding-bottom: 1.25rem;
  border-bottom: 1px solid var(--wp-border);
  margin-bottom: 1.5rem;
}}
.wp-eyebrow {{
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--wp-accent);
  background: var(--wp-accent-soft);
  padding: 0.2rem 0.55rem;
  border-radius: 4px;
  margin-bottom: 0.65rem;
}}
.wp-hero h1 {{
  margin: 0 0 0.5rem;
  font-family: var(--wp-serif);
  font-size: clamp(1.5rem, 3.2vw, 2.25rem);
  line-height: 1.28;
  color: var(--wp-ink);
  overflow-wrap: anywhere;
}}
.wp-subtitle {{
  margin: 0 0 0.75rem;
  font-size: 1.0625rem;
  color: var(--wp-muted);
  overflow-wrap: anywhere;
}}
.wp-meta {{
  font-size: 0.9rem;
  color: var(--wp-muted);
  overflow-wrap: anywhere;
}}
.wp-abstract {{
  background: var(--wp-surface);
  border-left: 3px solid var(--wp-accent);
  border-radius: 0 8px 8px 0;
  padding: 1rem 1.15rem;
  margin: 0 0 1.75rem;
}}
.wp-abstract h2 {{
  margin: 0 0 0.5rem;
  font-size: 1.05rem;
  color: var(--wp-accent);
}}
.wp-abstract p {{
  margin: 0.4rem 0;
  font-size: 0.95rem;
}}
.wp-keywords {{
  color: var(--wp-muted);
}}
.wp-heading {{
  font-family: var(--wp-serif);
  color: var(--wp-ink);
  scroll-margin-top: 1.5rem;
  overflow-wrap: anywhere;
}}
h2.wp-heading {{
  font-size: 1.375rem;
  margin: 2rem 0 0.75rem;
  padding-bottom: 0.3rem;
  border-bottom: 1px solid var(--wp-border);
}}
h3.wp-heading {{
  font-size: 1.125rem;
  margin: 1.4rem 0 0.5rem;
}}
h4.wp-heading {{
  font-size: 1rem;
  margin: 1.1rem 0 0.4rem;
}}
.wp-article p, .wp-article li {{
  overflow-wrap: anywhere;
  word-break: break-word;
}}
.wp-article a {{
  color: var(--wp-accent);
  text-decoration: underline;
  text-underline-offset: 2px;
}}
.wp-article a.cite-link, .wp-article a.fn-ref {{
  display: inline;
  font-weight: 600;
  text-decoration: none;
  padding: 0 0.1rem;
}}
.wp-article a.cite-link:hover, .wp-article a.cite-link:focus-visible,
.wp-article a.fn-ref:hover, .wp-article a.fn-ref:focus-visible {{
  text-decoration: underline;
  outline: 2px solid var(--wp-accent);
  outline-offset: 1px;
}}
.wp-sidenote {{
  margin: 0.65rem 0 1rem;
  padding: 0.65rem 0.85rem;
  border-left: 2px solid var(--wp-accent);
  background: var(--wp-surface);
  border-radius: 0 6px 6px 0;
  font-size: 0.875rem;
  line-height: 1.55;
  color: var(--wp-muted);
  overflow-wrap: anywhere;
}}
.wp-sidenote-num {{
  font-weight: 700;
  color: var(--wp-accent);
  margin-right: 0.25rem;
}}
.wp-callout {{
  margin: 1.25rem 0;
  padding: 0.85rem 1rem;
  border: 1px solid var(--wp-border);
  border-left: 3px solid var(--wp-accent);
  border-radius: 0 8px 8px 0;
  background: var(--wp-surface);
}}
.wp-callout-title {{
  font-weight: 700;
  color: var(--wp-accent);
  margin-bottom: 0.35rem;
}}
.wp-code-wrap {{
  margin: 1.25rem 0;
  border: 1px solid var(--wp-border);
  border-radius: 8px;
  overflow: hidden;
  max-width: 100%;
}}
.wp-code-head {{
  background: var(--wp-surface);
  color: var(--wp-muted);
  font-size: 0.8125rem;
  font-weight: 600;
  padding: 0.35rem 0.75rem;
  border-bottom: 1px solid var(--wp-border);
}}
.wp-code-block {{
  margin: 0;
  padding: 0.85rem 1rem;
  background: var(--wp-code-bg);
  color: var(--wp-ink);
  font-family: var(--wp-mono);
  font-size: 0.875rem;
  line-height: 1.55;
  overflow-x: auto;
  max-width: 100%;
}}
.inline-code {{
  font-family: var(--wp-mono);
  font-size: 0.875em;
  background: var(--wp-code-bg);
  color: var(--wp-ink);
  padding: 0.1em 0.35em;
  border-radius: 4px;
}}
.wp-eq-row, .eq-block {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 1.15rem 0;
  padding: 0.65rem 0.85rem;
  background: var(--wp-surface);
  border-radius: 6px;
  max-width: 100%;
}}
.wp-eq-expr, .eq-math {{
  flex: 1 1 auto;
  min-width: 0;
  overflow-x: auto;
  text-align: center;
  padding: 6px 4px;
  font-family: var(--wp-serif);
  font-size: 1.05rem;
  line-height: 1.6;
}}
.wp-eq-num, .eq-num {{
  flex: 0 0 auto;
  margin-left: 8px;
  color: var(--wp-muted);
  font-size: 0.875rem;
}}
.math-inline {{ font-family: var(--wp-serif); font-style: italic; padding-right: 0.06em; }}
.math-inline sub, .math-inline sup, .wp-eq-expr sub, .wp-eq-expr sup {{ line-height: 0; font-size: 0.72em; }}
.math-frac {{ display: inline-flex; flex-direction: column; align-items: stretch; vertical-align: middle; margin: 0 0.16em; line-height: 1.15; text-align: center; }}
.math-num {{ border-bottom: 1px solid currentColor; padding: 0 0.22em 0.08em; }}
.math-den {{ padding: 0.08em 0.22em 0; }}
.math-bigop, .math-op {{ display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; line-height: 1.05; margin: 0 0.16em; font-style: normal; }}
.math-op-sym {{ font-size: 1.32em; line-height: 1.05; font-style: normal; }}
.math-op-sup, .math-op-sub, .math-op-upper, .math-op-lower {{ font-size: 0.65em; line-height: 1.08; }}
.math-accent {{ position: relative; display: inline-block; line-height: 1; vertical-align: baseline; margin: 0 0.05em; }}
.math-accent-mark {{ position: absolute; left: 50%; top: -0.44em; transform: translateX(-50%); font-style: normal; font-size: 0.78em; line-height: 1; pointer-events: none; }}
.math-accent-base {{ display: inline; line-height: inherit; }}
.math-sqrt {{ display: inline-flex; align-items: baseline; }}
.math-sqrt::before {{ content: "√"; font-style: normal; margin-right: 0.05em; }}
.math-radicand {{ border-top: 1px solid currentColor; padding: 0 0.15em; }}
.math-rm, .m-num {{ font-style: normal; }}
.math-bf {{ font-style: normal; font-weight: 700; }}
.math-quad {{ display: inline-block; }}
.wp-tbl-block {{
  margin: 1.4rem 0;
  max-width: 100%;
}}
.wp-tbl-block figcaption {{
  font-weight: 700;
  font-size: 0.9375rem;
  margin-bottom: 0.45rem;
  color: var(--wp-ink);
}}
.wp-table-wrap,
.wp-table-scroll {{
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}}
.wp-tbl-block table {{
  width: 100%;
  min-width: 460px;
  border-collapse: collapse;
  border-top: 2px solid var(--wp-ink);
  border-bottom: 2px solid var(--wp-ink);
  font-size: 0.9rem;
}}
.wp-tbl-block th {{
  text-align: left;
  font-weight: 700;
  padding: 0.5rem 0.65rem;
  border-bottom: 1px solid var(--wp-ink);
  color: var(--wp-ink);
  min-width: 6.5em;
  white-space: normal;
}}
.wp-tbl-block td {{
  padding: 0.45rem 0.65rem;
  border-bottom: 1px solid var(--wp-border);
  color: var(--wp-ink);
  min-width: 6.5em;
  white-space: normal;
}}
.wp-tbl-block td.num {{
  font-variant-numeric: tabular-nums;
}}
.wp-tbl-note {{
  margin-top: 0.4rem;
  font-size: 0.85rem;
  color: var(--wp-muted);
}}
.wp-fig-card {{
  margin: 1.4rem 0;
  padding: 0.75rem;
  border: 1px solid var(--wp-border);
  border-radius: 8px;
  background: var(--wp-surface);
  max-width: 100%;
}}
.wp-fig-trigger {{
  display: block;
  width: 100%;
  min-height: 44px;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: zoom-in;
}}
.wp-fig-trigger img {{
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
  border-radius: 4px;
}}
.wp-fig-card figcaption {{
  margin-top: 0.55rem;
  font-size: 0.875rem;
  color: var(--wp-muted);
  text-align: center;
}}
.wp-fig-hint {{
  color: var(--wp-muted);
  font-size: 0.82rem;
}}
:root[data-theme="dark"] .wp-fig-trigger img,
:root[data-theme="dark"] .wp-lightbox-body img {{
  filter: brightness(0.93) contrast(1.02);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .wp-fig-trigger img,
  :root:not([data-theme="light"]) .wp-lightbox-body img {{
    filter: brightness(0.93) contrast(1.02);
  }}
}}
@media (max-width: 680px) {{
  .wp-topbar {{
    justify-content: flex-end;
  }}
  .wp-topbar-brand {{
    display: none;
  }}
  .wp-eq-row, .eq-block {{
    padding: 0.55rem 0.6rem;
    gap: 0.45rem;
  }}
  .wp-eq-expr, .eq-math {{
    font-size: 0.88rem;
    white-space: normal;
    line-height: 1.85;
  }}
  .wp-eq-num, .eq-num {{
    font-size: 0.8rem;
    margin-left: 4px;
  }}
}}
.wp-refs, .wp-bibtex-sec {{
  margin-top: 2.25rem;
  padding-top: 1.25rem;
  border-top: 1px solid var(--wp-border);
}}
.wp-refs h2, .wp-bibtex-sec h2 {{
  font-family: var(--wp-serif);
  font-size: 1.3rem;
  margin: 0 0 0.85rem;
  color: var(--wp-ink);
}}
.wp-ref-list {{
  list-style: none;
  padding: 0;
  margin: 0;
}}
.wp-ref-list li {{
  margin-bottom: 0.6rem;
  font-size: 0.9rem;
  color: var(--wp-ink);
  overflow-wrap: anywhere;
}}
.wp-ref-idx {{
  font-weight: 700;
  color: var(--wp-accent);
  margin-right: 0.35rem;
}}
.wp-bibtex-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.65rem;
}}
.wp-cite-popover {{
  position: fixed;
  z-index: 80;
  max-width: min(360px, calc(100vw - 24px));
  padding: 0.85rem 1rem;
  border: 1px solid var(--wp-border);
  border-radius: 8px;
  background: var(--wp-surface);
  color: var(--wp-ink);
  box-shadow: var(--wp-shadow);
  font-size: 0.875rem;
}}
.wp-cite-popover-text {{
  margin: 0 0 0.65rem;
  line-height: 1.5;
  overflow-wrap: anywhere;
}}
.wp-cite-popover-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  align-items: center;
}}
.wp-lightbox {{
  max-width: min(92vw, 1080px);
  max-height: 90vh;
  padding: 1rem;
  border: 1px solid var(--wp-border);
  border-radius: 10px;
  background: var(--wp-surface);
  color: var(--wp-ink);
}}
.wp-lightbox::backdrop {{
  background: rgba(10, 12, 16, 0.72);
}}
.wp-lightbox-bar {{
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-bottom: 0.65rem;
}}
.wp-lightbox-body {{
  overflow: auto;
  max-height: 70vh;
  text-align: center;
}}
.wp-lightbox-body img {{
  max-width: 100%;
  height: auto;
  transition: transform 140ms ease;
}}
.wp-lightbox-body img.is-zoomed {{
  transform: scale(1.45);
  transform-origin: top center;
}}
.wp-lightbox-cap {{
  margin: 0.65rem 0 0;
  font-size: 0.9rem;
  color: var(--wp-muted);
  text-align: center;
}}
.wp-toast {{
  position: fixed;
  bottom: 1.25rem;
  right: 1.25rem;
  z-index: 90;
  padding: 0.6rem 0.95rem;
  border: 1px solid var(--wp-accent);
  border-radius: 8px;
  background: var(--wp-surface);
  color: var(--wp-ink);
  font-size: 0.875rem;
  font-weight: 600;
  box-shadow: var(--wp-shadow);
}}
.wp-footer {{
  border-top: 1px solid var(--wp-border);
  padding: 1.25rem 1rem;
  text-align: center;
  font-size: 0.85rem;
  color: var(--wp-muted);
}}
@media (min-width: 1120px) {{
  .wp-topbar {{
    display: none;
  }}
  .wp-mobile-toc {{
    display: none;
  }}
  .wp-shell {{
    grid-template-columns: 220px minmax(0, 1fr) 240px;
    gap: 1.75rem;
    padding: 2.25rem 1.5rem 5rem;
  }}
  .wp-rail-left {{
    display: block;
  }}
  .wp-rail-sticky {{
    position: sticky;
    top: 1.75rem;
  }}
  .wp-rail-actions {{
    margin-top: 1rem;
    padding-top: 0.85rem;
    border-top: 1px solid var(--wp-border);
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }}
  .wp-rail-right {{
    display: block;
  }}
  .wp-main {{
    position: relative;
    max-width: 68ch;
    width: 100%;
    margin: 0 auto;
  }}
  .wp-sidenote {{
    float: right;
    clear: right;
    width: 220px;
    margin: 0.15rem -252px 1rem 1rem;
    padding: 0.5rem 0.7rem;
    font-size: 0.825rem;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  html {{ scroll-behavior: auto; }}
  *, *::before, *::after {{ transition: none !important; animation: none !important; }}
}}
</style>
</head>
<body>
<div class="wp-progress" aria-hidden="true"><div class="wp-progress-bar" id="wp-progress-bar"></div></div>

<header class="wp-topbar">
  <span class="wp-topbar-brand">{article_type}</span>
  <div class="wp-topbar-actions">
    <button type="button" class="wp-btn" id="wp-theme-toggle-mobile" aria-label="切换深浅色模式">{"深色模式" if has_cjk else "Dark Mode"}</button>
    <button type="button" class="wp-btn" id="wp-copy-bib-mobile" aria-label="复制完整 BibTeX">{"复制 BibTeX" if has_cjk else "Copy BibTeX"}</button>
  </div>
</header>

<div class="wp-shell">
  <aside class="wp-rail-left">
    <div class="wp-rail-sticky">
      <nav class="wp-toc" aria-label="文章目录">
        <ul>{toc_li_html}</ul>
      </nav>
      <div class="wp-rail-actions">
        <button type="button" class="wp-btn" id="wp-theme-toggle" aria-label="切换深浅色模式">{"深色模式" if has_cjk else "Dark Mode"}</button>
        <button type="button" class="wp-btn" id="wp-copy-all-bib" aria-label="复制完整 BibTeX">{"复制 BibTeX" if has_cjk else "Copy BibTeX"}</button>
      </div>
    </div>
  </aside>

  <main class="wp-main" id="main-content">
    <details class="wp-mobile-toc">
      <summary>{"文章目录" if has_cjk else "Table of Contents"}</summary>
      <nav class="wp-toc" aria-label="移动端文章目录">
        <ul>{toc_li_html}</ul>
      </nav>
    </details>

    <article class="wp-article">
      <div class="wp-hero">
        <span class="wp-eyebrow">{article_type}</span>
        <h1>{title_esc}</h1>
        {f'<p class="wp-subtitle">{subtitle_esc}</p>' if subtitle_esc else ''}
        {meta_html}
      </div>
      {abstract_section_html}
      {"".join(body_parts)}
      {refs_section_html}
      {bibtex_section_html}
    </article>
  </main>

  <div class="wp-rail-right" aria-hidden="true"></div>
</div>

<footer class="wp-footer">
  <span>{title_esc} · Offline Interactive Academic Paper</span>
</footer>

<div class="wp-cite-popover" id="wp-cite-popover" role="dialog" aria-label="参考文献预览" hidden>
  <p class="wp-cite-popover-text" id="wp-cite-popover-text"></p>
  <div class="wp-cite-popover-actions">
    <button type="button" class="wp-btn" id="wp-cite-copy-btn" aria-label="复制该条 BibTeX">{"复制 BibTeX" if has_cjk else "Copy BibTeX"}</button>
    <a class="wp-btn" id="wp-cite-jump-link" href="#sec-references">{"跳转参考文献" if has_cjk else "View Reference"}</a>
    <button type="button" class="wp-btn" id="wp-cite-close-btn" aria-label="关闭引用预览">{"关闭" if has_cjk else "Close"}</button>
  </div>
</div>

<dialog class="wp-lightbox" id="wp-lightbox" aria-labelledby="wp-lightbox-cap">
  <div class="wp-lightbox-bar">
    <button type="button" class="wp-btn" id="wp-lightbox-zoom" aria-label="放大或还原图表">{"放大" if has_cjk else "Zoom"}</button>
    <button type="button" class="wp-btn" id="wp-lightbox-close" aria-label="关闭图表灯箱">{"关闭" if has_cjk else "Close"}</button>
  </div>
  <div class="wp-lightbox-body">
    <img id="wp-lightbox-img" src="{placeholder_svg}" alt="图表放大预览"/>
  </div>
  <p class="wp-lightbox-cap" id="wp-lightbox-cap"></p>
</dialog>

<div class="wp-toast" id="wp-toast" role="status" aria-live="polite" hidden></div>
<script type="application/json" id="wp-bib-data">{bib_json_safe}</script>
<script>
(function() {{
  const root = document.documentElement;
  const toast = document.getElementById('wp-toast');
  let toastTimer = null;
  function showToast(msg) {{
    if (!toast) return;
    toast.textContent = msg;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {{ toast.hidden = true; }}, 2200);
  }}
  function copyText(txt, okMsg) {{
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(txt).then(() => showToast(okMsg)).catch(() => fallbackCopy(txt, okMsg));
    }} else {{
      fallbackCopy(txt, okMsg);
    }}
  }}
  function fallbackCopy(txt, okMsg) {{
    const ta = document.createElement('textarea');
    ta.value = txt;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try {{ document.execCommand('copy'); showToast(okMsg); }} catch (e) {{ showToast('Copy failed'); }}
    document.body.removeChild(ta);
  }}

  // 1. 阅读进度条
  const bar = document.getElementById('wp-progress-bar');
  function updateProgress() {{
    if (!bar) return;
    const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    bar.style.width = Math.min(100, Math.max(0, (window.scrollY / max) * 100)) + '%';
  }}
  window.addEventListener('scroll', updateProgress, {{ passive: true }});
  updateProgress();

  // 2. 深浅双模式切换
  function currentTheme() {{
    const attr = root.getAttribute('data-theme');
    if (attr === 'dark' || attr === 'light') return attr;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }}
  function toggleTheme() {{
    const next = currentTheme() === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    const lbl = next === 'dark' ? '{"浅色模式" if has_cjk else "Light Mode"}' : '{"深色模式" if has_cjk else "Dark Mode"}';
    ['wp-theme-toggle', 'wp-theme-toggle-mobile'].forEach(id => {{
      const b = document.getElementById(id);
      if (b) b.textContent = lbl;
    }});
  }}
  ['wp-theme-toggle', 'wp-theme-toggle-mobile'].forEach(id => {{
    const b = document.getElementById(id);
    if (b) b.addEventListener('click', toggleTheme);
  }});

  // 3. 复制全部 BibTeX
  const fullBibEl = document.getElementById('wp-full-bibtex');
  ['wp-copy-all-bib', 'wp-copy-bib-mobile', 'wp-copy-bib-bottom'].forEach(id => {{
    const b = document.getElementById(id);
    if (b && fullBibEl) {{
      b.addEventListener('click', () => copyText(fullBibEl.textContent || '', '{"已复制完整 BibTeX" if has_cjk else "Copied full BibTeX"}'));
    }}
  }});

  // 4. 目录当前章节高亮 (scroll-spy)
  const headings = Array.from(document.querySelectorAll('h2[id], h3[id]'));
  const tocLinks = Array.from(document.querySelectorAll('.wp-toc-link'));
  if ('IntersectionObserver' in window && headings.length) {{
    const io = new IntersectionObserver((entries) => {{
      for (const ent of entries) {{
        if (ent.isIntersecting) {{
          const activeHref = '#' + ent.target.id;
          tocLinks.forEach(a => a.classList.toggle('is-active', a.getAttribute('href') === activeHref));
        }}
      }}
    }}, {{ rootMargin: '0px 0px -70% 0px', threshold: 0.1 }});
    headings.forEach(h => io.observe(h));
  }}

  // 5. 交互式引用悬浮/点击预览卡
  const bibData = JSON.parse((document.getElementById('wp-bib-data') || {{ textContent: '[]' }}).textContent || '[]');
  const bibByIdx = new Map(bibData.map(item => [String(item.index), item]));
  const pop = document.getElementById('wp-cite-popover');
  const popText = document.getElementById('wp-cite-popover-text');
  const popCopy = document.getElementById('wp-cite-copy-btn');
  const popJump = document.getElementById('wp-cite-jump-link');
  const popClose = document.getElementById('wp-cite-close-btn');
  let activeBib = null;
  function openPopover(trigger) {{
    const item = bibByIdx.get(trigger.getAttribute('data-cite-idx') || '');
    if (!item || !pop) return;
    activeBib = item;
    popText.textContent = '[' + item.index + '] ' + item.text;
    popJump.setAttribute('href', '#ref-' + item.index);
    const rect = trigger.getBoundingClientRect();
    pop.hidden = false;
    const top = Math.min(window.innerHeight - 160, Math.max(12, rect.bottom + 8));
    const left = Math.min(window.innerWidth - 372, Math.max(12, rect.left));
    pop.style.top = top + 'px';
    pop.style.left = left + 'px';
  }}
  document.querySelectorAll('.wp-cite-trigger').forEach(el => {{
    el.addEventListener('click', (e) => {{ e.preventDefault(); openPopover(el); }});
    el.addEventListener('mouseenter', () => openPopover(el));
  }});
  if (popCopy) popCopy.addEventListener('click', () => {{
    if (activeBib) copyText(activeBib.bibtex, '{"已复制该条 BibTeX" if has_cjk else "Copied entry BibTeX"}');
  }});
  if (popClose) popClose.addEventListener('click', () => {{ pop.hidden = true; }});
  document.addEventListener('click', (e) => {{
    if (pop && !pop.hidden && !pop.contains(e.target) && !e.target.closest('.wp-cite-trigger')) {{
      pop.hidden = true;
    }}
  }});

  // 6. 图表高清灯箱 (<dialog>)
  const dlg = document.getElementById('wp-lightbox');
  const dlgImg = document.getElementById('wp-lightbox-img');
  const dlgCap = document.getElementById('wp-lightbox-cap');
  const dlgZoom = document.getElementById('wp-lightbox-zoom');
  const dlgClose = document.getElementById('wp-lightbox-close');
  document.querySelectorAll('.wp-fig-trigger').forEach(btn => {{
    btn.addEventListener('click', () => {{
      if (!dlg || !dlgImg) return;
      dlgImg.src = btn.getAttribute('data-fig-src') || '';
      dlgImg.alt = btn.getAttribute('data-fig-caption') || '图表放大预览';
      dlgImg.classList.remove('is-zoomed');
      if (dlgCap) dlgCap.textContent = btn.getAttribute('data-fig-caption') || '';
      if (typeof dlg.showModal === 'function') dlg.showModal();
      else dlg.setAttribute('open', '');
    }});
  }});
  if (dlgZoom && dlgImg) dlgZoom.addEventListener('click', () => dlgImg.classList.toggle('is-zoomed'));
  if (dlgClose && dlg) dlgClose.addEventListener('click', () => {{
    if (typeof dlg.close === 'function') dlg.close();
    else dlg.removeAttribute('open');
  }});
  document.addEventListener('keydown', (e) => {{
    if (e.key === 'Escape' && pop && !pop.hidden) pop.hidden = true;
  }});
}})();
</script>
</body>
</html>
"""
    out_path = Path(out_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    return {
        "ok": True,
        "output": str(out_path),
        "title": raw_title,
        "palette": pal_name,
        "sections": len(toc_items),
        "references": len(bib_items_meta),
        "sidenotes": len(sidenote_order),
        "figures": fig_idx,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 出版级 PDF 排版与处理审计工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_render = sub.add_parser("render", help="将论文/报告 JSON 或 HTML 渲染为出版级 PDF")
    p_render.add_argument("source", type=Path, help="输入 .json 或 .html")
    p_render.add_argument("--out", type=Path, required=True, help="输出 .pdf 路径")
    p_render.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))
    p_render.add_argument("--audit", action="store_true", help="导出后栅格化并跑灰度层次审计")

    p_ins = sub.add_parser("inspect", help="核查 PDF 页数、尺寸、文本、图片与空白页")
    p_ins.add_argument("target", type=Path)

    p_img = sub.add_parser("to-images", help="将 PDF 每页导出为 PNG 供目视审阅")
    p_img.add_argument("target", type=Path)
    p_img.add_argument("--out-dir", type=Path, required=True)
    p_img.add_argument("--dpi", type=int, default=150)

    p_merge = sub.add_parser("merge", help="合并多个 PDF")
    p_merge.add_argument("inputs", nargs="+", type=Path)
    p_merge.add_argument("--out", type=Path, required=True)

    p_split = sub.add_parser("split", help="按页码区间拆分 PDF")
    p_split.add_argument("source", type=Path)
    p_split.add_argument("--start", type=int, required=True)
    p_split.add_argument("--end", type=int, required=True)
    p_split.add_argument("--out", type=Path, required=True)

    p_ext = sub.add_parser("extract", help="抽取 PDF 元信息、目录与逐页文本")
    p_ext.add_argument("source", type=Path)
    p_ext.add_argument("--start", type=int, default=1)
    p_ext.add_argument("--end", type=int)
    p_ext.add_argument("--out", type=Path, help="可选：将抽取结果 JSON 写入文件")

    p_stamp = sub.add_parser("stamp", help="为 PDF 添加文字水印（支持中文与对角/页眉/页脚模式，不覆盖原文件）")
    p_stamp.add_argument("source", type=Path)
    p_stamp.add_argument("--out", type=Path, required=True)
    p_stamp.add_argument("--text", required=True)
    p_stamp.add_argument("--mode", choices=("diagonal", "header", "footer"), default="diagonal")
    p_stamp.add_argument("--opacity", type=float, default=0.14)
    p_stamp.add_argument("--color", default="#64748B")

    p_wp = sub.add_parser("web-paper", help="将 Markdown 或论文 JSON 生成 Distill.pub 级离线交互式学术网页论文")
    p_wp.add_argument("source", type=Path, help="输入 .md 或 .json 论文文件")
    p_wp.add_argument("--out", type=Path, required=True, help="输出 .html 路径")
    p_wp.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()), default="academic-paper")

    args = parser.parse_args(argv)
    if args.cmd == "render":
        if args.source.suffix.lower() == ".json":
            spec = json.loads(args.source.read_text(encoding="utf-8-sig"))
            res = build_paper_pdf(spec, args.out, palette_name=args.palette, base_dir=args.source.parent, audit_visual=args.audit)
        else:
            html_to_pdf(args.source.read_text(encoding="utf-8-sig"), args.out)
            res = {"ok": True, "output": str(args.out), "inspect": inspect_pdf(args.out)}
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "inspect":
        res = inspect_pdf(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "to-images":
        imgs = pdf_to_images(args.target, args.out_dir, dpi=args.dpi)
        print(json.dumps({"ok": True, "pages": [str(p) for p in imgs]}, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "merge":
        print(json.dumps(merge_pdfs(args.inputs, args.out), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "split":
        print(json.dumps(split_pdf(args.source, args.out, start_page=args.start, end_page=args.end), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "extract":
        res = extract_pdf(args.source, start_page=args.start, end_page=args.end)
        out_json = json.dumps(res, ensure_ascii=False, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(out_json, encoding="utf-8")
        print(out_json)
        return 0
    if args.cmd == "stamp":
        res = stamp_pdf(
            args.source,
            args.out,
            text=args.text,
            mode=args.mode,
            opacity=args.opacity,
            color_hex=args.color,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "web-paper":
        res = build_web_paper(args.source, args.out, palette_name=args.palette, base_dir=args.source.parent)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
