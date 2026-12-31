"""yf-design v5.45.0 ANSI/NISO Z39.104 CRediT 14-Role Author Contribution Engine.

Zero new third-party dependencies (MIT): uses only Python standard library,
Matplotlib, python-docx, and internal `_common` / `_figure_audit` helpers.
- `CREDIT_ROLES`: all 14 official ANSI/NISO Z39.104-2022 roles (EN/ZH + aliases)
- `normalize_credit_spec`: validates authors, roles, and contribution degrees
- `format_credit_statement`: Nature (author-grouped) & Elsevier (role-grouped) EN/ZH prose
- `render_credit_matrix`: CVD-safe Okabe-Ito dot/badge matrix (PNG/SVG/PDF) audited by `_figure_audit`
- `export_credit_bundle`: emits `.md`, `.tex`, `.docx`, and `credit_matrix.{png,svg}`
- Standalone CLI: `python _credit_roles.py <spec.json> --out-dir <dir> [--style nature|elsevier] [--lang en|zh]`
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
from typing import Any

import _common
import _figure_audit

_DASH_RE = re.compile(r"[\u2010-\u2015\u2212\-]+")
_WS_RE = re.compile(r"\s+")

CREDIT_ROLES: tuple[dict[str, Any], ...] = (
    {
        "id": "conceptualization",
        "name": "Conceptualization",
        "short": "Concept.",
        "zh": "概念构思",
        "aliases": ("conceptualization", "concept", "ideas", "概念构思", "构思"),
    },
    {
        "id": "data_curation",
        "name": "Data curation",
        "short": "Data cur.",
        "zh": "数据整理",
        "aliases": ("data curation", "data_curation", "curation", "数据整理"),
    },
    {
        "id": "formal_analysis",
        "name": "Formal analysis",
        "short": "Formal anal.",
        "zh": "形式分析",
        "aliases": ("formal analysis", "formal_analysis", "analysis", "形式分析", "统计分析"),
    },
    {
        "id": "funding_acquisition",
        "name": "Funding acquisition",
        "short": "Funding",
        "zh": "经费获取",
        "aliases": ("funding acquisition", "funding_acquisition", "funding", "经费获取", "基金获取"),
    },
    {
        "id": "investigation",
        "name": "Investigation",
        "short": "Investig.",
        "zh": "实验调查",
        "aliases": ("investigation", "investigating", "experiment", "实验调查", "研究调查"),
    },
    {
        "id": "methodology",
        "name": "Methodology",
        "short": "Method.",
        "zh": "研究方法",
        "aliases": ("methodology", "methods", "method", "研究方法", "方法学"),
    },
    {
        "id": "project_administration",
        "name": "Project administration",
        "short": "Proj. admin.",
        "zh": "项目管理",
        "aliases": (
            "project administration",
            "project_administration",
            "project admin",
            "administration",
            "项目管理",
        ),
    },
    {
        "id": "resources",
        "name": "Resources",
        "short": "Resources",
        "zh": "研究资源",
        "aliases": ("resources", "resource", "研究资源", "资源提供"),
    },
    {
        "id": "software",
        "name": "Software",
        "short": "Software",
        "zh": "软件开发",
        "aliases": ("software", "code", "软件开发", "软件"),
    },
    {
        "id": "supervision",
        "name": "Supervision",
        "short": "Supervis.",
        "zh": "课题监督",
        "aliases": ("supervision", "supervisor", "supervise", "课题监督", "监督指导"),
    },
    {
        "id": "validation",
        "name": "Validation",
        "short": "Valid.",
        "zh": "结果验证",
        "aliases": ("validation", "validate", "结果验证", "验证"),
    },
    {
        "id": "visualization",
        "name": "Visualization",
        "short": "Visual.",
        "zh": "可视化呈现",
        "aliases": ("visualization", "visualisation", "visual", "可视化呈现", "可视化"),
    },
    {
        "id": "writing_original_draft",
        "name": "Writing – original draft",
        "short": "Orig. draft",
        "zh": "初稿撰写",
        "aliases": (
            "writing - original draft",
            "writing – original draft",
            "writing original draft",
            "writing_original_draft",
            "original draft",
            "初稿撰写",
            "撰写初稿",
        ),
    },
    {
        "id": "writing_review_editing",
        "name": "Writing – review & editing",
        "short": "Review & edit",
        "zh": "审阅与编辑",
        "aliases": (
            "writing - review & editing",
            "writing – review & editing",
            "writing - review and editing",
            "writing review editing",
            "writing review and editing",
            "writing_review_editing",
            "review & editing",
            "review and editing",
            "审阅与编辑",
            "审校与编辑",
        ),
    },
)

DEGREE_ORDER: tuple[str, ...] = ("lead", "equal", "supporting")

_DEGREE_META: dict[str, dict[str, Any]] = {
    "lead": {
        "en": "lead",
        "en_title": "Lead",
        "zh": "主导",
        "badge_en": "L",
        "badge_zh": "主",
        "color": "#0072B2",
        "edgecolor": "#004C7A",
        "marker": "o",
        "size": 135,
    },
    "equal": {
        "en": "equal",
        "en_title": "Equal",
        "zh": "同等",
        "badge_en": "E",
        "badge_zh": "等",
        "color": "#E69F00",
        "edgecolor": "#9C6500",
        "marker": "s",
        "size": 115,
    },
    "supporting": {
        "en": "supporting",
        "en_title": "Supporting",
        "zh": "支持",
        "badge_en": "S",
        "badge_zh": "辅",
        "color": "#009E73",
        "edgecolor": "#00664A",
        "marker": "^",
        "size": 100,
    },
}

_ROLE_BY_NAME: dict[str, dict[str, Any]] = {r["name"]: r for r in CREDIT_ROLES}


def _norm_key(raw: str) -> str:
    text = str(raw).strip().lower()
    text = _DASH_RE.sub(" ", text)
    text = text.replace("_", " ").replace("&", " and ")
    return _WS_RE.sub(" ", text).strip()


_ALIAS_MAP: dict[str, dict[str, Any]] = {}
for _role in CREDIT_ROLES:
    for _candidate in (_role["id"], _role["name"], _role["short"], _role["zh"], *_role["aliases"]):
        _ALIAS_MAP[_norm_key(_candidate)] = _role


def resolve_credit_role(raw: str) -> dict[str, Any]:
    """Resolve a CRediT role name or alias (case/dash-insensitive) to its official record."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"Unknown CRediT role: {raw!r}")
    role = _ALIAS_MAP.get(_norm_key(raw))
    if role is None:
        raise ValueError(f"Unknown CRediT role: {raw!r}")
    return role


