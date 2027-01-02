"""出版级 PDF 排版（HTML/CSS Paged Media → Playwright）与 PDF 拆合/转图/元信息/灰度视觉审计引擎（PyMuPDF）。"""
from __future__ import annotations

import argparse
import base64
import html
import importlib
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
from palette import ALL_PALETTES, _parse_hex, build_poster_palette, ensure_apca_contrast, ensure_contrast_all, resolve_theme

_LAZY_MODULES: dict[str, str] = {"_cjk_typography": "_cjk_typography", "aesthetic_audit": "aesthetic_audit", "gbt7714": "gbt7714"}
_LAZY_EXPORT_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("_spec_schema", ("prepare_runtime_spec",)),
    ("thesis_presets", ("DEFAULT_DECLARATION_COPYRIGHT", "DEFAULT_DECLARATION_ORIGINALITY", "format_chapter_heading", "format_numbered_label", "is_thesis_template", "resolve_thesis_meta")),
    ("_pdf_builder.math_inline", ("_LATEX_SYMBOLS", "_BLACKBOARD_MAP", "_CALLIGRAPHIC_MAP", "_UPRIGHT_FUNCS", "_read_braced_group", "_render_math_tokens", "_latex_to_math_html", "_prepare_equation_tex", "_INLINE_HTML_RE", "_CALLOUT_CN_NAMES", "_XREF_PREFIX_CN", "_XREF_DEDUP_RULES", "_dedup_xref_display", "_safe_xref_id", "_format_reference_item", "_render_cite_html", "_is_currency_math", "_render_inline_html", "_inline_image_data_uri", "_PAGE_SIZE_RE", "_sanitize_page_size", "_esc_css_string", "_int_to_roman", "_resolve_cv_highlight_names_html")),
    ("_pdf_builder.special_docs", ("_highlight_author_html", "build_academic_cv_html", "build_rebuttal_html", "build_beamer_html")),
    ("_pdf_builder.web_paper", ("_entry_to_bibtex", "_build_web_paper_tokens", "build_web_paper")),
    ("_pdf_builder.pub_audit", ("audit_publication_pdf",)),
    ("_pdf_builder.pub_fixer", ("fix_publication_pdf",)),
)
_LAZY_EXPORTS: dict[str, str] = {sym: mod for mod, syms in _LAZY_EXPORT_GROUPS for sym in syms}


def __getattr__(name: str) -> Any:
    if name in _LAZY_MODULES:
        mod = importlib.import_module(_LAZY_MODULES[name])
        globals()[name] = mod
        return mod
    mod_name = _LAZY_EXPORTS.get(name)
    if mod_name is not None:
        val = getattr(importlib.import_module(mod_name), name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(_LAZY_MODULES.keys()) | set(_LAZY_EXPORTS.keys()))


