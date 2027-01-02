"""LaTeX 学术论文生成（cn-article/cn-thesis/IEEE/ACM/arXiv）、静态校验、TeX 日志诊断与双引擎编译工具（Tectonic/XeLaTeX + HTML-PDF 兜底）。"""
from __future__ import annotations

import argparse

import json
import os
import re

import subprocess
import sys


from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))





from palette import ALL_PALETTES, export_latex_xcolor, resolve_theme

from thesis_presets import (
    DEFAULT_DECLARATION_COPYRIGHT,
    DEFAULT_DECLARATION_ORIGINALITY,
    THESIS_TEMPLATE_NAMES,
    is_thesis_template,
    resolve_thesis_meta,
    strip_chapter_prefix,
)

def __getattr__(name: str) -> Any:
    """PEP 562 懒导出：确保外部 `from latex_builder import ...` / `latex_builder.xxx` 100% 向后兼容。"""
    if name == "export_academic_table":
        from table_builder import export_academic_table as _export_academic_table

        return _export_academic_table
    if name in ("gbt7714", "_intl_bib", "_spec_schema", "_diagnostics"):
        return __import__(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


TEMPLATES = (
    "cn-article",
    *THESIS_TEMPLATE_NAMES,
    "ieee",
    "acm",
    "arxiv",
    "springer-nature",
    "elsevier",
    "neurips",
    "acl",
    "cvpr",
    "iclr",
    "nsfc-proposal",
    "academic-cv",
    "rebuttal",
    "academic-beamer",
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _smart_short_title(raw_title: str, max_len: int = 44) -> str:
    """按词界智能截断运行页眉短标题，英文绝不腰斩单词，中文按字符安全截断。"""
    s = re.sub(r"\s+", " ", str(raw_title or "")).strip()
    if len(s) <= max_len:
        return s
    if CJK_RE.search(s):
        cut = s[: max(1, max_len - 1)].rstrip()
        return cut + "…"
    budget = max(8, max_len - 3)
    head = s[: budget + 1]
    sp = head.rfind(" ")
    if sp >= max(6, budget // 2):
        cut = head[:sp].rstrip(" ,;:-–—")
    else:
        cut = s[:budget].rstrip(" ,;:-–—")
    return cut + "..."

_LISTINGS_LANG_MAP: dict[str, str] = {
    "python": "Python", "py": "Python", "python3": "Python",
    "js": "Java", "javascript": "Java", "ts": "Java", "typescript": "Java",
    "java": "Java",
    "bash": "bash", "sh": "bash", "shell": "bash", "zsh": "bash",
    "c": "C", "cpp": "C++", "c++": "C++", "cxx": "C++", "cc": "C++", "h": "C++", "hpp": "C++",
    "r": "R", "sql": "SQL", "tex": "TeX", "latex": "TeX",
    "html": "HTML", "xml": "XML", "matlab": "Matlab", "octave": "Matlab",
    "ruby": "Ruby", "perl": "Perl", "php": "PHP", "lua": "Lua",
    "pascal": "Pascal", "fortran": "Fortran", "haskell": "Haskell",
    "lisp": "Lisp", "prolog": "Prolog", "verilog": "Verilog", "vhdl": "VHDL", "make": "make",
}


def _spec_feature_flags(spec: dict[str, Any]) -> tuple[bool, bool]:
    """递归扫描章节树，判断是否需要按需加载 listings 与 subcaption 宏包。"""
    has_code = False
    has_subfig = False

    def _walk(sec: dict[str, Any]) -> None:
        nonlocal has_code, has_subfig
        if sec.get("code_blocks"):
            has_code = True
        for fig in sec.get("figures", []):
            if isinstance(fig, dict) and fig.get("subfigures"):
                has_subfig = True
        for sub in sec.get("subsections", []):
            if isinstance(sub, dict):
                _walk(sub)

    for sec in spec.get("sections", []):
        if isinstance(sec, dict):
            _walk(sec)
    for sl in spec.get("slides", []):
        if isinstance(sl, dict) and sl.get("code_blocks"):
            has_code = True
    return has_code, has_subfig


def _spec_has_callouts(spec: dict[str, Any]) -> bool:
    """递归扫描章节树，判断是否包含学术定理/引理/算法/提示框。"""
    def _walk(sec: dict[str, Any]) -> bool:
        if sec.get("callouts"):
            return True
        return any(_walk(sub) for sub in sec.get("subsections", []) if isinstance(sub, dict))

    return any(_walk(sec) for sec in spec.get("sections", []) if isinstance(sec, dict))


_TEX_ESC_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "≥": r"$\ge$",
    "≤": r"$\le$",
    "±": r"$\pm$",
    "×": r"$\times$",
    "≠": r"$\neq$",
    "≈": r"$\approx$",
}
_TEX_ESC_RE = re.compile(r"[\\&%$#_{}~^≥≤±×≠≈]")


def _esc_tex(text: Any) -> str:
    return _TEX_ESC_RE.sub(lambda m: _TEX_ESC_MAP[m.group(0)], str(text))


def _is_currency_math_tex(inner: str) -> bool:
    """排除货币金额误判（如 $100 降至 $200、$5 - $10、$100$），避免误入 LaTeX 数学模式。"""
    s = inner.strip()
    if not s:
        return True
    if s[0].isdigit() and (
        " " in s
        or bool(CJK_RE.search(s))
        or bool(re.fullmatch(r"\d[\d,.]*(?:\s*[-–—/]\s*\d[\d,.]*)?[-–—]?", s))
    ):
        return True
    return False


_TEX_INLINE_RE = re.compile(
    r"(?P<code_tok>`[^`\n]+`)"
    r"|(?P<md_cite>\[@[A-Za-z0-9_:\-.;\s@]+\])"
    r"|(?P<math>\$(?!\s)([^$\n]+?)(?<!\s)\$)"
    r"|(?P<tex_cmd>\\(?:cite[a-zA-Z*]*|ref|eqref|pageref|autoref|label|textbf|textit|emph|texttt)\{[^}]+\})"
    r"|(?P<bold_tok>\*\*[^*\n]+?\*\*)"
    r"|(?P<italic_tok>(?<!\*)\*[^*\n]+?\*(?!\*))"
    r"|@(?P<xref>(?:fig|tab|eq|thm|lem|alg|note):[A-Za-z0-9_:\-]+)"
    r"|\[\^(?P<fn_id>[^\]]+)\]"
)


_XREF_PREFIX_RULES: dict[str, tuple[str, tuple[str, ...], str]] = {
    "fig:": ("图", ("图",), "ref"),
    "tab:": ("表", ("表",), "ref"),
    "eq:": ("式", ("公式", "式"), "eqref"),
    "thm:": ("定理", ("定理",), "ref"),
    "lem:": ("引理", ("引理",), "ref"),
    "alg:": ("算法", ("算法",), "ref"),
    "note:": ("说明", ("说明",), "ref"),
}


def _render_tex_inline(
    text: Any,
    *,
    valid_bib_keys: set[str] | None = None,
    footnotes: dict[str, str] | None = None,
    bib_info: dict[str, Any] | None = None,
    bib_style: str = "numeric",
    cite_superscript: bool = False,
    compress_numeric_cites: bool = False,
) -> str:
    """将段落/列表中的 `code`、**bold**、*italic*、[@k1; @k2]、$...$（过滤货币）、@fig:/@tab:/@eq:、[^id] 转为规范 LaTeX，其余走 _esc_tex()。"""
    s = str(text)
    parts: list[str] = []
    pos = 0
    for m in _TEX_INLINE_RE.finditer(s):
        if m.start() > pos:
            parts.append(_esc_tex(s[pos : m.start()]))
        if m.group("code_tok"):
            parts.append(f"\\texttt{{{_esc_tex(m.group('code_tok')[1:-1])}}}")
        elif m.group("md_cite"):
            raw = m.group("md_cite")
            inner = raw[1:-1]
            keys = [p.strip().lstrip("@").strip() for p in inner.split(";") if p.strip().lstrip("@").strip()]
            if not keys:
                parts.append(_esc_tex(raw))
            elif bib_style == "author-year" and bib_info is not None:
                import gbt7714
                known_keys = [k for k in keys if k in bib_info.get("key_to_item", {})]
                unknown_keys = [k for k in keys if k not in bib_info.get("key_to_item", {})]
                if known_keys:
                    parts.append(gbt7714.format_inline_citation(known_keys, bib_info, output_format="latex"))
                    if unknown_keys:
                        parts.append(_esc_tex("[" + "; ".join(f"@{u}" for u in unknown_keys) + "]"))
                else:
                    parts.append(_esc_tex(raw))
            elif compress_numeric_cites and bib_info is not None:
                import gbt7714
                known_keys = [k for k in keys if k in bib_info.get("key_to_item", {})]
                unknown_keys = [k for k in keys if k not in bib_info.get("key_to_item", {})]
                if known_keys:
                    parts.append(
                        gbt7714.format_inline_citation(
                            known_keys,
                            bib_info,
                            style="numeric",
                            superscript=cite_superscript,
                            output_format="latex",
                        )
                    )
                    if unknown_keys:
                        parts.append(_esc_tex("[" + "; ".join(f"@{u}" for u in unknown_keys) + "]"))
                else:
                    parts.append(_esc_tex(raw))
            elif valid_bib_keys:
                known = [k for k in keys if k in valid_bib_keys]
                unknown = [k for k in keys if k not in valid_bib_keys]
                if known:
                    cite_cmd = f"\\cite{{{','.join(known)}}}"
                    parts.append(f"\\textsuperscript{{{cite_cmd}}}" if cite_superscript else cite_cmd)
                    if unknown:
                        parts.append(_esc_tex("[" + "; ".join(f"@{u}" for u in unknown) + "]"))
                else:
                    parts.append(_esc_tex(raw))
            else:
                cite_cmd = f"\\cite{{{','.join(keys)}}}"
                parts.append(f"\\textsuperscript{{{cite_cmd}}}" if cite_superscript else cite_cmd)
        elif m.group("math"):
            inner_math = m.group("math")[1:-1]
            if _is_currency_math_tex(inner_math):
                parts.append(_esc_tex(m.group("math")))
            else:
                parts.append(m.group("math"))
        elif m.group("tex_cmd"):
            parts.append(m.group("tex_cmd"))
        elif m.group("bold_tok"):
            inner_b = m.group("bold_tok")[2:-2]
            parts.append(
                f"\\textbf{{{_render_tex_inline(inner_b, valid_bib_keys=valid_bib_keys, footnotes=footnotes, bib_info=bib_info, bib_style=bib_style, cite_superscript=cite_superscript, compress_numeric_cites=compress_numeric_cites)}}}"
            )
        elif m.group("italic_tok"):
            inner_i = m.group("italic_tok")[1:-1]
            parts.append(
                f"\\textit{{{_render_tex_inline(inner_i, valid_bib_keys=valid_bib_keys, footnotes=footnotes, bib_info=bib_info, bib_style=bib_style, cite_superscript=cite_superscript, compress_numeric_cites=compress_numeric_cites)}}}"
            )
        elif m.group("xref"):
            lbl = m.group("xref")
            prefix_key = next((pk for pk in _XREF_PREFIX_RULES if lbl.startswith(pk)), "eq:")
            default_cn, dup_endings, ref_cmd = _XREF_PREFIX_RULES[prefix_key]
            before_stripped = s[: m.start()].rstrip()
            if any(before_stripped.endswith(end) for end in dup_endings):
                if parts and parts[-1].endswith(" "):
                    parts[-1] = parts[-1].rstrip(" ")
                parts.append(f"~\\{ref_cmd}{{{lbl}}}")
            else:
                parts.append(f"{default_cn}~\\{ref_cmd}{{{lbl}}}")
        elif m.group("fn_id"):
            fid = m.group("fn_id").strip()
            if footnotes and fid in footnotes:
                fn_rendered = _render_tex_inline(
                    footnotes[fid],
                    valid_bib_keys=valid_bib_keys,
                    footnotes=None,
                    bib_info=bib_info,
                    bib_style=bib_style,
                    cite_superscript=cite_superscript,
                    compress_numeric_cites=compress_numeric_cites,
                )
                parts.append(f"\\footnote{{{fn_rendered}}}")
            else:
                parts.append(_esc_tex(m.group(0)))
        pos = m.end()
    if pos < len(s):
        parts.append(_esc_tex(s[pos:]))
    return "".join(parts)


def _has_balanced_braces(s: str) -> bool:
    if "{" not in s and "}" not in s:
        return False
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "\\" and i + 1 < n and s[i + 1] in ("{", "}"):
            i += 2
            continue
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _esc_bib_field_value(val: Any) -> str:
    """对字典型 BibTeX 字段值安全转义：保留已有平衡保护花括号与常见 TeX 命令，但必转义裸 &, %, #, _。"""
    s = str(val)
    has_tex_cmd = bool(re.search(r"\\(?:[a-zA-Z]+|[&%$#_{}])", s))
    if _has_balanced_braces(s) or has_tex_cmd:
        return re.sub(r"(?<!\\)([&%#_])", lambda m: _TEX_ESC_MAP[m.group(1)], s)
    return _esc_tex(s)


def _spec_has_cjk(spec: dict[str, Any]) -> bool:
    return bool(CJK_RE.search(json.dumps(spec, ensure_ascii=False)))


def _build_bib_entries(spec: dict[str, Any]) -> tuple[str, list[str]]:
    """根据 spec['bibtex'] 或 spec['references'] 生成规范 .bib 文件并返回键名列表。"""
    if isinstance(spec.get("bibtex"), str) and spec["bibtex"].strip():
        keys = re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", spec["bibtex"])
        return spec["bibtex"].strip() + "\n", keys

    entries: list[str] = []
    keys: list[str] = []
    _gbt_to_bibtex = {
        "j": "article",
        "c": "inproceedings",
        "m": "book",
        "d": "phdthesis",
        "r": "techreport",
        "s": "misc",
        "p": "misc",
        "n": "misc",
    }
    for idx, ref in enumerate(spec.get("references", []), start=1):
        if isinstance(ref, dict):
            key = str(ref.get("key") or f"ref{idx}")
            raw_rtype = str(ref.get("type", "article")).strip()
            rtype = _gbt_to_bibtex.get(raw_rtype.lower(), raw_rtype or "article")
            norm_items: dict[str, Any] = {}
            for k, v in ref.items():
                if k in ("key", "type") or v is None or str(v) == "":
                    continue
                lk = str(k).lower()
                if lk == "authors" and "author" not in ref:
                    norm_items["author"] = " and ".join(str(a).strip() for a in v if str(a).strip()) if isinstance(v, list) else str(v)
                elif lk == "author" and isinstance(v, list):
                    norm_items["author"] = " and ".join(str(a).strip() for a in v if str(a).strip())
                else:
                    norm_items[k] = v
            fields = [
                f"  {k} = {{{v if str(k).lower() in ('url', 'doi') else _esc_bib_field_value(v)}}}"
                for k, v in norm_items.items()
                if v is not None and str(v) != ""
            ]
            entries.append(f"@{rtype}{{{key},\n" + ",\n".join(fields) + "\n}")
            keys.append(key)
        else:
            key = f"ref{idx}"
            clean = re.sub(r"^\[\d+\]\s*", "", str(ref).strip())
            entries.append(f"@misc{{{key},\n  title = {{{{{_esc_tex(clean)}}}}},\n  year = {{2026}}\n}}")
            keys.append(key)
    return "\n\n".join(entries) + ("\n" if entries else ""), keys


def _esc_url_tex(url: str) -> str:
    """对 \\href 的 URL 参数做最小安全转义，避免 %、#、花括号破坏编译。"""
    s = str(url or "").strip()
    return (
        s.replace("\\", "/")
        .replace("%", r"\%")
        .replace("#", r"\#")
        .replace("{", r"\{")
        .replace("}", r"\}")
    )


def _resolve_cv_highlight_names(spec: dict[str, Any]) -> list[str]:
    """解析学术简历需自动加粗的本人姓名列表（支持字符串或列表，缺省回退 name）。"""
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


def _highlight_author_tex(authors_val: Any, highlight_names: list[str]) -> str:
    """将论文作者列表中的本人中英文姓名自动包裹为 \\textbf{...}，其余文本安全转义。"""
    if isinstance(authors_val, (list, tuple)):
        raw = ", ".join(str(a).strip() for a in authors_val if str(a).strip())
    else:
        raw = str(authors_val or "").strip()
    if not raw:
        return ""
    if not highlight_names:
        return _esc_tex(raw)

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
            out.append(_esc_tex(raw[pos : m.start()]))
        out.append(f"\\textbf{{{_esc_tex(m.group(0))}}}")
        pos = m.end()
    if pos < len(raw):
        out.append(_esc_tex(raw[pos:]))
    return "".join(out)


def _render_academic_cv_body_tex(
    spec: dict[str, Any],
    *,
    has_cjk: bool,
    inline_fn: Any,
) -> list[str]:
    """渲染 academic-cv 模块化简历主体（教育、经历、基金、论文、荣誉、服务与技能）。"""
    out: list[str] = []
    custom_titles = spec.get("section_titles") if isinstance(spec.get("section_titles"), dict) else {}
    use_bilingual = has_cjk and str(spec.get("lang") or "").strip().lower() != "en"

    def _sec_title(key: str, zh: str, en: str) -> str:
        if key in custom_titles and str(custom_titles[key]).strip():
            return _esc_tex(custom_titles[key])
        return _esc_tex(f"{zh} · {en}" if use_bilingual else en)

    def _fmt_cv_period(raw_val: Any) -> str:
        escaped = _esc_tex(raw_val or "")
        return re.sub(r"\s*(?:–|—|--)\s*", r"\\,--\\,", escaped)

    # 1. 教育背景 (education)
    edu_list = spec.get("education") or []
    if isinstance(edu_list, list) and edu_list:
        out.append(f"\\cvsection{{{_sec_title('education', '教育背景', 'Education')}}}")
        for item in edu_list:
            if not isinstance(item, dict):
                out.append(f"\\noindent {inline_fn(item)}\\par\\vspace{{2pt}}")
                continue
            inst = _esc_tex(item.get("institution") or item.get("school") or "")
            deg = _esc_tex(item.get("degree") or "")
            field = _esc_tex(item.get("field") or item.get("major") or "")
            period = _fmt_cv_period(item.get("period") or item.get("dates") or item.get("year") or "")
            loc = _esc_tex(item.get("location") or "")
            head_left = f"{{\\bfseries {inst}}}" if inst else ""
            if deg:
                head_left = f"{head_left} --- {deg}" if head_left else f"{{\\bfseries {deg}}}"
            if field:
                head_left = f"{head_left}（{field}）" if use_bilingual else f"{head_left}, {field}"
            right_parts = [p for p in (loc, period) if p]
            head_right = f"{{\\small\\color{{yfMuted}} {' | '.join(right_parts)}}}" if right_parts else ""
            out.append(f"\\noindent {head_left}\\hfill {head_right}\\par")
            meta_bits: list[str] = []
            if item.get("advisor"):
                lbl = "导师：" if use_bilingual else "Advisor: "
                meta_bits.append(f"{lbl}{_esc_tex(item['advisor'])}")
            if item.get("gpa"):
                meta_bits.append(f"GPA: {_esc_tex(item['gpa'])}")
            if item.get("thesis"):
                lbl = "学位论文：" if use_bilingual else "Thesis: "
                meta_bits.append(f"{lbl}{_esc_tex(item['thesis'])}")
            if meta_bits:
                out.append(f"\\noindent{{\\small\\color{{yfMuted}} {' ； '.join(meta_bits) if use_bilingual else ' · '.join(meta_bits)}}}\\par")
            details = item.get("details") or item.get("highlights") or []
            if isinstance(details, list) and details:
                items_str = "\n".join(f"  \\item {inline_fn(d)}" for d in details if str(d).strip())
                if items_str:
                    out.append("\\begin{itemize}\\setlength{\\itemsep}{1pt}\\setlength{\\parskip}{0pt}\\setlength{\\topsep}{2pt}\\small\n" + items_str + "\n\\end{itemize}")
            out.append("\\vspace{3pt}")

    # 2. 工作与学术任职 (experience / appointments)
    exp_list = spec.get("experience") or spec.get("appointments") or []
    if isinstance(exp_list, list) and exp_list:
        out.append(f"\\cvsection{{{_sec_title('experience', '学术任职与研究经历', 'Academic Appointments & Experience')}}}")
        for item in exp_list:
            if not isinstance(item, dict):
                out.append(f"\\noindent {inline_fn(item)}\\par\\vspace{{2pt}}")
                continue
            role = _esc_tex(item.get("role") or item.get("title") or item.get("position") or "")
            org = _esc_tex(item.get("organization") or item.get("institution") or item.get("company") or "")
            period = _fmt_cv_period(item.get("period") or item.get("dates") or "")
            loc = _esc_tex(item.get("location") or "")
            head_left = f"{{\\bfseries {role}}}" if role else ""
            if org:
                head_left = f"{head_left}, {org}" if head_left else f"{{\\bfseries {org}}}"
            right_parts = [p for p in (loc, period) if p]
            head_right = f"{{\\small\\color{{yfMuted}} {' | '.join(right_parts)}}}" if right_parts else ""
            out.append(f"\\noindent {head_left}\\hfill {head_right}\\par")
            if item.get("summary"):
                out.append(f"\\noindent{{\\small {inline_fn(item['summary'])}}}\\par")
            bullets = item.get("highlights") or item.get("bullets") or []
            if isinstance(bullets, list) and bullets:
                items_str = "\n".join(f"  \\item {inline_fn(b)}" for b in bullets if str(b).strip())
                if items_str:
                    out.append("\\begin{itemize}\\setlength{\\itemsep}{1pt}\\setlength{\\parskip}{0pt}\\setlength{\\topsep}{2pt}\\small\n" + items_str + "\n\\end{itemize}")
            out.append("\\vspace{3pt}")

    # 3. 科研基金与项目 (grants / funding)
    grants_list = spec.get("grants") or spec.get("funding") or []
    if isinstance(grants_list, list) and grants_list:
        out.append(f"\\cvsection{{{_sec_title('grants', '科研基金与项目', 'Grants & Funding')}}}")
        for item in grants_list:
            if not isinstance(item, dict):
                out.append(f"\\noindent {inline_fn(item)}\\par\\vspace{{2pt}}")
                continue
            gtitle = _esc_tex(item.get("title") or item.get("name") or "")
            funder = _esc_tex(item.get("funder") or item.get("agency") or item.get("sponsor") or "")
            role = _esc_tex(item.get("role") or "")
            amount = _esc_tex(item.get("amount") or item.get("budget") or "")
            period = _fmt_cv_period(item.get("period") or item.get("dates") or item.get("year") or "")
            gid = _esc_tex(item.get("grant_id") or item.get("number") or "")
            head_left = f"{{\\bfseries {gtitle}}}" if gtitle else ""
            if gid:
                head_left += f" {{\\small\\color{{yfMuted}} ({gid})}}"
            out.append(f"\\noindent {head_left}\\hfill {{\\small\\color{{yfMuted}} {period}}}\\par")
            sub_bits = [x for x in (funder, role, amount) if x]
            if sub_bits:
                out.append(f"\\noindent{{\\small\\color{{yfMuted}} {' · '.join(sub_bits)}}}\\par")
            out.append("\\vspace{2.5pt}")

    # 4. 代表性学术论文 (publications)
    pubs_list = spec.get("publications") or []
    if isinstance(pubs_list, list) and pubs_list:
        highlight_names = _resolve_cv_highlight_names(spec)
        out.append(f"\\cvsection{{{_sec_title('publications', '代表性学术论文', 'Selected Publications')}}}")
        for idx, pub in enumerate(pubs_list, start=1):
            if not isinstance(pub, dict):
                pub_txt = _highlight_author_tex(pub, highlight_names)
                out.append(
                    f"{{\\noindent\\hangindent=1.9em\\hangafter=1\\makebox[1.9em][l]{{\\small\\bfseries\\color{{yfAccentDark}} [{idx}]}}{{\\small {pub_txt}}}\\par}}\\vspace{{2.5pt}}"
                )
                continue
            authors_tex = _highlight_author_tex(pub.get("authors") or "", highlight_names)
            year = _esc_tex(pub.get("year") or "")
            ptitle = _esc_tex(pub.get("title") or "")
            venue = _esc_tex(pub.get("venue") or pub.get("journal") or pub.get("booktitle") or "")
            tag = _esc_tex(pub.get("tag") or pub.get("badge") or "")
            doi_raw = str(pub.get("doi") or "").strip()
            url_raw = str(pub.get("url") or "").strip()
            note = _esc_tex(pub.get("note") or "")

            parts: list[str] = []
            if authors_tex:
                parts.append(authors_tex + (f" ({year})." if year else "."))
            elif year:
                parts.append(f"({year}).")
            if ptitle:
                parts.append(f"``{ptitle}.''" if not CJK_RE.search(ptitle) else f"《{ptitle}》.")
            if venue:
                parts.append(f"\\textit{{\\textbf{{{venue}}}}}.")
            if tag:
                parts.append(f"\\colorbox{{yfAccentSoft}}{{\\footnotesize\\bfseries\\color{{yfAccentDark}} {tag}}}")
            if doi_raw:
                doi_url = doi_raw if doi_raw.startswith(("http://", "https://")) else f"https://doi.org/{doi_raw}"
                parts.append(f"\\href{{{_esc_url_tex(doi_url)}}}{{\\footnotesize DOI: {_esc_tex(doi_raw)}}}")
            elif url_raw:
                parts.append(f"\\href{{{_esc_url_tex(url_raw)}}}{{\\footnotesize [Link]}}")
            if note:
                parts.append(f"{{\\footnotesize\\color{{yfMuted}} ({note})}}")
            out.append(
                f"{{\\noindent\\hangindent=1.9em\\hangafter=1\\makebox[1.9em][l]{{\\small\\bfseries\\color{{yfAccentDark}} [{idx}]}}{{\\small {' '.join(parts)}}}\\par}}\\vspace{{3pt}}"
            )

    # 5. 荣誉奖励 (honors / awards)
    honors_list = spec.get("honors") or spec.get("awards") or []
    if isinstance(honors_list, list) and honors_list:
        out.append(f"\\cvsection{{{_sec_title('honors', '荣誉与奖励', 'Honors & Awards')}}}")
        for item in honors_list:
            if not isinstance(item, dict):
                out.append(f"\\noindent{{\\small {inline_fn(item)}}}\\par\\vspace{{1.5pt}}")
                continue
            htitle = _esc_tex(item.get("title") or item.get("name") or "")
            issuer = _esc_tex(item.get("issuer") or item.get("organization") or "")
            year = _fmt_cv_period(item.get("year") or item.get("date") or "")
            note = _esc_tex(item.get("note") or "")
            left = f"{{\\bfseries {htitle}}}" if htitle else ""
            if issuer:
                left = f"{left} --- {issuer}" if left else issuer
            if note:
                left = f"{left} ({note})"
            out.append(f"\\noindent{{\\small {left}}}\\hfill {{\\small\\color{{yfMuted}} {year}}}\\par\\vspace{{1.5pt}}")

    # 6. 学术服务与技能 (service & skills)
    service_list = spec.get("service") or []
    skills_raw = spec.get("skills")
    if (isinstance(service_list, list) and service_list) or skills_raw:
        out.append(f"\\cvsection{{{_sec_title('service_skills', '学术服务与专业技能', 'Academic Service & Skills')}}}")
        if isinstance(service_list, list) and service_list:
            for item in service_list:
                if isinstance(item, dict):
                    role = _esc_tex(item.get("role") or "")
                    venue = _esc_tex(item.get("venue") or item.get("organization") or "")
                    period = _fmt_cv_period(item.get("period") or item.get("year") or "")
                    left = f"{{\\bfseries {role}}}: {venue}" if role and venue else (f"{{\\bfseries {role}}}" if role else venue)
                    out.append(f"\\noindent{{\\small {left}}}\\hfill {{\\small\\color{{yfMuted}} {period}}}\\par\\vspace{{1.5pt}}")
                else:
                    out.append(f"\\noindent{{\\small {inline_fn(item)}}}\\par\\vspace{{1.5pt}}")
        if isinstance(skills_raw, dict):
            for cat, vals in skills_raw.items():
                val_str = ", ".join(_esc_tex(v) for v in vals) if isinstance(vals, list) else _esc_tex(vals)
                out.append(f"\\noindent{{\\small \\textbf{{{_esc_tex(cat)}}}: {val_str}}}\\par\\vspace{{1.5pt}}")
        elif isinstance(skills_raw, list):
            for item in skills_raw:
                if isinstance(item, dict):
                    cat = _esc_tex(item.get("category") or item.get("name") or "")
                    vals = item.get("items") or item.get("values") or []
                    val_str = ", ".join(_esc_tex(v) for v in vals) if isinstance(vals, list) else _esc_tex(vals)
                    out.append(f"\\noindent{{\\small \\textbf{{{cat}}}: {val_str}}}\\par\\vspace{{1.5pt}}")
                else:
                    out.append(f"\\noindent{{\\small {inline_fn(item)}}}\\par\\vspace{{1.5pt}}")
        elif isinstance(skills_raw, str) and skills_raw.strip():
            out.append(f"\\noindent{{\\small {inline_fn(skills_raw)}}}\\par\\vspace{{1.5pt}}")

    return out


def _is_compact_rebuttal_layout(layout_raw: Any) -> bool:
    """判断 rebuttal 模板是否启用紧凑双栏顶会布局。"""
    return str(layout_raw or "").strip().lower() in (
        "compact-1page",
        "compact",
        "twocolumn",
        "two-column",
        "1page",
    )


def _resolve_rebuttal_max_pages(spec: dict[str, Any]) -> int | None:
    """解析 rebuttal 页数上限（compact-1page / 1page 默认为 1）。"""
    raw_mp = spec.get("max_pages")
    if raw_mp is not None and not isinstance(raw_mp, bool) and str(raw_mp).strip() != "":
        try:
            mp = int(raw_mp)
            return mp if mp > 0 else None
        except (TypeError, ValueError):
            return None
    if str(spec.get("layout") or "").strip().lower() in ("compact-1page", "1page"):
        return 1
    return None


def _check_rebuttal_pdf_pages(pdf_path: Path, max_pages: int) -> dict[str, Any] | None:
    """使用 PyMuPDF 校验 rebuttal PDF 实际页数是否超过 max_pages。"""
    if not pdf_path.is_file() or max_pages <= 0:
        return None
    try:
        import pymupdf as _pm  # type: ignore
    except ImportError:
        try:
            import fitz as _pm  # type: ignore
        except ImportError:
            return None
    with _pm.open(pdf_path) as doc:
        actual = int(doc.page_count)
    return {
        "max_pages": int(max_pages),
        "actual_pages": actual,
        "page_limit_exceeded": actual > int(max_pages),
    }


def _extract_rebuttal_max_pages_from_tex(tex_path: Path) -> int | None:
    """从 .tex 注释标记 `% yf-rebuttal-max-pages: N` 提取页数上限。"""
    try:
        head = tex_path.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return None
    m = re.search(r"%\s*yf-rebuttal-max-pages\s*:\s*(\d+)", head)
    if not m:
        return None
    val = int(m.group(1))
    return val if val > 0 else None


def _format_rebuttal_reviewer_badges(reviewers_field: Any) -> str:
    """格式化公共回复关联的审稿人标签，如 `[R1, R2, R3]`。"""
    if isinstance(reviewers_field, (list, tuple)):
        items = [str(x).strip() for x in reviewers_field if str(x).strip()]
        if not items:
            return ""
        return f"[{', '.join(items)}]"
    s = str(reviewers_field or "").strip()
    if not s:
        return ""
    if s.startswith("[") and s.endswith("]"):
        return s
    return f"[{s}]"


def _render_rebuttal_table_tex(
    tbl: dict[str, Any],
    table_num: int,
    inline_fn: Any,
    *,
    compact: bool = False,
) -> list[str]:
    """在 rebuttal 内渲染独立编号 (Table R1, R2...) 的非浮动 booktabs 迷你表格。"""
    headers = [str(h) for h in (tbl.get("headers") or tbl.get("columns") or [])]
    rows = tbl.get("rows") or []
    if not headers and rows and isinstance(rows[0], (list, tuple)):
        headers = [f"Col {i + 1}" for i in range(len(rows[0]))]
    if not headers:
        return []
    n_cols = len(headers)
    col_spec = str(tbl.get("col_spec") or ("l" + "c" * max(0, n_cols - 1)))
    cap_txt = str(tbl.get("caption") or tbl.get("title") or "").strip()
    cap_label = f"Table R{table_num}" + (f": {inline_fn(cap_txt)}" if cap_txt else "")
    font_cmd = r"\scriptsize" if compact else r"\footnotesize"
    vpad = "2pt" if compact else "3pt"
    use_resize = bool(tbl.get("resize")) or compact or n_cols >= 5

    tab_lines = [
        f"\\begin{{tabular}}{{{col_spec}}}",
        r"\toprule",
        " & ".join(f"\\textbf{{{inline_fn(h)}}}" for h in headers) + r" \\",
        r"\midrule",
    ]
    for row in rows:
        if isinstance(row, (list, tuple)):
            cells = [inline_fn(str(c)) for c in row[:n_cols]]
            while len(cells) < n_cols:
                cells.append("")
            tab_lines.append(" & ".join(cells) + r" \\")
    tab_lines.extend([r"\bottomrule", r"\end{tabular}"])

    out: list[str] = [
        f"\\par\\vspace{{{vpad}}}\\noindent\\begin{{minipage}}{{\\linewidth}}",
        r"\centering",
        f"{{{font_cmd}\\bfseries\\color{{yfAccentDark}} {cap_label}}}\\par\\vspace{{1.5pt}}",
    ]
    if use_resize:
        out.append(f"{{{font_cmd}\\resizebox{{\\linewidth}}{{!}}{{%")
        out.extend(tab_lines)
        out.append("}}")
    else:
        out.append(f"{{{font_cmd}")
        out.extend(tab_lines)
        out.append("}")
    note = str(tbl.get("note") or "").strip()
    if note:
        note_cmd = r"\tiny" if compact else r"\scriptsize"
        out.append(f"\\par\\vspace{{1pt}}{{{note_cmd}\\color{{yfMuted}} {inline_fn(note)}}}")
    out.append(f"\\end{{minipage}}\\par\\vspace{{{vpad}}}")
    return out


def _render_rebuttal_figure_tex(
    fig: dict[str, Any],
    fig_num: int,
    out_dir: Path,
    inline_fn: Any,
    *,
    compact: bool = False,
) -> list[str]:
    """在 rebuttal 内安全复制本地图片至 figures/（带唯一编号前缀防重名覆盖）并渲染独立编号 (Figure R1, R2...) 非浮动插图。"""
    raw_src = fig.get("path") or fig.get("src") or fig.get("file") or fig.get("image") or ""
    if not raw_src:
        return []
    src_p = Path(str(raw_src))
    if src_p.is_file():
        fig_dir = out_dir / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)
        import shutil

        dest_name = f"fig_r{fig_num}_{src_p.name}"
        dest_p = fig_dir / dest_name
        if src_p.resolve() != dest_p.resolve():
            shutil.copy2(src_p, dest_p)
        rel_path = f"figures/{dest_name}"
    else:
        rel_path = _stage_beamer_image(raw_src, out_dir)
    if not rel_path:
        return []
    width_raw = fig.get("width")
    width_opt = r"0.92\linewidth" if compact else r"0.78\linewidth"
    if isinstance(width_raw, (int, float)) and not isinstance(width_raw, bool):
        if 0.1 <= float(width_raw) <= 1.0:
            width_opt = f"{float(width_raw):.2f}\\linewidth"
    elif isinstance(width_raw, str) and width_raw.strip():
        w_s = width_raw.strip()
        try:
            w_f = float(w_s)
            if 0.1 <= w_f <= 1.0:
                width_opt = f"{w_f:.2f}\\linewidth"
        except ValueError:
            width_opt = w_s
    cap_txt = str(fig.get("caption") or fig.get("title") or "").strip()
    cap_label = f"Figure R{fig_num}" + (f": {inline_fn(cap_txt)}" if cap_txt else "")
    font_cmd = r"\scriptsize" if compact else r"\footnotesize"
    vpad = "2pt" if compact else "3pt"
    return [
        f"\\par\\vspace{{{vpad}}}\\noindent\\begin{{minipage}}{{\\linewidth}}",
        r"\centering",
        f"\\includegraphics[width={width_opt}]{{{rel_path}}}\\par\\vspace{{1.5pt}}",
        f"{{{font_cmd}\\bfseries\\color{{yfAccentDark}} {cap_label}}}",
        f"\\end{{minipage}}\\par\\vspace{{{vpad}}}",
    ]


def _build_rebuttal_preamble_tex(
    spec: dict[str, Any],
    *,
    cjk_pkg: str,
    reb_hdr_l: str,
    reb_hdr_r: str,
) -> str:
    """生成 rebuttal 模板导言区（支持标准单栏与 compact-1page 紧凑双栏布局）。"""
    reb_compact = _is_compact_rebuttal_layout(spec.get("layout"))
    reb_max_pages = _resolve_rebuttal_max_pages(spec)
    reb_max_pages_comment = (
        f"% yf-rebuttal-max-pages: {reb_max_pages}\n" if reb_max_pages is not None else ""
    )
    if reb_compact:
        return (
            reb_max_pages_comment
            + "\\documentclass[twocolumn,letterpaper]{article}\n"
            + cjk_pkg
            + "\\usepackage[top=0.55in,bottom=0.55in,left=0.55in,right=0.55in,columnsep=0.18in,headheight=12pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\definecolor{rebCommentBar}{HTML}{4A6B8A}\n"
            + "\\definecolor{rebCommentBg}{HTML}{F3F6FA}\n"
            + "\\definecolor{rebRevisionBar}{HTML}{B85D3B}\n"
            + "\\definecolor{rebRevisionBg}{HTML}{FBF5F2}\n"
            + "\\definecolor{rebBadgeBg}{HTML}{E6EEF5}\n"
            + "\\setlength{\\parindent}{0pt}\n"
            + "\\setlength{\\parskip}{2pt}\n"
            + "\\setstretch{1.05}\n"
            + "\\AtBeginDocument{\\fontsize{9}{10.4}\\selectfont}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + f"\\fancyhead[L]{{\\scriptsize\\color{{yfMuted}}{reb_hdr_l}}}\n"
            + f"\\fancyhead[R]{{\\scriptsize\\color{{yfMuted}}{reb_hdr_r}}}\n"
            + "\\fancyfoot[C]{\\scriptsize\\color{yfMuted}Page \\thepage}\n"
            + "\\renewcommand{\\headrulewidth}{0.3pt}\n"
            + "\\renewcommand{\\footrulewidth}{0pt}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
            + "\\captionsetup{font=scriptsize,labelfont=bf}\n"
            + "\\newcommand{\\rebbadge}[1]{{\\colorbox{rebBadgeBg}{\\scriptsize\\bfseries\\color{rebCommentBar}#1}}}\n"
            + "\\newcommand{\\rebsection}[1]{%\n"
            + "  \\par\\vspace{4pt}{\\small\\bfseries\\color{yfAccentDark}#1}\\par\\vspace{1pt}{\\color{yfAccent}\\hrule height 0.6pt}\\vspace{2pt}%\n"
            + "}\n"
            + "\\newcommand{\\rebcomment}[2]{%\n"
            + "  \\par\\vspace{2pt}\\noindent\n"
            + "  {\\color{rebCommentBar}\\vrule width 2.0pt}%\n"
            + "  \\colorbox{rebCommentBg}{%\n"
            + "    \\parbox{\\dimexpr\\linewidth-2.0pt-2\\fboxsep\\relax}{%\n"
            + "      {\\scriptsize\\bfseries\\color{rebCommentBar}#1}\\par\\vspace{1pt}%\n"
            + "      {\\footnotesize\\color{yfInk}#2}%\n"
            + "    }%\n"
            + "  }\\par\\vspace{2pt}%\n"
            + "}\n"
            + "\\newcommand{\\rebrevision}[2]{%\n"
            + "  \\par\\vspace{1.5pt}\\noindent\n"
            + "  {\\color{rebRevisionBar}\\vrule width 2.0pt}%\n"
            + "  \\colorbox{rebRevisionBg}{%\n"
            + "    \\parbox{\\dimexpr\\linewidth-2.0pt-2\\fboxsep\\relax}{%\n"
            + "      {\\scriptsize\\bfseries\\color{rebRevisionBar}#1}\\par\\vspace{1pt}%\n"
            + "      {\\footnotesize\\itshape\\color{yfInk}#2}%\n"
            + "    }%\n"
            + "  }\\par\\vspace{2pt}%\n"
            + "}\n"
        )
    return (
        reb_max_pages_comment
        + "\\documentclass[10.5pt,a4paper]{article}\n"
        + cjk_pkg
        + "\\usepackage[top=2.1cm,bottom=2.1cm,left=2.1cm,right=2.1cm,headheight=14pt]{geometry}\n"
        + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
        + "\\input{yf-colors.tex}\n"
        + "\\definecolor{rebCommentBar}{HTML}{4A6B8A}\n"
        + "\\definecolor{rebCommentBg}{HTML}{F3F6FA}\n"
        + "\\definecolor{rebRevisionBar}{HTML}{B85D3B}\n"
        + "\\definecolor{rebRevisionBg}{HTML}{FBF5F2}\n"
        + "\\definecolor{rebBadgeBg}{HTML}{E6EEF5}\n"
        + "\\setlength{\\parindent}{0pt}\n"
        + "\\setlength{\\parskip}{4pt}\n"
        + "\\setstretch{1.22}\n"
        + "\\pagestyle{fancy}\n"
        + "\\fancyhf{}\n"
        + f"\\fancyhead[L]{{\\footnotesize\\color{{yfMuted}}{reb_hdr_l}}}\n"
        + f"\\fancyhead[R]{{\\footnotesize\\color{{yfMuted}}{reb_hdr_r}}}\n"
        + "\\fancyfoot[C]{\\footnotesize\\color{yfMuted}Page \\thepage}\n"
        + "\\renewcommand{\\headrulewidth}{0.4pt}\n"
        + "\\renewcommand{\\footrulewidth}{0pt}\n"
        + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
        + "\\captionsetup{font=small,labelfont=bf}\n"
        + "\\newcommand{\\rebbadge}[1]{{\\colorbox{rebBadgeBg}{\\footnotesize\\bfseries\\color{rebCommentBar}#1}}}\n"
        + "\\newcommand{\\rebsection}[1]{%\n"
        + "  \\par\\vspace{10pt}{\\large\\bfseries\\color{yfAccentDark}#1}\\par\\vspace{2pt}{\\color{yfAccent}\\hrule height 0.8pt}\\vspace{5pt}%\n"
        + "}\n"
        + "\\newcommand{\\rebcomment}[2]{%\n"
        + "  \\par\\vspace{4pt}\\noindent\n"
        + "  {\\color{rebCommentBar}\\vrule width 2.6pt}%\n"
        + "  \\colorbox{rebCommentBg}{%\n"
        + "    \\parbox{\\dimexpr\\linewidth-2.6pt-2\\fboxsep\\relax}{%\n"
        + "      {\\footnotesize\\bfseries\\color{rebCommentBar}#1}\\par\\vspace{2pt}%\n"
        + "      {\\small\\color{yfInk}#2}%\n"
        + "    }%\n"
        + "  }\\par\\vspace{4pt}%\n"
        + "}\n"
        + "\\newcommand{\\rebrevision}[2]{%\n"
        + "  \\par\\vspace{3pt}\\noindent\n"
        + "  {\\color{rebRevisionBar}\\vrule width 2.6pt}%\n"
        + "  \\colorbox{rebRevisionBg}{%\n"
        + "    \\parbox{\\dimexpr\\linewidth-2.6pt-2\\fboxsep\\relax}{%\n"
        + "      {\\footnotesize\\bfseries\\color{rebRevisionBar}#1}\\par\\vspace{2pt}%\n"
        + "      {\\small\\itshape\\color{yfInk}#2}%\n"
        + "    }%\n"
        + "  }\\par\\vspace{5pt}%\n"
        + "}\n"
    )


def _render_rebuttal_body_tex(
    spec: dict[str, Any],
    *,
    out_dir: Path,
    title: str,
    authors_tex: str,
    affil: str,
    date_str: str,
    inline_fn: Any,
) -> list[str]:
    """渲染 rebuttal 正文（支持 common_responses、Table R1/Figure R1 与 compact-1page 双栏模式）。"""
    reb_compact = _is_compact_rebuttal_layout(spec.get("layout"))
    default_blind = "double-blind" if reb_compact else "single-blind"
    blind_mode = str(spec.get("blind_mode") or default_blind).strip().lower()
    is_double_blind = blind_mode in ("double-blind", "double", "anonymous", "blind")
    reb_ms_id = _esc_tex(spec.get("manuscript_id") or "")
    reb_journal = _esc_tex(spec.get("journal") or "")
    reb_author_clean = re.sub(r"\s*\\and\s*", ", ", authors_tex)
    reb_author_line = "Anonymous Authors" if is_double_blind else reb_author_clean
    reb_affil_line = "" if is_double_blind else affil
    meta_bits: list[str] = []
    if reb_journal:
        meta_bits.append(f"\\textbf{{Journal / Venue:}} {reb_journal}")
    if reb_ms_id:
        meta_bits.append(f"\\textbf{{Manuscript ID:}} {reb_ms_id}")
    if date_str:
        meta_bits.append(f"\\textbf{{Date:}} {date_str}")

    hdr_block: list[str] = [
        "{\\centering\\scriptsize\\bfseries\\color{yfAccentDark} AUTHOR REBUTTAL\\par}"
        if reb_compact
        else "{\\centering\\small\\bfseries\\color{yfAccentDark} POINT-BY-POINT RESPONSE TO REVIEWERS\\par}",
        f"\\vspace{{{'2' if reb_compact else '4'}pt}}{{\\centering\\{'normalsize' if reb_compact else 'Large'}\\bfseries\\color{{yfInk}} {title}\\par}}",
    ]
    if meta_bits:
        hdr_block.append(
            f"\\vspace{{{'2' if reb_compact else '4'}pt}}{{\\centering\\{'scriptsize' if reb_compact else 'footnotesize'}\\color{{yfMuted}} "
            + " \\;\\textbar\\; ".join(meta_bits)
            + "\\par}"
        )
    if reb_author_line:
        hdr_block.append(
            f"\\vspace{{{'1' if reb_compact else '3'}pt}}{{\\centering\\{'scriptsize' if reb_compact else 'small'}\\color{{yfInk}} {reb_author_line}\\par}}"
        )
    if reb_affil_line:
        hdr_block.append(
            f"\\vspace{{1pt}}{{\\centering\\{'scriptsize' if reb_compact else 'footnotesize'}\\color{{yfMuted}} {reb_affil_line}\\par}}"
        )
    hdr_block.append(
        "\\vspace{3pt}{\\color{yfAccent}\\hrule height 0.8pt}\\vspace{4pt}"
        if reb_compact
        else "\\vspace{6pt}{\\color{yfAccent}\\hrule height 1.0pt}\\vspace{8pt}"
    )

    lines: list[str] = ["\\begin{document}"]
    if reb_compact:
        lines.append("\\twocolumn[")
        lines.extend(hdr_block)
        lines.append("]")
    else:
        lines.extend(hdr_block)

    tbl_counter = 0
    fig_counter = 0

    def _append_media(item: dict[str, Any]) -> None:
        nonlocal tbl_counter, fig_counter
        raw_tbls = item.get("table")
        if isinstance(raw_tbls, dict):
            tbl_list = [raw_tbls]
        elif isinstance(raw_tbls, list):
            tbl_list = [t for t in raw_tbls if isinstance(t, dict)]
        else:
            tbl_list = []
        for tbl in tbl_list:
            rendered_tbl = _render_rebuttal_table_tex(tbl, tbl_counter + 1, inline_fn, compact=reb_compact)
            if rendered_tbl:
                tbl_counter += 1
                lines.extend(rendered_tbl)

        raw_figs = item.get("figure")
        if isinstance(raw_figs, dict):
            fig_list = [raw_figs]
        elif isinstance(raw_figs, list):
            fig_list = [f for f in raw_figs if isinstance(f, dict)]
        else:
            fig_list = []
        for fig in fig_list:
            rendered_fig = _render_rebuttal_figure_tex(fig, fig_counter + 1, out_dir, inline_fn, compact=reb_compact)
            if rendered_fig:
                fig_counter += 1
                lines.extend(rendered_fig)

    cover_raw = spec.get("cover_letter")
    if cover_raw:
        lines.append("\\rebsection{Cover Letter to the Editor}")
        cover_paras = (
            cover_raw
            if isinstance(cover_raw, list)
            else [p.strip() for p in str(cover_raw).split("\n\n") if p.strip()]
        )
        for cp in cover_paras:
            lines.append(inline_fn(cp) + "\\par")

    common_responses = spec.get("common_responses") if isinstance(spec.get("common_responses"), list) else []
    if common_responses:
        lines.append("\\rebsection{Global Response to Common Concerns}")
        for c_i, cr in enumerate(common_responses, start=1):
            if not isinstance(cr, dict):
                continue
            badge_txt = _format_rebuttal_reviewer_badges(cr.get("reviewers"))
            cr_title = str(cr.get("title") or cr.get("topic") or f"Common Concern {c_i}").strip()
            title_parts: list[str] = []
            if badge_txt:
                title_parts.append(f"\\rebbadge{{{_esc_tex(badge_txt)}}}\\;")
            title_parts.append(f"\\textbf{{\\color{{yfAccentDark}}{inline_fn(cr_title)}}}")
            lines.append(f"\\par\\vspace{{{'2' if reb_compact else '4'}pt}}\\noindent " + "".join(title_parts) + "\\par")
            cr_comment = str(cr.get("comment") or "").strip()
            if cr_comment:
                lines.append(f"\\rebcomment{{{_esc_tex(badge_txt or f'G{c_i}')}}}{{{inline_fn(cr_comment)}}}")
            cr_resp = str(cr.get("response") or "").strip()
            if cr_resp:
                lines.append(f"\\noindent {inline_fn(cr_resp)}\\par")
            _append_media(cr)
            cr_rev = str(cr.get("revision") or "").strip()
            if cr_rev:
                cr_loc = str(cr.get("location") or "").strip()
                rev_hdr = f"Revised Manuscript Excerpt ({cr_loc})" if cr_loc else "Revised Manuscript Excerpt"
                lines.append(f"\\rebrevision{{{_esc_tex(rev_hdr)}}}{{{inline_fn(cr_rev)}}}")

    reviewers = spec.get("reviewers") if isinstance(spec.get("reviewers"), list) else []
    index_rows: list[tuple[str, str, str, str]] = []
    for r_i, rev in enumerate(reviewers, start=1):
        if not isinstance(rev, dict):
            continue
        r_name = str(rev.get("name") or f"Reviewer {r_i}")
        for p_i, pt in enumerate(rev.get("points") or [], start=1):
            if not isinstance(pt, dict):
                continue
            pid = str(pt.get("id") or f"R{r_i}.C{p_i}")
            loc = str(pt.get("location") or "—")
            st = str(pt.get("status") or "Revised")
            index_rows.append((pid, r_name, loc, st))

    if index_rows and not reb_compact:
        lines.extend([
            "\\rebsection{Summary of Revisions}",
            "\\begin{center}",
            "\\small",
            "\\begin{tabular}{p{0.14\\linewidth}p{0.20\\linewidth}p{0.42\\linewidth}p{0.15\\linewidth}}",
            "\\toprule",
            "\\textbf{Point ID} & \\textbf{Reviewer} & \\textbf{Location in Manuscript} & \\textbf{Status} \\\\",
            "\\midrule",
        ])
        for pid, r_name, loc, st in index_rows:
            lines.append(
                f"{_esc_tex(pid)} & {_esc_tex(r_name)} & {_esc_tex(loc)} & \\textbf{{{_esc_tex(st)}}} \\\\"
            )
        lines.extend([
            "\\bottomrule",
            "\\end{tabular}",
            "\\end{center}\\vspace{4pt}",
        ])

    for r_i, rev in enumerate(reviewers, start=1):
        if not isinstance(rev, dict):
            continue
        r_name = str(rev.get("name") or f"Reviewer {r_i}")
        lines.append(f"\\rebsection{{Response to {_esc_tex(r_name)}}}")
        if rev.get("summary"):
            lines.append(inline_fn(rev["summary"]) + "\\par\\vspace{3pt}")
        for p_i, pt in enumerate(rev.get("points") or [], start=1):
            if not isinstance(pt, dict):
                continue
            pid = str(pt.get("id") or f"R{r_i}.C{p_i}")
            loc = str(pt.get("location") or "").strip()
            st = str(pt.get("status") or "Revised").strip()
            hdr_parts = [f"Comment {pid}"]
            if st:
                hdr_parts.append(f"[{st}]")
            if loc:
                hdr_parts.append(f"({loc})")
            lines.append(f"\\rebcomment{{{_esc_tex(' '.join(hdr_parts))}}}{{{inline_fn(pt.get('comment') or '')}}}")
            resp_txt = pt.get("response") or ""
            if resp_txt:
                lines.append(f"\\noindent\\textbf{{\\color{{yfAccentDark}}Author Response:}} {inline_fn(resp_txt)}\\par")
            _append_media(pt)
            rev_txt = pt.get("revision") or ""
            if rev_txt:
                rev_hdr = f"Revised Manuscript Excerpt ({loc})" if loc else "Revised Manuscript Excerpt"
                lines.append(f"\\rebrevision{{{_esc_tex(rev_hdr)}}}{{{inline_fn(rev_txt)}}}")
    return lines


def _stage_beamer_image(raw_path: Any, out_dir: Path) -> str:
    """将幻灯片引用的本地图片安全复制到工程 figures/ 目录并返回 POSIX 相对路径。"""
    s = str(raw_path or "").strip()
    if not s:
        return ""
    p = Path(s)
    if p.is_file():
        fig_dir = out_dir / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)
        import shutil

        dest = fig_dir / p.name
        try:
            if p.resolve() != dest.resolve():
                shutil.copy2(p, dest)
        except OSError:
            return p.as_posix()
        return f"figures/{p.name}"
    return s.replace("\\", "/")