def _normalize_degree(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"Invalid CRediT degree: {raw!r} (expected one of {DEGREE_ORDER})")
    deg = raw.strip().lower()
    if deg not in _DEGREE_META:
        raise ValueError(f"Invalid CRediT degree: {raw!r} (expected one of {DEGREE_ORDER})")
    return deg


def _auto_initials(name: str) -> str:
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    if not parts:
        return ""
    if _common.has_cjk(name):
        return name.strip()
    return "".join(f"{p[0].upper()}." for p in parts)


def normalize_credit_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a CRediT author contribution specification."""
    if not isinstance(spec, dict):
        raise ValueError("CRediT spec must be a dict containing 'authors'")
    raw_authors = spec.get("authors")
    if not isinstance(raw_authors, list) or not raw_authors:
        raise ValueError("spec['authors'] must be a non-empty list")

    norm_authors: list[dict[str, Any]] = []
    used_role_names: set[str] = set()

    for idx, entry in enumerate(raw_authors):
        if not isinstance(entry, dict):
            raise ValueError(f"authors[{idx}] must be a dict")
        name = str(entry.get("name") or "").strip()
        if not name:
            raise ValueError(f"authors[{idx}]['name'] must be a non-empty string")
        raw_initials = entry.get("initials")
        initials = str(raw_initials).strip() if raw_initials else _auto_initials(name)
        raw_roles = entry.get("roles")

        roles_map: dict[str, str] = {}
        if isinstance(raw_roles, list):
            for role_item in raw_roles:
                role_def = resolve_credit_role(role_item)
                roles_map[role_def["name"]] = "equal"
        elif isinstance(raw_roles, dict):
            for role_key, raw_deg in raw_roles.items():
                role_def = resolve_credit_role(role_key)
                roles_map[role_def["name"]] = _normalize_degree(raw_deg)
        else:
            raise ValueError(f"authors[{idx}]['roles'] must be a list or dict")

        used_role_names.update(roles_map.keys())
        norm_authors.append({
            "name": name,
            "initials": initials,
            "roles": roles_map,
        })

    roles_used = [r["name"] for r in CREDIT_ROLES if r["name"] in used_role_names]
    title = str(spec.get("title") or "").strip()
    return {
        "title": title,
        "authors": norm_authors,
        "roles_used": roles_used,
    }


def _role_display(canonical_name: str, lang: str) -> str:
    role = _ROLE_BY_NAME[canonical_name]
    return role["zh"] if lang == "zh" else role["name"]


def _degree_display(degree: str, lang: str) -> str:
    return _DEGREE_META[degree]["zh"] if lang == "zh" else _DEGREE_META[degree]["en"]


def _validate_style_lang(style: str | None = None, lang: str = "en") -> tuple[str, str]:
    lang_clean = str(lang).strip().lower()
    if lang_clean not in ("en", "zh"):
        raise ValueError(f"Unsupported language: {lang!r} (expected 'en' or 'zh')")
    if style is None:
        return ("", lang_clean)
    style_clean = str(style).strip().lower()
    if style_clean not in ("nature", "elsevier"):
        raise ValueError(f"Unsupported statement style: {style!r} (expected 'nature' or 'elsevier')")
    return (style_clean, lang_clean)


def format_credit_statement(
    spec: dict[str, Any],
    *,
    style: str = "nature",
    lang: str = "en",
) -> str:
    """Generate a Nature (author-grouped) or Elsevier (role-grouped) CRediT narrative statement."""
    style_clean, lang_clean = _validate_style_lang(style, lang)
    norm = normalize_credit_spec(spec)
    ordered_roles = [r["name"] for r in CREDIT_ROLES]

    if style_clean == "nature":
        clauses: list[str] = []
        for author in norm["authors"]:
            items = [
                f"{_role_display(rname, lang_clean)} ({_degree_display(author['roles'][rname], lang_clean)})"
                if lang_clean == "en"
                else f"{_role_display(rname, lang_clean)}（{_degree_display(author['roles'][rname], lang_clean)}）"
                for rname in ordered_roles
                if rname in author["roles"]
            ]
            if not items:
                continue
            if lang_clean == "zh":
                clauses.append(f"{author['name']}：{'，'.join(items)}。")
            else:
                clauses.append(f"{author['name']}: {', '.join(items)}.")
        return " ".join(clauses)

    # Elsevier style: role-grouped
    role_clauses: list[str] = []
    for rname in ordered_roles:
        contributors = [
            f"{author['name']} ({_degree_display(author['roles'][rname], lang_clean)})"
            if lang_clean == "en"
            else f"{author['name']}（{_degree_display(author['roles'][rname], lang_clean)}）"
            for author in norm["authors"]
            if rname in author["roles"]
        ]
        if not contributors:
            continue
        rlabel = _role_display(rname, lang_clean)
        if lang_clean == "zh":
            role_clauses.append(f"{rlabel}：{'，'.join(contributors)}。")
        else:
            role_clauses.append(f"{rlabel}: {', '.join(contributors)}.")
    return " ".join(role_clauses)


def _load_font_properties(use_cjk: bool) -> Any | None:
    if not use_cjk:
        return None
    font_path = _common.find_system_font(cjk=True)
    if font_path is None:
        return None
    from matplotlib.font_manager import FontProperties

    return FontProperties(fname=str(font_path))


def render_credit_matrix(
    spec: dict[str, Any],
    out_base: str | Path,
    *,
    formats: tuple[str, ...] | list[str] = ("png", "svg"),
    dpi: int = 300,
    lang: str = "en",
    palette_name: str = "academic-paper",
) -> dict[str, Any]:
    """Render a publication-grade CRediT dot/badge matrix with CVD-safe Okabe-Ito encoding."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D

    _, lang_clean = _validate_style_lang(None, lang)
    norm = normalize_credit_spec(spec)
    authors = norm["authors"]
    roles = list(CREDIT_ROLES)
    n_authors = len(authors)
    n_roles = len(roles)

    needs_cjk = lang_clean == "zh" or any(_common.has_cjk(a["name"]) for a in authors) or _common.has_cjk(norm["title"])
    fp = _load_font_properties(needs_cjk)
    font_kw: dict[str, Any] = {"fontproperties": fp} if fp is not None else {}

    accent_text = "#111827" if palette_name != "muted" else "#1F2937"
    fig_w = max(8.6, 2.4 + n_roles * 0.52)
    fig_h = max(3.8, 2.25 + n_authors * 0.48)

    fig = Figure(figsize=(fig_w, fig_h), dpi=dpi, facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_facecolor("#FAFBFC")

    # Subtle alternating row stripes & clean grid
    for r_idx in range(n_authors):
        if r_idx % 2 == 0:
            ax.axhspan(r_idx - 0.5, r_idx + 0.5, color="#F3F4F6", zorder=0)
    for c_idx in range(n_roles):
        ax.axvline(c_idx, color="#E5E7EB", linewidth=0.65, linestyle="-", zorder=1)
    for r_idx in range(n_authors):
        ax.axhline(r_idx, color="#E5E7EB", linewidth=0.65, linestyle="-", zorder=1)

    for r_idx, author in enumerate(authors):
        for c_idx, role in enumerate(roles):
            degree = author["roles"].get(role["name"])
            if not degree:
                continue
            meta = _DEGREE_META[degree]
            ax.scatter(
                [c_idx],
                [r_idx],
                s=meta["size"],
                c=meta["color"],
                marker=meta["marker"],
                edgecolors=meta["edgecolor"],
                linewidths=0.9,
                zorder=3,
            )

    x_labels = [role["zh"] if lang_clean == "zh" else role["name"] for role in roles]
    y_labels = [author["name"] for author in authors]

    ax.set_xlim(-0.6, n_roles - 0.4)
    ax.set_ylim(n_authors - 0.55, -0.55)
    ax.set_xticks(range(n_roles))
    ax.set_xticklabels(x_labels, rotation=38, ha="right", rotation_mode="anchor", fontsize=8.0, color=accent_text, **font_kw)
    ax.set_yticks(range(n_authors))
    ax.set_yticklabels(y_labels, fontsize=8.5, color=accent_text, **font_kw)
    ax.tick_params(axis="both", which="both", length=0, pad=5)

    for spine in ax.spines.values():
        spine.set_edgecolor("#CBD5E1")
        spine.set_linewidth(0.8)

    default_title = "作者贡献矩阵（ANSI/NISO Z39.104 CRediT）" if lang_clean == "zh" else "CRediT Author Contribution Matrix (ANSI/NISO Z39.104)"
    title_text = norm["title"] or default_title
    fig.suptitle(title_text, fontsize=11.0, fontweight="bold", color=accent_text, y=0.955, **font_kw)

    legend_handles = [
        Line2D(
            [0],
            [0],
            marker=_DEGREE_META[deg]["marker"],
            color="none",
            markerfacecolor=_DEGREE_META[deg]["color"],
            markeredgecolor=_DEGREE_META[deg]["edgecolor"],
            markeredgewidth=0.9,
            markersize=8.0,
            label=_DEGREE_META[deg]["zh"] if lang_clean == "zh" else _DEGREE_META[deg]["en_title"],
        )
        for deg in DEGREE_ORDER
    ]
    legend_kwargs: dict[str, Any] = {
        "loc": "lower center",
        "bbox_to_anchor": (0.5, 1.02),
        "ncol": 3,
        "frameon": False,
        "handletextpad": 0.45,
        "columnspacing": 1.6,
        "fontsize": 8.5,
    }
    if fp is not None:
        legend_kwargs["prop"] = fp
    ax.legend(handles=legend_handles, **legend_kwargs)

    max_author_len = max((len(a["name"]) for a in authors), default=6)
    left_margin = min(0.30, max(0.16, 0.08 + max_author_len * 0.0085))
    bottom_margin = 0.36 if lang_clean == "en" else 0.28
    fig.subplots_adjust(left=left_margin, right=0.97, top=0.80, bottom=bottom_margin)

    cvd_palette = [_DEGREE_META[deg]["color"] for deg in DEGREE_ORDER]
    layout_audit = _figure_audit.audit_figure_layout(
        fig,
        min_font_pt=5.5,
        palette_colors=cvd_palette,
    )
    if layout_audit.get("error_count", 0) > 0:
        layout_audit = _figure_audit.auto_heal_figure_layout(
            fig,
            initial_audit=layout_audit,
            min_font_pt=5.5,
            palette_colors=cvd_palette,
        )

    out_base_path = Path(out_base)
    out_base_path.parent.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, str] = {}
    for fmt in formats:
        fmt_clean = str(fmt).strip().lower().lstrip(".")
        if fmt_clean not in ("png", "svg", "pdf"):
            raise ValueError(f"Unsupported matrix format: {fmt!r} (expected png, svg, or pdf)")
        target = out_base_path.with_suffix(f".{fmt_clean}")
        save_kwargs: dict[str, Any] = {"facecolor": "white"}
        if fmt_clean == "png":
            save_kwargs["dpi"] = dpi
        fig.savefig(target, format=fmt_clean, **save_kwargs)
        outputs[fmt_clean] = str(target)

    return {
        "ok": True,
        "outputs": outputs,
        "layout_audit": layout_audit,
        "author_count": n_authors,
        "role_count": n_roles,
        "dpi": dpi,
        "lang": lang_clean,
        "palette_name": palette_name,
    }


