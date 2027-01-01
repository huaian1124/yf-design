"""yf-design v5.51.0 Pillar 4: Top-Journal Cover Letter & Cell Press STAR Methods KRT Engine.

Zero new third-party dependencies (MIT): uses only Python standard library,
`python-docx`, and `openpyxl` (already bundled runtime dependencies).

Exports:
- `SUPPORTED_COVER_VENUES`
- `VENUE_CONVENTIONS`
- `KRT_CATEGORIES`
- `build_cover_letter(spec, out_dir) -> dict`
- `build_star_methods_krt(spec, out_dir) -> dict`
"""
from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path
from typing import Any

SUPPORTED_COVER_VENUES: tuple[str, ...] = (
    "nature",
    "science",
    "cell",
    "nejm",
    "lancet",
    "neurips",
    "cvpr",
)

VENUE_CONVENTIONS: dict[str, dict[str, Any]] = {
    "nature": {
        "journal_name": "Nature",
        "salutation": "Dear Editors,",
        "article_type_default": "Article",
        "focus_note": "Emphasize broad conceptual advance, interdisciplinary significance, and immediate general interest.",
        "reviewer_note": "You may suggest up to 5 suitable referees and request exclusion of up to 3 reviewers.",
        "declarations": ("originality", "competing_interests", "data_availability", "code_availability", "ethics"),
    },
    "science": {
        "journal_name": "Science",
        "salutation": "Dear Editors,",
        "article_type_default": "Research Article",
        "focus_note": "Highlight why the advance represents a major milestone across scientific disciplines.",
        "reviewer_note": "Suggest 3–5 impartial referees and list any conflicted reviewers to exclude.",
        "declarations": ("originality", "competing_interests", "data_availability", "code_availability", "ethics"),
    },
    "cell": {
        "journal_name": "Cell",
        "salutation": "Dear Editors,",
        "article_type_default": "Article",
        "focus_note": "Articulate the mechanistic depth, conceptual novelty, and relevance to biology.",
        "reviewer_note": "Include suggested reviewers and any excluded reviewers; note STAR Methods compliance.",
        "declarations": ("originality", "competing_interests", "data_availability", "code_availability", "ethics"),
    },
    "nejm": {
        "journal_name": "The New England Journal of Medicine",
        "salutation": "Dear Editor-in-Chief,",
        "article_type_default": "Original Article",
        "focus_note": "Lead with clinical impact, trial/cohort rigor, and direct implications for patient care.",
        "reviewer_note": "State any related prior publications and clinical trial registration if applicable.",
        "declarations": ("originality", "competing_interests", "data_availability", "ethics"),
    },
    "lancet": {
        "journal_name": "The Lancet",
        "salutation": "Dear Editors,",
        "article_type_default": "Article",
        "focus_note": "Highlight added value relative to existing clinical evidence and global health relevance.",
        "reviewer_note": "Confirm STROBE/CONSORT/TRIPOD+AI reporting guideline adherence and ethics approval.",
        "declarations": ("originality", "competing_interests", "data_availability", "ethics"),
    },
    "neurips": {
        "journal_name": "NeurIPS",
        "salutation": "Dear Program Chairs and Area Chairs,",
        "article_type_default": "Conference Paper",
        "focus_note": "Summarize algorithmic/theoretical contribution, empirical rigor, and reproducibility.",
        "reviewer_note": "Ensure double-blind anonymity is preserved in the submitted manuscript.",
        "declarations": ("originality", "competing_interests", "data_availability", "code_availability", "ethics"),
    },
    "cvpr": {
        "journal_name": "CVPR",
        "salutation": "Dear Program Chairs and Area Chairs,",
        "article_type_default": "Conference Paper",
        "focus_note": "Highlight vision task novelty, benchmark gains, ablation clarity, and open code plan.",
        "reviewer_note": "Ensure double-blind anonymity and supplementary material compliance.",
        "declarations": ("originality", "competing_interests", "data_availability", "code_availability", "ethics"),
    },
}

_DEFAULT_DECLARATIONS: dict[str, tuple[str, str]] = {
    "originality": (
        "Originality and Exclusive Submission",
        "This manuscript is original work, has not been published previously, and is not under consideration elsewhere. All authors have approved the manuscript and agree with its submission.",
    ),
    "competing_interests": (
        "Competing Interests",
        "The authors declare no competing financial or non-financial interests.",
    ),
    "data_availability": (
        "Data Availability",
        "All data supporting the findings of this study are available from the corresponding author or in the public repositories cited in the manuscript.",
    ),
    "code_availability": (
        "Code Availability",
        "Custom analysis scripts and software used in this study are available upon publication in a public repository.",
    ),
    "ethics": (
        "Ethics and Compliance",
        "All human or animal research protocols were approved by the relevant institutional review boards or ethics committees, and informed consent was obtained where applicable.",
    ),
}

