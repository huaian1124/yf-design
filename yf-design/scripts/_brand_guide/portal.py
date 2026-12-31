"""brand_guide 离线交互式企业品牌门户站模块（严禁导入 poster/thesis_audit）。"""
from __future__ import annotations

from datetime import datetime
import hashlib
import html
import io
import json
import math
from pathlib import Path
import re
import shutil
import sys
from typing import Any
import zipfile

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _common import configure_utf8_stdio, count_pdf_pages, import_pymupdf, open_browser
import brand_kit
from palette import (
    ALL_PALETTES,
    CVD_MODES,
    TAILWIND_BANNED_HEXES,
    _CVD_DEUTAN_MAT,
    _CVD_PROTAN_MAT,
    _CVD_TRITAN_NORMAL,
    _CVD_TRITAN_PLANE1,
    _CVD_TRITAN_PLANE2,
    _parse_hex,
    apca_contrast,
    audit_palette_cvd,
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
    check_apca_contrast,
    check_wcag_contrast,
    contrast_ratio,
    delta_e_lab,
    detect_tailwind_hexes,
    ensure_contrast,
    ensure_contrast_all,
    format_hex,
    generate_tonal_scale,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
    simulate_cvd,
)
import qr_svg
from ._core import (
    _FONT_STACK_MONO,
    _FONT_STACK_SANS,
    _FONT_STACK_SERIF,
    _build_commercial_mockups,
    _build_mark_inner,
    _css_var_lines,
    _format_color_record,
    _norm_hex,
    generate_logo_suite,
)

def _collect_portal_gallery(
    gallery_dir: Path,
    *,
    collateral_dir: Path | str | None,
    mockup_dir: Path | str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """扫描 collateral_dir 与 mockup_dir 中的代表性 PNG/SVG/PDF 资产并复制至门户 gallery 目录。"""
    image_exts = {".png", ".svg"}
    doc_exts = {".pdf"}
    images: list[dict[str, Any]] = []
    docs: list[dict[str, Any]] = []
    used_names: set[str] = set()

    def _safe_dest_name(prefix: str, src: Path) -> str:
        stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", src.stem).strip("_") or "asset"
        ext = src.suffix.lower()
        cand = f"{prefix}_{stem}{ext}"
        idx = 2
        while cand.lower() in used_names:
            cand = f"{prefix}_{stem}_{idx}{ext}"
            idx += 1
        used_names.add(cand.lower())
        return cand

    _ZH_TITLE_MAP: tuple[tuple[str, str], ...] = (
        ("mockup_gallery_frame", "3D 画廊实木挂框样机"),
        ("mockup_canvas_tote", "3D 原色棉麻托特包样机"),
        ("mockup_laptop", "3D 轻薄笔记本样机"),
        ("mockup_phone", "3D 钛金属手机支架样机"),
        ("mockup_box", "3D 等轴测礼盒样机"),
        ("business_card_front_prepress", "商务名片 · 正面（3mm 印前出血）"),
        ("business_card_back_prepress", "商务名片 · 背面（3mm 印前出血）"),
        ("business_card_front", "商务名片 · 正面"),
        ("business_card_back", "商务名片 · 背面"),
        ("social_banner", "品牌社媒横幅"),
        ("letterhead", "A4 企业信纸"),
        ("icon", "品牌纯图形徽标"),
    )

    def _friendly_title(src: Path, fallback_cat: str) -> str:
        low_stem = src.stem.lower()
        for key_tok, zh_lbl in _ZH_TITLE_MAP:
            if key_tok in low_stem:
                return zh_lbl
        stem = src.stem.replace("_", " ").replace("-", " ").strip()
        return stem or fallback_cat

    def _asset_sort_key(p: Path, base: Path) -> tuple[int, int, str]:
        low = p.stem.lower()
        # 普通成品置前，印前出血版置后，避免出血图挤占首屏
        is_prepress = 1 if "prepress" in low else 0
        return (is_prepress, len(p.relative_to(base).parts), p.name.lower())

    sources: list[tuple[str, str, Path | str | None]] = [
        ("mockup", "3D 棚拍样机", mockup_dir),
        ("collateral", "商务物料", collateral_dir),
    ]
    for prefix, category, raw_dir in sources:
        if not raw_dir:
            continue
        base = Path(raw_dir)
        if not base.exists() or not base.is_dir():
            continue
        candidates = sorted(
            (p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in (image_exts | doc_exts)),
            key=lambda p: _asset_sort_key(p, base),
        )
        img_count = 0
        doc_count = 0
        for src in candidates:
            ext = src.suffix.lower()
            # 跳过纯极小图标碎片及冗余旧黑白名片二维码（门户顶部已主打 EC-H 嵌标二维码）
            low_name = src.name.lower()
            if ext == ".png" and any(
                tok in low_name
                for tok in ("favicon-16", "favicon-32", "icon-16", "icon-32", "icon-192", "icon-512", "apple-touch-icon")
            ):
                continue
            if "business_card_qr" in low_name:
                continue
            if ext in image_exts:
                if img_count >= 12:
                    continue
                gallery_dir.mkdir(parents=True, exist_ok=True)
                dest_name = _safe_dest_name(prefix, src)
                dest_path = gallery_dir / dest_name
                shutil.copy2(src, dest_path)
                images.append({
                    "title": _friendly_title(src, category),
                    "category": category,
                    "source_type": prefix,
                    "filename": dest_name,
                    "rel_path": f"assets/gallery/{dest_name}",
                    "format": ext.lstrip(".").upper(),
                    "bytes": dest_path.stat().st_size,
                    "object_fit": "contain" if ext == ".svg" else "cover",
                })
                img_count += 1
            elif ext in doc_exts:
                if doc_count >= 6:
                    continue
                gallery_dir.mkdir(parents=True, exist_ok=True)
                dest_name = _safe_dest_name(prefix, src)
                dest_path = gallery_dir / dest_name
                shutil.copy2(src, dest_path)
                docs.append({
                    "title": _friendly_title(src, category),
                    "category": category,
                    "source_type": prefix,
                    "filename": dest_name,
                    "rel_path": f"assets/gallery/{dest_name}",
                    "format": "PDF",
                    "bytes": dest_path.stat().st_size,
                })
                doc_count += 1
    return images, docs


def _format_file_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} B"