def _escape_latex(text: str) -> str:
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
    out = str(text)
    for src, dst in replacements:
        out = out.replace(src, dst)
    return out


def _build_markdown(norm: dict[str, Any], statement: str, lang: str) -> str:
    heading = "## 作者贡献声明（CRediT）" if lang == "zh" else "## Author Contributions (CRediT)"
    author_hdr = "作者" if lang == "zh" else "Author"
    headers = [author_hdr, *[r["zh"] if lang == "zh" else r["short"] for r in CREDIT_ROLES]]
    sep = ["---"] * len(headers)
    rows: list[str] = []
    badge_key = "badge_zh" if lang == "zh" else "badge_en"
    for author in norm["authors"]:
        cells = [author["name"]]
        for role in CREDIT_ROLES:
            deg = author["roles"].get(role["name"])
            cells.append(_DEGREE_META[deg][badge_key] if deg else "")
        rows.append("| " + " | ".join(cells) + " |")
    legend_line = (
        "图例：主 = 主导（Lead），等 = 同等（Equal），辅 = 支持（Supporting）。"
        if lang == "zh"
        else "Legend: L = Lead, E = Equal, S = Supporting."
    )
    return "\n".join([
        heading,
        "",
        statement,
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(sep) + " |",
        *rows,
        "",
        legend_line,
        "",
    ])


