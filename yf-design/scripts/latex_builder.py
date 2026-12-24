"""LaTeX 学术论文生成（cn-article/cn-thesis/IEEE/ACM/arXiv）、静态校验、TeX 日志诊断与双引擎编译工具（Tectonic/XeLaTeX + HTML-PDF 兜底）。"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES, export_latex_xcolor, resolve_theme
from table_builder import export_academic_table

TEMPLATES = ("cn-article", "cn-thesis", "ieee", "acm", "arxiv")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _esc_tex(text: Any) -> str:
    s = str(text)
    repl = (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    )
    for k, v in repl:
        s = s.replace(k, v)
    return s


def _spec_has_cjk(spec: dict[str, Any]) -> bool:
    return bool(CJK_RE.search(json.dumps(spec, ensure_ascii=False)))


def _build_bib_entries(spec: dict[str, Any]) -> tuple[str, list[str]]:
    """根据 spec['bibtex'] 或 spec['references'] 生成规范 .bib 文件并返回键名列表。"""
    if isinstance(spec.get("bibtex"), str) and spec["bibtex"].strip():
        keys = re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", spec["bibtex"])
        return spec["bibtex"].strip() + "\n", keys

    entries: list[str] = []
    keys: list[str] = []
    for idx, ref in enumerate(spec.get("references", []), start=1):
        if isinstance(ref, dict):
            key = str(ref.get("key") or f"ref{idx}")
            rtype = str(ref.get("type", "article"))
            fields = [f"  {k} = {{{v}}}" for k, v in ref.items() if k not in ("key", "type")]
            entries.append(f"@{rtype}{{{key},\n" + ",\n".join(fields) + "\n}")
            keys.append(key)
        else:
            key = f"ref{idx}"
            clean = re.sub(r"^\[\d+\]\s*", "", str(ref).strip())
            entries.append(f"@misc{{{key},\n  title = {{{{{_esc_tex(clean)}}}}},\n  year = {{2026}}\n}}")
            keys.append(key)
    return "\n\n".join(entries) + ("\n" if entries else ""), keys


def generate_latex_project(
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
    cjk_pkg = "\\usepackage[heading=false]{ctex}\n" if has_cjk else ""
    title = _esc_tex(spec.get("title", "未命名论文"))
    subtitle = _esc_tex(spec.get("subtitle", "")) if spec.get("subtitle") else ""
    authors_raw = spec.get("authors", [])
    authors_list = authors_raw if isinstance(authors_raw, list) else [str(authors_raw)]
    authors_tex = r" \and ".join(_esc_tex(a) for a in authors_list) if authors_list else "Author"
    affil = _esc_tex(spec.get("affiliation", ""))
    date_str = _esc_tex(spec.get("date", r"\today")) if spec.get("date") else r"\today"
    abstract = _esc_tex(spec.get("abstract", ""))
    abstract_en = _esc_tex(spec.get("abstract_en", "")) if spec.get("abstract_en") else ""
    kw_raw = spec.get("keywords", [])
    keywords = "；".join(_esc_tex(k) for k in kw_raw) if isinstance(kw_raw, list) else _esc_tex(kw_raw)
    kw_en_raw = spec.get("keywords_en", [])
    keywords_en = "; ".join(_esc_tex(k) for k in kw_en_raw) if isinstance(kw_en_raw, list) else _esc_tex(kw_en_raw)

    # 模板导言区（全部确保 Tectonic XeTeX 引擎零缺失宏包可真编译）
    if tpl == "cn-article":
        preamble = r"""\documentclass[11pt,a4paper]{ctexart}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption}
\input{yf-colors.tex}
\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}
\captionsetup{font=small,labelfont=bf}
"""
    elif tpl == "cn-thesis":
        preamble = r"""\documentclass[12pt,a4paper]{ctexart}