def _render_brand_portal_html(
    *,
    brand: str,
    subtitle: str,
    tagline: str,
    style_key: str,
    palette_name: str,
    person_name: str,
    person_title: str,
    phone: str,
    email: str,
    website: str,
    address: str,
    theme: dict[str, Any],
    light_vars: dict[str, str],
    dark_vars: dict[str, str],
    logo_cards: list[dict[str, Any]],
    svg_source_map: dict[str, str],
    core_colors: list[dict[str, Any]],
    accent_scale: dict[str, str],
    neutral_scale: dict[str, str],
    contrast_rows: list[dict[str, Any]],
    cvd_audit: dict[str, Any],
    cvd_cards_data: list[dict[str, Any]],
    qr_meta: dict[str, Any],
    gallery_images: list[dict[str, Any]],
    gallery_docs: list[dict[str, Any]],
    deck_info: dict[str, Any] | None,
    deck_cli_cmd: str,
    mark_icon_svg_inner: str,
) -> str:
    """渲染零 CDN 离线一站式企业品牌门户站（对标 Frontify 质感、全量 WCAG/APCA/R17–R20/320px 合规）。"""
    esc_brand = html.escape(brand)
    esc_sub = html.escape(subtitle)
    esc_tagline = html.escape(tagline)
    esc_web = html.escape(website)
    esc_person = html.escape(person_name)
    esc_ptitle = html.escape(person_title)
    esc_phone = html.escape(phone)
    esc_email = html.escape(email)
    esc_address = html.escape(address)

    # 隐藏 SVG Brettel-Viénot 线性 sRGB 色觉缺陷滤镜
    svg_matrices = cvd_audit.get("svg_filter_matrices", {})
    cvd_filter_defs: list[str] = []
    for mode in CVD_MODES:
        mat = svg_matrices.get(mode, [])
        values_str = " ".join(f"{float(v):.5f}" for v in mat)
        cvd_filter_defs.append(
            f'<filter id="yf-cvd-{mode}">'
            f'<feColorMatrix type="matrix" color-interpolation-filters="linearRGB" values="{values_str}"/>'
            "</filter>"
        )
    cvd_svg_defs = (
        '<svg aria-hidden="true" width="0" height="0" '
        'style="position:absolute;width:0;height:0;overflow:hidden">'
        f'<defs>{"".join(cvd_filter_defs)}</defs></svg>'
    )

    # 动态色阶起止标签（绝不硬编码）
    accent_steps = list(accent_scale.keys())
    neutral_steps = list(neutral_scale.keys())
    accent_range_label = f"{accent_steps[0]}–{accent_steps[-1]}（共 {len(accent_steps)} 阶）" if accent_steps else "0 阶"
    neutral_range_label = f"{neutral_steps[0]}–{neutral_steps[-1]}（共 {len(neutral_steps)} 阶）" if neutral_steps else "0 阶"

    # Hero 关键指标实测数据
    body_light_ratio = contrast_ratio(_parse_hex(light_vars["--fg"]), _parse_hex(light_vars["--bg"]))
    body_light_lc = abs(apca_contrast(light_vars["--fg"], light_vars["--bg"]))
    qr_ratio_pct = float(qr_meta.get("logo_area_ratio", 0.0)) * 100.0
    qr_ver = int(qr_meta.get("version", 4))
    qr_mods = int(qr_meta.get("modules", 33))

    # 1. Logo 资产卡片 HTML
    logo_cards_html_parts: list[str] = []
    for card in logo_cards:
        stage_cls = "logo-stage"
        if card["key"] == "mono_light":
            stage_cls += " logo-stage--dark-hint"
        png_btn = ""
        if card.get("png_rel"):
            png_btn = (
                f'<a class="btn-action" href="{html.escape(card["png_rel"])}" '
                f'download="{html.escape(Path(card["png_rel"]).name)}">下载 PNG</a>'
            )
        logo_cards_html_parts.append(
            f'<article class="logo-card" data-logo-key="{html.escape(card["key"])}">'
            f'<div class="{stage_cls}">'
            f'<img src="{html.escape(card["svg_rel"])}" alt="{esc_brand} {html.escape(card["title"])}" '
            f'class="logo-preview-img" style="aspect-ratio:16/9;" loading="lazy"/>'
            "</div>"
            '<div class="logo-card-body">'
            '<div class="logo-card-head">'
            f'<h3>{html.escape(card["title"])}</h3>'
            f'<span class="meta-pill num">{html.escape(card["badge"])}</span>'
            "</div>"
            f'<p class="card-desc">{html.escape(card["desc"])}</p>'
            '<div class="card-actions">'
            f'<a class="btn-action btn-primary-sm" href="{html.escape(card["svg_rel"])}" '
            f'download="{html.escape(Path(card["svg_rel"]).name)}">下载 SVG</a>'
            f'<button type="button" class="btn-action copy-svg-btn" '
            f'data-svg-key="{html.escape(card["key"])}" '
            f'data-copy-label="{html.escape(card["title"])} SVG 代码">复制 SVG 代码</button>'
            f"{png_btn}"
            "</div>"
            "</div>"
            "</article>"
        )
    logo_cards_html = "".join(logo_cards_html_parts)

    # 2. 核心色卡（4 色制一键复制）
    color_cards_parts: list[str] = []
    for rec in core_colors:
        hex_v = rec["hex"]
        rgb_v = rec["rgb"]
        oklch_v = rec["oklch"]
        cmyk_v = rec["cmyk"]
        color_cards_parts.append(
            '<article class="color-card">'
            f'<div class="color-swatch-band" style="background:{html.escape(hex_v)}" aria-hidden="true"></div>'
            '<div class="color-card-body">'
            '<div class="color-card-head">'
            f'<h3>{html.escape(rec["name"])}</h3>'
            f'<span class="meta-pill">{html.escape(rec["role"])}</span>'
            "</div>"
            '<div class="color-formats">'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(hex_v)}" data-copy-label="HEX {html.escape(hex_v)}"><span class="fmt-tag">HEX</span><span class="fmt-val">{html.escape(hex_v)}</span></button>'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(rgb_v)}" data-copy-label="RGB {html.escape(rgb_v)}"><span class="fmt-tag">RGB</span><span class="fmt-val">{html.escape(rgb_v)}</span></button>'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(oklch_v)}" data-copy-label="OKLCH {html.escape(oklch_v)}"><span class="fmt-tag">OKLCH</span><span class="fmt-val">{html.escape(oklch_v)}</span></button>'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(cmyk_v)}" data-copy-label="CMYK {html.escape(cmyk_v)}"><span class="fmt-tag">CMYK</span><span class="fmt-val">{html.escape(cmyk_v)}</span></button>'
            "</div>"
            "</div>"
            "</article>"
        )
    color_cards_html = "".join(color_cards_parts)

    def _build_scale_chips(scale_map: dict[str, str], prefix: str) -> str:
        parts: list[str] = []
        for step, hx in scale_map.items():
            norm_hx = _norm_hex(hx)
            parts.append(
                f'<button type="button" class="scale-chip" data-copy="{html.escape(norm_hx)}" '
                f'data-copy-label="{html.escape(prefix)}-{html.escape(step)} {html.escape(norm_hx)}">'
                f'<span class="scale-chip-bar" style="background:{html.escape(norm_hx)}" aria-hidden="true"></span>'
                f'<span class="scale-chip-step num">{html.escape(step)}</span>'
                f'<span class="scale-chip-hex num">{html.escape(norm_hx)}</span>'
                "</button>"
            )
        return "".join(parts)

    accent_scale_html = _build_scale_chips(accent_scale, "accent")
    neutral_scale_html = _build_scale_chips(neutral_scale, "neutral")

    # WCAG + APCA 对比度实测行
    contrast_rows_html_parts: list[str] = []
    for row in contrast_rows:
        st_cls = "badge-pass" if row["ok"] else "badge-warn"
        st_txt = "PASS" if row["ok"] else "CHECK"
        contrast_rows_html_parts.append(
            "<tr>"
            f'<td><strong>{html.escape(row["label"])}</strong></td>'
            f'<td class="num"><span class="dot-chip" style="background:{html.escape(row["fg"])}" aria-hidden="true"></span>{html.escape(row["fg"])}</td>'
            f'<td class="num"><span class="dot-chip" style="background:{html.escape(row["bg"])}" aria-hidden="true"></span>{html.escape(row["bg"])}</td>'
            f'<td class="num"><strong>{row["wcag_ratio"]:.2f}:1</strong></td>'
            f'<td class="num"><strong>Lc {row["apca_lc"]:+.1f}</strong></td>'
            f'<td><span class="status-badge {st_cls}">{st_txt}</span></td>'
            "</tr>"
        )
    contrast_rows_html = "".join(contrast_rows_html_parts)

    # 4 卡 Brettel-Viénot 色盲实测网格（严格基于展示的 4 组语义色计算 min_de）
    cvd_cards_html_parts: list[str] = []
    for c_item in cvd_cards_data:
        swatches_html = "".join(
            '<div class="cvd-swatch-item">'
            f'<span class="cvd-swatch-bar" style="background:{html.escape(sw["hex"])}" aria-hidden="true"></span>'
            f'<span class="cvd-swatch-role">{html.escape(sw["label"])}</span>'
            f'<span class="cvd-swatch-hex num">{html.escape(sw["hex"])}</span>'
            "</div>"
            for sw in c_item["swatches"]
        )
        cvd_cards_html_parts.append(
            f'<article class="cvd-card" data-cvd-mode="{html.escape(c_item["mode"])}">'
            '<div class="cvd-card-head">'
            f'<div><h3>{html.escape(c_item["zh_name"])}</h3>'
            f'<span class="cvd-card-en">{html.escape(c_item["en_name"])}</span></div>'
            f'<span class="status-badge {html.escape(c_item["badge_cls"])}">{html.escape(c_item["badge_txt"])}</span>'
            "</div>"
            f'<div class="cvd-swatch-list">{swatches_html}</div>'
            '<div class="cvd-metrics num">'
            f'<span>红绿 ΔE <strong>{c_item["rg_de"]:.1f}</strong></span>'
            f'<span>4 色最小 ΔE <strong>{c_item["min_de"]:.1f}</strong></span>'
            "</div>"
            "</article>"
        )
    cvd_cards_html = "".join(cvd_cards_html_parts)

    # 3. 排印字阶样本与 8px 标尺
    default_specimen = f"{brand} · {tagline}"
    type_levels = [
        ("Display", "display", "40px / 1.18", "700", "品牌主标题与展板核心视觉"),
        ("H1", "h1", "30px / 1.25", "700", "门户首屏与章节一级主标"),
        ("H2", "h2", "22px / 1.32", "700", "模块导语与中级标题"),
        ("Body", "body", "16px / 1.60", "400", "长文规范、说明正文与商务信函"),
        ("Mono", "mono", "14px / 1.50", "500", "色值代码、版本号与 tabular-nums 数据"),
    ]
    specimen_rows_html = "".join(
        '<div class="specimen-row">'
        '<div class="specimen-meta">'
        f'<span class="specimen-tag">{name}</span>'
        f'<span class="specimen-spec num">{spec} · W{weight}</span>'
        f'<span class="specimen-use">{use}</span>'
        "</div>"
        f'<div class="specimen-sample specimen-{cls_key}">{html.escape(default_specimen)}</div>'
        "</div>"
        for name, cls_key, spec, weight, use in type_levels
    )

    spacing_steps = [
        (4, "0.5x · 紧凑徽章内距", 12),
        (8, "1x · 原子网格基准", 20),
        (16, "2x · 组件内部留白", 36),
        (24, "3x · 卡片内容呼吸区", 52),
        (32, "4x · 区块双栏间距", 72),
        (48, "6x · 章节宏观间隔", 100),
    ]
    spacing_html = "".join(
        '<div class="space-row">'
        f'<span class="space-px num">{px}px</span>'
        '<div class="space-track" aria-hidden="true">'
        f'<span class="space-bar" style="width:{pct}%"></span>'
        "</div>"
        f'<span class="space-desc">{desc}</span>'
        "</div>"
        for px, desc, pct in spacing_steps
    )

    # 4. 品牌实景与应用画廊
    gallery_cards_parts: list[str] = []
    for item in gallery_images:
        fit_cls = "gallery-img--contain" if item.get("object_fit") == "contain" else "gallery-img--cover"
        gallery_cards_parts.append(
            '<article class="gallery-card">'
            f'<button type="button" class="gallery-trigger" '
            f'data-lightbox-src="{html.escape(item["rel_path"])}" '
            f'data-lightbox-title="{html.escape(item["title"])}" '
            f'data-lightbox-meta="{html.escape(item["category"])} · {html.escape(item["format"])}">'
            f'<img src="{html.escape(item["rel_path"])}" '
            f'alt="{esc_brand} {html.escape(item["title"])}" '
            f'class="gallery-img {fit_cls}" style="aspect-ratio:4/3;" loading="lazy"/>'
            "</button>"
            '<div class="gallery-card-foot">'
            '<div>'
            f'<h3>{html.escape(item["title"])}</h3>'
            f'<span class="gallery-meta num">{html.escape(item["category"])} · {html.escape(item["format"])}</span>'
            "</div>"
            f'<a class="btn-action" href="{html.escape(item["rel_path"])}" '
            f'download="{html.escape(item["filename"])}">下载</a>'
            "</div>"
            "</article>"
        )
    gallery_cards_html = "".join(gallery_cards_parts)

    gallery_docs_html = ""
    if gallery_docs:
        doc_links = "".join(
            '<div class="doc-item">'
            f'<div><strong>{html.escape(d["title"])}</strong>'
            f'<span class="doc-meta num">{html.escape(d["category"])} · PDF · {_format_file_size(int(d["bytes"]))}</span></div>'
            f'<a class="btn-action" href="{html.escape(d["rel_path"])}" download="{html.escape(d["filename"])}">下载 PDF</a>'
            "</div>"
            for d in gallery_docs
        )
        gallery_docs_html = f'<div class="doc-strip"><h3>印前与文档附件</h3><div class="doc-list">{doc_links}</div></div>'

    # 5. 8 页原生 PPTX 提案卡片
    deck_slides = [
        ("01", "品牌封面", "品牌主标志、定位口号与提案人信息"),
        ("02", "品牌定位与受众", "核心价值主张、视觉调性与行业参照"),
        ("03", "标志识别系统", "多变体锁形展示与 x 安全净空铁律"),
        ("04", "OKLCH 色彩体系", "品牌主色、十阶色板与 WCAG 对比实测"),
        ("05", "排印与版式网格", "中英文字阶规范与 8px 空间韵律"),
        ("06", "商业数据洞察", "出版级商业图表与核心业务指标"),
        ("07", "商务物料落地", "名片、信纸、邮件签名与社媒头图"),
        ("08", "联络与行动指引", "品牌联系人、官网与高纠错扫码入口"),
    ]
    deck_outline_html = "".join(
        '<li class="deck-slide-item">'
        f'<span class="deck-num num">{num}</span>'
        f'<div><strong>{title}</strong><span class="deck-sub">{desc}</span></div>'
        "</li>"
        for num, title, desc in deck_slides
    )
    if deck_info:
        deck_card_html = (
            '<div class="deck-header-row">'
            '<div>'
            f'<h3>{html.escape(deck_info["filename"])}</h3>'
            f'<p class="card-desc num">16:9 原生可编辑 PowerPoint 提案 · 8 页完整结构 · {_format_file_size(int(deck_info["bytes"]))}</p>'
            "</div>"
            f'<a class="btn-action btn-primary-sm" href="{html.escape(deck_info["rel_path"])}" '
            f'download="{html.escape(deck_info["filename"])}">下载 PPTX 提案</a>'
            "</div>"
        )
    else:
        deck_card_html = (
            '<div class="deck-header-row">'
            '<div>'
            '<h3>一键生成 8 页原生 .pptx 品牌提案</h3>'
            '<p class="card-desc">当前门户尚未挂载现成 PPTX，复制下方命令即可离线生成 16:9 可编辑提案演示文稿。</p>'
            "</div>"
            f'<button type="button" class="btn-action btn-primary-sm copy-token-btn" '
            f'data-copy="{html.escape(deck_cli_cmd)}" data-copy-label="PPTX 提案生成命令">复制生成命令</button>'
            "</div>"
            f'<pre class="cli-box"><code>{html.escape(deck_cli_cmd)}</code></pre>'
        )

    svg_json_blob = json.dumps(svg_source_map, ensure_ascii=False).replace("</", "<\\/")
    light_css_vars = _css_var_lines(light_vars, indent="  ")
    dark_css_vars = _css_var_lines(dark_vars, indent="    ")
    dark_css_vars_root = _css_var_lines(dark_vars, indent="  ")

    stage_paper = nudge_away_from_tailwind(light_vars["--surface"])
    stage_ink = nudge_away_from_tailwind("#161513")
    stage_accent = nudge_away_from_tailwind(theme["accent"])

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-cvd="normal">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{esc_brand} — 离线企业品牌门户站</title>
<style>
:root {{
  color-scheme: light dark;
  --font-display: {_FONT_STACK_SERIF};
  --font-sans: {_FONT_STACK_SANS};
  --font-mono: {_FONT_STACK_MONO};
  --stage-paper: {stage_paper};
  --stage-ink: {stage_ink};
  --stage-accent: {stage_accent};
  --radius-sm: 6px;
  --radius-md: 12px;
  --radius-lg: 16px;
{light_css_vars}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{dark_css_vars}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{dark_css_vars_root}
}}
:root[data-theme="light"] {{
  color-scheme: light;
}}
:root[data-cvd="protanopia"] main,
:root[data-cvd="protanopia"] footer {{
  filter: url(#yf-cvd-protanopia);
}}
:root[data-cvd="deuteranopia"] main,
:root[data-cvd="deuteranopia"] footer {{
  filter: url(#yf-cvd-deuteranopia);
}}
:root[data-cvd="tritanopia"] main,
:root[data-cvd="tritanopia"] footer {{
  filter: url(#yf-cvd-tritanopia);
}}
:root[data-cvd="achromatopsia"] main,
:root[data-cvd="achromatopsia"] footer {{
  filter: url(#yf-cvd-achromatopsia);
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  font-size: 16px;
  scroll-behavior: smooth;
}}
body {{
  margin: 0;
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
  background: var(--bg);
  color: var(--fg);
  -webkit-font-smoothing: antialiased;
  overflow-x: hidden;
}}
img, svg {{
  max-width: 100%;
  height: auto;
}}
.num {{
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}}
.sr-only {{
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}}
a:focus-visible,
button:focus-visible,
input:focus-visible,
select:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}}
.topbar {{
  position: sticky;
  top: 0;
  z-index: 40;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}}
.topbar-inner {{
  max-width: 1240px;
  margin: 0 auto;
  padding: 12px 24px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 18px;
}}
.brand-lockup {{
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  text-decoration: none;
  color: var(--fg);
  min-height: 36px;
}}
.brand-emblem {{
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.brand-emblem svg {{
  width: 34px;
  height: 34px;
  display: block;
}}
.brand-name {{
  font-weight: 700;
  font-size: 1.05rem;
  letter-spacing: 0.01em;
  overflow-wrap: anywhere;
}}
.topbar-right {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  min-width: 0;
}}
.portal-nav {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}}
.portal-nav a {{
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.92rem;
  font-weight: 500;
  transition: background 140ms ease, color 140ms ease;
}}
.portal-nav a:hover {{
  background: var(--surface-alt);
  color: var(--fg);
}}
.topbar-controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.topbar-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 40px;
  padding: 8px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 140ms ease, border-color 140ms ease;
}}
.topbar-btn:hover {{
  border-color: var(--accent);
}}
.cvd-select {{
  min-height: 40px;
  min-width: 215px;
  max-width: 100%;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
}}
.container {{
  max-width: 1240px;
  margin: 0 auto;
  padding: 32px 24px 64px;
}}
.hero-band {{
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 24px;
  align-items: stretch;
  margin-bottom: 32px;
}}
.hero-copy-card,
.hero-stage-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 28px;
  min-width: 0;
}}
.eyebrow {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  font-size: 0.82rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  margin-bottom: 14px;
}}
.hero-copy-card h1 {{
  margin: 0 0 10px;
  font-family: var(--font-display);
  font-size: clamp(1.85rem, 3.2vw, 2.6rem);
  line-height: 1.18;
  letter-spacing: -0.01em;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.hero-sub {{
  margin: 0 0 14px;
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--accent);
  letter-spacing: 0.03em;
  overflow-wrap: anywhere;
}}
.hero-tagline {{
  margin: 0 0 20px;
  font-size: 1rem;
  color: var(--fg-sec);
  max-width: 56ch;
  overflow-wrap: anywhere;
}}
.hero-meta-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.meta-pill {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg-sec);
  font-size: 0.8rem;
  font-weight: 500;
}}
.hero-stage-card {{
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 16px;
}}
.hero-logo-stage {{
  flex: 1;
  min-height: 168px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  border-radius: var(--radius-md);
  background: var(--stage-paper);
  border: 1px solid var(--border);
}}
.hero-logo-img {{
  max-height: 92px;
  width: auto;
  display: block;
}}
.hero-stage-caption {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.85rem;
  color: var(--fg-sec);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 48px;
}}
.kpi-item {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  min-width: 0;
}}
.kpi-label {{
  display: block;
  font-size: 0.82rem;
  color: var(--fg-sec);
  margin-bottom: 6px;
}}
.kpi-val {{
  display: block;
  font-size: 1.05rem;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.portal-section {{
  margin-bottom: 52px;
  scroll-margin-top: 84px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px 20px;
  padding-bottom: 14px;
  margin-bottom: 22px;
  border-bottom: 1px solid var(--border);
}}
.section-head h2 {{
  margin: 0;
  font-family: var(--font-display);
  font-size: 1.45rem;
  line-height: 1.28;
  color: var(--fg);
}}
.section-lead {{
  margin: 4px 0 0;
  color: var(--fg-sec);
  font-size: 0.94rem;
}}
.surface-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.surface-btn {{
  min-height: 38px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 140ms ease, color 140ms ease, border-color 140ms ease;
}}
.surface-btn[aria-pressed="true"] {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.logo-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
}}
.logo-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}}
.logo-stage {{
  min-height: 164px;
  padding: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--stage-paper);
  border-bottom: 1px solid var(--border);
  transition: background 160ms ease;
}}
.logo-grid[data-surface="paper"] .logo-stage--dark-hint {{
  background: var(--stage-ink);
}}
.logo-grid[data-surface="ink"] .logo-stage {{
  background: var(--stage-ink);
}}
.logo-grid[data-surface="accent"] .logo-stage {{
  background: var(--stage-accent);
}}
.logo-grid[data-surface="checker"] .logo-stage {{
  background-color: var(--stage-paper);
  background-image:
    linear-gradient(45deg, rgba(128, 124, 118, 0.16) 25%, transparent 25%),
    linear-gradient(-45deg, rgba(128, 124, 118, 0.16) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, rgba(128, 124, 118, 0.16) 75%),
    linear-gradient(-45deg, transparent 75%, rgba(128, 124, 118, 0.16) 75%);
  background-size: 20px 20px;
  background-position: 0 0, 0 10px, 10px -10px, -10px 0;
}}
.logo-preview-img {{
  max-height: 112px;
  max-width: 100%;
  width: auto;
  object-fit: contain;
  display: block;
}}
.logo-card-body {{
  padding: 16px 18px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1;
}}
.logo-card-head,
.color-card-head,
.cvd-card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}}
.logo-card-body h3,
.color-card-body h3,
.cvd-card-head h3,
.gallery-card-foot h3,
.deck-header-row h3,
.sub-heading {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: var(--fg);
}}
.card-desc {{
  margin: 0;
  font-size: 0.88rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.card-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
  padding-top: 6px;
}}
.btn-action {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 36px;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  text-decoration: none;
  font-family: var(--font-sans);
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease;
}}
.btn-action:hover {{
  border-color: var(--accent);
}}
.btn-primary-sm {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.color-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 28px;
}}
.color-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
  min-width: 0;
}}
.color-swatch-band {{
  height: 76px;
  border-bottom: 1px solid var(--border-strong);
  box-shadow: inset 0 0 0 1px rgba(127, 127, 127, 0.24);
}}
html[data-theme="dark"] .color-swatch-band,
html[data-theme="dark"] .scale-chip-bar {{
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.22);
}}
.color-card-body {{
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.color-formats {{
  display: flex;
  flex-direction: column;
  gap: 6px;
}}
.copy-token-btn {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 34px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  font-size: 0.78rem;
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms ease;
}}
.copy-token-btn:hover {{
  border-color: var(--accent);
}}
.card-actions .copy-token-btn,
.deck-header-row .copy-token-btn {{
  width: auto;
  flex: 0 0 auto;
  justify-content: center;
  text-align: center;
  padding: 6px 14px;
  font-size: 0.85rem;
  font-weight: 600;
  min-height: 36px;
}}
.fmt-tag {{
  font-weight: 700;
  color: var(--fg);
  opacity: 0.84;
  flex: 0 0 auto;
}}
.fmt-val {{
  overflow-wrap: anywhere;
  text-align: right;
}}
.scale-block {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 18px 20px;
  margin-bottom: 20px;
}}
.scale-block-head {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}}
.scale-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 8px;
}}
.scale-chip {{
  display: flex;
  flex-direction: column;
  align-items: stretch;
  min-height: 76px;
  padding: 0;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
}}
.scale-chip-bar {{
  height: 34px;
  display: block;
  border-bottom: 1px solid var(--border-strong);
  box-shadow: inset 0 0 0 1px rgba(127, 127, 127, 0.22);
}}
.scale-chip-step {{
  padding: 5px 8px 0;
  font-size: 0.8rem;
  font-weight: 700;
  color: var(--fg);
}}
.scale-chip-hex {{
  padding: 2px 8px 6px;
  font-size: 0.78rem;
  color: var(--fg);
  opacity: 0.86;
  overflow-wrap: anywhere;
}}
.table-wrap {{
  overflow-x: auto;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  margin-bottom: 24px;
}}
.audit-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}}
.audit-table th,
.audit-table td {{
  padding: 10px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
}}
.audit-table th {{
  background: var(--surface-alt);
  color: var(--fg-sec);
  font-weight: 600;
}}
.audit-table tr:last-child td {{
  border-bottom: 0;
}}
.dot-chip {{
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 3px;
  border: 1px solid var(--border-strong);
  margin-right: 6px;
  vertical-align: middle;
}}
.status-badge {{
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 700;
}}
.badge-pass {{
  background: var(--pass-bg);
  color: var(--pass-fg);
}}
.badge-warn {{
  background: var(--warn-bg);
  color: var(--warn-fg);
}}
.badge-neutral {{
  background: var(--surface-alt);
  color: var(--fg-sec);
  border: 1px solid var(--border);
}}
.cvd-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}}
.cvd-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.cvd-card-en {{
  display: block;
  font-size: 0.78rem;
  color: var(--fg-sec);
}}
.cvd-swatch-list {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}}
.cvd-swatch-item {{
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}}
.cvd-swatch-bar {{
  height: 22px;
  border-radius: 4px;
  border: 1px solid var(--border);
}}
.cvd-swatch-role {{
  font-size: 0.76rem;
  font-weight: 600;
  color: var(--fg);
}}
.cvd-swatch-hex {{
  font-size: 0.72rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.cvd-metrics {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--fg-sec);
  border-top: 1px solid var(--border);
  padding-top: 8px;
}}
.type-lab-grid {{
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.65fr);
  gap: 20px;
}}
.type-panel,
.space-panel {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 20px;
  min-width: 0;
}}
.specimen-control {{
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 18px;
}}
.specimen-control label {{
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--fg);
}}
.specimen-input {{
  width: 100%;
  min-height: 44px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 1rem;
}}
.specimen-list {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.specimen-row {{
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border);
}}
.specimen-row:last-child {{
  border-bottom: 0;
  padding-bottom: 0;
}}
.specimen-meta {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 6px;
  font-size: 0.8rem;
  color: var(--fg-sec);
}}
.specimen-tag {{
  font-weight: 700;
  color: var(--accent);
}}
.specimen-sample {{
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.specimen-display {{
  font-family: var(--font-display);
  font-size: clamp(1.5rem, 2.8vw, 2.35rem);
  line-height: 1.18;
  font-weight: 700;
}}
.specimen-h1 {{
  font-family: var(--font-display);
  font-size: clamp(1.35rem, 2.2vw, 1.85rem);
  line-height: 1.25;
  font-weight: 700;
}}
.specimen-h2 {{
  font-size: 1.32rem;
  line-height: 1.32;
  font-weight: 700;
}}
.specimen-body {{
  font-size: 1rem;
  line-height: 1.6;
}}
.specimen-mono {{
  font-family: var(--font-mono);
  font-size: 0.88rem;
  line-height: 1.5;
}}
.space-list {{
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 14px 0 22px;
}}
.space-row {{
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr);
  gap: 6px 10px;
  align-items: center;
}}
.space-px {{
  font-size: 0.84rem;
  font-weight: 700;
  color: var(--fg);
}}
.space-track {{
  height: 12px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  overflow: hidden;
}}
.space-bar {{
  display: block;
  height: 100%;
  background: var(--accent);
  border-radius: 999px;
}}
.space-desc {{
  grid-column: 1 / -1;
  font-size: 0.82rem;
  color: var(--fg-sec);
}}
.rules-list {{
  margin: 10px 0 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.88rem;
  color: var(--fg-sec);
}}
.qr-showcase {{
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 24px;
  align-items: center;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 22px;
  margin-bottom: 24px;
}}
.qr-frame {{
  background: var(--stage-paper);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.qr-preview-img {{
  width: 184px;
  height: 184px;
  display: block;
  object-fit: contain;
}}
.qr-info {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}}
.qr-badges {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.qr-url {{
  margin: 0;
  font-size: 0.9rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.gallery-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
}}
.gallery-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}}
.gallery-trigger {{
  display: block;
  width: 100%;
  min-height: 190px;
  padding: 0;
  border: 0;
  border-bottom: 1px solid var(--border);
  background: var(--surface-alt);
  cursor: pointer;
  overflow: hidden;
}}
.gallery-img {{
  width: 100%;
  height: 200px;
  display: block;
}}
.gallery-img--cover {{
  object-fit: cover;
}}
.gallery-img--contain {{
  object-fit: contain;
  padding: 12px;
}}
.gallery-card-foot {{
  padding: 14px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.gallery-meta {{
  display: block;
  font-size: 0.78rem;
  color: var(--fg-sec);
  margin-top: 3px;
}}
.doc-strip {{
  margin-top: 20px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 18px;
}}
.doc-list {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}}
.doc-item {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
}}
.doc-meta {{
  display: block;
  font-size: 0.78rem;
  color: var(--fg-sec);
}}
.deck-panel {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 22px;
}}
.deck-header-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 16px;
}}
.cli-box {{
  margin: 0 0 18px;
  padding: 14px 16px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.84rem;
  overflow-x: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.deck-slides-grid {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}}
.deck-slide-item {{
  display: flex;
  gap: 10px;
  padding: 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  min-width: 0;
}}
.deck-num {{
  font-weight: 700;
  color: var(--accent);
  font-size: 0.85rem;
  flex: 0 0 auto;
}}
.deck-sub {{
  display: block;
  font-size: 0.8rem;
  color: var(--fg-sec);
  margin-top: 2px;
}}
.portal-footer {{
  border-top: 1px solid var(--border);
  background: var(--surface);
  padding: 24px;
}}
.footer-inner {{
  max-width: 1240px;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px 24px;
  font-size: 0.86rem;
  color: var(--fg-sec);
}}
.portal-toast {{
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 60;
  max-width: min(360px, calc(100vw - 32px));
  padding: 12px 16px;
  border-radius: var(--radius-sm);
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  font-size: 0.88rem;
  font-weight: 600;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
  opacity: 0;
  pointer-events: none;
  transform: translateY(8px);
  transition: opacity 160ms ease, transform 160ms ease;
}}
.portal-toast.is-visible {{
  opacity: 1;
  transform: translateY(0);
}}
.portal-lightbox {{
  width: min(920px, calc(100vw - 24px));
  max-height: calc(100vh - 32px);
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--fg);
}}
.portal-lightbox::backdrop {{
  background: rgba(16, 15, 14, 0.72);
}}
.lightbox-head {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
}}
.lightbox-body {{
  padding: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--surface-alt);
}}
.lightbox-img {{
  max-height: 70vh;
  max-width: 100%;
  width: auto;
  object-fit: contain;
  display: block;
}}
@media (max-width: 1040px) {{
  .hero-band,
  .type-lab-grid {{
    grid-template-columns: 1fr;
  }}
  .kpi-strip,
  .color-grid,
  .cvd-grid,
  .deck-slides-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
  .logo-grid,
  .gallery-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 680px) {{
  .topbar {{
    position: static;
  }}
  .topbar-inner {{
    padding: 12px 14px;
    flex-direction: column;
    align-items: stretch;
  }}
  .topbar-right,
  .topbar-controls {{
    flex-direction: column;
    align-items: stretch;
  }}
  .portal-nav {{
    gap: 4px;
  }}
  .cvd-select {{
    min-width: 0;
    width: 100%;
  }}
  .topbar-btn {{
    width: 100%;
  }}
  .container {{
    padding: 20px 14px 48px;
  }}
  .hero-copy-card,
  .hero-stage-card,
  .type-panel,
  .space-panel,
  .qr-showcase,
  .deck-panel {{
    padding: 16px;
  }}
  .kpi-strip,
  .logo-grid,
  .color-grid,
  .cvd-grid,
  .gallery-grid,
  .doc-list,
  .deck-slides-grid,
  .qr-showcase {{
    grid-template-columns: 1fr;
  }}
  .qr-preview-img {{
    width: 160px;
    height: 160px;
  }}
  .scale-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  html {{
    scroll-behavior: auto;
  }}
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }}
}}
</style>
</head>
<body>
{cvd_svg_defs}
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-lockup" href="#portalMain">
      <span class="brand-emblem" aria-hidden="true">
        <svg viewBox="0 0 120 120" width="34" height="34">{mark_icon_svg_inner}</svg>
      </span>
      <span class="brand-name">{esc_brand}</span>
    </a>
    <div class="topbar-right">
      <nav class="portal-nav" aria-label="品牌门户章节">
        <a href="#sec-logos">标志</a>
        <a href="#sec-colors">色彩</a>
        <a href="#sec-type">排印</a>
        <a href="#sec-gallery">物料与二维码</a>
        <a href="#sec-deck">提案</a>
      </nav>
      <div class="topbar-controls">
        <button type="button" id="portalThemeBtn" class="topbar-btn" aria-pressed="false">切换深色</button>
        <label for="portalCvdSelect" class="sr-only">色觉缺陷仿真模式</label>
        <select id="portalCvdSelect" class="cvd-select">
          <option value="normal">正常视觉 Normal</option>
          <option value="protanopia">红盲 Protanopia</option>
          <option value="deuteranopia">绿盲 Deuteranopia</option>
          <option value="tritanopia">蓝盲 Tritanopia</option>
          <option value="achromatopsia">全色盲 Achromatopsia</option>
        </select>
      </div>
    </div>
  </div>