def _build_latex(norm: dict[str, Any], statement: str, lang: str) -> str:
    heading = "作者贡献声明（CRediT）" if lang == "zh" else "Author Contributions (CRediT)"
    author_hdr = "作者" if lang == "zh" else "Author"
    badge_key = "badge_zh" if lang == "zh" else "badge_en"
    col_spec = "l" + "c" * len(CREDIT_ROLES)
    headers = [_escape_latex(author_hdr), *[_escape_latex(r["zh"] if lang == "zh" else r["short"]) for r in CREDIT_ROLES]]
    lines = [
        f"\\section*{{{_escape_latex(heading)}}}",
        _escape_latex(statement),
        "",
        "\\begin{table}[htbp]",
        "\\centering",
        "\\small",
        f"\\begin{{tabular}}{{{col_spec}}}",
        "\\toprule",
        " & ".join(headers) + r" \\",
        "\\midrule",
    ]
    for author in norm["authors"]:
        cells = [_escape_latex(author["name"])]
        for role in CREDIT_ROLES:
            deg = author["roles"].get(role["name"])
            cells.append(_escape_latex(_DEGREE_META[deg][badge_key]) if deg else "")
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([
        "\\bottomrule",
        "\\end{tabular}",
        "\\end{table}",
        "",
    ])
    return "\n".join(lines)


