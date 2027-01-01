"""yf-design v5.51.0 Pillar 2: Supplementary Information (SI) 自动打包器与正文交叉引用审计器。

零新增第三方依赖（MIT）：
- 生成 Tectonic 兼容 `supplementary.tex`（自动 S 前缀编号宏、booktabs 三线表、\\includegraphics、\\label）
- 生成 `supplementary.docx`（原生 Word 三线表 + `<w:tblHeader/>` 跨页重复表头 + `<w:cantSplit/>`）
- 审计正文中的 `Fig. S#` / `Table S#` / `Eq. (S#)` / `Supplementary Note S#` 引用与 SI 条目一致性
- 输出 `si_manifest.json` 供后续投稿打包与 CI 门禁消费
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATEX_ESCAPE_MAP = {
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
}
_LATEX_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in _LATEX_ESCAPE_MAP))
_INLINE_MATH_SPLIT_RE = re.compile(r"(\$[^$\n]+\$)")
_BARE_TEX_MACRO_RE = re.compile(r"(\\[A-Za-z]+(?:\{[^{}]*\})?|[A-Za-z]_[A-Za-z0-9]+|[A-Za-z]_\{[^{}]+\})")

_KIND_DISPLAY = {
    "fig": "Fig. {id}",
    "tab": "Table {id}",
    "eq": "Eq. ({id})",
    "note": "Supplementary Note {id}",
}

_KIND_ORDER = {"fig": 0, "tab": 1, "eq": 2, "note": 3}

_REF_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "fig",
        re.compile(
            r"(?:\b(?:Supplementary\s+)?(?:Figs?|Figures?)\.?\s*)(S\d+)"
            r"|\\(?:ref|cref|Cref|autoref)\{fig:(S\d+)\}",
            re.IGNORECASE,
        ),
    ),
    (
        "tab",
        re.compile(
            r"(?:\b(?:Supplementary\s+)?(?:Tabs?|Tables?)\.?\s*)(S\d+)"
            r"|\\(?:ref|cref|Cref|autoref)\{tab:(S\d+)\}",
            re.IGNORECASE,
        ),
    ),
    (
        "eq",
        re.compile(
            r"(?:\b(?:Supplementary\s+)?(?:Eqs?|Equations?)\.?\s*\(?)(S\d+)\b\)?"
            r"|\\(?:eqref|ref|cref|Cref|autoref)\{eq:(S\d+)\}",
            re.IGNORECASE,
        ),
    ),
    (
        "note",
        re.compile(
            r"(?:\b(?:Supplementary|Supp\.?)\s+Note\s+)(S\d+)"
            r"|\\(?:ref|cref|Cref|autoref)\{note:(S\d+)\}",
            re.IGNORECASE,
        ),
    ),
)

_RANGE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("fig", re.compile(r"\b(?:Figs?|Figures?)\.?\s*S(\d+)\s*(?:--|–|-|to)\s*S(\d+)\b", re.IGNORECASE)),
    ("tab", re.compile(r"\b(?:Tabs?|Tables?)\.?\s*S(\d+)\s*(?:--|–|-|to)\s*S(\d+)\b", re.IGNORECASE)),
    ("eq", re.compile(r"\b(?:Eqs?|Equations?)\.?\s*\(?S(\d+)\)?\s*(?:--|–|-|to)\s*\(?S(\d+)\)?", re.IGNORECASE)),
    ("note", re.compile(r"\b(?:Supplementary|Supp\.?)\s+Notes?\s+S(\d+)\s*(?:--|–|-|to)\s*S(\d+)\b", re.IGNORECASE)),
)


def _escape_tex(text: Any) -> str:
    s = str(text if text is not None else "")
    return _LATEX_ESCAPE_RE.sub(lambda m: _LATEX_ESCAPE_MAP[m.group(0)], s)


def _escape_tex_preserving_math(text: Any) -> str:
    """Escape prose for LaTeX while preserving $...$ inline math and bare math tokens."""
    s = str(text if text is not None else "").strip()
    parts = _INLINE_MATH_SPLIT_RE.split(s)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if not part:
            continue
        if idx % 2 == 1:
            out.append(part)
        else:
            pos = 0
            for m in _BARE_TEX_MACRO_RE.finditer(part):
                if m.start() > pos:
                    out.append(_escape_tex(part[pos : m.start()]))
                out.append(f"${m.group(0)}$")
                pos = m.end()
            if pos < len(part):
                out.append(_escape_tex(part[pos:]))
    return "".join(out)


def _format_si_title(title: str) -> str:
    cleaned = (title or "").strip() or "Untitled Manuscript"
    if cleaned.lower().startswith("supplementary information"):
        return cleaned
    return f"Supplementary Information: {cleaned}"


def _normalize_si_id(raw_id: Any, fallback_index: int) -> str:
    if raw_id is None or not str(raw_id).strip():
        return f"S{fallback_index}"
    s = str(raw_id).strip()
    m = re.search(r"S(\d+)", s, re.IGNORECASE)
    if m:
        return f"S{int(m.group(1))}"
    m_num = re.fullmatch(r"\d+", s)
    if m_num:
        return f"S{int(s)}"
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", s)
    return cleaned.upper() if cleaned else f"S{fallback_index}"


def _format_ref(kind: str, si_id: str) -> str:
    return _KIND_DISPLAY[kind].format(id=si_id)


def _ref_sort_key(item: tuple[str, str]) -> tuple[int, int, str]:
    kind, si_id = item
    m = re.search(r"(\d+)", si_id)
    num = int(m.group(1)) if m else 10**9
    return (_KIND_ORDER.get(kind, 99), num, si_id)


def _normalize_authors(raw_authors: Any) -> str:
    if raw_authors is None:
        return ""
    if isinstance(raw_authors, str):
        return raw_authors.strip()
    if isinstance(raw_authors, list):
        parts: list[str] = []
        for entry in raw_authors:
            if isinstance(entry, dict):
                name = str(entry.get("name", "")).strip()
                if name:
                    parts.append(name)
            elif str(entry).strip():
                parts.append(str(entry).strip())
        return ", ".join(parts)
    return str(raw_authors).strip()


def _strip_tex_comments(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        buf: list[str] = []
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "%" and (i == 0 or line[i - 1] != "\\"):
                break
            buf.append(ch)
            i += 1
        lines.append("".join(buf))
    return "\n".join(lines)


def _normalize_spec_items(spec: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    notes: list[dict[str, Any]] = []
    for idx, item in enumerate(spec.get("notes") or [], start=1):
        d = item if isinstance(item, dict) else {"body": str(item)}
        si_id = _normalize_si_id(d.get("id"), idx)
        notes.append(
            {
                "id": si_id,
                "label": f"note:{si_id}",
                "title": str(d.get("title") or f"Note {si_id}").strip(),
                "body": str(d.get("body") or "").strip(),
            }
        )

    figures: list[dict[str, Any]] = []
    for idx, item in enumerate(spec.get("figures") or [], start=1):
        d = item if isinstance(item, dict) else {"path": str(item)}
        si_id = _normalize_si_id(d.get("id"), idx)
        figures.append(
            {
                "id": si_id,
                "label": f"fig:{si_id}",
                "caption": str(d.get("caption") or "").strip(),
                "path": str(d.get("path") or "").strip(),
            }
        )

    tables: list[dict[str, Any]] = []
    for idx, item in enumerate(spec.get("tables") or [], start=1):
        d = item if isinstance(item, dict) else {}
        si_id = _normalize_si_id(d.get("id"), idx)
        headers = [str(h) for h in (d.get("headers") or [])]
        rows = [[str(c) for c in row] for row in (d.get("rows") or [])]
        tables.append(
            {
                "id": si_id,
                "label": f"tab:{si_id}",
                "caption": str(d.get("caption") or "").strip(),
                "headers": headers,
                "rows": rows,
                "note": str(d.get("note") or "").strip(),
            }
        )

    equations: list[dict[str, Any]] = []
    for idx, item in enumerate(spec.get("equations") or [], start=1):
        d = item if isinstance(item, dict) else {"expr": str(item)}
        si_id = _normalize_si_id(d.get("id"), idx)
        expr = str(d.get("expr") or "").strip()
        if expr.startswith("$$") and expr.endswith("$$") and len(expr) >= 4:
            expr = expr[2:-2].strip()
        elif expr.startswith(r"\[") and expr.endswith(r"\]") and len(expr) >= 4:
            expr = expr[2:-2].strip()
        equations.append(
            {
                "id": si_id,
                "label": f"eq:{si_id}",
                "expr": expr,
                "where": str(d.get("where") or "").strip(),
            }
        )

    return {
        "notes": notes,
        "figures": figures,
        "tables": tables,
        "equations": equations,
    }


def _extract_main_refs(main_text: str) -> set[tuple[str, str]]:
    cleaned = _strip_tex_comments(main_text)
    found: set[tuple[str, str]] = set()
    for kind, pattern in _REF_PATTERNS:
        for m in pattern.finditer(cleaned):
            raw_id = m.group(1) or m.group(2)
            if raw_id:
                found.add((kind, f"S{int(raw_id[1:])}"))
    for kind, pattern in _RANGE_PATTERNS:
        for m in pattern.finditer(cleaned):
            start, end = int(m.group(1)), int(m.group(2))
            if start <= end and (end - start) <= 200:
                for n in range(start, end + 1):
                    found.add((kind, f"S{n}"))
    return found


def _audit_cross_references(
    items: dict[str, list[dict[str, Any]]],
    main_manuscript: str | Path | None,
) -> dict[str, Any]:
    defined: set[tuple[str, str]] = set()
    for key, kind in (("figures", "fig"), ("tables", "tab"), ("equations", "eq"), ("notes", "note")):
        for entry in items[key]:
            defined.add((kind, entry["id"]))

    if main_manuscript is None:
        return {
            "audit_performed": False,
            "defined_in_si": [_format_ref(k, i) for k, i in sorted(defined, key=_ref_sort_key)],
            "cited_in_main": [],
            "missing_in_si": [],
            "uncited_in_main": [],
            "cross_ref_ok": True,
        }

    if isinstance(main_manuscript, Path):
        main_text = main_manuscript.read_text(encoding="utf-8-sig")
    else:
        candidate = Path(main_manuscript)
        if "\n" not in main_manuscript and len(main_manuscript) < 512 and candidate.is_file():
            main_text = candidate.read_text(encoding="utf-8-sig")
        else:
            main_text = str(main_manuscript)

    cited = _extract_main_refs(main_text)
    missing = sorted(cited - defined, key=_ref_sort_key)
    uncited = sorted(defined - cited, key=_ref_sort_key)

    return {
        "audit_performed": True,
        "defined_in_si": [_format_ref(k, i) for k, i in sorted(defined, key=_ref_sort_key)],
        "cited_in_main": [_format_ref(k, i) for k, i in sorted(cited, key=_ref_sort_key)],
        "missing_in_si": [_format_ref(k, i) for k, i in missing],
        "uncited_in_main": [_format_ref(k, i) for k, i in uncited],
        "cross_ref_ok": len(missing) == 0 and len(uncited) == 0,
    }


def _render_supplementary_tex(
    title: str,
    authors: str,
    venue: str,
    items: dict[str, list[dict[str, Any]]],
) -> str:
    probe_text = " ".join([title, authors, venue] + [n["title"] + " " + n["body"] for n in items["notes"]])
    has_cjk = bool(_CJK_RE.search(probe_text))

    lines: list[str] = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage[margin=2.2cm]{geometry}",
        r"\usepackage{amsmath,amssymb}",
        r"\usepackage{booktabs}",
        r"\usepackage{graphicx}",
        r"\usepackage{caption}",
        r"\usepackage[hidelinks]{hyperref}",
    ]
    if has_cjk:
        lines.append(r"\usepackage{xeCJK}")

    lines.extend(
        [
            "",
            r"% Automatic S-prefixed numbering for Supplementary Information",
            r"\renewcommand{\thefigure}{S\arabic{figure}}",
            r"\renewcommand{\thetable}{S\arabic{table}}",
            r"\renewcommand{\theequation}{S\arabic{equation}}",
            r"\renewcommand{\thesection}{Supplementary Note S\arabic{section}}",
            r"\setcounter{figure}{0}",
            r"\setcounter{table}{0}",
            r"\setcounter{equation}{0}",
            r"\setcounter{section}{0}",
            "",
            rf"\title{{{_escape_tex(_format_si_title(title))}}}",
            rf"\author{{{_escape_tex(authors)}}}",
            rf"\date{{{_escape_tex(venue)}}}",
            "",
            r"\begin{document}",
            r"\maketitle",
            r"\tableofcontents",
            r"\clearpage",
            "",
        ]
    )

    for note in items["notes"]:
        note_title = _escape_tex(note["title"])
        lines.append(r"\refstepcounter{section}")
        lines.append(rf"\section*{{\raggedright \thesection: {note_title}}}")
        lines.append(rf"\addcontentsline{{toc}}{{section}}{{\thesection: {note_title}}}")
        lines.append(rf"\label{{{note['label']}}}")
        for para in re.split(r"\n\s*\n", note["body"]):
            p = para.strip()
            if p:
                lines.append(_escape_tex(p))
                lines.append("")

    if items["figures"]:
        lines.append(r"\section*{Supplementary Figures}")
        lines.append("")
        for fig in items["figures"]:
            lines.append(r"\begin{figure}[htbp]")
            lines.append(r"  \centering")
            if fig["path"]:
                img_posix = Path(fig["path"]).as_posix()
                lines.append(rf"  \includegraphics[width=0.92\linewidth]{{{img_posix}}}")
            else:
                lines.append(r"  \fbox{\parbox{0.85\linewidth}{\centering Missing figure path}}")
            lines.append(rf"  \caption{{{_escape_tex(fig['caption'])}}}")
            lines.append(rf"  \label{{{fig['label']}}}")
            lines.append(r"\end{figure}")
            lines.append("")

    if items["tables"]:
        lines.append(r"\section*{Supplementary Tables}")
        lines.append("")
        for tab in items["tables"]:
            headers = tab["headers"] or ["Column 1"]
            col_spec = "l" + "r" * max(0, len(headers) - 1)
            lines.append(r"\begin{table}[htbp]")
            lines.append(r"  \centering")
            lines.append(rf"  \caption{{{_escape_tex(tab['caption'])}}}")
            lines.append(rf"  \label{{{tab['label']}}}")
            lines.append(rf"  \begin{{tabular}}{{{col_spec}}}")
            lines.append(r"    \toprule")
            lines.append("    " + " & ".join(rf"\textbf{{{_escape_tex(h)}}}" for h in headers) + r" \\")
            lines.append(r"    \midrule")
            for row in tab["rows"]:
                padded = list(row) + [""] * max(0, len(headers) - len(row))
                lines.append("    " + " & ".join(_escape_tex(c) for c in padded[: len(headers)]) + r" \\")
            lines.append(r"    \bottomrule")
            lines.append(r"  \end{tabular}")
            if tab["note"]:
                lines.append(rf"  \par\smallskip\footnotesize {_escape_tex(tab['note'])}")
            lines.append(r"\end{table}")
            lines.append("")

    if items["equations"]:
        lines.append(r"\section*{Supplementary Equations}")
        lines.append("")
        for eq in items["equations"]:
            lines.append(r"\begin{equation}")
            lines.append(rf"  \label{{{eq['label']}}}")
            lines.append(f"  {eq['expr']}")
            lines.append(r"\end{equation}")
            if eq["where"]:
                where_clean = eq["where"].rstrip(". ")
                lines.append(rf"\noindent where {_escape_tex_preserving_math(where_clean)}.")
            lines.append("")

    lines.append(r"\end{document}")
    lines.append("")
    return "\n".join(lines)


def _set_cell_borders(cell: Any, *, top: dict[str, Any] | None = None, bottom: dict[str, Any] | None = None) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:tcBorders"))
    if existing is not None:
        tc_pr.remove(existing)
    borders = OxmlElement("w:tcBorders")
    for side, spec in (("top", top), ("bottom", bottom), ("left", None), ("right", None)):
        el = OxmlElement(f"w:{side}")
        if spec is None:
            el.set(qn("w:val"), "none")
        else:
            el.set(qn("w:val"), str(spec.get("val", "single")))
            el.set(qn("w:sz"), str(spec.get("sz", 6)))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), str(spec.get("color", "1F2937")))
        borders.append(el)
    tc_pr.append(borders)


def _build_supplementary_docx(
    docx_path: Path,
    title: str,
    authors: str,
    venue: str,
    items: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    try:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Inches, Pt, RGBColor
    except ImportError as exc:
        return {"ok": False, "error": f"python-docx unavailable: {exc}"}

    doc = Document()
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title_p.add_run(_format_si_title(title))
    title_run.bold = True
    title_run.font.size = Pt(16)
    title_run.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

    if authors:
        auth_p = doc.add_paragraph()
        auth_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        auth_run = auth_p.add_run(authors)
        auth_run.font.size = Pt(10.5)

    if venue:
        venue_p = doc.add_paragraph()
        venue_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        venue_run = venue_p.add_run(venue)
        venue_run.italic = True
        venue_run.font.size = Pt(10)
        venue_run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    for note in items["notes"]:
        doc.add_heading(f"Supplementary Note {note['id']}: {note['title']}", level=1)
        for para in re.split(r"\n\s*\n", note["body"]):
            p_text = para.strip()
            if p_text:
                p = doc.add_paragraph(p_text)
                p.paragraph_format.space_after = Pt(6)

    if items["figures"]:
        doc.add_heading("Supplementary Figures", level=1)
        for fig in items["figures"]:
            fig_path = Path(fig["path"]) if fig["path"] else None
            if (
                fig_path
                and fig_path.is_file()
                and fig_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff"}
            ):
                pic_p = doc.add_paragraph()
                pic_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pic_p.paragraph_format.keep_with_next = True
                pic_p.add_run().add_picture(str(fig_path), width=Inches(5.8))
            cap_p = doc.add_paragraph()
            cap_label = cap_p.add_run(f"Fig. {fig['id']}. ")
            cap_label.bold = True
            cap_label.font.size = Pt(10)
            cap_body = cap_p.add_run(fig["caption"])
            cap_body.font.size = Pt(10)
            cap_p.paragraph_format.space_after = Pt(10)

    if items["tables"]:
        doc.add_heading("Supplementary Tables", level=1)
        top_rule = {"val": "single", "sz": 12, "color": "1F2937"}
        mid_rule = {"val": "single", "sz": 6, "color": "1F2937"}
        bot_rule = {"val": "single", "sz": 12, "color": "1F2937"}

        for tab in items["tables"]:
            headers = tab["headers"] or ["Column 1"]
            rows = tab["rows"]
            cap_p = doc.add_paragraph()
            cap_p.paragraph_format.space_before = Pt(8)
            cap_p.paragraph_format.space_after = Pt(4)
            cap_p.paragraph_format.keep_with_next = True
            lbl = cap_p.add_run(f"Table {tab['id']}. ")
            lbl.bold = True
            lbl.font.size = Pt(10)
            cap_r = cap_p.add_run(tab["caption"])
            cap_r.font.size = Pt(10)

            table = doc.add_table(rows=1 + len(rows), cols=len(headers))
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            table.autofit = True

            hdr_row = table.rows[0]
            tr_pr = hdr_row._tr.get_or_add_trPr()
            if tr_pr.find(qn("w:tblHeader")) is None:
                tr_pr.append(OxmlElement("w:tblHeader"))
            if tr_pr.find(qn("w:cantSplit")) is None:
                tr_pr.append(OxmlElement("w:cantSplit"))

            for c_idx, h_text in enumerate(headers):
                cell = hdr_row.cells[c_idx]
                _set_cell_borders(cell, top=top_rule, bottom=bot_rule if not rows else mid_rule)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
                r = p.add_run(str(h_text))
                r.bold = True
                r.font.size = Pt(9.5)

            for r_idx, r_data in enumerate(rows):
                row_obj = table.rows[r_idx + 1]
                r_tr_pr = row_obj._tr.get_or_add_trPr()
                if r_tr_pr.find(qn("w:cantSplit")) is None:
                    r_tr_pr.append(OxmlElement("w:cantSplit"))
                is_last = r_idx == len(rows) - 1
                padded = list(r_data) + [""] * max(0, len(headers) - len(r_data))
                for c_idx in range(len(headers)):
                    cell = row_obj.cells[c_idx]
                    _set_cell_borders(cell, bottom=bot_rule if is_last else None)
                    p = cell.paragraphs[0]
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
                    r = p.add_run(str(padded[c_idx]))
                    r.font.size = Pt(9.5)

            if tab["note"]:
                note_p = doc.add_paragraph()
                note_p.paragraph_format.space_before = Pt(3)
                note_p.paragraph_format.space_after = Pt(8)
                nr = note_p.add_run(tab["note"])
                nr.italic = True
                nr.font.size = Pt(8.5)
                nr.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    if items["equations"]:
        doc.add_heading("Supplementary Equations", level=1)
        _to_omml = None
        try:
            import docx_builder as _db

            _to_omml = getattr(_db, "_latex_to_omml_element", None)
        except Exception:
            _to_omml = None

        for eq in items["equations"]:
            eq_p = doc.add_paragraph()
            eq_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            eq_p.paragraph_format.space_before = Pt(6)
            eq_p.paragraph_format.space_after = Pt(4)
            omml_ok = False
            if _to_omml is not None:
                try:
                    eq_p._p.append(_to_omml(eq["expr"]))
                    omml_ok = True
                except Exception:
                    omml_ok = False
            if not omml_ok:
                er = eq_p.add_run(eq["expr"])
                er.italic = True
                er.font.size = Pt(10.5)
            lbl = eq_p.add_run(f"    (Eq. {eq['id']})")
            lbl.bold = True
            lbl.font.size = Pt(9.5)
            if eq["where"]:
                where_clean = eq["where"].strip().rstrip(". ")
                wp = doc.add_paragraph()
                wp.paragraph_format.space_after = Pt(6)
                wp.add_run("where ")
                parts = _INLINE_MATH_SPLIT_RE.split(where_clean)
                for idx, part in enumerate(parts):
                    if not part:
                        continue
                    if idx % 2 == 1:
                        inner = part[1:-1].strip()
                        if _to_omml is not None and inner:
                            try:
                                wp._p.append(_to_omml(inner))
                                continue
                            except Exception:
                                pass
                        r_m = wp.add_run(inner)
                        r_m.italic = True
                    else:
                        pos = 0
                        for m in _BARE_TEX_MACRO_RE.finditer(part):
                            if m.start() > pos:
                                wp.add_run(part[pos : m.start()])
                            tok = m.group(0)
                            if _to_omml is not None:
                                try:
                                    wp._p.append(_to_omml(tok))
                                    pos = m.end()
                                    continue
                                except Exception:
                                    pass
                            r_m = wp.add_run(tok)
                            r_m.italic = True
                            pos = m.end()
                        if pos < len(part):
                            wp.add_run(part[pos:])
                wp.add_run(".")

    doc.save(str(docx_path))
    return {"ok": True, "path": str(docx_path)}


def build_supplementary_pack(
    spec: dict[str, Any],
    out_dir: str | Path,
    *,
    main_manuscript: str | Path | None = None,
    compile_pdf: bool = False,
    build_docx: bool = True,
) -> dict[str, Any]:
    """构建 Supplementary Information 自动打包产物并执行正文交叉引用审计。"""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    title = str(spec.get("title") or "").strip()
    authors = _normalize_authors(spec.get("authors"))
    venue = str(spec.get("venue") or "").strip()
    items = _normalize_spec_items(spec)

    tex_path = target_dir / "supplementary.tex"
    tex_source = _render_supplementary_tex(title, authors, venue, items)
    tex_path.write_text(tex_source, encoding="utf-8")

    docx_path: Path | None = None
    docx_result: dict[str, Any] | None = None
    if build_docx:
        docx_path = target_dir / "supplementary.docx"
        docx_result = _build_supplementary_docx(docx_path, title, authors, venue, items)
        if not docx_result.get("ok"):
            docx_path = None

    pdf_path: Path | None = None
    pdf_compiled = False
    pdf_error: str | None = None
    if compile_pdf:
        tectonic_bin: str | None = None
        tex_env: dict[str, str] | None = None
        try:
            import latex_builder as _lb

            _eng, _exe = _lb.detect_tex_engine(target_dir)
            if _eng == "tectonic" and _exe:
                tectonic_bin = _exe
                tex_env = _lb._build_tex_env()
        except Exception:
            tectonic_bin = None
        if not tectonic_bin:
            tectonic_bin = shutil.which("tectonic")
        if not tectonic_bin:
            for _fb in (Path("D:/Tectonic/tectonic.exe"), Path("C:/Tectonic/tectonic.exe")):
                if _fb.is_file():
                    tectonic_bin = str(_fb)
                    break
        if not tectonic_bin:
            pdf_error = "tectonic executable not found on PATH"
        else:
            proc = subprocess.run(
                [tectonic_bin, "--outdir", str(target_dir), str(tex_path)],
                cwd=target_dir,
                env=tex_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
            candidate_pdf = target_dir / "supplementary.pdf"
            if proc.returncode == 0 and candidate_pdf.is_file():
                pdf_path = candidate_pdf
                pdf_compiled = True
            else:
                pdf_error = (proc.stderr or proc.stdout or f"tectonic exited with {proc.returncode}").strip()

    audit = _audit_cross_references(items, main_manuscript)

    manifest_path = target_dir / "si_manifest.json"
    manifest: dict[str, Any] = {
        "schema_version": "yf-design.si-manifest/v1",
        "title": title,
        "authors": authors,
        "venue": venue,
        "counts": {k: len(v) for k, v in items.items()},
        "items": items,
        "outputs": {
            "tex": str(tex_path),
            "docx": str(docx_path) if docx_path else None,
            "pdf": str(pdf_path) if pdf_path else None,
            "manifest": str(manifest_path),
        },
        "pdf_compiled": pdf_compiled,
        "pdf_error": pdf_error,
        "audit": audit,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "tex_path": str(tex_path),
        "docx_path": str(docx_path) if docx_path else None,
        "docx_error": docx_result.get("error") if docx_result and not docx_result.get("ok") else None,
        "pdf_path": str(pdf_path) if pdf_path else None,
        "pdf_compiled": pdf_compiled,
        "pdf_error": pdf_error,
        "manifest_path": str(manifest_path),
        "counts": manifest["counts"],
        "items": items,
        "audit": audit,
        "missing_in_si": audit["missing_in_si"],
        "uncited_in_main": audit["uncited_in_main"],
        "cross_ref_ok": audit["cross_ref_ok"],
    }


def register_supplementary_subparser(sub: Any) -> Any:
    """在 latex_builder CLI 上注册 supplementary 子命令。"""
    p_si = sub.add_parser(
        "supplementary",
        help="自动打包 Supplementary Information（S 前缀 LaTeX/DOCX/可选 PDF）并审计正文交叉引用",
    )
    p_si.add_argument("spec", type=Path, help="SI 结构化 JSON 文件路径")
    p_si.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_si.add_argument("--main-text", type=Path, default=None, help="可选：正文 .tex/.md/.txt 路径，用于交叉引用审计")
    p_si.add_argument("--compile-pdf", action="store_true", help="调用 Tectonic 编译 supplementary.pdf")
    p_si.add_argument("--no-docx", action="store_true", help="跳过生成 supplementary.docx")
    p_si.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化结果")
    return p_si


def run_supplementary_cli(args: Any) -> int:
    """执行 latex_builder.py supplementary CLI。"""
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
    res = build_supplementary_pack(
        spec,
        args.out_dir,
        main_manuscript=args.main_text,
        compile_pdf=bool(args.compile_pdf),
        build_docx=not bool(args.no_docx),
    )
    if getattr(args, "as_json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        counts = res["counts"]
        print(
            f"SI pack generated: {res['tex_path']} "
            f"(notes={counts['notes']}, figures={counts['figures']}, "
            f"tables={counts['tables']}, equations={counts['equations']}, "
            f"cross_ref_ok={res['cross_ref_ok']})"
        )
    return 0 if res.get("ok") else 1
