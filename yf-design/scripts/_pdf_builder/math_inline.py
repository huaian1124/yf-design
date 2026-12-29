"""pdf_builder 离线 LaTeX 公式渲染、行内引用格式化与页面基础辅助内核。"""
from __future__ import annotations

import base64
import html
import json
import mimetypes
import os
import re
from functools import lru_cache
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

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


_MATHML_BLOCK_RE = re.compile(r"<math\b[^>]*>.*?</math>", re.DOTALL | re.IGNORECASE)
_MATHML_OPEN_TAG_RE = re.compile(r"<math\b([^>]*)>", re.IGNORECASE)
_MATHML_ANNOTATION_RE = re.compile(r"<annotation\b[^>]*>.*?</annotation>", re.DOTALL | re.IGNORECASE)
_MATHML_SEMANTICS_RE = re.compile(r"<semantics\b[^>]*>(.*?)</semantics>", re.DOTALL | re.IGNORECASE)


def _find_pandoc_exe() -> str | None:
    """查找本机 Pandoc 可执行文件（优先 PATH，再查 Windows/macOS/Linux 常见安装目录）。"""
    found = shutil.which("pandoc")
    if found:
        return found
    candidates: list[Path] = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Pandoc" / "pandoc.EXE")
        candidates.append(Path(local_app_data) / "Pandoc" / "pandoc.exe")
    prog_files = os.environ.get("ProgramFiles")
    if prog_files:
        candidates.append(Path(prog_files) / "Pandoc" / "pandoc.exe")
    candidates.extend([
        Path.home() / "AppData" / "Local" / "Pandoc" / "pandoc.exe",
        Path("/opt/homebrew/bin/pandoc"),
        Path("/usr/local/bin/pandoc"),
        Path("/usr/bin/pandoc"),
    ])
    for cand in candidates:
        try:
            if cand.is_file():
                return str(cand)
        except OSError:
            continue
    return None


@lru_cache(maxsize=512)
def _latex_to_mathml_cached(clean_expr: str, display: bool) -> str | None:
    """内部 LRU 缓存：经 Pandoc 将 LaTeX 公式转为原生离线 MathML Core `<math>` 片段。"""
    if not clean_expr:
        return None
    pandoc_exe = _find_pandoc_exe()
    if not pandoc_exe:
        return None
    md_input = f"$${clean_expr}$$\n" if display else f"${clean_expr.replace(chr(10), ' ')}$\n"
    try:
        proc = subprocess.run(
            [pandoc_exe, "-f", "markdown", "-t", "html", "--mathml"],
            input=md_input,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=15,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    m = _MATHML_BLOCK_RE.search(proc.stdout)
    if not m:
        return None
    frag = m.group(0).strip()
    if re.search(r"<\s*(?:script|link)\b", frag, re.IGNORECASE):
        return None
    # 剥离 Pandoc 附带的原始 TeX <annotation> 注释并解包 <semantics>，避免源码文本污染与 DOM 冗余
    frag = _MATHML_ANNOTATION_RE.sub("", frag)
    frag = _MATHML_SEMANTICS_RE.sub(r"\1", frag)
    if display and "<mtable" in frag and "displaystyle=" not in frag:
        frag = frag.replace("<mtable", '<mtable displaystyle="true"', 1)
    if "xmlns=" not in frag[:120].lower():
        frag = _MATHML_OPEN_TAG_RE.sub(
            lambda mo: f'<math xmlns="http://www.w3.org/1998/Math/MathML"{mo.group(1)}>',
            frag,
            count=1,
        )
    return frag


def _latex_to_math_html(expr: str, *, display: bool = False) -> str:
    """离线无 CDN 将 LaTeX 数学表达式转为原生 MathML Core（优先）或纯 Python 语义化 HTML 降级。"""
    clean_expr = expr.strip().strip("$").strip()
    if not clean_expr:
        return ""
    if _find_pandoc_exe():
        mathml = _latex_to_mathml_cached(clean_expr, display)
        if mathml:
            return mathml
    return _render_math_tokens(html.escape(clean_expr))


def _prepare_equation_tex(eq: Any) -> tuple[str, bool, list[str]]:
    """解析公式对象（str 或 dict），返回 (tex_expr, numbered, where_items)。"""
    if not isinstance(eq, dict):
        return str(eq).strip().strip("$").strip(), True, []

    raw_expr = eq.get("expr")
    if raw_expr is None:
        raw_expr = eq.get("tex")
    if raw_expr is None:
        raw_expr = eq.get("latex")
    tex_expr = str(raw_expr or "").strip().strip("$").strip()

    raw_env = str(eq.get("env") or "").strip().lower()
    env_map = {
        "align": "aligned",
        "align*": "aligned",
        "aligned": "aligned",
        "gather": "gathered",
        "gather*": "gathered",
        "gathered": "gathered",
        "cases": "cases",
        "split": "aligned",
    }
    norm_env = env_map.get(raw_env, raw_env) if raw_env else ""

    raw_lines = eq.get("lines")
    if isinstance(raw_lines, (list, tuple)) and raw_lines:
        clean_lines = [str(ln).strip().strip("$").strip() for ln in raw_lines if str(ln).strip()]
        if clean_lines:
            joined = r" \\ ".join(clean_lines)
            wrap_env = norm_env or "aligned"
            tex_expr = f"\\begin{{{wrap_env}}} {joined} \\end{{{wrap_env}}}"
    elif tex_expr and norm_env and not re.match(r"^\s*\\begin\{", tex_expr):
        tex_expr = f"\\begin{{{norm_env}}} {tex_expr} \\end{{{norm_env}}}"
    elif tex_expr:
        # Pandoc tex_math_dollars 中 $$...$$ 内使用 aligned/gathered 更稳定
        tex_expr = re.sub(r"\\begin\{align\*?\}", r"\\begin{aligned}", tex_expr)
        tex_expr = re.sub(r"\\end\{align\*?\}", r"\\end{aligned}", tex_expr)
        tex_expr = re.sub(r"\\begin\{gather\*?\}", r"\\begin{gathered}", tex_expr)
        tex_expr = re.sub(r"\\end\{gather\*?\}", r"\\end{gathered}", tex_expr)

    numbered = bool(eq.get("numbered", True))

    raw_where = eq.get("where")
    if raw_where is None:
        raw_where = eq.get("legend")
    where_items: list[str] = []
    if isinstance(raw_where, str):
        s = raw_where.strip()
        if s:
            where_items.append(s)
    elif isinstance(raw_where, (list, tuple)):
        for item in raw_where:
            s = str(item or "").strip()
            if s:
                where_items.append(s)

    return tex_expr, numbered, where_items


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