KRT_CATEGORIES: tuple[str, ...] = (
    "Antibodies",
    "Bacterial and virus strains",
    "Biological samples",
    "Chemicals, peptides, and recombinant proteins",
    "Critical commercial assays",
    "Deposited data",
    "Experimental models: Cell lines",
    "Experimental models: Organisms/strains",
    "Oligonucleotides",
    "Recombinant DNA",
    "Software and algorithms",
    "Other",
)

_KRT_CATEGORY_ALIASES: dict[str, str] = {
    "antibody": "Antibodies",
    "antibodies": "Antibodies",
    "bacterial and virus strains": "Bacterial and virus strains",
    "bacteria": "Bacterial and virus strains",
    "viruses": "Bacterial and virus strains",
    "virus strains": "Bacterial and virus strains",
    "biological samples": "Biological samples",
    "samples": "Biological samples",
    "chemicals": "Chemicals, peptides, and recombinant proteins",
    "chemicals, peptides, and recombinant proteins": "Chemicals, peptides, and recombinant proteins",
    "peptides": "Chemicals, peptides, and recombinant proteins",
    "reagents": "Chemicals, peptides, and recombinant proteins",
    "assays": "Critical commercial assays",
    "commercial assays": "Critical commercial assays",
    "critical commercial assays": "Critical commercial assays",
    "data": "Deposited data",
    "deposited data": "Deposited data",
    "deposited_data": "Deposited data",
    "datasets": "Deposited data",
    "cell lines": "Experimental models: Cell lines",
    "cell_lines": "Experimental models: Cell lines",
    "experimental models: cell lines": "Experimental models: Cell lines",
    "organisms": "Experimental models: Organisms/strains",
    "organisms/strains": "Experimental models: Organisms/strains",
    "strains": "Experimental models: Organisms/strains",
    "experimental models: organisms/strains": "Experimental models: Organisms/strains",
    "oligonucleotides": "Oligonucleotides",
    "primers": "Oligonucleotides",
    "oligos": "Oligonucleotides",
    "recombinant dna": "Recombinant DNA",
    "plasmids": "Recombinant DNA",
    "software": "Software and algorithms",
    "software and algorithms": "Software and algorithms",
    "algorithms": "Software and algorithms",
    "code": "Software and algorithms",
    "other": "Other",
}

_RRID_TOKEN_RE = re.compile(r"\bRRID:\s*([A-Za-z0-9_\-]+)", re.IGNORECASE)
_RRID_VALID_RE = re.compile(
    r"^(?:AB|CVCL|SCR|IMSR|MMRRC|BDSC|Addgene|DGGR|NIG|ZFIN|RGD|WB|FB|SAMD|BSJ)_[A-Za-z0-9\-]+$",
    re.IGNORECASE,
)
_CAT_RE = re.compile(r"\b(?:Cat\.?\s*#?|Catalog\s*(?:No\.?|#)?|Item\s*#?)\s*[:#]?\s*[A-Za-z0-9\-]+", re.IGNORECASE)
_CAS_RE = re.compile(r"\bCAS\s*[:#]?\s*\d{2,7}-\d{2}-\d\b", re.IGNORECASE)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,;]+", re.IGNORECASE)
_ACCESSION_RE = re.compile(
    r"\b(?:GSE\d+|GSM\d+|SRP\d+|SRR\d+|PRJNA\d+|PRJEB\d+|E-[A-Z]+-\d+|PXD\d+|EGAS\d+|PDB:\s*[0-9A-Za-z]{4}|https?://\S+)",
    re.IGNORECASE,
)


def _escape_latex(text: str) -> str:
    """Escape plain text safely for LaTeX output."""
    s = str(text)
    replacements = (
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
    for src, dst in replacements:
        s = s.replace(src, dst)
    return s


def _escape_md_cell(text: str) -> str:
    """Escape pipe characters and collapse newlines for Markdown tables."""
    return " ".join(str(text).replace("|", r"\|").split())


def _normalize_venue(raw: str | None) -> str:
    venue = str(raw or "nature").strip().lower()
    if venue not in VENUE_CONVENTIONS:
        supported = ", ".join(SUPPORTED_COVER_VENUES)
        raise ValueError(f"Unsupported venue {venue!r}. Expected one of: {supported}.")
    return venue


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(existing)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex.lstrip("#").upper())
    tc_pr.append(shd)