def _render_beamer_table_tex(tbl: dict[str, Any], inline_fn: Any) -> list[str]:
    """在 Beamer 帧内渲染清爽学术 booktabs 三线表（兼容 headers+rows 结构）。"""
    headers = [str(h) for h in (tbl.get("headers") or tbl.get("columns") or [])]
    rows = tbl.get("rows") or []
    if not headers and rows:
        headers = [f"Col {i + 1}" for i in range(len(rows[0]))]
    if not headers:
        return []
    n_cols = len(headers)
    col_spec = "l" + "c" * max(0, n_cols - 1)
    lines: list[str] = []
    cap = str(tbl.get("caption") or tbl.get("title") or "").strip()
    if cap:
        lines.append(f"{{\\footnotesize\\bfseries\\color{{yfAccentDark}} {inline_fn(cap)}}}\\par\\vspace{{3pt}}")
    lines.extend([
        "{\\footnotesize",
        f"\\begin{{tabular}}{{{col_spec}}}",
        "\\toprule",
        " & ".join(f"\\textbf{{{inline_fn(h)}}}" for h in headers) + " \\\\",
        "\\midrule",
    ])
    for row in rows:
        if isinstance(row, (list, tuple)):
            cells = [inline_fn(str(c)) for c in row[:n_cols]]
            while len(cells) < n_cols:
                cells.append("")
            lines.append(" & ".join(cells) + " \\\\")
    lines.extend([
        "\\bottomrule",
        "\\end{tabular}",
        "}\\par\\vspace{4pt}",
    ])
    note = str(tbl.get("note") or "").strip()
    if note:
        lines.append(f"{{\\scriptsize\\color{{yfMuted}} {inline_fn(note)}}}\\par")
    return lines