def _write_docx(norm: dict[str, Any], statement: str, docx_path: Path, lang: str, png_path: Path | None) -> None:
    from docx import Document
    from docx.shared import Inches, Pt

    doc = Document()
    heading = "作者贡献声明（CRediT）" if lang == "zh" else "Author Contributions (CRediT)"
    doc.add_heading(heading, level=1)
    p = doc.add_paragraph(statement)
    for run in p.runs:
        run.font.size = Pt(10.5)

    badge_key = "badge_zh" if lang == "zh" else "badge_en"
    table = doc.add_table(rows=1 + len(norm["authors"]), cols=1 + len(CREDIT_ROLES))
    table.style = "Table Grid"
    header_cells = table.rows[0].cells
    header_cells[0].text = "作者" if lang == "zh" else "Author"
    for c_idx, role in enumerate(CREDIT_ROLES, start=1):
        header_cells[c_idx].text = role["zh"] if lang == "zh" else role["short"]
    for r_idx, author in enumerate(norm["authors"], start=1):
        row_cells = table.rows[r_idx].cells
        row_cells[0].text = author["name"]
        for c_idx, role in enumerate(CREDIT_ROLES, start=1):
            deg = author["roles"].get(role["name"])
            row_cells[c_idx].text = _DEGREE_META[deg][badge_key] if deg else ""

    if png_path is not None and png_path.is_file():
        doc.add_paragraph()
        doc.add_picture(str(png_path), width=Inches(6.2))

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))