def _set_row_header(row: Any) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(OxmlElement("w:tblHeader"))
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _set_row_cant_split(row: Any) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _set_table_borders(table: Any, color: str = "BFBFBF") -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tbl_pr = table._tbl.tblPr
    for existing in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "bottom", "insideH"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "6" if edge in ("top", "bottom") else "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "2F3E4E" if edge in ("top", "bottom") else color)
        borders.append(el)
    for edge in ("left", "right", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        borders.append(el)
    tbl_pr.append(borders)


def _format_person_entry(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        name = str(item.get("name", "")).strip()
        aff = str(item.get("affiliation") or item.get("institution") or "").strip()
        email = str(item.get("email", "")).strip()
        reason = str(item.get("reason") or item.get("expertise") or "").strip()
        parts = [p for p in (name, aff, email) if p]
        head = ", ".join(parts)
        return f"{head} — {reason}" if (head and reason) else (head or reason)
    return str(item).strip()


def _normalize_authors(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        return [raw.strip()] if raw.strip() else []
    out: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            name = str(item.get("name", "")).strip()
            if name:
                out.append(name)
        else:
            s = str(item).strip()
            if s:
                out.append(s)
    return out


def _normalize_corresponding(raw: Any) -> dict[str, str]:
    if isinstance(raw, dict):
        return {
            "name": str(raw.get("name", "")).strip(),
            "affiliation": str(raw.get("affiliation") or raw.get("institution") or "").strip(),
            "email": str(raw.get("email", "")).strip(),
            "orcid": str(raw.get("orcid", "")).strip(),
            "address": str(raw.get("address", "")).strip(),
        }
    if isinstance(raw, str) and raw.strip():
        return {"name": raw.strip(), "affiliation": "", "email": "", "orcid": "", "address": ""}
    return {"name": "Corresponding Author", "affiliation": "", "email": "", "orcid": "", "address": ""}


def _normalize_cover_letter_spec(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise ValueError("Cover letter spec must be a JSON object.")
    venue = _normalize_venue(spec.get("venue"))
    conv = VENUE_CONVENTIONS[venue]

    title = str(spec.get("title") or spec.get("manuscript_title") or "").strip() or "Untitled Manuscript"
    article_type = str(
        spec.get("article_type") or spec.get("manuscript_type") or conv["article_type_default"]
    ).strip()
    letter_date = str(spec.get("date") or _dt.date.today().isoformat()).strip()
    editor_name = str(spec.get("editor_name") or "").strip()
    salutation = f"Dear {editor_name}," if editor_name else conv["salutation"]

    novelty_pitch = str(
        spec.get("novelty_pitch") or spec.get("significance") or spec.get("pitch") or ""
    ).strip()
    why_venue = str(spec.get("why_venue") or "").strip()

    raw_findings = spec.get("key_findings") or []
    if isinstance(raw_findings, str):
        key_findings = [raw_findings.strip()] if raw_findings.strip() else []
    else:
        key_findings = [str(f).strip() for f in raw_findings if str(f).strip()]

    suggested_reviewers = [
        _format_person_entry(r) for r in (spec.get("suggested_reviewers") or []) if _format_person_entry(r)
    ]
    excluded_reviewers = [
        _format_person_entry(r) for r in (spec.get("excluded_reviewers") or []) if _format_person_entry(r)
    ]

    raw_decl = spec.get("declarations") or {}
    declarations: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    for key in conv["declarations"]:
        label, default_text = _DEFAULT_DECLARATIONS[key]
        val = str(raw_decl.get(key, "")).strip() if isinstance(raw_decl, dict) else ""
        declarations.append((label, val or default_text))
        seen_keys.add(key)
    if isinstance(raw_decl, dict):
        for key, val in raw_decl.items():
            if key in seen_keys:
                continue
            text = str(val).strip()
            if text:
                label = _DEFAULT_DECLARATIONS.get(key, (key.replace("_", " ").title(), ""))[0]
                declarations.append((label, text))

    corr = _normalize_corresponding(spec.get("corresponding_author"))
    authors = _normalize_authors(spec.get("authors"))

    warnings: list[str] = []
    if not novelty_pitch:
        warnings.append("Missing novelty_pitch; generated placeholder opening paragraph.")
    if not key_findings:
        warnings.append("No key_findings provided; bullet list omitted.")
    if not corr.get("email"):
        warnings.append("Corresponding author email is missing.")

    return {
        "venue": venue,
        "journal_name": conv["journal_name"],
        "focus_note": conv["focus_note"],
        "reviewer_note": conv["reviewer_note"],
        "title": title,
        "article_type": article_type,
        "date": letter_date,
        "salutation": salutation,
        "authors": authors,
        "corresponding_author": corr,
        "novelty_pitch": novelty_pitch,
        "why_venue": why_venue,
        "key_findings": key_findings,
        "suggested_reviewers": suggested_reviewers,
        "excluded_reviewers": excluded_reviewers,
        "declarations": declarations,
        "warnings": warnings,
    }


def _render_cover_letter_md(data: dict[str, Any]) -> str:
    corr = data["corresponding_author"]
    lines: list[str] = [
        f"# Cover Letter — {data['journal_name']}",
        "",
        f"**Date:** {data['date']}  ",
        f"**Manuscript Title:** {data['title']}  ",
        f"**Article Type:** {data['article_type']}  ",
    ]
    if data["authors"]:
        lines.append(f"**Authors:** {', '.join(data['authors'])}  ")
    lines.extend(["", data["salutation"], ""])

    lines.append(
        f"We are pleased to submit our {data['article_type']} entitled "
        f"**\"{data['title']}\"** for consideration for publication in *{data['journal_name']}*."
    )
    lines.append("")

    if data["novelty_pitch"]:
        lines.extend([data["novelty_pitch"], ""])
    if data["why_venue"]:
        lines.extend([data["why_venue"], ""])

    if data["key_findings"]:
        lines.append("## Key Findings")
        lines.append("")
        for item in data["key_findings"]:
            lines.append(f"- {item}")
        lines.append("")

    if data["suggested_reviewers"] or data["excluded_reviewers"]:
        lines.append("## Reviewer Suggestions")
        lines.append("")
        if data["suggested_reviewers"]:
            lines.append("### Suggested Reviewers")
            lines.append("")
            for r in data["suggested_reviewers"]:
                lines.append(f"- {r}")
            lines.append("")
        if data["excluded_reviewers"]:
            lines.append("### Excluded Reviewers")
            lines.append("")
            for r in data["excluded_reviewers"]:
                lines.append(f"- {r}")
            lines.append("")

    lines.append("## Required Declarations")
    lines.append("")
    for label, text in data["declarations"]:
        lines.append(f"- **{label}:** {text}")
    lines.append("")

    lines.extend([
        "Thank you for your time and consideration. We look forward to hearing from you.",
        "",
        "Sincerely,",
        "",
        f"**{corr['name']}**",
    ])
    if corr["affiliation"]:
        lines.append(corr["affiliation"])
    if corr["email"]:
        lines.append(f"Email: {corr['email']}")
    if corr["orcid"]:
        lines.append(f"ORCID: {corr['orcid']}")
    if corr["address"]:
        lines.append(corr["address"])
    lines.append("")
    return "\n".join(lines)


def _render_cover_letter_tex(data: dict[str, Any]) -> str:
    corr = data["corresponding_author"]
    esc = _escape_latex
    lines: list[str] = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage[margin=2.4cm]{geometry}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage{hyperref}",
        r"\setlength{\parindent}{0pt}",
        r"\setlength{\parskip}{0.65\baselineskip}",
        r"\begin{document}",
        "",
        rf"\textbf{{Date:}} {esc(data['date'])} \\",
        rf"\textbf{{Target Venue:}} {esc(data['journal_name'])} ({esc(data['article_type'])}) \\",
        rf"\textbf{{Manuscript Title:}} {esc(data['title'])} \\",
    ]
    if data["authors"]:
        lines.append(rf"\textbf{{Authors:}} {esc(', '.join(data['authors']))} \\")
    lines.extend([
        "",
        r"\medskip",
        esc(data["salutation"]),
        "",
        (
            f"We are pleased to submit our {esc(data['article_type'])} entitled "
            rf"\textbf{{``{esc(data['title'])}''}} for consideration for publication in "
            rf"\textit{{{esc(data['journal_name'])}}}."
        ),
        "",
    ])
    if data["novelty_pitch"]:
        lines.extend([esc(data["novelty_pitch"]), ""])
    if data["why_venue"]:
        lines.extend([esc(data["why_venue"]), ""])

    if data["key_findings"]:
        lines.append(r"\section*{Key Findings}")
        lines.append(r"\begin{itemize}")
        for item in data["key_findings"]:
            lines.append(rf"  \item {esc(item)}")
        lines.append(r"\end{itemize}")
        lines.append("")

    if data["suggested_reviewers"] or data["excluded_reviewers"]:
        lines.append(r"\section*{Reviewer Suggestions}")
        if data["suggested_reviewers"]:
            lines.append(r"\subsection*{Suggested Reviewers}")
            lines.append(r"\begin{itemize}")
            for r in data["suggested_reviewers"]:
                lines.append(rf"  \item {esc(r)}")
            lines.append(r"\end{itemize}")
        if data["excluded_reviewers"]:
            lines.append(r"\subsection*{Excluded Reviewers}")
            lines.append(r"\begin{itemize}")
            for r in data["excluded_reviewers"]:
                lines.append(rf"  \item {esc(r)}")
            lines.append(r"\end{itemize}")
        lines.append("")

    lines.append(r"\section*{Required Declarations}")
    lines.append(r"\begin{itemize}")
    for label, text in data["declarations"]:
        lines.append(rf"  \item \textbf{{{esc(label)}:}} {esc(text)}")
    lines.append(r"\end{itemize}")
    lines.append("")

    lines.extend([
        "Thank you for your time and consideration. We look forward to hearing from you.",
        "",
        "Sincerely,",
        "",
        rf"\textbf{{{esc(corr['name'])}}} \\",
    ])
    if corr["affiliation"]:
        lines.append(rf"{esc(corr['affiliation'])} \\")
    if corr["email"]:
        lines.append(rf"Email: {esc(corr['email'])} \\")
    if corr["orcid"]:
        lines.append(rf"ORCID: {esc(corr['orcid'])} \\")
    if corr["address"]:
        lines.append(rf"{esc(corr['address'])} \\")
    lines.extend(["", r"\end{document}", ""])
    return "\n".join(lines)


def _write_cover_letter_docx(data: dict[str, Any], docx_path: Path) -> None:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(0.95)
        section.right_margin = Inches(0.95)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    title_p = doc.add_paragraph()
    title_run = title_p.add_run(f"Cover Letter — {data['journal_name']}")
    title_run.bold = True
    title_run.font.size = Pt(15)
    title_run.font.color.rgb = RGBColor(0x1F, 0x3A, 0x56)

    meta_lines = [
        f"Date: {data['date']}",
        f"Manuscript Title: {data['title']}",
        f"Article Type: {data['article_type']}",
    ]
    if data["authors"]:
        meta_lines.append(f"Authors: {', '.join(data['authors'])}")
    meta_p = doc.add_paragraph()
    meta_p.paragraph_format.space_after = Pt(10)
    for idx, line in enumerate(meta_lines):
        run = meta_p.add_run(line + ("\n" if idx < len(meta_lines) - 1 else ""))
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0x4A, 0x55, 0x68)

    doc.add_paragraph(data["salutation"])

    opening = doc.add_paragraph()
    opening.add_run(f"We are pleased to submit our {data['article_type']} entitled ")
    r_title = opening.add_run(f"\"{data['title']}\"")
    r_title.bold = True
    opening.add_run(" for consideration for publication in ")
    r_venue = opening.add_run(data["journal_name"])
    r_venue.italic = True
    opening.add_run(".")

    if data["novelty_pitch"]:
        doc.add_paragraph(data["novelty_pitch"])
    if data["why_venue"]:
        doc.add_paragraph(data["why_venue"])

    if data["key_findings"]:
        doc.add_heading("Key Findings", level=2)
        for item in data["key_findings"]:
            doc.add_paragraph(item, style="List Bullet")

    if data["suggested_reviewers"] or data["excluded_reviewers"]:
        doc.add_heading("Reviewer Suggestions", level=2)
        if data["suggested_reviewers"]:
            if data["excluded_reviewers"]:
                p_sub = doc.add_paragraph()
                r_sub = p_sub.add_run("Suggested Reviewers")
                r_sub.bold = True
            for r in data["suggested_reviewers"]:
                doc.add_paragraph(r, style="List Bullet")
        if data["excluded_reviewers"]:
            p_exc = doc.add_paragraph()
            r_exc = p_exc.add_run("Excluded Reviewers")
            r_exc.bold = True
            for r in data["excluded_reviewers"]:
                doc.add_paragraph(r, style="List Bullet")

    doc.add_heading("Required Declarations", level=2)
    for label, text in data["declarations"]:
        p = doc.add_paragraph()
        r_lbl = p.add_run(f"{label}: ")
        r_lbl.bold = True
        p.add_run(text)

    doc.add_paragraph(
        "Thank you for your time and consideration. We look forward to hearing from you."
    )
    doc.add_paragraph("Sincerely,")

    corr = data["corresponding_author"]
    sig = doc.add_paragraph()
    r_name = sig.add_run(corr["name"])
    r_name.bold = True
    for extra in (
        corr["affiliation"],
        f"Email: {corr['email']}" if corr["email"] else "",
        f"ORCID: {corr['orcid']}" if corr["orcid"] else "",
        corr["address"],
    ):
        if extra:
            sig.add_run("\n" + extra)

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))


