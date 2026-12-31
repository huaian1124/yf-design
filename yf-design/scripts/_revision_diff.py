"""yf-design v5.44.0 Pillar 1: Pure-Python Manuscript Diff Engine (MIT, zero Perl, zero new deps).

Provides:
- LaTeX diff: `diff_latex_source`, `diff_latex_files`
  Protects math ($...$, $$...$$, \\[...\\], \\(...\\), equation/align/gather),
  \\cite/\\ref/\\label, table/figure/tabular environments, and \\section/\\subsection
  commands; diffs prose tokens (English words + CJK chars) via difflib.SequenceMatcher;
  injects \\yfadd (blue underline) and \\yfdel (dark red strikethrough) without duplicate
  xcolor/ulem package conflicts; optionally compiles via Tectonic and writes section-grouped
  JSON/Markdown summary reports.
- DOCX diff: `diff_docx_files`
  Aligns paragraphs via SequenceMatcher and emits native OOXML <w:ins>/<w:del>/<w:delText>
  on a copy without mutating source files or corrupting OMML math nodes (<m:oMath>/<m:oMathPara>)
  or drawing elements.
- Standalone CLI: `latex` and `docx` subcommands.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

YF_ADD_HEX = "1D4ED8"
YF_DEL_HEX = "B91C1C"

OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE_ATTR = "{http://www.w3.org/XML/1998/namespace}space"

_BLOCK_ENVS = (
    "equation",
    "equation*",
    "align",
    "align*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "eqnarray",
    "eqnarray*",
    "table",
    "table*",
    "figure",
    "figure*",
    "tabular",
    "tabular*",
)

_SECTION_CMDS = ("chapter", "section", "subsection", "subsubsection")
_INLINE_PROTECT_CMDS = (
    "cite",
    "citet",
    "citep",
    "citeauthor",
    "citeyear",
    "ref",
    "eqref",
    "autoref",
    "pageref",
    "label",
)

_PROSE_TOKEN_RE = re.compile(
    r"[\u4e00-\u9fff\u3400-\u4dbf]"
    r"|[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*"
    r"|\s+"
    r"|."
)

_UNCOMMENTED_PKG_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _strip_latex_comments(text: str) -> str:
    """Return text with unescaped % line comments removed (used for preamble package detection)."""
    lines: list[str] = []
    for line in text.splitlines():
        i = 0
        out_end = len(line)
        while i < len(line):
            ch = line[i]
            if ch == "\\":
                i += 2
                continue
            if ch == "%":
                out_end = i
                break
            i += 1
        lines.append(line[:out_end])
    return "\n".join(lines)


def _preamble_has_package(preamble: str, pkg_name: str) -> bool:
    pat = _UNCOMMENTED_PKG_RE_CACHE.get(pkg_name)
    if pat is None:
        pat = re.compile(
            rf"\\usepackage\s*(?:\[[^\]]*\])?\s*\{{[^}}]*\b{re.escape(pkg_name)}\b[^}}]*\}}"
        )
        _UNCOMMENTED_PKG_RE_CACHE[pkg_name] = pat
    return bool(pat.search(_strip_latex_comments(preamble)))


def _split_latex_document(tex: str) -> tuple[str, str, str]:
    """Split LaTeX source into (preamble, body, postamble).

    If \\begin{document} is absent, returns ("", tex, "").
    """
    begin_match = re.search(r"\\begin\{document\}", tex)
    if not begin_match:
        return "", tex, ""
    preamble = tex[: begin_match.start()]
    rest = tex[begin_match.end() :]
    end_match = re.search(r"\\end\{document\}", rest)
    if not end_match:
        return preamble, rest, ""
    body = rest[: end_match.start()]
    postamble = rest[end_match.end() :]
    return preamble, body, postamble


def _inject_diff_macros(preamble: str) -> str:
    """Inject xcolor, ulem (normalem), \\yfadd, and \\yfdel without duplicate package conflicts."""
    additions: list[str] = []
    if not _preamble_has_package(preamble, "xcolor"):
        additions.append(r"\usepackage{xcolor}")
    if not _preamble_has_package(preamble, "ulem"):
        additions.append(r"\usepackage[normalem]{ulem}")
    additions.extend([
        f"\\providecommand{{\\yfadd}}[1]{{{{\\color[HTML]{{{YF_ADD_HEX}}}\\uline{{#1}}}}}}",
        f"\\providecommand{{\\yfdel}}[1]{{{{\\color[HTML]{{{YF_DEL_HEX}}}\\sout{{#1}}}}}}",
    ])
    stripped = preamble.rstrip()
    block = "\n".join(additions)
    if not stripped:
        return block + "\n"
    return f"{stripped}\n{block}\n"


def _consume_balanced_braces(text: str, pos: int) -> int:
    """Given text[pos] == '{', return index right after the matching '}'."""
    depth = 0
    i = pos
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _consume_balanced_brackets(text: str, pos: int) -> int:
    """Given text[pos] == '[', return index right after the matching ']'."""
    depth = 0
    i = pos
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _consume_env_block(text: str, pos: int, env_name: str) -> int | None:
    """Consume balanced \\begin{env_name}...\\end{env_name} starting at pos."""
    begin_re = re.compile(rf"\\begin\{{{re.escape(env_name)}\}}")
    m0 = begin_re.match(text, pos)
    if not m0:
        return None
    depth = 1
    i = m0.end()
    token_re = re.compile(rf"\\(begin|end)\{{{re.escape(env_name)}\}}")
    while depth > 0:
        m = token_re.search(text, i)
        if not m:
            return len(text)
        if m.group(1) == "begin":
            depth += 1
        else:
            depth -= 1
        i = m.end()
        if depth == 0:
            return i
    return i


def _extract_section_title(cmd_text: str) -> str:
    """Extract readable title from a \\section[short]{Title} command."""
    brace_idx = cmd_text.find("{")
    if brace_idx == -1:
        return cmd_text.strip()
    end_idx = _consume_balanced_braces(cmd_text, brace_idx)
    inner = cmd_text[brace_idx + 1 : end_idx - 1]
    inner = re.sub(r"\\label\{[^}]*\}", "", inner)
    inner = re.sub(r"\s+", " ", inner).strip()
    return inner or cmd_text.strip()


# Token tuple: (kind, text)
# Kinds:
#   "prose"       - English word, CJK char, or punctuation
#   "ws"          - inline whitespace (spaces/tabs/single newline)
#   "par"         - blank line paragraph break
#   "comment"     - % line comment
#   "math_inline" - $...$ or \(...\)
#   "math_block"  - $$...$$, \[...\], equation/align/gather/etc.
#   "env_block"   - table/figure/tabular environments
#   "section"     - \section, \subsection, etc.
#   "cmd_inline"  - \cite, \ref, \label, etc.
#   "cmd"         - other LaTeX control sequences
_LaTeXToken = tuple[str, str]


def tokenize_latex(text: str) -> list[_LaTeXToken]:
    """Tokenize LaTeX body while protecting math, citations, refs, labels, floats, and sections."""
    tokens: list[_LaTeXToken] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]

        # Comment
        if ch == "%":
            nl = text.find("\n", i)
            if nl == -1:
                tokens.append(("comment", text[i:]))
                break
            tokens.append(("comment", text[i : nl + 1]))
            i = nl + 1
            continue

        # Display math $$...$$
        if text.startswith("$$", i):
            j = i + 2
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text.startswith("$$", j):
                    j += 2
                    break
                j += 1
            tokens.append(("math_block", text[i:j]))
            i = j
            continue

        # Inline math $...$
        if ch == "$":
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "$":
                    j += 1
                    break
                j += 1
            tokens.append(("math_inline", text[i:j]))
            i = j
            continue

        # Backslash constructs
        if ch == "\\":
            # \[ ... \]
            if text.startswith("\\[", i):
                end_idx = text.find("\\]", i + 2)
                j = end_idx + 2 if end_idx != -1 else n
                tokens.append(("math_block", text[i:j]))
                i = j
                continue

            # \( ... \)
            if text.startswith("\\(", i):
                end_idx = text.find("\\)", i + 2)
                j = end_idx + 2 if end_idx != -1 else n
                tokens.append(("math_inline", text[i:j]))
                i = j
                continue

            # \begin{env}...\end{env}
            if text.startswith("\\begin{", i):
                env_m = re.match(r"\\begin\{([^}]+)\}", text[i:])
                if env_m:
                    env_name = env_m.group(1)
                    if env_name in _BLOCK_ENVS:
                        end_idx = _consume_env_block(text, i, env_name)
                        if end_idx is not None:
                            kind = "math_block" if env_name.rstrip("*") in (
                                "equation", "align", "gather", "multline", "eqnarray"
                            ) else "env_block"
                            tokens.append((kind, text[i:end_idx]))
                            i = end_idx
                            continue

            # Control word
            cw_m = re.match(r"\\([A-Za-z@]+)(\*?)", text[i:])
            if cw_m:
                cmd_name = cw_m.group(1)
                j = i + cw_m.end()

                # Sectioning commands
                if cmd_name in _SECTION_CMDS:
                    k = j
                    while k < n and text[k] in " \t":
                        k += 1
                    if k < n and text[k] == "[":
                        k = _consume_balanced_brackets(text, k)
                        while k < n and text[k] in " \t":
                            k += 1
                    if k < n and text[k] == "{":
                        k = _consume_balanced_braces(text, k)
                    tokens.append(("section", text[i:k]))
                    i = k
                    continue

                # Protected inline commands (\cite, \ref, \label, etc.)
                if cmd_name in _INLINE_PROTECT_CMDS:
                    k = j
                    while k < n and text[k] in " \t":
                        k += 1
                    while k < n and text[k] == "[":
                        k = _consume_balanced_brackets(text, k)
                        while k < n and text[k] in " \t":
                            k += 1
                    if k < n and text[k] == "{":
                        k = _consume_balanced_braces(text, k)
                    tokens.append(("cmd_inline", text[i:k]))
                    i = k
                    continue

                tokens.append(("cmd", text[i:j]))
                i = j
                continue

            # Escaped single character (e.g. \%, \$, \\)
            j = min(i + 2, n)
            tokens.append(("cmd", text[i:j]))
            i = j
            continue

        # Blank line paragraph break
        if ch in "\r\n":
            par_m = re.match(r"(?:\r?\n)[ \t]*(?:\r?\n[ \t]*)+", text[i:])
            if par_m:
                tokens.append(("par", par_m.group(0)))
                i += par_m.end()
                continue
            tokens.append(("ws", ch))
            i += 1
            continue

        # Inline whitespace
        if ch in " \t":
            ws_m = re.match(r"[ \t]+", text[i:])
            if ws_m:
                tokens.append(("ws", ws_m.group(0)))
                i += ws_m.end()
                continue

        # CJK single character
        if "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf":
            tokens.append(("prose", ch))
            i += 1
            continue

        # English/alphanumeric word (keep decimal numbers like 74.2 / 83.4 atomic)
        word_m = re.match(r"[A-Za-z0-9]+(?:\.[0-9]+)?(?:['\u2019-][A-Za-z0-9]+)*", text[i:])
        if word_m:
            tokens.append(("prose", word_m.group(0)))
            i += word_m.end()
            continue

        # Braces kept structural so formatting commands like \textbf{...} stay valid
        if ch in "{}":
            tokens.append(("brace", ch))
            i += 1
            continue

        # Other single char (punctuation, etc.)
        tokens.append(("prose", ch))
        i += 1

    return tokens


def _wrap_tokens(tokens: list[_LaTeXToken], mode: str) -> str:
    """Wrap a sequence of deleted or inserted LaTeX tokens safely.

    - Prose runs are wrapped with \\yfadd{...} or \\yfdel{...}.
    - Inline protected units ($...$, \\cite, \\ref, \\label) are wrapped with \\textcolor.
    - Block protected units (equation/align/table/figure/\\[...\\]) are wrapped with {\\color...}.
    - Paragraph breaks, comments, and structural section commands break active wrappers so
      LaTeX compilation remains valid.
    """
    hex_color = YF_ADD_HEX if mode == "add" else YF_DEL_HEX
    macro = r"\yfadd" if mode == "add" else r"\yfdel"

    out: list[str] = []
    prose_buf: list[str] = []

    def flush_prose() -> None:
        if not prose_buf:
            return
        chunk = "".join(prose_buf)
        prose_buf.clear()
        if not chunk:
            return
        m_lead = re.match(r"^(\s*)", chunk)
        m_trail = re.search(r"(\s*)$", chunk)
        lead = m_lead.group(1) if m_lead else ""
        trail = m_trail.group(1) if m_trail else ""
        if len(lead) >= len(chunk):
            out.append(chunk)
            return
        core = chunk[len(lead) : len(chunk) - len(trail) if trail else len(chunk)]
        if core:
            out.append(f"{lead}{macro}{{{core}}}{trail}")
        else:
            out.append(chunk)

    for kind, val in tokens:
        if kind == "prose":
            prose_buf.append(val)
        elif kind == "ws":
            if prose_buf:
                prose_buf.append(val)
            else:
                out.append(val)
        elif kind in ("par", "comment", "brace"):
            flush_prose()
            out.append(val)
        elif kind == "section":
            flush_prose()
            title = _extract_section_title(val)
            if mode == "del":
                out.append(f"\\paragraph*{{{macro}{{[Removed section: {title}]}}}}")
            else:
                out.append(val)
                out.append(f" {macro}{{[{title}]}}")
        elif kind in ("math_inline", "cmd_inline"):
            flush_prose()
            out.append(f"\\textcolor[HTML]{{{hex_color}}}{{{val}}}")
        elif kind in ("math_block", "env_block"):
            flush_prose()
            out.append(f"{{\\color[HTML]{{{hex_color}}}\n{val}\n}}")
        elif kind == "cmd":
            flush_prose()
            out.append(val)
        else:
            prose_buf.append(val)

    flush_prose()
    return "".join(out)


def _count_substantive(tokens: list[_LaTeXToken]) -> int:
    return sum(
        1 for kind, _ in tokens
        if kind in ("prose", "math_inline", "math_block", "env_block", "cmd_inline", "section")
    )


def _compact_excerpt(tokens: list[_LaTeXToken], max_len: int = 80) -> str:
    txt = "".join(val for kind, val in tokens if kind != "comment")
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > max_len:
        return txt[: max_len - 3] + "..."
    return txt


def _render_latex_markdown_report(summary: dict[str, Any]) -> str:
    lines: list[str] = [
        "# LaTeX Revision Diff Report",
        "",
        f"- **Added tokens**: {summary['added_tokens']}",
        f"- **Deleted tokens**: {summary['deleted_tokens']}",
        f"- **Changed blocks**: {summary['changed_blocks']}",
        "",
        "## Changes by Section",
        "",
    ]
    for sec in summary.get("sections", []):
        lines.append(f"### {sec['section']}")
        lines.append(
            f"- Added: {sec['added_tokens']} | Deleted: {sec['deleted_tokens']} | "
            f"Changed blocks: {sec['changed_blocks']}"
        )
        for ex in sec.get("excerpts", []):
            lines.append(f"  - {ex}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def diff_latex_source(old_tex: str, new_tex: str) -> dict[str, Any]:
    """Diff two LaTeX manuscript strings and return marked-up TeX plus section-grouped summary."""
    old_pre, old_body, old_post = _split_latex_document(old_tex)
    new_pre, new_body, new_post = _split_latex_document(new_tex)

    has_doc_env = bool(re.search(r"\\begin\{document\}", new_tex))
    preamble = _inject_diff_macros(new_pre if has_doc_env else old_pre)

    old_tokens = tokenize_latex(old_body)
    new_tokens = tokenize_latex(new_body)

    old_keys = [val for _, val in old_tokens]
    new_keys = [val for _, val in new_tokens]

    sm = difflib.SequenceMatcher(a=old_keys, b=new_keys, autojunk=False)

    out_parts: list[str] = []
    current_section = "Preamble / Intro"
    section_order: list[str] = []
    section_stats: dict[str, dict[str, Any]] = {}

    def ensure_section(name: str) -> dict[str, Any]:
        if name not in section_stats:
            section_order.append(name)
            section_stats[name] = {
                "section": name,
                "added_tokens": 0,
                "deleted_tokens": 0,
                "changed_blocks": 0,
                "excerpts": [],
            }
        return section_stats[name]

    total_added = 0
    total_deleted = 0
    total_blocks = 0

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for kind, val in new_tokens[j1:j2]:
                if kind == "section":
                    current_section = _extract_section_title(val)
                    ensure_section(current_section)
                out_parts.append(val)
            continue

        del_slice = old_tokens[i1:i2]
        ins_slice = new_tokens[j1:j2]

        for kind, val in ins_slice:
            if kind == "section":
                current_section = _extract_section_title(val)
                ensure_section(current_section)

        sec_entry = ensure_section(current_section)

        n_del = _count_substantive(del_slice) if tag in ("delete", "replace") else 0
        n_ins = _count_substantive(ins_slice) if tag in ("insert", "replace") else 0

        if tag in ("delete", "replace") and del_slice:
            del_str = _wrap_tokens(del_slice, "del")
            out_parts.append(del_str)
        else:
            del_str = ""
        if tag in ("insert", "replace") and ins_slice:
            ins_str = _wrap_tokens(ins_slice, "add")
            if (
                tag == "replace"
                and del_str
                and ins_str
                and not del_str[-1].isspace()
                and not ins_str[0].isspace()
            ):
                out_parts.append(" ")
            out_parts.append(ins_str)

        if n_del or n_ins:
            total_added += n_ins
            total_deleted += n_del
            total_blocks += 1
            sec_entry["added_tokens"] += n_ins
            sec_entry["deleted_tokens"] += n_del
            sec_entry["changed_blocks"] += 1
            if len(sec_entry["excerpts"]) < 8:
                if tag == "delete":
                    sec_entry["excerpts"].append(f"[-{_compact_excerpt(del_slice)}-]")
                elif tag == "insert":
                    sec_entry["excerpts"].append(f"[+{_compact_excerpt(ins_slice)}+]")
                else:
                    sec_entry["excerpts"].append(
                        f"[-{_compact_excerpt(del_slice, 40)}-] -> [+{_compact_excerpt(ins_slice, 40)}+]"
                    )

    diff_body = "".join(out_parts)
    if has_doc_env:
        diff_tex = f"{preamble}\\begin{{document}}{diff_body}\\end{{document}}{new_post}"
    else:
        diff_tex = diff_body

    sections = [section_stats[name] for name in section_order]
    summary = {
        "added_tokens": total_added,
        "deleted_tokens": total_deleted,
        "changed_blocks": total_blocks,
        "sections": sections,
    }
    md_report = _render_latex_markdown_report(summary)
    return {
        "ok": True,
        "diff_tex": diff_tex,
        "added_tokens": total_added,
        "deleted_tokens": total_deleted,
        "changed_blocks": total_blocks,
        "sections": sections,
        "summary": summary,
        "markdown_report": md_report,
    }


def _find_tectonic_binary() -> str | None:
    env_bin = (os.environ.get("TECTONIC_BIN") or "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    win_default = Path(r"D:\Tectonic\tectonic.exe")
    if win_default.is_file():
        return str(win_default)
    found = shutil.which("tectonic")
    if found:
        return found
    alt = Path(r"C:\Tectonic\tectonic.exe")
    if alt.is_file():
        return str(alt)
    return None


def _build_tectonic_env() -> dict[str, str]:
    env = dict(os.environ)
    cache_dir = Path(r"D:\Tectonic\cache")
    if not env.get("TECTONIC_CACHE_DIR") and cache_dir.is_dir():
        env["TECTONIC_CACHE_DIR"] = r"D:\Tectonic\cache"
    return env


def _compile_with_tectonic(tex_path: Path) -> dict[str, Any]:
    exe = _find_tectonic_binary()
    if not exe:
        return {
            "compiled": False,
            "engine": "missing-tectonic",
            "pdf_path": None,
            "error": "Tectonic executable not found (checked TECTONIC_BIN, D:\\Tectonic\\tectonic.exe, PATH).",
        }
    pdf_path = tex_path.with_suffix(".pdf")
    env = _build_tectonic_env()
    try:
        proc = subprocess.run(
            [exe, "--keep-logs", tex_path.name, "--outdir", str(tex_path.parent)],
            cwd=str(tex_path.parent),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "compiled": False,
            "engine": "tectonic",
            "executable": exe,
            "pdf_path": None,
            "error": str(exc),
        }

    valid_pdf = False
    pdf_size = 0
    if pdf_path.is_file():
        raw_head = pdf_path.read_bytes()[:8]
        pdf_size = pdf_path.stat().st_size
        valid_pdf = raw_head.startswith(b"%PDF") and pdf_size > 0

    if proc.returncode != 0 or not valid_pdf:
        return {
            "compiled": False,
            "engine": "tectonic",
            "executable": exe,
            "returncode": proc.returncode,
            "pdf_path": str(pdf_path) if pdf_path.is_file() else None,
            "pdf_size": pdf_size,
            "error": (proc.stderr or proc.stdout or "")[-2000:],
        }
    return {
        "compiled": True,
        "engine": "tectonic",
        "executable": exe,
        "returncode": 0,
        "pdf_path": str(pdf_path),
        "pdf_size": pdf_size,
        "error": None,
    }


def diff_latex_files(
    old_tex_path: str | Path,
    new_tex_path: str | Path,
    out_tex_path: str | Path,
    *,
    compile_pdf: bool = False,
    report_json: str | Path | None = None,
    report_md: str | Path | None = None,
) -> dict[str, Any]:
    """Diff two LaTeX files on disk, write marked-up .tex, optional reports, and optional PDF."""
    old_p = Path(old_tex_path)
    new_p = Path(new_tex_path)
    out_p = Path(out_tex_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    old_tex = old_p.read_text(encoding="utf-8-sig")
    new_tex = new_p.read_text(encoding="utf-8-sig")

    result = diff_latex_source(old_tex, new_tex)
    out_p.write_text(result["diff_tex"], encoding="utf-8")

    payload: dict[str, Any] = {
        "ok": True,
        "old_tex": str(old_p),
        "new_tex": str(new_p),
        "output_tex": str(out_p),
        "added_tokens": result["added_tokens"],
        "deleted_tokens": result["deleted_tokens"],
        "changed_blocks": result["changed_blocks"],
        "sections": result["sections"],
        "summary": result["summary"],
        "compiled": False,
        "pdf_path": None,
    }

    if compile_pdf:
        comp = _compile_with_tectonic(out_p)
        payload.update(comp)
        payload["ok"] = bool(comp.get("compiled"))

    if report_json is not None:
        rj = Path(report_json)
        rj.parent.mkdir(parents=True, exist_ok=True)
        rj.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["report_json"] = str(rj)

    if report_md is not None:
        rm = Path(report_md)
        rm.parent.mkdir(parents=True, exist_ok=True)
        rm.write_text(result["markdown_report"], encoding="utf-8")
        payload["report_md"] = str(rm)

    return payload


# ---------------------------------------------------------------------------
# DOCX native OOXML tracked-changes diff engine
# ---------------------------------------------------------------------------

def _docx_tokenize_text(text: str) -> list[str]:
    return _PROSE_TOKEN_RE.findall(text)


def _docx_extract_p_text(p_el) -> str:
    """Extract paragraph text in document order including <w:t> and <m:t>."""
    w_t = f"{{{W_NS}}}t"
    m_t = f"{{{OMML_NS}}}t"
    w_tab = f"{{{W_NS}}}tab"
    w_br = f"{{{W_NS}}}br"
    parts: list[str] = []
    for node in p_el.iter():
        tag = node.tag
        if tag in (w_t, m_t):
            if node.text:
                parts.append(node.text)
        elif tag == w_tab:
            parts.append("\t")
        elif tag == w_br:
            parts.append("\n")
    return "".join(parts)


def _docx_has_omml(p_el) -> bool:
    for node in p_el.iter():
        if node.tag in (f"{{{OMML_NS}}}oMath", f"{{{OMML_NS}}}oMathPara"):
            return True
    return False


def _docx_has_drawing(p_el) -> bool:
    w_drawing = f"{{{W_NS}}}drawing"
    w_pict = f"{{{W_NS}}}pict"
    for node in p_el.iter():
        if node.tag in (w_drawing, w_pict) or node.tag.endswith("}drawing"):
            return True
    return False


def _make_w_run(text: str, rpr_template=None, *, deleted: bool = False):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    r = OxmlElement("w:r")
    if rpr_template is not None:
        r.append(copy.deepcopy(rpr_template))
    t_tag = "w:delText" if deleted else "w:t"
    t = OxmlElement(t_tag)
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _make_tracked_el(tag_name: str, rev_id: int, author: str, now_iso: str, run_el):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    el = OxmlElement(tag_name)
    el.set(qn("w:id"), str(rev_id))
    el.set(qn("w:author"), author)
    el.set(qn("w:date"), now_iso)
    el.append(run_el)
    return el


def _first_rpr(p_el):
    from docx.oxml.ns import qn

    for child in p_el:
        if child.tag == qn("w:r"):
            rpr = child.find(qn("w:rPr"))
            if rpr is not None:
                return copy.deepcopy(rpr)
    return None


def _rebuild_plain_paragraph_diff(p_new, old_text: str, new_text: str, rev_counter: list[int], author: str, now_iso: str) -> tuple[int, int]:
    """Replace runs inside a plain-text <w:p> with token-level <w:del>/<w:ins> tracked changes."""
    from docx.oxml.ns import qn

    rpr_tpl = _first_rpr(p_new)
    ppr = p_new.find(qn("w:pPr"))
    ppr_copy = copy.deepcopy(ppr) if ppr is not None else None

    for child in list(p_new):
        p_new.remove(child)
    if ppr_copy is not None:
        p_new.append(ppr_copy)

    old_toks = _docx_tokenize_text(old_text)
    new_toks = _docx_tokenize_text(new_text)
    sm = difflib.SequenceMatcher(a=old_toks, b=new_toks, autojunk=False)

    ins_added = 0
    del_added = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            txt = "".join(new_toks[j1:j2])
            if txt:
                p_new.append(_make_w_run(txt, rpr_tpl, deleted=False))
        elif tag == "delete":
            txt = "".join(old_toks[i1:i2])
            if txt:
                rev_counter[0] += 1
                p_new.append(_make_tracked_el("w:del", rev_counter[0], author, now_iso, _make_w_run(txt, rpr_tpl, deleted=True)))
                del_added += 1
        elif tag == "insert":
            txt = "".join(new_toks[j1:j2])
            if txt:
                rev_counter[0] += 1
                p_new.append(_make_tracked_el("w:ins", rev_counter[0], author, now_iso, _make_w_run(txt, rpr_tpl, deleted=False)))
                ins_added += 1
        elif tag == "replace":
            old_seg = "".join(old_toks[i1:i2])
            new_seg = "".join(new_toks[j1:j2])
            if old_seg:
                rev_counter[0] += 1
                p_new.append(_make_tracked_el("w:del", rev_counter[0], author, now_iso, _make_w_run(old_seg, rpr_tpl, deleted=True)))
                del_added += 1
            if new_seg:
                rev_counter[0] += 1
                p_new.append(_make_tracked_el("w:ins", rev_counter[0], author, now_iso, _make_w_run(new_seg, rpr_tpl, deleted=False)))
                ins_added += 1
    return ins_added, del_added


def _wrap_paragraph_runs_as_ins(p_el, rev_counter: list[int], author: str, now_iso: str) -> int:
    """Wrap direct plain-text <w:r> children in <w:ins>, preserving OMML and drawings untouched."""
    from docx.oxml.ns import qn

    ins_added = 0
    children = list(p_el)
    for child in children:
        if child.tag != qn("w:r"):
            continue
        if _docx_has_drawing(child):
            continue
        if child.find(qn("w:t")) is None:
            continue
        idx = list(p_el).index(child)
        p_el.remove(child)
        rev_counter[0] += 1
        p_el.insert(idx, _make_tracked_el("w:ins", rev_counter[0], author, now_iso, child))
        ins_added += 1
    return ins_added


def _make_deleted_paragraph_copy(p_old, rev_counter: list[int], author: str, now_iso: str):
    """Build a <w:p> containing <w:del> for deleted paragraph content, keeping OMML/drawings safe."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    p_del = OxmlElement("w:p")
    ppr = p_old.find(qn("w:pPr"))
    if ppr is not None:
        p_del.append(copy.deepcopy(ppr))

    del_added = 0
    if _docx_has_omml(p_old) or _docx_has_drawing(p_old):
        for child in p_old:
            if child.tag == qn("w:pPr"):
                continue
            if child.tag == qn("w:r") and _docx_has_drawing(child):
                rev_counter[0] += 1
                p_del.append(_make_tracked_el("w:del", rev_counter[0], author, now_iso, _make_w_run("[Deleted drawing]", _first_rpr(p_old), deleted=True)))
                del_added += 1
            elif child.tag == qn("w:r") and child.find(qn("w:t")) is not None:
                r_copy = OxmlElement("w:r")
                rpr = child.find(qn("w:rPr"))
                if rpr is not None:
                    r_copy.append(copy.deepcopy(rpr))
                text_val = "".join(t.text or "" for t in child.findall(qn("w:t")))
                dt = OxmlElement("w:delText")
                dt.set(qn("xml:space"), "preserve")
                dt.text = text_val
                r_copy.append(dt)
                rev_counter[0] += 1
                p_del.append(_make_tracked_el("w:del", rev_counter[0], author, now_iso, r_copy))
                del_added += 1
            elif _docx_has_drawing(child):
                rev_counter[0] += 1
                p_del.append(_make_tracked_el("w:del", rev_counter[0], author, now_iso, _make_w_run("[Deleted drawing]", _first_rpr(p_old), deleted=True)))
                del_added += 1
            else:
                p_del.append(copy.deepcopy(child))
    else:
        txt = _docx_extract_p_text(p_old)
        if txt:
            rev_counter[0] += 1
            p_del.append(_make_tracked_el("w:del", rev_counter[0], author, now_iso, _make_w_run(txt, _first_rpr(p_old), deleted=True)))
            del_added += 1
    return p_del, del_added