def export_credit_bundle(
    spec: dict[str, Any],
    out_dir: str | Path,
    *,
    style: str = "nature",
    lang: str = "en",
    formats: tuple[str, ...] | list[str] = ("png", "svg"),
    dpi: int = 300,
) -> dict[str, Any]:
    """Export MD, LaTeX, DOCX statements and matrix figures into `out_dir`."""
    style_clean, lang_clean = _validate_style_lang(style, lang)
    norm = normalize_credit_spec(spec)
    statement = format_credit_statement(norm, style=style_clean, lang=lang_clean)

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    matrix_res = render_credit_matrix(
        norm,
        out_path / "credit_matrix",
        formats=formats,
        dpi=dpi,
        lang=lang_clean,
    )

    md_path = out_path / "credit_statement.md"
    tex_path = out_path / "credit_statement.tex"
    docx_path = out_path / "credit_statement.docx"

    md_path.write_text(_build_markdown(norm, statement, lang_clean), encoding="utf-8")
    tex_path.write_text(_build_latex(norm, statement, lang_clean), encoding="utf-8")
    png_str = matrix_res["outputs"].get("png")
    _write_docx(norm, statement, docx_path, lang_clean, Path(png_str) if png_str else None)

    files = {
        "md": str(md_path),
        "tex": str(tex_path),
        "docx": str(docx_path),
        **matrix_res["outputs"],
    }
    return {
        "ok": True,
        "out_dir": str(out_path),
        "style": style_clean,
        "lang": lang_clean,
        "statement": statement,
        "files": files,
        "layout_audit": matrix_res["layout_audit"],
    }


def main(argv: list[str] | None = None) -> int:
    _common.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="ANSI/NISO Z39.104 CRediT 14-Role Author Contribution Engine")
    parser.add_argument("spec", help="Path to CRediT JSON spec file")
    parser.add_argument("--out-dir", required=True, help="Output directory for credit bundle")
    parser.add_argument("--style", choices=("nature", "elsevier"), default="nature", help="Narrative style")
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help="Output language")
    parser.add_argument("--dpi", type=int, default=300, help="Raster DPI for PNG output")
    parser.add_argument("--formats", default="png,svg", help="Comma-separated matrix formats (png,svg,pdf)")
    args = parser.parse_args(argv)

    spec = _common.read_json(Path(args.spec))
    formats = tuple(f.strip() for f in args.formats.split(",") if f.strip())
    result = export_credit_bundle(
        spec,
        args.out_dir,
        style=args.style,
        lang=args.lang,
        formats=formats,
        dpi=args.dpi,
    )
    print(f"Exported CRediT bundle to {result['out_dir']} ({len(result['files'])} files, layout errors={result['layout_audit']['error_count']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