def _render_beamer_column_tex(col: Any, *, out_dir: Path, inline_fn: Any) -> list[str]:
    """渲染 Beamer 两栏幻灯片中的单栏内容（支持标题、要点、段落、图片、公式、表格与强调块）。"""
    out: list[str] = []
    if isinstance(col, str):
        out.append(inline_fn(col) + "\\par")
        return out
    if isinstance(col, list):
        out.append("\\begin{itemize}")
        for b in col:
            out.append(f"  \\item {inline_fn(str(b))}")
        out.append("\\end{itemize}")
        return out
    if not isinstance(col, dict):
        return out

    if col.get("title") or col.get("heading"):
        out.append(f"{{\\small\\bfseries\\color{{yfAccentDark}} {inline_fn(str(col.get('title') or col.get('heading')))}}}\\par\\vspace{{4pt}}")
    for p in col.get("paragraphs") or []:
        out.append(f"{{\\small {inline_fn(str(p))}}}\\par\\vspace{{3pt}}")
    bullets = col.get("bullets") or col.get("items") or []
    if bullets:
        out.append("\\begin{itemize}\\small")
        for b in bullets:
            out.append(f"  \\item {inline_fn(str(b))}")
        out.append("\\end{itemize}")
    eq = col.get("equation") or col.get("math")
    if eq:
        eq_s = str(eq).strip().strip("$")
        out.append(f"\\[ {eq_s} \\]")
    callout = col.get("callout") or col.get("theorem")
    if callout:
        if isinstance(callout, dict):
            ct = str(callout.get("title") or "Key Insight")
            cb = str(callout.get("body") or callout.get("text") or "")
        else:
            ct, cb = "Key Insight", str(callout)
        out.append(f"\\yfbeamercallout{{{_esc_tex(ct)}}}{{{inline_fn(cb)}}}")
    tbl = col.get("table")
    if isinstance(tbl, dict):
        out.extend(_render_beamer_table_tex(tbl, inline_fn))
    fig = col.get("figure") or col.get("image")
    if fig:
        if isinstance(fig, dict):
            img_p = _stage_beamer_image(fig.get("path") or fig.get("src"), out_dir)
            cap = str(fig.get("caption") or "").strip()
        else:
            img_p = _stage_beamer_image(fig, out_dir)
            cap = str(col.get("caption") or "").strip()
        if img_p:
            out.append("\\begin{center}")
            out.append(f"  \\includegraphics[width=0.96\\linewidth,height=0.56\\textheight,keepaspectratio]{{{img_p}}}")
            if cap:
                out.append(f"  \\par\\vspace{{2pt}}{{\\scriptsize\\color{{yfMuted}} {inline_fn(cap)}}}")
            out.append("\\end{center}")
    return out


def _render_academic_beamer_body_tex(
    spec: dict[str, Any],
    *,
    out_dir: Path,
    has_cjk: bool,
    inline_fn: Any,
    title: str,
    subtitle: str,
    authors_clean: str,
    affil: str,
    date_str: str,
    abstract: str,
    keywords: str,
) -> list[str]:
    """渲染 Metropolis 极简 16:9 学术答辩 Beamer 帧序列（支持 slides 显式模式与常规论文自动分帧兜底）。"""
    out: list[str] = ["\\begin{document}"]
    slides = spec.get("slides")

    def _append_cover_frame(
        f_title: str,
        f_sub: str,
        f_auth: str,
        f_affil: str,
        f_date: str,
        f_kicker: str = "",
    ) -> None:
        out.extend([
            "\\begin{frame}[plain]",
            "  \\vspace*{0.08\\textheight}",
            f"  {{\\scriptsize\\bfseries\\color{{yfAccent}} {f_kicker}}}\\par\\vspace{{6pt}}" if f_kicker else "",
            f"  {{\\LARGE\\bfseries\\color{{yfInk}} {f_title}}}\\par\\vspace{{6pt}}",
            f"  {{\\normalsize\\color{{yfMuted}} {f_sub}}}\\par\\vspace{{10pt}}" if f_sub else "\\vspace{6pt}",
            "  {\\color{yfAccent}\\rule{0.28\\textwidth}{1.6pt}}\\par\\vspace{14pt}",
            f"  {{\\normalsize\\color{{yfInk}} {f_auth}}}\\par\\vspace{{4pt}}" if f_auth else "",
            f"  {{\\small\\color{{yfMuted}} {f_affil}}}\\par\\vspace{{4pt}}" if f_affil else "",
            f"  {{\\footnotesize\\color{{yfMuted}} {f_date}}}\\par" if f_date else "",
            "\\end{frame}",
        ])

    def _append_section_frame(s_title: str, s_sub: str = "", s_num: str = "") -> None:
        out.extend([
            "\\begin{frame}[plain]",
            "  \\vspace*{0.22\\textheight}",
            f"  {{\\footnotesize\\bfseries\\color{{yfAccent}} {s_num}}}\\par\\vspace{{4pt}}" if s_num else "",
            f"  {{\\LARGE\\bfseries\\color{{yfAccentDark}} {s_title}}}\\par\\vspace{{8pt}}",
            "  {\\color{yfAccent}\\rule{0.22\\textwidth}{1.4pt}}\\par\\vspace{8pt}",
            f"  {{\\small\\color{{yfMuted}} {s_sub}}}\\par" if s_sub else "",
            "\\end{frame}",
        ])

    def _append_refs_frame(refs_list: list[Any], frame_title: str = "") -> None:
        if not refs_list:
            return
        import gbt7714

        ft = frame_title or ("参考文献" if has_cjk else "References")
        bib_res = gbt7714.format_bibliography(refs_list, style="numeric")
        items = bib_res.get("items") or []
        out.append(f"\\begin{{frame}}{{{_esc_tex(ft)}}}")
        out.append("  {\\scriptsize\\color{yfInk}")
        out.append("  \\begin{enumerate}")
        for it in items[:10]:
            out.append(f"    \\item {_esc_tex(str(it.get('text') or it.get('full_text') or ''))}")
        out.append("  \\end{enumerate}")
        out.append("  }")
        out.append("\\end{frame}")

    if isinstance(slides, list) and slides:
        has_title_slide = any(isinstance(s, dict) and str(s.get("type") or "").lower() == "title" for s in slides)
        if not has_title_slide:
            kicker = _esc_tex(spec.get("venue") or spec.get("conference") or ("学术报告" if has_cjk else "Academic Presentation"))
            _append_cover_frame(title, subtitle, authors_clean, affil, date_str, kicker)

        for idx_s, sl in enumerate(slides, start=1):
            if not isinstance(sl, dict):
                continue
            stype = str(sl.get("type") or "content").strip().lower()
            stitle = _esc_tex(sl.get("title") or sl.get("heading") or "")
            ssub = _esc_tex(sl.get("subtitle") or "")

            if stype == "title":
                t_val = stitle or title
                sub_val = ssub or subtitle
                au_val = _esc_tex(sl.get("authors") if isinstance(sl.get("authors"), str) else ", ".join(sl["authors"])) if sl.get("authors") else authors_clean
                af_val = _esc_tex(sl.get("affiliation") or "") or affil
                dt_val = _esc_tex(sl.get("date") or "") or date_str
                kicker = _esc_tex(sl.get("kicker") or sl.get("venue") or spec.get("venue") or "")
                _append_cover_frame(t_val, sub_val, au_val, af_val, dt_val, kicker)
                continue

            if stype == "section":
                s_num = _esc_tex(sl.get("number") or sl.get("kicker") or f"SECTION {idx_s:02d}")
                _append_section_frame(stitle or f"Section {idx_s}", ssub, s_num)
                continue

            if stype == "references":
                _append_refs_frame(sl.get("references") or spec.get("references") or [], str(sl.get("title") or ""))
                continue

            has_code_blk = bool(sl.get("code_blocks"))
            frag_opt = "[fragile]" if has_code_blk else ""
            out.append(f"\\begin{{frame}}{frag_opt}{{{stitle or f'Slide {idx_s}'}}}")
            if ssub:
                out.append(f"  \\framesubtitle{{{ssub}}}")

            if stype == "two-column":
                left_w = float(sl.get("left_width", 0.48))
                right_w = float(sl.get("right_width", max(0.25, 0.96 - left_w)))
                out.append("  \\begin{columns}[T,onlytextwidth]")
                out.append(f"    \\begin{{column}}{{{left_w:.2f}\\textwidth}}")
                out.extend("      " + ln for ln in _render_beamer_column_tex(sl.get("left"), out_dir=out_dir, inline_fn=inline_fn))
                out.append("    \\end{column}")
                out.append(f"    \\begin{{column}}{{{right_w:.2f}\\textwidth}}")
                out.extend("      " + ln for ln in _render_beamer_column_tex(sl.get("right"), out_dir=out_dir, inline_fn=inline_fn))
                out.append("    \\end{column}")
                out.append("  \\end{columns}")
            elif stype == "table":
                tbl_obj = sl.get("table") if isinstance(sl.get("table"), dict) else sl
                out.append("  \\begin{center}")
                out.extend("    " + ln for ln in _render_beamer_table_tex(tbl_obj, inline_fn))
                out.append("  \\end{center}")
                for b in sl.get("bullets") or []:
                    out.append(f"  {{\\footnotesize\\color{{yfMuted}} $\\bullet$ {inline_fn(str(b))}}}\\par")
            elif stype == "figure":
                fig_obj = sl.get("figure") if isinstance(sl.get("figure"), dict) else sl
                img_p = _stage_beamer_image(fig_obj.get("path") or fig_obj.get("src") or sl.get("image"), out_dir)
                cap = str(fig_obj.get("caption") or sl.get("caption") or "").strip()
                if img_p:
                    out.append("  \\begin{center}")
                    out.append(f"    \\includegraphics[width=0.86\\textwidth,height=0.62\\textheight,keepaspectratio]{{{img_p}}}")
                    if cap:
                        out.append(f"    \\par\\vspace{{4pt}}{{\\footnotesize\\color{{yfMuted}} {inline_fn(cap)}}}")
                    out.append("  \\end{center}")
                for b in sl.get("bullets") or []:
                    out.append(f"  {{\\footnotesize\\color{{yfInk}} $\\bullet$ {inline_fn(str(b))}}}\\par")
            else:
                # content 默认帧
                for p in sl.get("paragraphs") or []:
                    out.append(f"  {inline_fn(str(p))}\\par\\vspace{{4pt}}")
                bullets = sl.get("bullets") or sl.get("items") or []
                if bullets:
                    out.append("  \\begin{itemize}")
                    for b in bullets:
                        out.append(f"    \\item {inline_fn(str(b))}")
                    out.append("  \\end{itemize}")
                for eq in sl.get("equations") or ([] if not sl.get("equation") else [sl["equation"]]):
                    eq_s = str(eq.get("latex") if isinstance(eq, dict) else eq).strip().strip("$")
                    if eq_s:
                        out.append(f"  \\[ {eq_s} \\]")
                callout = sl.get("callout") or sl.get("theorem")
                if callout:
                    if isinstance(callout, dict):
                        ct = str(callout.get("title") or ("核心结论" if has_cjk else "Key Insight"))
                        cb = str(callout.get("body") or callout.get("text") or "")
                    else:
                        ct = "核心结论" if has_cjk else "Key Insight"
                        cb = str(callout)
                    out.append(f"  \\yfbeamercallout{{{_esc_tex(ct)}}}{{{inline_fn(cb)}}}")
                if isinstance(sl.get("table"), dict):
                    out.append("  \\begin{center}")
                    out.extend("    " + ln for ln in _render_beamer_table_tex(sl["table"], inline_fn))
                    out.append("  \\end{center}")
                for cb in sl.get("code_blocks") or []:
                    if isinstance(cb, dict) and cb.get("code"):
                        lang = _LISTINGS_LANG_MAP.get(str(cb.get("lang") or cb.get("language") or "").lower(), "")
                        opts = ["style=yfcode"]
                        if lang:
                            opts.append(f"language={lang}")
                        if cb.get("caption"):
                            opts.append(f"caption={{{_esc_tex(str(cb['caption']))}}}")
                        if cb.get("label"):
                            opts.append(f"label={{{str(cb['label']).strip()}}}")
                        out.append(f"  \\begin{{lstlisting}}[{','.join(opts)}]")
                        out.append(str(cb["code"]).rstrip("\n"))
                        out.append("  \\end{lstlisting}")

            out.append("\\end{frame}")
    else:
        # 兜底模式：由常规学术论文 spec 自动生成封面帧、摘要帧、章节内容帧与参考文献帧
        kicker = _esc_tex(spec.get("journal") or spec.get("venue") or ("学术论文报告" if has_cjk else "Research Presentation"))
        _append_cover_frame(title, subtitle, authors_clean, affil, date_str, kicker)

        if abstract:
            abs_title = "研究摘要与核心贡献" if has_cjk else "Abstract & Core Contributions"
            out.append(f"\\begin{{frame}}{{{_esc_tex(abs_title)}}}")
            out.append(f"  \\yfbeamercallout{{{_esc_tex('摘要' if has_cjk else 'Overview')}}}{{{abstract}}}")
            if keywords:
                kw_lbl = "关键词：" if has_cjk else "Keywords: "
                out.append(f"  \\vspace{{6pt}}{{\\footnotesize\\color{{yfMuted}}\\textbf{{{_esc_tex(kw_lbl)}}} {keywords}}}\\par")
            out.append("\\end{frame}")

        for sec in spec.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            sec_h = _esc_tex(str(sec.get("heading") or "Section"))
            sec_has_code = bool(sec.get("code_blocks"))
            frag_opt = "[fragile]" if sec_has_code else ""
            out.append(f"\\begin{{frame}}{frag_opt}{{{sec_h}}}")
            paras = [str(p).strip() for p in (sec.get("paragraphs") or []) if str(p).strip()]
            if paras:
                out.append("  \\begin{itemize}")
                for p in paras[:4]:
                    out.append(f"    \\item {inline_fn(p)}")
                out.append("  \\end{itemize}")
            for eq in (sec.get("equations") or [])[:2]:
                eq_s = str(eq.get("latex") if isinstance(eq, dict) else eq).strip().strip("$")
                if eq_s:
                    out.append(f"  \\[ {eq_s} \\]")
            for tbl in (sec.get("tables") or [])[:1]:
                if isinstance(tbl, dict):
                    out.append("  \\begin{center}")
                    out.extend("    " + ln for ln in _render_beamer_table_tex(tbl, inline_fn))
                    out.append("  \\end{center}")
            for fig in (sec.get("figures") or [])[:1]:
                if not isinstance(fig, dict):
                    continue
                subfigs = fig.get("subfigures") or []
                if subfigs:
                    out.append("  \\begin{columns}[T,onlytextwidth]")
                    col_w = round(0.94 / max(len(subfigs), 1), 2)
                    for sf in subfigs[:3]:
                        sf_p = _stage_beamer_image(sf.get("path"), out_dir)
                        sf_cap = str(sf.get("caption") or "")
                        out.append(f"    \\begin{{column}}{{{col_w:.2f}\\textwidth}}")
                        out.append("      \\centering")
                        if sf_p:
                            out.append(f"      \\includegraphics[width=0.94\\linewidth,height=0.38\\textheight,keepaspectratio]{{{sf_p}}}")
                        if sf_cap:
                            out.append(f"      \\par{{\\scriptsize\\color{{yfMuted}} {inline_fn(sf_cap)}}}")
                        out.append("    \\end{column}")
                    out.append("  \\end{columns}")
                else:
                    fp = _stage_beamer_image(fig.get("path"), out_dir)
                    if fp:
                        out.append("  \\begin{center}")
                        out.append(f"    \\includegraphics[width=0.72\\textwidth,height=0.42\\textheight,keepaspectratio]{{{fp}}}")
                        if fig.get("caption"):
                            out.append(f"    \\par{{\\scriptsize\\color{{yfMuted}} {inline_fn(str(fig['caption']))}}}")
                        out.append("  \\end{center}")
            for cb in (sec.get("code_blocks") or [])[:1]:
                if isinstance(cb, dict) and cb.get("code"):
                    lang = _LISTINGS_LANG_MAP.get(str(cb.get("lang") or cb.get("language") or "").lower(), "")
                    opts = ["style=yfcode"]
                    if lang:
                        opts.append(f"language={lang}")
                    if cb.get("caption"):
                        opts.append(f"caption={{{_esc_tex(str(cb['caption']))}}}")
                    if cb.get("label"):
                        opts.append(f"label={{{str(cb['label']).strip()}}}")
                    out.append(f"  \\begin{{lstlisting}}[{','.join(opts)}]")
                    out.append(str(cb["code"]).rstrip("\n"))
                    out.append("  \\end{lstlisting}")
            out.append("\\end{frame}")

        if spec.get("references"):
            _append_refs_frame(spec["references"])

    return out


