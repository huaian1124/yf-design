"""pdf_builder Distill.pub 交互式单文件网页论文渲染引擎。"""
from __future__ import annotations

import base64
import html
import json
import mimetypes
import os
import re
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
from .math_inline import (
    _LATEX_SYMBOLS,
    _BLACKBOARD_MAP,
    _CALLIGRAPHIC_MAP,
    _UPRIGHT_FUNCS,
    _read_braced_group,
    _render_math_tokens,
    _latex_to_math_html,
    _INLINE_HTML_RE,
    _CALLOUT_CN_NAMES,
    _XREF_PREFIX_CN,
    _XREF_DEDUP_RULES,
    _dedup_xref_display,
    _safe_xref_id,
    _format_reference_item,
    _render_cite_html,
    _is_currency_math,
    _render_inline_html,
    _inline_image_data_uri,
    _PAGE_SIZE_RE,
    _sanitize_page_size,
    _esc_css_string,
    _int_to_roman,
    _resolve_cv_highlight_names_html,
)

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
            if fp.suffix.lower() == ".json":
                import tempfile
                import figure_chart

                chart_spec = json.loads(fp.read_text(encoding="utf-8-sig"))
                with tempfile.TemporaryDirectory(prefix="yf-wp-chart-") as ctd:
                    cres = figure_chart.render_figure(
                        chart_spec,
                        Path(ctd) / f"fig_{fig_idx}",
                        formats=("png",),
                        dpi=220,
                        palette_name=pal_name,
                    )
                    rendered_png = Path(cres["outputs"]["png"])
                    uri = _inline_image_data_uri(rendered_png)
            else:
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