def diff_docx_files(
    old_docx_path: str | Path,
    new_docx_path: str | Path,
    out_docx_path: str | Path,
    *,
    author: str = "Author",
    report_json: str | Path | None = None,
) -> dict[str, Any]:
    """Compare old.docx vs new.docx and write native OOXML <w:ins>/<w:del> on a copy."""
    import zipfile
    from docx import Document
    from docx.oxml.ns import qn

    old_p = Path(old_docx_path)
    new_p = Path(new_docx_path)
    out_p = Path(out_docx_path)

    if out_p.resolve() in (old_p.resolve(), new_p.resolve()):
        raise ValueError("DOCX diff must write to a new copy path and never overwrite source files.")
    out_p.parent.mkdir(parents=True, exist_ok=True)

    old_doc = Document(old_p)
    new_doc = Document(new_p)

    old_paras = [p._p for p in old_doc.paragraphs]
    new_paras = [p._p for p in new_doc.paragraphs]

    old_texts = [_docx_extract_p_text(p) for p in old_paras]
    new_texts = [_docx_extract_p_text(p) for p in new_paras]

    body = new_doc.element.body
    sm = difflib.SequenceMatcher(a=old_texts, b=new_texts, autojunk=False)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    existing_ids = [
        int(el.get(qn("w:id")))
        for el in body.iter()
        if el.get(qn("w:id")) is not None and str(el.get(qn("w:id"))).isdigit()
    ]
    rev_counter = [max(existing_ids, default=99) + 1]

    added_paras = 0
    deleted_paras = 0
    modified_paras = 0
    preserved_omml_paras = 0

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue

        if tag == "insert":
            for p_new in new_paras[j1:j2]:
                if _docx_has_omml(p_new):
                    preserved_omml_paras += 1
                if _wrap_paragraph_runs_as_ins(p_new, rev_counter, author, now_iso):
                    added_paras += 1
            continue

        if tag == "delete":
            anchor = new_paras[j1] if j1 < len(new_paras) else body.find(qn("w:sectPr"))
            for p_old in old_paras[i1:i2]:
                if _docx_has_omml(p_old):
                    preserved_omml_paras += 1
                p_del, n_del = _make_deleted_paragraph_copy(p_old, rev_counter, author, now_iso)
                if anchor is not None:
                    anchor.addprevious(p_del)
                else:
                    body.append(p_del)
                if n_del:
                    deleted_paras += 1
            continue

        if tag == "replace":
            old_slice = old_paras[i1:i2]
            new_slice = new_paras[j1:j2]
            old_txt_slice = old_texts[i1:i2]
            new_txt_slice = new_texts[j1:j2]

            common = min(len(old_slice), len(new_slice))
            for k in range(common):
                p_old = old_slice[k]
                p_new = new_slice[k]
                ot = old_txt_slice[k]
                nt = new_txt_slice[k]
                if ot == nt:
                    continue
                if _docx_has_drawing(p_new) or _docx_has_drawing(p_old):
                    continue
                if _docx_has_omml(p_new) or _docx_has_omml(p_old):
                    preserved_omml_paras += 1
                    p_del_old, n_del = _make_deleted_paragraph_copy(p_old, rev_counter, author, now_iso)
                    if n_del or _docx_has_omml(p_old):
                        p_new.addprevious(p_del_old)
                        deleted_paras += 1
                    n_ins = _wrap_paragraph_runs_as_ins(p_new, rev_counter, author, now_iso)
                    if n_ins:
                        modified_paras += 1
                    continue
                n_ins, n_del = _rebuild_plain_paragraph_diff(p_new, ot, nt, rev_counter, author, now_iso)
                if n_ins or n_del:
                    modified_paras += 1

            if len(old_slice) > common:
                anchor = new_slice[-1].getnext() if new_slice else (new_paras[j1] if j1 < len(new_paras) else body.find(qn("w:sectPr")))
                for p_old in old_slice[common:]:
                    p_del, n_del = _make_deleted_paragraph_copy(p_old, rev_counter, author, now_iso)
                    if anchor is not None:
                        anchor.addprevious(p_del)
                    else:
                        body.append(p_del)
                    if n_del:
                        deleted_paras += 1

            if len(new_slice) > common:
                for p_new in new_slice[common:]:
                    if _docx_has_omml(p_new):
                        preserved_omml_paras += 1
                    if _wrap_paragraph_runs_as_ins(p_new, rev_counter, author, now_iso):
                        added_paras += 1

    new_doc.save(out_p)

    # Verify output opens cleanly and count native OOXML nodes
    _ = Document(out_p)
    with zipfile.ZipFile(out_p, "r") as zf:
        doc_xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    ins_count = len(re.findall(r"<w:ins\b", doc_xml))
    del_count = len(re.findall(r"<w:del\b", doc_xml))
    omml_count = len(re.findall(r"<(?:[a-zA-Z0-9_]+:)?oMath\b", doc_xml))

    payload: dict[str, Any] = {
        "ok": True,
        "old_docx": str(old_p),
        "new_docx": str(new_p),
        "output": str(out_p),
        "author": author,
        "tracked_changes": {"ins": ins_count, "del": del_count},
        "omml_equations": omml_count,
        "added_paragraphs": added_paras,
        "deleted_paragraphs": deleted_paras,
        "modified_paragraphs": modified_paras,
        "preserved_omml_paragraphs": preserved_omml_paras,
    }

    if report_json is not None:
        rj = Path(report_json)
        rj.parent.mkdir(parents=True, exist_ok=True)
        rj.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["report_json"] = str(rj)

    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design v5.44.0 Pure-Python Manuscript Diff Engine")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_tex = sub.add_parser("latex", help="Diff two LaTeX manuscripts with protected math and structural commands")
    p_tex.add_argument("old_tex", type=Path)
    p_tex.add_argument("new_tex", type=Path)
    p_tex.add_argument("--out", type=Path, required=True)
    p_tex.add_argument("--compile-pdf", action="store_true")
    p_tex.add_argument("--report-json", type=Path, default=None)
    p_tex.add_argument("--report-md", type=Path, default=None)

    p_dx = sub.add_parser("docx", help="Diff two DOCX files with native OOXML <w:ins>/<w:del> tracked changes")
    p_dx.add_argument("old_docx", type=Path)
    p_dx.add_argument("new_docx", type=Path)
    p_dx.add_argument("--out", type=Path, required=True)
    p_dx.add_argument("--author", default="Author")
    p_dx.add_argument("--report", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.cmd == "latex":
        res = diff_latex_files(
            args.old_tex,
            args.new_tex,
            args.out,
            compile_pdf=args.compile_pdf,
            report_json=args.report_json,
            report_md=args.report_md,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "docx":
        res = diff_docx_files(
            args.old_docx,
            args.new_docx,
            args.out,
            author=args.author,
            report_json=args.report,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