\usepackage[top=2.54cm,bottom=2.54cm,left=2.8cm,right=2.8cm]{geometry}
\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption,fancyhdr,setspace}
\input{yf-colors.tex}
\onehalfspacing
\pagestyle{fancy}
\fancyhf{}
\fancyhead[R]{\small\color{yfMuted}""" + title[:32] + r"""}
\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{0.4pt}
\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}
\captionsetup{font=small,labelfont=bf}
"""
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
    else:  # arxiv
        preamble = (
            "\\documentclass[11pt,a4paper]{article}\n"
            + cjk_pkg
            + "\\usepackage[margin=2.54cm]{geometry}\n"
            + "\\usepackage{amsmath,amssymb,booktabs,graphicx,xcolor,hyperref,caption}\n"
            + "\\input{yf-colors.tex}\n"
            + "\\hypersetup{colorlinks=true,linkcolor=yfAccent,citecolor=yfAccentDark,urlcolor=yfAccent}\n"
        )

    sections_tex: list[str] = []
    fig_idx = 0
    tbl_idx = 0

    def _emit_sec(sec: dict[str, Any], level: int = 1) -> None:
        nonlocal fig_idx, tbl_idx
        cmd = {1: "section", 2: "subsection", 3: "subsubsection"}.get(level, "paragraph")
        if sec.get("heading"):
            sections_tex.append(f"\\{cmd}{{{_esc_tex(sec['heading'])}}}\n")
        for para in sec.get("paragraphs", []):
            if "\\cite{" in para or "\\ref{" in para or "$" in para:
                sections_tex.append(para + "\n")
            else:
                sections_tex.append(_esc_tex(para) + "\n")
        if sec.get("bullets"):
            items = "\n".join(f"  \\item {_esc_tex(b)}" for b in sec["bullets"])
            sections_tex.append(f"\\begin{{itemize}}\n{items}\n\\end{{itemize}}\n")
        for eq in sec.get("equations", []):
            expr = eq["expr"] if isinstance(eq, dict) else str(eq)
            lbl = eq.get("label") if isinstance(eq, dict) else None
            lbl_tex = f"\n  \\label{{{lbl}}}" if lbl else ""
            sections_tex.append(f"\\begin{{equation}}\n  {expr}{lbl_tex}\n\\end{{equation}}\n")
        for tbl in sec.get("tables", []):
            tbl_idx += 1
            sections_tex.append(export_academic_table(
                tbl.get("headers", []),
                tbl.get("rows", []),
                caption=tbl.get("caption") or f"表 {tbl_idx}",
                label=tbl.get("label") or f"tab:t{tbl_idx}",
                note=tbl.get("note", ""),
                fmt="latex",
            ))
        for fig in sec.get("figures", []):
            fig_idx += 1
            fig_path = str(fig["path"]).replace("\\", "/")
            cap = _esc_tex(fig.get("caption") or f"图 {fig_idx}")
            lbl = fig.get("label") or f"fig:f{fig_idx}"
            width = fig.get("width_tex", r"0.86\linewidth")
            sections_tex.append(
                "\\begin{figure}[htbp]\n"
                "  \\centering\n"
                f"  \\includegraphics[width={width}]{{{fig_path}}}\n"
                f"  \\caption{{{cap}}}\n"
                f"  \\label{{{lbl}}}\n"
                "\\end{figure}\n"
            )
        for sub in sec.get("subsections", []):
            _emit_sec(sub, level + 1)

    for sec in spec.get("sections", []):
        _emit_sec(sec, level=1)

    cite_block = ""
    if bib_keys:
        bib_style = "IEEEtran" if tpl == "ieee" else "plain"
        cite_block = f"\\nocite{{*}}\n\\bibliographystyle{{{bib_style}}}\n\\bibliography{{references}}\n"

    doc_lines: list[str] = [preamble]
    if tpl == "cn-thesis":
        thesis_authors = "、".join(_esc_tex(a) for a in authors_list) if authors_list else "Author"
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
            doc_lines.extend([
                "\\section*{Abstract}",
                abstract_en,
                f"\\par\\medskip\\noindent\\textbf{{Keywords: }}{keywords_en}\\par" if keywords_en else "",
                "\\clearpage",
            ])
        doc_lines.extend([
            "\\tableofcontents",
            "\\clearpage",
            "\\pagenumbering{arabic}",
        ])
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

    doc_lines.append("\n".join(sections_tex))
    if cite_block:
        doc_lines.append(cite_block)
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


def lint_latex(tex_path: Path) -> dict[str, Any]:
    """对 .tex 执行静态质量门禁：花括号平衡、环境匹配、引用键核对、图片路径核查、三线表竖线预警与占位符扫描。"""
    text = tex_path.read_text(encoding="utf-8", errors="replace")
    base_dir = tex_path.parent
    issues: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    clean_lines = [re.sub(r"(?<!\\)%.*$", "", line) for line in text.splitlines()]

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


def compile_latex(
    tex_path: Path,
    *,
    spec_path: Path | None = None,
    fallback_pdf: bool = False,
    out_pdf: Path | None = None,
) -> dict[str, Any]:
    """双引擎编译：优先调用本机/运行时 Tectonic 或 XeLaTeX 真编译并解析编译日志；缺失编译器且开启 --fallback-pdf 时以同色板 HTML/Playwright 输出出版 PDF。"""
    lint = lint_latex(tex_path)
    if not lint["ok"]:
        return {"ok": False, "engine": "lint-blocked", "lint": lint}

    engine, exe = detect_tex_engine(tex_path.parent)
    target_pdf = out_pdf or tex_path.with_suffix(".pdf")
    if engine and exe:
        cwd = tex_path.parent
        tex_env = _build_tex_env()
        if engine == "tectonic":
            proc = subprocess.run(
                [exe, "--keep-logs", str(tex_path.name), "--outdir", str(target_pdf.parent)],
                cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
        else:
            proc = subprocess.run(
                [exe, "-interaction=nonstopmode", "-halt-on-error", str(tex_path.name)],
                cwd=cwd, env=tex_env, capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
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
        return {
            "ok": target_pdf.is_file(),
            "engine": engine,
            "output": str(target_pdf),
            "log_diagnostics": diag,
            "lint": lint,
        }

    if fallback_pdf and spec_path and spec_path.is_file():
        from pdf_builder import build_paper_pdf
        spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
        pdf_res = build_paper_pdf(spec, target_pdf, base_dir=spec_path.parent)
        return {
            "ok": pdf_res["ok"],
            "engine": "html-fallback-pdf",
            "note": "本机未检测到 Tectonic/XeLaTeX，已使用同套 OKLCH 色板与学术排版引擎经 HTML/Playwright 渲染出版 PDF；运行 setup_runtime.py --mode latex 可一键安装轻量 Tectonic。",
            "output": str(target_pdf),
            "pdf_inspect": pdf_res["inspect"],
            "lint": lint,
        }

    return {
        "ok": False,
        "engine": "missing-tex-compiler",
        "note": "未检测到 tectonic/xelatex/lualatex/pdflatex。可运行 setup_runtime.py --mode latex 安装单文件 Tectonic，或传 --fallback-pdf --spec <paper.json> 使用 HTML/Playwright 输出同色板 PDF。",
        "lint": lint,
    }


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

    p_build = sub.add_parser("build", help="双引擎编译 .tex（优先真编译并诊断日志，支持 --fallback-pdf）")
    p_build.add_argument("tex", type=Path)
    p_build.add_argument("--spec", type=Path, help="配合 --fallback-pdf 使用的原论文 JSON")
    p_build.add_argument("--fallback-pdf", action="store_true")
    p_build.add_argument("--out", type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "generate":
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = generate_latex_project(spec, args.out_dir, template=args.template, palette_name=args.palette)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "lint":
        res = lint_latex(args.tex)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "build":
        res = compile_latex(args.tex, spec_path=args.spec, fallback_pdf=args.fallback_pdf, out_pdf=args.out)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