def build_cover_letter(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate top-journal cover letter bundles (`.md`, `.tex`, `.docx`)."""
    data = _normalize_cover_letter_spec(spec)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    md_text = _render_cover_letter_md(data)
    tex_text = _render_cover_letter_tex(data)

    md_path = out_path / "cover_letter.md"
    tex_path = out_path / "cover_letter.tex"
    docx_path = out_path / "cover_letter.docx"

    md_path.write_text(md_text, encoding="utf-8")
    tex_path.write_text(tex_text, encoding="utf-8")
    _write_cover_letter_docx(data, docx_path)

    return {
        "ok": True,
        "venue": data["venue"],
        "journal_name": data["journal_name"],
        "title": data["title"],
        "word_count": len(re.findall(r"\b\w+\b", md_text)),
        "files": {
            "md": str(md_path),
            "tex": str(tex_path),
            "docx": str(docx_path),
        },
        "warnings": data["warnings"],
    }


def _normalize_krt_category(raw: str) -> str:
    clean = " ".join(str(raw or "").strip().split())
    if not clean:
        return "Other"
    return _KRT_CATEGORY_ALIASES.get(clean.lower(), clean)


def _validate_krt_entry(category: str, reagent: str, source: str, identifier: str) -> list[str]:
    warnings: list[str] = []
    if not reagent:
        warnings.append(f"[{category}] Resource entry has empty 'reagent' name.")
    if not source:
        warnings.append(f"[{category}] '{reagent or '(unnamed)'}': missing SOURCE.")
    if not identifier:
        warnings.append(f"[{category}] '{reagent or '(unnamed)'}': missing IDENTIFIER (RRID/Cat#/DOI).")
        return warnings

    # Check any explicit RRID token for structural validity.
    for match in _RRID_TOKEN_RE.finditer(identifier):
        token = match.group(1)
        if not _RRID_VALID_RE.match(token):
            warnings.append(
                f"[{category}] '{reagent}': malformed RRID 'RRID:{token}' "
                "(expected prefix like RRID:AB_, RRID:CVCL_, RRID:SCR_, RRID:IMSR_)."
            )

    has_rrid = bool(_RRID_TOKEN_RE.search(identifier))
    has_cat = bool(_CAT_RE.search(identifier))
    has_cas = bool(_CAS_RE.search(identifier))
    has_doi = bool(_DOI_RE.search(identifier))
    has_acc = bool(_ACCESSION_RE.search(identifier))

    if category == "Antibodies" and not (has_rrid or has_cat):
        warnings.append(
            f"[{category}] '{reagent}': missing RRID or Cat# identifier."
        )
    elif category == "Experimental models: Cell lines" and not (has_rrid or has_cat):
        warnings.append(
            f"[{category}] '{reagent}': missing RRID (e.g. RRID:CVCL_...) or Cat# identifier."
        )
    elif category in ("Chemicals, peptides, and recombinant proteins", "Critical commercial assays") and not (
        has_cat or has_cas or has_rrid
    ):
        warnings.append(
            f"[{category}] '{reagent}': recommend providing Cat#, CAS, or RRID identifier."
        )
    elif category == "Deposited data" and not (has_doi or has_acc):
        warnings.append(
            f"[{category}] '{reagent}': missing DOI or repository accession/URL (e.g. GSE/PRJNA/10.xxxx/...)."
        )
    elif category == "Software and algorithms" and not (has_rrid or has_doi or has_acc):
        warnings.append(
            f"[{category}] '{reagent}': recommend providing RRID:SCR_, DOI, or repository URL."
        )
    return warnings


def _normalize_krt_spec(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise ValueError("STAR Methods KRT spec must be a JSON object.")

    title = str(spec.get("title") or "Key Resources Table").strip()
    grouped: dict[str, list[dict[str, str]]] = {}

    raw_resources = spec.get("resources")
    raw_categories = spec.get("categories")

    def _add_entry(cat_raw: str, item: dict[str, Any]) -> None:
        cat = _normalize_krt_category(cat_raw)
        reagent = str(
            item.get("reagent")
            or item.get("reagent_or_resource")
            or item.get("resource")
            or item.get("name")
            or ""
        ).strip()
        source = str(item.get("source") or item.get("vendor") or "").strip()
        identifier = str(item.get("identifier") or item.get("id") or "").strip()
        grouped.setdefault(cat, []).append(
            {"reagent": reagent, "source": source, "identifier": identifier}
        )

    if isinstance(raw_resources, list):
        for item in raw_resources:
            if isinstance(item, dict):
                _add_entry(str(item.get("category") or "Other"), item)
    if isinstance(raw_categories, dict):
        for cat_name, items in raw_categories.items():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        _add_entry(cat_name, item)

    ordered_cats: list[str] = [c for c in KRT_CATEGORIES if c in grouped]
    for cat in grouped:
        if cat not in ordered_cats:
            ordered_cats.append(cat)

    warnings: list[str] = []
    total_resources = 0
    ordered_groups: list[tuple[str, list[dict[str, str]]]] = []
    for cat in ordered_cats:
        entries = grouped[cat]
        ordered_groups.append((cat, entries))
        for entry in entries:
            total_resources += 1
            warnings.extend(
                _validate_krt_entry(cat, entry["reagent"], entry["source"], entry["identifier"])
            )

    return {
        "title": title,
        "groups": ordered_groups,
        "categories_present": ordered_cats,
        "total_resources": total_resources,
        "warnings": warnings,
    }


def _render_krt_md(data: dict[str, Any]) -> str:
    lines: list[str] = [
        f"# {data['title']}",
        "",
        "| REAGENT or RESOURCE | SOURCE | IDENTIFIER |",
        "| --- | --- | --- |",
    ]
    for cat, entries in data["groups"]:
        lines.append(f"| **{_escape_md_cell(cat)}** | | |")
        for entry in entries:
            lines.append(
                f"| {_escape_md_cell(entry['reagent'])} "
                f"| {_escape_md_cell(entry['source'])} "
                f"| {_escape_md_cell(entry['identifier'])} |"
            )
    lines.append("")
    return "\n".join(lines)


def _render_krt_tex(data: dict[str, Any]) -> str:
    esc = _escape_latex
    lines: list[str] = [
        "% Cell Press STAR Methods Key Resources Table (requires booktabs)",
        r"\begin{table}[htbp]",
        r"\centering",
        rf"\caption{{{esc(data['title'])}}}",
        r"\label{tab:key-resources}",
        r"\begin{tabular}{p{0.44\linewidth} p{0.24\linewidth} p{0.26\linewidth}}",
        r"\toprule",
        r"\textbf{REAGENT or RESOURCE} & \textbf{SOURCE} & \textbf{IDENTIFIER} \\",
        r"\midrule",
    ]
    for g_idx, (cat, entries) in enumerate(data["groups"]):
        if g_idx > 0:
            lines.append(r"\addlinespace[4pt]")
        lines.append(rf"\multicolumn{{3}}{{l}}{{\textbf{{{esc(cat)}}}}} \\")
        for entry in entries:
            lines.append(
                rf"{esc(entry['reagent'])} & {esc(entry['source'])} & {esc(entry['identifier'])} \\"
            )
    lines.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{table}",
        "",
    ])
    return "\n".join(lines)


def _write_krt_docx(data: dict[str, Any], docx_path: Path) -> None:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.7)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    heading = doc.add_heading(data["title"], level=1)
    for run in heading.runs:
        run.font.color.rgb = RGBColor(0x1F, 0x3A, 0x56)

    table = doc.add_table(rows=1, cols=3)
    table.autofit = False
    _set_table_borders(table)
    col_widths = (Inches(3.2), Inches(1.8), Inches(2.1))

    hdr_row = table.rows[0]
    _set_row_header(hdr_row)
    headers = ("REAGENT or RESOURCE", "SOURCE", "IDENTIFIER")
    for idx, text in enumerate(headers):
        cell = hdr_row.cells[idx]
        cell.width = col_widths[idx]
        _set_cell_shading(cell, "1F3A56")
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        run = p.add_run(text)
        run.bold = True
        run.font.name = "Calibri"
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for cat, entries in data["groups"]:
        cat_row = table.add_row()
        _set_row_cant_split(cat_row)
        merged = cat_row.cells[0].merge(cat_row.cells[2])
        _set_cell_shading(merged, "E6EDF5")
        p_cat = merged.paragraphs[0]
        p_cat.paragraph_format.space_before = Pt(2)
        p_cat.paragraph_format.space_after = Pt(2)
        r_cat = p_cat.add_run(cat)
        r_cat.bold = True
        r_cat.font.name = "Calibri"
        r_cat.font.size = Pt(9.5)
        r_cat.font.color.rgb = RGBColor(0x1F, 0x3A, 0x56)

        for entry in entries:
            row = table.add_row()
            _set_row_cant_split(row)
            vals = (entry["reagent"], entry["source"], entry["identifier"])
            for idx, val in enumerate(vals):
                cell = row.cells[idx]
                cell.width = col_widths[idx]
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                run = p.add_run(val)
                run.font.name = "Calibri"
                run.font.size = Pt(9.0)

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))


def _write_krt_xlsx(data: dict[str, Any], xlsx_path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Key Resources Table"

    thin = Side(style="thin", color="BFBFBF")
    thick = Side(style="medium", color="1F3A56")
    hdr_fill = PatternFill(start_color="1F3A56", end_color="1F3A56", fill_type="solid")
    cat_fill = PatternFill(start_color="E6EDF5", end_color="E6EDF5", fill_type="solid")

    headers = ("REAGENT or RESOURCE", "SOURCE", "IDENTIFIER")
    ws.append(list(headers))
    for col_idx in range(1, 4):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = Border(top=thick, bottom=thick)
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"

    row_idx = 2
    for cat, entries in data["groups"]:
        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=3)
        c = ws.cell(row=row_idx, column=1, value=cat)
        c.font = Font(name="Calibri", size=10, bold=True, color="1F3A56")
        c.fill = cat_fill
        c.alignment = Alignment(horizontal="left", vertical="center")
        for col_i in range(1, 4):
            ws.cell(row=row_idx, column=col_i).fill = cat_fill
            ws.cell(row=row_idx, column=col_i).border = Border(bottom=thin)
        ws.row_dimensions[row_idx].height = 20
        row_idx += 1

        for entry in entries:
            vals = (entry["reagent"], entry["source"], entry["identifier"])
            for col_i, val in enumerate(vals, start=1):
                cell = ws.cell(row=row_idx, column=col_i, value=val)
                cell.font = Font(name="Calibri", size=9.5)
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                cell.border = Border(bottom=thin)
            row_idx += 1

    col_widths = (46, 28, 34)
    for col_i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_i)].width = w

    if data["warnings"]:
        ws_warn = wb.create_sheet(title="Validation Warnings")
        ws_warn.append(["Warning"])
        ws_warn.cell(row=1, column=1).font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        ws_warn.cell(row=1, column=1).fill = hdr_fill
        for msg in data["warnings"]:
            ws_warn.append([msg])
        ws_warn.column_dimensions["A"].width = 96

    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(xlsx_path))


def build_star_methods_krt(spec: dict[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Generate Cell Press STAR Methods Key Resources Table (`.md`, `.tex`, `.docx`, `.xlsx`)."""
    data = _normalize_krt_spec(spec)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    md_path = out_path / "key_resources_table.md"
    tex_path = out_path / "key_resources_table.tex"
    docx_path = out_path / "key_resources_table.docx"
    xlsx_path = out_path / "key_resources_table.xlsx"

    md_path.write_text(_render_krt_md(data), encoding="utf-8")
    tex_path.write_text(_render_krt_tex(data), encoding="utf-8")
    _write_krt_docx(data, docx_path)
    _write_krt_xlsx(data, xlsx_path)

    return {
        "ok": True,
        "title": data["title"],
        "total_resources": data["total_resources"],
        "categories_present": data["categories_present"],
        "files": {
            "md": str(md_path),
            "tex": str(tex_path),
            "docx": str(docx_path),
            "xlsx": str(xlsx_path),
        },
        "warnings": data["warnings"],
    }