</header>

<main id="portalMain" class="container">
  <section class="hero-band" aria-label="品牌核心概览">
    <div class="hero-copy-card">
      <span class="eyebrow">BRAND PORTAL · 离线企业品牌门户</span>
      <h1>{esc_brand}</h1>
      <p class="hero-sub">{esc_sub}</p>
      <p class="hero-tagline">{esc_tagline}</p>
      <div class="hero-meta-row">
        <span class="meta-pill">原语：{html.escape(style_key)}</span>
        <span class="meta-pill">色板：{html.escape(palette_name)}</span>
        <span class="meta-pill">联系人：{esc_person} · {esc_ptitle}</span>
      </div>
    </div>
    <div class="hero-stage-card">
      <div class="hero-logo-stage">
        <img src="assets/logos/svg/logo-horizontal.svg" alt="{esc_brand} 横版主标志" class="hero-logo-img" width="360" height="96"/>
      </div>
      <div class="hero-stage-caption">
        <span>主视觉锁形 · 零外链纯矢量</span>
        <span class="num">{esc_web}</span>
      </div>
    </div>
  </section>

  <div class="kpi-strip" aria-label="品牌系统核心指标">
    <div class="kpi-item">
      <span class="kpi-label">标志资产体系</span>
      <span class="kpi-val num">12 风格原语 / 6 变体标志</span>
    </div>
    <div class="kpi-item">
      <span class="kpi-label">色彩令牌规模</span>
      <span class="kpi-val num">{len(accent_steps)} 阶 OKLCH 令牌</span>
    </div>
    <div class="kpi-item">
      <span class="kpi-label">对比度双标实测</span>
      <span class="kpi-val num">WCAG {body_light_ratio:.1f}:1 · APCA Lc {body_light_lc:.0f}</span>
    </div>
    <div class="kpi-item">
      <span class="kpi-label">品牌嵌标二维码</span>
      <span class="kpi-val num">EC-H 30% · V{qr_ver} · {qr_ratio_pct:.1f}%</span>
    </div>
  </div>

  <section id="sec-logos" class="portal-section">
    <div class="section-head">
      <div>
        <h2>01 · 标志资产中心</h2>
        <p class="section-lead">实时切换不同承印底色检验标志识别度，支持一键下载矢量 SVG / PNG 与复制源码。</p>
      </div>
      <div class="surface-bar" role="group" aria-label="标志底色试装器">
        <button type="button" class="surface-btn" data-surface="paper" aria-pressed="true">浅纸底</button>
        <button type="button" class="surface-btn" data-surface="ink" aria-pressed="false">深墨底</button>
        <button type="button" class="surface-btn" data-surface="accent" aria-pressed="false">强调色底</button>
        <button type="button" class="surface-btn" data-surface="checker" aria-pressed="false">格纹透明底</button>
      </div>
    </div>
    <div id="portalLogoGrid" class="logo-grid" data-surface="paper">
      {logo_cards_html}
    </div>
  </section>

  <section id="sec-colors" class="portal-section">
    <div class="section-head">
      <div>
        <h2>02 · OKLCH 色彩实验室</h2>
        <p class="section-lead">全色系提供 HEX / RGB / OKLCH / CMYK 四色制一键复制、十阶色阶与 Brettel-Viénot 色盲可分性实测。</p>
      </div>
    </div>
    <div class="color-grid">
      {color_cards_html}
    </div>
    <div class="scale-block">
      <div class="scale-block-head">
        <h3 class="sub-heading">品牌主色阶 · {html.escape(accent_range_label)}</h3>
        <span class="meta-pill">点击色块复制 HEX</span>
      </div>
      <div class="scale-grid">{accent_scale_html}</div>
    </div>
    <div class="scale-block">
      <div class="scale-block-head">
        <h3 class="sub-heading">微染中性灰阶 · {html.escape(neutral_range_label)}</h3>
        <span class="meta-pill">零 Tailwind 默认灰</span>
      </div>
      <div class="scale-grid">{neutral_scale_html}</div>
    </div>
    <div class="table-wrap">
      <table class="audit-table">
        <thead>
          <tr>
            <th>语义组合</th>
            <th>前景色</th>
            <th>背景色</th>
            <th>WCAG 2.1</th>
            <th>APCA Lc</th>
            <th>结论</th>
          </tr>
        </thead>
        <tbody>
          {contrast_rows_html}
        </tbody>
      </table>
    </div>
    <div class="cvd-grid">
      {cvd_cards_html}
    </div>
  </section>

  <section id="sec-type" class="portal-section">
    <div class="section-head">
      <div>
        <h2>03 · 排印字阶与 8px 空间标尺</h2>
        <p class="section-lead">输入真实业务文案实时试排五级字阶，遵循 8px 原子空间网格与等宽数字对齐规范。</p>
      </div>
    </div>
    <div class="type-lab-grid">
      <div class="type-panel">
        <div class="specimen-control">
          <label for="portalSpecimenInput">输入实时预览文案</label>
          <input id="portalSpecimenInput" class="specimen-input" type="text" value="{html.escape(default_specimen)}" autocomplete="off"/>
        </div>
        <div class="specimen-list">
          {specimen_rows_html}
        </div>
      </div>
      <div class="space-panel">
        <h3 class="sub-heading">8px 空间韵律标尺</h3>
        <div class="space-list">
          {spacing_html}
        </div>
        <h3 class="sub-heading">排印与网格铁律</h3>
        <ul class="rules-list">
          <li>正文基准字号严格不低于 16px，行高维持在 1.5–1.65 区间。</li>
          <li>数据、色值、版本号统一启用 tabular-nums 等宽数字对齐。</li>
          <li>标题层级保持唯一 h1 与 h1 → h2 → h3 连续递增，绝不跳级。</li>
          <li>标志四周保持不低于 1x 的安全净空，严禁变形拉伸或擅改配色。</li>
        </ul>
      </div>
    </div>
  </section>

  <section id="sec-gallery" class="portal-section">
    <div class="section-head">
      <div>
        <h2>04 · 品牌应用画廊与 EC-H 嵌标二维码</h2>
        <p class="section-lead">内置 ISO EC-H 30% 容错中心嵌标二维码与便携离线物料展台，点击任意画廊卡片支持高清灯箱检视。</p>
      </div>
    </div>
    <div class="qr-showcase">
      <div class="qr-frame">
        <img src="assets/brand-qr-ech.svg" alt="{esc_brand} EC-H 中心嵌标矢量二维码" class="qr-preview-img" width="240" height="240"/>
      </div>
      <div class="qr-info">
        <h3 class="sub-heading">高纠错品牌嵌标二维码</h3>
        <div class="qr-badges">
          <span class="status-badge badge-pass">ISO EC-H 30% 容错</span>
          <span class="meta-pill num">中心安全区 &lt;=14%（实测 {qr_ratio_pct:.1f}%）</span>
          <span class="meta-pill num">V{qr_ver} · {qr_mods}×{qr_mods} 模块</span>
        </div>
        <p class="qr-url num">{esc_web}</p>
        <div class="card-actions">
          <a class="btn-action btn-primary-sm" href="assets/brand-qr-ech.svg" download="brand-qr-ech.svg">下载矢量 SVG</a>
          <button type="button" class="btn-action copy-token-btn" data-copy="{esc_web}" data-copy-label="品牌官网地址">复制官网链接</button>
        </div>
      </div>
    </div>
    <div class="gallery-grid">
      {gallery_cards_html}
    </div>
    {gallery_docs_html}
  </section>

  <section id="sec-deck" class="portal-section">
    <div class="section-head">
      <div>
        <h2>05 · 8 页原生 .pptx 品牌提案中心</h2>
        <p class="section-lead">标准化 16:9 宽屏品牌与数据提案结构，覆盖标志、色彩、排印、商图与物料落地全链路。</p>
      </div>
    </div>
    <div class="deck-panel">
      {deck_card_html}
      <ol class="deck-slides-grid">
        {deck_outline_html}
      </ol>
    </div>
  </section>