def render_paper_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
    _page_number_markers: bool = False,
) -> str:
    """将结构化论文/报告 JSON 渲染为支持单/双栏、学术三线表、公式编号与 @page 页码的出版级 HTML。"""
    import _cjk_typography, gbt7714
    from thesis_presets import DEFAULT_DECLARATION_COPYRIGHT, DEFAULT_DECLARATION_ORIGINALITY, format_chapter_heading, format_numbered_label, is_thesis_template, resolve_thesis_meta
    from _pdf_builder.math_inline import _CALLOUT_CN_NAMES, _XREF_PREFIX_CN, _dedup_xref_display, _esc_css_string, _format_reference_item, _inline_image_data_uri, _int_to_roman, _latex_to_math_html, _prepare_equation_tex, _render_cite_html, _render_inline_html, _resolve_cv_highlight_names_html, _safe_xref_id, _sanitize_page_size
    from _pdf_builder.special_docs import build_academic_cv_html, build_beamer_html, build_rebuttal_html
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
            is_num = bool(eq.get("numbered", True)) if isinstance(eq, dict) else True
            if is_num:
                _pre_eq += 1
            if isinstance(eq, dict) and eq.get("label"):
                lbl = str(eq["label"]).strip()
                raw_num = str(eq.get("number")).strip().strip("()") if eq.get("number") is not None else ""
                if not is_num:
                    eq_disp = "式"
                elif chapter_numbering and (not raw_num or re.fullmatch(r"\d+", raw_num)):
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
            tex_expr, numbered, where_items = _prepare_equation_tex(eq)
            num_str = ""
            if numbered:
                eq_idx += 1
                raw_num = str(eq.get("number")).strip().strip("()") if (isinstance(eq, dict) and eq.get("number") is not None) else ""
                if chapter_numbering and (not raw_num or re.fullmatch(r"\d+", raw_num)):
                    num_str = format_numbered_label("equation", chapter_idx, eq_idx, chapter_numbering=True, sep=number_sep)
                elif raw_num:
                    num_str = f"({raw_num})"
                else:
                    num_str = format_numbered_label("equation", chapter_idx, eq_idx, chapter_numbering=chapter_numbering, sep=number_sep)
            eq_lbl = eq.get("label") if isinstance(eq, dict) else None
            eq_id_attr = f' id="xref-{_safe_xref_id(str(eq_lbl))}"' if eq_lbl else ""
            math_html = _latex_to_math_html(tex_expr, display=True)
            num_html = html.escape(num_str) if numbered else ""
            body_parts.append(
                f'<div class="eq-row"{eq_id_attr}>'
                f'<span class="eq-spacer" aria-hidden="true"></span>'
                f'<div class="eq-expr">{math_html}</div>'
                f'<span class="eq-num">{num_html}</span></div>'
            )
            if where_items:
                rendered_items = [_inline(item) for item in where_items]
                first_raw = where_items[0].lstrip()
                prefix = "" if re.match(r"^(?:其中|式中|注|where\b)", first_raw, re.IGNORECASE) else "其中，"
                body_parts.append(f'<p class="eq-where">{prefix}{"；".join(rendered_items)}</p>')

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
{_cjk_typography.build_heti_cjk_css()}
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
math {{
  font-family: "Cambria Math", "STIX Two Math", "Latin Modern Math", "Times New Roman", serif;
  font-size: 1.06em;
  line-height: 1.4;
}}
math mtd {{
  padding: 3px 5px;
}}
.eq-row {{
  display: grid;
  grid-template-columns: 3.4em minmax(0, 1fr) 3.4em;
  align-items: center;
  gap: 6pt;
  margin: 14px 0;
  break-inside: avoid;
  page-break-inside: avoid;
}}
.eq-expr {{
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
  text-align: center;
  font-style: italic;
  font-family: "Cambria Math", "STIX Two Math", "Latin Modern Math", "Times New Roman", serif;
}}
.eq-expr math {{
  font-style: normal;
  max-width: 100%;
}}
.eq-num {{
  font-variant-numeric: tabular-nums;
  font-size: 9.5pt;
  color: var(--muted);
  text-align: right;
  white-space: nowrap;
}}
.eq-where {{
  margin: -4px 0 12px;
  padding-left: 1.6em;
  text-indent: 0;
  font-size: 0.92em;
  color: var(--muted);
  line-height: 1.55;
  text-align: left;
}}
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
    from _pdf_builder.math_inline import _int_to_roman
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