def _generate_latex_project_impl(
    spec: dict[str, Any],
    out_dir: Path,
    *,
    template: str | None = None,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """由结构化论文 JSON 生成完整、可编译的 LaTeX 工程（main.tex + references.bib + yf-colors.tex）。"""
    tpl = (template or spec.get("latex_template") or "cn-article").strip().lower()
    if tpl not in TEMPLATES:
        raise ValueError(f"未知 LaTeX 模板 {tpl!r}，可选：{', '.join(TEMPLATES)}")
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    out_dir.mkdir(parents=True, exist_ok=True)
    colors_path = out_dir / "yf-colors.tex"
    colors_path.write_text(export_latex_xcolor(theme), encoding="utf-8")

    bib_text, bib_keys = _build_bib_entries(spec)
    bib_path = out_dir / "references.bib"
    bib_path.write_text(bib_text, encoding="utf-8")

    has_cjk = _spec_has_cjk(spec)
    has_code, has_subfig = _spec_feature_flags(spec)
    has_callout = _spec_has_callouts(spec)
    cjk_pkg = "\\usepackage[heading=false]{ctex}\n" if has_cjk else ""
    subcap_pkg = ""
    if has_subfig:
        if tpl == "ieee":
            subcap_pkg = (
                "\\makeatletter\\let\\MYcaption\\@makecaption\\makeatother\n"
                "\\usepackage{subcaption}\n"
                "\\makeatletter\\let\\@makecaption\\MYcaption\\makeatother\n"
            )
        else:
            subcap_pkg = "\\usepackage{subcaption}\n"
    listings_block = ""
    if has_code:
        listings_block = (
            "\\usepackage{listings}\n"
            "\\lstdefinestyle{yfcode}{\n"
            "  backgroundcolor=\\color{yfBg},\n"
            "  basicstyle=\\ttfamily\\small\\color{yfInk},\n"
            "  keywordstyle=\\bfseries\\color{yfAccentDark},\n"
            "  commentstyle=\\itshape\\color{yfMuted},\n"
            "  rulecolor=\\color{yfBorder},\n"
            "  frame=single,\n"
            "  breaklines=true,\n"
            "  columns=flexible,\n"
            "  keepspaces=true,\n"
            "  extendedchars=false,\n"
            "  tabsize=4\n"
            "}\n"
        )
    bib_key_set = set(bib_keys)
    footnotes_map: dict[str, str] | None = spec.get("footnotes") or None
    is_thesis = is_thesis_template(tpl)
    thesis_meta = resolve_thesis_meta(spec, template_name=tpl) if is_thesis else None
    raw_bib_style = str(
        spec.get("bib_style") or (thesis_meta["bib_style"] if thesis_meta else "numeric")
    ).strip().lower()
    bib_style_mode = "author-year" if "author-year" in raw_bib_style else "numeric"
    cite_superscript = bool(
        spec.get("cite_superscript", thesis_meta["cite_superscript"] if thesis_meta else False)
    )
    if bib_style_mode == "author-year":
        cite_superscript = False
    import _intl_bib

    explicit_gbt = raw_bib_style == "gbt7714" or str(spec.get("bib_format") or "").strip().lower() == "gbt7714"
    intl_bib_style_override = raw_bib_style if raw_bib_style in _intl_bib.INTL_BIB_STYLES else ""
    use_gbt_bib = bool(spec.get("references")) and (
        is_thesis
        or tpl == "nsfc-proposal"
        or bib_style_mode == "author-year"
        or str(spec.get("bib_format") or "").strip().lower() == "gbt7714"
    )
    if use_gbt_bib:
        import gbt7714

    bib_info = (
        gbt7714.format_bibliography(spec.get("references", []), style=bib_style_mode)
        if use_gbt_bib
        else None
    )

    compress_numeric_cites = bool(
        thesis_meta
        and thesis_meta.get("formal_thesis_mode")
        and use_gbt_bib
        and bib_style_mode == "numeric"
        and bib_info is not None
    )

    def _inline(val: Any, *, allow_fn: bool = True) -> str:
        return _render_tex_inline(
            val,
            valid_bib_keys=bib_key_set,
            footnotes=footnotes_map if allow_fn else None,
            bib_info=bib_info,
            bib_style=bib_style_mode,
            cite_superscript=cite_superscript,
            compress_numeric_cites=compress_numeric_cites,
        )

    raw_title = str(spec.get("title", "未命名论文"))
    title = _esc_tex(raw_title)
    short_title = _esc_tex(raw_title[:32]) if is_thesis else _esc_tex(_smart_short_title(raw_title, max_len=44))
    subtitle = _esc_tex(spec.get("subtitle", "")) if spec.get("subtitle") else ""
    authors_raw = spec.get("authors", [])
    authors_list = authors_raw if isinstance(authors_raw, list) else [str(authors_raw)]
    authors_tex = r" \and ".join(_esc_tex(a) for a in authors_list) if authors_list else "Author"
    affil = _esc_tex(spec.get("affiliation", ""))
    date_str = _esc_tex(spec.get("date", r"\today")) if spec.get("date") else r"\today"
    abstract = _inline(spec["abstract"]) if spec.get("abstract") else ""
    abstract_en = _inline(spec["abstract_en"]) if spec.get("abstract_en") else ""
    kw_raw = spec.get("keywords", [])
    keywords = "；".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) else _esc_tex(kw_raw)
    kw_en_raw = spec.get("keywords_en", [])
    keywords_en = "; ".join(_esc_tex(k) for k in kw_en_raw) if isinstance(kw_en_raw, list) else _esc_tex(kw_en_raw)

    # 模板导言区（全部确保 Tectonic XeTeX 引擎零缺失宏包可真编译）
    is_anonymous = bool(spec.get("anonymous"))
    raw_year = str(spec.get("year") or "").strip()
    if not re.fullmatch(r"\d{4}", raw_year):
        yr_m = re.search(r"\b(19\d{2}|20\d{2})\b", str(spec.get("date") or ""))
        raw_year = yr_m.group(1) if yr_m else "2026"
    conf_year = _esc_tex(raw_year)
    cvpr_paper_id = _esc_tex(str(spec.get("paper_id") or "XXXX").strip() or "XXXX")
    if tpl == "cn-article":
        preamble = r"""\documentclass[11pt,a4paper]{ctexart}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption}
\input{yf-colors.tex}
\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}
\captionsetup{font=small,labelfont=bf}
"""
    elif is_thesis and thesis_meta is not None:
        m = thesis_meta["margins_cm"]
        running_hdr = _esc_tex(thesis_meta["running_header"]) if thesis_meta["running_header"] else short_title
        hdr_pos = "C" if thesis_meta["formal_thesis_mode"] else "R"
        ctex_cfg = ""
        if thesis_meta["formal_thesis_mode"]:
            if thesis_meta["chapter_heading_style"] == "chinese":
                ctex_cfg = (
                    "\\ctexset{\n"
                    "  section = {name = {第,章}, number = \\chinese{section}, format = \\centering\\heiti\\zihao{3}},\n"
                    "  subsection = {format = \\raggedright\\heiti\\zihao{4}},\n"
                    "  subsubsection = {format = \\raggedright\\heiti\\zihao{-4}}\n"
                    "}\n"
                )
            else:
                ctex_cfg = (
                    "\\ctexset{\n"
                    "  section = {name = {第~,~章}, number = \\arabic{section}, format = \\centering\\heiti\\zihao{3}},\n"
                    "  subsection = {format = \\raggedright\\heiti\\zihao{4}},\n"
                    "  subsubsection = {format = \\raggedright\\heiti\\zihao{-4}}\n"
                    "}\n"
                )
        num_cfg = ""
        if thesis_meta["chapter_numbering"]:
            sep = thesis_meta["number_sep"]
            num_cfg = (
                "\\numberwithin{figure}{section}\n"
                "\\numberwithin{table}{section}\n"
                "\\numberwithin{equation}{section}\n"
                f"\\renewcommand{{\\thefigure}}{{\\arabic{{section}}{sep}\\arabic{{figure}}}}\n"
                f"\\renewcommand{{\\thetable}}{{\\arabic{{section}}{sep}\\arabic{{table}}}}\n"
                f"\\renewcommand{{\\theequation}}{{\\arabic{{section}}{sep}\\arabic{{equation}}}}\n"
            )
        hyperref_cfg = (
            "\\hypersetup{hidelinks}\n"
            if thesis_meta["formal_thesis_mode"]
            else "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
        )
        preamble = (
            "\\documentclass[12pt,a4paper]{ctexart}\n"
            f"\\usepackage[top={m['top']}cm,bottom={m['bottom']}cm,left={m['left']}cm,right={m['right']}cm,headheight=14pt]{{geometry}}\n"
            "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            "\\input{yf-colors.tex}\n"
            "\\onehalfspacing\n"
            "\\pagestyle{fancy}\n"
            "\\fancyhf{}\n"
            f"\\fancyhead[{hdr_pos}]{{\\small\\color{{yfMuted}}{running_hdr}}}\n"
            "\\fancyfoot[C]{\\small\\thepage}\n"
            "\\renewcommand{\\headrulewidth}{0.4pt}\n"
            + hyperref_cfg
            + "\\captionsetup{font=small,labelfont=bf}\n"
            + ctex_cfg
            + num_cfg
        )
    elif tpl == "ieee":
        preamble = (
            "\\documentclass[conference]{IEEEtran}\n"
            + cjk_pkg
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
        )
    elif tpl == "acm":
        # 双栏会议排布，兼容 Tectonic 轻量发行版并原生支持中英混排
        preamble = (
            "\\documentclass[10pt,twocolumn,letterpaper]{article}\n"
            + cjk_pkg
            + "\\usepackage[top=1.9cm,bottom=2.2cm,left=1.7cm,right=1.7cm,columnsep=0.65cm]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
            + "\\captionsetup{font=footnotesize,labelfont=bf}\n"
        )
    elif tpl == "springer-nature":
        sn_journal = _esc_tex(spec.get("journal") or "Springer Nature")
        preamble = (
            "\\documentclass[10pt,a4paper]{article}\n"
            + cjk_pkg
            + "\\usepackage[top=2.4cm,bottom=2.4cm,left=2.4cm,right=2.4cm,headheight=14pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\AtBeginDocument{\\fontsize{10.5pt}{14pt}\\selectfont}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + f"\\fancyhead[L]{{\\footnotesize\\color{{yfMuted}}{sn_journal}}}\n"
            + f"\\fancyhead[R]{{\\footnotesize\\color{{yfMuted}}{short_title}}}\n"
            + "\\fancyfoot[C]{\\footnotesize\\color{yfMuted}\\thepage}\n"
            + "\\renewcommand{\\headrulewidth}{0.4pt}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
            + "\\captionsetup{font=small,labelfont=bf}\n"
        )
    elif tpl == "elsevier":
        els_cols = ",twocolumn" if int(spec.get("columns", 1)) == 2 else ""
        els_journal = _esc_tex(spec.get("journal") or "Elsevier")
        preamble = (
            f"\\documentclass[10pt,a4paper{els_cols}]{{article}}\n"
            + cjk_pkg
            + "\\usepackage[top=2.2cm,bottom=2.2cm,left=2.0cm,right=2.0cm,headheight=14pt,columnsep=0.65cm]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + f"\\fancyhead[L]{{\\footnotesize\\itshape\\color{{yfMuted}}{short_title}}}\n"
            + f"\\fancyhead[R]{{\\footnotesize\\color{{yfMuted}}{els_journal}}}\n"
            + f"\\fancyfoot[L]{{\\footnotesize\\itshape\\color{{yfMuted}}Preprint submitted to {els_journal}}}\n"
            + "\\fancyfoot[R]{\\footnotesize\\thepage}\n"
            + "\\renewcommand{\\headrulewidth}{0.4pt}\n"
            + "\\renewcommand{\\footrulewidth}{0.4pt}\n"
            + "\\fancypagestyle{elsevierfirst}{%\n"
            + "  \\fancyhf{}%\n"
            + "  \\renewcommand{\\headrulewidth}{0pt}%\n"
            + "  \\renewcommand{\\footrulewidth}{0.4pt}%\n"
            + f"  \\fancyfoot[L]{{\\footnotesize\\itshape\\color{{yfMuted}}Preprint submitted to {els_journal}}}%\n"
            + "  \\fancyfoot[R]{\\footnotesize\\thepage}%\n"
            + "}\n"
            + "\\fancypagestyle{plain}{%\n"
            + "  \\fancyhf{}%\n"
            + "  \\renewcommand{\\headrulewidth}{0pt}%\n"
            + "  \\renewcommand{\\footrulewidth}{0.4pt}%\n"
            + f"  \\fancyfoot[L]{{\\footnotesize\\itshape\\color{{yfMuted}}Preprint submitted to {els_journal}}}%\n"
            + "  \\fancyfoot[R]{\\footnotesize\\thepage}%\n"
            + "}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
            + "\\captionsetup{font=small,labelfont=bf}\n"
        )
    elif tpl == "neurips":
        venue_notice = _esc_tex(spec.get("venue_notice") or "Preprint. Under review.")
        preamble = (
            "\\documentclass[10pt,letterpaper]{article}\n"
            + cjk_pkg
            + "\\usepackage[letterpaper,textwidth=5.5in,textheight=9.0in,centering,headheight=14pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + "\\renewcommand{\\headrulewidth}{0pt}\n"
            + "\\renewcommand{\\footrulewidth}{0pt}\n"
            + f"\\fancyfoot[L]{{\\footnotesize\\color{{yfMuted}}{venue_notice}}}\n"
            + "\\fancyfoot[R]{\\footnotesize\\thepage}\n"
            + "\\fancypagestyle{plain}{%\n"
            + "  \\fancyhf{}%\n"
            + "  \\renewcommand{\\headrulewidth}{0pt}%\n"
            + "  \\renewcommand{\\footrulewidth}{0pt}%\n"
            + f"  \\fancyfoot[L]{{\\footnotesize\\color{{yfMuted}}{venue_notice}}}%\n"
            + "  \\fancyfoot[R]{\\footnotesize\\thepage}%\n"
            + "}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
            + "\\captionsetup{font=small,labelfont=bf}\n"
        )
    elif tpl == "acl":
        # ACL 风格：A4 双栏、25mm 页边距、6mm 栏间距，纯离线标准宏包
        acl_venue = _esc_tex(spec.get("venue") or f"ACL {raw_year}")
        acl_hdr = (
            "\\fancyhead[C]{\\footnotesize\\color{yfMuted}Anonymous ACL submission}\n"
            if is_anonymous
            else f"\\fancyhead[L]{{\\footnotesize\\color{{yfMuted}}{short_title}}}\n"
            + f"\\fancyhead[R]{{\\footnotesize\\color{{yfMuted}}{acl_venue}}}\n"
        )
        acl_hdr_rule = "0pt" if is_anonymous else "0.4pt"
        preamble = (
            "\\documentclass[11pt,twocolumn,a4paper]{article}\n"
            + cjk_pkg
            + "\\usepackage[a4paper,top=25mm,bottom=25mm,left=25mm,right=25mm,columnsep=6mm,headheight=14pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + acl_hdr
            + "\\fancyfoot[C]{\\footnotesize\\thepage}\n"
            + f"\\renewcommand{{\\headrulewidth}}{{{acl_hdr_rule}}}\n"
            + "\\renewcommand{\\footrulewidth}{0pt}\n"
            + "\\fancypagestyle{plain}{%\n"
            + "  \\fancyhf{}%\n"
            + (
                "  \\fancyhead[C]{\\footnotesize\\color{yfMuted}Anonymous ACL submission}%\n"
                if is_anonymous
                else ""
            )
            + "  \\fancyfoot[C]{\\footnotesize\\thepage}%\n"
            + "  \\renewcommand{\\headrulewidth}{0pt}%\n"
            + "  \\renewcommand{\\footrulewidth}{0pt}%\n"
            + "}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
            + "\\captionsetup{font=small,labelfont=bf}\n"
            + "\\setlength{\\parindent}{1em}\n"
        )
    elif tpl == "cvpr":
        # CVPR 风格：US Letter 双栏，精确版心与审稿 Paper ID 页眉，纯离线标准宏包
        cvpr_hdr_txt = f"CVPR {conf_year} Submission \\#{cvpr_paper_id}. CONFIDENTIAL REVIEW COPY."
        cvpr_hdr = (
            f"\\fancyhead[C]{{\\footnotesize\\color{{yfMuted}}{cvpr_hdr_txt}}}\n"
            if is_anonymous
            else f"\\fancyhead[L]{{\\footnotesize\\color{{yfMuted}}{short_title}}}\n"
            + f"\\fancyhead[R]{{\\footnotesize\\color{{yfMuted}}CVPR {conf_year}}}\n"
        )
        preamble = (
            "\\documentclass[10pt,twocolumn,letterpaper]{article}\n"
            + cjk_pkg
            + "\\usepackage[letterpaper,top=1in,bottom=1.125in,left=0.6875in,right=0.6875in,columnsep=0.3125in,headheight=14pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + cvpr_hdr
            + "\\fancyfoot[C]{\\footnotesize\\thepage}\n"
            + "\\renewcommand{\\headrulewidth}{0pt}\n"
            + "\\renewcommand{\\footrulewidth}{0pt}\n"
            + "\\fancypagestyle{plain}{%\n"
            + "  \\fancyhf{}%\n"
            + (
                f"  \\fancyhead[C]{{\\footnotesize\\color{{yfMuted}}{cvpr_hdr_txt}}}%\n"
                if is_anonymous
                else ""
            )
            + "  \\fancyfoot[C]{\\footnotesize\\thepage}%\n"
            + "  \\renewcommand{\\headrulewidth}{0pt}%\n"
            + "  \\renewcommand{\\footrulewidth}{0pt}%\n"
            + "}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
            + "\\captionsetup{font=footnotesize,labelfont=bf}\n"
        )
    elif tpl == "iclr":
        # ICLR 风格：US Letter 单栏 5.5in 版心，上下双横线标题与双态页眉，纯离线标准宏包
        iclr_hdr = (
            f"Under review as a conference paper at ICLR {conf_year}"
            if is_anonymous
            else f"Published as a conference paper at ICLR {conf_year}"
        )
        preamble = (
            "\\documentclass[10pt,letterpaper]{article}\n"
            + cjk_pkg
            + "\\usepackage[letterpaper,left=1.5in,right=1.5in,top=1in,bottom=1in,headheight=14pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + f"\\fancyhead[L]{{\\footnotesize\\color{{yfMuted}}{iclr_hdr}}}\n"
            + "\\fancyfoot[C]{\\footnotesize\\thepage}\n"
            + "\\renewcommand{\\headrulewidth}{0.4pt}\n"
            + "\\renewcommand{\\footrulewidth}{0pt}\n"
            + "\\fancypagestyle{plain}{%\n"
            + "  \\fancyhf{}%\n"
            + f"  \\fancyhead[L]{{\\footnotesize\\color{{yfMuted}}{iclr_hdr}}}%\n"
            + "  \\fancyfoot[C]{\\footnotesize\\thepage}%\n"
            + "  \\renewcommand{\\headrulewidth}{0.4pt}%\n"
            + "  \\renewcommand{\\footrulewidth}{0pt}%\n"
            + "}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
            + "\\captionsetup{font=small,labelfont=bf}\n"
        )
    elif tpl == "nsfc-proposal":
        nsfc_grant = _esc_tex(spec.get("grant_type") or "面上项目")
        raw_nsfc_code = str(spec.get("discipline_code") or "").strip()
        short_nsfc_code = re.sub(r"[（(].*?[）)]", "", raw_nsfc_code).strip() or raw_nsfc_code
        nsfc_code_hdr = _esc_tex(short_nsfc_code)
        nsfc_hdr_left = f"国家自然科学基金 · {nsfc_grant}（{nsfc_code_hdr}）" if nsfc_code_hdr else f"国家自然科学基金 · {nsfc_grant}"
        nsfc_hdr_right = _esc_tex(_smart_short_title(raw_title, max_len=18))
        preamble = (
            "\\documentclass[12pt,a4paper]{ctexart}\n"
            "\\usepackage[top=2.5cm,bottom=2.5cm,left=2.8cm,right=2.6cm,headheight=14pt]{geometry}\n"
            "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            "\\input{yf-colors.tex}\n"
            "\\linespread{1.35}\n"
            "\\definecolor{nsfcBlue}{HTML}{1F5B99}\n"
            "\\definecolor{nsfcTip}{HTML}{4A6B8A}\n"
            "\\definecolor{nsfcTint}{HTML}{F3F7FB}\n"
            "\\ctexset{\n"
            "  section = {name = {（,）}, number = \\chinese{section}, format = \\raggedright\\heiti\\zihao{4}\\color{nsfcBlue}, beforeskip=12pt, afterskip=6pt},\n"
            "  subsection = {name = {,.\\ }, number = \\arabic{subsection}, format = \\raggedright\\heiti\\zihao{-4}\\color{nsfcBlue}, beforeskip=8pt, afterskip=4pt},\n"
            "  subsubsection = {name = {(,)\\ }, number = \\arabic{subsubsection}, format = \\raggedright\\heiti\\zihao{-4}\\color{yfInk}, beforeskip=6pt, afterskip=3pt}\n"
            "}\n"
            "\\pagestyle{fancy}\n"
            "\\fancyhf{}\n"
            f"\\fancyhead[L]{{\\footnotesize\\color{{nsfcTip}}{nsfc_hdr_left}}}\n"
            f"\\fancyhead[R]{{\\footnotesize\\color{{nsfcTip}}{nsfc_hdr_right}}}\n"
            "\\fancyfoot[C]{\\footnotesize\\thepage}\n"
            "\\renewcommand{\\headrulewidth}{0.4pt}\n"
            "\\renewcommand{\\footrulewidth}{0pt}\n"
            "\\fancypagestyle{nsfcfirst}{%\n"
            "  \\fancyhf{}%\n"
            "  \\renewcommand{\\headrulewidth}{0pt}%\n"
            "  \\renewcommand{\\footrulewidth}{0pt}%\n"
            "  \\fancyfoot[C]{\\footnotesize\\thepage}%\n"
            "}\n"
            "\\hypersetup{colorlinks=true,linkcolor=nsfcBlue,citecolor=nsfcBlue,urlcolor=nsfcBlue}\n"
            "\\captionsetup{font=small,labelfont=bf}\n"
            "\\newcommand{\\nsfcguide}[1]{%\n"
            "  \\par\\vspace{2pt}\\noindent\n"
            "  {\\color{nsfcBlue}\\vrule width 2.2pt}%\n"
            "  \\colorbox{nsfcTint}{%\n"
            "    \\parbox{\\dimexpr\\linewidth-2.2pt-2\\fboxsep\\relax}{%\n"
            "      {\\kaishu\\small\\color{nsfcTip}#1}%\n"
            "    }%\n"
            "  }\\par\\vspace{6pt}%\n"
            "}\n"
        )
    elif tpl == "academic-cv":
        cv_updated = _esc_tex(spec.get("updated") or spec.get("date") or "")
        cv_foot_l = f"\\fancyfoot[L]{{\\footnotesize\\color{{yfMuted}}{cv_updated}}}\n" if cv_updated else ""
        preamble = (
            "\\documentclass[10pt,a4paper]{article}\n"
            + cjk_pkg
            + "\\usepackage[top=1.55cm,bottom=1.65cm,left=1.75cm,right=1.75cm,headheight=12pt]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\setlength{\\parindent}{0pt}\n"
            + "\\setlength{\\parskip}{2pt}\n"
            + "\\pagestyle{fancy}\n"
            + "\\fancyhf{}\n"
            + "\\renewcommand{\\headrulewidth}{0pt}\n"
            + "\\renewcommand{\\footrulewidth}{0pt}\n"
            + cv_foot_l
            + "\\fancyfoot[C]{\\footnotesize\\color{yfMuted}Page \\thepage}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccentDark,citecolor=yfAccentDark,urlcolor=yfAccentDark}\n"
            + "\\captionsetup{font=small,labelfont=bf}\n"
            + "\\newcommand{\\cvsection}[1]{%\n"
            + "  \\par\\vspace{6pt}{\\large\\bfseries\\color{yfAccentDark}#1}\\par\\vspace{1.5pt}{\\color{yfAccent}\\hrule height 0.75pt}\\vspace{5pt}%\n"
            + "}\n"
        )
    elif tpl == "rebuttal":
        reb_ms_id = _esc_tex(spec.get("manuscript_id") or "")
        reb_journal = _esc_tex(spec.get("journal") or "")
        reb_hdr_l = " · ".join(x for x in (reb_journal, reb_ms_id) if x) or "Response to Reviewers"
        reb_hdr_r = _esc_tex(_smart_short_title(str(spec.get("title") or "Point-by-Point Response"), max_len=40))
        preamble = _build_rebuttal_preamble_tex(spec, cjk_pkg=cjk_pkg, reb_hdr_l=reb_hdr_l, reb_hdr_r=reb_hdr_r)
    elif tpl == "academic-beamer":
        beamer_cjk = (
            "\\usepackage{xeCJK}\n"
            "\\IfFontExistsTF{Microsoft YaHei}{\\setCJKsansfont{Microsoft YaHei}\\setCJKmainfont{Microsoft YaHei}}{%\n"
            "  \\IfFontExistsTF{SimHei}{\\setCJKsansfont{SimHei}\\setCJKmainfont{SimHei}}{%\n"
            "    \\IfFontExistsTF{Noto Sans CJK SC}{\\setCJKsansfont{Noto Sans CJK SC}\\setCJKmainfont{Noto Sans CJK SC}}{}%\n"
            "  }%\n"
            "}\n"
            if has_cjk
            else ""
        )
        beamer_short = _esc_tex(_smart_short_title(str(spec.get("title") or "Academic Presentation"), max_len=46))
        preamble = (
            "\\documentclass[aspectratio=169,11pt]{beamer}\n"
            + beamer_cjk
            + "\\usepackage{amsmath,amssymb,booktabs,tikz}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\setbeamertemplate{navigation symbols}{}\n"
            + "\\setbeamercolor{normal text}{fg=yfInk,bg=white}\n"
            + "\\setbeamercolor{structure}{fg=yfAccentDark}\n"
            + "\\setbeamercolor{frametitle}{fg=yfInk,bg=white}\n"
            + "\\setbeamercolor{framesubtitle}{fg=yfMuted}\n"
            + "\\setbeamercolor{item}{fg=yfAccent}\n"
            + "\\setbeamercolor{block title}{fg=yfAccentDark,bg=yfBg}\n"
            + "\\setbeamercolor{block body}{fg=yfInk,bg=yfBg}\n"
            + "\\setbeamertemplate{itemize item}{\\color{yfAccent}\\scriptsize$\\blacktriangleright$}\n"
            + "\\setbeamertemplate{frametitle}{%\n"
            + "  \\nointerlineskip%\n"
            + "  \\begin{beamercolorbox}[wd=\\paperwidth,ht=1.05cm,dp=0.22cm,leftskip=0.7cm,rightskip=0.7cm]{frametitle}%\n"
            + "    {\\large\\bfseries\\color{yfInk}\\insertframetitle}%\n"
            + "    \\ifx\\insertframesubtitle\\@empty\\else\\par\\vspace{1pt}{\\scriptsize\\color{yfMuted}\\insertframesubtitle}\\fi%\n"
            + "  \\end{beamercolorbox}%\n"
            + "  \\nointerlineskip%\n"
            + "  \\begin{tikzpicture}[remember picture,overlay]\n"
            + "    \\pgfmathsetmacro{\\yfprog}{min(1,max(0.05,\\insertframenumber/max(1,\\inserttotalframenumber)))}\n"
            + "    \\fill[yfBorder] (0,0) rectangle (\\paperwidth,1.6pt);\n"
            + "    \\fill[yfAccent] (0,0) rectangle (\\yfprog*\\paperwidth,1.6pt);\n"
            + "  \\end{tikzpicture}%\n"
            + "  \\vspace{4pt}%\n"
            + "}\n"
            + "\\setbeamertemplate{footline}{%\n"
            + "  \\leavevmode%\n"
            + "  \\hbox{%\n"
            + "    \\begin{beamercolorbox}[wd=0.78\\paperwidth,ht=0.55cm,dp=0.22cm,leftskip=0.7cm]{normal text}%\n"
            + f"      {{\\scriptsize\\color{{yfMuted}}{beamer_short}}}%\n"
            + "    \\end{beamercolorbox}%\n"
            + "    \\begin{beamercolorbox}[wd=0.22\\paperwidth,ht=0.55cm,dp=0.22cm,rightskip=0.7cm]{normal text}%\n"
            + "      \\hfill{\\scriptsize\\bfseries\\color{yfAccentDark}\\insertframenumber\\,/\\,\\inserttotalframenumber}%\n"
            + "    \\end{beamercolorbox}%\n"
            + "  }%\n"
            + "}\n"
            + "\\newcommand{\\yfbeamercallout}[2]{%\n"
            + "  \\par\\vspace{4pt}\\noindent\n"
            + "  {\\color{yfAccent}\\vrule width 2.6pt}%\n"
            + "  \\colorbox{yfBg}{%\n"
            + "    \\parbox{\\dimexpr\\linewidth-2.6pt-2\\fboxsep\\relax}{%\n"
            + "      {\\footnotesize\\bfseries\\color{yfAccentDark}#1}\\par\\vspace{2pt}%\n"
            + "      {\\small\\color{yfInk}#2}%\n"
            + "    }%\n"
            + "  }\\par\\vspace{4pt}%\n"
            + "}\n"
        )
    else:  # arxiv
        preamble = (
            "\\documentclass[11pt,a4paper]{article}\n"
            + cjk_pkg
            + "\\usepackage[margin=2.54cm]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
        )
    if subcap_pkg and tpl != "academic-beamer":
        preamble += subcap_pkg
    if tpl not in ("academic-beamer", "academic-cv"):
        # 统一增加显示公式上下呼吸留白，提升学术阅读舒适度
        preamble += (
            "\\AtBeginDocument{%\n"
            "  \\setlength{\\abovedisplayskip}{9pt plus 2pt minus 2pt}%\n"
            "  \\setlength{\\belowdisplayskip}{9pt plus 2pt minus 2pt}%\n"
            "  \\setlength{\\abovedisplayshortskip}{5pt plus 2pt}%\n"
            "  \\setlength{\\belowdisplayshortskip}{7pt plus 2pt minus 2pt}%\n"
            "}\n"
        )
    if listings_block:
        preamble += listings_block
        if tpl.startswith("cn-") or has_cjk:
            preamble += "\\renewcommand{\\lstlistingname}{代码}\n"
        if thesis_meta and thesis_meta.get("chapter_numbering"):
            sep = thesis_meta["number_sep"]
            preamble += (
                "\\AtBeginDocument{%\n"
                "  \\numberwithin{lstlisting}{section}%\n"
                f"  \\renewcommand{{\\thelstlisting}}{{\\arabic{{section}}{sep}\\arabic{{lstlisting}}}}%\n"
                "}\n"
            )
    if has_callout and tpl != "academic-beamer":
        if thesis_meta and thesis_meta.get("chapter_numbering"):
            sep = thesis_meta["number_sep"]
            callout_counters = (
                "\\newcounter{yfthm}[section]\n"
                "\\newcounter{yflem}[section]\n"
                "\\newcounter{yfalg}[section]\n"
                "\\newcounter{yfnote}[section]\n"
                f"\\renewcommand{{\\theyfthm}}{{\\arabic{{section}}{sep}\\arabic{{yfthm}}}}\n"
                f"\\renewcommand{{\\theyflem}}{{\\arabic{{section}}{sep}\\arabic{{yflem}}}}\n"
                f"\\renewcommand{{\\theyfalg}}{{\\arabic{{section}}{sep}\\arabic{{yfalg}}}}\n"
                f"\\renewcommand{{\\theyfnote}}{{\\arabic{{section}}{sep}\\arabic{{yfnote}}}}\n"
            )
        else:
            callout_counters = (
                "\\newcounter{yfthm}\n"
                "\\newcounter{yflem}\n"
                "\\newcounter{yfalg}\n"
                "\\newcounter{yfnote}\n"
            )
        preamble += (
            callout_counters
            + "\\newcommand{\\yfcallout}[2]{%\n"
            "  \\par\\medskip\\noindent\n"
            "  \\colorbox{yfAccentSoft}{%\n"
            "    \\parbox{\\dimexpr\\linewidth-2\\fboxsep\\relax}{%\n"
            "      {\\bfseries\\color{yfAccent}#1}\\par\\smallskip\n"
            "      #2%\n"
            "    }%\n"
            "  }\\par\\medskip\n"
            "}\n"
            "\\newcommand{\\yfalgorithm}[2]{%\n"
            "  \\par\\medskip\\noindent\n"
            "  \\begin{minipage}{\\linewidth}\n"
            "    \\hrule height 1.1pt\\vspace{3pt}\n"
            "    {\\bfseries\\color{yfAccent}#1}\\par\\vspace{3pt}\n"
            "    \\hrule height 0.5pt\\vspace{4pt}\n"
            "    #2\\par\\vspace{4pt}\n"
            "    \\hrule height 1.1pt\n"
            "  \\end{minipage}\\par\\medskip\n"
            "}\n"
        )

    sections_tex: list[str] = []
    fig_idx = 0
    tbl_idx = 0
    chapter_idx = 0
    import inspect
    from table_builder import export_academic_table

    _table_supports_header_groups = "header_groups" in inspect.signature(export_academic_table).parameters
    _callout_meta = {
        "theorem": ("yfthm", "定理"),
        "lemma": ("yflem", "引理"),
        "algorithm": ("yfalg", "算法"),
        "note": ("yfnote", "说明"),
    }

    def _emit_paragraph(para: Any) -> None:
        sections_tex.append(_inline(para) + "\n")

    def _emit_bullets(items_list: list[Any]) -> None:
        if not items_list:
            return
        items = "\n".join(f"  \\item {_inline(b)}" for b in items_list)
        sections_tex.append(f"\\begin{{itemize}}\n{items}\n\\end{{itemize}}\n")

    def _emit_ordered_bullets(items_list: list[Any]) -> None:
        if not items_list:
            return
        oitems = "\n".join(f"  \\item {_inline(ob)}" for ob in items_list)
        sections_tex.append(f"\\begin{{enumerate}}\n{oitems}\n\\end{{enumerate}}\n")

    def _emit_callout(co: Any) -> None:
        if not isinstance(co, dict):
            return
        ckind = str(co.get("kind", "note")).strip().lower()
        ctr_name, cn_name = _callout_meta.get(ckind, ("yfnote", "说明"))
        ctitle_raw = str(co.get("title") or "").strip()
        head_tex = f"{cn_name}~\\the{ctr_name}" + (f"（{_esc_tex(ctitle_raw)}）" if ctitle_raw else "")
        co_lbl = str(co.get("label") or "").strip()
        lbl_tex = f"\\label{{{co_lbl}}}" if co_lbl else ""
        body_lines = [ln for ln in str(co.get("body") or "").splitlines() if ln.strip()]
        body_tex = " \\par ".join(_inline(ln) for ln in body_lines)
        macro = "\\yfalgorithm" if ckind == "algorithm" else "\\yfcallout"
        sections_tex.append(f"\\phantomsection\\refstepcounter{{{ctr_name}}}{lbl_tex}\n{macro}{{{head_tex}}}{{{body_tex}}}\n")

    def _emit_code_block(cb: Any) -> None:
        code_raw = cb.get("code", "") if isinstance(cb, dict) else str(cb)
        lang_raw = (cb.get("lang") or cb.get("language") or "") if isinstance(cb, dict) else ""
        mapped_lang = _LISTINGS_LANG_MAP.get(str(lang_raw).strip().lower(), "")
        cb_cap = _esc_tex(cb.get("caption", "")) if isinstance(cb, dict) and cb.get("caption") else ""
        cb_lbl = str(cb.get("label", "")).strip() if isinstance(cb, dict) and cb.get("label") else ""
        opts = ["style=yfcode"]
        if mapped_lang:
            opts.append(f"language={mapped_lang}")
        if cb_cap:
            opts.append(f"caption={{{cb_cap}}}")
        if cb_lbl:
            opts.append(f"label={{{cb_lbl}}}")
        code_body = str(code_raw).rstrip("\r\n")
        sections_tex.append(
            f"\\begin{{lstlisting}}[{','.join(opts)}]\n"
            f"{code_body}\n"
            "\\end{lstlisting}\n"
        )

    def _emit_equation(eq: Any) -> None:
        if isinstance(eq, dict):
            raw_env = str(eq.get("env") or "equation").strip().lower()
            numbered = bool(eq.get("numbered", True))
            lbl = str(eq.get("label") or "").strip()
            lines_raw = eq.get("lines")
            if isinstance(lines_raw, list) and lines_raw:
                expr = " \\\\\n  ".join(str(ln).strip() for ln in lines_raw if str(ln).strip())
            else:
                expr = str(eq.get("expr") or eq.get("tex") or eq.get("latex") or "").strip()
            where_raw = eq.get("where") if eq.get("where") is not None else eq.get("legend")
        else:
            raw_env = "equation"
            numbered = True
            lbl = ""
            expr = str(eq).strip()
            where_raw = None

        env_map = {
            "equation": "equation",
            "align": "align",
            "aligned": "aligned",
            "gather": "gather",
            "cases": "cases",
        }
        env_key = env_map.get(raw_env, "equation")
        lbl_tex = f"\n  \\label{{{lbl}}}" if (lbl and numbered) else ""
        is_twocol_eq = tpl in ("ieee", "acm", "acl", "cvpr") or (
            tpl == "elsevier" and int(spec.get("columns", 1)) == 2
        )

        if env_key in ("align", "gather"):
            outer_env = env_key if numbered else f"{env_key}*"
            sections_tex.append(
                f"\\begin{{{outer_env}}}\n  {expr}{lbl_tex}\n\\end{{{outer_env}}}\n"
            )
        elif env_key == "cases":
            outer_env = "equation" if numbered else "equation*"
            inner_expr = expr if "\\begin{cases}" in expr else f"\\begin{{cases}}\n  {expr}\n\\end{{cases}}"
            sections_tex.append(
                f"\\begin{{{outer_env}}}\n  {inner_expr}{lbl_tex}\n\\end{{{outer_env}}}\n"
            )
        elif env_key == "aligned":
            outer_env = "equation" if numbered else "equation*"
            inner_expr = expr if "\\begin{aligned}" in expr else f"\\begin{{aligned}}\n  {expr}\n\\end{{aligned}}"
            sections_tex.append(
                f"\\begin{{{outer_env}}}\n  {inner_expr}{lbl_tex}\n\\end{{{outer_env}}}\n"
            )
        else:
            outer_env = "equation" if numbered else "equation*"
            if is_twocol_eq and expr and "\\begin{" not in expr:
                # 双栏模板单行公式自适应宽度守卫，避免公式溢出栏界或与右侧编号撞车
                body_tex = (
                    f"\\sbox0{{$\\displaystyle {expr}$}}"
                    "\\ifdim\\wd0>0.82\\linewidth\\resizebox{0.82\\linewidth}{!}{\\usebox0}\\else\\usebox0\\fi"
                )
            else:
                body_tex = expr
            sections_tex.append(
                f"\\begin{{{outer_env}}}\n  {body_tex}{lbl_tex}\n\\end{{{outer_env}}}\n"
            )

        # 面向人眼阅读的变量释义块（兼容 where 与 legend 别名）
        if where_raw:
            is_cn_tpl = tpl.startswith("cn-") or tpl == "nsfc-proposal" or has_cjk
            if isinstance(where_raw, list):
                items_clean = [str(w).strip() for w in where_raw if str(w).strip()]
                sep = "；" if is_cn_tpl else "; "
                where_rendered = sep.join(_inline(w) for w in items_clean)
            else:
                where_text = str(where_raw).strip()
                where_rendered = _inline(where_text) if where_text else ""
            if where_rendered:
                prefix = "其中，" if is_cn_tpl else "where "
                sections_tex.append(
                    f"\\par\\vspace{{0.35\\baselineskip}}\\noindent {prefix}{where_rendered}\n"
                )

    def _emit_table(tbl: Any) -> None:
        nonlocal tbl_idx
        tbl_idx += 1
        raw_note = str(tbl.get("note", "") or "").strip()
        clean_note = re.sub(r"^(?:注[：:]|Note\s*:)\s*", "", raw_note, flags=re.IGNORECASE)
        tbl_kwargs: dict[str, Any] = {
            "caption": tbl.get("caption") or f"表 {tbl_idx}",
            "label": tbl.get("label") or f"tab:t{tbl_idx}",
            "note": clean_note,
            "fmt": "latex",
        }
        if _table_supports_header_groups and tbl.get("header_groups"):
            tbl_kwargs["header_groups"] = tbl["header_groups"]
        raw_tbl_tex = export_academic_table(
            tbl.get("headers") or tbl.get("columns") or [],
            tbl.get("rows", []),
            **tbl_kwargs,
        )
        is_twocol = tpl in ("ieee", "acm", "acl", "cvpr") or (
            tpl == "elsevier" and int(spec.get("columns", 1)) == 2
        )
        if is_twocol and bool(tbl.get("span_columns")):
            raw_tbl_tex = raw_tbl_tex.replace(r"\begin{table}[htbp]", r"\begin{table*}[t]", 1)
            raw_tbl_tex = raw_tbl_tex.replace(r"\end{table}", r"\end{table*}", 1)
        # 自适应栏宽防溢出：仅当表格自然宽度超过 \linewidth 时等比缩放至当前栏宽/版心宽
        if is_twocol and r"\begin{tabular}" in raw_tbl_tex and r"\end{tabular}" in raw_tbl_tex:
            raw_tbl_tex = raw_tbl_tex.replace(
                r"  \begin{tabular}",
                "  \\sbox0{\\begin{tabular}",
                1,
            ).replace(
                r"  \end{tabular}",
                "  \\end{tabular}}%\n  \\ifdim\\wd0>\\linewidth\\resizebox{\\linewidth}{!}{\\usebox0}\\else\\usebox0\\fi",
                1,
            )
        sections_tex.append(raw_tbl_tex)

    def _emit_figure(fig: Any) -> None:
        nonlocal fig_idx
        if not isinstance(fig, dict):
            return
        subfigs = fig.get("subfigures") or []
        if subfigs:
            valid_subfigs = [
                sf for sf in subfigs
                if isinstance(sf, dict) and (sf.get("latex_path") or sf.get("path"))
            ]
            if not valid_subfigs:
                return
            fig_idx += 1
            cap = _esc_tex(fig.get("caption") or f"图 {fig_idx}")
            lbl = fig.get("label") or f"fig:f{fig_idx}"
            n_sf = len(valid_subfigs)
            default_sf_w = f"{min(0.48, round(0.92 / max(1, n_sf), 2)):.2f}\\linewidth"
            sf_blocks: list[str] = []
            for s_idx, sf in enumerate(valid_subfigs, start=1):
                sf_path = str(sf.get("latex_path") or sf.get("path")).replace("\\", "/")
                sf_cap = _esc_tex(sf.get("caption") or f"({chr(ord('a') + s_idx - 1)})")
                sf_lbl = sf.get("label") or f"{lbl}_{chr(ord('a') + s_idx - 1)}"
                sf_w = sf.get("width_tex") or default_sf_w
                sf_blocks.append(
                    f"  \\begin{{subfigure}}[b]{{{sf_w}}}\n"
                    "    \\centering\n"
                    f"    \\includegraphics[width=\\linewidth]{{{sf_path}}}\n"
                    f"    \\caption{{{sf_cap}}}\n"
                    f"    \\label{{{sf_lbl}}}\n"
                    "  \\end{subfigure}"
                )
            joined_sf = "\n  \\hfill\n".join(sf_blocks)
            sections_tex.append(
                "\\begin{figure}[htbp]\n"
                "  \\centering\n"
                f"{joined_sf}\n"
                f"  \\caption{{{cap}}}\n"
                f"  \\label{{{lbl}}}\n"
                "\\end{figure}\n"
            )
        else:
            raw_fig_path = fig.get("latex_path") or fig.get("path")
            if not raw_fig_path:
                return
            fig_idx += 1
            cap = _esc_tex(fig.get("caption") or f"图 {fig_idx}")
            lbl = fig.get("label") or f"fig:f{fig_idx}"
            fig_path = str(raw_fig_path).replace("\\", "/")
            width = fig.get("width_tex", r"0.86\linewidth")
            sections_tex.append(
                "\\begin{figure}[htbp]\n"
                "  \\centering\n"
                f"  \\includegraphics[width={width}]{{{fig_path}}}\n"
                f"  \\caption{{{cap}}}\n"
                f"  \\label{{{lbl}}}\n"
                "\\end{figure}\n"
            )

    def _emit_sec(sec: dict[str, Any], level: int = 1) -> None:
        nonlocal chapter_idx
        cmd = {1: "section", 2: "subsection", 3: "subsubsection"}.get(level, "paragraph")
        if level == 1:
            chapter_idx += 1
        if sec.get("heading") or sec.get("title"):
            raw_heading = str(sec.get("heading") or sec.get("title"))
            orig_heading = raw_heading
            if level == 1 and thesis_meta and thesis_meta["formal_thesis_mode"]:
                raw_heading = strip_chapter_prefix(raw_heading)
                if chapter_idx > 1:
                    sections_tex.append("\\clearpage\n")
            elif tpl == "nsfc-proposal" and level == 1:
                cleaned_nsfc = re.sub(r"^(?:（[一二三四五六七八九十]+）|\([一二三四五六七八九十]+\))\s*", "", raw_heading).strip()
                if cleaned_nsfc:
                    raw_heading = cleaned_nsfc
            elif level in (2, 3):
                cleaned_h = re.sub(r"^\d+(?:\.\d+)+\s*", "", raw_heading).strip()
                if tpl == "nsfc-proposal" and cleaned_h == raw_heading:
                    cleaned_h = re.sub(r"^(?:\d+\.\s*|\(\d+\)\s*|（\d+）\s*)", "", raw_heading).strip()
                if cleaned_h:
                    raw_heading = cleaned_h
            if tpl == "academic-cv" and level == 1:
                sections_tex.append(f"\\cvsection{{{_esc_tex(raw_heading)}}}\n")
            else:
                sections_tex.append(f"\\{cmd}{{{_esc_tex(raw_heading)}}}\n")
            if tpl == "nsfc-proposal":
                raw_guide = sec.get("guide_prompt")
                if not raw_guide and isinstance(spec.get("guide_prompts"), dict):
                    raw_guide = spec["guide_prompts"].get(orig_heading) or spec["guide_prompts"].get(raw_heading)
                if raw_guide and str(raw_guide).strip():
                    guide_lines = [ln.strip() for ln in str(raw_guide).splitlines() if ln.strip()]
                    guide_tex = " \\par ".join(_inline(ln) for ln in guide_lines)
                    sections_tex.append(f"\\nsfcguide{{{guide_tex}}}\n")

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
            for para in sec.get("paragraphs", []):
                _emit_paragraph(para)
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
            _emit_sec(sub, level + 1)

    for sec in spec.get("sections", []):
        _emit_sec(sec, level=1)

    body_tex_joined = "\n".join(sections_tex)
    has_explicit_cite = bool(re.search(r"\\cite[a-zA-Z*]*\{", "\n".join([abstract, abstract_en, body_tex_joined])))
    cite_block = ""
    if tpl in ("springer-nature", "elsevier", "neurips", "acl", "cvpr", "iclr"):
        import gbt7714

        intl_entries: list[Any] = list(spec.get("references") or [])
        if not intl_entries and isinstance(spec.get("bibtex"), str) and spec["bibtex"].strip():
            intl_entries = gbt7714.parse_bibtex_entries(spec["bibtex"])
        if intl_entries:
            resolved_intl_style = _intl_bib.resolve_bib_style(tpl, spec)
            if resolved_intl_style != "gbt7714" and (intl_bib_style_override or not explicit_gbt):
                cite_block = _intl_bib.render_intl_thebibliography(intl_entries, style=resolved_intl_style)
                intl_bib = None
            else:
                intl_bib = bib_info if (use_gbt_bib and bib_info is not None) else gbt7714.format_bibliography(intl_entries, style="numeric")
            if intl_bib and intl_bib.get("items"):
                bib_lines = [
                    "{\\raggedright\\sloppy\\emergencystretch=3em",
                    "\\begin{thebibliography}{99}",
                ]
                for it in intl_bib["items"]:
                    raw_k = str(it.get("key") or f"ref{it['index']}")
                    safe_k = re.sub(r"[\s{}\\%#$&_^~]+", "_", raw_k).strip("_") or f"ref{it['index']}"
                    bib_lines.append(f"  \\bibitem{{{safe_k}}} {gbt7714._format_latex_bib_text(it['text'])}")
                bib_lines.append("\\end{thebibliography}}")
                cite_block = "\n".join(bib_lines) + "\n"
    elif tpl in ("ieee", "acm", "arxiv") and intl_bib_style_override and not use_gbt_bib:
        import gbt7714

        intl_entries = list(spec.get("references") or [])
        if not intl_entries and isinstance(spec.get("bibtex"), str) and spec["bibtex"].strip():
            intl_entries = gbt7714.parse_bibtex_entries(spec["bibtex"])
        if intl_entries:
            cite_block = _intl_bib.render_intl_thebibliography(intl_entries, style=intl_bib_style_override)
    elif use_gbt_bib and bib_info is not None and bib_info.get("items"):
        import gbt7714

        cite_block = gbt7714.format_latex_bibliography(bib_info, page_break=(tpl != "nsfc-proposal"))
    elif bib_keys:
        bib_style = "IEEEtran" if tpl == "ieee" else "plain"
        nocite_line = "" if has_explicit_cite else "\\nocite{*}\n"
        cite_block = f"{nocite_line}\\bibliographystyle{{{bib_style}}}\n\\bibliography{{references}}\n"

    doc_lines: list[str] = [preamble]
    if is_thesis and thesis_meta is not None:
        thesis_authors = "、".join(_esc_tex(a) for a in authors_list) if authors_list else "Author"
        if thesis_meta["formal_thesis_mode"]:
            cls_code = _esc_tex(thesis_meta.get("classification") or "")
            udc_code = _esc_tex(thesis_meta.get("udc") or "")
            top_meta_line = ""
            if cls_code or udc_code:
                left_m = f"分类号：{cls_code}" if cls_code else ""
                right_m = f"UDC：{udc_code}" if udc_code else ""
                top_meta_line = f"  {{\\small {left_m}\\hfill {right_m} \\par}}\\vspace{{1.2cm}}"
            univ_tex = _esc_tex(thesis_meta.get("university") or "")
            deg_tex = _esc_tex(thesis_meta.get("degree") or "硕士学位论文")
            title_en_tex = _esc_tex(thesis_meta.get("title_en") or "")
            info_rows: list[tuple[str, str]] = [("作\\quad\\quad 者", thesis_authors)]
            if thesis_meta.get("student_id"):
                info_rows.append(("学\\quad\\quad 号", _esc_tex(thesis_meta["student_id"])))
            school_val = thesis_meta.get("school") or thesis_meta.get("department")
            if school_val:
                info_rows.append(("院\\quad\\quad 系", _esc_tex(school_val)))
            elif affil:
                info_rows.append(("单\\quad\\quad 位", affil))
            if thesis_meta.get("major"):
                info_rows.append(("专\\quad\\quad 业", _esc_tex(thesis_meta["major"])))
            if thesis_meta.get("advisor"):
                info_rows.append(("指导教师", _esc_tex(thesis_meta["advisor"])))
            if thesis_meta.get("co_advisor"):
                info_rows.append(("合作导师", _esc_tex(thesis_meta["co_advisor"])))
            info_rows.append(("完成日期", date_str))
            table_rows = " \\\\[0.5em]\n".join(
                f"    \\textbf{{{lbl}：}} & \\underline{{\\makebox[6.8cm][c]{{{val}}}}}"
                for lbl, val in info_rows
            )
            title_plain_len = len(str(spec.get("title") or "").strip())
            if title_plain_len <= 14:
                cover_title_size = "\\Huge"
            elif title_plain_len <= 20:
                cover_title_size = "\\fontsize{20pt}{28pt}\\selectfont"
            else:
                cover_title_size = "\\LARGE"
            doc_lines.extend([
                "\\begin{document}",
                "\\begin{titlepage}",
                top_meta_line,
                "  \\centering",
                "  \\vspace*{1.0cm}" if not top_meta_line else "",
                f"  {{\\LARGE\\heiti\\bfseries\\color{{yfAccent}} {univ_tex} \\par}}" if univ_tex else "",
                f"  \\vspace{{0.4cm}}{{\\Large\\heiti {deg_tex} \\par}}",
                "  \\vspace{1.8cm}",
                f"  {{{cover_title_size}\\heiti\\bfseries\\color{{yfInk}} {title} \\par}}",
                f"  \\vspace{{0.5cm}}{{\\large\\bfseries\\color{{yfMuted}} {title_en_tex} \\par}}" if title_en_tex else "",
                f"  \\vspace{{0.4cm}}{{\\large\\color{{yfMuted}} {subtitle} \\par}}" if subtitle else "",
                "  \\vspace{2.2cm}",
                "  \\begin{tabular}{r@{\\hspace{0.4em}}l}",
                table_rows,
                "  \\end{tabular}",
                "  \\vfill",
                "\\end{titlepage}",
                "\\pagenumbering{Roman}",
            ])
            if thesis_meta["declaration_enabled"]:
                decl_orig = thesis_meta.get("declaration_text") or DEFAULT_DECLARATION_ORIGINALITY
                doc_lines.extend([
                    "\\section*{独创性声明}",
                    _esc_tex(decl_orig),
                    "\\par\\vspace{1.2cm}\\noindent 作者签名：\\underline{\\makebox[4cm]{}} \\hfill 日期：\\underline{\\makebox[3.5cm]{}}\\par\\vspace{1.6cm}",
                    "\\section*{学位论文版权使用授权书}",
                    _esc_tex(DEFAULT_DECLARATION_COPYRIGHT),
                    "\\par\\vspace{1.2cm}\\noindent 作者签名：\\underline{\\makebox[4cm]{}} \\hfill 导师签名：\\underline{\\makebox[4cm]{}}\\par",
                    "\\vspace{0.8cm}\\noindent 日期：\\underline{\\makebox[3.2cm][c]{}} 年 \\underline{\\makebox[1.4cm][c]{}} 月 \\underline{\\makebox[1.4cm][c]{}} 日\\par\\clearpage",
                ])
        else:
            doc_lines.extend([
                "\\begin{document}",
                "\\begin{titlepage}",
                "  \\centering",
                "  \\vspace*{2.6cm}",
                f"  {{\\Huge\\bfseries\\color{{yfInk}} {title} \\par}}",
                f"  \\vspace{{0.6cm}}{{\\Large\\color{{yfMuted}} {subtitle} \\par}}" if subtitle else "",
                "  \\vspace{2.4cm}",
                f"  {{\\large 作者：{thesis_authors} \\par}}",
                f"  \\vspace{{0.4cm}}{{\\large 单位：{affil} \\par}}" if affil else "",
                f"  \\vspace{{0.4cm}}{{\\large 日期：{date_str} \\par}}",
                "  \\vfill",
                "\\end{titlepage}",
                "\\pagenumbering{Roman}",
            ])
        if abstract:
            doc_lines.extend([
                "\\section*{摘\\quad 要}",
                abstract,
                f"\\par\\medskip\\noindent\\textbf{{关键词：}}{keywords}\\par" if keywords else "",
                "\\clearpage",
            ])
        if abstract_en:
            abs_en_title = "\\section*{\\bfseries\\Large Abstract}" if thesis_meta["formal_thesis_mode"] else "\\section*{Abstract}"
            doc_lines.extend([
                abs_en_title,
                abstract_en,
                f"\\par\\medskip\\noindent\\textbf{{Keywords: }}{keywords_en}\\par" if keywords_en else "",
                "\\clearpage",
            ])
        doc_lines.extend([
            "\\tableofcontents",
            "\\clearpage",
            "\\pagenumbering{arabic}",
        ])
    elif tpl == "springer-nature":
        sn_type = _esc_tex(spec.get("article_type") or "Article")
        sn_journal = _esc_tex(spec.get("journal") or "Springer Nature")
        sn_authors = ", ".join(_esc_tex(a) for a in authors_list) if authors_list else "Author"
        sn_kw = keywords_en or (", ".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) and not has_cjk else keywords)
        sn_abs = abstract or abstract_en
        doc_lines.extend([
            "\\begin{document}",
            "\\thispagestyle{plain}",
            f"{{\\noindent\\small\\bfseries\\color{{yfAccent}}{sn_type}\\hfill\\normalfont\\color{{yfMuted}}{sn_journal}\\par}}",
            "\\vspace{3pt}{\\color{yfAccent}\\hrule height 1.2pt}\\vspace{10pt}",
            f"{{\\raggedright\\fontsize{{18pt}}{{23pt}}\\selectfont\\bfseries\\color{{yfInk}} {title}\\par}}",
            f"\\vspace{{4pt}}{{\\raggedright\\large\\color{{yfMuted}} {subtitle}\\par}}" if subtitle else "",
            f"\\vspace{{8pt}}{{\\raggedright\\normalsize\\color{{yfInk}} {sn_authors}\\par}}",
            f"\\vspace{{3pt}}{{\\raggedright\\small\\color{{yfMuted}} {affil}\\par}}" if affil else "",
            f"\\vspace{{2pt}}{{\\raggedright\\footnotesize\\color{{yfMuted}} {date_str}\\par}}",
        ])
        if sn_abs or sn_kw:
            abs_inner: list[str] = ["{\\bfseries\\color{yfAccentDark}Abstract}\\par\\smallskip"]
            if sn_abs:
                abs_inner.append(sn_abs)
            if sn_kw:
                abs_inner.append(f"\\par\\smallskip\\noindent{{\\small\\textbf{{Keywords: }}{sn_kw}}}")
            doc_lines.extend([
                "\\par\\vspace{10pt}\\noindent",
                "{\\color{yfAccent}\\vrule width 3pt}%",
                "\\colorbox{yfAccentSoft}{%",
                "  \\parbox{\\dimexpr\\linewidth-3pt-2\\fboxsep\\relax}{%",
                "    " + "\n    ".join(abs_inner) + "%",
                "  }%",
                "}\\par\\vspace{12pt}",
            ])
        if abstract and abstract_en:
            doc_lines.append(f"\\par\\smallskip\\noindent\\textbf{{Abstract: }}{abstract_en}\\par\\medskip")
    elif tpl == "elsevier":
        els_journal = _esc_tex(spec.get("journal") or "Elsevier")
        els_authors = (
            ", ".join(f"{_esc_tex(a)}\\textsuperscript{{1}}" if affil else _esc_tex(a) for a in authors_list)
            if authors_list
            else "Author"
        )
        els_kw = keywords_en or (", ".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) and not has_cjk else keywords)
        els_abs = abstract or abstract_en
        highlights_raw = spec.get("highlights") or []
        els_hdr: list[str] = [
            f"{{\\noindent\\small\\bfseries\\color{{yfAccentDark}}{els_journal}\\hfill\\normalfont\\color{{yfMuted}}{date_str}\\par}}",
            "\\vspace{3pt}{\\color{yfBorder}\\hrule height 0.6pt}\\vspace{10pt}",
            f"{{\\raggedright\\fontsize{{16pt}}{{21pt}}\\selectfont\\bfseries\\color{{yfInk}} {title}\\par}}",
            f"\\vspace{{4pt}}{{\\raggedright\\normalsize\\color{{yfMuted}} {subtitle}\\par}}" if subtitle else "",
            f"\\vspace{{8pt}}{{\\raggedright\\normalsize\\color{{yfInk}} {els_authors}\\par}}",
            f"\\vspace{{3pt}}{{\\raggedright\\footnotesize\\itshape\\color{{yfMuted}}\\textsuperscript{{1}}{affil}\\par}}" if affil else "",
        ]
        if els_abs or els_kw:
            els_hdr.extend([
                "\\par\\vspace{8pt}\\noindent{\\color{yfInk}\\hrule height 0.6pt}\\vspace{6pt}",
                "\\noindent{\\bfseries\\small Abstract}\\par\\smallskip",
                f"{{\\small {els_abs}\\par}}" if els_abs else "",
                f"\\smallskip\\noindent{{\\small\\textit{{Keywords: }}{els_kw}\\par}}" if els_kw else "",
                "\\vspace{6pt}{\\color{yfInk}\\hrule height 0.6pt}\\vspace{8pt}",
            ])
        if isinstance(highlights_raw, list) and highlights_raw:
            hl_items = "\n".join(f"  \\item {_inline(h)}" for h in highlights_raw if str(h).strip())
            if hl_items:
                els_hdr.extend([
                    "\\noindent{\\bfseries\\small Highlights}\\par\\vspace{2pt}",
                    "\\begin{itemize}\\setlength{\\itemsep}{1pt}\\setlength{\\parskip}{0pt}\\small",
                    hl_items,
                    "\\end{itemize}",
                    "\\vspace{4pt}{\\color{yfBorder}\\hrule height 0.4pt}\\vspace{8pt}",
                ])
        doc_lines.append("\\begin{document}")
        doc_lines.append("\\thispagestyle{elsevierfirst}")
        if int(spec.get("columns", 1)) == 2:
            doc_lines.append("\\twocolumn[")
            doc_lines.extend(line for line in els_hdr if line)
            doc_lines.append("\\vspace{8pt}]")
            doc_lines.append("\\thispagestyle{elsevierfirst}")
        else:
            doc_lines.extend(line for line in els_hdr if line)
    elif tpl == "neurips":
        nips_authors = r" \quad ".join(_esc_tex(a) for a in authors_list) if authors_list else "Anonymous Author"
        nips_abs = abstract or abstract_en
        nips_kw = keywords_en or (", ".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) and not has_cjk else keywords)
        doc_lines.extend([
            "\\begin{document}",
            "\\thispagestyle{fancy}",
            "\\par\\noindent\\rule{\\linewidth}{4pt}\\par\\vspace{10pt}",
            f"{{\\centering\\fontsize{{17pt}}{{21pt}}\\selectfont\\bfseries {title}\\par}}",
            f"\\vspace{{4pt}}{{\\centering\\normalsize\\color{{yfMuted}} {subtitle}\\par}}" if subtitle else "",
            "\\vspace{10pt}\\noindent\\rule{\\linewidth}{1pt}\\par\\vspace{14pt}",
            f"{{\\centering\\normalsize\\bfseries {nips_authors}\\par}}",
            f"\\vspace{{4pt}}{{\\centering\\small\\color{{yfMuted}} {affil}\\par}}" if affil else "",
            "\\vspace{14pt}",
        ])
        if nips_abs or nips_kw:
            if nips_abs:
                doc_lines.extend([
                    "\\begin{center}\\textbf{Abstract}\\end{center}",
                    "\\vspace{-4pt}",
                ])
            doc_lines.append("\\begin{quote}\\small")
            if nips_abs:
                doc_lines.append(f"\\noindent {nips_abs}")
            if nips_kw:
                kw_sep = "\\par\\medskip" if nips_abs else ""
                doc_lines.append(f"{kw_sep}\\noindent{{\\footnotesize\\textbf{{Keywords: }}{nips_kw}}}")
            doc_lines.extend(["\\end{quote}", "\\vspace{6pt}"])
    elif tpl == "acl":
        acl_authors = (
            "Anonymous ACL submission"
            if is_anonymous
            else (r" \quad ".join(_esc_tex(a) for a in authors_list) if authors_list else "Author")
        )
        acl_affil = "" if is_anonymous else affil
        acl_abs = abstract or abstract_en
        acl_kw = keywords_en or (", ".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) and not has_cjk else keywords)
        acl_hdr_lines: list[str] = [
            f"{{\\centering\\fontsize{{15pt}}{{19pt}}\\selectfont\\bfseries {title}\\par}}",
            f"\\vspace{{4pt}}{{\\centering\\normalsize\\color{{yfMuted}} {subtitle}\\par}}" if subtitle else "",
            f"\\vspace{{10pt}}{{\\centering\\normalsize\\bfseries {acl_authors}\\par}}",
            f"\\vspace{{3pt}}{{\\centering\\small\\color{{yfMuted}} {acl_affil}\\par}}" if acl_affil else "",
            "\\vspace{10pt}",
        ]
        if acl_abs or acl_kw:
            acl_hdr_lines.extend([
                "\\begin{center}\\textbf{Abstract}\\end{center}",
                "\\vspace{-4pt}",
                "\\begin{quote}\\small",
            ])
            if acl_abs:
                acl_hdr_lines.append(f"\\noindent {acl_abs}")
            if acl_kw:
                kw_sep = "\\par\\smallskip" if acl_abs else ""
                acl_hdr_lines.append(f"{kw_sep}\\noindent{{\\footnotesize\\textbf{{Keywords: }}{acl_kw}}}")
            acl_hdr_lines.extend(["\\end{quote}", "\\vspace{4pt}"])
        doc_lines.append("\\begin{document}")
        doc_lines.append("\\twocolumn[{")
        doc_lines.extend(line for line in acl_hdr_lines if line)
        doc_lines.append("\\vspace{6pt}}]")
        doc_lines.append("\\thispagestyle{fancy}")
    elif tpl == "cvpr":
        cvpr_authors = (
            "Anonymous CVPR submission"
            if is_anonymous
            else (r" \quad ".join(_esc_tex(a) for a in authors_list) if authors_list else "Author")
        )
        cvpr_affil = f"Paper ID {cvpr_paper_id}" if is_anonymous else affil
        cvpr_abs = abstract or abstract_en
        cvpr_kw = keywords_en or (", ".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) and not has_cjk else keywords)
        cvpr_hdr_lines: list[str] = [
            f"{{\\centering\\fontsize{{14pt}}{{18pt}}\\selectfont\\bfseries {title}\\par}}",
            f"\\vspace{{3pt}}{{\\centering\\normalsize\\color{{yfMuted}} {subtitle}\\par}}" if subtitle else "",
            f"\\vspace{{9pt}}{{\\centering\\normalsize\\bfseries {cvpr_authors}\\par}}",
            f"\\vspace{{2pt}}{{\\centering\\small\\color{{yfMuted}} {cvpr_affil}\\par}}" if cvpr_affil else "",
            "\\vspace{8pt}",
        ]
        if cvpr_abs or cvpr_kw:
            cvpr_hdr_lines.extend([
                "\\begin{center}\\textbf{Abstract}\\end{center}",
                "\\vspace{-4pt}",
                "\\begin{quote}\\small\\itshape",
            ])
            if cvpr_abs:
                cvpr_hdr_lines.append(f"\\noindent {cvpr_abs}")
            if cvpr_kw:
                kw_sep = "\\par\\smallskip" if cvpr_abs else ""
                cvpr_hdr_lines.append(f"{kw_sep}\\noindent{{\\footnotesize\\normalfont\\textbf{{Keywords: }}{cvpr_kw}}}")
            cvpr_hdr_lines.extend(["\\end{quote}", "\\vspace{4pt}"])
        doc_lines.append("\\begin{document}")
        doc_lines.append("\\twocolumn[{")
        doc_lines.extend(line for line in cvpr_hdr_lines if line)
        doc_lines.append("\\vspace{6pt}}]")
        doc_lines.append("\\thispagestyle{fancy}")
    elif tpl == "iclr":
        iclr_authors = (
            "Anonymous authors"
            if is_anonymous
            else (r" \quad ".join(_esc_tex(a) for a in authors_list) if authors_list else "Author")
        )
        iclr_affil = "Paper under double-blind review" if is_anonymous else affil
        iclr_abs = abstract or abstract_en
        iclr_kw = keywords_en or (", ".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) and not has_cjk else keywords)
        doc_lines.extend([
            "\\begin{document}",
            "\\thispagestyle{fancy}",
            "\\par\\noindent\\rule{\\linewidth}{2pt}\\par\\vspace{8pt}",
            f"{{\\raggedright\\fontsize{{17pt}}{{21pt}}\\selectfont\\bfseries {title}\\par}}",
            f"\\vspace{{4pt}}{{\\raggedright\\normalsize\\color{{yfMuted}} {subtitle}\\par}}" if subtitle else "",
            "\\vspace{8pt}\\noindent\\rule{\\linewidth}{0.8pt}\\par\\vspace{12pt}",
            f"{{\\raggedright\\normalsize\\bfseries {iclr_authors}\\par}}",
            f"\\vspace{{3pt}}{{\\raggedright\\small\\color{{yfMuted}} {iclr_affil}\\par}}" if iclr_affil else "",
            "\\vspace{12pt}",
        ])
        if iclr_abs or iclr_kw:
            if iclr_abs:
                doc_lines.extend([
                    "\\begin{center}\\textbf{ABSTRACT}\\end{center}",
                    "\\vspace{-4pt}",
                ])
            doc_lines.append("\\begin{quote}\\small")
            if iclr_abs:
                doc_lines.append(f"\\noindent {iclr_abs}")
            if iclr_kw:
                kw_sep = "\\par\\medskip" if iclr_abs else ""
                doc_lines.append(f"{kw_sep}\\noindent{{\\footnotesize\\textbf{{Keywords: }}{iclr_kw}}}")
            doc_lines.extend(["\\end{quote}", "\\vspace{6pt}"])
    elif tpl == "nsfc-proposal":
        nsfc_grant = _esc_tex(spec.get("grant_type") or "面上项目")
        nsfc_code = _esc_tex(spec.get("discipline_code") or "")
        nsfc_authors = "、".join(_esc_tex(a) for a in authors_list) if authors_list else "申请人"
        meta_rows: list[tuple[str, str]] = [
            ("资助类别", nsfc_grant),
        ]
        if nsfc_code:
            meta_rows.append(("申请代码", nsfc_code))
        meta_rows.append(("申 请 人", nsfc_authors))
        if affil:
            meta_rows.append(("依托单位", affil))
        if spec.get("date"):
            meta_rows.append(("申报日期", date_str))
        meta_tbl = " \\\\[0.25em]\n".join(
            f"      \\textbf{{\\color{{nsfcBlue}}{k}：}} & {v}" for k, v in meta_rows
        )
        nsfc_tag_r = f"{nsfc_grant} · {nsfc_code}" if nsfc_code else nsfc_grant
        doc_lines.extend([
            "\\begin{document}",
            "\\thispagestyle{nsfcfirst}",
            f"{{\\noindent\\small\\heiti\\color{{nsfcBlue}}国家自然科学基金申请书正文\\hfill\\normalfont\\color{{nsfcTip}}{nsfc_tag_r}\\par}}",
            "\\vspace{3pt}{\\color{nsfcBlue}\\hrule height 1.4pt}\\vspace{10pt}",
            f"\\begin{{center}}\\parbox{{0.96\\linewidth}}{{\\centering\\heiti\\zihao{{3}}\\linespread{{1.3}}\\selectfont\\color{{yfInk}} {title}}}\\end{{center}}",
            f"\\vspace{{4pt}}{{\\centering\\normalsize\\color{{nsfcTip}} {subtitle}\\par}}" if subtitle else "",
            "\\vspace{8pt}\\noindent",
            "{\\color{nsfcBlue}\\vrule width 2.8pt}%",
            "\\colorbox{nsfcTint}{%",
            "  \\parbox{\\dimexpr\\linewidth-2.8pt-2\\fboxsep\\relax}{%",
            "    \\small",
            "    \\begin{tabular}{@{}r@{\\hspace{0.6em}}l@{}}",
            meta_tbl,
            "    \\end{tabular}%",
            "  }%",
            "}\\par\\vspace{6pt}",
            "{\\noindent\\footnotesize\\kaishu\\color{nsfcTip}提示：参考国自然申请书正文版式，正式提交前请核对当年基金委官方最新 Word 模板与提纲要求。\\par}",
            "\\vspace{4pt}{\\color{nsfcBlue}\\hrule height 0.6pt}\\vspace{8pt}",
        ])
        if abstract:
            doc_lines.extend([
                "\\noindent{\\heiti\\color{nsfcBlue}项目摘要：}" + abstract + "\\par\\vspace{4pt}",
                f"\\noindent{{\\heiti\\color{{nsfcBlue}}关键词：}}{keywords}\\par\\vspace{{6pt}}" if keywords else "",
            ])
    elif tpl == "academic-cv":
        cv_name = _esc_tex(spec.get("name") or spec.get("title") or "Academic CV")
        cv_pos = _esc_tex(spec.get("position") or spec.get("subtitle") or "")
        cv_contact = spec.get("contact") if isinstance(spec.get("contact"), dict) else {}
        contact_bits: list[str] = []
        if cv_contact.get("email"):
            em = str(cv_contact["email"]).strip()
            contact_bits.append(f"\\textbf{{Email:}} \\href{{mailto:{_esc_url_tex(em)}}}{{{_esc_tex(em)}}}")
        if cv_contact.get("orcid"):
            orc = str(cv_contact["orcid"]).strip()
            orc_url = orc if orc.startswith(("http://", "https://")) else f"https://orcid.org/{orc}"
            contact_bits.append(f"\\textbf{{ORCID:}} \\href{{{_esc_url_tex(orc_url)}}}{{{_esc_tex(orc)}}}")
        if cv_contact.get("github"):
            gh = str(cv_contact["github"]).strip()
            gh_url = gh if gh.startswith(("http://", "https://")) else f"https://github.com/{gh.lstrip('@')}"
            contact_bits.append(f"\\textbf{{GitHub:}} \\href{{{_esc_url_tex(gh_url)}}}{{{_esc_tex(gh)}}}")
        if cv_contact.get("scholar"):
            sc = str(cv_contact["scholar"]).strip()
            if sc.startswith(("http://", "https://")):
                contact_bits.append(f"\\textbf{{Scholar:}} \\href{{{_esc_url_tex(sc)}}}{{Google Scholar}}")
            else:
                contact_bits.append(f"\\textbf{{Scholar:}} {_esc_tex(sc)}")
        if cv_contact.get("website"):
            wb = str(cv_contact["website"]).strip()
            wb_url = wb if wb.startswith(("http://", "https://")) else f"https://{wb}"
            wb_lbl = re.sub(r"^https?://", "", wb).rstrip("/")
            contact_bits.append(f"\\textbf{{Web:}} \\href{{{_esc_url_tex(wb_url)}}}{{{_esc_tex(wb_lbl)}}}")
        if cv_contact.get("phone"):
            contact_bits.append(f"\\textbf{{Tel:}} {_esc_tex(cv_contact['phone'])}")
        if cv_contact.get("location"):
            contact_bits.append(_esc_tex(cv_contact["location"]))

        doc_lines.extend([
            "\\begin{document}",
            f"{{\\centering\\fontsize{{20pt}}{{24pt}}\\selectfont\\bfseries\\color{{yfInk}} {cv_name}\\par}}",
            f"\\vspace{{3pt}}{{\\centering\\normalsize\\color{{yfAccentDark}} {cv_pos}\\par}}" if cv_pos else "",
            f"\\vspace{{2pt}}{{\\centering\\small\\color{{yfMuted}} {affil}\\par}}" if affil else "",
            (
                "\\vspace{4pt}{\\centering\\footnotesize\\color{yfInk} "
                + " \\;\\textbar\\; ".join(contact_bits)
                + "\\par}"
            ) if contact_bits else "",
            "\\vspace{5pt}{\\color{yfAccent}\\hrule height 1.1pt}\\vspace{6pt}",
        ])
        ri_raw = spec.get("research_interests")
        summary_raw = spec.get("summary") or spec.get("abstract")
        if ri_raw:
            ri_txt = " · ".join(_esc_tex(x) for x in ri_raw) if isinstance(ri_raw, list) else _inline(ri_raw)
            ri_lbl = "研究方向：" if (has_cjk and str(spec.get("lang") or "").strip().lower() != "en") else "Research Interests: "
            doc_lines.append(f"\\noindent{{\\small\\textbf{{\\color{{yfAccentDark}}{ri_lbl}}}{ri_txt}}}\\par\\vspace{{3pt}}")
        if summary_raw:
            doc_lines.append(f"\\noindent{{\\small\\color{{yfInk}}{_inline(summary_raw)}}}\\par\\vspace{{4pt}}")
        doc_lines.extend(_render_academic_cv_body_tex(spec, has_cjk=has_cjk, inline_fn=_inline))
    elif tpl == "rebuttal":
        doc_lines.extend(
            _render_rebuttal_body_tex(
                spec,
                out_dir=out_dir,
                title=title,
                authors_tex=authors_tex,
                affil=affil,
                date_str=date_str,
                inline_fn=_inline,
            )
        )
    elif tpl == "academic-beamer":
        beamer_author_clean = re.sub(r"\s*\\and\s*", ", ", authors_tex)
        doc_lines.extend(
            _render_academic_beamer_body_tex(
                spec,
                out_dir=out_dir,
                has_cjk=has_cjk,
                inline_fn=_inline,
                title=title,
                subtitle=_esc_tex(spec.get("subtitle") or ""),
                authors_clean=beamer_author_clean,
                affil=affil,
                date_str=date_str,
                abstract=abstract,
                keywords=keywords,
            )
        )
    else:
        doc_lines.extend([
            f"\\title{{{title}}}",
            f"\\author{{{authors_tex}" + (f" \\\\ \\small {affil}" if affil else "") + "}",
            f"\\date{{{date_str}}}",
            "",
            "\\begin{document}",
            "\\maketitle",
        ])
        if abstract:
            doc_lines.extend(["\\begin{abstract}", abstract, "\\end{abstract}"])
        if keywords and tpl == "cn-article":
            doc_lines.append(f"\\noindent\\textbf{{关键词：}}{keywords}\\par\\medskip")
        if abstract_en:
            doc_lines.append(f"\\par\\medskip\\noindent\\textbf{{Abstract: }}{abstract_en}\\par")
            if keywords_en:
                doc_lines.append(f"\\noindent\\textbf{{Keywords: }}{keywords_en}\\par\\medskip")

    if tpl != "academic-beamer":
        doc_lines.append("\n".join(sections_tex))
        if tpl == "acl":
            for stmt_key, stmt_title in (("limitations", "Limitations"), ("ethics_statement", "Ethics Statement")):
                raw_stmt = spec.get(stmt_key)
                if raw_stmt:
                    stmt_paras = (
                        [str(p).strip() for p in raw_stmt if str(p).strip()]
                        if isinstance(raw_stmt, list)
                        else [p.strip() for p in re.split(r"\n\s*\n", str(raw_stmt)) if p.strip()]
                    )
                    if stmt_paras:
                        doc_lines.append(f"\\section*{{{stmt_title}}}")
                        for sp in stmt_paras:
                            doc_lines.append(_inline(sp) + "\n")
        if cite_block:
            if is_thesis and thesis_meta and thesis_meta["formal_thesis_mode"]:
                doc_lines.append("\\clearpage")
            doc_lines.append(cite_block)
        if thesis_meta and thesis_meta.get("acknowledgements"):
            ack_paras = [ln.strip() for ln in str(thesis_meta["acknowledgements"]).splitlines() if ln.strip()]
            doc_lines.extend([
                "\\clearpage",
                "\\section*{致\\quad 谢}",
                "\\addcontentsline{toc}{section}{致谢}",
            ] + [_inline(p) for p in ack_paras])
    doc_lines.append("\\end{document}\n")

    tex_path = out_dir / "main.tex"
    tex_path.write_text("\n".join(line for line in doc_lines if line is not None), encoding="utf-8")
    lint = lint_latex(tex_path)
    return {
        "ok": lint["ok"],
        "template": tpl,
        "tex": str(tex_path),
        "bib": str(bib_path),
        "colors": str(colors_path),
        "lint": lint,
    }


