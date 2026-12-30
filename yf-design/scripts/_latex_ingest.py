"""纯标准库 LaTeX (.tex) 反向导入为规范 Markdown 引擎（yf-design v5.42.0）。"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any


_BLOCK_MATH_ENVS = ("equation", "align", "gather", "multline", "cases")
_INPUT_CMD_RE = re.compile(r"\\(input|include)\s*\{([^}]+)\}")
_SECTION_CMD_RE = re.compile(r"\\(subsubsection|subsection|section)(\*?)(?=\s*[\[{])")
_INLINE_STYLE_CMDS = {
    "textbf": ("**", "**"),
    "emph": ("*", "*"),
    "textit": ("*", "*"),
    "texttt": ("`", "`"),
}
_CITE_CMD_RE = re.compile(r"\\(citep|citet|citeauthor|citealp|citealt|autocite|parencite|textcite|cite)\*?(?=\s*[\[{])")
_ESCAPED_TEXT_CHARS = {
    "%": "%",
    "&": "&",
    "$": "$",
    "_": "_",
    "#": "#",
    "{": "{",
    "}": "}",
}


def _strip_latex_comments(text: str) -> str:
    """移除 LaTeX 行内注释，严格保护转义 `\\%`（仅当 `%` 前反斜杠为偶数个时视为注释起点）。"""
    out_lines: list[str] = []
    for line in text.splitlines():
        bs_count = 0
        cut_idx: int | None = None
        for idx, ch in enumerate(line):
            if ch == "\\":
                bs_count += 1
            elif ch == "%":
                if bs_count % 2 == 0:
                    cut_idx = idx
                    break
                bs_count = 0
            else:
                bs_count = 0
        out_lines.append(line if cut_idx is None else line[:cut_idx])
    return "\n".join(out_lines)


def _read_braced_arg(text: str, pos: int) -> tuple[str, int] | None:
    """从 `pos` 起跳过空白并解析一段平衡花括号 `{...}` 参数，返回 `(内容, 结束下标)`。"""
    n = len(text)
    i = pos
    while i < n and text[i] in " \t\r\n":
        i += 1
    if i >= n or text[i] != "{":
        return None
    depth = 0
    start = i + 1
    i += 1
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            if depth == 0:
                return text[start:i], i + 1
            depth -= 1
        i += 1
    return None


def _read_optional_arg(text: str, pos: int) -> tuple[str, int] | None:
    """从 `pos` 起跳过空白并解析一段可选方括号 `[...]` 参数。"""
    n = len(text)
    i = pos
    while i < n and text[i] in " \t\r\n":
        i += 1
    if i >= n or text[i] != "[":
        return None
    brace_depth = 0
    bracket_depth = 0
    start = i + 1
    i += 1
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            brace_depth += 1
        elif ch == "}" and brace_depth > 0:
            brace_depth -= 1
        elif ch == "[" and brace_depth == 0:
            bracket_depth += 1
        elif ch == "]" and brace_depth == 0:
            if bracket_depth == 0:
                return text[start:i], i + 1
            bracket_depth -= 1
        i += 1
    return None


def _extract_cmd_arg(text: str, cmd: str, *, allow_opt: bool = True) -> str | None:
    """提取首个 `\\cmd[opt]{arg}` 的必填花括号内容。"""
    pat = re.compile(rf"\\{re.escape(cmd)}(?![A-Za-z])")
    m = pat.search(text)
    if not m:
        return None
    pos = m.end()
    if allow_opt:
        opt = _read_optional_arg(text, pos)
        if opt is not None:
            pos = opt[1]
    res = _read_braced_arg(text, pos)
    return res[0] if res is not None else None


def _extract_all_cmd_args(text: str, cmd: str, *, allow_opt: bool = True) -> list[str]:
    """提取所有 `\\cmd[opt]{arg}` 的必填花括号内容。"""
    results: list[str] = []
    pat = re.compile(rf"\\{re.escape(cmd)}(?![A-Za-z])")
    pos = 0
    while True:
        m = pat.search(text, pos)
        if not m:
            break
        cur = m.end()
        if allow_opt:
            opt = _read_optional_arg(text, cur)
            if opt is not None:
                cur = opt[1]
        res = _read_braced_arg(text, cur)
        if res is None:
            pos = m.end()
            continue
        results.append(res[0])
        pos = res[1]
    return results


def _strip_cmd_with_arg(text: str, cmd: str) -> str:
    """移除 `\\cmd{...}` 及其平衡花括号参数。"""
    pat = re.compile(rf"\\{re.escape(cmd)}(?![A-Za-z])")
    out: list[str] = []
    pos = 0
    while True:
        m = pat.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos : m.start()])
        cur = m.end()
        opt = _read_optional_arg(text, cur)
        if opt is not None:
            cur = opt[1]
        res = _read_braced_arg(text, cur)
        pos = res[1] if res is not None else m.end()
    return "".join(out)


def _is_within_dir(target: Path, base_dir: Path) -> bool:
    try:
        target.resolve().relative_to(base_dir.resolve())
        return True
    except ValueError:
        return False


def _flatten_inputs(
    text: str,
    *,
    current_file: Path,
    base_dir: Path,
    depth: int,
    max_depth: int,
    active_stack: tuple[Path, ...],
    warnings: list[str],
    stats: dict[str, int],
) -> str:
    """安全地递归展平 `\\input{...}` 与 `\\include{...}`，拦截路径穿越、循环包含与超深递归。"""
    cleaned = _strip_latex_comments(text)

    def _replace(match: re.Match[str]) -> str:
        cmd = match.group(1)
        raw_target = match.group(2).strip().strip('"').strip("'")
        if not raw_target:
            return ""
        candidate_rel = Path(raw_target)
        if candidate_rel.suffix == "":
            candidate_rel = candidate_rel.with_suffix(".tex")

        if candidate_rel.is_absolute():
            warnings.append(f"拦截绝对路径 \\{cmd}{{{raw_target}}}（越界访问被拒绝）")
            return ""

        resolved = (current_file.parent / candidate_rel).resolve()
        if not _is_within_dir(resolved, base_dir):
            warnings.append(f"拦截越界路径穿越 \\{cmd}{{{raw_target}}}（超出主文件目录）")
            return ""

        if resolved in active_stack:
            warnings.append(f"拦截循环包含 \\{cmd}{{{raw_target}}}（检测到包含环路）")
            return ""

        if depth >= max_depth:
            warnings.append(f"拦截超深包含 \\{cmd}{{{raw_target}}}（超过 max_depth={max_depth}）")
            return ""

        if not resolved.is_file():
            warnings.append(f"未找到被包含文件 \\{cmd}{{{raw_target}}}")
            return ""

        sub_text = resolved.read_text(encoding="utf-8-sig", errors="replace")
        stats["inputs_resolved"] += 1
        expanded = _flatten_inputs(
            sub_text,
            current_file=resolved,
            base_dir=base_dir,
            depth=depth + 1,
            max_depth=max_depth,
            active_stack=active_stack + (resolved,),
            warnings=warnings,
            stats=stats,
        )
        return f"\n\n{expanded}\n\n" if cmd == "include" else expanded

    return _INPUT_CMD_RE.sub(_replace, cleaned)


def _yaml_scalar(value: str) -> str:
    clean = re.sub(r"\s+", " ", str(value)).strip()
    if not clean:
        return '""'
    if any(ch in clean for ch in (":", "#", '"', "'", "[", "]", "{", "}", ",")):
        escaped = clean.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return clean


def _build_frontmatter(meta: dict[str, Any]) -> str:
    lines = ["---"]
    title = str(meta.get("title") or "").strip()
    if title:
        lines.append(f"title: {_yaml_scalar(title)}")
    authors = meta.get("authors") or []
    if authors:
        lines.append("authors:")
        for author in authors:
            lines.append(f"  - {_yaml_scalar(str(author))}")
    date = str(meta.get("date") or "").strip()
    if date:
        lines.append(f"date: {_yaml_scalar(date)}")
    abstract = str(meta.get("abstract") or "").strip()
    if abstract:
        lines.append(f"abstract: {_yaml_scalar(abstract)}")
    keywords = meta.get("keywords") or []
    if keywords:
        lines.append("keywords:")
        for kw in keywords:
            lines.append(f"  - {_yaml_scalar(str(kw))}")
    bib = meta.get("bibliography")
    if isinstance(bib, list) and bib:
        if len(bib) == 1:
            lines.append(f"bibliography: {_yaml_scalar(str(bib[0]))}")
        else:
            lines.append("bibliography:")
            for item in bib:
                lines.append(f"  - {_yaml_scalar(str(item))}")
    elif isinstance(bib, str) and bib.strip():
        lines.append(f"bibliography: {_yaml_scalar(bib)}")
    lines.extend([
        "template: cn-paper",
        "latex_template: cn-article",
        "palette: academic-paper",
        "---",
    ])
    return "\n".join(lines)


def _clean_plain_meta(raw: str) -> str:
    s = _strip_cmd_with_arg(raw, "thanks")
    s = _strip_cmd_with_arg(s, "footnote")
    s = _strip_cmd_with_arg(s, "inst")
    s = _strip_cmd_with_arg(s, "affil")
    s = re.sub(r"\\\\(?:\[[^\]]*\])?", " ", s)
    s = _convert_inline_text(s, footnotes=None, stats=None)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _parse_authors(raw_author: str) -> list[str]:
    s = _strip_cmd_with_arg(raw_author, "thanks")
    s = _strip_cmd_with_arg(s, "inst")
    s = _strip_cmd_with_arg(s, "affil")
    s = _strip_cmd_with_arg(s, "email")
    s = re.sub(r"\$\^\{?[^}]*\}?\$", "", s)
    parts = re.split(r"\\and\b|\\\\(?:\[[^\]]*\])?", s)
    authors: list[str] = []
    for part in parts:
        clean = _clean_plain_meta(part)
        if clean:
            authors.append(clean)
    return authors


def _find_env_blocks(text: str, env_names: tuple[str, ...]) -> list[tuple[int, int, str, str]]:
    """查找指定环境的顶层区间，返回 `(start, end, env_name_with_star, inner_body)`。"""
    joined = "|".join(re.escape(e) for e in env_names)
    begin_re = re.compile(rf"\\begin\{{({joined})(\*?)\}}")
    spans: list[tuple[int, int, str, str]] = []
    pos = 0
    while True:
        m = begin_re.search(text, pos)
        if not m:
            break
        env_base = m.group(1)
        env_full = env_base + m.group(2)
        end_pat = re.compile(rf"\\end\{{{re.escape(env_full)}\}}")
        m_end = end_pat.search(text, m.end())
        if not m_end:
            pos = m.end()
            continue
        spans.append((m.start(), m_end.end(), env_full, text[m.end() : m_end.start()]))
        pos = m_end.end()
    return spans


def _normalize_block_math_inner(env_full: str, inner: str) -> str:
    env_base = env_full.rstrip("*")
    body = inner.strip()
    if env_base == "align":
        return f"\\begin{{aligned}}\n{body}\n\\end{{aligned}}"
    if env_base == "gather":
        return f"\\begin{{gathered}}\n{body}\n\\end{{gathered}}"
    if env_base == "cases":
        return f"\\begin{{cases}}\n{body}\n\\end{{cases}}"
    return body


def _split_row_unescaped_amp(row: str) -> list[str]:
    cells: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(row)
    while i < n:
        ch = row[i]
        if ch == "\\" and i + 1 < n:
            if row[i + 1] == "&":
                buf.append("&")
                i += 2
                continue
            buf.append(ch)
            buf.append(row[i + 1])
            i += 2
            continue
        if ch == "{":
            depth += 1
            buf.append(ch)
        elif ch == "}" and depth > 0:
            depth -= 1
            buf.append(ch)
        elif ch == "&" and depth == 0:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def _split_latex_rows(tabular_body: str) -> list[str]:
    rows: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(tabular_body)
    while i < n:
        ch = tabular_body[i]
        if ch == "{" and (i == 0 or tabular_body[i - 1] != "\\"):
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch == "}" and (i == 0 or tabular_body[i - 1] != "\\") and depth > 0:
            depth -= 1
            buf.append(ch)
            i += 1
            continue
        if depth == 0 and ch == "\\" and i + 1 < n and tabular_body[i + 1] == "\\":
            rows.append("".join(buf).strip())
            buf = []
            i += 2
            opt = _read_optional_arg(tabular_body, i)
            if opt is not None:
                i = opt[1]
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        rows.append(tail)
    return rows


def _clean_table_cell(raw_cell: str, footnotes: list[str] | None, stats: dict[str, int] | None) -> str:
    s = raw_cell.strip()
    for _ in range(3):
        m_mc = re.search(r"\\multicolumn\s*\{[^}]*\}\s*\{[^}]*\}\s*", s)
        if m_mc:
            arg = _read_braced_arg(s, m_mc.end())
            if arg is not None:
                s = s[: m_mc.start()] + arg[0] + s[arg[1] :]
                continue
        m_mr = re.search(r"\\multirow\s*\{[^}]*\}\s*\{[^}]*\}\s*", s)
        if m_mr:
            arg = _read_braced_arg(s, m_mr.end())
            if arg is not None:
                s = s[: m_mr.start()] + arg[0] + s[arg[1] :]
                continue
        break
    for cmd in ("textbf", "emph", "textit", "texttt", "textrm", "textsf"):
        pat = re.compile(rf"\\{cmd}(?![A-Za-z])")
        while True:
            m = pat.search(s)
            if not m:
                break
            arg = _read_braced_arg(s, m.end())
            if arg is None:
                break
            s = s[: m.start()] + arg[0] + s[arg[1] :]
    s = _convert_inline_text(s, footnotes=footnotes, stats=stats)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.replace("|", r"\|")
    return s


def _convert_table_env(
    table_body: str,
    *,
    table_idx: int,
    footnotes: list[str],
    stats: dict[str, int],
) -> str:
    caption_raw = _extract_cmd_arg(table_body, "caption")
    label_raw = _extract_cmd_arg(table_body, "label", allow_opt=False)
    tab_spans = _find_env_blocks(table_body, ("tabular", "tabularx"))
    if not tab_spans:
        return ""
    tab_inner = tab_spans[0][3]
    tab_start = 0
    if tab_spans[0][2].startswith("tabularx"):
        w_arg = _read_braced_arg(tab_inner, tab_start)
        if w_arg is not None:
            tab_start = w_arg[1]
    opt_pos = _read_optional_arg(tab_inner, tab_start)
    if opt_pos is not None:
        tab_start = opt_pos[1]
    col_spec = _read_braced_arg(tab_inner, tab_start)
    if col_spec is not None:
        tab_inner = tab_inner[col_spec[1] :]

    raw_rows = _split_latex_rows(tab_inner)
    parsed_rows: list[list[str]] = []
    for raw_r in raw_rows:
        r = raw_r
        r = re.sub(r"\\cmidrule(?:\([^)]*\))?\{[^}]*\}", "", r)
        r = re.sub(r"\\cline\{[^}]*\}", "", r)
        r = re.sub(r"\\addlinespace(?:\[[^\]]*\])?", "", r)
        r = re.sub(r"\\(?:toprule|midrule|bottomrule|hline|endhead|endfirsthead|endfoot|endlastfoot)(?![A-Za-z])", "", r)
        r = r.strip()
        if not r or "&" not in r:
            continue
        cells = [_clean_table_cell(c, footnotes, stats) for c in _split_row_unescaped_amp(r)]
        if any(cells):
            parsed_rows.append(cells)

    if not parsed_rows:
        return ""

    ncols = max(len(r) for r in parsed_rows)
    padded = [r + [""] * (ncols - len(r)) for r in parsed_rows]
    headers = padded[0]
    data_rows = padded[1:]

    lines: list[str] = []
    if caption_raw:
        cap_clean = _convert_inline_text(caption_raw, footnotes=footnotes, stats=stats)
        cap_clean = re.sub(r"\s+", " ", cap_clean).strip()
        lbl_suffix = f" {{#{label_raw.strip()}}}" if label_raw and label_raw.strip() else ""
        lines.append(f"**表 {table_idx} {cap_clean}**{lbl_suffix}")
        lines.append("")

    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join("---" for _ in range(ncols)) + " |")
    for row in data_rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _convert_figure_env(
    fig_body: str,
    *,
    footnotes: list[str],
    stats: dict[str, int],
) -> str:
    caption_raw = _extract_cmd_arg(fig_body, "caption") or ""
    label_raw = _extract_cmd_arg(fig_body, "label", allow_opt=False)
    img_paths = _extract_all_cmd_args(fig_body, "includegraphics", allow_opt=True)
    if not img_paths:
        return ""
    cap_clean = _convert_inline_text(caption_raw, footnotes=footnotes, stats=stats)
    cap_clean = re.sub(r"\s+", " ", cap_clean).strip()
    lbl_suffix = f"{{#{label_raw.strip()}}}" if label_raw and label_raw.strip() else ""
    if len(img_paths) == 1:
        return f"![{cap_clean}]({img_paths[0].strip()}){lbl_suffix}"
    out = [f"![{cap_clean or f'图 {i + 1}'}]({p.strip()})" for i, p in enumerate(img_paths)]
    return "\n\n".join(out)


def _convert_inline_text(
    text: str,
    *,
    footnotes: list[str] | None,
    stats: dict[str, int] | None,
) -> str:
    """将行内 LaTeX 语义命令转换为规范 Markdown，保护行内数学 `$...$` 与 `\\(...\\)`。"""
    math_slots: list[str] = []

    def _stash_math(expr: str) -> str:
        tok = f"\x00INLINEMATH{len(math_slots)}\x00"
        math_slots.append(expr)
        return tok

    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n and text[i + 1] == "(":
            end_i = text.find(r"\)", i + 2)
            if end_i != -1:
                out.append(_stash_math(text[i : end_i + 2]))
                i = end_i + 2
                continue
        if text[i] == "$":
            if i > 0 and text[i - 1] == "\\":
                out.append("$")
                i += 1
                continue
            if i + 1 < n and text[i + 1] == "$":
                out.append("$$")
                i += 2
                continue
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "$":
                    break
                j += 1
            if j < n and text[j] == "$":
                out.append(_stash_math(text[i : j + 1]))
                i = j + 1
                continue
        out.append(text[i])
        i += 1
    s = "".join(out)

    # \href{url}{text}
    href_re = re.compile(r"\\href(?![A-Za-z])")
    while True:
        m = href_re.search(s)
        if not m:
            break
        u = _read_braced_arg(s, m.end())
        if u is None:
            break
        t = _read_braced_arg(s, u[1])
        if t is None:
            break
        label = _convert_inline_text(t[0], footnotes=footnotes, stats=stats)
        s = s[: m.start()] + f"[{label}]({u[0].strip()})" + s[t[1] :]

    # \url{url}
    url_re = re.compile(r"\\url(?![A-Za-z])")
    while True:
        m = url_re.search(s)
        if not m:
            break
        u = _read_braced_arg(s, m.end())
        if u is None:
            break
        s = s[: m.start()] + f"<{u[0].strip()}>" + s[u[1] :]

    # \footnote{...}
    fn_re = re.compile(r"\\footnote(?![A-Za-z])")
    while True:
        m = fn_re.search(s)
        if not m:
            break
        opt = _read_optional_arg(s, m.end())
        cur = opt[1] if opt is not None else m.end()
        arg = _read_braced_arg(s, cur)
        if arg is None:
            break
        if footnotes is not None:
            fn_body = _convert_inline_text(arg[0], footnotes=None, stats=stats)
            fn_body = re.sub(r"\s+", " ", fn_body).strip()
            fn_idx = len(footnotes) + 1
            footnotes.append(fn_body)
            s = s[: m.start()] + f"[^{fn_idx}]" + s[arg[1] :]
        else:
            s = s[: m.start()] + s[arg[1] :]

    # \cite / \citep / \citet 等
    while True:
        m = _CITE_CMD_RE.search(s)
        if not m:
            break
        cur = m.end()
        for _ in range(2):
            opt = _read_optional_arg(s, cur)
            if opt is not None:
                cur = opt[1]
        arg = _read_braced_arg(s, cur)
        if arg is None:
            break
        keys = [k.strip() for k in arg[0].split(",") if k.strip()]
        if stats is not None:
            stats["citations"] += len(keys)
        cite_md = "[@" + "; @".join(keys) + "]" if keys else ""
        s = s[: m.start()] + cite_md + s[arg[1] :]

    # \textbf / \emph / \textit / \texttt
    for cmd, (pre, post) in _INLINE_STYLE_CMDS.items():
        pat = re.compile(rf"\\{cmd}(?![A-Za-z])")
        while True:
            m = pat.search(s)
            if not m:
                break
            arg = _read_braced_arg(s, m.end())
            if arg is None:
                break
            inner = _convert_inline_text(arg[0], footnotes=footnotes, stats=stats)
            s = s[: m.start()] + f"{pre}{inner}{post}" + s[arg[1] :]

    # 剥离无害格式/标签指令
    s = _strip_cmd_with_arg(s, "label")
    s = re.sub(
        r"\\(?:centering|noindent|smallskip|medskip|bigskip|newpage|clearpage|maketitle|tableofcontents|par)(?![A-Za-z])",
        "",
        s,
    )

    # 还原常见转义符号与 ~ 空白
    def _unescape(m_esc: re.Match[str]) -> str:
        ch = m_esc.group(1)
        return _ESCAPED_TEXT_CHARS.get(ch, m_esc.group(0))

    s = re.sub(r"\\([%&$_\#{}])", _unescape, s)
    s = s.replace("~", " ")

    # 还原行内数学占位符
    for idx, expr in enumerate(math_slots):
        s = s.replace(f"\x00INLINEMATH{idx}\x00", expr)
    return s


def _resolve_bib_files(
    preamble_and_body: str,
    *,
    base_dir: Path,
    warnings: list[str],
) -> list[str]:
    bib_candidates: list[str] = []
    for raw in _extract_all_cmd_args(preamble_and_body, "bibliography", allow_opt=False):
        for item in raw.split(","):
            name = item.strip()
            if name:
                bib_candidates.append(name)
    for raw in _extract_all_cmd_args(preamble_and_body, "addbibresource", allow_opt=True):
        name = raw.strip()
        if name:
            bib_candidates.append(name)

    resolved_bibs: list[str] = []
    seen: set[str] = set()
    for cand in bib_candidates:
        p = Path(cand)
        if p.suffix == "":
            p = p.with_suffix(".bib")
        if p.is_absolute():
            warnings.append(f"跳过越界绝对路径参考文献：{cand}")
            continue
        target = (base_dir / p).resolve()
        if not _is_within_dir(target, base_dir):
            warnings.append(f"跳过越界参考文献路径：{cand}")
            continue
        if target.is_file():
            rel = target.relative_to(base_dir.resolve()).as_posix()
            if rel not in seen:
                seen.add(rel)
                resolved_bibs.append(rel)
        else:
            warnings.append(f"未找到引用的参考文献文件：{p.as_posix()}")
    return resolved_bibs


def import_latex_to_markdown(
    tex_path: str | Path,
    out_md: str | Path | None = None,
    *,
    resolve_inputs: bool = True,
    max_depth: int = 5,
) -> dict[str, Any]:
    """将 LaTeX (.tex) 论文反向导入为带 YAML frontmatter 的规范 Markdown。"""
    src_tex = Path(tex_path).resolve()
    if not src_tex.is_file():
        raise FileNotFoundError(f"LaTeX 源文件不存在：{src_tex}")

    dst_md = Path(out_md).resolve() if out_md is not None else src_tex.with_suffix(".md")
    dst_md.parent.mkdir(parents=True, exist_ok=True)
    base_dir = src_tex.parent

    warnings: list[str] = []
    stats: dict[str, int] = {
        "sections": 0,
        "equations": 0,
        "tables": 0,
        "figures": 0,
        "citations": 0,
        "inputs_resolved": 0,
    }

    raw_text = src_tex.read_text(encoding="utf-8-sig", errors="replace")
    if resolve_inputs:
        full_text = _flatten_inputs(
            raw_text,
            current_file=src_tex,
            base_dir=base_dir,
            depth=0,
            max_depth=max_depth,
            active_stack=(src_tex,),
            warnings=warnings,
            stats=stats,
        )
    else:
        full_text = _strip_latex_comments(raw_text)

    # 分离导言区与正文
    m_begin_doc = re.search(r"\\begin\{document\}", full_text)
    m_end_doc = re.search(r"\\end\{document\}", full_text)
    if m_begin_doc:
        preamble = full_text[: m_begin_doc.start()]
        body = full_text[m_begin_doc.end() : m_end_doc.start() if m_end_doc else len(full_text)]
    else:
        preamble = ""
        body = full_text

    # 提取元数据
    raw_title = _extract_cmd_arg(preamble, "title") or _extract_cmd_arg(body, "title") or ""
    title = _clean_plain_meta(raw_title) if raw_title else src_tex.stem

    raw_author = _extract_cmd_arg(preamble, "author") or _extract_cmd_arg(body, "author") or ""
    authors = _parse_authors(raw_author) if raw_author else []

    raw_date = _extract_cmd_arg(preamble, "date") or _extract_cmd_arg(body, "date") or ""
    date_val = "" if raw_date.strip() == r"\today" else _clean_plain_meta(raw_date)

    # 提取 abstract
    abstract = ""
    abs_spans = _find_env_blocks(body, ("abstract",))
    if abs_spans:
        abs_raw = abs_spans[0][3]
        abstract = re.sub(r"\s+", " ", _convert_inline_text(abs_raw, footnotes=None, stats=None)).strip()
        s_a, e_a = abs_spans[0][0], abs_spans[0][1]
        body = body[:s_a] + "\n\n" + body[e_a:]

    # 提取 keywords（支持 \keywords{...} 或 \textbf{关键词}[:：]...）
    keywords: list[str] = []
    kw_raw = _extract_cmd_arg(preamble, "keywords") or _extract_cmd_arg(body, "keywords")
    if kw_raw:
        keywords = [
            re.sub(r"\s+", " ", _convert_inline_text(k, footnotes=None, stats=None)).strip()
            for k in re.split(r"[,;，；]|\\and\b|\\sep\b", kw_raw)
            if k.strip()
        ]
        body = _strip_cmd_with_arg(body, "keywords")
    else:
        m_kw_line = re.search(r"\\textbf\{\s*(?:关键词|Keywords?)\s*[:：]?\s*\}\s*[:：]?\s*(.+)", body)
        if m_kw_line:
            kw_line_text = m_kw_line.group(1).strip()
            keywords = [
                re.sub(r"\s+", " ", _convert_inline_text(k, footnotes=None, stats=None)).strip()
                for k in re.split(r"[,;，；]", kw_line_text)
                if k.strip()
            ]
            body = body[: m_kw_line.start()] + body[m_kw_line.end() :]

    bib_files = _resolve_bib_files(full_text, base_dir=base_dir, warnings=warnings)

    meta: dict[str, Any] = {"title": title}
    if authors:
        meta["authors"] = authors
    if date_val:
        meta["date"] = date_val
    if abstract:
        meta["abstract"] = abstract
    if keywords:
        meta["keywords"] = keywords
    if bib_files:
        meta["bibliography"] = bib_files[0] if len(bib_files) == 1 else bib_files

    body = _strip_cmd_with_arg(body, "bibliography")
    body = _strip_cmd_with_arg(body, "bibliographystyle")
    body = _strip_cmd_with_arg(body, "addbibresource")
    body = re.sub(r"\\printbibliography(?:\[[^\]]*\])?", "", body)

    footnotes: list[str] = []
    block_slots: list[str] = []

    def _stash_block(content: str) -> str:
        tok = f"\x00BLOCKITEM{len(block_slots)}\x00"
        block_slots.append(content)
        return f"\n\n{tok}\n\n"

    # 1. 转换表格环境
    for start, end, _, inner in reversed(_find_env_blocks(body, ("table", "table*"))):
        stats["tables"] += 1
        md_tbl = _convert_table_env(inner, table_idx=stats["tables"], footnotes=footnotes, stats=stats)
        body = body[:start] + (_stash_block(md_tbl) if md_tbl else "") + body[end:]
    if stats["tables"] > 1:
        order_tbl_idx = 0
        for m_tok in re.finditer(r"\x00BLOCKITEM(\d+)\x00", body):
            bi = int(m_tok.group(1))
            if block_slots[bi].startswith("**表 "):
                order_tbl_idx += 1
                block_slots[bi] = re.sub(r"^\*\*表 \d+", f"**表 {order_tbl_idx}", block_slots[bi], count=1)

    # 2. 转换图片环境
    for start, end, _, inner in reversed(_find_env_blocks(body, ("figure", "figure*"))):
        md_fig = _convert_figure_env(inner, footnotes=footnotes, stats=stats)
        if md_fig:
            stats["figures"] += 1
            body = body[:start] + _stash_block(md_fig) + body[end:]
        else:
            body = body[:start] + body[end:]

    # 3. 转换块级数学环境（equation/align/gather/multline/cases 及带星号变体）
    eq_envs_all = tuple(f"{e}{st}" for e in _BLOCK_MATH_ENVS for st in ("", "*"))
    for start, end, env_full, inner in reversed(_find_env_blocks(body, eq_envs_all)):
        norm_inner = _normalize_block_math_inner(env_full, inner)
        stats["equations"] += 1
        md_eq = f"$$\n{norm_inner}\n$$"
        body = body[:start] + _stash_block(md_eq) + body[end:]

    # 4. 转换 \[ ... \]
    def _replace_bracket_math(m_bm: re.Match[str]) -> str:
        inner = m_bm.group(1).strip()
        if not inner:
            return ""
        stats["equations"] += 1
        return _stash_block(f"$$\n{inner}\n$$")

    body = re.sub(r"\\\[(.+?)\\\]", _replace_bracket_math, body, flags=re.DOTALL)

    # 5. 转换独立 $$ ... $$
    def _replace_ddollar_math(m_dd: re.Match[str]) -> str:
        inner = m_dd.group(1).strip()
        if not inner:
            return ""
        stats["equations"] += 1
        return _stash_block(f"$$\n{inner}\n$$")

    body = re.sub(r"\$\$(.+?)\$\$", _replace_ddollar_math, body, flags=re.DOTALL)

    # 6. 转换章节标题 \section*? / \subsection*? / \subsubsection*?
    level_map = {"section": "##", "subsection": "###", "subsubsection": "####"}
    sec_out: list[str] = []
    pos = 0
    while True:
        m_sec = _SECTION_CMD_RE.search(body, pos)
        if not m_sec:
            sec_out.append(body[pos:])
            break
        sec_out.append(body[pos : m_sec.start()])
        cmd_name = m_sec.group(1)
        cur = m_sec.end()
        opt = _read_optional_arg(body, cur)
        if opt is not None:
            cur = opt[1]
        arg = _read_braced_arg(body, cur)
        if arg is None:
            sec_out.append(m_sec.group(0))
            pos = m_sec.end()
            continue
        heading_text = _convert_inline_text(arg[0], footnotes=footnotes, stats=stats)
        heading_text = re.sub(r"\s+", " ", heading_text).strip()
        stats["sections"] += 1
        sec_out.append(f"\n\n{level_map[cmd_name]} {heading_text}\n\n")
        pos = arg[1]
    body = "".join(sec_out)

    # 7. 转换正文行内语义
    body = _convert_inline_text(body, footnotes=footnotes, stats=stats)

    # 8. 还原块级占位符
    for idx, blk in enumerate(block_slots):
        body = body.replace(f"\x00BLOCKITEM{idx}\x00", blk)

    # 9. 规整空行并附加脚注定义
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    if footnotes:
        fn_block = "\n".join(f"[^{i + 1}]: {fn}" for i, fn in enumerate(footnotes))
        body = f"{body}\n\n{fn_block}" if body else fn_block

    frontmatter = _build_frontmatter(meta)
    md_text = frontmatter + (f"\n\n{body}\n" if body else "\n")
    dst_md.write_text(md_text, encoding="utf-8")

    return {
        "status": "ok",
        "ok": True,
        "source": str(src_tex),
        "output": str(dst_md),
        "markdown": md_text,
        "meta": meta,
        "stats": stats,
        "warnings": warnings,
    }