def _inject_paper_pdf_metadata(pdf_path: Path, spec: dict[str, Any]) -> None:
    """将论文/报告规范元数据安全写回已导出的 PDF，消除 PDF007 元数据缺失告警。"""
    target = Path(pdf_path)
    if not target.is_file():
        return
    title = str(spec.get("title") or "").strip()
    authors_raw = spec.get("authors") or spec.get("author") or ""
    if isinstance(authors_raw, (list, tuple)):
        parts: list[str] = []
        for item in authors_raw:
            if isinstance(item, dict):
                name = str(item.get("name") or "").strip()
            else:
                name = str(item or "").strip()
            if name:
                parts.append(name)
        author = ", ".join(parts)
    else:
        author = str(authors_raw or "").strip()
    subject_raw = str(spec.get("subject") or spec.get("subtitle") or spec.get("abstract") or "").strip()
    subject = " ".join(subject_raw.split())[:300] if subject_raw else ""
    kw_raw = spec.get("keywords") or ""
    if isinstance(kw_raw, (list, tuple)):
        keywords = ", ".join(str(k).strip() for k in kw_raw if str(k).strip())
    else:
        keywords = str(kw_raw or "").strip()

    pymupdf = import_pymupdf()
    tmp_path = target.with_name(f".{target.name}.meta.tmp")
    try:
        doc = pymupdf.open(str(target))
        try:
            meta = dict(doc.metadata or {})
            if title:
                meta["title"] = title
            if author:
                meta["author"] = author
            if subject:
                meta["subject"] = subject
            if keywords:
                meta["keywords"] = keywords
            meta["creator"] = "yf-design"
            doc.set_metadata(meta)
            doc.save(str(tmp_path), deflate=True, garbage=2)
        finally:
            doc.close()
        os.replace(tmp_path, target)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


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
    from _spec_schema import prepare_runtime_spec
    from thesis_presets import is_thesis_template, resolve_thesis_meta
    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("pdf", spec)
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

    _inject_paper_pdf_metadata(out_pdf, eff_spec)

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
        import aesthetic_audit
        preview_dir = out_pdf.parent / f"{out_pdf.stem}_pages"
        pngs = pdf_to_images(out_pdf, preview_dir, dpi=140)
        sheet = preview_dir / "overview-aesthetic.png"
        result["visual_audit"] = aesthetic_audit.audit_targets(pngs, out_sheet=sheet)
        result["preview_pages"] = [str(p) for p in pngs]
    if _spec_aliases:
        result["spec_aliases"] = _spec_aliases
    if _spec_warnings:
        result["spec_warnings"] = _spec_warnings
    return result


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

    p_ap = sub.add_parser("audit-pub", help="对 PDF 执行 7 维出版质量深度预检并可选导出 HTML 体检报告")
    p_ap.add_argument("target", type=Path, help="待检 .pdf 文件路径")
    p_ap.add_argument("--min-dpi", type=float, default=150.0, help="位图有效分辨率阈值（默认 150.0）")
    p_ap.add_argument("--margin-mm", type=float, default=8.0, help="页边距安全区阈值（默认 8.0 mm）")
    p_ap.add_argument("--report-html", type=Path, default=None, help="可选：输出离线双模式 HTML 体检报告路径")
    p_ap.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_ap.add_argument("--strict", action="store_true", help="严格模式：存在阻断错误时返回退出码 1")
    p_ap.add_argument("--json", action="store_true", help="输出结构化 JSON 结果")

    p_fp = sub.add_parser("fix-pub", help="无损自动修复出版 PDF 缺陷（空白页/元数据/异形页/位图原位替换）")
    p_fp.add_argument("target", type=Path, help="待修复源 .pdf 文件路径")
    p_fp.add_argument("--out", type=Path, required=True, help="输出修复后 .pdf 路径（严禁覆盖原文件）")
    p_fp.add_argument("--title", default=None, help="显式指定文档标题元数据")
    p_fp.add_argument("--author", default=None, help="显式指定作者元数据")
    p_fp.add_argument("--subject", default=None, help="显式指定主题元数据")
    p_fp.add_argument("--keywords", default=None, help="显式指定关键词元数据")
    p_fp.add_argument("--force-meta", action="store_true", help="强制覆盖已有非空元数据字段")
    p_fp.add_argument("--keep-blank-pages", action="store_true", help="保留纯空白页，不自动剔除")
    p_fp.add_argument("--normalize-size", action="store_true", help="将异形尺寸页等比居中嵌入主尺寸页面")
    p_fp.add_argument("--replace-images", type=Path, default=None, help="高清替换图目录（p{page}_xref{xref}.* / xref_{xref}.*）")
    p_fp.add_argument("--image-map", type=Path, default=None, help="JSON 映射文件（键为 p{page}_xref{xref} 或 xref 字符串）")
    p_fp.add_argument("--min-dpi", type=float, default=150.0, help="位图有效分辨率阈值（默认 150.0）")
    p_fp.add_argument("--margin-mm", type=float, default=8.0, help="页边距安全区阈值（默认 8.0 mm）")
    p_fp.add_argument("--report-html", type=Path, default=None, help="可选：输出离线双模式前后对比 HTML 报告路径")
    p_fp.add_argument("--sarif", type=Path, default=None, help="可选：导出修复后残余发现的 OASIS SARIF 2.1.0 文件路径")
    p_fp.add_argument("--strict", action="store_true", help="严格模式：修复后仍存在阻断错误时返回退出码 1")
    p_fp.add_argument("--json", action="store_true", help="输出结构化 JSON 结果")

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
    if args.cmd == "audit-pub":
        from _pdf_builder.pub_audit import audit_publication_pdf
        res = audit_publication_pdf(
            args.target,
            min_dpi=args.min_dpi,
            margin_mm=args.margin_mm,
            report_html=args.report_html,
            sarif_out=args.sarif,
            strict=args.strict,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            status_tag = "PASS" if res["ok"] else "FAIL"
            print(
                f"[{status_tag}] audit-pub {args.target.name}: "
                f"score={res['score']}/100 ({res['grade']}), pages={res['page_count']}, "
                f"errors={res['error_count']}, warnings={res['warning_count']}"
            )
            if res.get("report_html"):
                print(f"HTML 报告：{res['report_html']}")
            if res.get("sarif_out"):
                print(f"SARIF 报告：{res['sarif_out']}")
        if args.strict:
            return 0 if res["ok"] else 1
        return 0 if (not res["incomplete"]) else 1
    if args.cmd == "fix-pub":
        from _pdf_builder.pub_fixer import fix_publication_pdf
        img_map_data: dict[str, Any] | None = None
        if args.image_map is not None:
            raw_map = json.loads(args.image_map.read_text(encoding="utf-8-sig"))
            if isinstance(raw_map, dict):
                img_map_data = {str(k): str(v) for k, v in raw_map.items()}
        res = fix_publication_pdf(
            args.target,
            args.out,
            title=args.title,
            author=args.author,
            subject=args.subject,
            keywords=args.keywords,
            force_meta=args.force_meta,
            remove_blank_pages=(not args.keep_blank_pages),
            normalize_size=args.normalize_size,
            replace_images_dir=args.replace_images,
            image_map=img_map_data,
            min_dpi=args.min_dpi,
            margin_mm=args.margin_mm,
            report_html=args.report_html,
            sarif_out=args.sarif,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            status_tag = "PASS" if res["ok"] else "WARN"
            delta = res["score_delta"]
            delta_txt = f"+{delta}" if delta > 0 else str(delta)
            print(
                f"[{status_tag}] fix-pub {args.target.name} -> {args.out.name}: "
                f"score={res['before']['score']}->{res['after']['score']} ({delta_txt}), "
                f"errors_fixed={res['errors_fixed']}, warnings_fixed={res['warnings_fixed']}, "
                f"actions={len(res['actions_applied'])}, manual={len(res['manual_items'])}"
            )
            if res.get("report_html"):
                print(f"HTML 对比报告：{res['report_html']}")
            if res.get("sarif_out"):
                print(f"SARIF 报告：{res['sarif_out']}")
        if args.strict:
            return 0 if res["ok"] else 1
        return 0
    if args.cmd == "web-paper":
        from _pdf_builder.web_paper import build_web_paper
        res = build_web_paper(args.source, args.out, palette_name=args.palette, base_dir=args.source.parent)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