def _lint_latex_impl(tex_path: Path) -> dict[str, Any]:
    """对 .tex 执行静态质量门禁：花括号平衡、环境匹配、引用键核对、图片路径核查、三线表竖线预警与占位符扫描。"""
    text = tex_path.read_text(encoding="utf-8", errors="replace")
    base_dir = tex_path.parent
    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    raw_lines = text.splitlines()
    clean_lines: list[str] = []
    in_listing = False
    for raw_line in raw_lines:
        if not in_listing:
            if re.search(r"\\begin\{lstlisting\}", raw_line):
                clean_lines.append(re.sub(r"(?<!\\)%.*$", "", raw_line))
                if not re.search(r"\\end\{lstlisting\}", raw_line):
                    in_listing = True
            else:
                clean_lines.append(re.sub(r"(?<!\\)%.*$", "", raw_line))
        else:
            if re.search(r"\\end\{lstlisting\}", raw_line):
                in_listing = False
                clean_lines.append(re.sub(r"(?<!\\)%.*$", "", raw_line))
            else:
                clean_lines.append("")

    # 1. 花括号平衡
    depth = 0
    for idx, line in enumerate(clean_lines, start=1):
        for ch_i, ch in enumerate(line):
            escaped = ch_i > 0 and line[ch_i - 1] == "\\"
            if not escaped:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth < 0:
                        issues.append({"line": idx, "code": "unmatched-brace", "detail": "出现多余的右花括号 '}'"})
                        depth = 0
    if depth != 0:
        issues.append({"line": len(clean_lines), "code": "unmatched-brace", "detail": f"文档结束时仍有 {depth} 个未闭合 '{{'"})

    # 2. \begin{env} / \end{env} 匹配
    stack: list[tuple[str, int]] = []
    for idx, line in enumerate(clean_lines, start=1):
        for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", line):
            kind, env = m.group(1), m.group(2)
            if kind == "begin":
                stack.append((env, idx))
            else:
                if not stack or stack[-1][0] != env:
                    issues.append({"line": idx, "code": "env-mismatch", "detail": f"\\end{{{env}}} 无法匹配当前打开的环境"})
                else:
                    stack.pop()
    for env, line_no in stack:
        issues.append({"line": line_no, "code": "env-unclosed", "detail": f"\\begin{{{env}}} 未闭合"})

    # 3. 核对 .bib 中的 \cite 键
    bib_keys: set[str] = set()
    for bib_file in base_dir.glob("*.bib"):
        bib_txt = bib_file.read_text(encoding="utf-8", errors="replace")
        bib_keys.update(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", bib_txt))
    for idx, line in enumerate(clean_lines, start=1):
        for m in re.finditer(r"\\cite[a-zA-Z*]*\{([^}]+)\}", line):
            for key in (k.strip() for k in m.group(1).split(",")):
                if key and bib_keys and key not in bib_keys:
                    issues.append({"line": idx, "code": "undefined-cite", "detail": f"引用键 {key!r} 未在 .bib 中定义"})

    # 4. 核对 \includegraphics 路径
    for idx, line in enumerate(clean_lines, start=1):
        for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", line):
            raw_p = m.group(1).strip()
            cand = Path(raw_p)
            resolved = cand if cand.is_absolute() else (base_dir / cand)
            exists = resolved.is_file() or any(resolved.with_suffix(ext).is_file() for ext in (".png", ".pdf", ".jpg", ".jpeg", ".eps"))
            if not exists:
                issues.append({"line": idx, "code": "missing-figure", "detail": f"插图路径不存在：{raw_p}"})

    # 5. 三线表规范检查（预警竖线 |）
    for idx, line in enumerate(clean_lines, start=1):
        if re.search(r"\\begin\{tabular\}\{[^}]*\|[^}]*\}", line):
            warnings.append({"line": idx, "code": "tabular-vertical-rule", "detail": "学术三线表不建议使用竖线 '|'，请改用 booktabs 的 \\toprule/\\midrule/\\bottomrule"})

    # 6. 占位符残留检查
    for idx, line in enumerate(clean_lines, start=1):
        for tok in ("TODO", "TBD", "Lorem ipsum", "Sarah Chen", "Acme Corp"):
            if re.search(rf"\b{re.escape(tok)}\b", line, re.IGNORECASE):
                issues.append({"line": idx, "code": "placeholder-leak", "detail": f"检测到占位符或假名：{tok}"})

    # 7. 交叉引用非阻塞核查（\ref / \eqref 对应 \label）
    defined_labels: set[str] = set()
    for line in clean_lines:
        for m in re.finditer(r"\\label\{([^}]+)\}", line):
            defined_labels.add(m.group(1).strip())
        for m in re.finditer(r"\blabel=\{([^}]+)\}", line):
            defined_labels.add(m.group(1).strip())
    for idx, line in enumerate(clean_lines, start=1):
        for m in re.finditer(r"\\(?:eq)?ref\{([^}]+)\}", line):
            ref_key = m.group(1).strip()
            if ref_key and ref_key not in defined_labels:
                warnings.append({
                    "line": idx,
                    "code": "undefined-ref",
                    "detail": f"交叉引用 {ref_key!r} 未找到对应的 \\label{{{ref_key}}}",
                })

    return {"ok": len(issues) == 0, "issues": issues, "warnings": warnings}


def parse_tex_log(log_text: str) -> dict[str, Any]:
    """解析 Tectonic / XeLaTeX 编译日志，提取 Overfull hbox、未定义引用与编译错误。"""
    overfull: list[dict[str, Any]] = []
    undef_refs: list[str] = []
    undef_cites: list[str] = []
    errors: list[str] = []

    for m in re.finditer(r"Overfull \\hbox \(([\d.]+pt) too wide\).*?(?:lines?\s+(\d+(?:--\d+)?))?", log_text):
        overfull.append({"overflow": m.group(1), "lines": m.group(2) or ""})
    for m in re.finditer(r"Reference `([^']+)' on page \S+ undefined", log_text):
        if m.group(1) not in undef_refs:
            undef_refs.append(m.group(1))
    for m in re.finditer(r"Citation `([^']+)' on page \S+ undefined", log_text):
        if m.group(1) not in undef_cites:
            undef_cites.append(m.group(1))
    for line in log_text.splitlines():
        s = line.strip()
        if s.startswith("!") or s.startswith("error:"):
            errors.append(s)

    return {
        "overfull_hbox": overfull,
        "undefined_refs": undef_refs,
        "undefined_cites": undef_cites,
        "errors": errors,
        "clean": not errors and not undef_refs and not undef_cites,
    }


def detect_tex_engine(project_dir: Path | None = None) -> tuple[str | None, str | None]:
    """按优先级探测本机或项目运行时中的 LaTeX 编译器（tectonic / xelatex / lualatex / pdflatex）。"""
    env_bin = os.environ.get("TECTONIC_BIN")
    if env_bin and Path(env_bin).is_file():
        return "tectonic", env_bin
    if project_dir:
        for rel in (".yf-design-runtime/bin/tectonic.exe", ".yf-design-runtime/bin/tectonic"):
            cand = project_dir / rel
            if cand.is_file():
                return "tectonic", str(cand)
    import shutil

    for name in ("tectonic", "xelatex", "lualatex", "pdflatex"):
        found = shutil.which(name)
        if found:
            return name, found
    for fallback in (Path("D:/Tectonic/tectonic.exe"), Path("C:/Tectonic/tectonic.exe")):
        if fallback.is_file():
            return "tectonic", str(fallback)
    return None, None


def _build_tex_env() -> dict[str, str]:
    """为 Tectonic 子进程补齐系统代理与缓存目录，避免 Windows 仅配置注册表代理时拉包超时。"""
    env = dict(os.environ)
    if not env.get("HTTPS_PROXY") and not env.get("https_proxy"):
        import urllib.request

        proxies = urllib.request.getproxies()
        https_p = proxies.get("https") or proxies.get("http")
        http_p = proxies.get("http") or https_p
        if https_p:
            env["HTTPS_PROXY"] = https_p
        if http_p:
            env["HTTP_PROXY"] = http_p
    if not env.get("TECTONIC_CACHE_DIR") and Path("D:/Tectonic/cache").is_dir():
        env["TECTONIC_CACHE_DIR"] = "D:\\Tectonic\\cache"
    return env


def _compile_latex_impl(
    tex_path: Path,
    *,
    spec_path: Path | None = None,
    fallback_pdf: bool = False,
    out_pdf: Path | None = None,
    visual_audit: bool = False,
    max_pages: int | None = None,
) -> dict[str, Any]:
    """双引擎编译：优先调用本机/运行时 Tectonic 或 XeLaTeX 真编译并解析编译日志；缺失编译器且开启 --fallback-pdf 时以同色板 HTML/Playwright 输出出版 PDF。"""
    lint = lint_latex(tex_path)
    if not lint["ok"]:
        return {"ok": False, "engine": "lint-blocked", "lint": lint}

    engine, exe = detect_tex_engine(tex_path.parent)
    target_pdf = out_pdf or tex_path.with_suffix(".pdf")
    if engine and exe:
        cwd = tex_path.parent
        target_pdf.parent.mkdir(parents=True, exist_ok=True)
        tex_env = _build_tex_env()
        if engine == "tectonic":
            proc = subprocess.run(
                [exe, "--keep-logs", str(tex_path.name), "--outdir", str(target_pdf.parent)],
                cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            produced_pdf = target_pdf.parent / f"{tex_path.stem}.pdf"
        else:
            tex_src = tex_path.read_text(encoding="utf-8", errors="replace")
            needs_bibtex = bool(re.search(r"\\bibliography\{", tex_src))
            import shutil

            bibtex_exe = shutil.which("bibtex") if needs_bibtex else None
            proc = subprocess.run(
                [exe, "-interaction=nonstopmode", "-halt-on-error", str(tex_path.name)],
                cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if proc.returncode == 0 and bibtex_exe:
                subprocess.run(
                    [bibtex_exe, str(tex_path.stem)],
                    cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                proc = subprocess.run(
                    [exe, "-interaction=nonstopmode", "-halt-on-error", str(tex_path.name)],
                    cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
            if proc.returncode == 0:
                proc = subprocess.run(
                    [exe, "-interaction=nonstopmode", "-halt-on-error", str(tex_path.name)],
                    cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
            produced_pdf = cwd / f"{tex_path.stem}.pdf"
        log_file = produced_pdf.with_suffix(".log")
        if not log_file.is_file():
            log_file = target_pdf.with_suffix(".log")
        raw_log = log_file.read_text(encoding="utf-8", errors="replace") if log_file.is_file() else ""
        diag = parse_tex_log(raw_log + "\n" + (proc.stdout or "") + "\n" + (proc.stderr or ""))
        if proc.returncode != 0:
            return {
                "ok": False,
                "engine": engine,
                "returncode": proc.returncode,
                "log_diagnostics": diag,
                "stdout": proc.stdout[-1500:],
                "stderr": proc.stderr[-1500:],
                "lint": lint,
            }
        import shutil

        if produced_pdf.is_file() and produced_pdf.resolve() != target_pdf.resolve():
            shutil.copy2(produced_pdf, target_pdf)
        res: dict[str, Any] = {
            "ok": target_pdf.is_file(),
            "engine": engine,
            "output": str(target_pdf),
            "log_diagnostics": diag,
            "lint": lint,
        }
        if visual_audit and target_pdf.is_file():
            import aesthetic_audit
            import pdf_builder

            pdf_info = pdf_builder.inspect_pdf(target_pdf)
            preview_dir = target_pdf.parent / f"{target_pdf.stem}_visual_audit"
            pngs = pdf_builder.pdf_to_images(target_pdf, preview_dir, dpi=140)
            sheet = preview_dir / "overview-aesthetic.png"
            audit = aesthetic_audit.audit_targets(pngs, out_sheet=sheet)
            has_ink_all_pages = all(
                (item["zones"]["dark_pct"] + item["zones"]["mid_pct"]) > 0.05
                for item in audit.get("items", [])
            )
            va_ok = pdf_info["ok"] and has_ink_all_pages
            res["visual_audit"] = {
                "ok": va_ok,
                "pages": pdf_info["pages"],
                "preview_pages": [str(p) for p in pngs],
                "compare_sheet": audit["compare_sheet"],
                "pdf_issues": pdf_info["issues"],
                "audit": audit,
            }
            res["ok"] = res["ok"] and va_ok
        eff_max_pages = max_pages
        if eff_max_pages is None and spec_path and spec_path.is_file():
            try:
                _sp = json.loads(spec_path.read_text(encoding="utf-8-sig"))
                if isinstance(_sp, dict):
                    eff_max_pages = _resolve_rebuttal_max_pages(_sp)
            except Exception:
                eff_max_pages = None
        if eff_max_pages is None:
            eff_max_pages = _extract_rebuttal_max_pages_from_tex(tex_path)
        if eff_max_pages is not None and target_pdf.is_file():
            pg_check = _check_rebuttal_pdf_pages(target_pdf, eff_max_pages)
            if pg_check is not None:
                res["rebuttal_page_check"] = pg_check
        return res

    if fallback_pdf and spec_path and spec_path.is_file():
        from pdf_builder import build_paper_pdf
        spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
        pdf_res = build_paper_pdf(spec, target_pdf, base_dir=spec_path.parent, audit_visual=visual_audit)
        fb_res: dict[str, Any] = {
            "ok": pdf_res["ok"],
            "engine": "html-fallback-pdf",
            "note": "本机未检测到 Tectonic/XeLaTeX，已使用同套 OKLCH 色板与学术排版引擎经 HTML/Playwright 渲染出版 PDF；运行 setup_runtime.py --mode latex 可一键安装轻量 Tectonic。",
            "output": str(target_pdf),
            "pdf_inspect": pdf_res["inspect"],
            "lint": lint,
        }
        if "visual_audit" in pdf_res:
            fb_res["visual_audit"] = pdf_res["visual_audit"]
        if "preview_pages" in pdf_res:
            fb_res["preview_pages"] = pdf_res["preview_pages"]
        eff_mp = max_pages if max_pages is not None else (_resolve_rebuttal_max_pages(spec) if isinstance(spec, dict) else None)
        if eff_mp is None:
            eff_mp = _extract_rebuttal_max_pages_from_tex(tex_path)
        if eff_mp is not None and target_pdf.is_file():
            pg_chk = _check_rebuttal_pdf_pages(target_pdf, eff_mp)
            if pg_chk is not None:
                fb_res["rebuttal_page_check"] = pg_chk
        return fb_res

    return {
        "ok": False,
        "engine": "missing-tex-compiler",
        "note": "未检测到 tectonic/xelatex/lualatex/pdflatex。可运行 setup_runtime.py --mode latex 安装单文件 Tectonic，或传 --fallback-pdf --spec <paper.json> 使用 HTML/Playwright 输出同色板 PDF。",
        "lint": lint,
    }


_MATH_ENV_NAMES = frozenset({
    "equation", "equation*",
    "align", "align*",
    "aligned", "aligned*",
    "gather", "gather*",
    "multline", "multline*",
    "eqnarray", "eqnarray*",
    "flalign", "flalign*",
    "math", "displaymath",
})


def _count_tabular_columns(colspec: str) -> int:
    """估算 LaTeX tabular 列定义中的总列数（支持 *{N}{...} 展开并忽略 @{}/!{}/{>}{<}）。"""
    s = colspec
    for _ in range(5):
        new_s = re.sub(
            r"\*\{(\d+)\}\{([^{}]*)\}",
            lambda m: m.group(2) * min(int(m.group(1)), 40),
            s,
        )
        if new_s == s:
            break
        s = new_s
    for prefix in (r"@", r"!", r">", r"<"):
        s = re.sub(rf"{prefix}\{{[^{{}}]*\}}", "", s)
    s = re.sub(r"([pmb])\{[^{}]*\}", r"\1", s)
    return len(re.findall(r"[lcrpmbX]", s))


def _strip_tex_comment_lines(text: str) -> list[str]:
    """剥离注释与 lstlisting 代码块内容，保留与原文件 1-based 一致的行号。"""
    clean_lines: list[str] = []
    in_listing = False
    for raw_line in text.splitlines():
        if not in_listing:
            if re.search(r"\\begin\{lstlisting\}", raw_line):
                clean_lines.append(re.sub(r"(?<!\\)%.*$", "", raw_line))
                if not re.search(r"\\end\{lstlisting\}", raw_line):
                    in_listing = True
            else:
                clean_lines.append(re.sub(r"(?<!\\)%.*$", "", raw_line))
        else:
            if re.search(r"\\end\{lstlisting\}", raw_line):
                in_listing = False
                clean_lines.append(re.sub(r"(?<!\\)%.*$", "", raw_line))
            else:
                clean_lines.append("")
    return clean_lines


def _lint_findings_to_sarif_records(lint: dict[str, Any], tex_path: Path) -> list[dict[str, Any]]:
    import _diagnostics
    records: list[dict[str, Any]] = []
    fpath = str(tex_path)
    for item in lint.get("issues") or []:
        records.append(
            _diagnostics.normalize_finding(
                {
                    "code": item.get("code") or "latex-lint-error",
                    "severity": "error",
                    "detail": item.get("detail") or "",
                    "fix": item.get("fix") or "",
                    "line": item.get("line"),
                },
                source="yf-design.latex_lint",
                default_file=fpath,
            )
        )
    for item in lint.get("warnings") or []:
        records.append(
            _diagnostics.normalize_finding(
                {
                    "code": item.get("code") or "latex-lint-warning",
                    "severity": "warning",
                    "detail": item.get("detail") or "",
                    "fix": item.get("fix") or "",
                    "line": item.get("line"),
                },
                source="yf-design.latex_lint",
                default_file=fpath,
            )
        )
    return records


def _tex_log_diag_to_sarif_records(diag: dict[str, Any], tex_path: Path) -> list[dict[str, Any]]:
    import _diagnostics
    records: list[dict[str, Any]] = []
    fpath = str(tex_path)
    for err in diag.get("errors") or []:
        records.append(
            _diagnostics.normalize_finding(
                {"code": "tex-compile-error", "severity": "error", "detail": str(err)},
                source="yf-design.latex_build",
                default_file=fpath,
            )
        )
    for cite in diag.get("undefined_cites") or []:
        records.append(
            _diagnostics.normalize_finding(
                {
                    "code": "undefined-cite",
                    "severity": "warning",
                    "detail": f"编译日志报告未定义文献引用：{cite}",
                    "fix": "请在 references.bib 中补充对应条目并重新编译。",
                },
                source="yf-design.latex_build",
                default_file=fpath,
            )
        )
    for ref in diag.get("undefined_refs") or []:
        records.append(
            _diagnostics.normalize_finding(
                {
                    "code": "undefined-ref",
                    "severity": "warning",
                    "detail": f"编译日志报告未定义交叉引用：{ref}",
                    "fix": f"请检查是否存在对应的 \\label{{{ref}}}。",
                },
                source="yf-design.latex_build",
                default_file=fpath,
            )
        )
    for item in diag.get("overfull_hbox") or []:
        overflow = item.get("overflow", "")
        raw_lines = str(item.get("lines") or "")
        line_num = raw_lines.split("--")[0] if raw_lines else None
        records.append(
            _diagnostics.normalize_finding(
                {
                    "code": "overfull-hbox",
                    "severity": "warning",
                    "detail": f"Overfull \\hbox ({overflow} too wide)" + (f" at lines {raw_lines}" if raw_lines else ""),
                    "fix": "建议微调段落断行、缩短超长公式或为宽表格添加 \\resizebox{\\columnwidth}{!}{...}。",
                    "line": line_num,
                },
                source="yf-design.latex_build",
                default_file=fpath,
            )
        )
    return records


def generate_latex_project(
    spec: dict[str, Any],
    out_dir: Path,
    *,
    template: str | None = None,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """兼容接入 _spec_schema 归一（保留全部扩展键），并调用底层生成 LaTeX 工程。"""
    import _spec_schema

    _prep_fn = getattr(_spec_schema, "prepare_runtime_spec", None)
    spec_aliases: list[Any] = []
    spec_warnings: list[str] = []
    norm_spec = spec
    if callable(_prep_fn):
        _norm_res = _prep_fn("latex", spec)
        if isinstance(_norm_res, tuple) and len(_norm_res) == 3 and isinstance(_norm_res[0], dict):
            norm_spec = _norm_res[0]
            spec_aliases = list(_norm_res[1] or [])
            spec_warnings = list(_norm_res[2] or [])
        elif isinstance(_norm_res, tuple) and len(_norm_res) >= 2:
            if isinstance(_norm_res[0], dict):
                norm_spec = _norm_res[0]
            if isinstance(_norm_res[1], dict):
                spec_aliases = list(_norm_res[1].get("aliases_applied") or [])
                spec_warnings = list(_norm_res[1].get("warnings") or [])
        elif isinstance(_norm_res, dict) and isinstance(_norm_res.get("normalized"), dict):
            norm_spec = _norm_res["normalized"]
            spec_aliases = list(_norm_res.get("aliases_applied") or [])
            spec_warnings = list(_norm_res.get("warnings") or [])
    else:
        _norm_res = _spec_schema.normalize_and_validate_spec("latex", spec, strict=False)
        if isinstance(_norm_res, dict):
            if isinstance(_norm_res.get("normalized"), dict) and _norm_res["normalized"]:
                norm_spec = _norm_res["normalized"]
            spec_aliases = list(_norm_res.get("aliases_applied") or [])
            spec_warnings = list(_norm_res.get("warnings") or [])
    result = _generate_latex_project_impl(norm_spec, out_dir, template=template, palette_name=palette_name)
    if spec_aliases:
        result["spec_aliases"] = spec_aliases
    if spec_warnings:
        result["spec_warnings"] = spec_warnings
    return result


def lint_latex(tex_path: Path, *, sarif_out: Path | None = None) -> dict[str, Any]:
    """增强版静态校验：在既有 7 项检查基础上新增裸货币 $ 漏转义、双栏超宽表无防护与可选 SARIF 2.1.0 导出。"""
    lint_result = _lint_latex_impl(tex_path)
    warnings: list[dict[str, Any]] = list(lint_result.get("warnings") or [])
    clean_lines = _strip_tex_comment_lines(tex_path.read_text(encoding="utf-8", errors="replace"))

    # 8. 裸货币 $ 漏转义检测（排除数学环境、$$...$$、\(...\)、\[...\] 与已转义 \$）
    math_depth = 0
    in_display_dollars = False
    in_bracket_math = False
    for idx, line in enumerate(clean_lines, start=1):
        for m_env in re.finditer(r"\\(begin|end)\{([^}]+)\}", line):
            if m_env.group(2).strip() in _MATH_ENV_NAMES:
                if m_env.group(1) == "begin":
                    math_depth += 1
                elif math_depth > 0:
                    math_depth -= 1
        if math_depth > 0:
            continue
        probe = re.sub(r"\\\\", "  ", line)
        probe = re.sub(r"\\\$", "  ", probe)
        probe = re.sub(r"\\verb\|[^|]*\|", "", probe)
        probe = re.sub(r"\\url\{[^}]*\}", "", probe)
        if in_display_dollars:
            if "$$" in probe:
                in_display_dollars = False
            continue
        if in_bracket_math:
            if r"\]" in probe:
                in_bracket_math = False
            continue
        probe = re.sub(r"\$\$[^$]*\$\$", "", probe)
        probe = re.sub(r"\\\[.*?\\\]", "", probe)
        probe = re.sub(r"\\\(.*?\\\)", "", probe)
        if "$$" in probe:
            in_display_dollars = True
            probe = probe.split("$$", 1)[0]
        if r"\[" in probe:
            in_bracket_math = True
            probe = probe.split(r"\[", 1)[0]

        def _keep_or_strip_math(match: re.Match[str]) -> str:
            inner = match.group(1)
            if re.match(r"^\d[\d,]*(?:\.\d+)?\s+[A-Za-z]{2,}\b", inner):
                return match.group(0)
            if re.match(r"^[\d.,+\-*/^_=<>\s\\A-Za-z(){}\[\]]+$", inner):
                return " " * len(match.group(0))
            return match.group(0)

        probe = re.sub(r"\$([^$\n]+)\$", _keep_or_strip_math, probe)
        for m_cur in re.finditer(
            r"(?<![A-Za-z0-9_\\])\$(\d[\d,]*(?:\.\d+)?)(?=$|[\s,.;:!?)」』，。；：！？%kKmMbB]|USD|usd)",
            probe,
        ):
            warnings.append({
                "line": idx,
                "code": "unescaped-currency",
                "detail": f"检测到未转义的货币符号 '${m_cur.group(1)}'，LaTeX 正文中应转义为 '\\${m_cur.group(1)}'",
                "fix": f"将 '${m_cur.group(1)}' 修改为 '\\${m_cur.group(1)}'。",
            })

    # 9. 双栏模式下 >=5 列 tabular 无防越界包裹检测
    full_clean = "\n".join(clean_lines)
    is_two_col = bool(
        re.search(r"\\documentclass\[[^\]]*\btwocolumn\b[^\]]*\]", full_clean)
        or re.search(r"\\documentclass(?:\[[^\]]*\])?\{(?:IEEEtran|cvpr|acl|acmart)\}", full_clean)
        or re.search(r"(?<!\\)\\twocolumn\b", full_clean)
    )
    if is_two_col:
        in_table_star = False
        for idx, line in enumerate(clean_lines, start=1):
            if re.search(r"\\begin\{table\*\}", line):
                in_table_star = True
            if re.search(r"\\end\{table\*\}", line):
                in_table_star = False
            m_tab = re.search(r"\\begin\{tabular\}(?:\[[^\]]*\])?\{([^}]+)\}", line)
            if m_tab and not in_table_star:
                ncols = _count_tabular_columns(m_tab.group(1))
                if ncols >= 5:
                    ctx_window = "\n".join(clean_lines[max(0, idx - 4): idx])
                    if not re.search(r"\\(?:resizebox|adjustbox|scalebox)\b", ctx_window):
                        warnings.append({
                            "line": idx,
                            "code": "wide-table-unwrapped",
                            "detail": f"双栏模式下检测到 {ncols} 列宽表格未包裹 \\resizebox 或 tabularx，可能导致越界",
                            "fix": "建议使用 \\resizebox{\\columnwidth}{!}{...} 包裹，或改用 \\begin{table*} 跨双栏排版。",
                        })

    lint_result["warnings"] = warnings
    if sarif_out is not None:
        import _diagnostics

        sarif_records = _lint_findings_to_sarif_records(lint_result, tex_path)
        saved_sarif = _diagnostics.write_sarif_log(
            sarif_out,
            sarif_records,
            tool_name="yf-design-latex-lint",
        )
        lint_result["sarif_out"] = str(saved_sarif)
    return lint_result


def compile_latex(
    tex_path: Path,
    *,
    spec_path: Path | None = None,
    fallback_pdf: bool = False,
    out_pdf: Path | None = None,
    visual_audit: bool = False,
    max_pages: int | None = None,
    sarif_out: Path | None = None,
) -> dict[str, Any]:
    """双引擎编译封装：支持将 lint 与编译日志诊断统一导出为 OASIS SARIF 2.1.0。"""
    res = _compile_latex_impl(
        tex_path,
        spec_path=spec_path,
        fallback_pdf=fallback_pdf,
        out_pdf=out_pdf,
        visual_audit=visual_audit,
        max_pages=max_pages,
    )
    if sarif_out is not None:
        import _diagnostics

        lint_obj = res.get("lint") if isinstance(res.get("lint"), dict) else {}
        records = _lint_findings_to_sarif_records(lint_obj, tex_path)
        diag_obj = res.get("log_diagnostics") if isinstance(res.get("log_diagnostics"), dict) else None
        if diag_obj:
            records.extend(_tex_log_diag_to_sarif_records(diag_obj, tex_path))
        saved_sarif = _diagnostics.write_sarif_log(
            sarif_out,
            records,
            tool_name="yf-design-latex-build",
        )
        res["sarif_out"] = str(saved_sarif)
    return res


_ARXIV_EXCLUDED_DIRS = frozenset({".git", "__pycache__", ".venv", ".pytest_cache", "node_modules"})
_ARXIV_AGENT_DIRS = frozenset({".claude", ".cursor", ".windsurf", ".agents", ".github", ".vscode", ".idea"})
_ARXIV_AGENT_FILES = frozenset({
    "claude.md",
    "agents.md",
    "gemini.md",
    ".cursorrules",
    ".windsurfrules",
    "copilot-instructions.md",
    ".env",
    ".env.local",
})
_ARXIV_EXCLUDED_SUFFIXES = (
    ".aux",
    ".log",
    ".out",
    ".toc",
    ".lof",
    ".lot",
    ".fls",
    ".fdb_latexmk",
    ".synctex.gz",
    ".blg",
    ".nav",
    ".snm",
    ".vrb",
    ".bcf",
    ".run.xml",
    ".tmp",
    ".bak",
)
_ARXIV_IMAGE_EXTS = ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg", ".PDF", ".PNG", ".JPG", ".JPEG", ".EPS")
_ARXIV_VERBATIM_BEGIN_RE = re.compile(r"\\begin\{(verbatim\*?|Verbatim\*?|lstlisting|minted)\}")
_ARXIV_VERBATIM_END_RE = re.compile(r"\\end\{(verbatim\*?|Verbatim\*?|lstlisting|minted)\}")
_ARXIV_TEX_DIRECTIVE_RE = re.compile(r"^\s*%\s*!tex\b", re.IGNORECASE)
_ARXIV_INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")
_ARXIV_GRAPHICSPATH_RE = re.compile(r"\\graphicspath\s*\{((?:\s*\{[^}]*\}\s*)+)\}")
_ARXIV_INCLUDEGRAPHICS_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_ARXIV_BIB_RE = re.compile(r"\\bibliography\s*\{([^}]+)\}")
_ARXIV_ADDBIB_RE = re.compile(r"\\addbibresource(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_ARXIV_USEPKG_RE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_ARXIV_DOCCLASS_RE = re.compile(r"\\documentclass(?:\[[^\]]*\])?\s*\{([^}]+)\}")


def _resolve_under_root(root: Path, target: str | Path, base_dir: Path | None = None) -> Path:
    raw = Path(str(target).strip())
    cand = raw.resolve() if raw.is_absolute() else ((base_dir or root) / raw).resolve()
    try:
        cand.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path traversal escapes project_dir: {target}") from exc
    return cand


def _first_unescaped_percent(line: str) -> int:
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "%":
            bs = 0
            j = i - 1
            while j >= 0 and line[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 0:
                return i
        i += 1
    return -1


def _is_escaped_at(text: str, pos: int) -> bool:
    bs = 0
    j = pos - 1
    while j >= 0 and text[j] == "\\":
        bs += 1
        j -= 1
    return (bs % 2) == 1


def _split_verbatim_segments(text: str) -> list[tuple[bool, str]]:
    """将 LaTeX 文本切分为 (is_verbatim, segment) 序列，保护 verbatim/Verbatim/lstlisting/minted 环境。"""
    segments: list[tuple[bool, str]] = []
    pos = 0
    n = len(text)
    while pos < n:
        m_begin = _ARXIV_VERBATIM_BEGIN_RE.search(text, pos)
        if not m_begin:
            segments.append((False, text[pos:]))
            break
        if _is_escaped_at(text, m_begin.start()):
            segments.append((False, text[pos : m_begin.end()]))
            pos = m_begin.end()
            continue
        if m_begin.start() > pos:
            segments.append((False, text[pos : m_begin.start()]))
        env_name = m_begin.group(1)
        m_end: re.Match[str] | None = None
        search_from = m_begin.end()
        while True:
            cand = _ARXIV_VERBATIM_END_RE.search(text, search_from)
            if not cand:
                break
            if cand.group(1) == env_name and not _is_escaped_at(text, cand.start()):
                m_end = cand
                break
            search_from = cand.end()
        if m_end is None:
            segments.append((True, text[m_begin.start() :]))
            break
        segments.append((True, text[m_begin.start() : m_end.end()]))
        pos = m_end.end()
    return segments


_ARXIV_COMMENT_ENV_RE = re.compile(r"\\begin\{comment\}.*?\\end\{comment\}[ \t]*\n?", re.DOTALL)
_ARXIV_IF_OPEN_RE = re.compile(r"\\if(?:false|0)(?![A-Za-z])")
_ARXIV_IF_TOKEN_RE = re.compile(r"\\(?:if(?:[A-Za-z]+|0|1)|fi)(?![A-Za-z])")


def _strip_hidden_tex_blocks(segment: str) -> str:
    """在非 verbatim 片段中剥离 \\begin{comment}...\\end{comment}、\\iffalse...\\fi 与 \\if0...\\fi 隐藏注释块。"""
    def _replace_comment_env(match: re.Match[str]) -> str:
        return match.group(0) if _is_escaped_at(segment, match.start()) else ""

    cleaned = _ARXIV_COMMENT_ENV_RE.sub(_replace_comment_env, segment)
    out: list[str] = []
    pos = 0
    n = len(cleaned)
    while pos < n:
        m = _ARXIV_IF_OPEN_RE.search(cleaned, pos)
        if not m:
            out.append(cleaned[pos:])
            break
        if _is_escaped_at(cleaned, m.start()):
            out.append(cleaned[pos : m.end()])
            pos = m.end()
            continue
        depth = 1
        scan = m.end()
        end_pos: int | None = None
        while scan < n:
            tok = _ARXIV_IF_TOKEN_RE.search(cleaned, scan)
            if not tok:
                break
            if _is_escaped_at(cleaned, tok.start()):
                scan = tok.end()
                continue
            if tok.group(0) == r"\fi":
                depth -= 1
                if depth == 0:
                    end_pos = tok.end()
                    break
            else:
                depth += 1
            scan = tok.end()
        if end_pos is None:
            out.append(cleaned[pos : m.end()])
            pos = m.end()
            continue
        out.append(cleaned[pos : m.start()])
        skip_to = end_pos
        line_start = cleaned.rfind("\n", 0, m.start()) + 1
        if not cleaned[line_start : m.start()].strip():
            j = skip_to
            while j < n and cleaned[j] in (" ", "\t"):
                j += 1
            if j < n and cleaned[j] == "\n":
                skip_to = j + 1
        pos = skip_to
    return "".join(out)


def _strip_tex_comments(text: str) -> str:
    stripped = _strip_tex_line_comments(text)
    parts: list[str] = []
    for is_verb, seg in _split_verbatim_segments(stripped):
        parts.append(seg if is_verb else _strip_hidden_tex_blocks(seg))
    return "".join(parts)


def _strip_tex_line_comments(text: str) -> str:
    out_lines: list[str] = []
    in_verbatim: str | None = None
    for line in text.splitlines(keepends=True):
        ending = "\n" if line.endswith("\n") else ""
        body = line[:-1] if ending else line
        if in_verbatim is not None:
            out_lines.append(line)
            m_end = _ARXIV_VERBATIM_END_RE.search(body)
            if m_end and m_end.group(1) == in_verbatim:
                in_verbatim = None
            continue
        if _ARXIV_TEX_DIRECTIVE_RE.match(body):
            out_lines.append(line)
            continue
        pct = _first_unescaped_percent(body)
        if pct >= 0:
            code_part = body[:pct]
            if not code_part.strip():
                continue
            out_lines.append(code_part.rstrip() + ending)
        else:
            out_lines.append(line)
        m_begin = _ARXIV_VERBATIM_BEGIN_RE.search(body[:pct] if pct >= 0 else body)
        if m_begin:
            end_check = _ARXIV_VERBATIM_END_RE.search(body[m_begin.end() : pct if pct >= 0 else len(body)])
            if not (end_check and end_check.group(1) == m_begin.group(1)):
                in_verbatim = m_begin.group(1)
    return "".join(out_lines)


def _scan_balanced_delim(text: str, start: int, open_ch: str, close_ch: str) -> int | None:
    """从 open_ch 位置扫描到配对 close_ch 之后的位置（保护转义字符 \\\\、\\{、\\}、\\[、\\]）。"""
    if start >= len(text) or text[start] != open_ch:
        return None
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return None


def _delete_tex_commands(text: str, commands: tuple[str, ...] | list[str]) -> tuple[str, int]:
    """平衡花括号扫描器：在保护 verbatim 环境与转义 \\{/\\} 前提下移除指定命令及其可选 [...] 与必需 {...} 参数。"""
    cleaned_cmds = [str(c).strip().lstrip("\\") for c in commands if str(c).strip().lstrip("\\")]
    if not cleaned_cmds:
        return text, 0
    cmd_pattern = re.compile(
        r"\\(?:" + "|".join(re.escape(c) for c in sorted(set(cleaned_cmds), key=len, reverse=True)) + r")(?![A-Za-z@])"
    )
    total_removed = 0
    parts: list[str] = []
    for is_verb, seg in _split_verbatim_segments(text):
        if is_verb:
            parts.append(seg)
            continue
        out: list[str] = []
        pos = 0
        n = len(seg)
        while pos < n:
            m = cmd_pattern.search(seg, pos)
            if not m:
                out.append(seg[pos:])
                break
            if _is_escaped_at(seg, m.start()):
                out.append(seg[pos : m.end()])
                pos = m.end()
                continue
            cursor = m.end()
            if cursor < n and seg[cursor] == "*":
                cursor += 1
            while cursor < n:
                ws_end = cursor
                while ws_end < n and seg[ws_end] in (" ", "\t"):
                    ws_end += 1
                if ws_end < n and seg[ws_end] == "[":
                    opt_end = _scan_balanced_delim(seg, ws_end, "[", "]")
                    if opt_end is None:
                        cursor = m.end()
                        break
                    cursor = opt_end
                else:
                    break
            ws_end = cursor
            while ws_end < n and seg[ws_end] in (" ", "\t"):
                ws_end += 1
            if ws_end < n and seg[ws_end] == "{":
                req_end = _scan_balanced_delim(seg, ws_end, "{", "}")
                if req_end is None:
                    out.append(seg[pos : m.end()])
                    pos = m.end()
                    continue
                cursor = req_end
            else:
                out.append(seg[pos : m.end()])
                pos = m.end()
                continue
            out.append(seg[pos : m.start()])
            line_start = seg.rfind("\n", 0, m.start()) + 1
            if not seg[line_start : m.start()].strip():
                j = cursor
                while j < n and seg[j] in (" ", "\t"):
                    j += 1
                if j < n and seg[j] == "\n":
                    cursor = j + 1
            pos = cursor
            total_removed += 1
        parts.append("".join(out))
    return "".join(parts), total_removed


def _is_arxiv_agent_path(rel_path: Path) -> bool:
    if any(part.lower() in _ARXIV_AGENT_DIRS for part in rel_path.parts):
        return True
    return rel_path.name.lower() in _ARXIV_AGENT_FILES


def _is_arxiv_excluded_path(rel_path: Path, *, keep_agent_files: bool = False) -> bool:
    if not keep_agent_files and _is_arxiv_agent_path(rel_path):
        return True
    return _is_arxiv_excluded_path_base(rel_path)


def _is_arxiv_excluded_path_base(rel_path: Path) -> bool:
    if any(part in _ARXIV_EXCLUDED_DIRS for part in rel_path.parts):
        return True
    name_low = rel_path.name.lower()
    return any(name_low.endswith(sfx) for sfx in _ARXIV_EXCLUDED_SUFFIXES)


def _resolve_tex_include(proj_root: Path, current_dir: Path, raw_ref: str) -> Path:
    ref = raw_ref.strip()
    cand_rel = _resolve_under_root(proj_root, ref, current_dir)
    if cand_rel.is_file():
        return cand_rel
    if not Path(ref).suffix:
        cand_tex = _resolve_under_root(proj_root, f"{ref}.tex", current_dir)
        if cand_tex.is_file():
            return cand_tex
    cand_root = _resolve_under_root(proj_root, ref, proj_root)
    if cand_root.is_file():
        return cand_root
    if not Path(ref).suffix:
        cand_root_tex = _resolve_under_root(proj_root, f"{ref}.tex", proj_root)
        if cand_root_tex.is_file():
            return cand_root_tex
    return cand_rel


def _flatten_tex_text(
    tex_path: Path,
    proj_root: Path,
    *,
    stack: set[Path],
    flattened: list[str],
) -> str:
    text = tex_path.read_text(encoding="utf-8", errors="replace")
    out_parts: list[str] = []
    in_verbatim: str | None = None
    for line in text.splitlines(keepends=True):
        ending = "\n" if line.endswith("\n") else ""
        body = line[:-1] if ending else line
        if in_verbatim is not None:
            out_parts.append(line)
            m_end = _ARXIV_VERBATIM_END_RE.search(body)
            if m_end and m_end.group(1) == in_verbatim:
                in_verbatim = None
            continue
        pct = _first_unescaped_percent(body)
        code = body[:pct] if pct >= 0 else body
        comment = body[pct:] if pct >= 0 else ""

        m_begin = _ARXIV_VERBATIM_BEGIN_RE.search(code)
        if m_begin:
            end_check = _ARXIV_VERBATIM_END_RE.search(code[m_begin.end() :])
            if not (end_check and end_check.group(1) == m_begin.group(1)):
                in_verbatim = m_begin.group(1)
            out_parts.append(line)
            continue

        if not _ARXIV_INPUT_RE.search(code):
            out_parts.append(line)
            continue

        def _repl(match: re.Match[str]) -> str:
            ref_name = match.group(1).strip()
            target = _resolve_tex_include(proj_root, tex_path.parent, ref_name)
            if target in stack:
                rel_cyc = target.relative_to(proj_root).as_posix()
                raise ValueError(f"Circular \\input/\\include detected: {rel_cyc}")
            if not target.is_file():
                return match.group(0)
            rel_posix = target.relative_to(proj_root).as_posix()
            if rel_posix not in flattened:
                flattened.append(rel_posix)
            stack.add(target)
            try:
                inner = _flatten_tex_text(target, proj_root, stack=stack, flattened=flattened)
            finally:
                stack.remove(target)
            return inner if inner.endswith("\n") or not inner else inner + "\n"

        expanded = _ARXIV_INPUT_RE.sub(_repl, code)
        out_parts.append(expanded + comment + ending)
    return "".join(out_parts)


def _iter_active_tex_lines(text: str) -> list[str]:
    lines: list[str] = []
    in_verbatim: str | None = None
    for line in text.splitlines():
        if in_verbatim is not None:
            m_end = _ARXIV_VERBATIM_END_RE.search(line)
            if m_end and m_end.group(1) == in_verbatim:
                in_verbatim = None
            continue
        pct = _first_unescaped_percent(line)
        code = line[:pct] if pct >= 0 else line
        m_begin = _ARXIV_VERBATIM_BEGIN_RE.search(code)
        if m_begin:
            end_check = _ARXIV_VERBATIM_END_RE.search(code[m_begin.end() :])
            if not (end_check and end_check.group(1) == m_begin.group(1)):
                in_verbatim = m_begin.group(1)
            continue
        if code.strip():
            lines.append(code)
    return lines


def _collect_arxiv_references(
    tex_text: str,
    tex_dir: Path,
    proj_root: Path,
    *,
    follow_inputs: bool = False,
    visited_tex: set[Path] | None = None,
) -> set[Path]:
    refs: set[Path] = set()
    visited = visited_tex if visited_tex is not None else set()
    active_code = "\n".join(_iter_active_tex_lines(tex_text))

    search_dirs: list[Path] = [tex_dir]
    if proj_root != tex_dir:
        search_dirs.append(proj_root)
    for m_gp in _ARXIV_GRAPHICSPATH_RE.finditer(active_code):
        for g_entry in re.findall(r"\{([^}]+)\}", m_gp.group(1)):
            g_dir = _resolve_under_root(proj_root, g_entry.strip(), tex_dir)
            if g_dir.is_dir() and g_dir not in search_dirs:
                search_dirs.append(g_dir)

    for m_img in _ARXIV_INCLUDEGRAPHICS_RE.finditer(active_code):
        img_ref = m_img.group(1).strip()
        if not img_ref:
            continue
        found: Path | None = None
        for base in search_dirs:
            for ext in _ARXIV_IMAGE_EXTS:
                cand = _resolve_under_root(proj_root, f"{img_ref}{ext}", base)
                if cand.is_file():
                    found = cand
                    break
            if found is not None:
                break
        if found is not None:
            refs.add(found)

    for m_bib in _ARXIV_BIB_RE.finditer(active_code):
        for item in m_bib.group(1).split(","):
            name = item.strip()
            if not name:
                continue
            stem = name[:-4] if name.lower().endswith(".bib") else name
            for ext in (".bib", ".bbl"):
                for base in (tex_dir, proj_root):
                    cand = _resolve_under_root(proj_root, f"{stem}{ext}", base)
                    if cand.is_file():
                        refs.add(cand)
                        break

    for m_ab in _ARXIV_ADDBIB_RE.finditer(active_code):
        name = m_ab.group(1).strip()
        if not name:
            continue
        for base in (tex_dir, proj_root):
            cand = _resolve_under_root(proj_root, name, base)
            if cand.is_file():
                refs.add(cand)
                break

    for m_pkg in _ARXIV_USEPKG_RE.finditer(active_code):
        for item in m_pkg.group(1).split(","):
            name = item.strip()
            if not name:
                continue
            cand_name = name if name.endswith(".sty") else f"{name}.sty"
            for base in (tex_dir, proj_root):
                cand = _resolve_under_root(proj_root, cand_name, base)
                if cand.is_file():
                    refs.add(cand)
                    break

    for m_cls in _ARXIV_DOCCLASS_RE.finditer(active_code):
        name = m_cls.group(1).strip()
        if not name:
            continue
        cand_name = name if name.endswith(".cls") else f"{name}.cls"
        for base in (tex_dir, proj_root):
            cand = _resolve_under_root(proj_root, cand_name, base)
            if cand.is_file():
                refs.add(cand)
                break

    if follow_inputs:
        for m_in in _ARXIV_INPUT_RE.finditer(active_code):
            target = _resolve_tex_include(proj_root, tex_dir, m_in.group(1).strip())
            if target.is_file() and target not in visited:
                visited.add(target)
                refs.add(target)
                sub_text = target.read_text(encoding="utf-8", errors="replace")
                refs.update(
                    _collect_arxiv_references(
                        sub_text,
                        target.parent,
                        proj_root,
                        follow_inputs=True,
                        visited_tex=visited,
                    )
                )
    return refs


def build_arxiv_package(
    project_dir: str | Path,
    out_dir: str | Path,
    *,
    main_tex: str = "main.tex",
    strip_comments: bool = True,
    flatten_inputs: bool = True,
    prune_unused: bool = True,
    create_targz: bool = True,
    max_size_mb: float = 50.0,
    keep_agent_files: bool = False,
    delete_commands: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """打包洁净 arXiv 提交源码：防御路径穿越、展平 \\input/\\include、剥离注释、裁剪冗余并生成 .tar.gz 与清单 JSON。"""
    import shutil

    proj_root = Path(project_dir).resolve()
    out_root = Path(out_dir).resolve()
    if not proj_root.is_dir():
        raise FileNotFoundError(f"project_dir not found: {proj_root}")

    main_path = _resolve_under_root(proj_root, main_tex, proj_root)
    if not main_path.is_file():
        raise FileNotFoundError(f"main_tex not found: {main_path}")
    main_rel = main_path.relative_to(proj_root)

    flattened_files: list[str] = []
    if flatten_inputs:
        processed_tex = _flatten_tex_text(main_path, proj_root, stack={main_path}, flattened=flattened_files)
    else:
        processed_tex = main_path.read_text(encoding="utf-8", errors="replace")

    if strip_comments:
        processed_tex = _strip_tex_comments(processed_tex)

    deleted_commands = [str(c).strip().lstrip("\\") for c in (delete_commands or ()) if str(c).strip().lstrip("\\")]
    deleted_command_count = 0
    if deleted_commands:
        processed_tex, deleted_command_count = _delete_tex_commands(processed_tex, deleted_commands)

    all_project_files: list[Path] = []
    for p in sorted(proj_root.rglob("*")):
        if not p.is_file():
            continue
        if out_root in p.parents:
            continue
        all_project_files.append(p)

    excluded_agent_files = (
        []
        if keep_agent_files
        else sorted(
            p.relative_to(proj_root).as_posix()
            for p in all_project_files
            if p != main_path and _is_arxiv_agent_path(p.relative_to(proj_root))
        )
    )

    if prune_unused:
        referenced = _collect_arxiv_references(
            processed_tex,
            main_path.parent,
            proj_root,
            follow_inputs=not flatten_inputs,
            visited_tex={main_path},
        )
        matching_bbl = main_path.with_suffix(".bbl")
        if matching_bbl.is_file():
            referenced.add(matching_bbl.resolve())
        selected_files = [
            p
            for p in referenced
            if p != main_path and not _is_arxiv_excluded_path(p.relative_to(proj_root), keep_agent_files=keep_agent_files)
        ]
    else:
        selected_files = [
            p
            for p in all_project_files
            if p != main_path and not _is_arxiv_excluded_path(p.relative_to(proj_root), keep_agent_files=keep_agent_files)
        ]

    source_dir = out_root / "source"
    if source_dir.exists():
        shutil.rmtree(source_dir)
    source_dir.mkdir(parents=True, exist_ok=True)

    main_out = source_dir / main_rel
    main_out.parent.mkdir(parents=True, exist_ok=True)
    main_out.write_text(processed_tex, encoding="utf-8")

    selected_set = set(selected_files)
    included_files: list[str] = [main_rel.as_posix()]
    for src_file in sorted(selected_set):
        rel = src_file.relative_to(proj_root)
        dst = source_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst)
        included_files.append(rel.as_posix())

    included_set = set(included_files)
    pruned_files = sorted(
        p.relative_to(proj_root).as_posix()
        for p in all_project_files
        if p.relative_to(proj_root).as_posix() not in included_set
    )

    total_bytes = sum(p.stat().st_size for p in source_dir.rglob("*") if p.is_file())
    total_mb = round(total_bytes / (1024 * 1024), 4)

    warnings: list[str] = []
    errors: list[str] = []
    has_bib = any(name.lower().endswith(".bib") for name in included_files)
    has_bbl = any(name.lower().endswith(".bbl") for name in included_files)
    if has_bib and not has_bbl:
        warnings.append("Detected .bib reference file(s) without a matching .bbl file; arXiv requires precompiled .bbl.")

    if total_mb > max_size_mb:
        errors.append(f"Source package size {total_mb:.2f} MB exceeds max_size_mb limit ({max_size_mb:.2f} MB).")

    targz_path: Path | None = None
    targz_bytes = 0
    if create_targz:
        import tarfile

        targz_path = out_root / "arxiv_submission.tar.gz"
        with tarfile.open(targz_path, "w:gz") as tf:
            for rel_posix in sorted(included_files):
                tf.add(source_dir / rel_posix, arcname=rel_posix)
        targz_bytes = targz_path.stat().st_size

    ok = len(errors) == 0
    manifest: dict[str, Any] = {
        "ok": ok,
        "main_tex": main_rel.as_posix(),
        "source_dir": str(source_dir),
        "targz_path": str(targz_path) if targz_path is not None else None,
        "targz_bytes": targz_bytes,
        "total_bytes": total_bytes,
        "total_mb": total_mb,
        "max_size_mb": max_size_mb,
        "options": {
            "strip_comments": strip_comments,
            "flatten_inputs": flatten_inputs,
            "prune_unused": prune_unused,
            "create_targz": create_targz,
            "keep_agent_files": keep_agent_files,
            "delete_commands": deleted_commands,
        },
        "flattened_files": flattened_files,
        "included_files": sorted(included_files),
        "pruned_files": pruned_files,
        "deleted_commands": deleted_commands,
        "deleted_command_count": deleted_command_count,
        "excluded_agent_files": excluded_agent_files,
        "has_bbl": has_bbl,
        "warnings": warnings,
        "errors": errors,
    }
    manifest_path = out_root / "arxiv_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design LaTeX 论文生成、静态校验、日志诊断与双引擎编译工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate", help="由论文 JSON 生成 main.tex / references.bib / yf-colors.tex")
    p_gen.add_argument("spec", type=Path, help="论文结构化 JSON")
    p_gen.add_argument("--out-dir", type=Path, required=True, help="LaTeX 工程输出目录")
    p_gen.add_argument("--template", choices=TEMPLATES, default="cn-article")
    p_gen.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))

    p_lint = sub.add_parser("lint", help="对已有 .tex 文件执行语法/引用/图路径/三线表静态校验")
    p_lint.add_argument("tex", type=Path)
    p_lint.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")

    p_build = sub.add_parser("build", help="双引擎编译 .tex（优先真编译并诊断日志，支持 --fallback-pdf 与 --visual-audit）")
    p_build.add_argument("tex", type=Path)
    p_build.add_argument("--spec", type=Path, help="配合 --fallback-pdf 使用的原论文 JSON")
    p_build.add_argument("--fallback-pdf", action="store_true")
    p_build.add_argument("--out", type=Path)
    p_build.add_argument("--visual-audit", action="store_true", help="编译成功后对输出 PDF 执行逐页栅格化与灰度视觉审计")
    p_build.add_argument("--max-pages", type=int, default=None, help="可选：校验 Rebuttal PDF 页数上限")
    p_build.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")

    p_diff = sub.add_parser("diff", help="纯 Python 零 Perl 论文修订比对（保护数学公式，输出蓝增红删修订稿与摘要）")
    p_diff.add_argument("old_tex", type=Path, help="旧版 .tex 稿件")
    p_diff.add_argument("new_tex", type=Path, help="新版 .tex 稿件")
    p_diff.add_argument("--out", type=Path, required=True, help="输出带修订标记的 .tex 路径")
    p_diff.add_argument("--compile-pdf", action="store_true", help="调用本地 Tectonic/XeLaTeX 直接编译为修订稿 PDF")
    p_diff.add_argument("--report-json", type=Path, default=None, help="可选：输出按章节统计的变更摘要 JSON")
    p_diff.add_argument("--report-md", type=Path, default=None, help="可选：输出按章节统计的 Markdown 变更清单")

    p_arxiv = sub.add_parser("arxiv-pack", help="打包洁净 arXiv 源码归档（展平 \\input、剥离注释、裁剪冗余并输出 .tar.gz）")
    p_arxiv.add_argument("project_dir", type=Path, help="LaTeX 工程根目录")
    p_arxiv.add_argument("--out-dir", "--out", dest="out_dir", type=Path, required=True, help="归档输出目录")
    p_arxiv.add_argument("--main-tex", default="main.tex", help="主入口 .tex 文件（默认 main.tex）")
    p_arxiv.add_argument("--no-strip-comments", action="store_true", help="保留普通 %% 注释")
    p_arxiv.add_argument("--no-flatten", action="store_true", help="不展平 \\input/\\include")
    p_arxiv.add_argument("--no-prune", action="store_true", help="不裁剪未引用资源（仍过滤 .git 与构建缓存）")
    p_arxiv.add_argument("--no-targz", action="store_true", help="仅输出洁净 source/ 目录，不生成 .tar.gz")
    p_arxiv.add_argument("--max-size-mb", type=float, default=50.0, help="源码体积上限 MB（默认 50.0）")
    p_arxiv.add_argument("--keep-agent-files", action="store_true", help="保留 .claude/.cursor/CLAUDE.md 等 Agent/IDE 配置文件")
    p_arxiv.add_argument("--delete-commands", default="", help="可选：逗号分隔的待删除 LaTeX 命令名（如 todo,note,fixme）")

    from _supplementary_builder import register_supplementary_subparser, run_supplementary_cli

    register_supplementary_subparser(sub)
    args = parser.parse_args(argv)
    if args.cmd == "supplementary":
        return run_supplementary_cli(args)
    if args.cmd == "generate":
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = generate_latex_project(spec, args.out_dir, template=args.template, palette_name=args.palette)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "lint":
        res = lint_latex(args.tex, sarif_out=args.sarif)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "build":
        res = compile_latex(
            args.tex,
            spec_path=args.spec,
            fallback_pdf=args.fallback_pdf,
            out_pdf=args.out,
            visual_audit=args.visual_audit,
            max_pages=args.max_pages,
            sarif_out=args.sarif,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "arxiv-pack":
        res = build_arxiv_package(
            args.project_dir,
            args.out_dir,
            main_tex=args.main_tex,
            strip_comments=not args.no_strip_comments,
            flatten_inputs=not args.no_flatten,
            prune_unused=not args.no_prune,
            create_targz=not args.no_targz,
            max_size_mb=args.max_size_mb,
            keep_agent_files=args.keep_agent_files,
            delete_commands=tuple(c.strip() for c in str(args.delete_commands or "").split(",") if c.strip()),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "diff":
        import _revision_diff

        res = _revision_diff.diff_latex_files(
            args.old_tex,
            args.new_tex,
            args.out,
            compile_pdf=args.compile_pdf,
            report_json=args.report_json,
            report_md=args.report_md,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