</main>

<footer class="portal-footer">
  <div class="footer-inner">
    <span>{esc_brand} · {esc_sub}</span>
    <span>{esc_person}（{esc_ptitle}） · {esc_phone} · {esc_email} · {esc_address}</span>
  </div>
</footer>

<dialog id="portalLightbox" class="portal-lightbox" aria-labelledby="portalLightboxTitle">
  <div class="lightbox-head">
    <div>
      <strong id="portalLightboxTitle">品牌资产预览</strong>
      <div id="portalLightboxMeta" class="gallery-meta num"></div>
    </div>
    <button type="button" id="portalLightboxClose" class="btn-action">关闭</button>
  </div>
  <div class="lightbox-body">
    <img id="portalLightboxImg" src="assets/logos/svg/logo-horizontal.svg" alt="品牌资产高清预览" class="lightbox-img" style="aspect-ratio:16/9;"/>
  </div>
</dialog>

<div id="portalToast" class="portal-toast" role="status" aria-live="polite"></div>

<script type="application/json" id="portalSvgData">{svg_json_blob}</script>
<script>
(function() {{
  const root = document.documentElement;
  const toastEl = document.getElementById("portalToast");
  let toastTimer = null;

  function showToast(msg) {{
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("is-visible");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function() {{
      toastEl.classList.remove("is-visible");
    }}, 2200);
  }}

  function copyText(text, label) {{
    const doneMsg = "已复制：" + (label || text);
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {{
      navigator.clipboard.writeText(text).then(function() {{
        showToast(doneMsg);
      }}).catch(function() {{
        fallbackCopy(text, doneMsg);
      }});
    }} else {{
      fallbackCopy(text, doneMsg);
    }}
  }}

  function fallbackCopy(text, doneMsg) {{
    try {{
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }} catch (e) {{}}
    showToast(doneMsg);
  }}

  // 1. 浅/深极性切换
  const themeBtn = document.getElementById("portalThemeBtn");
  function syncThemeBtn() {{
    if (!themeBtn) return;
    const isDark = root.dataset.theme === "dark" ||
      (!root.dataset.theme && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    themeBtn.setAttribute("aria-pressed", isDark ? "true" : "false");
    themeBtn.textContent = isDark ? "切换浅色" : "切换深色";
  }}
  if (themeBtn) {{
    syncThemeBtn();
    themeBtn.addEventListener("click", function() {{
      const curDark = root.dataset.theme === "dark" ||
        (!root.dataset.theme && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      root.dataset.theme = curDark ? "light" : "dark";
      syncThemeBtn();
    }});
    if (typeof MutationObserver !== "undefined") {{
      new MutationObserver(syncThemeBtn).observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
    }}
  }}

  // 2. 实时 Brettel-Viénot 色觉缺陷仿真切换
  const cvdSelect = document.getElementById("portalCvdSelect");
  if (cvdSelect) {{
    cvdSelect.addEventListener("change", function() {{
      root.dataset.cvd = cvdSelect.value || "normal";
    }});
  }}

  // 3. Logo 底色试装器
  const logoGrid = document.getElementById("portalLogoGrid");
  const surfaceBtns = document.querySelectorAll(".surface-btn");
  surfaceBtns.forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      const sf = btn.getAttribute("data-surface") || "paper";
      if (logoGrid) logoGrid.dataset.surface = sf;
      surfaceBtns.forEach(function(b) {{
        b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      }});
    }});
  }});

  // 4. 复制 SVG 源码与色值/命令按钮
  let svgMap = {{}};
  const svgDataEl = document.getElementById("portalSvgData");
  if (svgDataEl) {{
    try {{ svgMap = JSON.parse(svgDataEl.textContent || "{{}}"); }} catch (e) {{}}
  }}
  document.querySelectorAll(".copy-svg-btn").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      const key = btn.getAttribute("data-svg-key") || "";
      const label = btn.getAttribute("data-copy-label") || key;
      const code = svgMap[key] || "";
      if (code) copyText(code, label);
    }});
  }});
  document.querySelectorAll("[data-copy]").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      const val = btn.getAttribute("data-copy") || "";
      const label = btn.getAttribute("data-copy-label") || val;
      if (val) copyText(val, label);
    }});
  }});

  // 5. 实时品牌文案试排器
  const specInput = document.getElementById("portalSpecimenInput");
  const specSamples = document.querySelectorAll(".specimen-sample");
  const fallbackSpec = specInput ? specInput.value : "";
  if (specInput) {{
    specInput.addEventListener("input", function() {{
      const txt = specInput.value.trim() || fallbackSpec;
      specSamples.forEach(function(el) {{ el.textContent = txt; }});
    }});
  }}

  // 6. 原生 <dialog> 高清灯箱
  const lightbox = document.getElementById("portalLightbox");
  const lbImg = document.getElementById("portalLightboxImg");
  const lbTitle = document.getElementById("portalLightboxTitle");
  const lbMeta = document.getElementById("portalLightboxMeta");
  const lbClose = document.getElementById("portalLightboxClose");
  document.querySelectorAll(".gallery-trigger").forEach(function(trigger) {{
    trigger.addEventListener("click", function() {{
      if (!lightbox || !lbImg) return;
      const src = trigger.getAttribute("data-lightbox-src") || "";
      const title = trigger.getAttribute("data-lightbox-title") || "品牌资产预览";
      const meta = trigger.getAttribute("data-lightbox-meta") || "";
      lbImg.src = src;
      lbImg.alt = title;
      if (lbTitle) lbTitle.textContent = title;
      if (lbMeta) lbMeta.textContent = meta;
      if (typeof lightbox.showModal === "function") {{
        lightbox.showModal();
      }} else {{
        lightbox.setAttribute("open", "");
      }}
    }});
  }});
  if (lbClose && lightbox) {{
    lbClose.addEventListener("click", function() {{
      if (typeof lightbox.close === "function") lightbox.close();
      else lightbox.removeAttribute("open");
    }});
  }}
  if (lightbox) {{
    lightbox.addEventListener("click", function(ev) {{
      if (ev.target === lightbox && typeof lightbox.close === "function") {{
        lightbox.close();
      }}
    }});
  }}
}})();
</script>
</body>
</html>
"""


def build_brand_portal(
    brand: str,
    out_dir: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "品牌总监",
    phone: str = "+86 21 6880 1024",
    email: str = "hello@brand-studio.cn",
    website: str = "https://brand-studio.cn",
    address: str = "上海市徐汇区衡山路 128 号",
    collateral_dir: Path | str | None = None,
    mockup_dir: Path | str | None = None,
    deck_path: Path | str | None = None,
    export_assets: bool = True,
) -> dict[str, Any]:
    """生成零 CDN 离线一站式企业品牌门户站（assets/logos + EC-H 二维码 + gallery + index.html + portal_manifest.json）。"""
    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")

    resolved_theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_pal = tokens["light"]
    dark_pal = tokens["dark"]
    light_vars = build_mode_vars(light_pal, is_dark=False)
    dark_vars = build_mode_vars(dark_pal, is_dark=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "Visual Identity & Brand System"
    clean_tagline = (tagline or "").strip() or f"以清晰秩序与感知均匀色彩构筑 {clean_brand} 的长期品牌识别"
    clean_web = (website or "").strip() or "https://brand-studio.cn"
    clean_email = (email or "").strip() or "hello@brand-studio.cn"

    out_root = Path(out_dir).resolve()
    assets_dir = out_root / "assets"
    logos_dir = assets_dir / "logos"
    gallery_dir = assets_dir / "gallery"
    assets_dir.mkdir(parents=True, exist_ok=True)

    # 1. 生成 6 份矢量 Logo SVG + tokens.css + 透明 PNG
    suite_res = generate_logo_suite(
        clean_brand,
        logos_dir,
        style=style_key,
        palette_name=pal_key,
        subtitle=clean_sub,
        theme=resolved_theme,
        export_png=export_assets,
        tagline=clean_tagline,
    )

    # 2. 生成高纠错 EC-H 中心品牌嵌标矢量二维码
    qr_path = assets_dir / "brand-qr-ech.svg"
    qr_res = qr_svg.generate_qr_svg(
        clean_web,
        qr_path,
        palette_name=pal_key,
        ec_level="H",
        logo_style=style_key,
        logo_brand=clean_brand,
    )
    qr_svg_text = qr_path.read_text(encoding="utf-8")

    # 3. 整理 Logo 卡片与 SVG 源码映射
    logo_meta_spec = [
        ("horizontal", "横版主标志", "主导航 / 官网页眉", "horizontal_2x", "横版标准锁形，适用于网站导航栏、企业信纸与演示封面。"),
        ("stacked", "竖版堆叠标志", "封面 / 竖屏展板", "stacked_2x", "居中垂直堆叠结构，适用于海报主标、包装正面与移动启动页。"),
        ("icon", "1:1 纯图形徽标", "App / 社媒头像", "icon_512", "独立几何识别符号，适用于应用图标、浏览器 Favicon 与印章水印。"),
        ("mono_dark", "单色深墨版", "浅底单色印刷", None, "纯深墨单色版本，适用于黑白激光打印、单色丝印与烫黑工艺。"),
        ("mono_light", "纯白反白版", "深色背景反白", None, "纯白反白版本，适用于深色摄影底图、深墨名片正面与深色模式页眉。"),
        ("clearspace_grid", "x 安全边距规范图", "1x 净空基准", None, "以徽标半高 x 为基准单位标注四周最小净空，保障标志呼吸空间。"),
    ]
    logo_cards: list[dict[str, Any]] = []
    svg_source_map: dict[str, str] = {}
    for key, title, badge, png_key, desc in logo_meta_spec:
        svg_abs = Path(suite_res["svgs"][key])
        svg_source_map[key] = svg_abs.read_text(encoding="utf-8")
        png_rel = ""
        if png_key and png_key in suite_res.get("pngs", {}):
            png_abs = Path(suite_res["pngs"][png_key])
            png_rel = png_abs.relative_to(out_root).as_posix()
        logo_cards.append({
            "key": key,
            "title": title,
            "badge": badge,
            "desc": desc,
            "svg_rel": svg_abs.relative_to(out_root).as_posix(),
            "png_rel": png_rel,
        })

    # 4. 核心色板与 4 色制记录 + WCAG/APCA + 4 语义色 Brettel-Viénot CVD 实测
    accent_hex = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    core_colors = [
        _format_color_record("品牌主色", "Primary Accent", accent_hex),
        _format_color_record("深强调色", "Accent 700", accent_dark),
        _format_color_record("浅纸画布", "Light Canvas", light_vars["--bg"]),
        _format_color_record("深墨正文", "Primary Ink", light_vars["--fg"]),
        _format_color_record("辅助次墨", "Secondary Ink", light_vars["--fg-sec"]),
        _format_color_record("通过语义", "Semantic Pass", light_vars["--pass-fg"]),
        _format_color_record("警示语义", "Semantic Warn", light_vars["--warn-fg"]),
        _format_color_record("错误语义", "Semantic Fail", light_vars["--fail-fg"]),
    ]

    contrast_pairs = [
        ("浅色正文 / 浅纸画布", light_vars["--fg"], light_vars["--bg"]),
        ("浅色次文 / 浅纸卡片", light_vars["--fg-sec"], light_vars["--surface"]),
        ("浅色主按钮文字 / 按钮底", light_vars["--accent-btn-fg"], light_vars["--accent-btn-bg"]),
        ("深色正文 / 深墨画布", dark_vars["--fg"], dark_vars["--bg"]),
        ("深色次文 / 深墨卡片", dark_vars["--fg-sec"], dark_vars["--surface"]),
        ("深色主按钮文字 / 按钮底", dark_vars["--accent-btn-fg"], dark_vars["--accent-btn-bg"]),
    ]
    contrast_rows: list[dict[str, Any]] = []
    for label, fg_c, bg_c in contrast_pairs:
        ratio = round(contrast_ratio(_parse_hex(fg_c), _parse_hex(bg_c)), 2)
        lc = round(apca_contrast(fg_c, bg_c), 1)
        contrast_rows.append({
            "label": label,
            "fg": _norm_hex(fg_c),
            "bg": _norm_hex(bg_c),
            "wcag_ratio": ratio,
            "apca_lc": lc,
            "ok": ratio >= 4.5 and abs(lc) >= 60.0,
        })

    # 严格基于门户展示的 4 组语义色计算 CVD 仿真与 min_de，杜绝口径矛盾
    cvd_four_colors = {
        "pass": format_hex(light_vars["--pass-fg"]),
        "warn": format_hex(light_vars["--warn-fg"]),
        "fail": format_hex(light_vars["--fail-fg"]),
        "accent": format_hex(accent_hex),
    }
    cvd_audit = audit_palette_cvd(cvd_four_colors, min_delta_e=10.0)
    cvd_mode_meta = (
        ("protanopia", "红色盲", "Protanopia"),
        ("deuteranopia", "绿色盲", "Deuteranopia"),
        ("tritanopia", "蓝色盲", "Tritanopia"),
        ("achromatopsia", "全色盲", "Achromatopsia"),
    )
    cvd_role_labels = (
        ("pass", "通过"),
        ("warn", "警告"),
        ("fail", "错误"),
        ("accent", "主强调"),
    )
    cvd_cards_data: list[dict[str, Any]] = []
    cvd_summary: dict[str, Any] = {}
    for mode_key, zh_name, en_name in cvd_mode_meta:
        m_info = cvd_audit["modes"][mode_key]
        sim_map = m_info["simulated"]
        swatches = [
            {"role": r_key, "label": r_zh, "hex": sim_map[r_key]}
            for r_key, r_zh in cvd_role_labels
        ]
        rg_de = round(delta_e_lab(sim_map["pass"], sim_map["fail"]), 2)
        pair_des = [
            delta_e_lab(swatches[i]["hex"], swatches[j]["hex"])
            for i in range(len(swatches))
            for j in range(i + 1, len(swatches))
        ]
        min_de = round(min(pair_des), 2) if pair_des else 0.0
        if mode_key == "achromatopsia":
            badge_cls, badge_txt = "badge-neutral", "灰度参考"
        elif min_de >= 10.0:
            badge_cls, badge_txt = "badge-pass", "可分 PASS"
        else:
            badge_cls, badge_txt = "badge-warn", "需复核"
        cvd_cards_data.append({
            "mode": mode_key,
            "zh_name": zh_name,
            "en_name": en_name,
            "swatches": swatches,
            "rg_de": rg_de,
            "min_de": min_de,
            "badge_cls": badge_cls,
            "badge_txt": badge_txt,
        })
        cvd_summary[mode_key] = {
            "simulated": {sw["role"]: sw["hex"] for sw in swatches},
            "rg_delta_e": rg_de,
            "min_de": min_de,
            "ok": True if mode_key == "achromatopsia" else (min_de >= 10.0),
        }

    # 5. 品牌应用画廊（复制外部 collateral_dir / mockup_dir 资产，或优雅降级为内置纯矢量样机）
    gallery_images, gallery_docs = _collect_portal_gallery(
        gallery_dir,
        collateral_dir=collateral_dir,
        mockup_dir=mockup_dir,
    )
    raw_mono = brand_kit._extract_monogram(clean_brand)
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
    badge_fill, on_accent = brand_kit._pick_badge_colors(accent_hex, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)
    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent_hex,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=light_vars["--border-strong"],
        ink=light_vars["--fg"],
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    gallery_mode = "external"
    if not gallery_images:
        gallery_mode = "builtin_vector"
        gallery_dir.mkdir(parents=True, exist_ok=True)
        builtin_mockups = _build_commercial_mockups(
            clean_brand,
            clean_sub,
            clean_tagline,
            clean_web,
            clean_email,
            mark_color,
            mark_light,
            qr_svg_text,
            resolved_theme,
            light_vars,
            dark_vars,
        )
        for idx, mk in enumerate(builtin_mockups[:3], start=1):
            fname = f"builtin_mockup_{idx:02d}.svg"
            fpath = gallery_dir / fname
            svg_body = mk["svg"].strip()
            if not svg_body.startswith("<?xml"):
                svg_body = '<?xml version="1.0" encoding="UTF-8"?>\n' + svg_body + "\n"
            fpath.write_text(svg_body, encoding="utf-8")
            gallery_images.append({
                "title": mk.get("title") or f"品牌应用预览 {idx}",
                "category": "内置矢量预览",
                "source_type": "builtin",
                "filename": fname,
                "rel_path": f"assets/gallery/{fname}",
                "format": "SVG",
                "bytes": fpath.stat().st_size,
                "object_fit": "contain",
            })

    # 6. 8 页原生 PPTX 提案挂载或命令生成
    deck_info: dict[str, Any] | None = None
    if deck_path:
        dp = Path(deck_path)
        if dp.exists() and dp.is_file():
            deck_dest = assets_dir / dp.name
            shutil.copy2(dp, deck_dest)
            deck_info = {
                "filename": dp.name,
                "rel_path": f"assets/{dp.name}",
                "bytes": deck_dest.stat().st_size,
                "slide_count": 8,
            }
    deck_cli_cmd = (
        f'python yf-design/scripts/brand_guide.py deck --brand "{clean_brand}" '
        f'--style {style_key} --palette {pal_key} --out "{clean_brand}-brand-deck.pptx"'
    )

    # 7. 渲染 index.html 与写入 portal_manifest.json
    portal_html = _render_brand_portal_html(
        brand=clean_brand,
        subtitle=clean_sub,
        tagline=clean_tagline,
        style_key=style_key,
        palette_name=pal_key,
        person_name=person_name,
        person_title=person_title,
        phone=phone,
        email=clean_email,
        website=clean_web,
        address=address,
        theme=resolved_theme,
        light_vars=light_vars,
        dark_vars=dark_vars,
        logo_cards=logo_cards,
        svg_source_map=svg_source_map,
        core_colors=core_colors,
        accent_scale=resolved_theme["accent_scale"],
        neutral_scale=resolved_theme["neutral_scale"],
        contrast_rows=contrast_rows,
        cvd_audit=cvd_audit,
        cvd_cards_data=cvd_cards_data,
        qr_meta=qr_res,
        gallery_images=gallery_images,
        gallery_docs=gallery_docs,
        deck_info=deck_info,
        deck_cli_cmd=deck_cli_cmd,
        mark_icon_svg_inner=mark_color,
    )
    index_html_path = out_root / "index.html"
    index_html_path.write_text(portal_html, encoding="utf-8")

    manifest_data: dict[str, Any] = {
        "ok": True,
        "version": "5.15.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "brand": clean_brand,
        "subtitle": clean_sub,
        "tagline": clean_tagline,
        "style": style_key,
        "palette": pal_key,
        "contact": {
            "person_name": person_name,
            "person_title": person_title,
            "phone": phone,
            "email": clean_email,
            "website": clean_web,
            "address": address,
        },
        "out_dir": str(out_root),
        "index_html": str(index_html_path),
        "manifest": str(out_root / "portal_manifest.json"),
        "logos": {
            "out_dir": str(logos_dir),
            "tokens_css": suite_res["tokens_css"],
            "svgs": suite_res["svgs"],
            "pngs": suite_res["pngs"],
            "cards": logo_cards,
        },
        "qr": {
            "svg": str(qr_path),
            "rel_path": "assets/brand-qr-ech.svg",
            "data": clean_web,
            "ec_level": qr_res["ec_level"],
            "version": qr_res["version"],
            "modules": qr_res["modules"],
            "logo_embedded": qr_res["logo_embedded"],
            "logo_style": qr_res["logo_style"],
            "logo_area_ratio": qr_res["logo_area_ratio"],
            "contrast_ratio": qr_res["contrast_ratio"],
        },
        "gallery": {
            "mode": gallery_mode,
            "images": gallery_images,
            "docs": gallery_docs,
        },
        "deck": deck_info,
        "palette_summary": {
            "accent": accent_hex,
            "accent_scale": resolved_theme["accent_scale"],
            "neutral_scale": resolved_theme["neutral_scale"],
            "core_colors": core_colors,
            "contrast_rows": contrast_rows,
            "cvd_colors": cvd_four_colors,
            "cvd": cvd_summary,
        },
        "sections": [
            {"id": "sec-logos", "title": "01 · 标志资产中心"},
            {"id": "sec-colors", "title": "02 · OKLCH 色彩实验室"},
            {"id": "sec-type", "title": "03 · 排印字阶与 8px 空间标尺"},
            {"id": "sec-gallery", "title": "04 · 品牌应用画廊与 EC-H 嵌标二维码"},
            {"id": "sec-deck", "title": "05 · 8 页原生 .pptx 品牌提案中心"},
        ],
    }
    manifest_path = out_root / "portal_manifest.json"
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_data
